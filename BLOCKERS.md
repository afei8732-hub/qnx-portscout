# BLOCKERS

Items that cannot be completed in this environment, with the exact evidence of what was tried.
Rule: the same error twice → stop that path, record it verbatim here, continue elsewhere.
401/403 → record, do not retry.

---

## B1 — QNX SDP 8.0 toolchain is not installed on this host (open)

`scripts/qnx-verify.sh` (M5) builds a probe with `qcc` for `x86_64`, produces a QEMU image with
`mkqnximage`, and runs it. It cannot execute here:

```
$ ls /root/qnx800
ls: cannot access '/root/qnx800': No such file or directory
$ ls /usr/local/qnx /opt/qnx* 2>&1
(no such files)
```

`qnx-verify.sh` therefore exits 3 with a clear message when `$QNX_HOST` is unset (the SDP
`qnxsdp-env.sh` export). Installing SDP 8.0 requires the myQNX account and the QNX Everywhere
non-commercial licence, i.e. a human step — see `HUMAN_STEPS.md` step 2–4. Everything else
(scanner, generator, reporters, examples on real upstream projects) runs on this host without the
SDP.

Impact on deliverables: the tool's QNX-specific outputs (generated `qcc` makefiles, the QNX 8.0
resource-manager probe, the verify script) are complete but their *execution* is pending the SDP
install. The QNX connection is still demonstrable without it: the rule database is verified against
the live QNX 8.0 documentation, and the generated build files use documented `qcc -Vgcc_ntox86_64`
invocations.
