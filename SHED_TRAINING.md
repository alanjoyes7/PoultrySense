# PoultrySense shed training

Start with [the label gallery](shed_dataset/review.html). Open it in a browser from the project folder. Use **Large view** or **Hide boxes** to check the birds behind mesh and the overlapping eggs.

## What is prepared

The original six videos remain available. The incomplete working copy was retired. Keep the whole `shed_dataset` folder for future imports.

The reviewed copy lives in `shed_dataset/`. Class 0 is **bird**, so you can include the small, speckled birds in this shed without asserting their species. Class 1 is **egg**. The class numbers still match the original data. Boxes describe visible objects, not individual IDs. Background birds obscured by other birds, wire or poor focus remain a source of uncertainty.

| Split | Frames | Bird boxes | Egg boxes | Sources |
|---|---:|---:|---:|---|
| Train | 41 | 137 | 109 | shed1, shed2, shed3 and 9 egg1 views |
| Validation | 20 | 61 | 15 | shed4, shed5 and 3 egg1 views |
| Total | 61 | 198 | 124 | 322 object boxes |

The bird subset uses 49 existing frames. Seven difficult or repetitive shed frames were excluded. The egg subset uses 12 samples from the 11-second pan. Training uses the second tray group in frames 46–166, with the left edge trimmed at frames 46 and 166. Validation uses the first group in frames 0, 236 and 262, cropped to the left 650 pixels. The two subsets share a recording, lighting and background. Some eggs appear repeatedly within a split. The counts above are labelled instances, not unique animals or production totals.

The pretrained detectors missed many birds and eggs. The initial proposals in `proposals/` are kept separate from the visually reviewed and corrected boxes in `labels/`. Check [the manifest](shed_dataset/manifest.csv) for frame indices, proposal counts and final box counts. Crowded scenes are approximate. This is a pilot set. **Record another egg tray and a separate flock session before drawing conclusions about accuracy.** Include empty tray footage and birds and eggs together. Keep those new sessions out of training for an independent test.

## Update the reviewed dataset

### 1. Put new footage in the right place

Use [the sharing instructions](README.md) for friends. Check trusted uploads in `data/inbox` and approve them in Settings. Accepted files move to `videos/`. After review and export, enable training downloads only for people allowed to receive the entire ZIP.

| Folder | Assignment |
|---|---|
| `videos/` | Automatic. Loose clips in each batch are sorted by filename. Across runs, positions 5, 10, 15 and so on go to validation. Others go to training. The original six are already registered separately. |
| `videos/train/` | Explicit training clips. Use for related sessions you want the model to learn from. |
| `videos/val/` | Explicit validation clips from different sessions. Prefer this for the next independent egg recording. |
| `videos/test/` | Never extracted. Use only after selecting a model. Copies with identical file contents are also skipped. |

The importer reads direct files in those four locations. Formats are MP4, MOV, MKV, AVI, M4V and WebM if OpenCV can decode the codec. Copy completely before running. Do not import from nested folders. A single recording stays together. Pin related clips from the same session together to avoid near-duplicate views across splits. Do not put a continuous session into several folders.

Film from the intended camera position and include different days, backgrounds, birds near eggs, overlapping eggs, empty scenes and shadows. A new egg validation session improves coverage. The first pilot's shared egg recording still limits independence. Keep a genuinely unseen session for final testing.

### 2. Run the importer

```powershell
Set-Location 'D:\Mini Project'
.\.edge\Scripts\python vision/update_dataset.py
```

In VS Code the equivalent task is **PoultrySense · Update shed dataset**. Run only one importer at a time. It checks SHA-256 file hashes, remembers assignments in `shed_dataset/imports.json`, samples one frame every three seconds and ignores exact repeated JPEGs. For example, a 60-second clip typically contributes no more than 20 frames. It adds images to the current set and runs the two pretrained detectors on pending images without drafts. No camera, dashboard, manual splitting or cloud login is needed for preparation.

| Optional switch | Effect |
|---|---|
| `--dry-run` | Show new recordings and assignments without extracting or exporting. |
| `--seconds 6` | Use a wider interval on the next new clips. Existing clips stay unchanged. |
| `--prepare-only` | Run extraction and suggestions unattended. Resume later with the normal command. |
| `--weights models/shed-v2.pt` | Use an improved model for new suggestions once you have evaluated it. Existing suggestions remain as saved. |
| `--draft` | Create a separate experimental training ZIP without opening the reviewer. |

Choose at most one of `--dry-run`, `--prepare-only` and `--draft`. Sampling interval and weights can be combined with these modes. Moving a known file or changing its name never reassigns it. A recompressed recording has a different hash and can leak similar frames into another split. Keep only one version of each session. Avoid running the standalone extractor on clips handled here because it does not register imports.

### 3. Review suggestions

The normal command shows unsaved frames. Check every target. You only need to draw boxes where suggestions are missing or wrong. A frame with no predictions can still contain birds.

| Key or action | Result |
|---|---|
| S | Accept the current nonempty set of boxes and advance |
| C or E, then left-drag | Add a tight bird or egg box |
| Right-click inside a wrong box | Delete the box |
| U | Undo the latest added box |
| N | Save an empty label only if neither target is visible |
| Space | Skip temporarily. The final ZIP waits for the label |
| Q | Exit. Run the same update command again to resume |

Use one box per visible object. Do not label an entire tray as one egg. Avoid guessing fully hidden objects. Coordinate conversion and class numbers are automatic. To edit saved frames, run `.\.edge\Scripts\python vision/annotate.py --review` and rerun the importer afterwards. The first saved edit backs up the prior label in `label_backups`.

### 4. Understand the output and recover from interruptions

The default command validates both splits and rebuilds the reviewed archive automatically. Wait for **Ready: PoultrySense-Shed.zip**. Open [review.html](shed_dataset/review.html) to check the overlays and [manifest.csv](shed_dataset/manifest.csv) to see image counts and source filenames. The ZIP includes reviewed images, labels, portable YAML and the manifest. The full videos, proposal JSON and import index stay local. Upload only images you have permission to share.

**Unattended experiment**

```powershell
.\.edge\Scripts\python vision/update_dataset.py --draft
```

This creates `PoultrySense-Draft.zip` from all reviewed pairs plus outstanding training images that have at least one predicted box. It skips pending validation images and unverified empty frames. The draft never promotes machine boxes into reviewed labels. If no extra training predictions qualify, the command reports that no new draft was created. An old ZIP may still be on disk. Check the terminal before uploading. The Colab notebook can read the draft format, but missing labels and false boxes can reinforce model errors. Use reviewed data for the main result.

| Symptom | Action |
|---|---|
| Zero new recordings | Known hashes are skipped. The normal command still resumes review or rebuilds the ZIP. |
| Missing or invalid video | Finish copying or convert the damaged file to a readable MP4 outside the watched folders. Rerun the command. |
| Pending images after closing review | Run again. Earlier saves remain. Do not upload an older ZIP by mistake. |
| Missing class, unreadable frame or invalid box | Inspect the listed file, correct the label or provide independent examples of the missing class. Rerun validation. |
| Permission denied replacing ZIP | Close programs holding it open and rerun. The standard ZIP is replaced only after a successful build and integrity check. |
| Missing imports.json | Restore it from your dataset backup. The ZIP alone lacks the index. |

Keep a copy of `shed_dataset` and your source clips before major changes. The numbers at the top are the pilot baseline. Later exports reflect your latest reviewed set.

### 5. Run the next experiment in Google Colab

1. Open [Colab](https://colab.research.google.com/) and upload [PoultrySense_Retry.ipynb](PoultrySense_Retry.ipynb). Keep [PoultrySense_Colab.ipynb](PoultrySense_Colab.ipynb) for reproducing the first settings.
2. Choose **Runtime → Change runtime type → GPU**, then run cells from the top. The GPU check should pass. If a GPU is unavailable, retry later or use the optional local commands in [POWERSHELL.md](POWERSHELL.md).
3. At the upload prompt select **PoultrySense-Shed.zip**. Compare counts with your local validation output and inspect the example boxes before training. If the counts are old, check the archive date and whether export finished.
4. The retry starts with pretrained `yolo11n.pt` and uses the entire updated training split. It uses AdamW, a learning rate of 0.0003, up to 100 epochs and patience of 30. A longer run cannot repair missing labels.
5. Save `shed-v2.pt`, run evaluation and download `PoultrySense-results-v2.zip` before disconnecting. Record the dataset version, settings and per-class errors. Use a new filename for each later experiment. The notebook reuses the v2 names.
6. Copy the checkpoint into `models`. Keep the report ZIP for plots, settings, results and checkpoint backup. Never load untrusted weights.

| File | Role |
|---|---|
| `PoultrySense-Shed.zip` | Input data for Colab |
| `PoultrySense-results.zip` | Original experiment report and backup |
| `models/shed-best.pt` | First custom detector, already installed |
| `models/shed-v2.pt` | Expected retry output, only available after training and copying |

### 6. Compare before using the model

Replace `day11_test.mp4` with an actual untouched video. Press Q after each preview. These commands do not publish counts.

```powershell
.\.edge\Scripts\python vision/monitor.py --source videos/test/day11_test.mp4
.\.edge\Scripts\python vision/monitor.py --source videos/test/day11_test.mp4 --weights models/shed-best.pt
.\.edge\Scripts\python vision/monitor.py --source videos/test/day11_test.mp4 --weights models/shed-v2.pt
```

Compare missed birds, missed eggs, false alarms on empty trays, ID switches and manual counts at the same timestamps. Keep thresholds and test footage constant. Compare validation metrics directly only when the split is unchanged. Keep the old model if the new one is worse.

```powershell
.\.edge\Scripts\python start.py --camera --weights models/shed-v2.pt
```

Stop any existing server before the command above. Open [the dashboard](http://127.0.0.1:8000), sign in and check the filename. The **Test trained shed video** task targets the first model.

### First run and retry

Best epoch 4 yielded mAP50 of 19.4%. On 20 validation images at 640 pixels, using one match per object at IoU of at least 0.50 before tracking or nest filtering, the bird detector matched 0 of 61 with 3 false positives at confidence 0.30. The egg detector matched 0 of 15 at 0.60. At 0.10 it matched 6 eggs with 12 false positives. Avoid using this checkpoint for production counts.
