# Balanced camera trial · 24 December 2026

Sign in to the [dashboard](https://poultrysense.onrender.com/dashboard) on your phone. Tap **Start camera** and allow access. Wait for **Live · Birds … · Eggs … · Trial**. Keep the tab visible. The first load downloads about 63 MB. **Basic fallback** means the trial could not start. Check connectivity and restart the camera.

- For a quick test, leave saving off and point the rear camera at your birds or eggs for 5–10 seconds. A successful check draws boxes immediately. More time cannot force a missed object to appear.
- Use **Open photo or video** to check a file locally. Camera, video and photo share the same trial detection rules. File previews cannot change farm records.
- For a fixed nest, clear an old nest selection first. The owner can enable **Monitoring options → Save nest counts**. Saving needs four consistent readings over at least two seconds. Verify counts and laying attribution manually.
- Keep a stable angle when observing movement. Switching away stops a live camera. A missed detection is unknown activity. Reconfirm identity after a crossing or disappearance.

## Try GPU acceleration

The CPU is the default. On a browser that offers WebGPU, start the camera, open **Monitoring options** and switch on **GPU acceleration (experimental)**. Stop and restart the camera. For local video the switch is under **Activity & zones**. Reopen the file to apply it. The preference stays in this browser.

Look for **GPU** beside **Last check took**. Compare several checks on the same scene after startup. The first GPU load needs roughly 22 MB of additional runtime files and the first check may take longer. Turn the switch off and reopen the camera if your device gets hot or checks slow down. If GPU startup or execution fails, the app turns the preference off and retries the same detector on CPU. Check your saving options again after a recovery.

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
