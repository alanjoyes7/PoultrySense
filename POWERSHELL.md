# PoultrySense PowerShell reference

In VS Code open **Terminal → New Terminal → PowerShell**. Run individual commands as needed. Lines starting with `#` explain their purpose. Choose one server mode and one camera owner. Skip installation on this configured laptop.

```powershell
# Enter the project and confirm the working directory
Set-Location 'D:\Mini Project'
Get-Location
# List available recordings and checkpoints
Get-ChildItem videos -File
Get-ChildItem models -File
# Check installation and show all supported options
Test-Path .\.edge\Scripts\python.exe
.\.edge\Scripts\python --version
.\.edge\Scripts\python start.py --help
.\.edge\Scripts\python vision/monitor.py --help
```

## Run and stop the dashboard

```powershell
# Normal local dashboard with persistent records and webcam controls
.\.edge\Scripts\python start.py --camera
```

Leave this terminal running. In another terminal you can check the service and open the browser.

```powershell
Invoke-RestMethod 'http://127.0.0.1:8000/health'
Start-Process 'http://127.0.0.1:8000/dashboard'
# Find the process occupying port 8000 if startup fails
Get-NetTCPConnection -LocalPort 8000 -State Listen | Select-Object LocalPort,OwningProcess
```

Enter the value of `ADMIN_TOKEN` from your private `.env`. Click **Overview → Start camera**. Confirm the model name and select the nest. Stop capture before switching programs. **Ctrl+C** stops the server. Records persist in `data/farm.db`. **Q** exits an OpenCV preview.

### Same dashboard with different model weights

Stop the existing server first. Select one model command. The port and database stay the same.

```powershell
# First experimental model, poor accuracy
.\.edge\Scripts\python start.py --camera --weights models/shed-best.pt
# Only after downloading the second checkpoint
.\.edge\Scripts\python start.py --camera --weights models/shed-v2.pt
# Optional on a fresh PC if cloudflared is missing
winget install --id Cloudflare.cloudflared --exact
```

Use **Settings → Video contributions → Start sharing** to generate the temporary upload link. Follow [the sharing procedure](README.md) for the two invitation codes. Use **Settings → Reset farm records** and type `RESET` to clear the farm. The models, recordings, access keys and reviewed examples stay intact.

## Preview a camera, photo or video without the dashboard

```powershell
# Verify checksums and download missing default weights
.\.edge\Scripts\python vision/download.py
# Open camera 0 briefly without a preview window
.\.edge\Scripts\python vision/monitor.py --source 0 --frames 5 --headless
# Drag a nest rectangle and press Enter
.\.edge\Scripts\python vision/monitor.py --source 0 --select-nest
# Track birds only and print IDs per frame
.\.edge\Scripts\python vision/monitor.py --source videos/shed4.mp4 --birds-only --verbose
# Compare the same file using default detectors and the first shed model
.\.edge\Scripts\python vision/monitor.py --source videos/egg1.mp4
.\.edge\Scripts\python vision/monitor.py --source videos/egg1.mp4 --weights models/shed-best.pt
# Inspect one validation image
.\.edge\Scripts\python vision/monitor.py --source shed_dataset/images/val/egg1_0000000.jpg
# Save an annotated copy with an unused output name
.\.edge\Scripts\python vision/monitor.py --source videos/shed4.mp4 --frames 60 --output preview01.mp4 --fps 5 --headless
```

| Option | Meaning |
|---|---|
| `--source 1` | Try another camera index. Use a file path for direct playback. |
| `--nest 100 80 300 200` | Left, top, width and height in pixels. Substitute your printed values. |
| `--conf 0.30 --egg-conf 0.60` | Default thresholds. Lower values may produce false positives. |
| `--fps 5` | Saved playback rate. `--frames` limits processed frames. |
| `--mapping vision/tags.json` | Match marker numbers to registered tags in the standalone worker. |

## Update the dataset in one command

Put new recordings in `videos`. The optional `videos/train` and `videos/val` subfolders pin a whole session to a split. Reserve `videos/test` for unseen recordings. See [training details](SHED_TRAINING.md).

```powershell
# Recommended. Import, propose, review, validate, export. Repeat to resume.
.\.edge\Scripts\python vision/update_dataset.py
```

Choose optional modes individually. Choose the interval and weights **before** the first import of a batch.

```powershell
# Preview new video assignments without writing files
.\.edge\Scripts\python vision/update_dataset.py --dry-run
# Sample every 6 seconds for long recordings and pause before review
.\.edge\Scripts\python vision/update_dataset.py --seconds 6 --prepare-only
# Optional unattended experiment with machine suggestions, separate output
.\.edge\Scripts\python vision/update_dataset.py --draft
# Use an improved trusted checkpoint for future proposals once available
.\.edge\Scripts\python vision/update_dataset.py --weights models/shed-v2.pt
# Show supported switches
.\.edge\Scripts\python vision/update_dataset.py --help
```

`--prepare-only` creates no ZIP. `--draft` only creates PoultrySense-Draft.zip if pending training images have boxes. It excludes pending validation and empty proposals. Use the normal command to review saved drafts. Existing suggestions do not change when you change weights.

```powershell
# See which recordings were imported
Get-Content -Raw shed_dataset/imports.json
# Edit saved labels, then run the normal update to rebuild the ZIP
.\.edge\Scripts\python vision/annotate.py --review
# Validate the dataset independently
.\.edge\Scripts\python vision/train.py --check
# Inspect the last successful export and count examples per recording
Start-Process '.\shed_dataset\review.html'
Import-Csv shed_dataset/manifest.csv | Group-Object split,recording | Select-Object Count,Name
# Save a version before the next experiment, if needed
Copy-Item PoultrySense-Shed.zip ("Shed-backup-{0}.zip" -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
Get-FileHash .\PoultrySense-Shed.zip -Algorithm SHA256
# Check the importer in a disposable directory without training
.\.edge\Scripts\python -B tests/dataset_update.py
```

## Train and compare

Use [PoultrySense_Retry.ipynb](PoultrySense_Retry.ipynb) in Colab for GPU training. These local alternatives use different settings and can be slow on a CPU.

```powershell
# Short local pipeline test
.\.edge\Scripts\python vision/train.py --dataset shed_dataset --epochs 2 --size 416 --batch 2
# Longer local run
.\.edge\Scripts\python vision/train.py --dataset shed_dataset --epochs 50 --size 640 --batch 4
# Locate local checkpoints
Get-ChildItem runs\poultry -Recurse -Filter best.pt
# Copy your own separately downloaded Colab model only if the name is unused
if (!(Test-Path models/shed-v2.pt)) { Copy-Item "$HOME\Downloads\shed-v2.pt" models/shed-v2.pt }
# Compare checkpoints on the same unseen video, replacing the example filename
.\.edge\Scripts\python vision/monitor.py --source videos/test/day11_test.mp4 --weights models/shed-best.pt
.\.edge\Scripts\python vision/monitor.py --source videos/test/day11_test.mp4 --weights models/shed-v2.pt
```

## Optional separate camera worker

```powershell
# Terminal 1, server without camera controls
.\.venv\Scripts\python start.py
```

```powershell
# Terminal 2, send live counts to the server
.\.edge\Scripts\python vision/monitor.py --source 0 --select-nest --publish
```

For tagged activity, exit the preview first. Edit the mapping to match your registered tags. See [README2 step 6](README2.md) for markers.

```powershell
if (!(Test-Path vision/tags.json)) { Copy-Item vision/tags.example.json vision/tags.json }
.\.edge\Scripts\python vision/check.py
.\.edge\Scripts\python vision/monitor.py --select-nest --publish --mapping vision/tags.json
```

## Fresh installation and tests

```powershell
# Set up Python environments on a new Windows PC
py -3.12 -m venv .edge
.\.edge\Scripts\python -m pip install -r vision/requirements.txt
.\.edge\Scripts\python vision/download.py
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
# Create missing keys without launching the server
.\.venv\Scripts\python start.py --keys-only
# Run API tests, authenticated browser checks in Chrome and marker checks
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python tests/live.py
.\.edge\Scripts\python vision/check.py
```

The basic server only needs `requirements.txt`. Keep your custom weights, source recordings and annotations when moving machines.

## Optional deployment and hardware

Read [README2 steps 9–11](README2.md) first. Docker uses persistent storage and port 8000. Stop the local server before starting it.

```powershell
# Start containers, inspect status and logs, then stop while keeping data
docker compose up -d --build
docker compose ps
Invoke-RestMethod 'http://127.0.0.1:8000/health'
docker compose logs --tail 40 farm
docker compose down
```

```powershell
# Install PlatformIO once and prepare private settings
.\.edge\Scripts\python -m pip install platformio==6.2.0
if (!(Test-Path firmware/src/farm_config.h)) { Copy-Item firmware/src/config.example.h firmware/src/farm_config.h }
# Edit the configuration and leave the feeder disabled before building
.\firmware\build.ps1
# Only for your intended connected ESP32. Replaces installed firmware.
.\firmware\build.ps1 -Upload
```

Keep credentials, configured firmware, recordings, databases and model archives private.
