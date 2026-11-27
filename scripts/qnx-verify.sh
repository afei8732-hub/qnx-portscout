#!/bin/sh
# qnx-verify.sh — run PortScout's generated probe against a real QNX SDP 8.0 toolchain.
#
# This is the only script here that needs the SDP; everything else in PortScout is a host tool.
# It is deliberately boring: generate, cross-build, optionally run, print what happened.
#
#   ./scripts/qnx-verify.sh                 # cross-build the probe for x86_64
#   TARGET=aarch64le ./scripts/qnx-verify.sh
#   TARGET_HOST=qnx-target ./scripts/qnx-verify.sh --run    # scp + ssh, run on the box
#   QNX_SDP=/root/qnx800 ./scripts/qnx-verify.sh            # source qnxsdp-env.sh from here
#
# Exit status: 0 everything built (and ran), 3 no qcc in PATH, 4 a build step failed,
#              5 probes ran but reported differences worth reading.
set -u

here=$(cd "$(dirname "$0")/.." && pwd)
target=${TARGET:-x86_64}
host=${TARGET_HOST:-}
work="$here/out/qnx-verify"
run=0
[ "${1:-}" = "--run" ] && run=1

if [ -n "${QNX_SDP:-}" ] && [ -f "$QNX_SDP/qnxsdp-env.sh" ]; then
    # shellcheck disable=SC1090
    . "$QNX_SDP/qnxsdp-env.sh" >/dev/null 2>&1 || true
fi

if ! command -v qcc >/dev/null 2>&1; then
    echo "qnx-verify: qcc not in PATH." >&2
    echo "  Install QNX SDP 8.0 and run: . \$QNX_SDP/qnxsdp-env.sh" >&2
    echo "  (see HUMAN_STEPS.md; nothing else in this repo needs the SDP)" >&2
    exit 3
fi

echo "qnx-verify: qcc = $(command -v qcc)"
echo "qnx-verify: target = $target"
rm -rf "$work"
mkdir -p "$work"

step() { printf '\n== %s\n' "$*"; }

step "scan the example tree (host side, no SDP needed)"
portscout scan "$here/examples/linux-agent" --format json -o "$work/scan.json" >/dev/null || true
if portscout scan "$here/examples/linux-agent" --fail-on high >/dev/null 2>&1; then
    echo "scan: exit 0 — unexpected, the example tree is supposed to have blocking findings"
else
    echo "scan: exit 1 — blocking findings found, which is the expected answer for this tree"
fi

step "generate qnx/build + qnx/probe"
if ! portscout generate "$here/examples/linux-agent" --out "$work/qnx" --with-probe --force >/dev/null; then
    echo "qnx-verify: generate failed" >&2
    exit 4
fi
ls -1 "$work/qnx/build" "$work/qnx/probe"

step "compile/link probe (this is what settles the needs_verification rules)"
if ! sh "$work/qnx/probe/probe.sh" --json >"$work/probe.json" 2>"$work/probe.err"; then
    echo "qnx-verify: probe.sh failed; first lines:" >&2
    head -5 "$work/probe.err" >&2
    exit 4
fi
grep -c '"status":"PASS"' "$work/probe.json" 2>/dev/null | sed 's/^/compile+link PASS: /' || true
grep -c '"status":"FAIL"' "$work/probe.json" 2>/dev/null | sed 's/^/compile+link FAIL: /' || true

step "runtime probe (needs the target, so only built here)"
qcc "-Vgcc_nto$target" -o "$work/probe" "$work/qnx/probe/probe.c" >"$work/probe.build" 2>&1
if [ ! -x "$work/probe" ]; then
    echo "qnx-verify: could not build the runtime probe:" >&2
    head -5 "$work/probe.build" >&2
    exit 4
fi

if [ "$run" = 1 ] && [ -n "$host" ]; then
    step "run the runtime probe on $host"
    if ! scp -q "$work/probe" "$host:/tmp/portscout-probe"; then
        echo "qnx-verify: scp to $host failed" >&2
        exit 4
    fi
    ssh "$host" /tmp/portscout-probe --json | tee "$work/runtime.json"
    fails=$(grep -c '"status":"FAIL"' "$work/runtime.json" 2>/dev/null || echo 0)
    echo "runtime FAIL lines: $fails"
    [ "$fails" = 0 ] || exit 5
elif [ "$run" = 1 ]; then
    echo "qnx-verify: --run needs TARGET_HOST=<ssh host of a QNX 8.0 target>" >&2
fi

echo
echo "qnx-verify: artefacts in $work"
echo "  scan.json     host-side scan of the example tree"
echo "  probe.json    compile/link answers, one JSON object per rule"
echo "  probe         runtime probe binary for $target (run it on the target)"
