# PoultrySense project structure

## Public website

- `static/landing.html` defines the homepage at `/`. Sign in opens the original `static/index.html` dashboard at `/dashboard`.
- `static/landing.css` handles responsive layouts, focus styles and reduced motion. `static/fonts/` includes Inter and JetBrains Mono with their licenses.
- `static/coop.webp` is an AI-generated illustration of a camera view. It is excluded from training.
- `static/landing.js` controls the sample overlays, workflow previews, menu, dialogs, copy button and contact form.
- `app.py` stores demo requests in SQLite or MongoDB. The public form can submit contacts. Only the authenticated dashboard in `static/app.js` can read or delete them through the API.

## Hosted deployment

- [CLOUD.md](CLOUD.md) explains the hosted URL, roles, media budget and remote camera workflow.
- [mongo_store.py](mongo_store.py) saves farm documents to Atlas, applies collection and undo transactions, and calculates dashboard summaries.
- [cloud_media.py](cloud_media.py) stores private videos and training archives in GridFS and manages invitation codes.
- [tests/cloud_browser.py](tests/cloud_browser.py) checks the hosted owner and mobile invitation flow with simulated storage, including upload, download and revocation.
- [tests/test_mongo.py](tests/test_mongo.py) tests the hosted routes with a simulated database. Verify connectivity and replica-set transactions on the live service separately.

## Start here

[Study the pipeline](STUDY_GUIDE.md) · [Run PowerShell commands](POWERSHELL.md) · [Add recordings and train](SHED_TRAINING.md)

Use this guide to find the code behind a feature. For installation, commands and troubleshooting, open [README2.md](README2.md). All paths below start at `D:\Mini Project`.

## How the pieces fit together

1. [start.py](start.py) reads the startup options and launches the local server. With `--camera`, it enables the webcam controls.
2. [app.py](app.py) serves the dashboard from [static/](static/) and handles sign-in, API requests and database operations.
3. When you click **Start camera**, [static/camera.js](static/camera.js) asks [vision/live.py](vision/live.py) to start the webcam. [vision/monitor.py](vision/monitor.py) runs the detectors, tracks birds and draws boxes.
4. The browser displays the latest annotated frame. Stable counts go to `app.py`, which calculates the increase over the uncollected nest balance. [static/production.js](static/production.js) displays those totals and handles collection and corrections.
5. The optional ESP32 runs [firmware/src/main.cpp](firmware/src/main.cpp) independently. It sends readings and events to the API. The webcam can run without it.

## Where to make a change

| Goal | Start here |
|---|---|
| Change page layout, colours or mobile styling | `static/index.html`, `static/style.css` |
| Change hen registration, removal or profile displays | `static/app.js` and the matching routes in `app.py` |
| Adjust detection thresholds or tracking | `vision/monitor.py` |
| Change how long a count must remain stable | `StableCount` in `vision/monitor.py` and `Camera.capture` in `vision/live.py` |
| Change production calculations or the daily cutoff | `observe_eggs`, `egg_summary` and `FARM_TZ` in `app.py` |
| Change egg charts or collection prompts | `static/production.js` |
| Train a model with your own footage | `vision/update_dataset.py` coordinates the local tools, then `PoultrySense_Retry.ipynb` runs in Colab |
| Change feeder wiring or schedules | `firmware/src/main.cpp` and your private `firmware/src/farm_config.h` |

## Files in the project root

| File | Purpose |
|---|---|
| [start.py](start.py) | Local launcher. Creates missing access keys, configures local contribution controls and starts Uvicorn. |
| [sharing.py](sharing.py) | Runs an isolated temporary contribution server and cloudflared process. The owner controls the link, codes, downloads and pending uploads through authenticated routes. |
| [app.py](app.py) | FastAPI backend. Defines the SQLite tables, API routes, device and administrator permissions, hen records, behaviour rules, alerts and egg history. |
| [requirements.txt](requirements.txt) | Python packages for the dashboard server. |
| [requirements-dev.txt](requirements-dev.txt) | Server packages plus pytest, HTTPX and Playwright for automated tests. |
| [Dockerfile](Dockerfile) | Builds the server image with the dashboard and a health check. The webcam worker runs separately from this image. |
| [compose.yaml](compose.yaml) | Starts the Docker service, passes in access keys, maps the local port and mounts persistent storage. |
| [.dockerignore](.dockerignore) | Limits what is sent to the Docker build, excluding local secrets, model weights and training data. |
| [.gitignore](.gitignore) | Excludes local environments, credentials, generated files and datasets from normal Git tracking. Check what you share separately when creating a ZIP. |
| `.env` | Private local access keys. `ADMIN_TOKEN` signs you in and `DEVICE_TOKEN` authenticates devices. Keep this file out of screenshots, repositories and shared archives. |
| [README.md](README.md) | General setup and operating notes. |
| [README2.md](README2.md) | Main step-by-step guide, current capabilities, pending work, testing and troubleshooting. |
| [VISION.md](VISION.md) | Computer vision guide covering webcam options, video files, visual markers and training. |
| [SHED_TRAINING.md](SHED_TRAINING.md) | Original split, video intake, keyboard controls, Colab workflow, first results and evaluation. |
| [POWERSHELL.md](POWERSHELL.md) | Windows command reference for setup, operation, testing and training. |
| [STUDY_GUIDE.md](STUDY_GUIDE.md) | Worked examples, algorithms, results, limitations and viva questions. |
| [PoultrySense_Colab.ipynb](PoultrySense_Colab.ipynb) | Original training recipe. Downloads shed-best.pt and PoultrySense-results.zip. Keep for reproducibility. |
| [PoultrySense_Retry.ipynb](PoultrySense_Retry.ipynb) | Next experiment with slower updates, longer patience and per-class checks at dashboard thresholds. Expected downloads are shed-v2.pt and PoultrySense-results-v2.zip. |
| [PoultrySense-Shed.zip](PoultrySense-Shed.zip) | Replaceable Colab input built from reviewed pairs, manifest and portable YAML. Never upload the results ZIP as training data. |
| `PROJECT_STRUCTURE.md` | This map of the project. |

## static/ — browser dashboard

| File | Purpose |
|---|---|
| [index.html](static/index.html) | Page structure, navigation, sign-in form, camera canvas, egg panels and dialogs. |
| [style.css](static/style.css) | Layout, typography, colours, buttons, tables and responsive behaviour. |
| [app.js](static/app.js) | Loads farm data, displays the overview, flock, event log and settings, and shows the configured webcam model and handles sign-in, hen actions and confirmed farm reset. |
| [sharing.js](static/sharing.js) | Invitation controls, inbox approvals and training download permissions in Settings. |
| [contribute.html](static/contribute.html), [contribute.js](static/contribute.js) | Friends’ page for sending videos and downloading the notebook and reviewed ZIP using separate role codes. |
| [camera.js](static/camera.js) | Starts and stops the local camera, draws received frames and sends your selected nest rectangle to the server. |
| [production.js](static/production.js) | Refreshes production totals, draws the 7-day and 30-day graphs and sends collection or undo requests. |

## vision/ — detection and training

| File | Purpose |
|---|---|
| [live.py](vision/live.py) | Connects the detector to the local dashboard. Manages the camera thread, latest frame, selected area and stable count reporting. |
| [monitor.py](vision/monitor.py) | Main detection pipeline for webcams, images and videos. Runs YOLO and ByteTrack, draws tracks and filters egg detections by their centre. Also supports standalone previews. |
| [worker.py](vision/worker.py) | Shared webcam opening, ArUco marker matching and movement calculations. Can also run as a separate marker-based activity worker. |
| [tags.example.json](vision/tags.example.json) | Example mapping from printed marker numbers to registered hen tags. Copy to `vision/tags.json` before customising. |
| [download.py](vision/download.py) | Downloads missing pretrained checkpoints and verifies their SHA-256 checksums. |
| [update_dataset.py](vision/update_dataset.py) | One-command importer. Plans recording assignments, skips known videos and repeated frames, requests proposals and review, then publishes a validated ZIP. Optional draft mode uses temporary machine labels. |
| [extract.py](vision/extract.py) | Samples frames from a recording into a training or validation folder. |
| [auto_label.py](vision/auto_label.py) | Generates JSON suggestions using default detectors or a trusted two-class checkpoint. Skips existing drafts and normally skips reviewed frames. |
| [export_shed.py](vision/export_shed.py) | Calls the validator, checks repeated boxes, rebuilds the manifest, label gallery and Colab input ZIP. |
| [annotate.py](vision/annotate.py) | Local tool for drawing chicken and egg boxes and saving YOLO text labels. |
| [train.py](vision/train.py) | Validates image and label pairs, creates the dataset configuration and fine-tunes YOLO. |
| [check.py](vision/check.py) | Checks marker identification, ambiguous matches and movement reporting with generated examples. |
| [requirements.txt](vision/requirements.txt) | Vision packages and the server requirements needed by the camera-enabled dashboard. |

## videos/ and shed_dataset/ — active training files

| Path or pattern | How to read it |
|---|---|
| `videos/` | Drop new clips here for automatic split assignment. Every fifth new loose recording goes to validation. |
| `videos/train/`, `videos/val/`, `videos/test/` | Manually group related clips for training or validation. The test folder is excluded from extraction. |
| [imports.json](shed_dataset/imports.json) | Persistent hash-to-recording index, including the six pilot videos. Keep with the dataset. New filenames use clip_, a hash prefix and a frame index. |
| `PoultrySense-Draft.zip` | Optional unverified Colab experiment. Contains reviewed pairs and selected machine-labeled training images only. |
| `videos/egg1.mp4` | Original tray recording. Different sections supplied both splits, limiting independence. |
| `videos/shed1.mp4`, `shed2.mp4`, `shed3.mp4` | Original training bird recordings. |
| `videos/shed4.mp4`, `shed5.mp4` | Original validation bird recordings. Reserve other sessions for final testing. |
| `shed_dataset/images/train/*.jpg`, `images/val/*.jpg` | Sampled frames. The final number in `shed4_0000090.jpg` is the zero-based frame index 90. |
| `shed_dataset/proposals/{train,val}/*.json` | Editable suggestions with class, normalized centre and size, and confidence. Empty arrays mean no proposals. |
| `shed_dataset/labels/{train,val}/*.txt` | Reviewed YOLO boxes with the same image stem. Each row stores class, normalized x centre, y centre, width and height. An empty file marks an image with no targets. |
| `shed_dataset/label_backups/{train,val}/` | Created on the first saved edit of an existing label in review mode. |
| [poultry.yaml](shed_dataset/poultry.yaml) | Generated local dataset path, split paths and class map. The export writes a portable copy into the ZIP. |
| [manifest.csv](shed_dataset/manifest.csv) | One row per exported image with recording, frame, split, suggested and final box counts. |
| [review.html](shed_dataset/review.html) | Browser gallery with switchable overlays. Keep it beside the images directory. It displays the last export. |

Only `shed_dataset/` is active. Extraction, annotation, proposal generation, training and export now default to it. Use the importer for new recordings so its index remains synchronized.

## models/ and data/

These folders serve different purposes. Resetting farm records leaves model weights and training examples untouched.

| Path | Contents and use |
|---|---|
| `models/yolo11n.pt` | Pretrained general bird detector and starting weights for training. Other bird species can also trigger it. |
| `models/poultry.pt` | Pretrained PoultryVision checkpoint used for egg detection. |
| `models/shed-best.pt` | First two-class Colab experiment. Used by the trained shed tasks. It performed poorly in validation. |
| `models/shed-v2.pt` | Future retry file. Select explicitly with `--weights` after downloading. |
| `data/` | Local storage excluded from Git. Pending videos are held in `data/inbox/` until approved. |
| `data/farm.db` | Created on first startup. Stores flock records, settings, readings, events and the production ledger. Back it up before removing it. |

### Files created later

- `vision/tags.json` holds your own marker-to-tag mapping. A temporary tracking number does not establish permanent identity.
- `runs/poultry/flock*/` contains training results. Keep `weights/best.pt` for inference, `weights/last.pt` for the final checkpoint and `results.csv` for metrics. Use the actual run path printed by the trainer. Training does not automatically replace the dashboard models.
- SQLite may create `farm.db-wal` and `farm.db-shm` alongside a persistent database. Leave them alone while the server is running.

## firmware/ — ESP32

| Path | Purpose |
|---|---|
| [platformio.ini](firmware/platformio.ini) | ESP32 board, framework, serial speed and library versions. |
| [build.ps1](firmware/build.ps1) | Windows helper that prepares local compiler tools and builds the firmware. The optional `-Upload` flag flashes a connected board. |
| [src/main.cpp](firmware/src/main.cpp) | ESP32 program for RFID, shed readings, feed weight, network reporting, feeding schedule and manual button. |
| [src/config.example.h](firmware/src/config.example.h) | Template for Wi-Fi, server address, certificate, calibration and feeder settings. The motor is disabled by default. |
| `src/farm_config.h` | Your private configuration, created by copying the template. Keep this and configured firmware binaries private. |
| `.pio/libdeps/esp32dev/` | PlatformIO-managed sensor, servo and RFID libraries. PlatformIO maintains `integrity.dat` here. |
| `.pio/build/` | Generated object files and firmware binaries. Recreated by a build. |

## tests/ — verification

| File | What it checks |
|---|---|
| [dataset_update.py](tests/dataset_update.py) | Standalone .edge test using temporary videos for deduplication, assignments, draft isolation, export validation and corrupt-input handling. |
| [test_app.py](tests/test_app.py) | API permissions, input validation, thresholds, egg counts, collection, undo, date rollover, hen removal and persistence after restart. |
| [live.py](tests/live.py) | Starts a disposable server and checks authenticated dashboard actions in Chrome. |
| [browser.py](tests/browser.py) | Isolated desktop and mobile contribution form, upload and download checks in Chrome. |
| [test_sharing.py](tests/test_sharing.py) | Tests role separation, denied routes, upload handling, code revocation and inbox approval. |
| [webcam.py](tests/webcam.py) | Opens the real webcam using a temporary farm and checks frame delivery, count reporting and shutdown. Close other camera apps first. |

## Local tools and generated folders

| Path | Purpose |
|---|---|
| [.vscode/tasks.json](.vscode/tasks.json) | Shortcuts under **Terminal → Run Task**, including **Live dashboard** for default detectors. **Suggest shed labels**, **Review shed labels** and **Export shed dataset for Colab** use the reviewed dataset. Both **Test trained shed** tasks use v1. **Update shed dataset** runs the entire workflow. Generic training and annotation tasks also use shed_dataset. |
| [.vscode/launch.json](.vscode/launch.json) | F5 debugger configurations and Python interpreter paths. |
| `.edge/` | Installed Python environment for the camera dashboard, vision tools, training and PlatformIO. |
| `.venv/` | Separate Python environment for the standalone server and tests. |
| `.local/` | Local tools including the verified cloudflared executable for temporary sharing. The firmware build script recreates `tools/` as needed. |
| `__pycache__/`, `.pytest_cache/`, `.ruff_cache/` | Generated Python, test and formatter caches. Tools recreate them when needed. |

Inside the Python environments, `Scripts/` contains executables, `Lib/` contains installed libraries, `Include/` and `share/` hold supporting files where present, and `pyvenv.cfg` identifies the environment. Files such as `.lock`, `CACHEDIR.TAG` and nested `.gitignore` files are managed by the environment tools. Edit project source and dependency lists instead of editing installed libraries.

**Cleanup rule.** After stopping the relevant programs, old logs, caches and build outputs can be regenerated. Keep source, configuration, datasets, trained checkpoints and any database you need. Removing either Python environment breaks its shortcuts until you reinstall the dependencies.
## Browser camera

- `static/mobile.js` manages camera permission, switching, frames, overlays, nest selection and optional reporting. `static/camera.js` chooses this mode on hosted dashboards and preserves the Python preview for local camera servers.
- `static/detector.mjs` runs YOLO11 in a Web Worker and filters overlapping detections. `static/ort/` contains the ONNX Runtime Web 1.22.0 WebAssembly files and license.
- `models/shed-best.onnx` is the authenticated mobile model. Its input is a 640-pixel square and its outputs are bird then egg. To rebuild from a trusted matching checkpoint use Ultralytics export with format onnx, imgsz 640, simplify False and opset 17. Verify in Chrome before deployment.
- `app.py` issues hashed camera passes, protects the model and accepts owner-only counts. `tests/mobile.py` exercises actual inference with a simulated camera. `tests/cloud_browser.py` checks guest permissions.
