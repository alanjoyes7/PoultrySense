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
6. Evaluate the chosen model on separate test footage. Export to ONNX, compare the browser output, then deploy the selected file. The [model updater](#test-and-replace-the-detector) checks validation first and requires the final test before activation.

The local pilot used batch 8, 416-pixel inputs and a maximum of 22 epochs. Epoch 12 performed best. Training ended at epoch 20 after eight epochs without improvement. The Colab notebook is a **new experiment** with a different schedule. It can run for up to 60 epochs and starts from the general pretrained model again. Use the combined dataset so it sees the older examples too.

## Where one egg goes

**Start camera** runs detection. The display can say **Eggs 1** without creating a production entry.

| Mode | What appears | What gets recorded |
| --- | --- | --- |
| Browser preview, default | Birds ≥ 36%, eggs ≥ 60% | Nothing from the camera |
| Owner with Save nest counts enabled | Normal detections and save status | Stable observations and eligible increases |
| Owner with Save bird activity enabled | Numbered tracks, linked identities and movement summaries | Individual activity for linked birds only |
| Python server started with `--camera` | Local video with temporary bird IDs | Its own reporting logic saves stable counts automatically |
| Standalone `vision/monitor.py` | Python preview | Only sends observations with `--publish` |

### A counting experiment

Start with a balance of zero, no previous production today and an unpaused nest. Use the **owner** account, open **Camera tools → Save** and turn on **Save nest counts**. Each row assumes a stable reading or a confirmed action.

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

The browser detects across the full frame, then checks whether each egg's **centre** is inside the selected region. Birds are counted across the whole view. A tight box around one egg could exclude the next one. Use **Clear nest** if the whole scene matters. Drawing a live region does not add a training label. Switching cameras clears the selected region.

## Five videos worked example

Suppose you add five new, different, 60-second videos at 30 frames per second directly under `videos\`. In PowerShell, from the project folder, run:

```powershell
.\.edge\Scripts\python vision/update_dataset.py
```

| Stage | Work done by the program | Your role |
| --- | --- | --- |
| Discover | Checks video hashes against `dataset/sources/shed/imports.json`. Skips known files and reserved tests. | Wait for file copies to finish. |
| Split | Assigns whole recordings before extracting frames. Every fifth new loose recording goes to validation. | Keep related clips in the same split. |
| Sample | Takes frames at approximately 0, 3, 6, …, 57 seconds. Skips exact duplicate images. | Change the interval only if needed, e.g. `--seconds 2` for new clips. |
| Propose | Runs existing detectors on sampled frames. Writes suggested boxes to `dataset/sources/shed/proposals/`. | Check what they miss or misclassify. |
| Review | Opens the offline editor with the proposals already drawn. Resumes older pending images too. | Accept, correct, confirm empty or skip. |
| Export | Validates and builds the gallery, local YOLO folder and `PoultrySense-T4.zip` when the review queue is complete. | Inspect the export and run the separate Colab notebook. |

Five minutes at 30 fps contain **9,000 original frames**. The default interval gives **about 100 sampled images**, typically 80 train and 20 validation from those five clips if every sample is distinct. The exact file chosen for validation depends on the previous imports and filename order. Five more clips do not automatically create another test set. Keep truly new test footage in `videos/test/` for independent manual checks.

**Do I draw everything myself?** Review every image you include. Keep the correct proposals. Add the missing objects and fix incorrect boxes. If the image has two birds and three eggs and the editor proposes two birds and two eggs correctly, draw just the missing egg and save. If all five are correct, press **S**. If all are missed, draw all five. A blank proposal can mean the detector failed. Press **N** only when you have verified that neither class is present.

This PC uses the verified `models/model1.pt` checkpoint for both classes by default. A fresh installation with no local selection uses `models/yolo11n.pt` and `models/poultry.pt` as fallbacks. Existing labels and cached proposals are skipped. The command never silently replaces them. The preview you see on your phone uses a separate exported ONNX file.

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

### Camera controls

The temporary **Balanced** detector runs on this device for live cameras, videos and photos. It takes closer views when eggs are grouped or small birds overlap. Allow about 63 MB for the first model download. A **Basic fallback** notice means the registered model is running alone. [How the detector works and validation results](docs/COMBINED_TRIAL.md) · [Project file guide](docs/FILE_GUIDE.md)

#### Two-minute phone check

1. Open the [dashboard](https://poultrysense.onrender.com/dashboard) in Chrome or Safari. Refresh once and sign in. Tap **Start camera**, allow access and wait for **Live · Birds … · Eggs …**. Keep the camera tab visible. Switching away stops a live camera.
2. Leave both saving options off. Try a plain table with no birds or eggs, then five eggs. Clear any existing nest selection. Hold the phone still for 5–10 seconds per view. A box appears after a successful check. Waiting longer cannot force a failed detection.
3. Point the rear camera at a fixed view with a known number of birds. Compare separated birds with a naturally crowded group. Count missing boxes and extra boxes separately. A correct total can hide a missed bird and a duplicate.
4. If something looks wrong, use **Open photo or video** to check a local image of the same view. Note your phone model, browser, actual count, displayed count, and whether the preview or just the boxes lagged. Record a private clip separately if you want to investigate a miss. The dashboard does not record the camera video.

| Scene | Expected | What to check |
| --- | --- | --- |
| Empty view | 0 birds, 0 eggs | Shadows, people and empty tray wells stay unmarked. |
| Five eggs | 0 birds, 5 eggs | One box per shell. Check the same scene in a still photo. |
| Birds together | Your visible count | No extra egg boxes on quails. Verify identities again after overlap. |

| Control | When to use it |
| --- | --- |
| **Start camera / Stop camera** | Start or release the camera on your current device. **Switch camera** changes between front and rear and starts a fresh preview. |
| **Open photo or video** | Check a local JPG, PNG or WebP up to 24 MiB, or a playable video. Try H.264 MP4 for compatibility. Neither option uploads the file or updates the farm. Videos start paused. |
| **Camera tools** | Leave closed for normal detection. **Setup** has sideways video correction and check times. **Video tools** also offers half-second review while paused. Files have no farm saving controls. |
| **Areas → Mark area** | Choose Nest, Feeder or Water, then drag on the image. Nest limits egg counting. The other two areas help estimate visits. Keep the camera fixed. **Clear nest** and **Clear stations** appear after drawing. Redrawing or clearing the nest switches nest saving off. |
| **Save → Save nest counts** | Record stable counts from one fixed nest camera. Leave off when testing. |
| **Save → Save bird activity** | Log movement for registered birds after linking tracks or identifying their markers. [Identification steps](#track-individual-birds) |
| **Activity → Download CSV** | Download the current session's estimated seconds by track, segment and optional tag. Use **Last session** to export after stopping. Export before replaying or opening another source. |
| **My flock** | **Check now** lists Inspect and Watch warnings. **Missing data** lists gaps in recent movement, weighed feed or laying checks. A bird can appear in both lists. Register birds or open a bird's name to review movement, feeding and laying, manage a marker or remove the record. Removal requires confirmation. |

[QuailWatch](static/quail.js) estimates walking from a shift of about a third of a box length over 0.8–1.8 seconds. Five seconds with little movement away from stations suggests resting. Small movements after at least two seconds near a marked station suggest eating or drinking. Approaching a tray, standing still or detector jitter can be misleading. “Apart” requires another visible track and more than three box lengths of separation for ten seconds. For two birds, both may be apart. This does not show which one withdrew. Separation seconds can overlap another action. Unknown intervals and gaps cannot be interpreted as disease. Compare manual observations with several minutes of steady footage before relying on any indication.

### Individual routine monitoring

Open **My flock → bird name**. The profile reports known observations, changes, charts and missing data. Select **Compare daily patterns** to see eight graphs. **Print or save PDF** prepares a snapshot for the browser print dialog. Whole-flock CSV includes the comparison scores and behaviour percentages. **Settings → Bird alerts** is optional on supported browsers. A visible, signed-in tab checks on dashboard refresh. It only notifies for new Watch or Inspect flags or an escalation. Reloading or signing out stops alerts. There is no background push or offline sync.

For live samples turn on **Save bird activity** and keep each identity linked. Use a fixed camera. Mark Feeder and Water areas before comparing visits. Each continuous 30-second movement packet may include action durations. No images are needed. A lost link, blocked identity, zone edit or gap can discard partial samples. A human must verify identity after losing a manual link. The local Python webcam path can supply movement without the browser's extra behaviour fields.

**Routine match** is the percentage of assessed areas without flags. At least two are needed. The five areas are movement, feed, water visits, separation and confirmed laying. Walking, resting, prolonged stillness and movement share one vote. Estimated feeding and measured feed share one vote. Missing evidence does not count as a good result. Scores with different coverage are not directly comparable. Even 100/100 cannot rule out illness. Inspect the underlying records and the bird.

**Behaviour comparisons** use the last hour and the same hour on at least three of the previous five days. Each needs ten observed minutes. If more than half the action time is uncertain, walking, resting and station estimates are withheld. Separation only uses time with visible, unambiguous peers. All cutoffs are experimental. Each usual percentage is the median of eligible prior windows.

| Check | Change that prompts review |
| --- | --- |
| Walking | Below half the usual share when usual is at least 15% |
| Resting | At least 70% and 30 percentage points above usual |
| Possible eating or drinking | Below 40% of the usual share when usual is at least 5% |
| Apart | At least 50% and 30 percentage points above usual |

A new behaviour flag gives Watch. Changes across multiple assessed areas with a behaviour flag give Inspect. Existing stillness, feed and laying alerts remain independent. The charts show observation windows, not a log of past diagnoses. Keep manually verified findings in the downloaded review sheet.

**Replay without writing farm records** in PowerShell from the project root

```powershell
$env:HEALTH_REPLAY = ((Get-ChildItem videos -Filter 'V0*.mp4' | Where-Object Name -Match '^V(001|002|052|056|059)_').FullName -join ';')
.\.venv\Scripts\python -B tests/mobile.py
Remove-Item Env:HEALTH_REPLAY
```

The Chrome test samples up to 32 half-second checks per clip. Reported seconds sum across temporary tracks, including simultaneous birds. They cannot identify a specific animal. When no clear tracks exist there is no activity CSV.

### Practice quail monitoring without hardware

On the project laptop, use Chrome and the existing edge environment with Playwright. Run this from PowerShell. The launcher starts the same dashboard on a temporary local port, signs in to a disposable farm and starts a simulated camera. No Render login, Colab, webcam or sensors are needed.

```powershell
Set-Location -LiteralPath 'D:\Mini Project'
.\.edge\Scripts\python -B tests\quail_practice.py
```

1. **Link two birds.** Pip (Q01) has a simulated marker 0. Wait for two scans. Choose **Track 2**, **Fern · Q02** and **Link**. Keep the tab visible for about 35 seconds. Look for **Saved activity** and check **Event log** for both IDs. The numbers over the drawings are simulated detection confidence.
2. **Break identity.** Click **Overlap**. Both links should clear. Click **Separate**. Only Pip returns automatically. Relink Fern using the new number on the right bird. **Hide marker** interrupts Pip's link. **Empty** removes both tracks. A previous sample may display for 90 seconds. Missing frames do not add still time.
3. **Compare records.** In **My flock**, open each name. Pip starts with a simulated drop in movement, lower measured intake and two confirmed days without eggs. Fern starts near her usual movement and feed levels. Ash (Q03) has no observations. Check the four individual signals and their coverage. A profile shows a snapshot. Close and reopen after the next refresh to see changes.
4. **Test manual inputs.** On Ash, choose **Weigh visit**. Enter 250 g before, 238 g after and 2 g spilled. Confirm the simulated single visit to save 10 g. Record a confirmed egg and check that only Ash's individual record changes. A dash means unknown.
5. **Close the practice window** to discard the temporary database. Rerun the command to reset. For an automated browser check append `--check`. Use `.\.edge\Scripts\python -B tests\bird_tracking.py` to test a full activity save as well.

Practice replaces camera input and YOLO detections with drawings and known boxes. It exercises real marker decoding, tracking, the activity API and the same profile rules. It cannot validate real quail detection, physical marker visibility, sensor calibration or disease screening accuracy. The marker shown in the profile is the configured ID. A live confirmed link is shown under the camera. Visually similar unmarked quails cannot be reliably identified across separate visits.

### Next field check with one quail

Use the automatic trial on the dashboard. Model1 remains the registered fallback. Check whether the dashboard can follow a known bird across multiple observations. Use a separate local farm for simulated records. Do not create fake events in production.

1. **Identity and movement.** Start with a single identifiable quail and a fixed camera. Register a tag such as Q01. Open **Camera tools → Save** and enable **Save bird activity**. Link the visible track or use a verified visual marker. Compare a few minutes of the bird's actual motion with the timeline. Let it leave the frame naturally. A lost identity or a stopped camera should create a gap, never hours of inferred inactivity. Recheck the link on return.
2. **Feeding.** If you have a kitchen scale and can observe one unambiguous visit, record before, after and external spill weights in **Weigh visit**. If measurement is unavailable leave intake unknown. The camera cannot weigh feed.
3. **Laying.** Record confirmed eggs for that bird only with reliable attribution. Confirm zero only after an actual check. A nest count by itself cannot identify the layer.
4. **Review a week of observations.** On day eight, compare the previous seven complete days. Record identity losses, false alerts, missed visits and missing data. Treat an alert as a request to inspect the bird. No disease diagnosis has been validated.
5. **Collect footage alongside this work.** With permission, save short clips from different days and angles, including crowded groups, empty cages, eggs behind wire and common distractions. Start camera does not archive video. Record separately and copy clips to `videos/`. Keep clips of the same session together. Reserve a new day under `videos/test/` before importing. The test folder stays outside automatic training.

### Track individual birds

**Reading the camera labels.** A number such as #3 is temporary. A question mark means the track is ambiguous. A close, unique match can recover a screen number after a brief gap under 1.5 seconds. Missing birds never appear in counts. Recovering a number does not restore a farm link, movement history or stillness timer. Recheck the tag before trusting an observation. During partial overlap, two already confirmed marker links can continue only when both markers remain uniquely visible and motion stays unambiguous. Otherwise show the markers again or confirm a new manual link.

**Compare tracking locally.** Set `$env:TRACK_LOG = "crowd"` before running the private video replay above. Keep these detection logs in ignored `runs/tracking/`. Run `node tests/track_replay.mjs c75ebfb runs/tracking/crowd` from a checkout with that revision, then `Remove-Item Env:TRACK_LOG`. A reduction in temporary numbers measures fragmentation. It cannot prove an individual identity. Browser marker and crossing checks run with `.\.venv\Scripts\python -B tests/bird_tracking.py`.


Use the normal **browser camera** on the hosted site or the local `start.py` dashboard. The separate `--camera` Python server uses ByteTrack and its own controls. Use one fixed view, stable lighting and a single device for recording. Moving the camera can make a stationary bird look active.

1. In **My flock → Register bird**, give the bird a name and a unique tag such as `H01`. For a weighing station use the [RFID reader code](#measure-individual-food-intake). The tag is a database ID. It can be used without an RFID reader.
2. **With a marker** choose a unique number from 0 to 49. Open the bird’s name and choose **Download marker**. The SVG uses OpenCV ArUco 4×4, with a white border. For an existing bird, enter a number and press **Save marker** first. To test, show the code inside one detected bird box on a printed photograph. Keep it clear, flat and large enough to read. Ask a qualified poultry professional about suitable identification for live birds before field use.
3. **Without a marker** leave the field empty. In **Overview → Start camera** open **Camera tools → Save** and turn on **Save bird activity**. Choose the track number and the matching registered bird, then tap **Link**. A temporary number is valid only for that view. Use **Unlink** if the assignment looks wrong. A lost or ambiguous track needs linking again. The Camera tools heading shows how many birds are linked, even while closed. If two approaching birds could have swapped positions between checks, the tracker can pause both links. Two birds stopping close together can also trigger this precaution.
4. With saving enabled, automatic identification requires two matching marker scans in a single bird box. A duplicate marker, overlapping birds or a missing track can interrupt monitoring. The same visible marker can restore identity after re-entry. No appearance model has been trained to recognize an unmarked bird across sessions.
5. Watch the live movement percentage and still timer. After about 30 seconds of continuous identification, the browser sends movement and eligible behaviour summaries to the owner’s farm. Monitoring sends summaries only. **Save nest counts** controls the separate nest ledger. Opening a local file disables both kinds of saving.
6. Tap the bird’s name for recent movement, comparable activity windows and eight dates of laying records in Indian Standard Time. **Record confirmed egg** adds one individual record. **Confirm no egg today** is for a checked day with no egg. A dash means unknown. If two birds share a nest, leave the layer unknown unless you can independently confirm it.

Mark the nest and let the initial egg count settle before a visit. A prompt requires a single identified visitor for at least three seconds and one extra visible egg above the pre-visit count for at least four frames spanning two seconds. An egg hidden by that visitor and then uncovered does not count as an increase above the starting count. Gaps of 1.5 seconds or longer reset the visit. The prompt expires as a candidate if the visit ended more than 15 seconds before the increase. A newly visible egg might have been hidden. The app never credits an egg to a bird automatically.

**How to read the alerts**

| Signal | Rule |
| --- | --- |
| Movement | Fraction of sampled intervals with a position change of at least 10% of the shorter box dimension, with a small minimum to reduce jitter. A marked bird uses the marker centre. A manually linked bird uses the box centre. |
| Stillness | At least five minutes of consecutive zero-movement samples in one session. A stale feed or a gap over 45 seconds between browser reports breaks the calculation. Browser reports normally arrive every 30 seconds. Check the video and resting conditions. |
| Lower activity | Six-hour activity below 60% of the bird’s usual level. At least four hours with ten observations each and three comparable earlier days are required. Fewer feeder reads can raise the alert level. |
| Laying change | Both previous complete days were confirmed zero after laying on at least three of the preceding five days. Missing records alone cannot trigger this check. |
| Unseen | No new activity sample for over 15 minutes after a previous one. If the six-hour comparison still shows an activity drop, the warning stays visible alongside the gap. Check the field of view, camera and tag. |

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

**First installation**

Use the [wiring, shopping list and commissioning guide](docs/HARDWARE.md). After wiring the specified ESP32 and connecting USB, run this in PowerShell on the owner PC.

~~~powershell
.\.edge\Scripts\python -m firmware.setup install
~~~

Confirm the target before flashing. The wizard reads the server address and device token from the private project configuration, prompts for Wi-Fi and checks the beam, reader, tray and server. Use two different known weights. Register tag IDs in Flock. The board retains calibration across power cycles. Run the bench tests before using measurements with birds. For a build without hardware use `check` instead of `install`.

The firmware waits for at least eight stable readings over 650 ms within a 0.5 g range, checks repeated matching tag reads and waits one second after exit before weighing again. A conflicting tag, detected collision, long tag gap, unstable weight, re-entry or a loss outside 1–100 g discards the visit. These checks cannot detect every simultaneous bird. The physical divider and a weighed spill catcher matter. The station sends zero external spill. It retries a failed connection or server error once with the same event ID. An outage, reboot or visit during a network call can leave a gap. There is no offline queue.

Owner entries use `POST /api/intake` and hardware uses `POST /api/device/intake` with the device key. The server computes the net, validates the registered tag and ignores duplicate IDs. A test payload would create a real record if sent to a live farm.

```json
{"id":"bench-001","tag":"04AB1234","before_g":250,"after_g":240,"spill_g":0,"confirmed_single_stable":true}
```

### Behaviour preview

The optional research classifier has been retired from the app. The current browser estimates behaviour from motion and marked areas. The experiments below are retained as research history.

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

The downloader verifies the 12 selected ZIP members by CRC32. Source clips and JSON stay in `dataset/sources/nestler`. The training command writes local features, a checkpoint, an ONNX export and metrics to `runs/behaviour`. The second run uses its `tuned` subfolder. The tested copy is `models/behaviour.onnx`. Replace it only after review. Rebuild the feature caches if you change crop preprocessing or input data. The Colab bird/egg workflow remains separate.

**Next experiment.** Manually review short tracks from several sessions in your own shed. Mark actual feeding, ground pecking, resting and walking with start and end times. Keep the scale log synchronized and reserve complete new sessions for evaluation. Measure action precision and recall separately from gram error and missed visits.

### Expanded behaviour training

The website uses the Balanced camera trial and estimates activity from movement and marked zones. The separate action classifier remains an offline experiment. The two research candidates below are local files. Their v2 and v3 suffixes are independent of the numbered YOLO detectors. None of these action predictions measure feed mass or diagnose illness.

| Evaluation | Live preview | Behaviour v2 | Behaviour v3 |
| --- | ---: | ---: | ---: |
| ChickenAct, 446 clips from an unseen farm | 38.8% | 55.8% | 55.8% |
| NESTLER, 1,295 crops from the original two test recordings | 43.6% | 45.9% | 45.3% |
| Big Broiler, 498 samples from five videos | 44.8% | 35.1% | 43.4% |
| Big Broiler, 58 samples from two additional videos | 44.8% | 60.3% | 62.1% |

The percentages measure the most likely action before the browser’s 0.70 cutoff. The first two rows use three actions. Both Big Broiler rows contain only standing and locomotion examples, with peck predictions scored as errors. No test includes the errors of the live YOLO detector. Multiple samples from a video can show the same bird. The original NESTLER recordings and first five Big Broiler videos were inspected before v3 was trained. Treat these comparisons as exploratory.

**Why the live model stayed unchanged.** V3 recognised just 18 of 125 pecking clips on the unseen farm. Predicting walking for all 446 clips would already give 54.9% accuracy. V3 also scored below the live preview on the larger Big Broiler sample. Before considering deployment, collect hand-checked action intervals from several days in the target shed, hold out whole sessions and test the camera and tracker together.

**How the models learned**

- **V2** uses 4,485 NESTLER training crops and three views from each of 2,070 training clips from [ChickenVerse, ChickenAct subset](https://doi.org/10.5281/zenodo.20672799). The farm prefixes in the released files are F01–F03 for training, F04 for validation and F05 for testing. Only standing, litter pecking and walking are included. Feeding is a different action. The model trains a classifier on frozen MobileNetV3 Small features. The selected run had the highest average validation macro F1 across NESTLER and ChickenAct.
- **V3** adds a small network trained on 12,222 pairs of positions and sizes from 70 [Big Broiler](https://github.com/decide-ugent/big-broiler-dataset) recordings. It learns standing versus locomotion. Another 18 videos supply 4,015 validation pairs. A movement score adjusts the walking prediction when a recent position is available. ChickenAct supplies already cropped clips, so the movement adjustment is off there. The first Big Broiler test videos were 092, 094, 095, 099 and 101. The two additional videos were 050 and 100. Video 050 has one annotation beyond the last frame, which is excluded.

**Rerun from the project folder** using the existing `.edge` environment. A fresh installation needs the original frozen NESTLER run above first. The comparison checks its ONNX fingerprint. This run used Python 3.12, CPU PyTorch 2.16.0, TorchVision 0.29.2 and ONNX 1.19.1. For downloads, each command skips verified files and can be rerun after an interruption.

```powershell
.\.edge\Scripts\python vision/download_actions.py chickenact
.\.edge\Scripts\python vision/download_actions.py broiler --annotations-only --ids (0..101)
.\.edge\Scripts\python vision/download_actions.py broiler
.\.edge\Scripts\python vision/train_actions.py
.\.edge\Scripts\python vision/train_movement.py
.\.edge\Scripts\python tests/behaviour_model.py
```

The last command compares six inputs per model in Chrome and PyTorch. It uses saved example crops and synthetic motion, with no webcam or live database. `runs/behaviour/expanded/` holds `behaviour_v2.pt`, `behaviour_v3.pt`, the matching ONNX files, `comparison.json` and `movement.json`. A rerun replaces these local research outputs. The training commands leave deployed files alone. If you edit preprocessing, change the feature cache version in `vision/action_data.py`.

**Credits.** ChickenVerse by Ahmad Amirivojdan, Amin Nasiri, Chetan Badgujar, Shawn Hawkins, Yang Zhao and Hao Gan, [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Big Broiler by [Cardoen et al.](https://github.com/decide-ugent/big-broiler-dataset#citation), [AGPL-3.0](https://github.com/decide-ugent/big-broiler-dataset/blob/main/LICENSE). See the original NESTLER attribution above. The local experiments use sampled and resized clips, mapped labels and derived movement measurements. Keep the research weights local and review licence terms before distributing or using them commercially.

### Using public training data

Public annotations can expand the variety of birds and backgrounds. The [NJAu chicken video collection](https://huggingface.co/datasets/njau-hjx/mating-video-analysis/blob/main/README.md) lists 1,056 labelled detection images and 14 annotated tracking videos. The [NESTLER behaviour dataset](https://zenodo.org/records/20924893) includes posture and movement labels. Neither provides a history of which bird laid each egg in this shed.

Check the licence and annotation format before use. Keep source and attribution records. Map detection labels to `0 bird` and `1 egg`, review all visible eggs in chicken-only data, and exclude incompatible labels. Keep tracking IDs in a separate evaluation file. Never use an identity number as a YOLO class. Keep recording groups together and reserve local test footage from training. The video importer expects raw videos and does not import a third-party annotation ZIP directly.

### Try a single egg

1. Open the [dashboard](https://poultrysense.onrender.com/dashboard) directly in Chrome or Safari over HTTPS. The public homepage shows an illustrative image.
2. Enter the farm owner's access key. On your phone you can leave the laptop switched off.
3. In **Overview**, tap **Start camera** and allow camera permission. Wait for the model and runtime to load (about 22 MB initially). Switch to the rear camera if needed.
4. Leave saving off. Birds and eggs appear together. A score is a model output, not a measured probability of correctness.
5. Put one egg on a dark, matte surface in diffuse light. Keep its whole outline visible, roughly one sixth of the picture height, away from glare and fingers. Move slowly, let focus settle and try a second distance. Compare an empty frame too.
6. Keep the screen awake and the dashboard visible. Leaving Overview, hiding the tab or pressing **Stop camera** stops capture. Video is processed on the device. The owner chooses separately whether to send counts and individual movement summaries. Uploading a recording is a separate action.

### Record production

- Open **Camera tools → Areas**, fix the camera above **one** nest and start with an empty view. Drag a rectangle around the nest or choose **Clear nest** after drawing. The egg centre must lie inside the box.
- Enable **Save nest counts** on one device only. Multiple people can preview, but simultaneous writers share a single ledger. The browser requires at least four consistent observations spanning two seconds. The normal thresholds are 60% for eggs and 36% for birds.
- If the visible count goes from 0 to 2, the ledger adds 2. If one egg is covered and then reappears, the balance remains 2. A new high of 3 adds 1. An underestimated or inflated count can still make the ledger wrong.
- Remove all the eggs and tap **Collect eggs**. The collection reduces the nest balance and keeps today's production. Leave the empty nest visible until counting resumes. **Undo last increase** corrects a false increase.
- **Egg history** shows estimated production, collections and recent actions. Days use IST (UTC+05:30). Hosted summaries may take about 15 seconds to refresh.
- **My flock** registers and removes tagged hens. **Event log** shows observations. **Settings** controls thresholds and farm reset. Reset clears farm records and restores defaults. It leaves access keys, private samples, videos and training models intact.

### Who gets access?

**Dashboard sessions.** Enter your key on the HTTPS dashboard or your own localhost. The browser exchanges it for an HttpOnly session cookie and a separate tab value. It no longer saves the farm key in web storage. Sign in again after eight hours, a server restart, or signing in from another tab of the same browser profile. Sign out on shared devices. The access key is still visible to the person entering it and to a compromised browser. Only the owner can sign in. Guest passes and public uploads have been retired.

**Server safeguards.** Sign-in and direct key requests have a one-minute limit of 12 failed or simultaneous attempts per client address and channel. Clients behind the same proxy can share this limit. Sessions and throttling live in memory on the single web worker. A new worker starts with no sessions. External device and owner scripts still use their separate bearer credentials. Farm JSON requests need a known length of at most 64 KiB.



| Credential | Purpose |
| --- | --- |
| Owner access key, `ADMIN_TOKEN` | Manage the farm, samples and reporting. Keep private. |
| `DEVICE_TOKEN` | Authorize sensor or Python worker packets. Never send it to the browser. |


### Private training samples

On **Start camera**, open **Training samples**. Tap **Save missed detection** for a missing box or **Save wrong detection** for a false box. In smooth video mode the saved moment can differ slightly from the last detection. Keep the camera steady. Only photograph scenes you intend to store.

The editor freezes a clean photo and suggests boxes. Check alignment, especially for moving birds. Tap Remove, then tap inside a false box. For a missed object choose Bird or Egg and drag corner to corner. To change a class, remove the wrong box and draw the right one. Undo reverses your last edit. Confirm only after checking every object. Zero boxes means a verified empty scene. Review later sends just the photo for fresh desktop suggestions.

Automatic selection is off at every start. Turn it on for occasional clean photos when counts change, confidence is low or a minute passes. Selection attempts are at least 15 seconds apart. Similar frames may be skipped. Wait for confirmation before stopping. The private queue holds 80 stills until you collect them. A full queue pauses collection. Camera video and audio are never uploaded by this tool.

From the project root in PowerShell, with the matching owner key in the private .env file, run

```powershell
.\.edge\Scripts\python -B vision/pull_samples.py
.\.edge\Scripts\python -B vision/annotate.py --dataset dataset/sources/shed
```

Use --local on the first command for localhost port 8000. Sync verifies each file under videos/train before deleting its server copy. Sync imports only phone photos into training, converts complete reviews to YOLO labels without replacing existing labels, and suggests boxes for unreviewed images. Repeat after an interruption. The desktop editor skips reviewed images. Review every proposed box and missed animal or egg before training. A wrong detection can still contain real birds. Save an empty label only on a verified negative. No training, ZIP rebuild or model replacement happens during sync.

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
| `.\.edge\Scripts\python start.py --camera --weights models/model1.pt` | Python camera with the current trial checkpoint. |
| `.\.edge\Scripts\python start.py --port 8001` | Use a different port if 8000 is busy. Open the matching dashboard URL. |
| `Invoke-RestMethod http://127.0.0.1:8000/health` | Check storage connectivity. |
| `git status --short` | Inspect changes before committing. |

FastAPI serves HTML, CSS, JavaScript and API routes together. No separate frontend process is needed. The launcher binds to the local computer. Use the hosted HTTPS URL on your phone.

## Build the dataset

### What is in this release?

The December rebuild retains 17 unique recordings and 153 sampled frames. The reviewed farm subset includes all 153. Two crowded validation photos that previously lacked usable labels now have 11 bird boxes in total. Their birds overlap and one is extremely close to the camera, so treat the reference boundaries as approximate. Use **Space** to skip an ambiguous frame and **N** only when there are no birds or eggs.

| Split | Frames | Bird boxes | Egg boxes | Use |
| --- | ---: | ---: | ---: | --- |
| Train | 105 | 296 | 586 | Learn weights |
| Validation | 37 | 149 | 56 | Select a checkpoint and thresholds |
| Test | 11 | 48 | 35 | Report final performance |
| Total | 153 | 493 | 677 | Labelled export |

Each source recording stays in one split. The old mixed `egg1` frames now all belong to training. The test set contains two separate clips. The split is by recording, with similar tabletop egg scenes in validation and test. Some clips show similar locations, so these results do not establish performance on another farm. For a future final evaluation, reserve new footage from a different recording session.

### Add recordings

1. Record short steady clips at the distance and angle you will use. Include empty nests, single white and brown eggs, more than one egg, shadows, partly covered eggs, hens and confusing objects. Include hands without eggs if the camera will see them. Avoid identifiable people and private audio.
2. Copy original photos or videos into `videos\` and wait for copying to finish. Videos support MP4, MOV, MKV, AVI, M4V and WebM, subject to local decoding support. Each JPG, PNG or WebP photo supplies one frame. Loose photos go into training. Put only independent sessions in validation.
3. For explicit assignment use `videos\train\` or `videos\val\`. For loose videos, every fifth new unique recording goes to validation. `videos\test\` reserves **new** clips for independent manual testing and skips automatic import. The existing labelled test set is under `dataset/sources/shed\images\test\`. Moving an already imported video does not undo its prior use.
4. Run the following commands in order. The first prints the plan. The second samples one frame every three seconds by default, proposes boxes and opens the label editor.

```powershell
.\.edge\Scripts\python vision/update_dataset.py --dry-run
.\.edge\Scripts\python vision/update_dataset.py
```

The importer records SHA-256 fingerprints in `dataset/sources/shed/imports.json`. An identical renamed file is skipped. Re-encoded copies can have new fingerprints. Keep related clips from the same recording session together. Back up the entire dataset directory, including imports, image files and labels.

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
.\.edge\Scripts\python vision/update_dataset.py --prepare-only --weights models/model1.pt

# Resume pending labels, or inspect saved labels with backups
.\.edge\Scripts\python vision/annotate.py --dataset dataset/sources/shed
.\.edge\Scripts\python vision/annotate.py --dataset dataset/sources/shed --review

# Export only existing labels while skipping pending frames
.\.edge\Scripts\python vision/export_shed.py --labelled-only
Start-Process .\dataset\sources\shed\review.html
```

The regular update exports when every pending frame is labelled. The labelled-only command deliberately excludes pending images. Inspect the gallery and `manifest.csv` to see exactly what was included. Green boxes indicate birds and gold boxes indicate eggs. Images and labels share a stem. Each YOLO line contains class, centre x, centre y, width and height, normalized to the image. The experimental draft option includes unverified predictions. When you use the labelled-only command, follow it with the full refresh below.

## Train the hen, quail and egg detector

Hens and quails share class **0 (bird)**. Their eggs share **1 (egg)**. Only birds and eggs get boxes. A person, leg or empty background with neither class gets an empty label file. A frame waiting for annotation stays out of training. An unlabelled bird in a supposed negative image would teach the wrong lesson.

### Rebuild after adding videos

Use one command for new videos. Wait for outstanding results to be imported before rebuilding, since the Windows updater checks the exact training ZIP checksum.

~~~powershell
.\.edge\Scripts\python vision/update_dataset.py
~~~

The command finds new footage under `videos/`, proposes boxes and opens the editor for pending frames. After review, it rebuilds the local training set, the browser benchmark and the single Colab package. With no new videos, you can rebuild from existing labels using `vision/prepare_t4.py --refresh`. This uses the private source files on the owner PC. A clean Git checkout does not contain those files.

| Where | What belongs there |
|---|---|
| `videos/` | New original footage. This is the only folder you need when adding videos. |
| `dataset/yolo/` | One generated local dataset with images and YOLO labels in train, val and test splits. The class order is bird, egg. Open `training.json` for counts. |
| `dataset/sources/shed/` | Editable farm labels, recording index, proposals, gallery and the reviewed snapshot used by camera checks and limited sharing. |
| `dataset/sources/roboflow/` | Optional additional YOLO detection ZIPs. |
| `dataset/sources/` | Original archives, task-specific research data and prepared subsets. Keep these for future rebuilds. Behaviour and identity labels have different meanings from detection boxes. |
| `PoultrySense-T4.zip` | The one training ZIP to upload. Contains the same images and labels as the local dataset, the quail study plan, pinned model14, reference model4, generic YOLO11n and source notes. |
| `runs/` | Current model reports, plus the pre-reset import history in `history/legacy/`. |

Make corrections to source labels first. The builder refuses to discard changed files in the generated YOLO folder. Back up edits and reconcile them with their source before rebuilding.

### Current quail-first package

The quail-v3 ZIP preserves the mixed split of **1,343 training, 212 validation and 313 test images**. The default fine-tune starts from model1 (original model14) with 936 training views, including 371 negatives and 125 views with at least four birds. The 169-image development subset excludes known overlapping night-cage clips and hen-specific bird examples. The complete validation split remains available for comparison. Hens have been deferred. The existing detector still reports bird and egg and can recognize hens.

The study plan is in `dataset/yolo/study.json`. Inspect `vision/quail_study.py` when new related clips or hen recordings arrive. It combines known similar recording IDs and assumes newly reviewed shed footage is in scope. Public-source groupings are estimates. A crop is kept with its parent. Never treat a missed bird in a crowded frame as an empty scene.

### Earlier 23 December training snapshot

| Split | Images | Bird boxes | Egg boxes | Empty frames |
|---|---:|---:|---:|---:|
| Training | 1,324 | 2,941 | 1,917 | 371 |
| Validation | 186 | 208 | 86 | 123 |
| Test | 313 | 116 | 84 | 248 |


The earlier crowded-scene review revised 75 older labels and set aside 22 unclear shed frames and 21 unclear public training photos. The validation and test labels were revised before this round of training. The new imports added four validation images and kept every prior evaluation pair in that revised version unchanged. Earlier tables use older references. Keep the test split for the final choice. Only 11 test images come from the shed.

The builder screened 3,293 candidate pairs. It preserves original source files and records which images and crops enter the package. It sets source budgets, checks for near-duplicates, separates known recording groups, excludes photos with plastic eggs, sets aside a sideways outdoor source and flags unusually small, elongated or overlapping boxes. These checks cannot certify every object or prove that different recordings show independent scenes. The per-image decisions are in `dataset/yolo/audit.json`. Source labels remain in `dataset/sources`. The `prepared/roboflow` directory is a legacy experiment, not the balanced training set.

The 57 new iNaturalist training photos have 60 bird and 8 egg boxes. They include CC BY-NC content. Keep the experiment private and academic. See `vision/field_quail.json` for each photo, observation link, author, license, hash and annotations. If these photos are missing after restoring the other inputs, run `.\.edge\Scripts\python vision/prepare_t4.py --field-quail` before opening the notebook.

### Previous integrated detector experiment

Model9 used the 904-image training set. The previous `integrated-v1` ZIP kept those 904 pairs and added 326. In that experiment, the 182 validation and 313 test pairs stayed unchanged. That historical comparison used model4 as its starting point. Do not randomly redistribute adjacent video frames. Use a fresh Colab session so it does not reuse an earlier ZIP in /content. Confirm the training count before starting.

| Added training material | Images | Treatment |
|---|---:|---|
| [CageAwareEggDataset](https://huggingface.co/datasets/Fish916/CageAwareEggDataset) | 59 | Egg belt crops exclude hens without bird labels. Map class 2 to egg. |
| [Conveyor eggs](https://www.kaggle.com/datasets/jonathanaguilara/huevos-de-gallina) | 10 | Convert egg outlines to boxes. Use cropped lanes with complete annotations. |
| [ChickenDet](https://doi.org/10.5281/zenodo.20672799) | 34 | Use screened training photos from additional recordings. |
| [Chicken Detection and Tracking](https://universe.roboflow.com/chickens/chicken-detection-and-tracking) | 13 | Use new hand labels instead of treating photos in the empty folder as negatives. |
| Additional shed crops and nesting hens | 74 | Retain the original split of each recording. |
| Additional backgrounds and people | 136 | Increase coverage of common false detections without using benchmark frames. |

The ZIP records new source files and crop coordinates in `additional-training.json`. Keep the experiment private. Behaviour, identity and movement datasets retain their own tasks. Some raw quail-egg labels have displaced boxes. Only reviewed examples from that source enter training. Rerun `.\.edge\Scripts\python tests/roboflow_import.py` after rebuilding. The precise counts will change if you add new inputs.

**Model9 decision.** On the same 313 test images the browser detected 62 of 95 birds and 48 of 84 eggs. Model4 detected 57 birds and 57 eggs. Model9 produced 14 false boxes on 248 negative images compared with three for model4. On eight quail test images it detected 16 of 21 birds compared with nine for model4. In a separate replay of 153 frames sampled from shed4 and shed5, model9 returned no egg boxes. Model4 returned an egg box on one frame in normal mode and on 27 frames at the preview threshold. This small replay cannot establish performance on other recordings. Model4 remains active. The owner PC has the comparison in `runs/model9/camera-comparison.json`. The original model9 input checksum applies to the earlier ZIP only.

### Add Roboflow datasets

The balanced package samples from [Chicken Coop Detection v22](https://universe.roboflow.com/home-6mgew/chicken-coop-detection/dataset/22), [Chicken Detection v1](https://universe.roboflow.com/gap-mqan5/chicken-detection-6itdc-frb88/dataset/1) and [Quail Detector v7](https://universe.roboflow.com/quail/quail-detector-3bm3l/dataset/7). Their export metadata specifies CC BY 4.0. The importer uses training photos with supported boxes and holds out the June 22 quail recording date for evaluation. The importer remaps hen and quail boxes to bird and real eggs to egg. It ignores unrelated tags and hardware labels.

One crowded chicken dataset contributes 27,817 of the 32,753 training bird boxes. The entire package has 1,771 egg boxes. Compare both classes separately. More chicken images may worsen egg performance. Prioritize new local quail and egg footage.

**Other sources reviewed**

- [Chicks4FreeID](https://huggingface.co/datasets/dariakern/Chicks4FreeID) supports learning individual chicken identities. Keep the identities separate from detection classes. Filter ducks and roosters before converting masks to hen boxes. CC BY 4.0.
- [Chicken Behavior Analysis](https://github.com/TaherehZarratEhsan/Chicken-Behavior-Analysis) has YOLO training materials and movement analysis examples. Check dataset reuse rights separately from the project licence. The examples do not establish clinical diagnoses.
- [ChickenVerse](https://github.com/amirivojdan/ChickenVerse) supplies ChickenDet and ChickenAct. The existing local ChickenAct subset includes walking, standing and litter pecking. Keep clips separate from detector training and respect the noncommercial share-alike licence.
- [Poultry Merged Kaggle + Roboflow](https://universe.roboflow.com/poultry-1/poultry-merged-kaggle-roboflow) lists Chicken and poultry. Inspect the broader poultry category before using it. The importer skips images with unsupported classes. Check for overlap with existing public sources.

1. Sign in to Roboflow Universe. For more camera angles, consider [Chicken Coop Detection](https://universe.roboflow.com/home-6mgew/chicken-coop-detection), [Chicken Detection](https://universe.roboflow.com/gap-mqan5/chicken-detection-6itdc-frb88) or [Egg Detection](https://universe.roboflow.com/raisul-islam-abir/yolov8-egg-detection). Inspect the licence and sample boxes. Only use whole birds or actual eggs. Chicken datasets may include roosters. The current detector cannot determine sex or separate hens from quails.
2. Choose a dataset version, **Download Dataset → YOLOv8 → Download ZIP**. Choose rectangular detection boxes. Keep the original ZIP intact and put it under `dataset/sources/roboflow/`. No API key is needed. Avoid multiple versions of one dataset or copies of existing shed recordings.
3. Run `.\.edge\Scripts\python vision/prepare_t4.py` from the project folder. The script rebuilds the T4 ZIP from the prepared sources and the highest numbered export per Roboflow workspace and project. ZIPs without version metadata are handled separately. Conflicting copies of the newest version stop the build. Keep the previous ZIP unchanged while waiting for results from Colab. It skips ambiguous classes, unlabelled images and duplicate exports. Review any skipped counts before training.
4. Use the T4 instructions below. The original shed and Roboflow files stay private on this PC. Upload only the T4 ZIP and notebook to your private session.

### Run locally

The selected checkpoint on this laptop is **model1**. The previous model4 is retained as reference for rollback. The packaged ONNX file remains the browser graph template. Previous CSV and JSON measurements remain under `runs/`. Use a new run name each time.

```powershell
.\.edge\Scripts\python vision/monitor.py --source 0
.\.edge\Scripts\python vision/train_detector.py --name nextRun --data yolo --start models/model1.pt --gentle --epochs 10 --rate 0.0002
```

The yolo option trains on the entire unified training split. Resume an interrupted run with its original name and `--resume`. Training leaves the live detector unchanged.

### Public data for private study

| Source | Use |
| --- | --- |
| [Chicken Detection](https://www.kaggle.com/datasets/hayriyigit/chicken-detection) | Overhead chicken boxes converted from COCO |
| [Chicken Nests, Eggs and Hens](https://www.kaggle.com/datasets/laaaliiiii/chicken-nests-eggs-and-hens) | Approximate hen and egg boxes drawn for selected images. Egg photos in the browser test stay outside the training ZIP |
| [IndustoAI Egg Detection](https://huggingface.co/datasets/industoai/Egg-Detection) | Eggs in cartons |
| [Quail Egg](https://huggingface.co/datasets/jan-martens0124/quail_egg) | 35 single photos with redrawn boxes. Misaligned proposals and collages were excluded |
| [COCO128](https://docs.ultralytics.com/datasets/detect/coco128/) and [Penn–Fudan](https://www.cis.upenn.edu/~jshi/ped_html/) | People, body crops and background examples |
| [AT&T Laboratories Cambridge](https://www.cl.cam.ac.uk/research/dtg/attarchive/facedatabase.html) | Face photos for evaluation only, with separate subjects for validation and test |

Keep the ZIP, models and review report private. Review each source's terms before redistribution or commercial use. The three text files ending in `_boxes.txt` are annotations for the pinned image versions. Recheck them if the source changes.

### Training handoff

Use [PoultrySense_Colab.ipynb](PoultrySense_Colab.ipynb) and the single `PoultrySense-T4.zip`. The notebook fine-tunes model1 (original model14) and keeps the test split separate. The return file is `PoultrySense-results.zip`. No other training ZIP is needed. Private source archives and station credentials stay on the owner PC.

On Windows run `.\.edge\Scripts\python vision/update_model.py --dry-run` from the project root to review the result without activation.

**How negative images work**

A picture with no target has a matching empty YOLO text file. The trainer penalizes bird or egg confidence at unmatched locations. The training set includes people and body parts because the camera previously flagged them as poultry. The unified T4 set has 371 negatives among 1,343 training images. The browser evaluation adds extra images and checks 143 validation negatives and 308 test negatives. Evaluation images never update the model.

- If a person is holding an egg, label just the egg. Include all visible birds if present.
- For a truly empty scene, delete wrong boxes and press **N**. For an ambiguous scene press **Space** to keep it pending.
- Use a different recording for a later check. Multiple nearly identical frames from one recording can give misleading estimates of accuracy.

**Reproduce the local study**

Use the following from the project root on the owner PC with the current reviewed dataset and Quail Detector v7. The study uses 20 training frames from [Chicken Behavior Analysis](https://github.com/TaherehZarratEhsan/Chicken-Behavior-Analysis) and 24 from [ChickenDet](https://zenodo.org/records/20672799), cropped or resized for this experiment. The 44 images contribute 1,306 bird labels. The remaining train images include shed recordings, eggs, quails and backgrounds. This sample keeps crowded chicken scenes from dominating training. Do not rebuild the package until any outstanding results have been imported.

~~~powershell
.\.edge\Scripts\python -m vision.public_archives
.\.edge\Scripts\python -m vision.chickenverse_sample
.\.edge\Scripts\python -m vision.study_mix --fetch-github
.\.edge\Scripts\python vision/train_detector.py --name transferRepeat --data transfer --start models/model1.pt --epochs 5 --freeze 10 --rate 0.00015
.\.edge\Scripts\python -m vision.detector_gate --split val runs/detectors/transferRepeat/browser.onnx
~~~

The first command verifies finished archives and prints progress for partial files. If a download is interrupted and no other process is writing the files, run it with **--resume**. The smaller ChickenDet sample does not require the full ZIP. Choose a fresh run name for every training attempt.

**Repeat the farmH detector experiment**

On the owner PC, use the existing prepared `all` and `roboflow` splits and the ChickenDet training index and annotations from `vision.chickenverse_sample`. This experiment selects 52 additional ChickenDet training photos with two to ten visible birds per annotated scene. It checks the image bytes against the archive index. The original run combined these with 208 shed frames and crops, 140 background examples and 105 other poultry and egg images. The 505 training images include related views of the same recordings.

~~~powershell
.\.edge\Scripts\python -m vision.farm_sample
.\.edge\Scripts\python -m vision.study_mix --farm
.\.edge\Scripts\python vision/train_detector.py --name farmRepeat --data farm --gentle --start models/model1.pt --epochs 6 --freeze 10 --rate 0.00015
.\.edge\Scripts\python -m vision.detector_gate --split val runs/detectors/farmRepeat/browser.onnx
.\.edge\Scripts\python -m vision.detector_report runs/detectors/farmRepeat/browser.onnx --baseline models/reference.onnx
~~~

The `--gentle` option limits the initial learning rate for biases and reduces resizing during augmentation. Open `runs/detectors/comparison.html` locally to compare detections with the reference labels. Keep this report private because it includes shed photos. These commands leave the live detector unchanged.

On 200 camera validation images, farmH found 65 of 158 labelled birds and 74 of 86 eggs. Model4 found 65 birds and 72 eggs. On the 143 negative images, farmH drew nine false boxes, including four on leg images. Model4 drew one. Neither detector met the release criteria. The farmH checkpoint remains offline for analysis. See `runs/detectors/farmH/val-gate.json` for the full breakdown.

**Historical results on the earlier split**

- **Detector** — The five-epoch candidate at runs/detectors/transferG/weights/best.pt had 55.5% bird precision and 41.8% bird recall, with 98.6% egg precision and 80.2% egg recall on the 200-image camera validation set. It produced seven false boxes on negatives. Model4 produced one and remains active.
- **Individual recognition** — The separate [Chicks4FreeID](https://huggingface.co/datasets/dariakern/Chicks4FreeID) experiment used 916 training and 230 test crops from the all-visibility split. A linear classifier over frozen MobileNetV3 Small features identified 189 of 230 crops correctly. Its 50 output IDs refer only to the public dataset. Use the same encoder with runs/identity/chicks4free/identity_head.pt. A new flock needs labelled enrollment images and a way to reject unknown birds. The training script is vision/train_identity.py. It uses DuckDB for the local Parquet files.
- **Behaviour** — A separate head trained with NESTLER and ChickenAct features recognizes standing, pecking and walking. The ChickenAct test accuracy rose from 38.8% to 55.8%, while the independent Big Broiler check fell from 44.8% to 35.1%. The candidate stays under runs/behaviour/transferStudy. Keep activity suggestions separate from verified health records.

None of these experiments measured disease detection accuracy. That requires longitudinal records, independent observations and veterinary assessment of suspected cases.

## Khoroos shed study and T4 fine-tuning

This section documents an earlier experiment. On the owner PC the matching study notebook and ZIP are under `.local/archive/2026-12-21-review/`. For the current dataset use [Train on a GPU](#train-on-a-gpu). The old study bundle is for historical replay and cannot be used to update the current app.

Start with the [offline comparison](runs/khoroos/comparison.html) on this PC. Select any of the 11 held-out shed frames, show reference boxes, then try the validation thresholds. The viewer contains private images. Keep it and the dataset ZIPs off GitHub.

### What worked

Five recordings supplied 25 validation frames and 11 test frames. The held-out shed set contains six frames from one bird recording and five from one egg recording. These counts refer to labelled appearances across frames. They do not count unique birds or freshly laid eggs. Labels are approximate and birds behind the mesh overlap. The wider benchmark uses 190 validation and 365 test images, including 308 test images with neither class.

| Detector at its usual cutoff | Shed birds matched | Shed extra bird boxes | Bird precision across all test images | Bird recall | False bird boxes on negatives |
|---|---:|---:|---:|---:|---:|
| model4 at 0.36 | 22/48 | 19 | 67.1% | 63.5% | 2 |
| Khoroos D-FINE-N at 0.65 | 0/48 | 52 | 4.1% | 32.4% | 412 |
| Khoroos D-FINE-L at 0.65 | 0/48 | 55 | 3.3% | 33.8% | 564 |

Chrome ran model4 with the dashboard worker. Both Khoroos models used the official FP32 ONNX detector, RGB input and 640 px resizing. Each prediction needs at least 50% intersection over union with one unused label. A separate search using validation images selected 0.55 for Nano and 0.90 for Large. Both still missed all 48 labelled shed bird appearances on test. The [D-FINE model card](https://huggingface.co/amirivojdan/khoroos_detector_dfine_n) describes broiler pens and warns that small birds, housing and lighting affect results. Our dark quails behind mesh differ from the training views.

Only model4 predicts eggs. It found 23/35 shed egg references, with one extra box. Across all test images its egg precision was 94.9% and recall was 67.5%. There was one false egg box on negatives in the normal mode. The more sensitive Egg Check had five. The four-epoch local trial `headF` updated just the detection head on 446 training images. It increased normal-mode false boxes from one to eight on validation, so model4 remains the temporary detector. No tested model met the release criteria.

### Historical notebook

The previous Khoroos comparison is archived for reproducibility. For all current detector training use the single T4 notebook and package described in [Train on a GPU](#train-on-a-gpu).

### Review an existing video locally

The optional research tools use a separate Python 3.12 environment on this laptop. Model4 provides bird and egg boxes. Khoroos links bird boxes into temporary tracks and VideoMAE Small suggests one action per 16 successive observations. The sample run reviewed the first ten seconds of five clips at about six frames per second. It produced 19 suggestions across 301 sampled frames. No verified behaviour labels were available for an accuracy score.

```powershell
Set-Location 'D:\Mini Project'
$study = '.\.local\khoroos-env\Scripts\python.exe'
& $study -m vision.khoroos_video 'videos\shed4.mp4' --seconds 10
Start-Process 'runs\khoroos\comparison.html'
```

Open the new folder under `runs/khoroos/review`. Match **review.mp4** with **activity.csv** using the time and temporary track number. Fill in **reviewed_action** only when the bird and action are clear. Reruns use a new folder. **counts.csv** records visible boxes and confirmed tracks at each sample. IDs may change when a bird disappears. These outputs never write to the farm database. A feeding prediction does not measure grams or establish a health condition.

The current detector training workflow includes the compatible labelled research frames. No additional experiment bundle is required.

## Train on a GPU

### Phone corrections on a T4

**28 December 2026** · Use this workflow for the phone trial. If Colab is already training, let it finish. A running job uses the files uploaded at the start. Save its results before preparing the next pair.

1. [Sync and review the photos](#private-training-samples). Only existing reviewed labels qualify, including confirmed empty scenes. A flagged mistake alone does not identify an object.
2. From the project root on the owner laptop, run the private builder after collecting corrections.

```powershell
.\.edge\Scripts\python -B runs/phone/build.py
```

3. Run `.\.edge\Scripts\python -B vision/check_phone_bundle.py` to verify the matching ZIP without rebuilding anything. Check **Reviewed phone frames** in the output. Zero means that this run uses existing training examples only. If you expected more, check pending reviews and skipped duplicates before training.
4. Open `runs/phone/PoultrySense-Phone.ipynb` in a fresh [Colab](https://colab.research.google.com/) T4 runtime. Select **Run all** and upload the exact ZIP printed by the builder. With reviewed phone photos it is `runs/phone/PoultrySense-T4.zip`. Otherwise use the root `PoultrySense-T4.zip`. The names match but their contents can differ. Restart in a fresh runtime if the hash check fails.
5. Confirm the phone count and small egg repeats in the training output. The notebook repeats up to 64 existing small-egg examples. Phone corrections enter training only. Keep related footage out of validation and test, including different views of the same session.
6. Download `PoultrySense-results.zip` to Downloads and [evaluate the candidate](#test-and-replace-the-detector) against the live camera. Keep the notebook, matching ZIP and results together privately.

The builder needs the original teacher ZIP and the focused notebook under `runs/model7/`. A GitHub clone alone lacks those files. See [recovery](docs/RECOVERY.md). Avoid the ordinary dataset exporter while using this pair. For this workspace, keep V052–V055 as diagnostics and group V056–V061 by recording session before any loose video import.

### Earlier training workflow

Use [Google Colab](https://colab.research.google.com/) and the [project notebook](PoultrySense_Colab.ipynb). Both files for this run are in the project root. The dataset ZIP is intentionally excluded from Git.

**No code changes are needed for ordinary training.** Leave `FINAL_TEST = False`. Both `candidate.pt` and `candidate.onnx` are included in the download either way. Set it to `True` only once after choosing the final model to include an extra evaluation on the test split. Changing the flag does not train for more epochs, improve the weights or deploy anything.

1. Choose **File → Upload notebook** and open `PoultrySense_Colab.ipynb`.
2. Choose **Runtime → Change runtime type → GPU**. Select a free GPU if available. Check the [Colab FAQ](https://research.google.com/colaboratory/faq.html) for allocation limits. The notebook stops when no GPU is available.
3. Connect and run each cell in order using **Shift+Enter**. The first cells install dependencies and print the accelerator. Restart the runtime if the installer requests it.
4. Upload **PoultrySense-T4.zip** from the project root in a fresh runtime. Match the SHA-256 against `Get-FileHash .\PoultrySense-T4.zip`. Keep the input ZIP unchanged until you have checked the output.
5. Inspect sample annotations. Default settings are `QUAIL_FIRST = True`, `RUN_GROUPED_CV = True` and `FINAL_TEST = False`. With mixed-flock training enabled later by setting `QUAIL_FIRST = False`, the folds still describe the quail study only.
6. Three validation runs each start from the generic YOLO11n weights and run eight fixed epochs. The three folds fit/score 654/255, 642/286 and 576/299 views in the current package. The 96 derived shed crops never score as independent images. Each of the other 840 views is scored once. See `validation/grouped_cv.json` for fold and pooled results. These scores measure a fresh model, not model14. If this exact study is already complete, you may skip it with `RUN_GROUPED_CV = False`.
7. Separately fine-tune model1 (model14 inside the ZIP) at 416 pixels, batch 16, up to 20 epochs with patience six. Reduce batch size to eight if needed. Training replays difficult negatives, crowded birds and missed eggs using training examples only. Compare the selected checkpoint on the mixed validation set and inspect `validation/experiment.json` and `validation/camera_metrics.yaml`.
8. Download **PoultrySense-results.zip**. Keep it private and use the evaluation command below. The model15 run from `PoultrySense-results (9).zip` already completed. Further training is paused while gathering new footage.

## Test and replace the detector

### Compare a numbered student with the camera

After importing the candidate with the dry run below, substitute the actual imported model number for `model7` in this example. Run from the root on a machine with Chrome WebGPU and the reviewed validation files.

```powershell
.\.edge\Scripts\python -B tests/gpu_crowds.py --candidate model7 --fixed --mode full --validation
```

Omit `--validation` for crowded shed frames only. The replay uses local camera assets, checks the imported ONNX hash and never promotes weights. Check the live deployment still matches the local worker before using the results. Read `runs/model7/camera-val-full.json` for overall, positive and crowded results. Small eggs cover less than 1% of the image. Timing includes worker inference and tracker update after decode, excluding first load, exposure and drawing. Validate ID continuity on real clips separately. The student runs one detector pass, not a complete standalone mobile build.

### Model numbers

Local and hosted detectors share the same numbers. Numbering restarted on 23 December 2026. Run `.\.edge\Scripts\python vision/update_model.py --list` to see the active local detector and the next available number.

| Local file | Purpose |
|---|---|
| `models/model1.pt` and `models/model1.onnx` | The original model14 weights. Python, the dashboard and the hosted camera use model1. |
| `models/reference.pt` and `models/reference.onnx` | Original model4, retained for comparison, training and rollback. |
| `models/packaged.onnx` | The bundled fallback and trusted export graph, formerly model2. |
| `models/scene14.onnx` and `models/behaviour.onnx` | Archived research assets. The dashboard no longer loads these. |
| `models/yolo11n.pt` and `models/poultry.pt` | General training seed and annotation fallback. |

The next distinct import becomes **model2**. If approved, it will also be called **model2** on the live camera. A number is assigned even when the model fails validation. Only a passing, published model changes the hosted camera. Older reports use the original numbers. Keep `runs/history/legacy/`, the current `runs/model1/` and future import records with your backup. The T4 ZIP keeps `model14.pt` and `model4.pt` internally to preserve the checked training inputs. Leave those names alone.


### How to check an export

The final notebook cell now checks the selected checkpoint, the compact PyTorch file and the ONNX file on identical validation pixels. It compares the raw box coordinates and bird and egg scores before filtering. Export stops if the model shape changes, a value is invalid or the maximum differences exceed 0.10 input pixels or 0.001 confidence. The results ZIP includes `validation/export_check.json`. The Windows importer checks the report against the checkpoint, ONNX and dataset hashes before loading the normalized browser weights. Older ZIPs without this report still work. Always compare the actual browser detections too.

**Earlier local audit.** On the previous 182 validation images, models 4 through 10 each gave the same per-image counts of matches, extra detections and misses before and after conversion on identical pixels. The largest difference was under 0.011 pixels and 0.000027 confidence. Reports are under `runs/history/legacy/model11/export-audit/`. This checks conversion fidelity. It cannot prove that every training label is correct or that a camera produces the same pixels as a saved JPEG.

The YOLO training summary, exported checkpoint and browser report answer different questions. YOLO evaluates a range of score cutoffs, the notebook chooses a checkpoint at the camera cutoffs, and the browser resizes frames using a canvas. Compare the same checkpoint, images, thresholds and matching rules before drawing conclusions.

### One command after Colab

From the project folder, with Google Chrome installed, run this in PowerShell. The updater starts its own hidden browser. You can leave the dashboard closed.

```powershell
.\.edge\Scripts\python vision/update_model.py
```

Or choose **Terminal → Run Task → PoultrySense · Import and compare latest Colab ZIP** in VS Code.

1. Finds the most recently modified `PoultrySense-results.zip` in your Downloads folder, including copies such as `PoultrySense-results (2).zip`. Use `--zip "D:\path\results.zip"` for a different location.
2. Saves the checkpoint as `models/modelN.pt`, the browser export as `models/modelN.onnx` and reports under `runs/modelN/`. Only learned weights compatible with the bundled YOLO11n graph are accepted. The updater never executes the downloaded PyTorch checkpoint.
3. Assigns the next number **on this PC at import**. Identical installed browser weights reuse their number, even if the ZIP was renamed. The updater identifies archived copies by hash and asks you to restore them before comparison. A model keeps its number when it loses the comparison. The general pretrained files `yolo11n.pt` and `poultry.pt` have separate jobs.
4. Runs both browser detectors on the same validation frames. The terminal shows matches, extra detections, misses, precision, recall and F1. See `runs/modelN/val-vs-modelK.json` for the exact figures.
5. Activates a passing detector. Stop and restart **Start camera** on each device to see the new model number beside the live counts. The browser always loads the chosen ONNX export. Python webcam workers still use the file selected with `--weights`.

**How a model wins** · A match needs the correct class and at least 50% overlap by intersection over union. A label can match once. The normal camera thresholds are 36% for birds and 60% for eggs. Precision is the fraction of detections that match. Recall is the fraction of labels found. F1 is the harmonic mean of the two.

The first check requires at least 10 shed validation images and labels for both classes. Average F1 across birds and eggs must increase compared with the current version. Neither class can lose F1. Both false egg detections and missed eggs must stay the same or decrease. A missing or mismatched training ZIP checksum blocks automatic activation.

The updater then runs the mixed validation and held-out tests in Chrome. The long-term goals are **95% precision** and **85% recall** for each class. A candidate can replace the current version below these goals when it improves validation scores and preserves held-out performance. A single false box on a negative image blocks publication. The sensitive egg preview at 25% also has to stay clear. Missing benchmark files stop the update. Use the rebuild commands above first.

The current browser benchmark has **232 validation images** and **365 test images**. The browser adds 20 validation faces, 60 test faces and 20 test hen-egg images to the expanded dataset. The 308 test negatives include people, head and leg crops, backgrounds and five plain colour frames. A negative image can produce several boxes. These are raw camera detections before tracking or daily production counting.

```powershell
# After importing a new model2, compare it with model1 on validation.
.\.edge\Scripts\python vision/detector_gate.py --split val models/model1.onnx models/model2.onnx
.\.edge\Scripts\python vision/calibrate_detector.py models/model2.onnx

# Select a candidate on validation before using the held-out test.
.\.edge\Scripts\python vision/detector_gate.py --split test models/model1.onnx models/model2.onnx
.\.edge\Scripts\python vision/detector_report.py models/model2.onnx --baseline models/model1.onnx
Start-Process .\runs\detectors\comparison.html
```

The diagnostic confidence sweep uses only validation images and leaves the camera settings unchanged. The report lets you switch between the active baseline, candidate and reference boxes. Look for missed birds behind wire, double detections on one bird and inaccurate labels. Before a real rollout, review the boxes and check fresh recordings from the target camera. A finite test cannot guarantee zero false alarms elsewhere.

### Test without changing the live app

```powershell
# Import and compare the latest ZIP while keeping the current detector
.\.edge\Scripts\python vision/update_model.py --dry-run

# List the versions on this PC and compare a specific number
.\.edge\Scripts\python vision/update_model.py --list
.\.edge\Scripts\python vision/update_model.py --compare model2

# Independent held-out evaluation after choosing a model
.\.edge\Scripts\python vision/update_model.py --test model2

# See boxes on a video, then optionally try the webcam. Press Q to exit.
.\.edge\Scripts\python vision/monitor.py --weights models/model1.pt --source "videos/egg1.mp4" --conf 0.36
.\.edge\Scripts\python vision/monitor.py --weights models/model1.pt --source 0 --conf 0.36
```

Replace `model2` with the number assigned at import. Only open trusted `.pt` files. These preview commands keep counts out of the farm. Use `videos/egg1.mp4` for a quick check and a fresh clip in `videos/test/` for a more meaningful one. Look for false eggs in an empty nest, missed eggs next to each other, and extra boxes on crowded birds. Python and browser predictions can differ slightly. Use the browser validation report for the activation decision. Repeated tuning against the test set makes it less informative.

### Publishing and rollback

The owner PC uses `MODEL_SITE=https://poultrysense.onrender.com` and the matching `ADMIN_TOKEN` in its private `.env`. For automated updates, only a passing browser model is uploaded to the farm. The updater checks the live version and checksum before publishing and verifies the download afterward. MongoDB keeps one active detector across farm resets and code deployments. The project ships with `packaged.onnx` as its initial browser detector. No Git push or Render redeploy is needed for a new set of weights.

With `MODEL_SITE` absent, the command updates only the local SQLite-backed dashboard started by `start.py`. A training collaborator should use `--dry-run` and send the results ZIP to the owner privately. Never share the owner key. Keep private backups of `models/`, `runs/`, `.local/active-model.json`, `.local/previous-model.json` and your dataset. A fresh clone only has the packaged browser model.

If a network error interrupts verification, rerun the same command with the same ZIP. If the live detector differs from both local versions, restore your original model folder and active pointer from backup before retrying. If the new detector performs poorly in real conditions, this command switches back to the previous active version after a successful promotion.

```powershell
.\.edge\Scripts\python vision/update_model.py --rollback
```

**Local training option** · The local training folder is ready. On a CPU this can take substantially longer than Colab.

~~~powershell
.\.edge\Scripts\python vision/train_detector.py --data yolo --start models/model1.pt --name myRun --gentle --epochs 10 --rate 0.0002
~~~

### Current model and limitations

Both cameras use model1, formerly model14. The previous model4 is available for rollback as `reference.onnx`. The original model15 was retired. The release requirements apply to every future replacement. The offline comparison takes bird boxes from the named detector and egg boxes from model4 on identical frames. An actual two-model camera would require loading both models and running both inferences.

#### Model14 validation study on 23 December 2026

The browser trial uses the same model1 weights as Standard. For each sampled frame it checks the original view, a mirror image and smaller versions of both. Two ridge classifiers on frozen MobileNetV3 Small features check whether the scene contains poultry or eggs and specifically whether birds are present. The classifiers were fitted on 1,343 training images, including 371 negatives. The Python camera still runs the base detector.

| 232 mixed validation images | Bird precision / recall | Egg precision / recall | Normal / sensitive false boxes on 143 negatives |
|---|---|---|---|
| Standard model1 | 82.5% / 63.4% | 100% / 76.0% | 6 / 2 |
| Experimental in Chrome | 89.5% / 65.9% | 100% / 79.5% | 0 / 0 |

Chrome matched 162 of 246 birds and 116 of 146 eggs. It produced 19 extra bird boxes in scenes with targets. No bird overlapped a predicted egg by the benchmark criterion. These are validation results from repeated development trials. The final test remains unused in this study. The trial still falls short of 95% precision and 85% recall for each class. Normal and sensitive preview counts overlap and are measured separately. Real phone performance depends on the device.

An offline eight-view run with additional crops matched 175 birds and 118 eggs, with 28 extra bird boxes. The added work and lower bird precision kept that variant out of the camera.

~~~powershell
.\.edge\Scripts\python -B -m vision.view_study
.\.edge\Scripts\python -B -m vision.scene_study
.\.edge\Scripts\python -B -m vision.export_scene
.\.edge\Scripts\python -B -m vision.check_scene
.\.edge\Scripts\python -B -m vision.zoom_study
~~~

Use the project root, matching validation data, saved Standard benchmark and private model1 export. The first two commands rebuild the offline study. Export writes `models/scene14.onnx` locally. Back up the pinned file first. Check the browser worker with `vision.check_scene` and read `runs/model1/view-study/browser-val.json`. The final command is an optional offline comparison. Keep weights and reports private. Browser trials require the exact verified scene file and model14 export. None of these commands publishes a model.

#### Earlier face and background benchmark

**Held-out camera check** · 365 images including 308 without birds or eggs. Each row uses model4 for eggs. It found 56 of 83 eggs with 94.9% precision and 67.5% recall. On negative images, the normal camera produced two false bird boxes and one false egg box. The separate sensitive Egg check produced five.

| Bird detector | Birds found | Bird precision | Bird recall | False boxes on negatives |
| --- | ---: | ---: | ---: | ---: |
| Model4 | 47/74 | 67.1% | 63.5% | 3 |
| Original model7 | 28/74 | 8.4% | 37.8% | 287 |
| 7A | 34/74 | 56.7% | 45.9% | 14 |
| 7B | 34/74 | 53.1% | 45.9% | 9 |
| 7C | 18/74 | 40.9% | 24.3% | 8 |
| Colab weight transfer | 46/74 | 66.7% | 62.2% | 3 |

Model4 still found the most birds with the fewest false boxes, tied on false boxes with the Colab weight transfer. 7B reduced false boxes on head crops from 88 to zero and leg crops from 48 to one compared with original model7. These counts are specific to the test set. No variant qualified for release.

**Model4 fine-tune** · The owner PC trained model4N for seven epochs on 600 images, including 304 negatives and the extra ChickenDet and COCO photos. On the 365-image camera test it found 43 of 74 birds and 48 of 83 eggs, with nine false boxes on the 308 negative images. Original model4 found 47 birds and 56 eggs with three false boxes. The candidate stays offline under `runs/detectors/model4N/`. That T4 notebook started from original model4.

### Historical balanced model4 trials

The local CPU trials used the Chrome detector at 416 pixels, confidence 0.36 for birds and 0.60 for eggs, with one-to-one matching at 0.50 IoU. All 495 validation and test image/label pairs were identical across the two builds. This is a reused development benchmark. It does not measure accuracy across new farms.

| Validation on 182 images | Bird precision / recall | Egg precision / recall | False boxes on 123 negatives | Birds mistaken for eggs |
|---|---|---|---:|---:|
| model4 | 63.2% / 39.6% | 97.3% / 83.7% | 1 | 1 |
| balance4A | 52.3% / 34.3% | 92.2% / 82.6% | 12 | 0 |
| balance4B | 50.8% / 39.6% | 93.3% / 81.4% | 14 | 0 |
| balance4C | 58.8% / 39.6% | 98.6% / 83.7% | 3 | 0 |

A ran for six epochs on 847 training photos before the field supplement. B trained the classification branch from A for three more epochs on 456 training photos including all 57 field photos. C started from model4 and used the same 456 photos for three epochs with a smaller learning rate. C was the strongest of the new trials. It still confused a bird in sensitive egg preview mode on validation.

| Test on 313 images | Bird precision / recall | Egg precision / recall | False boxes on 248 negatives |
|---|---|---|---:|
| model4 | 67.9% / 60.0% | 95.0% / 67.9% | 3 |
| balance4C | 65.9% / 63.2% | 94.4% / 60.7% | 6 |

That earlier trial retained model4. The normal-mode error on `shed_shed5_0000810.jpg` scored 0.629. Raising the egg cutoff to 0.65 lost five true test detections. The updated release check flags egg predictions overlapping labeled birds without a matching egg. Keep real eggs and birds together in future recordings, including empty trays, different birds, lighting and distances. Reserve unseen sessions for field testing.

Run a local validation comparison from the project root. The files in `runs/detectors/camera_audit` include predictions and source breakdowns. Use `--test` only after freezing a candidate.

```powershell
.\.edge\Scripts\python -m vision.audit_camera models/reference.onnx
.\.edge\Scripts\python -m vision.audit_camera runs/detectors/balance4C/browser.onnx
```

### Earlier CPU studies

The earlier 23 December T4 archive had 1,324 training images. The smaller CPU trials below used separate mixes.

- **7A** scored 354 training backgrounds with model7. It selected the 179 that produced false bird boxes and 49 easier examples, then trained on 514 images for seven epochs.
- **7B** added 125 screened [COCO 2017](https://cocodataset.org/#download) photos from a separate public pool and 32 more [ChickenDet](https://doi.org/10.5281/zenodo.20672799) training photos. With 179 difficult negatives and other bird and egg training photos this gives 600 images. The detector trained for eight epochs with the first 22 layers frozen. COCO sources, licence IDs and links are in `dataset/sources/detection/coco_people/credits.json`. The [annotation mirror](https://huggingface.co/datasets/merve/coco) calls the public split val2017. In PoultrySense these extra images are for training only. Do not report scores on COCO val2017 as independent evaluation.
- **7C** used the same 600 images for six epochs with only the YOLO classification branch trainable.
- **Colab December 22** was an extra diagnostic. The newest archive contained a simplified graph and two training epochs, with no standard candidate at the ZIP root. We transferred 175 matching, named tensors into the existing camera graph for comparison. This does not establish numerical equivalence to the simplified graph. For future runs use the final export cell in the supplied notebook.

The original model7 remains untouched. The local checkpoints are in `runs/detectors/hard7A`, `hard7B` and `hard7C` under `weights/best.pt`. Run the following on the owner PC from the project root. The resulting `runs/detectors/pairs/comparison.html` includes private images. Keep it local.

~~~powershell
.\.edge\Scripts\python -m vision.compare_pair models/model7.onnx runs/detectors/hard7A/browser.onnx runs/detectors/hard7B/browser.onnx runs/detectors/hard7C/browser.onnx runs/detectors/colabDec22/browser.onnx
.\.edge\Scripts\python -m vision.compare_pair --split test models/model7.onnx runs/detectors/hard7A/browser.onnx runs/detectors/hard7B/browser.onnx runs/detectors/hard7C/browser.onnx runs/detectors/colabDec22/browser.onnx
.\.edge\Scripts\python -m vision.pair_report
~~~

**Repeat the negative-image trials on the owner PC**

The prepared subsets, verified ChickenDet archive, training sample and screened COCO pool are already on disk. To generate the lists from scratch after the December rebuild, prepare the farm mix first. For a fresh public download, run `python -m vision.extra_backgrounds` in the vision environment. Review `dataset/sources/detection/coco_people/review.jpg` before running the mix builder. A changed selection requires a new review. A negative image must have no target object. The code rejects a different source list. Never mine mistakes from the validation or test splits for training.

~~~powershell
.\.edge\Scripts\python -m vision.study_mix --farm
.\.edge\Scripts\python -m vision.mine_model7
.\.edge\Scripts\python -m vision.background_mix
.\.edge\Scripts\python vision/train_detector.py --name repeat7A --data hard7 --start models/model7.pt --gentle --freeze 18 --epochs 7 --rate 0.00055
.\.edge\Scripts\python vision/train_detector.py --name repeat7B --data hard7B --start models/model7.pt --gentle --freeze 22 --epochs 8 --rate 0.001
.\.edge\Scripts\python vision/train_detector.py --name repeat7C --data hard7B --start models/model7.pt --gentle --classification-only --epochs 6 --rate 0.00085
~~~

Use new run names on later attempts and compare their browser exports on validation first. For independent performance estimates on a future model use new, untouched recordings. The current test set has been evaluated repeatedly.

**Historical validation before the two restored frames** · The camera worker evaluated the same 200 images for every candidate, including 35 shed frames and 143 negative images.

| Model | Bird precision / recall | Egg precision / recall | False boxes on negatives |
| --- | --- | --- | ---: |
| model4 | 65.0% / 41.1% | 98.6% / 83.7% | 1 |
| model5 | 57.7% / 51.9% | 98.0% / 58.1% | 17 |
| model6 | 64.0% / 44.9% | 98.0% / 58.1% | 16 |
| model7 | 31.0% / 39.9% | 58.8% / 89.5% | 152 |

None passed the release criteria. Model4 remains the temporary selection. The per-model reports are in `runs/detectors/modelN/val-gate.json`. The older measurements below describe previous dataset versions.

**Expanded camera test** · This earlier trial served model4 (shedD). It has not reached the release thresholds. The 365-image test is deliberately rich in negative examples. It measures the camera worker at the default settings, before tracking or counting. Results on this mix depend on how many empty and occupied scenes are included.

| Detector | Bird precision | Bird recall | Egg precision | Egg recall | False boxes on 308 negatives |
| --- | ---: | ---: | ---: | ---: | ---: |
| model2 | 2.2% | 48.6% | 72.5% | 79.5% | 1,480 |
| fullC | 66.7% | 62.2% | 96.8% | 72.3% | 4 |
| shedD | 67.1% | 63.5% | 94.9% | 67.5% | 3 |
| Long-term goals | 95% | 85% | 95% | 85% | 0 |

The four false boxes from fullC occurred on backgrounds and a person. The separate sensitive egg preview also produced four false boxes. These counts can overlap. The new detector found 25 of 26 hens in the public nest photos and only 21 of 48 labelled quails in the shed test. The latter are six frames of one recording. Use several new recordings, check partially visible birds behind mesh and label each object consistently before relying on this score. Keep test footage out of training, even when a prediction is wrong.

The focused run **shedD** stopped at epoch eight and retained epoch five. It scored highest on average validation F1. It found 22 of 48 shed bird labels and 25 of 26 nest hens on the same test set. One false box appeared on a person and two appeared on backgrounds. The sensitive egg preview produced five false boxes. No separate head or leg crop triggered the normal detector in this test. Neither candidate qualifies. The focused checkpoint was retained for training. A fresh test set is needed for independent confirmation after comparing these runs.

#### What the Roboflow trial changed

The CPU trial trained on 446 images, including the new Roboflow quails. Its best epoch was three. The trainer stopped at six after three epochs without improvement. That earlier notebook started with model4.

| Check | Earlier model4 | Roboflow trial |
| --- | ---: | ---: |
| Quail boxes matched on 17 labelled Roboflow test images | 21 of 47 | 37 of 47 |
| Bird precision on mixed validation | 77.8% | 61.9% |
| Bird recall on mixed validation | 51.9% | 48.1% |
| False boxes on 143 validation negatives | 1 | 11 |

The Roboflow images often show the same enclosed feeder area. Learning that camera view helped on its test images but reduced accuracy across the broader mix. There was only one labelled egg in that test, so use the larger farm benchmark for egg performance. The comparison is saved in `runs/detectors/roboflow-v7-test.json`.

#### Why a bird can be counted twice or missed

On the 11 shed test frames, all 19 extra model4 bird boxes overlapped a reference bird by at least 10% but less than the required 50%. A misplaced box can count as both an extra detection and a missed reference. Mesh, dark lighting and overlapping birds can obscure the edges, and some reference boxes are approximate. On the negative images, predictions on a person and ordinary backgrounds are genuine false alarms. Check the separate counts in `runs/detectors/shed-error-analysis.json`.

The most valuable additions are new camera angles, clearly labelled crowded quails, and empty views taken with the intended camera. Keep whole recording sessions together. For the next independent test, set aside fresh recordings before choosing thresholds or training.

Open the local comparison with `Start-Process .\runs\detectors\comparison.html`. Check the 25 validation frames with the arrow keys. The reference labels may also have errors. Use the label editor to correct training and validation data, then regenerate the exports. To regenerate the visual comparison for the new model2 after validating both detectors, run `.\.edge\Scripts\python vision/detector_report.py models/model2.onnx --baseline models/model1.onnx`.

#### Earlier shed-only comparison

These earlier numbers are historical. The pilot was model1 and the second local run was model2. Model2 trained at 416 px with batch 8, the first 10 layers frozen, AdamW and seed 17. Training stopped at epoch 20 of 22 and kept epoch 12. The best validation mAP50 was 0.618.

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

- **Deploy your own instance** · Connect the private repository to a Render Docker web service. Set distinct random alphanumeric `ADMIN_TOKEN` and `DEVICE_TOKEN` values of at least 32 characters. Set `MONGODB_URI` privately. Grant the app database user `readWrite` on `poultrysense` only, allow the service's outbound networks in Atlas and keep credentials out of Git. Use `/live` for liveness and `/health` for database connectivity.
- **Local Docker** · With private keys in `.env`, run `docker compose up --build` and later `docker compose down`. The named volume keeps local farm records. Browser inference is available without exposing the laptop webcam to Docker.

To report counts to the original hosted farm from a separate Python camera worker, first verify the HTTPS origin and matching device credential. Use this only for a real nest. It writes to the shared ledger.

```powershell
$env:FARM_URL = 'https://poultrysense.onrender.com'
$env:DEVICE_TOKEN = ((Get-Content .env | Where-Object { $_ -match '^DEVICE_TOKEN=' }) -split '=', 2)[1].Trim()
.\.edge\Scripts\python vision/monitor.py --weights models/model1.pt --source 0 --select-nest --publish
Remove-Item Env:DEVICE_TOKEN, Env:FARM_URL
```

## How the parts fit

| Path | Responsibility |
| --- | --- |
| `app.py`, `start.py` | FastAPI routes, authentication, local SQLite, counters and local startup |
| `mongo_store.py`, `sample_queue.py` | Farm storage and private camera samples. |
| `static/landing.*`, `static/index.html`, `static/app.js`, `static/style.css` | Public site, sign-in, navigation, flock and settings |
| `static/mobile.js`, `static/detector.mjs`, `static/ort/` | Browser camera, image padding, ONNX Runtime Web worker and duplicate-box suppression |
| `static/tracking.js`, `static/aruco/` | Browser tracks, marker scans, movement windows and nest visit review. Includes [js-aruco2](https://www.npmjs.com/package/js-aruco2) 2.0.0 with its licence and OpenCV dictionary notice. |
| `static/camera.js`, `static/production.js` | Python preview bridge, nest selection, totals, graphs and collection actions |
| `vision/update_dataset.py`, `extract.py`, `auto_label.py`, `annotate.py` | Recording fingerprints, frame sampling, draft boxes and review |
| `vision/export_shed.py`, `train.py`, `evaluate.py`, `PoultrySense_Colab.ipynb` | Gallery, validation, ZIP packaging, training and evaluation |
| `vision/update_model.py`, `vision/browser_score.py`, `model_store.py` | Numbered imports, browser comparison, activation, cloud publication and rollback |
| `vision/monitor.py`, `live.py`, `worker.py` | Python YOLO, ByteTrack, camera lifetime and optional marker reporting |
| `models/`, `videos/`, `dataset/sources/shed/`, `runs/`, `data/` | Models, original footage, labelled data, experiment outputs and local farm storage |
| `vision/download_behaviour.py`, `vision/train_behaviour.py` | Public behaviour clips, training and held-out evaluation |
| `vision/download_actions.py`, `vision/action_data.py` | Verified selective downloads, farm splits and cached bird features |
| `vision/train_actions.py`, `vision/train_movement.py`, `tests/behaviour_model.py` | Train the two local behaviour candidates and verify the browser exports |
| `static/behaviour.js`, `static/behaviour.mjs`, `models/behaviour.onnx` | Experimental browser classification on tracked birds |
| `firmware/src/intake.h`, `tests/feeder.cpp` | Weighing state machine and simulated visits |
| `firmware/`, `tests/`, `.vscode/` | ESP32 prototype, checks and VS Code run tasks |

For the standalone Python monitor, ByteTrack IDs are temporary. To enable persistent identification, map printed ArUco markers to registered tags in a private copy of `vision/tags.example.json` named `vision/tags.json`. Test with `.\.edge\Scripts\python vision/check.py`. RFID feeder visits and visible camera counts are separate observations.

### Optional hardware

Use [the guided USB setup](docs/HARDWARE.md) for a passive weighing station. The lower-level firmware/build.ps1 and config.example.h are for manual development. Keep personal farm_config.h files private. The guided profile leaves the servo and gas sensor disabled.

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
| Egg missed | Check the lighting, reset the nest region, remove glare, vary distance and collect similar labelled footage. |
| Birds reported in an empty room | Treat bird numbers as experimental. Collect genuinely empty examples and review false detections. |
| Video visible but no history | Check owner access, saving switch, active nest, network, stable counts and collection pause. Local file checks always stay private. |
| Sensors offline | The server has no recent sensor packet. Camera inference can still work. |
| ZIP unchanged | Review skipped frames or explicitly run the labelled-only export. Training never runs automatically after uploading. |
| Upload or training fails | Check invitation code, storage, file format, GPU allocation and label validation. Restore the complete dataset backup if the import index is missing. |
| Site still shows the previous detector | Check the validation decision and `--list`. Confirm the live download was verified. Reload the dashboard and restart the camera. |

Keep recordings, local databases, training archives, API keys, device configuration and training outputs out of commits. Check model and runtime licensing before wider distribution.
