# PoultrySense

**[Hosted dashboard](https://poultrysense.onrender.com/dashboard) and [contributions](https://poultrysense.onrender.com/contribute)** • Follow [the Render and MongoDB Atlas guide](CLOUD.md) to send clips, invite trainers and publish camera counts. The Cloudflare instructions below apply only to the local SQLite installation.

PoultrySense combines local bird tracking, egg detection, a single-nest production estimate, flock records and optional ESP32 readings. The application works as a prototype. Reliable detection on new shed footage and physical hardware operation are still pending.

| I want to… | Open |
|---|---|
| Run the app, install on another PC or troubleshoot | [Step-by-step user guide](README2.md) |
| Copy a command and understand its purpose | [PowerShell reference](POWERSHELL.md) |
| Add new clips, label, export, train in Colab and compare models | [Shed training workflow](SHED_TRAINING.md) |
| Learn the algorithms and prepare for a viva | [Study guide](STUDY_GUIDE.md) |
| Locate implementation files and generated outputs | [Project structure](PROJECT_STRUCTURE.md) |
| Explore webcam and standalone preview options | [Vision guide](VISION.md) |

**Current status.** The six recordings produced 41 reviewed training images and 20 validation images. The first Colab run reached 19.4% mAP50. At the application's confidence thresholds its raw predictions matched none of the 61 birds or 15 eggs in the validation images at IoU 0.50. Use it as a comparison. The [retry notebook](PoultrySense_Retry.ipynb) is ready for a new experiment. No second checkpoint has been installed.

## Camera on a phone or computer

1. Open [the hosted dashboard](https://poultrysense.onrender.com/dashboard) directly in an up-to-date browser. Use the farm key or a camera pass.
2. In Overview, tap **Start camera**. Allow camera access and wait for the first model load (about 22 MB including the runtime). The browser prefers the rear camera. Use the switch for selfies if available.
3. Keep the tab visible and screen awake. Changing tabs, switching dashboard pages or locking the phone can stop capture. Press **Stop camera** when finished. The first pilot model can miss birds and mistake other objects for eggs. Verify counts visually.
4. Preview runs on your device. The owner can drag a box around a fixed nest and enable **Save counts to farm** on **one device only**. Stable egg counts feed the shared production ledger. Avoid simultaneous publishing from another camera or laptop worker. Switching cameras resets saving. Guests only get detection previews.
5. For a guest, use **Request access** on the login screen. In **Settings → Demo requests**, the owner verifies the requester, selects **Grant camera access**, copies the invitation and sends it privately. There is no automatic email. Anyone holding that pass can use the preview for seven days. Replace or revoke a pass, or delete its request, to end access. Active tabs recheck access every 30 seconds. Downloaded model copies cannot be recalled.

## One farm, one sign-in

Use `.\.edge\Scripts\python start.py --camera` from the project root. Open [the dashboard](http://127.0.0.1:8000/dashboard) and sign in with the existing `ADMIN_TOKEN` from your private `.env`. The launcher creates unique keys on a new installation. All local sessions use `data/farm.db` and retain records after shutdown. No sample data is inserted. Previously discarded in-memory sessions cannot be recovered.

**Start fresh** through **Settings → Reset farm records**. Confirm and type `RESET`. The app stops the webcam, clears hens, events, sensor readings, egg counts, history and nest selection, and restores default limits. This cannot be undone. Pause any external device reports first if you want the database to stay empty. Access keys, models, annotations, the video inbox, recordings, notebook and ZIP remain intact. Use **Stop sharing** separately to revoke invitations.

## Share footage and train with friends

1. Open **Settings → Video contributions → Start sharing**. The local launcher uses [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) to publish just the contribution page. On this PC the verified executable is in `.local/cloudflared.exe`. On a fresh Windows installation install [cloudflared](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/) on PATH and restart VS Code. Keep the laptop awake, online and running the server. Quick Tunnels are temporary and intended for testing.
2. Send trusted friends the generated HTTPS link and **upload code** privately. Each code is shared across its role. Never send `.env`, the farm key or the device key. Friends need no GitHub access. The link can be visited by anyone who has it. Uploads require the code. Cloudflare handles tunnel traffic.
3. Friends choose short MP4 or MOV clips and select **Send videos**. Maximum 80 MiB per file, one transfer at a time, 2 GiB inbox. Avoid bystanders, private audio and location metadata. Use material you have permission to share for training.
4. Select **Refresh inbox**. Check the random filenames in `data/inbox` and approve only trusted clips. The file signature check does not guarantee safe content. Remove unwanted files from that folder locally. **Approve clip** moves the recording into `videos`. Move related sessions into the same split before import. Run `.\.edge\Scripts\python vision/update_dataset.py`, review boxes and wait for the new ZIP.
5. To let trusted friends train, click **Enable training downloads** and give trainers the separate **training code** privately. It grants the notebook and the complete current reviewed ZIP, including future updates while enabled. Only enable this with permission to distribute all those images. Trainers choose **Get dataset** and **Get notebook**, run the notebook on their own Colab account, then report their metrics. No training runs on the web server. Never load untrusted checkpoints. Reproduce promising runs yourself before using them.
6. **Disable training downloads** revokes the training code. **Stop sharing** closes the tunnel. Sign-out alone leaves the link active. Starting again generates fresh codes and a new link. Downloaded copies cannot be recalled. The farm dashboard, camera and database are never routed through the contribution link.

GitHub holds the source code. Keep separate private backups of the database, credentials, models, videos and annotations. Docker is optional for a remote sensor API and does not include the laptop's sharing launcher or camera controls.

## Live dashboard with one command

On this configured PC, close the standalone preview with Q. In VS Code open the project folder, then **Terminal → Run Task → PoultrySense · Live dashboard**. Alternatively run this in PowerShell.

```powershell
Set-Location 'D:\Mini Project'
.\.edge\Scripts\python start.py --camera
```

1. Open [the local dashboard](http://127.0.0.1:8000/dashboard). FastAPI serves the web page and API together. No Live Server, npm, separate camera command or ESP32 is required.
2. Sign in with the value after `ADMIN_TOKEN=` in the local `.env`. Keep the key private.
3. On **Overview**, click **Start camera**. Allow a few seconds for both models to load. Hold the entire egg in view with a little space around it. The dashboard starts with the full frame and draws a yellow egg box when the model is confident. Green tracks are birds.
4. **Live** shows instantaneous detections. Stable counts drive the production estimate. These are observations, not eggs laid. **Shed offline** means the ESP32 has not reported recently. The camera works independently.
5. Click **Stop camera** when finished. Leaving Overview or hiding the tab also stops the camera. Press Ctrl+C in the terminal to shut down the server.

Only the latest annotated frame is held in memory. This mode runs locally on loopback. Do not proxy the camera-enabled process to the internet. The ordinary server and Docker deployment do not include webcam controls. Only one process should use the webcam at a time. For an existing installation missing FastAPI in .edge, install the updated vision/requirements.txt.


## One-command dataset update

Copy new recordings into `videos`. Keep final tests in `videos/test`. Finish copying before starting. In VS Code select **Terminal → Run Task → PoultrySense · Update shed dataset**, or run this from the project root.

```powershell
Set-Location 'D:\Mini Project'
.\.edge\Scripts\python vision/update_dataset.py
```

1. The importer checks file contents and skips previously processed videos, including renamed copies. It samples every three seconds, skips identical JPEGs and keeps each new recording in one split. Every fifth new loose video goes to validation across runs. For related clips from one session, put them all in `videos/train` or all in `videos/val` before import.
2. YOLO suggests boxes for new frames. You do not have to type coordinates. **Review each new frame.** Press S to accept correct boxes. Press C for bird or E for egg and drag to add missing boxes. Right-click to remove errors. Press N only for a genuinely empty image. Space skips. Q pauses. Rerun the same command to resume.
3. Once every frame is saved, the script validates the complete set and updates [the gallery](shed_dataset/review.html), [manifest](shed_dataset/manifest.csv) and **PoultrySense-Shed.zip**. Wait for `Ready: PoultrySense-Shed.zip`. An unfinished review leaves the previous ZIP in place. Keep `shed_dataset/imports.json` with your dataset.
4. Upload [PoultrySense_Retry.ipynb](PoultrySense_Retry.ipynb) to [Colab](https://colab.research.google.com/), select a GPU and run cells in order. Supply **PoultrySense-Shed.zip** when prompted. Save the new model as `models/shed-v2.pt` and keep the results ZIP as a report. Each run starts from pretrained weights and uses all exported examples.
5. Compare the new model on a recording reserved for testing. Replace the example filename. Close the preview with Q. Then start the webcam dashboard on [port 8000](http://127.0.0.1:8000/dashboard).

```powershell
.\.edge\Scripts\python vision/monitor.py --source videos/test/day11_test.mp4 --weights models/shed-v2.pt
.\.edge\Scripts\python start.py --camera --weights models/shed-v2.pt
```

**Hands-free option.** Append `--draft` to the update command to build a separate experimental `PoultrySense-Draft.zip` using reviewed pairs plus positive training suggestions. It omits unsaved validation images and unverified empty frames. It can miss real objects. Use the normal reviewed ZIP for the main experiment. See [training details](SHED_TRAINING.md) and [PowerShell options](POWERSHELL.md).

## Test the egg counter

1. Start the authenticated camera dashboard and refresh the browser. On Overview, click **Start camera**. Drag around a fixed tray or nest to restrict the count. Use **Use full frame** to clear the selection. Selection lasts until the process restarts.
2. Begin with an empty nest. Show one egg for several seconds. The local camera requires agreement in four of five frames and another 1.5 seconds of stability. Preview counts change before the daily totals.
3. Hide the egg and show it again. The production total should remain at one. Show a second egg beside the first to increase the count to two. A stable increase above the outstanding balance counts as estimated production. Starting with existing eggs will count those eggs on first observation.
4. Remove all eggs, click **Collect eggs** (the button shows the quantity), then confirm. The full outstanding balance moves to collected. Production stays unchanged. Keep the empty nest in view until the waiting message clears before adding another egg. Partial collections and unrecorded removals cannot be inferred from video.
5. Use **Undo last increase** for an erroneous uncollected increase. It reverses that whole increase on its original date. Clear the false detection so the camera can resume. It cannot reverse a collection.
6. Select 7 or 30 days in **Egg history**. Expand recent counts to review events. Midnight in India resets daily totals. Uncollected eggs carry over. Zero means no recorded increase, which can also happen when the camera is off. No previous test observations were imported. Manual hen confirmations remain separate.

This is a single-nest estimate. Keep the camera position fixed and use only one counting source at a time. The system cannot distinguish a new egg from the same egg returned after collection. Dashboard observations are persistent. Use standalone video previews for experiments without changing farm records.

## Install on another PC

Follow [the fresh installation commands](POWERSHELL.md). Restore your private models and reviewed dataset separately. GitHub excludes local recordings, model files and generated exports.

## Standalone API and dashboard without webcam controls

```powershell
.\.venv\Scripts\python start.py
```

Open http://127.0.0.1:8000/dashboard and enter the ADMIN_TOKEN from the private .env file created on first run. The DEVICE_TOKEN is only for hardware and the camera host. Keep .env private and restrict filesystem access. Use different random keys for each installation. Restart the server and update the devices after rotation. The local database is data/farm.db. Settings contains sign out. Browser sessions keep the admin key in session storage, so use a trusted device.

Register each hen using the uppercase hexadecimal UID printed by the RFID reader. For a desk test use H01, H02 and H03. Set alert thresholds for your shed. The supplied values are examples only. The site polls every 30 seconds when visible outside Settings. Alerts are in-app only.

## Deploy on one server

Use a persistent disk and a single process. Do not use an ephemeral filesystem or multiple replicas. Install Docker Compose on the target host, copy the source without local data or secrets, then run from the project directory.

```sh
python3 start.py --keys-only
docker compose up -d --build
curl -fsS http://127.0.0.1:8000/health
docker compose ps
```

Install the Python requirements first if the launcher needs them. The container runs as UID 10001 and stores its database on the farmdata volume. Keep port 8000 bound to localhost. Point your DNS name at the host and configure a TLS reverse proxy such as Caddy with the following Caddyfile, replacing the hostname.

```
farm.example.org {
    request_body {
        max_size 16KB
    }
    reverse_proxy 127.0.0.1:8000
}
```

Restrict access to trusted networks, configure request rate limits at the perimeter and verify HTTPS from the camera host. Check /health returns ok true and /api/state returns 401 without credentials. Stop with docker compose down without -v. For a consistent backup run the following and copy the resulting file to private storage off the server.

```sh
docker compose exec farm python -c "import sqlite3; sqlite3.connect('/data/farm.db').backup(sqlite3.connect('/tmp/farm-backup.db'))"
docker compose cp farm:/tmp/farm-backup.db ./farm-backup.db
```

Test recovery on an isolated installation before going live. With the service stopped, restore a backup as farm.db into a fresh volume writable by UID 10001. Avoid mixing old WAL files with the backup. Reading and event retention is 90 days, pruned on new writes. Hen registrations and settings persist.

## ESP32 bench setup

Use a classic ESP32 DevKit. The firmware uses DHT22 data GPIO27, HX711 DT 16 and SCK 17, MFRC522 SS 5 and RST 22 with SPI SCK 18, MISO 19, MOSI 23, servo signal 26, manual button GPIO32 to ground, optional raw gas input GPIO34. Check board-specific pin constraints. Use 3.3 V compatible signals, appropriate sensor conditioning and a separately rated servo supply with common ground. Verify your electronics with the motor disconnected first.

```powershell
py -3.12 -m venv .edge
.\.edge\Scripts\python -m pip install platformio==6.2.0 -r vision/requirements.txt
Copy-Item firmware/src/config.example.h firmware/src/farm_config.h
.\firmware\build.ps1
```

On this PC .edge is already installed. The build helper resolves missing Windows assembler and linker names locally. On other platforms run pio run -d firmware. Edit the private farm_config.h with Wi-Fi, an HTTPS BASE_URL without trailing slash, DEVICE_TOKEN and your server's root CA certificate in PEM format. Keep it and compiled binaries private. Run .\firmware\build.ps1 -Upload only with the intended device connected. Monitor serial at 115200 baud. Check for HTTP 200. Internet time sync and a valid certificate are required.

Record the scale's empty raw count and count with a known mass. Set EMPTY_COUNTS and COUNTS_PER_KG using (loaded minus empty) divided by known kilograms. Rebuild and verify several masses. Missing values use null. Gas is optional raw ADC 0–4095, never a calibrated concentration or a safety alarm.

The servo is disabled by default. Verify a mechanically fail-closed gate, independent manual access to feed, physical stops and a power cut-off. Calibrate angles and pulse duration on an empty bench rig. Set ENABLE_FEEDER to 1 only under supervision. The default schedule is 08:00–08:04 IST once daily, configured at compile time. A local pushbutton requests a cycle. Both require a synchronized clock and share a one-hour lockout persisted before movement. A manual cycle can suppress the scheduled one. A reboot before time sync, jam, failed write or missed window can prevent dispensing. A cycle log only confirms a command. Check actual mass delivered. There is no jam detection or delivery guarantee. Network calls can interrupt RFID polling. Offline events are dropped. Never rely on this prototype as the only source of feed or monitoring.

## Computer vision
See [the VS Code and YOLO guide](VISION.md) for the live bird tracker, automatic nest observations, annotation and training. Use one camera process at a time.

## Alternative marker-only worker

Copy vision/tags.example.json to vision/tags.json. Map each DICT_4X4_50 ArUco marker number to a registered RFID tag. Use printed cards on a tabletop first. Generate a test marker with the following command.

```powershell
.\.edge\Scripts\python -c "import cv2; a=cv2.aruco; cv2.imwrite('marker.png',a.generateImageMarker(a.getPredefinedDictionary(a.DICT_4X4_50),0,400))"
.\.edge\Scripts\python vision/check.py
$env:FARM_URL='http://127.0.0.1:8000'
$env:DEVICE_TOKEN=((Get-Content .env | Select-String '^DEVICE_TOKEN=').Line -split '=',2)[1]
.\.edge\Scripts\python vision/worker.py --camera 0 --pixels 8
```

For a remote camera use the HTTPS farm URL and provision just DEVICE_TOKEN. Use a fixed overhead view with good light, a white border around each marker and no camera movement. Set --pixels after measuring stationary jitter. The marker-only mode works without model weights. For optional YOLO and ByteTrack gating add --weights followed by a trusted local model path with a bird, chicken or hen class. Validate model performance and licensing before use. Weights are not bundled. Identity always comes from the configured marker mapping. RFID reads track feeder checkpoint presence separately. There is no automatic matching of unmarked birds across cameras.

The worker samples roughly twice a second. Activity is the percentage of consecutive observations moving by at least the pixel threshold. At least 30 usable comparisons per minute are needed. Ambiguous detections are discarded. If no bird qualifies the worker reports uncertain. No video is uploaded. Measure coverage, missed reads and identity errors with manually annotated video before relying on results. Use appropriate animal welfare supervision before any live trial.

## Data interpretation and interfaces

POST /api/readings and /api/events accept JSON with Authorization Bearer DEVICE_TOKEN. Use a distinct id for each packet, reused only on retries. The server records receipt time. Examples follow.

```json
{"id":"shed-001","temp":26.4,"humidity":62,"feed":3.5,"gas":null}
{"id":"camera-001","kind":"activity","tag":"H01","value":47}
{"id":"rfid-001","kind":"visit","tag":"H01"}
{"id":"camera-002","kind":"uncertain"}
{"id":"motor-001","kind":"cycle"}
```

Feed is remaining hopper mass in kg. Reads are checkpoint detections and can repeat. Per-hen eggs require manual confirmation. Nest totals use the camera ledger. The last six hours are compared with the same window on up to five earlier days. Each valid hour needs ten activity packets. Four valid hours and three prior valid days are needed. Below 60% of mean baseline activity triggers Watch, combined with reads below 60% of their baseline triggers Inspect. These rules are unvalidated screening heuristics. Missing camera data, RFID outages, lighting and handling can distort them. Check the equipment and the animal before acting. No disease diagnosis is provided.

## Verification

```powershell
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python tests/live.py
.\.edge\Scripts\python vision/check.py
```

Chrome is required for tests/live.py and tests/browser.py. Both scripts use isolated temporary test data.

Before a supervised pilot, test network loss, power loss, stale sensor alerts, identity swaps, unknown tags, false alerts, feed mass variance, button lockout and database recovery. Keep a manual log for comparison. The container, hardware and trained model still need verification on the target installation.
