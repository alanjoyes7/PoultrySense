# PoultrySense camera and training guide

The local dashboard always stores farm records in `data/farm.db`. Reset records from Settings using `RESET`. Models and training files stay intact. Use [README](README.md) for friends’ uploads and training access.

## Live dashboard with one command

On this configured PC, close the standalone preview with Q. In VS Code open the project folder, then **Terminal → Run Task → PoultrySense · Live dashboard**. Alternatively run this in PowerShell.

```powershell
Set-Location 'D:\Mini Project'
.\.edge\Scripts\python start.py --camera
```

1. Open [the local dashboard](http://127.0.0.1:8000). FastAPI serves the web page and API together. No Live Server, npm, separate camera command or ESP32 is required.
2. Sign in with the value after `ADMIN_TOKEN=` in the local `.env`. Keep the key private.
3. On **Overview**, click **Start camera**. Allow a few seconds for both models to load. Hold the entire egg in view with a little space around it. The dashboard starts with the full frame and draws a yellow egg box when the model is confident. Green tracks are birds.
4. **Live** shows instantaneous detections. Stable counts drive the production estimate. These are observations, not eggs laid. **Shed offline** means the ESP32 has not reported recently. The camera works independently.
5. Click **Stop camera** when finished. Leaving Overview or hiding the tab also stops the camera. Press Ctrl+C in the terminal to shut down the server.

Only the latest annotated frame is held in memory. This mode runs locally on loopback. Do not proxy the camera-enabled process to the internet. The ordinary server and Docker deployment do not include webcam controls. Only one process should use the webcam at a time. For an existing installation missing FastAPI in .edge, install the updated vision/requirements.txt.


## Test the egg counter

1. Start the authenticated camera dashboard and refresh the browser. On Overview, click **Start camera**. Drag around a fixed tray or nest to restrict the count. Use **Use full frame** to clear the selection. Selection lasts until the process restarts.
2. Begin with an empty nest. Show one egg for several seconds. The local camera requires agreement in four of five frames and another 1.5 seconds of stability. Preview counts change before the daily totals.
3. Hide the egg and show it again. The production total should remain at one. Show a second egg beside the first to increase the count to two. A stable increase above the outstanding balance counts as estimated production. Starting with existing eggs will count those eggs on first observation.
4. Remove all eggs, click **Collect eggs** (the button shows the quantity), then confirm. The full outstanding balance moves to collected. Production stays unchanged. Keep the empty nest in view until the waiting message clears before adding another egg. Partial collections and unrecorded removals cannot be inferred from video.
5. Use **Undo last increase** for an erroneous uncollected increase. It reverses that whole increase on its original date. Clear the false detection so the camera can resume. It cannot reverse a collection.
6. Select 7 or 30 days in **Egg history**. Expand recent counts to review events. Midnight in India resets daily totals. Uncollected eggs carry over. Zero means no recorded increase, which can also happen when the camera is off. No previous test observations were imported. Manual hen confirmations remain separate.

This is a single-nest estimate. Keep the camera position fixed and use only one counting source at a time. The system cannot distinguish a new egg from the same egg returned after collection. Dashboard observations persist. Use standalone video previews when testing without writing farm records.

## Run from VS Code on this PC

Open the entire D:\Mini Project folder. Use Terminal → Run Task and type PoultrySense. These tasks use the installed Windows virtual environments directly. No activation or debugger extension is needed. For F5 install Microsoft's Python and Python Debugger extensions, open Run and Debug and select the desired configuration. For code completion select .edge\Scripts\python.exe as the vision interpreter. Use .edge for the camera dashboard and .venv for the standalone server.

On a fresh Windows machine run these commands from the extracted source folder first. This downloads the two pinned checkpoints. Do not load arbitrary .pt files.

```powershell
py -3.12 -m venv .edge
.\.edge\Scripts\python -m pip install -r vision/requirements.txt
.\.edge\Scripts\python vision/download.py
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

## Preview

Choose Camera · birds only, Bird tracking video or Camera · select nest. The file prompt accepts a full path without quotes. Drag a rectangle over the interior of the nest and press Enter. Press Q in the preview to finish. If the camera fails, close other camera applications, check Windows camera access and try --source 1. The preview stays local unless --publish is explicitly selected.

```powershell
.\.edge\Scripts\python vision/monitor.py --source 0 --birds-only
.\.edge\Scripts\python vision/monitor.py --source "D:\Videos\coop.mp4" --select-nest --output review.mp4
.\.edge\Scripts\python vision/monitor.py --source 0 --select-nest
```

For an egg-only close-up photo omit --select-nest to use the whole frame. Never interpret the unrestricted egg detector on a general farm image as a production count. Use --nest X Y WIDTH HEIGHT to reuse the printed pixel coordinates if camera position and resolution stay fixed. Use --verbose for frame IDs. The preview is processed as quickly as the CPU allows. File processing can be slower than playback. Use a new output filename each time.

The initial bird detector is COCO YOLO11n and can detect other bird species. ByteTrack gives each visible bird a temporary number and a short motion trail. Numbers can change or be reused after overlap, exits and restarts. The egg detector uses [PoultryVision](https://huggingface.co/Williamsanderson/PoultryVision). Both pretrained models have AGPL licensing considerations. Review the terms before distribution or hosting. The archive downloads weights separately. See [Ultralytics tracking](https://docs.ultralytics.com/modes/track/) and [training](https://docs.ultralytics.com/modes/train/).

## Alternative connection for counts only

Run `.\.venv\Scripts\python start.py` and visit http://127.0.0.1:8000. Copy only the ADMIN_TOKEN value from .env into the sign-in form. Start Camera · publish to dashboard in another task. For a local camera the script reads DEVICE_TOKEN from .env automatically. Remote deployments require FARM_URL set to your HTTPS origin and DEVICE_TOKEN supplied to the camera host. A camera alone leaves the shed sensor status offline.

The current bird count and stable nest count appear under Camera observations and in the event log. The latest egg count must agree in four of five frames. Snapshots are uploaded about every 15 seconds. Counts disappear after 60 seconds without an update. No images are uploaded. Eggs hidden by birds can be missed. A count is neither a daily total nor proof of which hen laid an egg. Hen records use separate manual confirmations.

For lasting identities copy vision/tags.example.json to vision/tags.json. Match each visual marker number to a registered RFID UID. Test with cards before any animal trial. A marker must be visible inside exactly one bird box and mapped uniquely. The system does not infer identity while the marker is hidden. Use this command instead of the camera task for per-hen movement uploads.

```powershell
.\.edge\Scripts\python vision/monitor.py --select-nest --publish --mapping vision/tags.json
```

## Train on local footage

Run `.\.edge\Scripts\python vision/update_dataset.py` after adding new clips. Only `shed_dataset` is active. All training tools and the F5 training configuration default to it. **Update shed dataset** handles extraction, proposals, review and export together. See [the reviewed shed workflow](SHED_TRAINING.md) and [PowerShell commands](POWERSHELL.md).

For a direct first-model test choose **Test trained shed video** and enter `videos/egg1.mp4`. For the webcam stop the existing server and run `.\.edge\Scripts\python start.py --camera --weights models/shed-best.pt`. The configured filename appears on the same dashboard at port 8000.

## Local checks

The egg test used [Chicken eggs in nest by brittgow](https://commons.wikimedia.org/wiki/File:Chicken_eggs_in_nest_(4782183732).jpg), [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/), with prediction overlays added. A short moving crop of [Free range chicken flock](https://commons.wikimedia.org/wiki/File:Free_range_chicken_flock.jpg) tested tracking code only. Samples are excluded from the source package. A one-epoch synthetic fixture tested checkpoint generation only. The first custom model was later trained in Colab. Its accuracy is too low for dependable shed counts.
