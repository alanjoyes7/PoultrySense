# PoultrySense · Study and field guide

[Project overview](README.md) · [Dashboard](https://poultrysense.onrender.com/dashboard) · [Training notebook](PoultrySense_Colab.ipynb)

## The 30-second explanation

> I built a system that uses a camera to estimate egg production in one nest. I fine-tuned a pretrained YOLO11n detector to locate birds and eggs. A phone runs the exported model in its browser. The model tells us what it sees in each frame. My application compares stable egg counts with the nest balance and records increases. A person confirms collection. That distinction matters because the same egg can appear in hundreds of frames.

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
2. [detector.mjs](static/detector.mjs) loads the authenticated [ONNX model](models/shed-best.onnx) in a Web Worker. ONNX Runtime Web runs the model using WebAssembly. The worker converts red, green and blue values from 0–255 to 0–1.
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
6. Evaluate the chosen model on separate test footage. Export to ONNX, compare the browser output, then deploy the selected file. The web app keeps using its current model until that deliberate replacement.

The local pilot used batch 8, 416-pixel inputs and a maximum of 22 epochs. Epoch 12 performed best. Training ended at epoch 20 after eight epochs without improvement. The Colab notebook is a **new experiment** with a different schedule. It can run for up to 60 epochs and starts from the general pretrained model again. Use the combined dataset so it sees the older examples too.

## Where one egg goes

**Start camera** runs detection. The display can say **Eggs 1** without creating a production entry.

| Mode | What appears | What gets recorded |
| --- | --- | --- |
| Browser preview, default | Birds ≥ 36%, eggs ≥ 60% | Nothing from the camera |
| Egg check | Possible eggs ≥ 25%, birds hidden | Nothing. Enabling it switches saving off. |
| Owner with Save counts to farm enabled | Normal detections and save status | Stable observations and eligible increases |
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

The default proposal models are `models/yolo11n.pt` for birds and `models/poultry.pt` for eggs. With `--weights models/shed-v2.pt`, one trusted custom model proposes both classes. Existing labels and cached proposals are skipped. The command never silently replaces them. The preview you see on your phone uses a separate exported ONNX file.

In this project 26 sampled frames are still pending. Finishing the new videos alone may leave the current ZIP unchanged. You can explicitly [export only the saved labels](#review-boxes) while postponing difficult frames. Consider returning to them later so crowded scenes are represented.

## Questions for a project review

**What did you build yourself?** I adapted a pretrained detector to two classes and built the import and review pipeline, browser inference, nest filter, reporting rules, access controls, ledger, dashboard and deployment. I used Ultralytics for the model and ONNX Runtime Web for browser inference.

**Does it track an individual hen?** The browser detects per frame. Python uses ByteTrack to associate detections across frames. A track ID can change after an occlusion. Persistent identification requires a separate identifier, such as a mapped marker. This system cannot attribute an egg to a specific hen from box proximity alone.

**Does 61.8% mAP50 mean it counts correctly 61.8% of the time?** No. mAP50 summarizes detection performance over confidence cutoffs and classes with a box match threshold of 0.5 IoU. Daily counting quality needs a separate comparison with real collections. The [test results](#current-model-and-limitations) show why reporting per class matters.

**How do you explain precision and recall?** In the small egg test, 28 predictions matched labels, one was extra and seven eggs were missed. Precision is 28 ÷ 29, or 96.6%. Recall is 28 ÷ 35, or 80%. The examples came from a small number of related scenes. Results on new phones and farms may differ.

**Why might the model miss a white egg?** The dataset contains many speckled eggs, and the shape changes with distance, glare and fingers. Add paired clips of hands with and without eggs, empty nests, several lighting conditions and different phones. Keep an independent recording for evaluation.

**How would you validate production?** Record a day of manual nest checks and collection times. Compare the day's true collected count plus the change in nest inventory against the estimate. Inspect overcounts, missed increases and pauses after collection separately.

Further reading from Ultralytics includes [YOLO11 models](https://docs.ultralytics.com/models/yolo11/), [object detection and YOLO labels](https://docs.ultralytics.com/datasets/detect/) and [detection losses](https://docs.ultralytics.com/reference/utils/loss/).

---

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
