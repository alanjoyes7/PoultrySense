# PoultrySense file guide

Start at the top to follow one request through the app. Each heading names a folder. File names are relative to that folder. **Local** marks items outside a normal Git checkout. The last section groups repeated outputs by their purpose.

| What you want to change | Read in this order |
| --- | --- |
| Start the app | `start.py` → `app.py` → `static/index.html` → `static/app.js` |
| Understand the camera | `camera.js` → `mobile.js` → `balanced.mjs` → `tracking.js` → `quail.js` under `static/` |
| Understand egg totals | `static/mobile.js` sends stable counts → `app.py` updates the ledger → `static/production.js` draws history |
| Review one bird | `static/tracking.js` links a track → `app.py` summarizes observations → `static/app.js` shows the profile |
| Improve the model | `videos/` → `vision/update_dataset.py` → review labels → T4 archive → notebook → `vision/update_model.py --dry-run` → combined validation |
| Connect a feeder | `docs/HARDWARE.md` → `firmware/setup.py` → `firmware/src/main.cpp` → `app.py` |

The browser runs detection on your device. The hosted server supplies weights and stores authorized summaries in MongoDB. Local mode uses SQLite by default. Opening a photo or clip never adds it to training. Importing and reviewing it are separate steps.

[1. Server](#1-server) · [2. Dashboard](#2-dashboard) · [3. Models](#3-models) · [4. Training](#4-training) · [5. Hardware](#5-hardware) · [6. Tests](#6-tests) · [7. Reference](#7-reference) · [8. Local files](#8-local-files)

## 1. Server

| Individual monitoring | Purpose |
| --- | --- |
| [bird_health.py](../bird_health.py) | Validates linked durations, compares eligible hourly windows and groups related changes into a routine score. |
| [health-notifications.js](../static/health-notifications.js) | Opens the dashboard from a notification. No camera access or background polling. |
| [test_bird_health.py](../tests/test_bird_health.py) | Checks baseline coverage, uncertain intervals, duplicate reports and simulated device packets. |
| [quail_practice.py](../tests/quail_practice.py) | Disposable three-bird dashboard with simulated signals, identity loss and report checks. |
| [track_replay.mjs](../tests/track_replay.mjs) | Compare temporary numbers and ambiguity on identical private detection logs. |
| [mobile.py](../tests/mobile.py) | Includes local video replay via HEALTH_REPLAY. No farm writes during replay. |


Project root

| File or folder | Purpose |
| --- | --- |
| [`start.py`](../start.py) | Starts the local service. The optional Python camera runs on the host computer. |
| [`web_access.py`](../web_access.py) | Manages expiring browser sessions and limits repeated authentication attempts. |
| [`app.py`](../app.py) | FastAPI entry point. Serves pages, checks roles, records observations, calculates egg totals and flags changes worth reviewing. |
| [`mongo_store.py`](../mongo_store.py) | Implements hosted farm persistence, including operations that must stay consistent across updates. |
| [`model_store.py`](../model_store.py) | Reads the active version and validates model hashes. The hosted base and local selection are separate. |
| [`media_types.py`](../media_types.py) | Checks photo and video formats, decodes media and validates training ZIPs. |
| [`requirements.txt`](../requirements.txt) | Runtime packages for the web service. |
| [`requirements-dev.txt`](../requirements-dev.txt) | Additional test and development dependencies. |
| `.env` · Local | Private local credentials. Never commit, copy into documentation or share. |
| [`Dockerfile`](../Dockerfile) | Builds the server image with the dashboard, packaged fallback and combined weights. |
| [`.dockerignore`](../.dockerignore) | Limits the files sent to the Docker build. Check this when adding runtime assets. |
| [`compose.yaml`](../compose.yaml) | Local Docker configuration for the service and persistent data. |
| [`.gitignore`](../.gitignore) | Keeps local data, secrets, caches and large experiments out of normal commits. |
| [`.vscode/launch.json`](../.vscode/launch.json) | Debug configurations for running project tools. |
| [`.vscode/tasks.json`](../.vscode/tasks.json) | Named tasks for common PowerShell and Python workflows. |
| `.vscode/settings.json` · Local | Machine-specific editor settings. |

## 2. Dashboard

Folder `static/`

| File or folder | Purpose |
| --- | --- |
| [`landing.html`](../static/landing.html) | Public homepage layout. |
| [`landing.css`](../static/landing.css) | Homepage layout, spacing and responsive presentation. |
| [`landing.js`](../static/landing.js) | Homepage interactions and preview controls. |
| [`index.html`](../static/index.html) | Signed-in dashboard structure, login, camera, egg cards and dialogs. |
| [`app.js`](../static/app.js) | Sign-in, navigation, refresh, settings, bird profiles and activity forms. |
| [`camera.js`](../static/camera.js) | Starts and stops capture, routes between browser and local server, handles dragging zones. |
| [`mobile.js`](../static/mobile.js) | Runs the browser camera and local file checks. Loads the combined detector automatically and controls saving. |
| [`balanced.mjs`](../static/balanced.mjs) | Temporary camera, video and photo worker. Confirms close groups of eggs and zooms into crowded birds. |
| [`model5_fusion.mjs`](../static/model5_fusion.mjs) | Selects the extra detector when needed and checks cage and egg predictions. |
| [`combined.mjs`](../static/combined.mjs) | Previous worker. Combines bird and egg proposals, checks crops and uses extra views for still photos. |
| [`detector.mjs`](../static/detector.mjs) | Single-pass browser fallback and reference worker for standalone model comparisons. |
| [`tracking.js`](../static/tracking.js) | Matches detections over time, reads markers, manages identity and suggests nest visits. |
| [`quail.js`](../static/quail.js) | Estimates movement, resting, separation and feeder or water visits for any flock size. Exports activity seconds. |
| [`production.js`](../static/production.js) | Updates the egg ledger display, collections, corrections and history graphs. |
| `static/samples.js`, `static/sample-worker.mjs` | Session controls, scene filtering and private JPEG uploads. |
| `sample_queue.py`, `tests/sample_checks.py` | Bounded owner queue and backend checks. |
| `vision/pull_samples.py` | Verify and import phone photos into train only. Apply confirmed boxes and preserve existing labels. Suggest boxes for pending frames. |
| [`style.css`](../static/style.css) | Base dashboard layout, camera overlay sizing and mobile breakpoints. |
| [`theme.css`](../static/theme.css) | Colour palettes, glass surfaces and theme controls. |
| [`theme.js`](../static/theme.js) | Applies the chosen appearance and remembers it on the device. |
| [`coop.webp`](../static/coop.webp) | Poultry photograph used in the site and simulated camera tests. |
| [`pasture.svg`](../static/pasture.svg) | Decorative landscape artwork. |
| [`tides.svg`](../static/tides.svg) | Decorative background artwork. |
| [`consensus.mjs`](../static/consensus.mjs) | Archived four-view detector experiment. Excluded from the deployed interface. |
| [`behaviour.js`](../static/behaviour.js) | Archived experimental action preview controller. |
| [`behaviour.mjs`](../static/behaviour.mjs) | Archived worker for classifying cropped bird images. |
| [`aruco/aruco.js`](../static/aruco/aruco.js) | Detects visual marker candidates for identification. |
| [`aruco/aruco_4x4_1000.js`](../static/aruco/aruco_4x4_1000.js) | Marker dictionary used to decode printed IDs. |
| [`aruco/cv.js`](../static/aruco/cv.js) | Image processing functions used by the marker detector. |
| [`aruco/LICENSE.txt`](../static/aruco/LICENSE.txt) | Licence for the marker library. |
| [`fonts/inter.woff2`](../static/fonts/inter.woff2) | Interface typeface. |
| [`fonts/inter-LICENSE.txt`](../static/fonts/inter-LICENSE.txt) | Inter redistribution terms. |
| [`fonts/jetbrains-mono.woff2`](../static/fonts/jetbrains-mono.woff2) | Monospaced typeface for figures and technical information. |
| [`fonts/jetbrains-mono-LICENSE.txt`](../static/fonts/jetbrains-mono-LICENSE.txt) | JetBrains Mono redistribution terms. |
| [`ort/ort.wasm.min.mjs`](../static/ort/ort.wasm.min.mjs) | Browser API for ONNX Runtime. |
| [`ort/ort-wasm-simd-threaded.mjs`](../static/ort/ort-wasm-simd-threaded.mjs) | Loads the matching WebAssembly engine. |
| [`ort/ort-wasm-simd-threaded.wasm`](../static/ort/ort-wasm-simd-threaded.wasm) | Compiled inference engine. Keep it paired with its JavaScript loader. |
| [`ort/LICENSE.txt`](../static/ort/LICENSE.txt) | ONNX Runtime licence. |

## 3. Models

Folder `models/`

| File or folder | Purpose |
| --- | --- |
| `model1.pt` · Local | Local model1 checkpoint for Python inference and fine-tuning. |
| `model1.onnx` · Local | Browser base model. The live copy comes from Atlas. Formerly numbered model14. |
| [`trial/model3.onnx`](../models/trial/model3.onnx) | Second detector used to confirm proposals and recover objects missed by the base. |
| [`trial/model5.onnx`](../models/trial/model5.onnx) | Model5 weights, loaded on demand by the signed-in camera. |
| [`trial/cage.onnx`](../models/trial/cage.onnx) | Specialist for birds in cages. Its egg proposals are discarded. |
| [`trial/balanced.onnx`](../models/trial/balanced.onnx) | Temporary base detector for phone checks. The registered fallback remains untouched. |
| [`trial/verify.onnx`](../models/trial/verify.onnx) | Eight-output scene and crop verifier for the Balanced worker. |
| [`trial/check.onnx`](../models/trial/check.onnx) | Earlier worker only. Scores scene suitability and candidate crops to reject unlikely detections. |
| [`packaged.onnx`](../models/packaged.onnx) | Bundled single-detector fallback for a clean installation without a selected model. |
| `model2.pt` · Local | Earlier training candidate retained for comparison. |
| `model2.onnx` · Local | Browser export of the second candidate. |
| `model3.pt` · Local | YOLO26s training checkpoint for the additional detector. |
| `model3.onnx` · Local | Local evaluation copy of the Model3 browser graph. |
| `reference.pt` · Local | Earlier shed checkpoint kept for comparison and packaging. |
| `reference.onnx` · Local | Browser version of the reference checkpoint. |
| `scene14.onnx` · Local | Original scene verifier from the earlier multi-view study. |
| [`behaviour.onnx`](../models/behaviour.onnx) | Archived research classifier. The dashboard uses movement and zones for behaviour estimates. |
| `poultry.pt` · Local | Local poultry checkpoint. Check the selection file before assuming this is active. |
| `yolo11n.pt` · Local | Pretrained starting weights for YOLO11n. |

## 4. Training

For the [phone trial](../GUIDE.md#phone-corrections-on-a-t4), keep these private files together.

| File | Purpose |
| --- | --- |
| `videos/train/phone_*.jpg` | Clean camera stills. The filename records the capture reason and content hash. |
| `videos/train/phone_*.review.json` | Confirmed whole-frame boxes. An empty list means verified background. A missing file means no phone review. |
| `dataset/sources/shed/imports.json` | Maps photo hashes to imported frames. Desktop edits in `labels/train/` take priority. |
| `runs/model7/PoultrySense-Focused.ipynb` | Base notebook used by the private builder. |
| `runs/phone/build.py` | Validates the base archive, adds reviewed phone pairs and generates the matching notebook. |
| `runs/phone/PoultrySense-Phone.ipynb` | Current T4 trial with extra small-egg examples. Use the ZIP printed during the build. |
| `vision/check_phone_bundle.py` | Read the notebook hash and locate its matching ZIP without changing either file. |
| `tests/phone_pipeline.py` | Local integration check using synthetic stills and a temporary copy of the private bundle. |

Project root

| File or folder | Purpose |
| --- | --- |
| [`PoultrySense_Colab.ipynb`](../PoultrySense_Colab.ipynb) | Notebook for training and exporting results on a Colab GPU. |
| `PoultrySense-T4.zip` · Local | Private training package for the notebook. Regenerate after reviewing new labels. |

## Input and labelling

Folder `vision/`

| File or folder | Purpose |
| --- | --- |
| [`update_dataset.py`](../vision/update_dataset.py) | Incrementally import videos and photos, propose boxes, review and export for Colab. |
| [`extract.py`](../vision/extract.py) | Sample unlabelled frames. Keep an entire recording in one split. |
| [`auto_label.py`](../vision/auto_label.py) | Propose YOLO boxes for review. Never write to the human label directories. |
| [`annotate.py`](../vision/annotate.py) | Review proposed bird and egg boxes offline. Existing labels are skipped by default. |
| [`export_shed.py`](../vision/export_shed.py) | Validate reviewed labels, build a local gallery and make a Colab-only archive. |
| [`download.py`](../vision/download.py) | Restore pinned pretrained checkpoints on a new machine. |
| [`download_actions.py`](../vision/download_actions.py) | Download only the action clips used by the local research experiments. |
| [`download_behaviour.py`](../vision/download_behaviour.py) | Download just the six clean 400-frame clips and their NESTLER labels (CC BY 4.0). |
| [`detector_sources.py`](../vision/detector_sources.py) | Download selected public images and annotations for local research only. |
| [`public_archives.py`](../vision/public_archives.py) | Inspect public files, or explicitly resume interrupted downloads when no download is active. |
| [`chickenverse_sample.py`](../vision/chickenverse_sample.py) | Download only official ChickenDet Train annotations and a sample of training images. |
| [`farm_sample.py`](../vision/farm_sample.py) | Select CRC-checked ChickenDet training photos from different recordings. |
| [`extra_backgrounds.py`](../vision/extra_backgrounds.py) | Download a small training-only background pool. Inspect the contact sheet before use. |

## Preparation and fitting

Folder `vision/`

| File or folder | Purpose |
| --- | --- |
| [`integrate_detector.py`](../vision/integrate_detector.py) | Combine compatible offline training sources, keeping the existing split assignments. |
| [`prepare_detector.py`](../vision/prepare_detector.py) | Build a separate, reproducible YOLO dataset without editing the shed labels. |
| [`prepare_t4.py`](../vision/prepare_t4.py) | Build one private Colab upload using verified weights and YOLO detection ZIPs. |
| [`balance_t4.py`](../vision/balance_t4.py) | Audit every pair, then sample training photos only. Never edit source labels. |
| [`quail_study.py`](../vision/quail_study.py) | Plan quail-first training without moving or editing any original split. |
| [`pack_detector.py`](../vision/pack_detector.py) | Verify the farm subset and write it directly into the unified package. |
| [`pack_study.py`](../vision/pack_study.py) | Backwards-compatible command for the single training package. |
| [`study_mix.py`](../vision/study_mix.py) | Prepare a training-only transfer experiment, preserving the farm benchmark. |
| [`background_mix.py`](../vision/background_mix.py) | Create the second model7 training mix without using any benchmark frames. |
| [`mine_model7.py`](../vision/mine_model7.py) | Rank only training negatives with the actual browser detector, then mix with positives. |
| [`train.py`](../vision/train.py) | Validate YOLO labels and fine-tune a small detector. |
| [`train_detector.py`](../vision/train_detector.py) | Fine-tune a local YOLO candidate. Never overwrite a released detector. |
| [`action_data.py`](../vision/action_data.py) | Convert the reviewed public action releases to the same inputs as the browser. |
| [`train_actions.py`](../vision/train_actions.py) | Fit a research candidate without changing the deployed browser models. |
| [`train_behaviour.py`](../vision/train_behaviour.py) | Train an experimental three-action classifier on the NESTLER clips. |
| [`train_identity.py`](../vision/train_identity.py) | Closed-set identity experiment for the 50 Chicks4FreeID hens. No camera writes. |
| [`train_movement.py`](../vision/train_movement.py) | Test whether a learned movement cue improves the expanded behaviour classifier. |

## Validation and selection

Folder `vision/`

| File or folder | Purpose |
| --- | --- |
| [`update_model.py`](../vision/update_model.py) | Imports Colab results, compares candidates and enforces the release checks. Use --dry-run before any selection. |
| [`selection.py`](../vision/selection.py) | Use only a locally selected and checksum-verified PyTorch checkpoint. |
| [`browser_score.py`](../vision/browser_score.py) | Scores the standalone browser worker, which differs from the live combination. |
| [`detector_gate.py`](../vision/detector_gate.py) | Run the dashboard detector in Chrome on a fixed, disjoint benchmark. |
| [`audit_camera.py`](../vision/audit_camera.py) | Offline camera benchmark for the balanced T4 ZIP. No activation or upload. |
| [`detector_report.py`](../vision/detector_report.py) | Build a private offline detector comparison using the actual dashboard worker. |
| [`compare_pair.py`](../vision/compare_pair.py) | Compares the legacy split of bird and egg detection across two checkpoints. |
| [`compare_model5.py`](../vision/compare_model5.py) | Replays Balanced and the Model5 combination on identical validation frames in Chrome. |
| [`track_replay.py`](../vision/track_replay.py) | Checks temporary ID continuity on NESTLER clips. |
| [`yolo26_trial.py`](../vision/yolo26_trial.py) | Validates the YOLO26s export, checks the training recipe and compares it to the dashboard detector. |
| [`pair_report.py`](../vision/pair_report.py) | Build the local, offline review page from compare_pair results. |
| [`evaluate.py`](../vision/evaluate.py) | Check a trusted YOLO11 checkpoint on a labelled export at browser thresholds. |
| [`calibrate_detector.py`](../vision/calibrate_detector.py) | Diagnostic only. Explore confidence cutoffs on validation without changing the app. |
| [`check_scene.py`](../vision/check_scene.py) | Replays the historical scene-verifier experiment on validation images. |
| [`export_scene.py`](../vision/export_scene.py) | Export the two trained scene checks for the temporary model14 browser trial. |
| [`scene_study.py`](../vision/scene_study.py) | Fit a training-only scene verifier for offline model14 validation experiments. |
| `center_study.py` · Local | Validation only. Can two enlarged views recover missed birds and eggs? |
| [`view_study.py`](../vision/view_study.py) | Validation-only multiview diagnostic for the active model14 browser export. |
| [`zoom_study.py`](../vision/zoom_study.py) | Offline only. Evaluate extra overlapping windows on the same val camera views. |
| `ensemble_study.py` · Local | PoultrySense local validation and single-photo research tool. |
| `ensemble_tiles.py` · Local | Native-resolution tiles for the offline two-detector and cage studies. |
| [`verify_eggs.py`](../vision/verify_eggs.py) | Checks whether another detector confirms proposed eggs. |

## Local camera and research tools

Folder `vision/`

| File or folder | Purpose |
| --- | --- |
| [`live.py`](../vision/live.py) | One camera per local server. Hold the latest annotated frame only in RAM. |
| [`monitor.py`](../vision/monitor.py) | Local preview and optional live camera telemetry. Run from repository root. |
| [`worker.py`](../vision/worker.py) | Sample registered visual IDs. Run locally on the camera host. |
| [`check.py`](../vision/check.py) | Tests marker recognition, ambiguity rejection and movement scoring on synthetic examples. |
| [`backup_project.py`](../vision/backup_project.py) | Create a verified, private file backup. Never replaces an existing directory. |
| [`khoroos_models.py`](../vision/khoroos_models.py) | Fetch pinned pretrained Khoroos exports for non-commercial experiments only. |
| [`khoroos_baseline.py`](../vision/khoroos_baseline.py) | Capture the original model4 dashboard outputs for a paired Khoroos benchmark. |
| [`khoroos_compare.py`](../vision/khoroos_compare.py) | Paired offline detector comparison. Run from the repository root with -m. |
| [`khoroos_report.py`](../vision/khoroos_report.py) | Build an offline, self-contained test viewer for the private shed frames. |
| [`khoroos_video.py`](../vision/khoroos_video.py) | Offline shed review using the selected YOLO weights and Khoroos tracking and actions. |
| [`pack_khoroos.py`](../vision/pack_khoroos.py) | Prepare the private one-upload Colab comparison and model4 fine-tune. |

## Annotation tables and configuration

Folder `vision/`

| File or folder | Purpose |
| --- | --- |
| [`field_quail.json`](../vision/field_quail.json) | Field quail source records used when preparing detection examples. |
| [`held_quail.json`](../vision/held_quail.json) | Quail source records for the held group. Check the split before reuse. |
| [`nest_boxes.txt`](../vision/nest_boxes.txt) | Indexed bounding boxes for nest examples. |
| [`nest_egg_boxes.txt`](../vision/nest_egg_boxes.txt) | Indexed egg locations for nest frames. |
| [`quail_egg_boxes.txt`](../vision/quail_egg_boxes.txt) | Quail egg locations used in dataset preparation. |
| [`requirements.txt`](../vision/requirements.txt) | Packages for the separate .edge camera and training environment. |
| [`tags.example.json`](../vision/tags.example.json) | Example mapping of marker codes to registered birds. |

## 5. Hardware

Folder `firmware/`

| File or folder | Purpose |
| --- | --- |
| [`setup.py`](../firmware/setup.py) | Configures the station and guides setup. Read the wiring and calibration instructions first. |
| [`build.ps1`](../firmware/build.ps1) | PowerShell helper for building the firmware. |
| [`platformio.ini`](../firmware/platformio.ini) | Board target, framework, libraries and build settings. |
| [`src/config.example.h`](../firmware/src/config.example.h) | Configuration template. Keep real device credentials private. |
| [`src/main.cpp`](../firmware/src/main.cpp) | ESP32 application loop, sensor readings and communication with the farm service. |
| [`src/intake.h`](../firmware/src/intake.h) | Interprets stable feeder visits and weight changes. |
| [`src/station_setup.h`](../firmware/src/station_setup.h) | Station setup and configuration support. |
| `.pio/` · Local | Generated firmware dependencies and build outputs. |

## 6. Tests

Folder `tests/`

| File or folder | Purpose |
| --- | --- |
| [`behaviour_model.py`](../tests/behaviour_model.py) | Compare PyTorch and the dashboard's WebAssembly runtime with local inputs. |
| [`bird_tracking.py`](../tests/bird_tracking.py) | Browser integration with a controlled camera, known detections and real ArUco reads. |
| [`cloud_browser.py`](../tests/cloud_browser.py) | Browser test of the hosted experience with no network database or real media. |
| [`combined_validation.py`](../tests/combined_validation.py) | Run the temporary combined browser worker on validation images only. |
| [`model5_fusion.test.mjs`](../tests/model5_fusion.test.mjs) | Checks slow loads, failure, duplicate boxes, cancellation and the faster cage path. |
| [`test_yolo26_trial.py`](../tests/test_yolo26_trial.py) | Exercises export validation and import boundaries using fixtures. |
| [`dataset_update.py`](../tests/dataset_update.py) | Exercise the incremental importer in a temporary workspace with the .edge interpreter. |
| [`feeder.cpp`](../tests/feeder.cpp) | Exercises the feeder state machine on a development computer. |
| [`live.py`](../tests/live.py) | Start a disposable authenticated farm and exercise it via Chrome and HTTP. |
| [`mobile.py`](../tests/mobile.py) | Real WebAssembly detector with a simulated camera and isolated farm storage. |
| [`photo_import.py`](../tests/photo_import.py) | Verify still-image imports without touching the real dataset. |
| [`practice_camera.js`](../tests/practice_camera.js) | Simulates camera tracks for browser tests without real animals. |
| [`quail_practice.py`](../tests/quail_practice.py) | Run the actual dashboard in a throwaway Chrome session with simulated observations. |
| [`roboflow_import.py`](../tests/roboflow_import.py) | Exercises the Roboflow dataset importer. |
| [`media_samples.py`](../tests/media_samples.py) | Creates a short test video and a small training ZIP in memory for upload checks. |
| [`test_app.py`](../tests/test_app.py) | Verifies permissions, observations, counts, records and reset behaviour. |
| [`test_backup_project.py`](../tests/test_backup_project.py) | Checks private backup creation and verification. |
| [`test_detector_gate.py`](../tests/test_detector_gate.py) | Checks detector release rules and benchmark separation. |
| `test_ensemble_study.py` · Local | Checks proposal fusion using synthetic examples. |
| [`test_khoroos.py`](../tests/test_khoroos.py) | Verifies Khoroos comparison logic without GPU downloads. |
| [`test_model_update.py`](../tests/test_model_update.py) | Checks acceptance and rejection of model imports using synthetic scores. |
| [`test_mongo.py`](../tests/test_mongo.py) | Exercise the cloud API offline. Real Atlas transactions require a replica set. |
| [`test_quail_study.py`](../tests/test_quail_study.py) | Regression checks for fold isolation without requiring the owner's private footage. |
| [`test_station.py`](../tests/test_station.py) | Tests station setup and sensor logic without physical hardware. |
| [`test_view_study.py`](../tests/test_view_study.py) | Small regression checks for the validation-only model14 view study. |
| [`webcam.py`](../tests/webcam.py) | Opt-in test using the real local webcam and a temporary database. |

## 7. Reference

Project root

| File or folder | Purpose |
| --- | --- |
| [`README.md`](../README.md) | Short introduction and common workflows. |
| [`GUIDE.md`](../GUIDE.md) | Complete user guide, setup instructions, commands and evaluation history. |
| `AGENTS.md` · Local | Workspace collaboration rules. |
| `docs/AGENT_HANDOFF.md` · Local | Private working history, deployment status, local experiments and next steps. |
| [`docs/FILE_GUIDE.md`](../docs/FILE_GUIDE.md) | This walkthrough of the project tree. |
| [`docs/COMBINED_TRIAL.md`](../docs/COMBINED_TRIAL.md) | How the automatic detector works, measured limitations and research credits. |
| [`docs/HARDWARE.md`](../docs/HARDWARE.md) | Parts, wiring, calibration and physical checks. |
| [`docs/RECOVERY.md`](../docs/RECOVERY.md) | Restore the project and private data on another computer. |
| [`docs/behaviour-results.json`](../docs/behaviour-results.json) | Initial action classifier measurements. |
| [`docs/behaviour-tuned.json`](../docs/behaviour-tuned.json) | Follow-up results for the tuned action classifier. |
| [`docs/cover.svg`](../docs/cover.svg) | Project banner in the README. |
| [`docs/dashboard.jpg`](../docs/dashboard.jpg) | Illustrative dashboard screenshot. |
| [`docs/boxes.svg`](../docs/boxes.svg) | Illustration of detection boxes and regions. |
| [`docs/workflows.svg`](../docs/workflows.svg) | Diagram of camera inference and training paths. |
| [`docs/screening-flow.svg`](../docs/screening-flow.svg) | How observations inform a manual health review. |
| [`docs/load-cell.svg`](../docs/load-cell.svg) | Weighing sensor wiring diagram. |
| [`docs/station-wiring.svg`](../docs/station-wiring.svg) | Station connections and pin layout. |

## 8. Local files

These paths are specific to the development computer. Back up recordings, reviewed labels, model artifacts and databases before cleaning. Never publish the private inventory, videos, credentials or farm data.

| Path | What lives here |
| --- | --- |
| `videos/` | Your input images and recordings. Loose photos go to training. Keep independent recording sessions together in `train/`, `val/` or reserved `test/`. |
| `data/farm.db` | SQLite farm records for local mode. The hosted farm uses Atlas. |
| `data/inbox/` | Legacy inbox. No new public uploads. |
| `dataset/sources/shed/images/` | Frames extracted from your recordings, grouped by split. |
| `dataset/sources/shed/labels/` | Reviewed YOLO text boxes. Match file stems to images. Class 0 is bird and 1 is egg. |
| `dataset/sources/shed/proposals/` | Automatic suggestions awaiting review. An empty proposal can still be a missed bird. |
| `dataset/sources/shed/held/` and `label_backups/` | Set-aside material and previous label versions. |
| `imports.json`, `manifest.csv`, `poultry.yaml` in shed | Deduplication history, frame listing and YOLO dataset settings. Keep them with the labels. |
| `label-review.json`, `review-flags.json`, `review.html`, `reviewed.zip` in shed | Review state, suspicious annotations, private gallery and reviewed export. |
| `dataset/sources/detection/`, `roboflow/`, `ChickenVerse/` | External detection material. Source licences and split boundaries still apply. |
| `broiler/`, `chickenact/`, `ChickenBehavior/`, `nestler/` in sources | Public research material for behaviour and movement experiments. |
| `Chicks4FreeID/` in sources | Identity research data. It does not identify your flock automatically. |
| `dataset/yolo/images/` and `labels/` | Integrated training and evaluation pairs. Correct mistakes at the source before rebuilding. |
| `audit.json`, `checksums.json`, `study.json`, `training.json`, `poultry.yaml` in yolo | Data checks, file hashes, split plan, training recipe and dataset settings. |
| `runs/model1/` through `model3/` | Imported training results and comparisons. Under model3, `mobile/` holds browser scores, `comparison/` holds research predictions and `cage/` holds specialist training artifacts. |
| `runs/behaviour/`, `identity/`, `khoroos/` | Experimental action, individual recognition and external baseline results. |
| `runs/detectors/`, `history/`, `shed-v2/`, `yolo26s/` | Detector experiments, archives, shed label work and larger-model trials. |
| `runs/model5/combo/` · Local | Detector scores and timing. The comparison page contains private frames. Keep it off GitHub. |
| `.local/active-model.json`, `previous-model.json`, `selected-detector.json` | Browser selection, rollback and Python checkpoint selection. Use the selection tools rather than editing hashes. |
| `.local/annotation-23dec/`, `appearance/`, `archive/`, `quail-audit/` | Local annotation, verification, archived work and audit material. |
| `.local/cache/`, `tools/`, `identity-libs/`, `khoroos-env/`, `khoroos-models/`, `ortcheck/`, `site/` | Machine-specific caches, dependency sets, research weights and browser checks. |
| `.local/cloudflared.exe`, `camera-trial.png` | Local tunnel utility and saved trial screenshot. |
| `.venv/` and `.edge/` | Web and computer-vision Python environments. Scripts contains launchers, Lib contains installed packages. Recreate from requirements. |
| `.git/` | Git history, branches, staging area and repository settings. Manage with Git. |
| `__pycache__/`, `.pytest_cache/`, `.ruff_cache/` | Generated interpreter, test and lint caches. No training labels live here. |

For exact filenames on this PC, open the private `.local/FILE_INVENTORY.csv` in a spreadsheet and filter by path. It is a snapshot, so new training outputs appear only after regeneration.
