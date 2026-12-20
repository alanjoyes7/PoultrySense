# PoultrySense

Monitor a poultry shed from a phone or computer. Detect birds and eggs, estimate production in one nest, log collections and review sensor readings.

[Website](https://poultrysense.onrender.com/) · [Dashboard](https://poultrysense.onrender.com/dashboard) · [Contribute clips](https://poultrysense.onrender.com/contribute) · [Colab notebook](PoultrySense_Colab.ipynb) · [Service health](https://poultrysense.onrender.com/health)

**Pilot status** · Check the camera against a hand count. The model has seen mostly small, speckled eggs and caged birds. It can miss white eggs, count background objects or confuse hands with birds. This is a learning project. Keep an independent farm log and supervise hardware.

| Task | Go to |
| --- | --- |
| Use the phone camera or grant access | [Camera and sign-in](#camera-and-sign-in) |
| Start the project in VS Code | [Local setup](#local-setup) |
| Add videos, check boxes, export a ZIP | [Build the dataset](#build-the-dataset) |
| Train in Google Colab | [Train on a GPU](#train-on-a-gpu) |
| Train offline, measure and install a model | [Test and replace the detector](#test-and-replace-the-detector) |
| Share videos, connect a camera or deploy | [Hosting and collaboration](#hosting-and-collaboration) |
| Study the system and find files | [How the parts fit](#how-the-parts-fit) |
| Troubleshoot | [Checks and common problems](#checks-and-common-problems) |

## Camera and sign-in

### Try a single egg

1. Open the [dashboard](https://poultrysense.onrender.com/dashboard) directly in Chrome or Safari over HTTPS. The public homepage shows an illustrative image.
2. Enter the farm owner's access key or a private camera pass. On your phone you can leave the laptop switched off.
3. In **Overview**, tap **Start camera** and allow camera permission. Wait for the model and runtime to load (about 22 MB initially). Switch to the rear camera if needed.
4. Turn on **Egg check** for a handheld trial. It shows possible eggs down to a 25% model score, hides bird detections and disables saving. A score is a model output, not a measured probability of correctness.
5. Put one egg on a dark, matte surface in diffuse light. Keep its whole outline visible, roughly one sixth of the picture height, away from glare and fingers. Move slowly, let focus settle and try a second distance. Compare an empty frame too.
6. Keep the screen awake and the dashboard visible. Leaving Overview, hiding the tab or pressing **Stop camera** stops capture. Video is processed on the device. The app only sends counts when the owner turns on saving. Uploading a recording is a separate action.

### Record production

- Turn off **Egg check**, fix the camera above **one** nest and start with an empty view. Drag a rectangle around the nest or choose **Use full frame**. The egg centre must lie inside the box.
- Enable **Save counts to farm** on one device only. Multiple people can preview, but simultaneous writers share a single ledger. The browser requires at least four consistent observations spanning two seconds. The normal thresholds are 60% for eggs and 36% for birds.
- If the visible count goes from 0 to 2, the ledger adds 2. If one egg is covered and then reappears, the balance remains 2. A new high of 3 adds 1. An underestimated or inflated count can still make the ledger wrong.
- Remove all the eggs and tap **Collect eggs**. The collection reduces the nest balance and keeps today's production. Leave the empty nest visible until counting resumes. **Undo last increase** corrects a false increase.
- **Egg history** shows estimated production, collections and recent actions. Days use IST (UTC+05:30). Hosted summaries may take about 15 seconds to refresh.
- **My flock** registers and removes tagged hens. **Event log** shows observations. **Settings** controls thresholds, camera passes, contributions and farm reset. Reset clears farm records and restores defaults. It leaves access keys, demo requests, shared files, videos and training models intact. Revoke invitations separately.

### Who gets access?

| Credential | Purpose |
| --- | --- |
| Owner access key, `ADMIN_TOKEN` | Manage the farm, invitations and reporting. Keep private. |
| Camera pass | Preview detection on the guest's own device for seven days. No farm data or count writes. |
| Upload code | Submit videos via the contributor page. |
| Training code | Download the dataset and notebook when enabled by the owner. |
| `DEVICE_TOKEN` | Authorize sensor or Python worker packets. Never send it to a browser guest. |

Guests use **Request access** on the login page. The owner opens **Settings → Demo requests**, verifies the contact, selects **Grant camera access** and copies the one-time display of the invitation. Send it privately. No email is sent automatically. Replacing or revoking a pass, or deleting its request, blocks future access. Active guest pages recheck periodically. Downloaded model copies cannot be recalled. Sign out on shared devices.

## Local setup

All commands below are **PowerShell** commands run from the project root. If this is an existing installation, keep the current environment, private keys and dataset.

```powershell
Set-Location 'D:\Mini Project'
.\.edge\Scripts\python start.py
```

Open [localhost dashboard](http://127.0.0.1:8000/dashboard). Use the value of `ADMIN_TOKEN` from your private `.env` file. Stop the server with **Ctrl+C** before running another command on the same port. The local version defaults to SQLite in `data/farm.db`. Its records are separate from the hosted farm.

### Fresh Windows installation

Install Git, Python 3.12 and VS Code with the Python extension. Clone the repository if you do not already have it.

```powershell
git clone https://github.com/alanjoyes7/PoultrySense.git
Set-Location PoultrySense
py -3.12 -m venv .edge
.\.edge\Scripts\python -m pip install --upgrade pip
.\.edge\Scripts\python -m pip install -r vision/requirements.txt
.\.edge\Scripts\python vision/download.py
.\.edge\Scripts\python start.py --keys-only
code .
```

In VS Code select **Python → Select Interpreter** and choose `.edge\Scripts\python.exe`. The commands use that interpreter explicitly. The download helper checks the hashes of the baseline bird and egg models. The browser ONNX file is tracked. Source video, custom PyTorch checkpoints, database and training dataset are private and must be restored separately on a fresh PC.

| Command | Purpose |
| --- | --- |
| `.\.edge\Scripts\python start.py` | Local dashboard with the same browser detector as the hosted site. |
| `.\.edge\Scripts\python start.py --camera` | Server webcam, Python tracking and automatic local reporting with the two baseline models. |
| `.\.edge\Scripts\python start.py --camera --weights models/shed-v2.pt` | Python camera with this machine's new custom checkpoint. |
| `.\.edge\Scripts\python start.py --port 8001` | Use a different port if 8000 is busy. Open the matching dashboard URL. |
| `Invoke-RestMethod http://127.0.0.1:8000/health` | Check storage connectivity. |
| `git status --short` | Inspect changes before committing. |

FastAPI serves HTML, CSS, JavaScript and API routes together. No separate frontend process is needed. The launcher binds to the local computer. Use the hosted HTTPS URL on your phone.

## Build the dataset

### What is in this release?

22 video files represented 16 unique recordings after byte-level duplicate checks. Sampling produced 144 distinct frames. The current **PoultrySense-Shed.zip** contains 118 labelled frames from 14 recordings. 26 crowded, obscured or ambiguous frames remain outside the export for review. Some boxes are approximate. Check the gallery before relying on fine-grained measurements.

| Split | Frames | Bird boxes | Egg boxes | Use |
| --- | ---: | ---: | ---: | --- |
| Train | 82 | 241 | 172 | Learn weights |
| Validation | 25 | 61 | 56 | Select a checkpoint and thresholds |
| Test | 11 | 48 | 35 | Report final performance |
| Total | 118 | 350 | 263 | Labelled export |

Each source recording stays in one split. The old mixed `egg1` frames now all belong to training. The test set contains two separate clips. The split is by recording, with similar tabletop egg scenes in validation and test. Some clips show similar locations, so these results do not establish performance on another farm. For a future final evaluation, reserve new footage from a different recording session.

### Add recordings

1. Record short steady clips at the distance and angle you will use. Include empty nests, single white and brown eggs, more than one egg, shadows, partly covered eggs, hens and confusing objects. Include hands without eggs if the camera will see them. Avoid identifiable people and private audio.
2. Copy original videos into `videos\` and wait for copying to finish. Supported extensions are MP4, MOV, MKV, AVI, M4V and WebM, subject to local decoding support.
3. For explicit assignment use `videos\train\` or `videos\val\`. For loose files, every fifth new unique recording goes to validation. `videos\test\` reserves **new** clips for independent manual testing and skips automatic import. The existing labelled test set is under `shed_dataset\images\test\`. Moving an already imported video does not undo its prior use.
4. Run the following commands in order. The first prints the plan. The second samples one frame every three seconds by default, proposes boxes and opens the label editor.

```powershell
.\.edge\Scripts\python vision/update_dataset.py --dry-run
.\.edge\Scripts\python vision/update_dataset.py
```

The importer records SHA-256 fingerprints in `shed_dataset/imports.json`. An identical renamed file is skipped. Re-encoded copies can have new fingerprints. Keep related clips from the same recording session together. Back up the entire dataset directory, including imports, image files and labels. For this working copy, 26 frames remain pending. Use the labelled-only export below if you want to keep them out of training.

### Review boxes

Use **0 = bird** and **1 = egg**. Draw one tight rectangle around each visible object. Avoid inventing hidden outlines or accepting a frame as empty when the model missed objects.

| Action | Key |
| --- | --- |
| Choose bird or egg | C or E |
| Add a box | Left-drag |
| Remove a box | Right-click inside it |
| Undo most recent box | U |
| Save current labels | S |
| Confirm genuinely empty frame | N with no boxes |
| Leave undecided | Space |
| Exit and resume later | Q |

```powershell
# Prepare only, without opening the editor
.\.edge\Scripts\python vision/update_dataset.py --prepare-only

# Alternative for future footage, use your trusted model for new proposals
.\.edge\Scripts\python vision/update_dataset.py --prepare-only --weights models/shed-v2.pt

# Resume pending labels, or inspect saved labels with backups
.\.edge\Scripts\python vision/annotate.py --dataset shed_dataset
.\.edge\Scripts\python vision/annotate.py --dataset shed_dataset --review

# Export only existing labels while skipping pending frames
.\.edge\Scripts\python vision/export_shed.py --labelled-only
Start-Process .\shed_dataset\review.html
```

The regular update exports when every pending frame is labelled. The labelled-only command deliberately excludes pending images. Inspect the gallery and `manifest.csv` to see exactly what was included. Green boxes indicate birds and gold boxes indicate eggs. Images and labels share a stem. Each YOLO line contains class, centre x, centre y, width and height, normalized to the image. The experimental draft option includes unverified predictions. Use **PoultrySense-Shed.zip** for Colab.

## Train on a GPU

Use [Google Colab](https://colab.research.google.com/) and the [project notebook](PoultrySense_Colab.ipynb). Both files for this run are in the project root. The dataset ZIP is intentionally excluded from Git.

1. Choose **File → Upload notebook** and open `PoultrySense_Colab.ipynb`.
2. Choose **Runtime → Change runtime type → GPU**. Select a free GPU if available. Check the [Colab FAQ](https://research.google.com/colaboratory/faq.html) for allocation limits. The notebook stops when no GPU is available.
3. Connect and run each cell in order using **Shift+Enter**. The first cells install dependencies and print the accelerator. Restart the runtime if the installer requests it.
4. At the upload prompt choose only **PoultrySense-Shed.zip**. Do not upload `.env`, your whole repository or raw videos. Wait for the split counts. For this release expect **82 / 25 / 11**.
5. Inspect the sample boxes. Correct significant errors locally and rebuild the ZIP before continuing.
6. Run training. The notebook fine-tunes YOLO11n with 416-pixel inputs, batch 8, up to 60 epochs and early stopping. If GPU memory runs out, try batch 4 or 2. It starts from the general pretrained checkpoint using all exported training examples.
7. Download `candidate.pt` when prompted. Inspect validation precision, recall and prediction examples. A larger mAP alone does not guarantee fewer counting mistakes.
8. Run final evaluation and export after choosing the model. Save `PoultrySense-results.zip` before the runtime closes. It includes `candidate.pt`, `candidate.onnx`, metrics and plots. Keep these private because plots can contain footage.
9. Extract the result to a new folder. If your browser renamed the ZIP, adjust the source path.

```powershell
Expand-Archive "$HOME\Downloads\PoultrySense-results.zip" -DestinationPath .\runs\colab-candidate
```

## Test and replace the detector

Only load checkpoints you created or trust. Training and deploying are separate steps.

```powershell
# Compare candidates on validation first
.\.edge\Scripts\python vision/evaluate.py --weights models/shed-v2.pt
.\.edge\Scripts\python vision/evaluate.py --weights runs/colab-candidate/candidate.pt

# Check a separate new video without publishing anything (replace filename)
.\.edge\Scripts\python vision/monitor.py --weights runs/colab-candidate/candidate.pt --source "videos/test/new-clip.mp4" --conf 0.36

# Optional live Python webcam test. Draw a nest and press Enter. Q exits.
.\.edge\Scripts\python vision/monitor.py --weights models/shed-v2.pt --source 0 --select-nest --conf 0.36

# Final evaluation on the labelled test set
.\.edge\Scripts\python vision/evaluate.py --weights runs/colab-candidate/candidate.pt --split test
```

The evaluation script uses the ZIP directly, square 416-pixel preprocessing and one match per ground-truth box at IoU ≥ 0.5. Compare models on validation. Repeatedly tuning on the test score makes it less useful as an independent check.

**Local training option** · For an existing dataset with pending labels, extract the curated ZIP to a fresh folder first. The command regenerates a local YAML path. CPU training can be slow.

```powershell
Expand-Archive .\PoultrySense-Shed.zip -DestinationPath .\runs\labelled
.\.edge\Scripts\python vision/train.py --dataset runs/labelled --check
.\.edge\Scripts\python vision/train.py --dataset runs/labelled --epochs 30 --size 416 --batch 4
```

### Current model and limitations

The local pilot used YOLO11n at 416 px, batch 8, frozen first 10 layers, AdamW and seed 17. Training stopped at epoch 20 of 22 and kept epoch 12. The best validation mAP50 was 0.618. The current PyTorch checkpoint is `models/shed-v2.pt` on the training PC. The older `models/shed-best.pt` is separate. The web service loads **models/shed-best.onnx**.

| Held-out class | Matched | Missed | Extra | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| Bird | 15 | 33 | 41 | 26.8% | 31.2% |
| Egg | 28 | 7 | 1 | 96.6% | 80.0% |

These are frame-level measurements against approximate labels on **11 frames**. They do not measure unique birds, daily production or performance on all phones. False bird detections are common. Prioritize more independent, carefully labelled clips and negative examples before automating decisions.

### Switch the web model

1. Confirm the candidate uses class 0 bird, class 1 egg, fixed input `[1,3,416,416]` and raw output `[1,6,3549]`. The supplied notebook checks output dimensions. Replacing a PyTorch file alone does not update the site.
2. With a clean Git working tree and the old browser model backed up, copy the new export. Test on localhost using the browser camera.

```powershell
Copy-Item models/shed-best.onnx runs/colab-candidate/previous.onnx
Copy-Item runs/colab-candidate/candidate.onnx models/shed-best.onnx
.\.edge\Scripts\python start.py
```

3. Compare egg, empty-nest and crowded scenes. Stop the server. If worse, copy `previous.onnx` back. If better, commit the tracked browser model.

```powershell
git add -- models/shed-best.onnx
git diff --cached --stat
git commit -m "Update validated browser detector"
git push origin main
```

4. In Render open the web service and choose **Manual Deploy → Deploy latest commit** if automatic deploys are off. Wait for Live, reload the dashboard and retest. Keep the previous version for rollback.

## Hosting and collaboration

The website, dashboard and API share one Docker image. The current hosted app uses MongoDB Atlas for farm data and GridFS for uploads. The local default uses SQLite. A free service can take time to wake after inactivity.

- **Receive clips** · Settings → Video contributions → Start sharing. Send the contributor link and upload code privately. Cloud uploads accept MP4 or MOV up to 24 MiB each. Refresh the inbox, download trusted clips, inspect and copy them to `videos\`. Keep a verified backup before deleting remote copies.
- **Invite a trainer** · Upload the labelled ZIP under Settings, enable training downloads and send the separate training code. The hosted archive limit is 48 MiB and the app's combined media limit is 200 MiB. Stop sharing or disable downloads when done.
- **Local sharing** · The optional local tunnel uses `cloudflared` on PATH or in `.local\cloudflared.exe`. The laptop must stay online. Only approve clips you trust.
- **Deploy your own instance** · Connect the private repository to a Render Docker web service. Set distinct random alphanumeric `ADMIN_TOKEN` and `DEVICE_TOKEN` values of at least 32 characters. Set `MONGODB_URI` privately. Grant the app database user `readWrite` on `poultrysense` only, allow the service's outbound networks in Atlas and keep credentials out of Git. Use `/live` for liveness and `/health` for database connectivity.
- **Local Docker** · With private keys in `.env`, run `docker compose up --build` and later `docker compose down`. The named volume keeps local farm records. Browser inference is available without exposing the laptop webcam to Docker.

To report counts to the original hosted farm from a separate Python camera worker, first verify the HTTPS origin and matching device credential. Use this only for a real nest. It writes to the shared ledger.

```powershell
$env:FARM_URL = 'https://poultrysense.onrender.com'
$env:DEVICE_TOKEN = ((Get-Content .env | Where-Object { $_ -match '^DEVICE_TOKEN=' }) -split '=', 2)[1].Trim()
.\.edge\Scripts\python vision/monitor.py --weights models/shed-v2.pt --source 0 --select-nest --publish
Remove-Item Env:DEVICE_TOKEN, Env:FARM_URL
```

## How the parts fit

| Path | Responsibility |
| --- | --- |
| `app.py`, `start.py` | FastAPI routes, authentication, local SQLite, counters and local startup |
| `mongo_store.py`, `cloud_media.py`, `sharing.py` | Atlas persistence, cloud media, invitations and optional local sharing |
| `static/landing.*`, `static/index.html`, `static/app.js`, `static/style.css` | Public site, sign-in, navigation, flock and settings |
| `static/mobile.js`, `static/detector.mjs`, `static/ort/` | Browser camera, image padding, ONNX Runtime Web worker and duplicate-box suppression |
| `static/camera.js`, `static/production.js` | Python preview bridge, nest selection, totals, graphs and collection actions |
| `static/contribute.*`, `static/sharing.js` | Guest uploads, training downloads and owner inbox |
| `vision/update_dataset.py`, `extract.py`, `auto_label.py`, `annotate.py` | Recording fingerprints, frame sampling, draft boxes and review |
| `vision/export_shed.py`, `train.py`, `evaluate.py`, `PoultrySense_Colab.ipynb` | Gallery, validation, ZIP packaging, training and evaluation |
| `vision/monitor.py`, `live.py`, `worker.py` | Python YOLO, ByteTrack, camera lifetime and optional marker reporting |
| `models/`, `videos/`, `shed_dataset/`, `runs/`, `data/` | Models, original footage, labelled data, experiment outputs and local farm storage |
| `firmware/`, `tests/`, `.vscode/` | ESP32 prototype, checks and VS Code run tasks |

The browser processes each frame independently. Python ByteTrack IDs are temporary. For persistent identity map printed ArUco markers to registered tags in a private copy of `vision/tags.example.json` named `vision/tags.json`. Test with `.\.edge\Scripts\python vision/check.py`. RFID feeder visits and visible camera counts are separate observations.

### Optional hardware

Install PlatformIO in the Python environment, copy `firmware/src/config.example.h` to `firmware/src/farm_config.h` and supply private Wi-Fi settings, HTTPS base URL, root certificate and device token. Use `.\firmware\build.ps1` to build and add `-Upload` only with the intended board connected. The source defines pins for DHT22, HX711, RFID, optional raw gas input and a feeder servo. Calibrate the scale using empty counts and a known mass. The gas reading is raw ADC. Keep the feeder disabled during setup. Verify independently on a disconnected bench rig and retain manual feeding. A logged cycle cannot prove feed delivery.

## Checks and common problems

```powershell
.\.edge\Scripts\python -m pip install -r requirements-dev.txt
.\.edge\Scripts\python -m pytest -q
.\.edge\Scripts\python tests/dataset_update.py
.\.edge\Scripts\python tests/live.py
.\.edge\Scripts\python tests/cloud_browser.py
.\.edge\Scripts\python tests/mobile.py
.\.edge\Scripts\python tests/browser.py
```

Browser tests require Chrome. The mobile test uses a simulated camera. `tests/webcam.py` is an optional physical webcam check. Run tests in a separate shell without production database variables.

| Symptom | What to check |
| --- | --- |
| Camera unavailable | Allow permission in the browser and OS, close other camera apps and use HTTPS or localhost. |
| Egg missed | Try Egg check, reset the nest region, remove glare, vary distance and collect similar labelled footage. |
| Birds reported in an empty room | Treat bird numbers as experimental. Collect genuinely empty examples and review false detections. |
| Video visible but no history | Check owner access, saving switch, active nest, network, stable counts and collection pause. Egg check always stays private. |
| Sensors offline | The server has no recent sensor packet. Camera inference can still work. |
| ZIP unchanged | Review skipped frames or explicitly run the labelled-only export. Training never runs automatically after uploading. |
| Upload or training fails | Check invitation code, storage, file format, GPU allocation and label validation. Restore the complete dataset backup if the import index is missing. |
| Site still shows the previous detector | Check the deployed commit, restart the camera and reload the tab. Ensure the tracked ONNX model was updated. |

Keep recordings, local databases, training archives, API keys, device configuration and training outputs out of commits. Check model and runtime licensing before wider distribution.
