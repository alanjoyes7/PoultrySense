# How PoultrySense works

## What you can demonstrate

PoultrySense is a single-nest monitoring prototype. It connects a camera, an object detector, a tracker, a counting rule, a database and a browser dashboard. You can also register hens, correct counting mistakes and view history. A separate ESP32 program and marker worker provide interfaces for future field tests.

The project has two independent questions. **Can the software carry an observation from a camera to a chart?** Local testing has demonstrated that path. **Can it reliably recognize everything in this shed?** The first custom model missed most objects. Keep these results separate in your presentation.

## 1. Follow one camera frame

```text
Browser → POST /api/camera/start → Camera thread → OpenCV frame
                                                    ↓
                         YOLO bird boxes → ByteTrack track IDs
                         YOLO egg boxes  → nest and overlap filters
                                                    ↓
                annotated JPEG ← draw boxes         ↓
                      ↓                       stable count
              browser canvas                        ↓
                                     SQLite events → nest balance
                                                    ↓
                                    /api/production → history chart
```

**Startup.** [start.py](start.py) reads options and keys, uses persistent SQLite storage and launches Uvicorn. [app.py](app.py) defines the FastAPI application. It serves HTML, CSS, JavaScript and API endpoints on the same port. The browser requests data and draws the interface. Python owns the camera and executes inference. This explains why one terminal is enough.

**Access.** The browser sends an administrator token with protected requests. A separate device token allows sensor and worker reports. Keeping the roles separate lets a sensor report observations without giving it dashboard management privileges. The dashboard always requires the farm access key.

**Capture.** [camera.js](static/camera.js) requests a start. [live.py](vision/live.py) starts a background thread so API calls can continue while the CPU processes frames. OpenCV reads the host webcam. The browser fetches the latest annotated JPEG from `/api/camera/frame`. The live server keeps the latest frame in memory. Hiding the tab or leaving Overview stops capture. A recorded file goes directly into the standalone preview. A video playing on the desktop never automatically enters the webcam.

**Detection.** In [monitor.py](vision/monitor.py), each processed image passes through bird tracking and, unless disabled, egg prediction. Default files are `yolo11n.pt` for birds and `poultry.pt` for eggs. With `--weights` both passes use the custom model. The default minimum confidence values are 0.30 for birds and 0.60 for eggs. Confidence is a score used for filtering. A score of 0.60 does not establish 60% accuracy.

**Tracking.** A detector answers “where are the birds in this frame?” ByteTrack associates detections across nearby frames using predicted movement and box overlap. The program draws a trail for each track. If two birds cross or leave view, their numbers can change. Counting all track IDs seen in a day could count the same animal repeatedly.

**Egg filtering.** Dragging the nest box selects a region. The detector still sees the whole image. An egg's centre must fall inside the nest and outside detected bird boxes. This can reject clutter but can also hide a real egg underneath a bird. Changing the rectangle cannot recover a missed detection. The blue rectangle itself is the user's selection.

## 2. Turn observations into an egg estimate

Three numbers answer different questions. **Visible** is a frame observation. **In nest** is the outstanding balance. **Estimated today** adds the accepted increases recorded since midnight in UTC+05:30.

1. `StableCount.update` keeps five observations. The newest count must occur at least four times. For example, `1, 1, 0, 1, 1` qualifies. `1, 1, 1, 1, 0` fails because the latest value is zero.
2. The embedded camera waits for that result to persist for at least 1.5 seconds. It reports an accepted change or repeats a stable reading after about 15 seconds. This reduces flicker and limits database writes.
3. `observe_eggs` computes the increase shown below while counting is active. A positive difference creates a `seen` entry and raises the balance. A decrease alone does not prove someone collected eggs.
4. `egg_summary` groups the ledger by day. [production.js](static/production.js) shows the totals and 7-day or 30-day graphs. A day without observations can look like zero production.

```text
increase = max(0, stable_visible - outstanding_balance)
new_balance = outstanding_balance + increase
```

| Step in one day | Accepted view | Added | Balance | Estimated today | Collected today |
|---|---:|---:|---:|---:|---:|
| Start empty | 0 | 0 | 0 | 0 | 0 |
| First egg appears | 1 | 1 | 1 | 1 | 0 |
| Bird hides egg | 0 | 0 | 1 | 1 | 0 |
| Same egg reappears | 1 | 0 | 1 | 1 | 0 |
| Two more appear | 3 | 2 | 3 | 3 | 0 |
| Remove all and confirm collection | 0 | 0 | 0 | 3 | 3 |
| Stable empty view, then one egg | 1 | 1 | 1 | 4 | 3 |

**Why wait after collection?** The program pauses until a reading is at or below the corrected balance. After a full collection that means zero. This keeps the previous image from immediately adding the eggs back. A revision number prevents two browser requests acting on the same outdated balance. Undo voids the last uncollected increase as a whole, on its original day. Collection cannot be undone through that button.

**Counterexample.** Leave two eggs overnight. Tomorrow's estimate starts at zero and the balance remains two. If someone removes one without recording it and a new egg arrives, the visible count returns to two. The app misses that new egg. Begin with an empty fixed nest and record full collections. The system estimates arrivals and cannot prove laying time or which hen laid an egg.

## 3. Separate tracking, identity and behaviour

| Input | What it supports | Main limitation |
|---|---|---|
| YOLO bird box | Location in one image | Other birds may match |
| ByteTrack ID | Continuity during a short track | Crossings and restarts can change IDs |
| Mapped ArUco marker | Link a visible marker to a registered tag | Needs a clear, unambiguous view |
| RFID visit | A tag was read near the feeder | Does not measure consumption |
| Manual egg confirmation | A person recorded an egg for a hen | Separate from nest production |

The optional mapped worker measures how often a tag moves beyond a pixel threshold between samples. `report` requires at least 30 comparisons per tag and computes a movement percentage. Camera movement changes this measurement. Fix the camera position before comparing days.

In `profile` in [app.py](app.py), the current six-hour window is compared with matching windows on up to five previous days. An hour needs ten activity samples. Four usable hours and at least three comparable prior days are needed for a baseline. Activity below 60% of baseline triggers **Watch**. If feeder visits are also below 60% of their average, the status becomes **Inspect**. A previously observed tag with no recent activity for over 15 minutes becomes **Unseen**. Otherwise you may see **Normal** or **Learning**. These are rules for inspection. Missing readings and blocked markers can affect them.

The ESP32 program can report environmental readings, scale measurements, feeder events and RFID visits. `app.py` flags missing sensor reports after three minutes and compares readings to configured limits. The camera can still work while the shed monitor is offline. Physical calibration, reliable delivery and fault testing remain open work.

## 4. Understand the model training cycle

**Dataset.** A video contains many similar pictures. Sampling every three seconds at 30 frames per second takes frames 0, 90, 180 and so on. A minute yields about 20 examples. More frames from one static camera can add very little variety. Use independent days, different lighting, crowded and empty scenes. Keep related clips together when splitting.

**Annotations.** Each image has a matching text file. For an image 1000 pixels wide and 500 high, an egg spanning x=400 to 600 and y=100 to 300 has centre (500, 200), width 200 and height 200. Divide horizontal distances by 1000 and vertical distances by 500. The following line stores that egg.

```text
1 0.500000 0.400000 0.200000 0.400000
```

The columns are class, centre x, centre y, width and height. Class 0 means bird and 1 means egg. A proposal also carries a confidence score. The reviewed training label omits that score. Saving a blank label for a frame full of birds teaches the model that those birds are background.

**Learning.** The retry notebook begins with a pretrained YOLO11n network. For each small batch it predicts boxes and classes, computes errors against labels and adjusts weights. An epoch is one pass over the training set. The learning rate controls adjustment size. Augmentation changes training examples. Validation measures progress without updating the weights. Early stopping ends a run after a period without improvement. Save the best checkpoint and evaluate it on a separate recording. The retry starts fresh from pretrained weights and should include both previous and new reviewed examples.

**Reading scores.** Intersection over union is the overlapping box area divided by the area covered by either box. A match at IoU 0.50 needs at least half that combined area to overlap, with the correct class. One reference object can match only one prediction.

| Metric | Calculation or meaning | Practical question |
|---|---|---|
| Precision | Correct detections / all detections | Can I trust a box? |
| Recall | Correct detections / all labeled objects | How many real objects did I find? |
| mAP50 | Average precision across classes using IoU 0.50 and varying score thresholds | How well are detections ranked? |
| mAP50–95 | Average across progressively stricter overlap requirements | Are the boundaries accurate? |
| Count error | Absolute difference between observed and manual counts | Is the displayed number useful? |

**Your first experiment.** The 41 training images and 20 validation images contained 322 labeled instances. The best epoch was 4, with mAP50 of 19.4%. At the app thresholds on validation images, the model matched 0 of 61 birds and 0 of 15 eggs. At an egg threshold of 0.10 it matched 6 eggs with 12 false alarms. Precision was 6/18 or 33%, recall was 6/15 or 40%. The different results make sense because mAP combines many thresholds and the dashboard uses specific cutoffs. Every false increase can remain in the nest balance until corrected.

## 5. Build the importer yourself

Start with [update_dataset.py](vision/update_dataset.py). Read `main` first. It is the coordinator. The smaller functions each answer one question.

| Question | Code to study | Why it matters |
|---|---|---|
| Have I seen this recording? | `digest`, `plan`, `imports.json` | A SHA-256 fingerprint stays the same when a video is renamed. A different encoding produces a different fingerprint. |
| Which split should it enter? | `plan` | Grouping by recording keeps neighboring frames together. Every fifth new loose recording goes to validation. Related clips still need grouping by the person who filmed them. |
| How do I pick frames? | `samples` in `extract.py` | Multiply frames per second by the interval, round and keep at least one frame per step. Use the index in the image filename. |
| How do I avoid repeated writes? | `ingest` | Stage frames for one clip, hash JPEGs, skip exact matches, then record the import. A retry checks existing frames. |
| Which boxes already exist? | `auto_label.py` and `annotate.py` | Proposals are disposable guesses. A matching text file indicates a saved annotation, even if it is intentionally empty. |
| When may I produce a ZIP? | `publish` and `export_shed.py` | The normal path waits for every label and verifies a temporary ZIP before replacing the previous export. |
| How can I test machine-only labels? | `draft` | A temporary copy contains reviewed pairs plus training predictions. Unsaved validation labels and blank predictions stay out. |

### Work through a batch

Imagine adding five 30-second videos at 30 FPS. With three-second spacing, each has about ten sample points. Before duplicate filtering, four training clips contribute about 40 frames and the fifth contributes ten validation frames. Starting with the pilot, that gives up to 81 training and 30 validation images. The split is by recording count, so unequal video durations can produce a different image ratio.

If you save twelve new frames and press Q, the import index already knows the recordings. The twelve text files tell the reviewer which images are finished. Running the command again skips those recordings during extraction and opens the remaining unsaved images. The previously exported ZIP remains available until review finishes.

**Why keep proposals separate?** Suppose a frame contains four eggs, but the detector draws only three boxes. Automatically accepting them would teach the next detector to treat the fourth egg as background. Add the missed egg and press S. If the detector gets everything right, S alone is enough. Never use the predictions of the model being evaluated as validation truth.

### Reconstruct the algorithm from memory

```text
scan input files and reserve test clips
for each previously unseen recording
    choose one split
    sample by time and skip identical images
    save the source fingerprint
generate proposals for unsaved frames
review the pending frames and save corrected labels
if any label is missing, pause
otherwise validate the combined set and replace the upload archive
```

Run `.\.edge\Scripts\python -B tests/dataset_update.py` to see this logic exercised in a disposable directory. Then read the test assertions. Try to explain why an invalid recording must never be marked complete, and why changing the trained weights does not change earlier labels. The next independent exercise is to predict the split assignments, run the importer with `--dry-run` and compare the plan with your prediction.

## 6. Prove improvements yourself

1. **Trace one prediction.** Preview `videos/egg1.mp4`, then the same recording with `--weights models/shed-best.pt`. Check the command and model name before judging the camera.
2. **Trace one saved label.** Find an egg in the [gallery](shed_dataset/review.html), open its matching text and reconstruct the corners from the centre and size. Converting back is a good check for swapped axes.
3. **Test the ledger.** Run the ledger tests against the disposable database in tests/test_app.py. Changes through the main dashboard persist. If the detector cannot supply a stable count, inspect the API tests in [test_app.py](tests/test_app.py) to study the same logic independently.
4. **Compare fairly.** Use the same validation frames, thresholds and resolution for both checkpoints. Keep an unseen final recording separate. Log manual and predicted counts at fixed timestamps, false positives in empty trays, missed eggs, ID switches at crossings, and elapsed time. A different validation set changes the comparison.
5. **Decide what needs work.** A blank direct preview points toward model, labels or image quality. A good direct preview with a poor webcam result suggests framing or lighting. A box with a delayed total calls for checking the region, stability and collection pause. If totals disappear after restart, verify the working directory and DATA_DIR.

## 7. How sharing and persistence work

Follow the two paths in [sharing.py](sharing.py). Only the local administrator can start a sharing session, approve a recording or switch training downloads on. A second HTTP listener bound to a randomly assigned loopback port serves only the contribution page and its restricted endpoints. Cloudflare forwards the temporary public address to this listener. The public app has no farm, reset or webcam routes.

The owner sends an upload code privately. The browser sends one video per request with the code in the authorization header. The server checks the code, size, available storage and a basic file signature, writes a temporary file and gives the completed clip a random name. The inbox separates network input from model preparation. Approval moves the clip into videos. The importer still requires label review for the main export.

The independent training code can fetch only the reviewed ZIP and notebook. A trainer runs them in Colab using their own resources. Compare scores at the same thresholds, report the dataset hash, and reproduce the selected experiment before accepting a checkpoint. Ending a session revokes access, while downloaded copies remain with recipients.

A farm reset performs one SQLite transaction. It clears farm tables and restores thresholds while leaving access keys, the upload inbox, clips and models untouched. The ledger revision increases so an old collection request cannot change the new balance by mistake.

## 8. Explain the project in a viva

“I built a local dashboard that combines object detection, short-term bird tracking and an egg inventory record. It estimates new eggs from sustained increases, so seeing the same egg in hundreds of frames does not create hundreds of entries. I prepared labeled examples from six recordings and trained a custom model in Colab. Validation exposed low recall at the application thresholds. My next experiment adds independent footage and checks false counts before using the model for farm decisions.”

**Practice questions**

- Why use a database if the camera already reports a number? A frame has no collection history or daily boundary. The ledger keeps that context.
- Why keep a separate test video? Choosing settings by looking at the same examples makes performance on new footage uncertain.
- What has actually been validated? The local application, camera connection, processing path and counting rules have been exercised. Reliable shed detection, permanent visual identification, unattended hardware and deployment recovery need additional evidence.
- What should you implement next? Improve labels and independent evaluation first. If detection becomes reliable, measure tracking continuity and full-day production against a manual log before extending to more nests.

Use the [PowerShell reference](POWERSHELL.md), [training procedure](SHED_TRAINING.md) and [file map](PROJECT_STRUCTURE.md) alongside this guide.
