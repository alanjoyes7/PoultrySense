# Balanced camera trial · 26 December 2026

Sign in to the [dashboard](https://poultrysense.onrender.com/dashboard) on your phone. Tap **Start camera** and allow access. Wait for **Live · Birds … · Eggs …**. Keep the tab visible. The first load downloads about 63 MB. Some scenes request another 38 MB once for Model5. **Basic fallback** means the trial could not start. Check connectivity and restart the camera.

- For a quick test, leave saving off and point the rear camera at your birds or eggs for 5–10 seconds. A successful check draws boxes immediately. More time cannot force a missed object to appear.
- Use **Open photo or video** to check a file locally. Camera, video and photo share the same trial detection rules. File previews cannot change farm records.
- For a fixed nest, clear an old nest selection first. The owner can enable **Camera tools → Save → Save nest counts**. Saving needs four consistent readings over at least two seconds. Verify counts and laying attribution manually.
- Keep a stable angle when observing movement. Switching away stops a live camera. A missed detection is unknown activity. Reconfirm identity after a crossing or disappearance.

## Camera tools

**Fixed camera** starts on for live use. The display advances when a check finishes. Each box stays on the frame the detector checked, even when a hen moves during processing. The display can step or trail a fast bird. Look at **Camera tools → Setup** for the latest time and the median of recent checks. Keep the camera still and the dashboard in view.

For a smoother handheld view, turn off **Fixed camera** under **Setup**. The camera then estimates box positions between checks. Only solid detections count. Dashed boxes are tentative. A number such as #2 identifies a temporary track. Switching views clears temporary links. Check the bird and link it again before logging movement. File playback has separate controls.

| Tool | When to open it |
| --- | --- |
| Save | Owner only. Switch on nest counts or movement records for linked birds. Both start off. Link a visible track to a registered bird for at least 30 seconds. |
| Areas | Choose Nest, Feeder or Water and drag on the video. Changing or clearing the nest switches nest saving off. Check the new view before enabling it again. |
| Activity | Review estimated movement or visits. Download the CSV before starting another session. After stopping, find it under Last session. |
| Setup | Correct sideways footage or check detection speed. For a recorded clip, pause first to enable half-second review. |

**Setup** shows the median and slowest completed check in the last ten attempts. After three successful checks, **checks/s** measures how often the camera returns a checked result, including time waiting for frames. A frame with no bird still counts as a check. Changing the display or saving options starts a new sample. A discarded view never counts as a confirmed absence.

### Reviewing individual birds

Open **My flock → Check now** to see birds flagged for review. **Missing data** highlights gaps in movement, measured feed or laying observations. A bird can appear in both lists. Unknown values stay separate from confirmed zeros.

Open a bird and expand **Activity compared with earlier days**. The movement column covers all sufficiently sampled hours. The matched column compares the same hours within the last six hours and on at least three of the five preceding days. Each hour needs ten samples. Without four common hours the comparison stays in learning. A reduction in feeder visits can reinforce a movement warning only with actual reads in the matched period and three comparable earlier periods. A silent reader cannot establish that a bird stopped eating.

**Download whole flock review (CSV)** saves one snapshot of every registered bird, even with a filter selected. Keep it private. It contains tags, reasons for review, coverage and measured values. A blank measurement means unknown. A zero in a checked egg record is a confirmed zero. The timestamp is the server snapshot time in UTC. Record independent inspection times and findings in the empty keeper columns. To measure warning lead time, separately record the first warning time for each episode. The snapshot cannot reconstruct it later.

For a hardware-free check from the project root, run `.\.venv\Scripts\python -B tests/quail_practice.py`. This opens a local practice farm with synthetic observations. Close its Chrome window to discard the session. Add `--check` for the automatic browser and CSV test.

## A fixed camera in a shed

For a first installation, use a powered laptop with a USB webcam. Choose the webcam in Chrome's camera settings, open the dashboard on that laptop, sign in and press **Start camera**. Choose a stable angle with the birds near the centre. Keep the screen awake, the dashboard visible and the computer connected to power. Confirm the view after restarting. A phone can do the same job while the dashboard stays open.

1. **Camera.** The camera supplies frames. The preview continues while the detector works on one frame at a time. When ready it samples a recent frame instead of working through a growing queue.
2. **Local processing.** The browser downloads the detection models and tests the available processor. A scene check filters backgrounds. If a borderline frame might contain birds, a second check looks at the centre. Two detectors must agree on the original image and the close-up checks must pass. This recovery path cannot add eggs. Dashed outlines are previews.
3. **Tracking.** The tracker links detections between checks. A temporary track number can change when birds cross or leave the view. For individual records, register each bird, link the correct track or use a verified marker and enable **Save bird activity**. Lost tracks and long gaps interrupt activity measurements. An uncertain activity label does not indicate illness.
4. **Records.** Select the nest and enable **Save nest counts** when ready. Confirm laying attribution and collections manually. The dashboard sends enabled measurements to the backend. Live monitoring does not archive the camera video or provide a remote live stream. Opening the dashboard on a different phone starts that phone's own camera.

The ESP32 weighing station handles feeder sensors separately. The Python monitor supports numbered cameras and local files, with a separate single-model path. The current browser trial needs an open dashboard. Direct IP camera streams and automatic unattended browser restart are outside this setup.

## Recording examples for the next model

Use the same camera position for occupied and empty scenes. Put original footage in `videos/`. Put dashboard recordings in `videos/diagnostics/`, which the importer ignores. Keep one independent recording day in `videos/test/` for future testing. Keep related clips together in one split.

| Record | Why it helps |
| --- | --- |
| Empty cage and empty nest, including bars, straw and moving shadows | Tests false alarms. Confirm that there are no birds **or eggs** before saving an empty label. |
| Eggs in an unoccupied nest | Teaches egg detection. Label every visible egg. |
| A single quail, then two, then a group behind the same wire | Compares easy views with occlusion and overlap. Label all visible birds and eggs. |
| Entries, exits, crossings, feeding and drinking | Reveals missed detections and lost tracks. Keep the original video for reviewing movement. |

## Testing from a phone

For a recording, choose **Open photo or video** and select the original file when available. Filming a laptop display adds screen glare, blur and another layer of image compression. Keep birds upright in the picture.

If the footage is sideways, open **Camera tools → Setup → Sideways video?** for a camera or **Video tools → Setup → Sideways video?** for a video. Choose the turn that would put the birds' feet at the bottom. **Rotate input 90° left** suits a scene with the ground on the left edge. The detector rotates its input and maps the results back to the original view. Draw zones on the picture as you see it. Changing orientation resets tracking and pauses saving. Recheck identities before enabling saving again. Each new session starts **As shown**.

**Setup** shows **CPU** or **GPU** and the duration of the last completed check. During long scans the line under the video shows elapsed time. **Check overlapping birds** means a smaller bird box lies mostly inside a larger one. Inspect both before trusting the count.

**Updating last count** means the displayed numbers belong to an earlier frame. In **Camera tools → Setup**, the rolling median covers completed checks among the last ten attempts. The discarded count tracks checks dropped when the view moved. Discarded checks do not count as empty scenes. The timing history stays on the device and resets on stop, orientation changes and processor restarts.

If the phone shows **CPU**, open **Camera tools → Setup** for the reason. Try opening the dashboard directly in Chrome if the current browser lacks WebGPU. The app respects Data Saver. A hardware GPU still needs to pass the local accuracy and speed comparison. Several seconds between checks can interrupt a track. **Uncertain** means there is insufficient activity evidence.

When watching a large bird beside eggs, keep the camera steady. If all three detectors agree strongly on the bird and both egg detectors agree on every plausible egg, the worker checks each egg crop first. When all pass, it can skip extra zooms. Otherwise the worker continues the detailed scan. A large crop that includes both bird and nest can be ambiguous, so the worker also checks a tighter crop before accepting a disputed bird. A large view change while checking this scene discards the old results.

For six or more eggs, small markers keep the tray visible. Open rings show candidates and filled dots show accepted detections. A provisional number can change during verification and never updates farm records. If you pan or zoom across a tray, hold the new view steady while the app checks again. A count belongs to one view, so avoid adding counts across overlapping views.

## Automatic acceleration

Press **Start camera**. The first time a compatible browser starts the trial, it checks the CPU and GPU in turn using the bundled coop picture. This may take several seconds and download about 22 MB of additional runtime files. The picture and its detections never enter farm records. The app skips the GPU test when the browser reports data saver or cannot supply a hardware GPU.

Each processor gets one warm-up and three timed checks. The app chooses GPU when its median time is at least 10% shorter and the class, position and score of every detection agree within tolerance. It remembers the result locally for seven days where browser storage permits. A failed GPU check or runtime error returns to the same detector on CPU and delays the next test for one day. Confirm your saving options after a recovery.

Open **Camera tools → Setup** for a live camera or **Video tools → Setup** for a clip. The speed check shows the calibration result. **Last check took** measures a real frame and identifies the active processor. Crowded frames can take longer than the calibration image. Slow checks can interrupt activity tracking. Use half-second review for recorded clips.

## Following movement

The video keeps playing while detection runs. **Dashed outlines** show likely objects. **Solid boxes** and the bird and egg totals come from completed checks. Only completed checks can update IDs, activity or saved nest counts. A dashed box can disappear when the full check disagrees.

During playback the browser compares small grayscale snapshots to align the overlay with movement. If a check takes over 360 ms and the scene moves with few visible boxes, capable devices can check a newer frame in parallel. This uses the downloaded detector and crop verifier, with at most one extra frame in progress. For distant flocks it can zoom into the center. The full check still covers the whole image. Photos, paused reviews and lower-memory devices skip this extra work. No footage is uploaded.

## Acceleration measurements

In desktop Chrome on one AMD Radeon laptop, 12 paired frames from three recordings took 24.17 s on CPU and 12.24 s on GPU, including first inference. The first frame took 0.47 s on CPU and 1.56 s on GPU. This measures detection time after model loading. Phone performance is unverified. Counts and aggregate matches agreed on all 239 validation images, with small numerical differences in box positions and confidence. This option changes execution speed only.

To check WebGPU on another machine with the private dataset, run `.\.edge\Scripts\python -B tests/combined_validation.py --balanced --gpu live` from the project root. It requires a hardware GPU and writes to `runs/model3/mobile-balanced/webgpu/`, leaving the CPU report intact.

## What runs on the phone

The browser verifies each signed-in model download against a known hash. The trial uses a fine-tuned base, Model3, a cage detector and an eight-output crop verifier. It checks small groups at several scales and verifies nearby eggs separately. The camera preview plays independently while a worker checks one frame at a time. Small or crowded birds take longer. Check the actual phone before relying on motion measurements.

Model5 can replace Model3 on clear bird frames, check a weak egg near a group or shorten a scan through a detailed cage. Live playback continues while Model5 downloads. A photo or a paused clip waits for its result when needed. With Data Saver enabled, under 4 GB of reported device memory or a failed optional download, the camera keeps using the four original assets.

The registered Model1 remains the fallback. The temporary trial requires that parent to be active. Set `DISABLE_COMBINED=1` and restart the service to use only the registered detector. Reverting the trial commit restores the earlier combination. The trial never replaces the database checkpoint.

## Validation on 239 development images

| Configuration | Bird precision / recall | Egg precision / recall | False boxes on 143 negatives |
| --- | --- | --- | --- |
| **Balanced + Model5** | **87.0% / 58.3%** | **100% / 85.7%** | **0** |
| Previous Balanced | 86.25% / 56.4% | 100% / 85.1% | 0 |
| Previous Live | 85.4% / 47.7% | 100% / 74.0% | 0 |
| Previous photo scan | 89.4% / 64.3% | 97.8% / 85.7% | 0 |

The new combination matched 214 birds and 132 eggs, up from 207 and 131. Extra bird boxes fell from 33 to 32. It found 152 of 291 birds in crowded views, up from 147. These are appearances across frames. On the same cage clips it detected the corner egg in 34 of 42 sampled views, up from zero. The lock triggered zero bird detections in 24 views, down from six. Many samples show nearly the same scene.

**Held-out comparison** · Both configurations matched 78 of 95 bird boxes and 44 of 83 egg boxes on 365 images. Both drew five extra bird boxes, zero extra eggs and zero false positives on the 308 negative images. Treat this benchmark as used. Reserve new camera sessions for independent checks.

**Selection** · 95% precision and 85% recall per class are long-term goals. Compare with the current camera on identical inputs. Prefer better average F1 with no loss for either class, no extra or missed egg increase and clean negative checks. Verify a frozen candidate separately. A health warning needs human review.

The offline comparison uses `.\.edge\Scripts\python -B vision/compare_model5.py --gpu`. Add `--cages` on the original laptop for the separate diagnostic replay. The public tracking check uses `.\.edge\Scripts\python -B vision/track_replay.py --gpu` after downloading the NESTLER clips. It compares consecutive IDs against machine-generated tracks, so use it to find breaks in tracking. It cannot verify a bird's real identity.

Run `.\.edge\Scripts\python -B tests/combined_validation.py --balanced live` with Chrome and the private validation data to reproduce the benchmark. Without `--balanced`, the script evaluates the historical workers with the original local weights.

### Earlier camera update on 25 December

The existing trial now double-checks borderline background decisions and skips the expensive zoom grid if all small bird proposals are weak. It also skips close-ups on egg proposals that cannot pass the remaining vote checks. The worker uses the same four assets. Model4 remains an offline experiment. Directly adding its unmatched boxes recovered four birds but added six extra bird boxes, three on negatives. Requiring agreement and crop checks recovered two birds without additional false boxes in this validation run. The gain did not justify an extra 38 MB model on every device.

On the 239 validation images the updated camera retained the same match, extra and miss totals on CPU and GPU, with zero alarms on 143 negative images. In a separate replay of nine views of a cage filmed on a screen, the worker found at least one bird in seven views, previously one. A paired laptop CPU check of the slowest original view fell from 2.70 to 0.66 seconds, with one fewer bird detected on that frame. The second check takes extra time on some formerly rejected views. This replay measures whether a bird was detected, not whether every bird was counted. Test again with a fixed camera and real cage footage.

## Research credits

The experimental cage detector and crop verifier used seven additional Japanese quail observations under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Training involved resizing, manual boxes, crops, colour and scale changes. Original photographs and labels remain outside the repository. Review all model and dataset licences before redistribution or commercial use.

- [novalius](https://www.inaturalist.org/observations/416875027)
- [transbusgirl](https://www.inaturalist.org/observations/413892633)
- [timothy_nature](https://www.inaturalist.org/observations/403807752)
- [Hellen Rabe](https://www.inaturalist.org/observations/374823809)
- [Adolaya](https://www.inaturalist.org/observations/373183763)
- [cinthyalopez](https://www.inaturalist.org/observations/341147322)
- [JieGe](https://www.inaturalist.org/observations/392723980)
