# PortScout — QNX 8.0 port-readiness analyzer and QNX build-file generator

PortScout answers one question for every Linux C/C++ library you want to move to **QNX 8.0**:
*"how far is this source tree from building with `qcc`, and what exactly do I change?"*

It scans the tree against a curated, doc-cited rule database of QNX 8.0 differences, proposes
QNX-native replacements (`ionotify`, pulses, `TimerCreate`, `ThreadCtl`, …), scores the work, and
generates `qnx/build/` scaffolding that builds with the SDP 8.0 toolchain.

> Status: early public build. Milestone tracking lives in [PROGRESS.md](PROGRESS.md); the
> document-evidence notes behind the rules are in [RULES_NOTES.md](RULES_NOTES.md).

- License: Apache-2.0 (see [LICENSE](LICENSE))
- QNX version targeted: **QNX SDP 8.0** (toolchain `qcc`/`q++`, targets `x86_64` and `aarch64le`)
- Host requirements: Python 3.11+ on Linux/macOS/Windows

Build and test:

```bash
python3 -m pip install -e .
python3 -m pytest -q
portscout --version
```

QNX, QNX OS, QNX SDP are trademarks of BlackBerry Limited. This project is not affiliated with or
endorsed by BlackBerry/QNX.
