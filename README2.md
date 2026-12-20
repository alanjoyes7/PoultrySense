# PoultrySense user guide

**Online** • [Dashboard](https://poultrysense.onrender.com/dashboard) and [MongoDB sharing instructions](CLOUD.md). The online instance stores records and uploaded clips independently of the local SQLite database. Use the laptop for local webcam inference or sending counts. The steps below describe local setup.

[PowerShell commands](POWERSHELL.md) · [How the system works](STUDY_GUIDE.md) · [File map](PROJECT_STRUCTURE.md) · [New video and Colab workflow](SHED_TRAINING.md)

The first custom detector `models/shed-best.pt` is installed. Its validation result was 19.4% mAP50. The normal live dashboard uses the default pair. The VS Code task **Test trained shed video** selects the first custom model. The second experiment is pending.

PoultrySense is a working single-nest monitoring prototype. You can try the local camera, estimated egg production, collections and flock records without a microcontroller. Accurate farm-wide monitoring still needs hardware and validation on real poultry footage.

## Camera on a phone or computer

1. Open [the hosted dashboard](https://poultrysense.onrender.com/dashboard) directly in an up-to-date browser. Use the farm key or a camera pass.
2. In Overview, tap **Start camera**. Allow camera access and wait for the first model load (about 22 MB including the runtime). The browser prefers the rear camera. Use the switch for selfies if available.
3. Keep the tab visible and screen awake. Changing tabs, switching dashboard pages or locking the phone can stop capture. Press **Stop camera** when finished. The first pilot model can miss birds and mistake other objects for eggs. Verify counts visually.
4. Preview runs on your device. The owner can drag a box around a fixed nest and enable **Save counts to farm** on **one device only**. Stable egg counts feed the shared production ledger. Avoid simultaneous publishing from another camera or laptop worker. Switching cameras resets saving. Guests only get detection previews.
5. For a guest, use **Request access** on the login screen. In **Settings → Demo requests**, the owner verifies the requester, selects **Grant camera access**, copies the invitation and sends it privately. There is no automatic email. Anyone holding that pass can use the preview for seven days. Replace or revoke a pass, or delete its request, to end access. Active tabs recheck access every 30 seconds. Downloaded model copies cannot be recalled.

## Run the app on this PC

1. Open **VS Code → File → Open Folder → D:\Mini Project**.
2. Try [the live dashboard](http://127.0.0.1:8000/dashboard) first. If it opens, skip the command below. Otherwise choose **Terminal → Run Task → PoultrySense · Live dashboard** or run the following in a PowerShell terminal.

```powershell
Set-Location 'D:\Mini Project'
.\.edge\Scripts\python start.py --camera
```

3. Keep the terminal running. Open http://127.0.0.1:8000/dashboard and enter the value after `ADMIN_TOKEN=` from the private `.env` file. The launcher creates this file on first use. Keep both access keys private.
4. Go to **Overview → Start camera**. Wait for the models to load. Drag a box around a single empty tray or nest. Click **Use full frame** to remove the selection.
5. Click **Stop camera** when finished. Changing tabs or leaving Overview also stops capture. **Settings → Sign out** ends your browser session. To shut down a server you started, press **Ctrl+C** in its terminal.

FastAPI serves the webpage and API together. One command starts both and enables camera controls. No npm, VS Code Live Server or separate camera process is needed. Keep this camera-enabled service local. It holds the latest annotated frame in memory and does not record video. The optional standalone preview can write a file if you request one.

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

## What you can use today

| Area | How to use it | What the result means |
|---|---|---|
| Live camera | Look for green bird tracks and yellow egg boxes. | The blue rectangle filters egg centers. The model sees the entire frame. Track numbers can change when birds overlap or leave. The default bird model can detect other bird species. |
| Egg production | Check estimated today, collected today and in nest. Browse 7 or 30 days and expand recent records. | Estimates reflect stable increases in one nest. Midnight IST resets daily totals while uncollected eggs carry over. A zero can also mean the camera was off. |
| My flock | Register a name and unique tag such as H01. Open **View** for activity, feeder reads and manual egg confirmation. | A profile alone does not identify a moving bird. **Remove** deletes the profile and its individual history. Its tag can be reused. Nest totals stay unchanged. |
| Sensors and alerts | Review temperature, humidity, feed, optional gas, device status and the event log. Change limits in **Settings**. | Without the ESP32, **Shed offline** is expected. Alerts appear in the dashboard. Feeder reads do not measure actual food eaten. |
| Behavior | Review Learning, Normal, Watch, Inspect and Unseen. | Per-hen movement needs the separate mapped camera worker in step 6. Feeder reads need RFID input. Rules flag changes for inspection and cannot diagnose illness. |
| Training | Extract video frames, draw boxes, validate labels and fine-tune YOLO using step 7. | A pilot model has been trained. Its current detection accuracy is insufficient for production. |

The default dashboard camera does not automatically match track numbers to registered profiles. Supply --weights to load your own checkpoint. Use the separate worker with `--mapping` for marker-based activity and `--weights` for a custom detector. See steps 6 and 7.

## Try a five-minute demonstration

Start with an empty tray and remember that these observations are saved. Use one or two eggs. The live overlay changes first. The dashboard requires four of five agreeing frames followed by about 1.5 seconds of stable readings, so wait a few seconds at each step.

| Action | Estimated today | Collected today | In nest |
|---|---:|---:|---:|
| Show an empty tray | 0 | 0 | 0 |
| Add one egg | 1 | 0 | 1 |
| Hide it and show it again | 1 | 0 | 1 |
| Add a second egg alongside it | 2 | 0 | 2 |
| Remove both, then click **Collect 2 eggs** and confirm | 2 | 2 | 0 |
| Wait for a stable empty view, then add another egg | 3 | 2 | 1 |

Use **Undo last increase** for a false detection. It reverses the entire most recent uncollected increase on its original date. It cannot reverse a collection. Clear the false detection before resuming.

**Counting limits.** Start empty because eggs already present on first observation count toward the estimate. Record every full collection. The counter cannot infer partial removals, recognize a returned egg or establish which hen laid an egg. Manual hen confirmations are separate from the camera estimate. Use one camera source for one fixed nest.

## Pending work in priority order

1. **Validate the detectors on real footage.** Compare manual counts with the app under varied light, occlusions and bird crossings. Track missed eggs, false counts, ID changes and processing speed. Expand the reviewed dataset and compare against the first checkpoint.
2. **Validate individual records.** Test marker visibility, RFID read range and the tag mapping. Gather several days of activity and feeder data in persistent mode. Tune the behavior rules against manual observations.
3. **Bench-test the hardware.** Firmware has compiled. Physical sensors, the scale, RFID reader and feeder still require wiring, calibration and testing. Feeding is disabled by default and its schedule is set in firmware.
4. **Plan field deployment.** Verify Docker, HTTPS, backup restoration and recovery from power and network loss. Remote camera video, automatic egg-to-hen attribution, individual feed intake measurement and external notifications are not implemented.

## Where to find things

See [PROJECT_STRUCTURE.md](PROJECT_STRUCTURE.md) for a file-by-file guide, including where to change each feature and which folders are generated.

| Files | Purpose |
|---|---|
| `start.py`, `app.py` | Local launch, authentication, database, production counting and API |
| `static/` | Dashboard, charts and camera controls |
| `vision/`, `models/` | Detection, tracking, annotation, training and pretrained models |
| `videos/`, `shed_dataset/`, `data/` | Source clips, the only active training dataset and farm database |
| `firmware/`, `tests/` | ESP32 project and verification scripts |
| `.edge/`, `.venv/`, `.vscode/` | Installed Python environments and VS Code shortcuts |
| `.env` | Private access keys. Never share this file. |

The remaining steps are optional on this configured PC. Use **1–3** for a fresh installation or separate preview, **4–6** for tagged monitoring, **7** for model training, **8** for tests, **9–11** for deployment and hardware, and **12** for troubleshooting.

## 1. Prepare VS Code and Python

On a fresh PC install Python 3.12, including the Windows Python launcher, and VS Code. Copy the project source first, including the .vscode folder. Open the folder containing `start.py`. Run all commands from that folder. Paths in this guide use Windows PowerShell unless marked otherwise. Keep `.edge` for computer vision and firmware and `.venv` for the dashboard. Do not copy virtual environments between machines.

Open the entire D:\Mini Project folder. Use Terminal → Run Task and type PoultrySense. These tasks use the installed Windows virtual environments directly. No activation or debugger extension is needed. For F5 install Microsoft's Python and Python Debugger extensions, open Run and Debug and select the desired configuration. For code completion select .edge\Scripts\python.exe as the vision interpreter. Use .edge for the camera-enabled dashboard and .venv for the standalone server.

On a fresh Windows machine run these commands from the extracted source folder first. This downloads the two pinned checkpoints. Do not load arbitrary .pt files.

```powershell
py -3.12 -m venv .edge
.\.edge\Scripts\python -m pip install -r vision/requirements.txt
.\.edge\Scripts\python vision/download.py
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

## 2. Check the camera and model files

Close other programs using the webcam. Open the privacy shutter. Run a five-frame test with no preview, recording or upload.

```powershell
.\.edge\Scripts\python vision/download.py
.\.edge\Scripts\python vision/monitor.py --source 0 --frames 5 --headless
```

Look for both verified model names, a camera resolution and `Frames processed: 5`. A zero count in an empty room is expected. A successful camera test only verifies the connection and inference pipeline.

## 3. Test live detection and tracking

Stop the dashboard camera first. Run one command at a time. Press **Q** before opening another camera process.

| Test | What to check |
|---|---|
| Chicken tracking | Point the camera at a flock. Green boxes should follow visible birds. Watch the track numbers when birds cross. |
| Egg detection | Try an empty tray first, then place one, two and three eggs inside the selected box. Check the yellow boxes and remove eggs one at a time. |
| Combined view | Position the camera so the nest and walking area are visible together. Check whether birds hiding eggs reduce the visible count. |

For a quick full-frame egg test, point the camera only at the tray and run the command below. This also runs bird detection. With --select-nest, drag a rectangle and press Enter. YOLO analyzes the whole image, then counts only eggs whose centers fall inside the blue rectangle. The blue outline itself is a selection, not a detection.

```powershell
.\.edge\Scripts\python vision/monitor.py --source 0
```

Choose Camera · birds only, Bird tracking video or Camera · select nest. The file prompt accepts a full path without quotes. Drag a rectangle over the interior of the nest and press Enter. Press Q in the preview to finish. If the camera fails, close other camera applications, check Windows camera access and try --source 1. The preview stays local unless --publish is explicitly selected.

```powershell
.\.edge\Scripts\python vision/monitor.py --source 0 --birds-only
.\.edge\Scripts\python vision/monitor.py --source "D:\Videos\coop.mp4" --select-nest --output review.mp4
.\.edge\Scripts\python vision/monitor.py --source 0 --select-nest
```

For an egg-only close-up photo omit --select-nest to use the whole frame. Never interpret the unrestricted egg detector on a general farm image as a production count. Use --nest X Y WIDTH HEIGHT to reuse the printed pixel coordinates if camera position and resolution stay fixed. Use --verbose for frame IDs. The preview is processed as quickly as the CPU allows. File processing can be slower than playback. Use a new output filename each time.

The initial bird detector is COCO YOLO11n and can detect other bird species. ByteTrack gives each visible bird a temporary number and a short motion trail. Numbers can change or be reused after overlap, exits and restarts. The egg detector uses [PoultryVision](https://huggingface.co/Williamsanderson/PoultryVision). Both pretrained models have AGPL licensing considerations. Review the terms before distribution or hosting. The download script restores weights separately. See [Ultralytics tracking](https://docs.ultralytics.com/modes/track/) and [training](https://docs.ultralytics.com/modes/train/).

## 4. Alternative standalone server for counts only

Skip steps 4 and 5 for the one-command dashboard. Use these steps for a separate camera worker with a selected nest.


The separate worker connects to the same authenticated app. In terminal 1 run the following and leave it running.

```powershell
.\.venv\Scripts\python start.py
```

Open http://127.0.0.1:8000/dashboard and enter the ADMIN_TOKEN from the private .env file created on first run. The DEVICE_TOKEN is only for hardware and the camera host. Keep .env private and restrict filesystem access. Use different random keys for each installation. Restart the server and update the devices after rotation. The local database is data/farm.db. Settings contains sign out. Browser sessions keep the admin key in session storage, so use a trusted device.

Register each hen using the uppercase hexadecimal UID printed by the RFID reader. For a desk test use H01, H02 and H03. Set alert thresholds for your shed. The supplied values are examples only. The site polls every 30 seconds when visible outside Settings. Alerts are in-app only.

## 5. Publish live counts

In terminal 2 run the camera command below. Select the nest and press Enter. Wait up to a minute, then refresh the dashboard and check **Camera observations** and **Event log**.

```powershell
.\.edge\Scripts\python vision/monitor.py --source 0 --select-nest --publish
```

Only the live webcam can publish. A recorded file is safe for offline testing. Press Q to release the camera and Ctrl+C in terminal 1 to stop the dashboard.

For a local camera the script reads DEVICE_TOKEN from .env automatically. Remote deployments require FARM_URL set to your HTTPS origin and DEVICE_TOKEN supplied to the camera host. A camera alone leaves the shed sensor status offline.

The current bird count and stable nest count appear under Camera observations and in the event log. The latest egg count must agree in four of five frames. Snapshots are uploaded about every 15 seconds. Counts disappear after 60 seconds without an update. No images are uploaded. Eggs hidden by birds can be missed. The daily estimate uses increases above the outstanding nest balance. The camera cannot identify which hen laid an egg. Hen records use separate manual confirmations.

## 6. Link permanent hen profiles

Use the separate camera worker in this section instead of the dashboard camera. Start the live server from step 4 first.

Match each visual marker number to a registered RFID UID. Test with cards before any animal trial. A marker must be visible inside exactly one bird box and mapped uniquely. The system does not infer identity while the marker is hidden. Use this command instead of the camera task for per-hen movement uploads.

From the project root, create the mapping before running the camera command below. Skip the copy if you already have a custom mapping.

```powershell
if (!(Test-Path vision/tags.json)) { Copy-Item vision/tags.example.json vision/tags.json }
.\.edge\Scripts\python -c "import cv2; a=cv2.aruco; cv2.imwrite('marker0.png',a.generateImageMarker(a.getPredefinedDictionary(a.DICT_4X4_50),0,400))"
.\.edge\Scripts\python vision/check.py
```

The example maps marker 0 to H01. Register H01 in the dashboard for a bench test. Print the marker with a white margin. In a real setup replace H01 with the registered RFID UID. The camera and reader report independently. An RFID read alone cannot identify a distant bird in the frame. Use supervised, animal-safe identification methods. Never assign a laying record solely because a bird was near an egg.

Run the following in terminal 2 after closing the earlier preview.

```powershell
.\.edge\Scripts\python vision/monitor.py --select-nest --publish --mapping vision/tags.json
```

## 7. One-command dataset update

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

## 8. Test the software before connecting hardware

```powershell
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python tests/live.py
.\.edge\Scripts\python vision/check.py
```

Chrome is required for tests/live.py and tests/browser.py. Both scripts use isolated temporary test data.

Before a supervised pilot, test network loss, power loss, stale sensor alerts, identity swaps, unknown tags, false alerts, feed mass variance, button lockout and database recovery. Keep a manual log for comparison. The container, hardware and trained model still need verification on the target installation.

## 9. Deploy the dashboard on a server if needed

Skip this step for a local camera demo. The ESP32 needs a reachable HTTPS endpoint. The address 127.0.0.1 on the ESP32 points to the board itself. The camera process runs on the machine attached to the webcam even when the server is remote.

Use a persistent disk and a single process. Do not use an ephemeral filesystem or multiple replicas. Install Docker Compose on the target host, copy the source without local data or secrets, then run from the project directory.

```sh
python3 start.py --keys-only
docker compose up -d --build
curl -fsS http://127.0.0.1:8000/health
docker compose ps
```

The container runs as UID 10001 and stores its database on the farmdata volume. Keep port 8000 bound to localhost. Point your DNS name at the host and configure a TLS reverse proxy such as Caddy with the following Caddyfile, replacing the hostname.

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

Test recovery on an isolated installation before going live. With the service stopped, restore a backup as farm.db into a fresh volume writable by UID 10001. Avoid mixing old WAL files with the backup. Raw readings and events are pruned after 90 days on new writes. The separate production ledger has no automatic expiry in persistent mode. Hen registrations and settings persist.

## 10. Connect the ESP32 and sensors

Install PlatformIO in the existing camera environment. Leave the feeder disabled during setup.

Use a classic ESP32 DevKit. The firmware uses DHT22 data GPIO27, HX711 DT 16 and SCK 17, MFRC522 SS 5 and RST 22 with SPI SCK 18, MISO 19, MOSI 23, servo signal 26, manual button GPIO32 to ground, optional raw gas input GPIO34. Check board-specific pin constraints. Use 3.3 V compatible signals, appropriate sensor conditioning and a separately rated servo supply with common ground. Verify your electronics with the motor disconnected first.

```powershell
.\.edge\Scripts\python -m pip install platformio==6.2.0
if (!(Test-Path firmware/src/farm_config.h)) { Copy-Item firmware/src/config.example.h firmware/src/farm_config.h }
.\firmware\build.ps1
```

On this PC .edge is already installed. The build helper resolves missing Windows assembler and linker names locally. On other platforms run pio run -d firmware. Edit the private farm_config.h with Wi-Fi, an HTTPS BASE_URL without trailing slash, DEVICE_TOKEN and your server's root CA certificate in PEM format. Keep it and compiled binaries private. Run .\firmware\build.ps1 -Upload only with the intended device connected. Monitor serial at 115200 baud. Check for HTTP 200. Internet time sync and a valid certificate are required.

Record the scale's empty raw count and count with a known mass. Set EMPTY_COUNTS and COUNTS_PER_KG using (loaded minus empty) divided by known kilograms. Rebuild and verify several masses. Missing values use null. Gas is optional raw ADC 0–4095, never a calibrated concentration or a safety alarm.

The servo is disabled by default. Verify a mechanically fail-closed gate, independent manual access to feed, physical stops and a power cut-off. Calibrate angles and pulse duration on an empty bench rig. Set ENABLE_FEEDER to 1 only under supervision. The default schedule is 08:00–08:04 IST once daily, configured at compile time. A local pushbutton requests a cycle. Both require a synchronized clock and share a one-hour lockout persisted before movement. A manual cycle can suppress the scheduled one. A reboot before time sync, jam, failed write or missed window can prevent dispensing. A cycle log only confirms a command. Check actual mass delivered. There is no jam detection or delivery guarantee. Network calls can interrupt RFID polling. Offline events are dropped. Never rely on this prototype as the only source of feed or monitoring.

## 11. Verify the integrated system

Check the dashboard sensor timestamp, scan a registered tag and check the event log. Compare the number of visible eggs with a manual count. Disconnect the camera and confirm the counts expire. Reconnect and verify recovery. Record mismatches before adjusting thresholds.

POST /api/readings and /api/events accept JSON with Authorization Bearer DEVICE_TOKEN. Use a distinct id for each packet, reused only on retries. The server records receipt time. Examples follow.

```json
{"id":"shed-001","temp":26.4,"humidity":62,"feed":3.5,"gas":null}
{"id":"camera-001","kind":"activity","tag":"H01","value":47}
{"id":"rfid-001","kind":"visit","tag":"H01"}
{"id":"camera-002","kind":"uncertain"}
{"id":"motor-001","kind":"cycle"}
```

Feed is remaining hopper mass in kg. Reads are checkpoint detections and can repeat. Per-hen eggs require manual confirmation. The last six hours are compared with the same window on up to five earlier days. Each valid hour needs ten activity packets. Four valid hours and three prior valid days are needed. Below 60% of mean baseline activity triggers Watch, combined with reads below 60% of their baseline triggers Inspect. These rules are unvalidated screening heuristics. Missing camera data, RFID outages, lighting and handling can distort them. Check the equipment and the animal before acting. No disease diagnosis is provided.

## 12. Troubleshooting

| Symptom | What to try |
|---|---|
| Port 8000 already in use | Open the existing dashboard. Stop it before restarting with different weights. |
| Missing Start camera button | Use the .edge launcher with --camera, open Overview on port 8000 and refresh with Ctrl+Shift+R. |
| Camera stops when switching tabs | Return to Overview and press Start camera. Background tabs stop capture intentionally. |
| Counter paused after collection | Show an empty area until a stable zero is observed. After an undo, show the corrected count or fewer. |
| No frames or camera busy | Close Teams, the Windows Camera app and other preview tasks. Check Windows Settings → Privacy & security → Camera and desktop app access. Try `--source 1` for a second camera. |
| Windows MSMF error | Restart the updated script. It disables MSMF hardware transforms for this process by default and tries DirectShow if the first frame fails. |
| No egg boxes | Check the selected area, lighting, focus and egg size. Test on the tray alone. Eggs centered inside a bird box are suppressed. |
| Wrong egg count | Clear clutter and tighten the nest rectangle. Raw preview counts can vary. Never sum the successive dashboard readings. |
| Preview is slow | Try `--birds-only` in the standalone preview. A smaller selection only filters the results. The CPU runs two detection passes in combined mode. |
| Unexpected bird IDs | Track numbers may change after overlap or restart. Use step 6 for confirmed identities. |
| Dashboard reports offline | Camera and shed sensor status are independent. Check port 8000, the camera task and the device key. |
| File or module missing | Open the correct root folder, check the interpreter path and repeat the relevant install commands from step 1. |
| Training refuses to run | Verify matching image and text filenames, both classes in both splits, valid boxes and no duplicate images. |

### What has been tested

The built-in BisonCam delivered live 640 × 480 frames to both models. Chrome sign-in, authenticated frame access, count logging and Stop camera passed an end-to-end check. No chickens or eggs were detected during this connection check. Live accuracy with real subjects, hardware integration and on-site performance remain to be measured.

The egg test used [Chicken eggs in nest by brittgow](https://commons.wikimedia.org/wiki/File:Chicken_eggs_in_nest_(4782183732).jpg), [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/), with prediction overlays added. A short moving crop of [Free range chicken flock](https://commons.wikimedia.org/wiki/File:Free_range_chicken_flock.jpg) tested tracking code only. Samples are excluded from the source package. A one-epoch synthetic fixture tested checkpoint generation only. The first shed checkpoint was later evaluated on the 20 pilot validation images. See the [results and limitations](SHED_TRAINING.md).
