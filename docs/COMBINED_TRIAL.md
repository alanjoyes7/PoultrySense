# Balanced camera trial · 24 December 2026

Sign in to the [dashboard](https://poultrysense.onrender.com/dashboard) on your phone. Tap **Start camera** and allow access. Wait for **Live · Birds … · Eggs … · Trial**. Keep the tab visible. The first load downloads about 63 MB. **Basic fallback** means the trial could not start. Check connectivity and restart the camera.

- For a quick test, leave saving off and point the rear camera at your birds or eggs for 5–10 seconds. A successful check draws boxes immediately. More time cannot force a missed object to appear.
- Use **Open photo or video** to check a file locally. Camera, video and photo share the same trial detection rules. File previews cannot change farm records.
- For a fixed nest, clear an old nest selection first. The owner can enable **Monitoring options → Save nest counts**. Saving needs four consistent readings over at least two seconds. Verify counts and laying attribution manually.
- Keep a stable angle when observing movement. Switching away stops a live camera. A missed detection is unknown activity. Reconfirm identity after a crossing or disappearance.

## Testing from a phone

For a recording, choose **Open photo or video** and select the original file when available. Filming a laptop display adds screen glare, blur and another layer of image compression. Keep birds upright in the picture.

If the footage is sideways, open **Monitoring options → Detection orientation** for a camera or **Activity & zones → Detection orientation** for a video. Choose the turn that would put the birds' feet at the bottom. **Rotate input 90° left** suits a scene with the ground on the left edge. The detector rotates its input and maps the results back to the original view. Draw zones on the picture as you see it. Changing orientation resets tracking and pauses saving. Recheck identities before enabling saving again. Each new session starts **As shown**.

The line under the video shows **CPU** or **GPU** and the duration of the last completed check. During long scans it shows elapsed time. **Check overlapping birds** means a smaller bird box lies mostly inside a larger one. Inspect both before trusting the count.

If the phone shows **CPU**, open **Monitoring options** for the reason. Try opening the dashboard directly in Chrome if the current browser lacks WebGPU. The app respects Data Saver. A hardware GPU still needs to pass the local accuracy and speed comparison. Several seconds between checks can interrupt a track. **Uncertain** means there is insufficient activity evidence.

When watching a large bird beside eggs, keep the camera steady. If all three detectors agree strongly on the bird and both egg detectors agree on every plausible egg, the worker checks each egg crop first. When all pass, it can skip extra zooms. Otherwise the worker continues the detailed scan. A large crop that includes both bird and nest can be ambiguous, so the worker also checks a tighter crop before accepting a disputed bird. A large view change while checking this scene discards the old results.

For six or more eggs, small markers keep the tray visible. Open rings show candidates and filled dots show accepted detections. A provisional number can change during verification and never updates farm records. If you pan or zoom across a tray, hold the new view steady while the app checks again. A count belongs to one view, so avoid adding counts across overlapping views.

## Automatic acceleration

Press **Start camera**. The first time a compatible browser starts the trial, it checks the CPU and GPU in turn using the bundled coop picture. This may take several seconds and download about 22 MB of additional runtime files. The picture and its detections never enter farm records. The app skips the GPU test when the browser reports data saver or cannot supply a hardware GPU.

Each processor gets one warm-up and three timed checks. The app chooses GPU when its median time is at least 10% shorter and the class, position and score of every detection agree within tolerance. It remembers the result locally for seven days where browser storage permits. A failed GPU check or runtime error returns to the same detector on CPU and delays the next test for one day. Confirm your saving options after a recovery.

Open **Monitoring options** for a live camera or **Activity & zones** for a clip. The speed check shows the calibration result. **Last check took** measures a real frame and identifies the active processor. Crowded frames can take longer than the calibration image. Slow checks can interrupt activity tracking. Use half-second review for recorded clips.

## Following movement

The video keeps playing while detection runs. **Dashed outlines** show likely objects. **Solid boxes** and the bird and egg totals come from completed checks. Only completed checks can update IDs, activity or saved nest counts. A dashed box can disappear when the full check disagrees.

During playback the browser compares small grayscale snapshots to align the overlay with movement. If a check takes over 360 ms and the scene moves with few visible boxes, capable devices can check a newer frame in parallel. This uses the downloaded detector and crop verifier, with at most one extra frame in progress. For distant flocks it can zoom into the center. The full check still covers the whole image. Photos, paused reviews and lower-memory devices skip this extra work. No footage is uploaded.

## Acceleration measurements

In desktop Chrome on one AMD Radeon laptop, 12 paired frames from three recordings took 24.17 s on CPU and 12.24 s on GPU, including first inference. The first frame took 0.47 s on CPU and 1.56 s on GPU. This measures detection time after model loading. Phone performance is unverified. Counts and aggregate matches agreed on all 239 validation images, with small numerical differences in box positions and confidence. This option changes execution speed only.

To check WebGPU on another machine with the private dataset, run `.\.edge\Scripts\python -B tests/combined_validation.py --balanced --gpu live` from the project root. It requires a hardware GPU and writes to `runs/model3/mobile-balanced/webgpu/`, leaving the CPU report intact.

## What runs on the phone

The browser checks four signed-in downloads against known hashes. The trial uses a fine-tuned base, Model3, a cage detector and an eight-output crop verifier. It checks small groups at several scales and verifies nearby eggs separately. The camera preview plays independently while a worker checks one frame at a time. Small or crowded birds take longer. Check the actual phone before relying on motion measurements.

The registered Model1 remains the fallback. The temporary trial requires that parent to be active. Set `DISABLE_COMBINED=1` and restart the service to use only the registered detector. Reverting the trial commit restores the earlier combination. The trial never replaces the database checkpoint.

## Validation on 239 development images

| Configuration | Bird precision / recall | Egg precision / recall | False boxes on 143 negatives |
| --- | --- | --- | --- |
| Balanced trial | 86.25% / 56.4% | 100% / 85.1% | 0 |
| Previous Live | 85.4% / 47.7% | 100% / 74.0% | 0 |
| Previous photo scan | 89.4% / 64.3% | 97.8% / 85.7% | 0 |

Balanced matched 207 of 367 bird boxes and 131 of 154 eggs. It drew 33 extra birds in positive images and no extra eggs. On crowded shed frames it found 147 of 291 birds, up from 116. The old detailed photo scan had higher recall on this set. Counts are object appearances across frames, not unique animals.

The mixed validation includes repeated scenes and was used during development. Phone camera accuracy may differ. The release requirement of 95% precision and 85% recall for each class is still unmet for birds. No independent final test was opened. This research prototype supports early warnings and cannot diagnose disease.

Run `.\.edge\Scripts\python -B tests/combined_validation.py --balanced live` with Chrome and the private validation data to reproduce the benchmark. Without `--balanced`, the script evaluates the historical workers with the original local weights.

## Research credits

The experimental cage detector and crop verifier used seven additional Japanese quail observations under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Training involved resizing, manual boxes, crops, colour and scale changes. Original photographs and labels remain outside the repository. Review all model and dataset licences before redistribution or commercial use.

- [novalius](https://www.inaturalist.org/observations/416875027)
- [transbusgirl](https://www.inaturalist.org/observations/413892633)
- [timothy_nature](https://www.inaturalist.org/observations/403807752)
- [Hellen Rabe](https://www.inaturalist.org/observations/374823809)
- [Adolaya](https://www.inaturalist.org/observations/373183763)
- [cinthyalopez](https://www.inaturalist.org/observations/341147322)
- [JieGe](https://www.inaturalist.org/observations/392723980)
