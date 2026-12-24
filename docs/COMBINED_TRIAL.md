# Test two quails on a phone

1. Sign in to the [dashboard](https://poultrysense.onrender.com/dashboard). Use Wi-Fi for the first download, about 63 MB of models plus the browser runtime.
2. Select **Combined · Live trial**, tap **Start camera** and allow camera access. Prop up your phone so both birds are visible. Leave egg checks and farm saving off for a private bird test.
3. Look for **Combined** next to the counts. Open **Two-quail check** and restart the check once the camera is steady. Watch for one box per bird, especially when they cross. The tally only measures how often two boxes appear.

| Mode | Use it for |
| --- | --- |
| **Combined · Live trial** | Video and moving birds. Checks one view per detector and verifies candidate boxes. Playback continues between checks. |
| **Combined · Detailed** | A stationary scene. Tries flips, different scales, overlapping crops and appearance checks. A scan can take tens of seconds. Moving birds can leave a box before it updates. |
| **Model1 · 4 views** | Comparing the previous experimental detector with the combination. |
| **Standard · Faster** | Quicker box updates, a warm phone or low memory. Stop the camera to change modes. |

## Two ways to use a photo

- **Private check.** Select **Test a photo** and a JPG, PNG or WebP up to 24 MiB. Both combined modes run a detailed scan. The picture stays on this device. No tracking, training, egg events or farm records are created. Use video for movement, feeder visits and inactivity.
- **Training.** Place pictures in `videos\` alongside recordings, or send them through the [invitation-only contribution page](https://poultrysense.onrender.com/contribute). The upload form converts photos to JPEG without the original EXIF metadata. The owner must download approved files from the inbox into `videos\`. Keep entire independent sessions together in `videos\val\` or reserve them in `videos\test\`.

From the project root in PowerShell, run the importer with the vision environment installed.

```powershell
.\.edge\Scripts\python vision/update_dataset.py
```

Loose photos enter training as one frame each. The importer skips exact duplicates. [Review proposed boxes](../GUIDE.md#review-boxes), including missed birds, before exporting and training. Importing alone leaves the running model unchanged.

## What the numbers mean

On 24 December 2026 the Combined Live browser worker matched 175 of 367 bird labels with 30 extra boxes and 114 of 154 egg labels with no extra egg boxes. That gives bird precision of 85.4% and recall of 47.7%, and egg precision of 100% and recall of 74.0%. The 239 validation frames included 143 negative frames with zero false boxes. Among 11 two-bird shed frames it matched 19 of 22 birds with one extra box. Each frame counts separately. The trial still misses birds, especially in crowded scenes. This is exploratory validation with a small two-bird subset. The final test remains reserved.

To repeat the checks with the private validation set, local model1 weights, Chrome and the vision environment, run `.\.edge\Scripts\python tests/combined_validation.py live` or replace `live` with `photo` for the longer multi-view pass. The benchmark uses original images. Phone input size and processing speed vary.

## Operation and rollback

The trial keeps the active model1 record unchanged. A worker loads its exact expected version, model3, an experimental cage detector for bird votes, and the scene and crop verifier. All files require camera access. A missing file, an unsupported browser or a different base model triggers Standard. Set `DISABLE_COMBINED=1` and restart the service to disable trial downloads. Already open workers keep running until stopped. A clean checkout using the packaged model falls back to Standard.

This is a private, noncommercial student experiment. The trial has **not** passed the release rule of 95% precision and 85% recall for each class with zero negative alarms. It cannot confirm persistent identity or diagnose disease.

## Research credits

The experimental cage detector and crop verifier used seven additional Japanese quail observations under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Training involved resizing, manual boxes, crops, colour and scale changes. Original photographs and labels remain outside the repository. Review all model and dataset licences before redistribution or commercial use.

- [novalius](https://www.inaturalist.org/observations/416875027)
- [transbusgirl](https://www.inaturalist.org/observations/413892633)
- [timothy_nature](https://www.inaturalist.org/observations/403807752)
- [Hellen Rabe](https://www.inaturalist.org/observations/374823809)
- [Adolaya](https://www.inaturalist.org/observations/373183763)
- [cinthyalopez](https://www.inaturalist.org/observations/341147322)
- [JieGe](https://www.inaturalist.org/observations/392723980)
