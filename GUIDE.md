# PoultrySense · Study and field guide

[Project overview](README.md) · [Dashboard](https://poultrysense.onrender.com/dashboard) · [Training notebook](PoultrySense_Colab.ipynb)

## The 30-second explanation

> PoultrySense helps a farmer decide which birds to check. A camera detects birds and eggs with YOLO11n. Visual markers or a person link tracks to registered birds. A scale measures feed removed during one identified visit. The app compares movement, weighed feed and confirmed laying with each bird’s earlier records. An alert calls for a check of the measurements and the bird. It cannot diagnose disease.

| Understand the project | Run the project |
| --- | --- |
| [What YOLO predicts](#what-yolo-predicts) | [Test your camera](#camera-and-sign-in) |
| [How the model learns](#how-the-model-learns) | [VS Code and PowerShell](#local-setup) |
| [Where one egg goes](#where-one-egg-goes) | [Add videos and review boxes](#build-the-dataset) |
| [Three kinds of boxes](#three-kinds-of-boxes) | [Train in Colab](#train-on-a-gpu) |
| [Five videos worked example](#five-videos-worked-example) | [Test and install a model](#test-and-replace-the-detector) |
| [Questions for a project review](#questions-for-a-project-review) | [Hosting](#hosting-and-collaboration) · [Code map](#how-the-parts-fit) · [Troubleshooting](#checks-and-common-problems) |

![Two workflows. Live camera frames run through YOLO11n and optionally save counts. Training footage is sampled, reviewed and used for a separate training run.](docs/workflows.svg)

## What YOLO predicts

**YOLO** stands for **You Only Look Once**. The project uses Ultralytics YOLO11n, the small “nano” variant of YOLO11. It is a deep neural network for **object detection**. A single forward pass processes the image and proposes many possible objects. It can find several birds and eggs in one frame.

Imagine one picture with two birds and an egg. There are three useful questions you can ask a model.

| Task | Question | Example output |
| --- | --- | --- |
| Classification | What is this object? | Egg |
| Regression | Where is its box, and how big is it? | Centre (0.50, 0.40), width 0.20, height 0.30 |
| Object detection | What objects are here, and where? | Two bird boxes and one egg box, each with a score |

**If someone asks “Is it a regression model?”** Say “It is an object detector. It combines classification for the label with bounding-box regression for the coordinates. My code counts the accepted boxes and handles the daily total separately.” A pure count regressor could predict a number directly. You would lose the location information used to draw boxes and select a nest.

A score such as **Egg 93%** expresses the model's confidence for that candidate. It does not measure overall accuracy or guarantee the result. A bright oval object can still fool the model. Class 0 means **bird**, so a detection alone cannot distinguish a hen from a rooster, quail or another bird.

### What happens inside the browser

1. [mobile.js](static/mobile.js) requests video permission, prefers the rear camera and captures one frame at a time. It keeps the aspect ratio and pads the input to 416 × 416 pixels.
2. [detector.mjs](static/detector.mjs) loads the active ONNX model through an authenticated download in a Web Worker. ONNX Runtime Web runs the model using WebAssembly. The worker converts red, green and blue values from 0–255 to 0–1.
3. The **backbone** extracts patterns such as edges, textures and shapes. The **neck** combines features at different scales. The **detection head** predicts box locations and class scores.
4. This export has output shape `[1, 6, 3549]`. That means one frame, six values per candidate (centre x, centre y, width, height, bird score and egg score) and 3,549 candidates. Most candidates have low scores.
5. The worker chooses the stronger class, filters low scores and applies **non-maximum suppression**. If two boxes of the same class overlap heavily, the stronger one survives. The overlap threshold is 0.45 intersection over union, or IoU. IoU is the area shared by the boxes divided by the total area they cover together.
6. The dashboard maps the remaining boxes back onto the video, applies the egg threshold and nest filter, draws the boxes and totals the visible objects. Inference uses fixed weights. It cannot learn from the camera just by running longer.

## How the model learns

The training method is **supervised transfer learning**. Supervised means each training picture has an expected answer. Transfer learning means starting from a detector that has already learned useful visual patterns. The pilot began with pretrained `yolo11n.pt` and adapted it to **bird** and **egg**.

A picture named `nest_001.jpg` has a matching `nest_001.txt`. For an 800 × 600 picture, this sample label describes one egg centred at pixel (400, 240), 160 pixels wide and 180 pixels tall.

```text
1 0.50 0.40 0.20 0.30
```

The first number is the class ID. The remaining values are fractions of image width or height. A second egg needs a second line. A checked image with no birds or eggs gets an empty label file. A missing label file means **pending** in this project.

### One training cycle

1. Read a small batch of labelled pictures. Augmentations such as scaling and mosaics give the detector different views of the objects.
2. Predict boxes and class scores. Compare those predictions with the reference labels.
3. Compute **loss**, a numerical measure of error. In the logs, `cls_loss` concerns class scores, `box_loss` concerns box alignment, and `dfl_loss` helps the model estimate the box edges more precisely.
4. Backpropagation calculates how the trainable weights contributed to the error. The AdamW optimizer uses those gradients to adjust the weights. Frozen layers keep their weights.
5. Repeat across the training set. One pass through it is an **epoch**. Check validation performance each epoch, keep the best checkpoint and stop when improvement stalls.
6. Evaluate the chosen model on separate test footage. Export to ONNX, compare the browser output, then deploy the selected file. The [model updater](#test-and-replace-the-detector) handles comparison and activation using only validation data.

The local pilot used batch 8, 416-pixel inputs and a maximum of 22 epochs. Epoch 12 performed best. Training ended at epoch 20 after eight epochs without improvement. The Colab notebook is a **new experiment** with a different schedule. It can run for up to 60 epochs and starts from the general pretrained model again. Use the combined dataset so it sees the older examples too.

## Where one egg goes

**Start camera** runs detection. The display can say **Eggs 1** without creating a production entry.

| Mode | What appears | What gets recorded |
| --- | --- | --- |
| Browser preview, default | Birds ≥ 36%, eggs ≥ 60% | Nothing from the camera |
| Egg check | Possible eggs ≥ 25%, birds hidden | Nothing. Enabling it switches saving off. |
| Owner with Save counts to farm enabled | Normal detections and save status | Stable observations and eligible increases |
| Owner with Save individual activity enabled | Numbered tracks, linked identities and movement summaries | Individual activity for linked birds only |
| Camera pass | Preview or Egg check | No permission to write farm data |
| Python server started with `--camera` | Local video with temporary bird IDs | Its own reporting logic saves stable counts automatically |
| Standalone `vision/monitor.py` | Python preview | Only sends observations with `--publish` |

### A counting experiment

Start with a balance of zero, no previous production today and an unpaused nest. Use the **owner** account, turn off Egg check and turn on **Save counts to farm**. Each row assumes a stable reading or a confirmed action.

| What happens | Visible eggs | In nest | Estimated today | Collected today |
| --- | ---: | ---: | ---: | ---: |
| Empty nest | 0 | 0 | 0 | 0 |
| Place one egg | 1 | 1 | 1 | 0 |
| The same egg stays for 10 minutes | 1 | 1 | 1 | 0 |
| A bird covers the egg | 0 | 1 | 1 | 0 |
| The egg becomes visible again | 1 | 1 | 1 | 0 |
| A second egg appears | 2 | 2 | 2 | 0 |
| Remove both and confirm collection | 0 | 0 | 2 | 2 |
| Wait for the empty view, then add a new egg | 1 | 1 | 3 | 2 |

In the browser, the egg count must agree for **at least four observations spanning at least two seconds**. The app also limits repeated saves. It can send the same count again after 15 seconds or a changed count after at least three seconds since the last successful save. The bird number is the current count when the egg reading qualifies.

The owner posts `{"birds": 2, "eggs": 1}` to `/api/mobile/counts`. The browser sends counts, without camera frames, boxes or audio. [app.py](app.py) creates two timestamped events. Here is where to look.

| Record | Hosted MongoDB database `poultrysense` | Local SQLite file `data/farm.db` |
| --- | --- | --- |
| Visible counts | `events` with `birds_visible` and `eggs_visible` | `events` |
| Current balance and pause state | `settings` document with ID `nest` | `nest` |
| Production increases, collection and undo | `ledger` | `egg_log` |

The central rule in [mongo_store.py](mongo_store.py) and [app.py](app.py) is **increase = max(0, visible eggs − current balance)** when counting is active. Repeated observations can create more event rows while the production total stays unchanged. After collection, counting pauses until the visible count is at or below the adjusted balance. For a full collection that means an empty nest.

**Why this is an estimate.** The camera cannot prove that an egg was just laid or identify which bird laid it. Moving an old egg into an empty nest can increase production. Replacing one egg with another while the count stays at one can go unnoticed. If the detector overcounts, **Undo last increase** removes the latest increase as a group. Use one reporting device per farm and check the history against a hand count.

## Three kinds of boxes

![A live region counts two eggs in the nest and ignores one outside. Training requires all three eggs to have separate labels.](docs/boxes.svg)

| Where you see it | Who draws it? | Why it exists |
| --- | --- | --- |
| Live green or yellow box | Detector | Shows a predicted bird or egg and its score. |
| Live blue rectangle | You, optionally | Selects the region of interest (ROI). Draw it once around the **whole nest**, including space for future eggs. |
| Training annotation | Model proposes, you correct | Gives the training algorithm a reference class and location for each visible object. |

The browser detects across the full frame, then checks whether each egg's **centre** is inside the selected region. Birds are counted across the whole view. A tight box around one egg could exclude the next one. Use **Use full frame** if the whole scene matters. Drawing a live region does not add a training label. Switching Egg check or flipping cameras clears the selected region.

## Five videos worked example

Suppose you add five new, different, 60-second videos at 30 frames per second directly under `videos\`. In PowerShell, from the project folder, run:

```powershell
.\.edge\Scripts\python vision/update_dataset.py
```

| Stage | Work done by the program | Your role |
| --- | --- | --- |
| Discover | Checks video hashes against `shed_dataset/imports.json`. Skips known files and reserved tests. | Wait for file copies to finish. |
| Split | Assigns whole recordings before extracting frames. Every fifth new loose recording goes to validation. | Keep related clips in the same split. |
| Sample | Takes frames at approximately 0, 3, 6, …, 57 seconds. Skips exact duplicate images. | Change the interval only if needed, e.g. `--seconds 2` for new clips. |
| Propose | Runs existing detectors on sampled frames. Writes suggested boxes to `shed_dataset/proposals/`. | Check what they miss or misclassify. |
| Review | Opens the offline editor with the proposals already drawn. Resumes older pending images too. | Accept, correct, confirm empty or skip. |
| Export | Validates and builds the gallery and `PoultrySense-Shed.zip` when the review queue is complete. | Inspect the export and run the separate Colab notebook. |

Five minutes at 30 fps contain **9,000 original frames**. The default interval gives **about 100 sampled images**, typically 80 train and 20 validation from those five clips if every sample is distinct. The exact file chosen for validation depends on the previous imports and filename order. Five more clips do not automatically create another test set. Keep truly new test footage in `videos/test/` for independent manual checks.

**Do I draw everything myself?** Review every image you include. Keep the correct proposals. Add the missing objects and fix incorrect boxes. If the image has two birds and three eggs and the editor proposes two birds and two eggs correctly, draw just the missing egg and save. If all five are correct, press **S**. If all are missed, draw all five. A blank proposal can mean the detector failed. Press **N** only when you have verified that neither class is present.

The default proposal models are `models/yolo11n.pt` for birds and `models/poultry.pt` for eggs. With `--weights models/model2.pt`, one trusted custom model proposes both classes. Existing labels and cached proposals are skipped. The command never silently replaces them. The preview you see on your phone uses a separate exported ONNX file.

In this project 26 sampled frames are still pending. Finishing the new videos alone may leave the current ZIP unchanged. You can explicitly [export only the saved labels](#review-boxes) while postponing difficult frames. Consider returning to them later so crowded scenes are represented.

## Questions for a project review

**What did you build yourself?** I adapted a pretrained detector to two classes and built the import and review pipeline, browser inference, nest filter, reporting rules, access controls, ledger, dashboard and deployment. I used Ultralytics for the model and ONNX Runtime Web for browser inference.

**Does it track an individual hen?** The [browser tracker](#track-individual-birds) links nearby detections. Python uses ByteTrack to associate detections across frames. A track ID can change after an occlusion. Persistent identification requires a separate identifier, such as a mapped marker. This system cannot attribute an egg to a specific hen from box proximity alone.

**Does 61.8% mAP50 mean it counts correctly 61.8% of the time?** No. mAP50 summarizes detection performance over confidence cutoffs and classes with a box match threshold of 0.5 IoU. Daily counting quality needs a separate comparison with real collections. The [test results](#current-model-and-limitations) show why reporting per class matters.

**How do you explain precision and recall?** In the small egg test, 28 predictions matched labels, one was extra and seven eggs were missed. Precision is 28 ÷ 29, or 96.6%. Recall is 28 ÷ 35, or 80%. The examples came from a small number of related scenes. Results on new phones and farms may differ.

**Why might the model miss a white egg?** The dataset contains many speckled eggs, and the shape changes with distance, glare and fingers. Add paired clips of hands with and without eggs, empty nests, several lighting conditions and different phones. Keep an independent recording for evaluation.

**How would you validate production?** Record a day of manual nest checks and collection times. Compare the day's true collected count plus the change in nest inventory against the estimate. Inspect overcounts, missed increases and pauses after collection separately.

Further reading from Ultralytics includes [YOLO11 models](https://docs.ultralytics.com/models/yolo11/), [object detection and YOLO labels](https://docs.ultralytics.com/datasets/detect/) and [detection losses](https://docs.ultralytics.com/reference/utils/loss/).

---

## Camera and sign-in

### Track individual birds

Use the normal **browser camera** on the hosted site or the local `start.py` dashboard. The separate `--camera` Python server uses ByteTrack and its own controls. Use one fixed view, stable lighting and a single device for recording. Moving the camera can make a stationary bird look active.

1. In **My flock → Register bird**, give the bird a name and a unique tag such as `H01`. For a weighing station use the [RFID reader code](#measure-individual-food-intake). The tag is a database ID. It can be used without an RFID reader.
2. **With a marker** choose a unique number from 0 to 49. Open the bird’s name and choose **Download marker**. The SVG uses OpenCV ArUco 4×4, with a white border. For an existing bird, enter a number and press **Save marker** first. To test, show the code inside one detected bird box on a printed photograph. Keep it clear, flat and large enough to read. Ask a qualified poultry professional about suitable identification for live birds before field use.
3. **Without a marker** leave the field empty. In **Overview → Start camera** turn off Egg check and turn on **Save individual activity**. Choose the track number and the matching registered bird, then tap **Link**. A temporary number is valid only for that view. Use **Unlink** if the assignment looks wrong. A lost or ambiguous track needs linking again.
4. With saving enabled, automatic identification requires two matching marker scans in a single bird box. A duplicate marker, overlapping birds or a missing track can interrupt monitoring. The same visible marker can restore identity after re-entry. No appearance model has been trained to recognize an unmarked bird across sessions.
5. Watch the live movement percentage and still timer. After about 30 seconds of continuous identification, the browser sends a movement summary to the owner’s farm. Frames and trajectories stay in the browser. **Save counts to farm** controls the separate nest ledger. **Egg check** disables both kinds of saving. Guests cannot save.
6. Tap the bird’s name for recent movement, comparable activity windows and eight dates of laying records in Indian Standard Time. **Record confirmed egg** adds one individual record. **Confirm no egg today** is for a checked day with no egg. A dash means unknown. If two birds share a nest, leave the layer unknown unless you can independently confirm it.

Drawing a nest enables a review prompt after a single identified bird occupies the region for at least three seconds and the visible count rises by one for at least four frames over two seconds. The prompt expires as a candidate if the visit ended more than 15 seconds before the increase. A newly visible egg might have been hidden. The app never credits an egg to a bird automatically.

**How to read the alerts**

| Signal | Rule |
| --- | --- |
| Movement | Fraction of sampled intervals with a position change of at least 10% of the shorter box dimension, with a small minimum to reduce jitter. A marked bird uses the marker centre. A manually linked bird uses the box centre. |
| Stillness | At least five minutes of consecutive zero-movement samples in one session. A stale feed or a long gap breaks the calculation. Check the video and resting conditions. |
| Lower activity | Six-hour activity below 60% of the bird’s usual level. At least four hours with ten observations each and three comparable earlier days are required. Fewer feeder reads can raise the alert level. |
| Laying change | Both previous complete days were confirmed zero after laying on at least three of the preceding five days. Missing records alone cannot trigger this check. |
| Unseen | No new activity sample for over 15 minutes after a previous one. Check the field of view, camera and tag. |

These are pilot thresholds for review. Rest, lighting changes and detection errors can all affect them. The app cannot diagnose disease. Verify flagged observations in person and seek veterinary advice when appropriate.

### Measure individual food intake

**Start with a digital kitchen scale.** Sign in as the owner and open **My flock → bird name → Weigh visit**. Let one identified bird use one tray. Weigh the same tray on a level surface before the bird arrives and after it leaves. Recover and weigh any food spilled outside the weighing platform. Enter all three readings in grams. Confirm one bird, stable weights and no top-up, then tap **Save visit**. Skip the visit if another bird joined, feed was refilled or the bird cannot be identified.

```text
250 g before − 238 g after − 2 g spilled outside the scale = 10 g estimated
```

Food still inside a spill catcher on the scale is already in the final weight. Subtracting it again would underestimate intake. Unrecovered spillage or feed carried away inflates the estimate. A peck, an RFID scan and a decrease in a communal hopper cannot establish how much one bird swallowed.

**Where the data goes.** Each saved visit includes a bird ID, weights, source, net grams and receipt time in the farm event log. **Activity** shows the latest 60 events. The profile shows the last 24 hours and eight calendar days in IST. A dash means no measurement. A measured manual zero is different. The flock’s feeder-read count covers six hours and includes weighed visits. A bird’s daily sum only covers observed visits. Use all feeding locations consistently before interpreting totals.

The prototype raises **Inspect** if weighed feed falls below 60% of the mean of at least three earlier qualifying 24-hour windows out of seven. Each window, including the current one, needs two or more visits spanning at least six hours. This is a pilot rule. Missed visits, scale drift or a broken reader can cause a low total. Check the equipment and observe the bird. A bird that stops visiting entirely has missing data and this rule will miss it.

#### Automatic weighing station

Build one station per simultaneous feeder opening. A fixed divider should allow one bird at a time to reach the weighed food, with room to withdraw freely. Avoid gates that could trap a bird. Keep normal feed access available throughout trials.

```mermaid
flowchart LR
    ID[RFID reader and tag] --> ESP[ESP32]
    IR[Entry beam] --> ESP
    Tray[Tray and spill catcher] --> LC[Load cell]
    LC --> HX[HX711] --> ESP
    ESP -->|HTTPS over Wi-Fi| Farm[Farm event log]
    Farm --> Profile[Bird profile]
```

| Part | Purpose and wiring for the ESP32 DevKit |
| --- | --- |
| ESP32, regulated USB supply, cable, Wi-Fi, enclosure and protected wiring | Runs the station. Use 3.3 V compatible signals and a common ground. |
| Single-point load cell, rigid base, tray and catch lip | Select a capacity above the full assembly, for example 1–5 kg. Keep the perch and walls off the scale. Check resolution at actual feeding weights. |
| [HX711 load-cell amplifier](https://learn.sparkfun.com/tutorials/load-cell-amplifier-hx711-breakout-hookup-guide) | DOUT to GPIO16 and clock to GPIO17. Test at 10 samples/s. |
| [MFRC522 RFID reader](https://www.nxp.com/docs/en/data-sheet/MFRC522.pdf) and one suitable ID per bird | 13.56 MHz ISO/IEC 14443 A compatible tags. Common 125/134.2 kHz animal tags need another reader. SS 5, reset 22, SCK 18, MISO 19, MOSI 23. |
| 3.3 V compatible infrared break beam | Active-low output to GPIO25. It must stay blocked throughout the visit. The reader needs to see the same tag throughout. |
| Reference weights and an independent scale | Calibrate and verify the estimate. A camera is optional for reviewing identity and movement. |

**Bench setup**

1. Start with loose test tags and weights. Check the reader’s range at the intended position. An antenna near the feed bowl may miss a tag on a leg. Obtain advice on appropriate poultry identification and fit before trying any wearable, especially with quail. Keep wiring and electronics inaccessible to birds.
2. Copy `firmware/src/config.example.h` to the ignored `firmware/src/farm_config.h` once. Set Wi-Fi, the HTTPS site without a trailing slash, its root CA and the private device token. Keep the servo disabled. The optional DHT22 uses GPIO27. Missing sensor readings are independent of intake.
3. With `ENABLE_INTAKE 0`, open Serial Monitor at 115200. Register each uppercase **Tag ID** exactly as printed by the reader, including any leading zeroes. A camera marker and an RFID code can belong to the same profile. An existing ID such as `H01` can be used for manual measurements. The firmware currently sends the exact reader UID.
4. Average several raw readings with the empty tray and catcher. Set `EMPTY_COUNTS` to that value. Add a known mass and set `COUNTS_PER_KG = (loaded counts − empty counts) / mass in kg`. Keep the sign. Check known 2, 5, 10 and 20 g changes at multiple tray positions. Firmware stability limits are provisional. Small quail visits can fall below the 1 g reporting threshold.
5. Set `ENABLE_INTAKE 1` and `ENABLE_FEEDER 0`. Build locally, then upload only to the intended bench board. In this mode the scale belongs to the tray. The separate hopper reading is unavailable and the sensor panel can indicate a missing feed reading.

```powershell
.\.edge\Scripts\python -m pip install platformio
.\firmware\build.ps1
# Only when ready to flash the connected board
.\firmware\build.ps1 -Upload
.\.edge\Scripts\python -m platformio device monitor -b 115200
```

6. Leave the beam clear for several seconds. Block it while presenting one tag, remove a known mass, then unblock it and let the tray settle. Check the serial HTTP result and the bird’s profile. Repeat with two tags, no tag, a refill, wobbling tray and a quick second entry. Inspect all discrepancies before any farm trial. Compare at least 20 known changes against the independent scale and record average absolute error, missed visits and wrong assignments.

The firmware waits for at least eight stable readings over 650 ms within a 0.5 g range, checks repeated matching tag reads and waits one second after exit before weighing again. A conflicting tag, detected collision, long tag gap, unstable weight, re-entry or a loss outside 1–100 g discards the visit. These checks cannot detect every simultaneous bird. The physical divider and a weighed spill catcher matter. The station sends zero external spill. It retries a failed connection or server error once with the same event ID. An outage, reboot or visit during a network call can leave a gap. There is no offline queue.

Owner entries use `POST /api/intake` and hardware uses `POST /api/device/intake` with the device key. The server computes the net, validates the registered tag and ignores duplicate IDs. A test payload would create a real record if sent to a live farm.

```json
{"id":"bench-001","tag":"04AB1234","before_g":250,"after_g":240,"spill_g":0,"confirmed_single_stable":true}
```

### Behaviour preview

In the hosted owner dashboard choose **Overview → Start camera**, turn off **Egg check** and enable **Behaviour preview**. The optional model downloads about 3.8 MB. YOLO locates birds and eggs. The browser samples clear bird tracks in turn and runs a MobileNetV3 Small classifier on the bird crop and recent box movement. It shows standing, pecking, walking or uncertain below a 0.70 score. The score is uncalibrated. The overlay expires after 1.5 seconds. These guesses stay in the browser and do not change food, egg or health records.

We used [NESTLER – Poultry Behaviour Analytics Detection Dataset, v1](https://doi.org/10.5281/zenodo.20924893), collected and curated by RINISOFT and distributed by NESTLER Horizon Project under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The six recordings come from Bulgaria and Rwanda. Changes include sampling alternate frames, aligning tracks with action labels, cropping to 128 × 128, computing half-second motion features and training a classifier with TorchVision pretrained weights. The second experiment also used horizontal flips on training crops. Available actions in the processed labels cover three classes. Lying, feed mass, illness, laying and quail behaviour have no usable targets here. Treat these automated labels as provisional.

| Split | Recording IDs | Standing | Pecking | Walking |
| --- | --- | ---: | ---: | ---: |
| Train | 4, 9, 11 | 2,619 | 1,610 | 256 |
| Validation | 7 | 896 | 728 | 63 |
| Test | 8, 10 | 492 | 712 | 91 |

**Results.** The [frozen backbone](docs/behaviour-results.json) achieved 0.483 validation macro F1, compared with 0.442 for [fine-tuning the final blocks](docs/behaviour-tuned.json). Macro F1 gives each action equal weight. The first model was selected by validation score. On 1,295 held-out crops it achieved **43.6% agreement** and **0.372 macro F1**. The second scored 45.1% and 0.362. Always guessing pecking would reach 55.0% agreement on these crops. Raising the display threshold to 0.70 gave 41.2% agreement on 64.9% of crops in the selected run. These are weak results from two short clips using supplied boxes. They do not measure the complete camera pipeline. The test data has now been inspected. Reserve new recordings before further development.

**Reproduce on CPU** after the [local setup](#local-setup). The training script uses PyTorch and TorchVision installed with Ultralytics. It leaves the numbered YOLO files unchanged.

```powershell
.\.edge\Scripts\python -m pip install onnx==1.19.1
.\.edge\Scripts\python vision/download_behaviour.py
.\.edge\Scripts\python vision/train_behaviour.py
.\.edge\Scripts\python vision/train_behaviour.py --tune
```

The downloader verifies the 12 selected ZIP members by CRC32. Source clips and JSON stay in `dataset/nestler`. The training command writes local features, a checkpoint, an ONNX export and metrics to `runs/behaviour`. The second run uses its `tuned` subfolder. The tested copy is `models/behaviour.onnx`. Replace it only after review. Rebuild the feature caches if you change crop preprocessing or input data. The Colab bird/egg workflow remains separate.

**Next experiment.** Manually review short tracks from several sessions in your own shed. Mark actual feeding, ground pecking, resting and walking with start and end times. Keep the scale log synchronized and reserve complete new sessions for evaluation. Measure action precision and recall separately from gram error and missed visits.

### Using public training data

Public annotations can expand the variety of birds and backgrounds. The [NJAu chicken video collection](https://huggingface.co/datasets/njau-hjx/mating-video-analysis/blob/main/README.md) lists 1,056 labelled detection images and 14 annotated tracking videos. The [NESTLER behaviour dataset](https://zenodo.org/records/20924893) includes posture and movement labels. Neither provides a history of which bird laid each egg in this shed.

Check the licence and annotation format before use. Keep source and attribution records. Map detection labels to `0 bird` and `1 egg`, review all visible eggs in chicken-only data, and exclude incompatible labels. Keep tracking IDs in a separate evaluation file. Never use an identity number as a YOLO class. Keep recording groups together and reserve local test footage from training. The video importer expects raw videos and does not import a third-party annotation ZIP directly.

### Try a single egg

1. Open the [dashboard](https://poultrysense.onrender.com/dashboard) directly in Chrome or Safari over HTTPS. The public homepage shows an illustrative image.
2. Enter the farm owner's access key or a private camera pass. On your phone you can leave the laptop switched off.
3. In **Overview**, tap **Start camera** and allow camera permission. Wait for the model and runtime to load (about 22 MB initially). Switch to the rear camera if needed.
4. Turn on **Egg check** for a handheld trial. It shows possible eggs down to a 25% model score, hides bird detections and disables saving. A score is a model output, not a measured probability of correctness.
5. Put one egg on a dark, matte surface in diffuse light. Keep its whole outline visible, roughly one sixth of the picture height, away from glare and fingers. Move slowly, let focus settle and try a second distance. Compare an empty frame too.
6. Keep the screen awake and the dashboard visible. Leaving Overview, hiding the tab or pressing **Stop camera** stops capture. Video is processed on the device. The owner chooses separately whether to send counts and individual movement summaries. Uploading a recording is a separate action.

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

In VS Code select **Python → Select Interpreter** and choose `.edge\Scripts\python.exe`. The commands use that interpreter explicitly. The download helper checks the hashes of the baseline bird and egg models. Git tracks the initial browser model. Install Google Chrome to compare models. Source video, custom PyTorch checkpoints, database and training dataset are private and must be restored separately on a fresh PC.

| Command | Purpose |
| --- | --- |
| `.\.edge\Scripts\python start.py` | Local dashboard with the locally selected browser detector. |
| `.\.edge\Scripts\python start.py --camera` | Server webcam, Python tracking and automatic local reporting with the two baseline models. |
| `.\.edge\Scripts\python start.py --camera --weights models/model2.pt` | Python camera with this PC’s second checkpoint. |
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
.\.edge\Scripts\python vision/update_dataset.py --prepare-only --weights models/model2.pt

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
7. Confirm the checkpoint exists and inspect the sample predictions. Run the final export cell. Download **PoultrySense-results.zip** to Downloads. Keep this ZIP private because its plots may show your footage.
8. Keep the original **PoultrySense-Shed.zip** in the project root until the comparison finishes. Use the next command on the PC that holds your numbered models.

## Test and replace the detector

### One command after Colab

From the project folder, with Google Chrome installed, run this in PowerShell. The updater starts its own hidden browser. You can leave the dashboard closed.

```powershell
.\.edge\Scripts\python vision/update_model.py
```

Or choose **Terminal → Run Task → PoultrySense · Import and compare latest Colab ZIP** in VS Code.

1. Finds the most recently modified `PoultrySense-results.zip` in your Downloads folder, including copies such as `PoultrySense-results (2).zip`. Use `--zip "D:\path\results.zip"` for a different location.
2. Saves the checkpoint as `models/modelN.pt`, the browser export as `models/modelN.onnx` and reports under `runs/modelN/`. Only learned weights compatible with the bundled YOLO11n graph are accepted. The updater never executes the downloaded PyTorch checkpoint.
3. Assigns the next number **on this PC at import**. Identical browser weights reuse their number, even if the ZIP was renamed. A model keeps its number when it loses the comparison. The general pretrained files `yolo11n.pt` and `poultry.pt` have separate jobs.
4. Runs both browser detectors on the same validation frames. The terminal shows matches, extra detections, misses, precision, recall and F1. See `runs/modelN/val-vs-modelK.json` for the exact figures.
5. Activates a passing detector. Stop and restart **Start camera** on each device to see the new model number beside the live counts. The browser always loads the chosen ONNX export. Python webcam workers still use the file selected with `--weights`.

**How a model wins** · A match needs the correct class and at least 50% overlap by intersection over union. A label can match once. The normal camera thresholds are 36% for birds and 60% for eggs. Precision is the fraction of detections that match. Recall is the fraction of labels found. F1 is the harmonic mean of the two.

The default rule requires at least 10 validation images and labels for both classes. Average F1 across birds and eggs must increase by at least **one percentage point**. Neither class can lose F1. Both false egg detections and missed eggs must stay the same or decrease. The updated notebook records a dataset checksum. A mismatch blocks activation. Older ZIPs lack this check, so use them only with their original data.

### Test without changing the live app

```powershell
# Import and compare the latest ZIP while keeping the current detector
.\.edge\Scripts\python vision/update_model.py --dry-run

# List the versions on this PC and compare a specific number
.\.edge\Scripts\python vision/update_model.py --list
.\.edge\Scripts\python vision/update_model.py --compare model3

# Independent held-out evaluation after choosing a model
.\.edge\Scripts\python vision/update_model.py --test model3

# See boxes on a video, then optionally try the webcam. Press Q to exit.
.\.edge\Scripts\python vision/monitor.py --weights models/model3.pt --source "videos/egg1.mp4" --conf 0.36
.\.edge\Scripts\python vision/monitor.py --weights models/model3.pt --source 0 --conf 0.36
```

Replace `model3` with your number. Only open trusted `.pt` files. These preview commands keep counts out of the farm. Use `videos/egg1.mp4` for a quick check and a fresh clip in `videos/test/` for a more meaningful one. Look for false eggs in an empty nest, missed eggs next to each other, and extra boxes on crowded birds. Python and browser predictions can differ slightly. Use the browser validation report for the activation decision. Repeated tuning against the test set makes it less informative.

### Publishing and rollback

The owner PC uses `MODEL_SITE=https://poultrysense.onrender.com` and the matching `ADMIN_TOKEN` in its private `.env`. Only a passing browser model is uploaded to the farm. The updater checks the live version and checksum before publishing and verifies the download afterward. MongoDB keeps one active detector across farm resets and code deployments. The project ships with `model2` as its initial browser detector. No Git push or Render redeploy is needed for a new set of weights.

With `MODEL_SITE` absent, the command updates only the local SQLite-backed dashboard started by `start.py`. A training collaborator should use `--dry-run` and send the results ZIP to the owner privately. Never share the owner key. Keep private backups of `models/`, `runs/`, `.local/active-model.json`, `.local/previous-model.json` and your dataset. A fresh clone only has the packaged browser model.

If a network error interrupts verification, rerun the same command with the same ZIP. If the live detector differs from both local versions, restore your original model folder and active pointer from backup before retrying. If the new detector performs poorly in real conditions, this command switches back to the previous active version after a successful promotion.

```powershell
.\.edge\Scripts\python vision/update_model.py --rollback
```

**Local training option** · For an existing dataset with pending labels, extract the curated ZIP to a fresh folder first. The command regenerates a local YAML path. CPU training can be slow.

```powershell
Expand-Archive .\PoultrySense-Shed.zip -DestinationPath .\runs\labelled
.\.edge\Scripts\python vision/train.py --dataset runs/labelled --check
.\.edge\Scripts\python vision/train.py --dataset runs/labelled --epochs 30 --size 416 --batch 4
```

### Current model and limitations

The pilot **model1** and the second local run **model2** are separate checkpoints. Model2 trained at 416 px with batch 8, the first 10 layers frozen, AdamW and seed 17. Training stopped at epoch 20 of 22 and kept epoch 12. The best validation mAP50 was 0.618.

**First Colab comparison** · Model3 found 46 of 56 labelled eggs on 25 validation frames. Model2 found 44. Extra egg detections increased from 9 to 11, so model2 stayed active. The results below are a separate browser test on 11 held-out frames.

| Model | Class | Matched | Missed | Extra | Precision | Recall |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| model2 | Bird | 16 | 32 | 39 | 29.1% | 33.3% |
| model3 | Bird | 22 | 26 | 48 | 31.4% | 45.8% |
| model2 | Egg | 28 | 7 | 2 | 93.3% | 80.0% |
| model3 | Egg | 31 | 4 | 4 | 88.6% | 88.6% |

These are frame-level measurements against approximate labels. They do not measure unique birds, daily production or performance on all phones. Check totals by hand. Add independent, carefully labelled clips, including empty scenes.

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
.\.edge\Scripts\python vision/monitor.py --weights models/model2.pt --source 0 --select-nest --publish
Remove-Item Env:DEVICE_TOKEN, Env:FARM_URL
```

## How the parts fit

| Path | Responsibility |
| --- | --- |
| `app.py`, `start.py` | FastAPI routes, authentication, local SQLite, counters and local startup |
| `mongo_store.py`, `cloud_media.py`, `sharing.py` | Atlas persistence, cloud media, invitations and optional local sharing |
| `static/landing.*`, `static/index.html`, `static/app.js`, `static/style.css` | Public site, sign-in, navigation, flock and settings |
| `static/mobile.js`, `static/detector.mjs`, `static/ort/` | Browser camera, image padding, ONNX Runtime Web worker and duplicate-box suppression |
| `static/tracking.js`, `static/aruco/` | Browser tracks, marker scans, movement windows and nest visit review. Includes [js-aruco2](https://www.npmjs.com/package/js-aruco2) 2.0.0 with its licence and OpenCV dictionary notice. |
| `static/camera.js`, `static/production.js` | Python preview bridge, nest selection, totals, graphs and collection actions |
| `static/contribute.*`, `static/sharing.js` | Guest uploads, training downloads and owner inbox |
| `vision/update_dataset.py`, `extract.py`, `auto_label.py`, `annotate.py` | Recording fingerprints, frame sampling, draft boxes and review |
| `vision/export_shed.py`, `train.py`, `evaluate.py`, `PoultrySense_Colab.ipynb` | Gallery, validation, ZIP packaging, training and evaluation |
| `vision/update_model.py`, `vision/browser_score.py`, `model_store.py` | Numbered imports, browser comparison, activation, cloud publication and rollback |
| `vision/monitor.py`, `live.py`, `worker.py` | Python YOLO, ByteTrack, camera lifetime and optional marker reporting |
| `models/`, `videos/`, `shed_dataset/`, `runs/`, `data/` | Models, original footage, labelled data, experiment outputs and local farm storage |
| `vision/download_behaviour.py`, `vision/train_behaviour.py` | Public behaviour clips, training and held-out evaluation |
| `static/behaviour.js`, `static/behaviour.mjs`, `models/behaviour.onnx` | Experimental browser classification on tracked birds |
| `firmware/src/intake.h`, `tests/feeder.cpp` | Weighing state machine and simulated visits |
| `firmware/`, `tests/`, `.vscode/` | ESP32 prototype, checks and VS Code run tasks |

For the standalone Python monitor, ByteTrack IDs are temporary. To enable persistent identification, map printed ArUco markers to registered tags in a private copy of `vision/tags.example.json` named `vision/tags.json`. Test with `.\.edge\Scripts\python vision/check.py`. RFID feeder visits and visible camera counts are separate observations.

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
.\.edge\Scripts\python tests/bird_tracking.py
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
| Site still shows the previous detector | Check the validation decision and `--list`. Confirm the live download was verified. Reload the dashboard and restart the camera. |

Keep recordings, local databases, training archives, API keys, device configuration and training outputs out of commits. Check model and runtime licensing before wider distribution.
