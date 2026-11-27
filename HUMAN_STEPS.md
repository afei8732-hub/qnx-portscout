# HUMAN_STEPS — what only lou can do

Steps for the human operator. Everything not listed here is already done in the repo.
Copy-paste paths and click-paths are exact. Nothing in this file requires payment.

---

## 1. Public repo (done by the agent, verify it)

- Repo: <https://github.com/afei8732-hub/qnx-portscout>
- Check: open the repo in a browser → the **About** box on the right must show
  `Apache-2.0 license`. If it does not, go to the repo → *Settings → General → License* →
  *Choose a license* is not needed (the `LICENSE` file exists); GitHub detects it automatically
  after the first commit that contains it.

## 2. Create a myQNX account + claim the free QNX Everywhere licence (human, free)

1. Go to <https://qnx.software/en/developers/get-started/qnx-everywhere>.
2. Click **Get Started** / **Sign up** → create a myQNX account with the email you control.
   (No card, no billing. Non-commercial licence only.)
3. Open the activation email, set the password, accept the licence terms.
4. Log in at <https://www.qnx.com/account/> → **Licensing → Get software** and confirm the
   *QNX Everywhere / non-commercial* entitlement shows as active for your account.

## 3. Install QNX Software Center + SDP 8.0 on `ff` (Linux host) under `/root/qnx800`

On `ff`, as root:

1. Download the QNX Software Center (QSC) Linux installer from
   <https://www.qnx.com/download/group.html?programid=29178> (link under *QNX Software Center*).
   Use the QSC 2.x Linux `.run` installer.
2. Run it:
   ```bash
   chmod +x qnx-software-center-*.run
   sudo ./qnx-software-center-*.run
   ```
   Accept the default install location (`/opt/qnx/qnxsoftwarecenter`) and let it finish.
3. Start QSC (needs a GUI session or X forwarding):
   ```bash
   /opt/qnx/qnxsoftwarecenter/qnxsoftwarecenter
   ```
4. Log in with the myQNX account from step 2 (`Sign in` in the top-right of QSC).
5. *QNX SDP 8.0* → **Install** → choose:
   - **Targets**: `x86_64` (needed for QEMU) and `aarch64le` (Raspberry Pi 5 optional)
   - **Install location**: `/root/qnx800`
   - **Host**: Linux x86_64
   Click **Apply / Install**, accept licence, wait for `Installation complete`.
6. Verify the SDP on `ff`:
   ```bash
   source /root/qnx800/qnxsdp-env.sh
   echo "$QNX_HOST"     # expect: /root/qnx800/host/linux/x86_64
   qcc -Vgcc_ntox86_64 --version
   qcc -Vgcc_ntoaarch64le --version   # only if aarch64le was installed
   which mkqnximage qemu-system-x86_64
   ```
   `mkqnximage` ships with the SDP; `qemu-system-x86_64` comes from the distro
   (`sudo apt install qemu-system-x86` if missing).

## 4. Tell Hark when the SDP is installed

Ping Hark/your agent with: "SDP 8.0 installed at /root/qnx800, QNX_HOST is set". A worker will then
run, inside the project directory:

```bash
cd /root/hackathons/qnx
. /root/qnx800/qnxsdp-env.sh                  # or: export QNX_SDP=/root/qnx800
bash scripts/qnx-verify.sh                    # scan + generate + cross-build both probes (x86_64)
TARGET=aarch64le bash scripts/qnx-verify.sh   # same for the Pi 5 target
TARGET_HOST=qnx-target bash scripts/qnx-verify.sh --run   # scp the runtime probe and run it
```

Artefacts land in `out/qnx-verify/`: `scan.json`, `probe.json` (one JSON object per rule),
`runtime.json` (with `--run`). Exit codes: `0` built (and ran), `3` no `qcc`, `4` a build step
failed, `5` the runtime probe ran and found differences worth reading. Paste a failing step's output
into `BLOCKERS.md` verbatim; paste the PASS/FAIL lines into the port's notes.

## 5. Record the video (< 3 minutes, public YouTube)

Follow `VIDEO_SCRIPT.md` shot by shot (2:50 maximum). Requirements:

- Screen recording at 1080p, terminal font ≥ 14 pt, no notification popups.
- No copyrighted music, no third-party logos other than the project's own screenshots.
- Upload to YouTube as **Public** (not unlisted), title
  `PortScout — port Linux C/C++ libraries to QNX 8.0 (QNX Global Hackathon 2026)`.
- Copy the watch URL into `SUBMISSION.md` where it says `VIDEO_URL_HERE`.

## 6. Register and submit on Devpost

1. <https://qnx.devpost.com/> → **Join Hackathon** (creates the Devpost project).
2. Project name: `PortScout` · Category: **Developer Tooling & Host Tools**.
3. Paste the fields from `SUBMISSION.md` (they are already written in English, under the character
   limits) — including the **Built with** tags and the *Evidence of QNX use* section.
4. Add the public YouTube URL from step 5, the GitHub repo URL, and
   `https://github.com/afei8732-hub/qnx-portscout/blob/main/TUTORIAL.md` in the
   **Best Codelab/Tutorial** field / "Additional info".
5. Submit before **2026-12-15 14:00 ET** (= 2026-12-16 03:00 Beijing). Devpost timestamps in ET;
   do not leave it to the last hour.
6. Reply to the confirmation email if Devpost asks for eligibility confirmation.
