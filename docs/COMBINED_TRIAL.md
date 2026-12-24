# Automatic combined detection

The [dashboard](https://poultrysense.onrender.com/dashboard) chooses the scan automatically. There is no model menu. Keep the tab open for the initial download of about 63 MB of weights plus the runtime.

- **Camera and videos** use one view per detector. Playback continues while the worker checks a frame. On slower devices the boxes update less often than the video.
- **Photos** use the highest-scoring detailed scan with multiple views and overlapping crops. It took about 16 seconds per shed frame on the development laptop. That delay would make the boxes stale on moving birds.
- **Basic fallback** appears if the combination cannot load, fails, or the active base changes. It runs the registered detector alone. Check connectivity and restart the camera to retry. Setting `DISABLE_COMBINED=1` disables new trial downloads.

Model1 and Model3 propose birds and eggs. The cage specialist contributes bird votes only. A smaller verifier checks the scene and candidate crops. The browser validates all four files before inference. The Atlas base stays Model1. Scripts that score Model1 alone do not measure the combined detector.

## Validation on 239 images

| Automatic scan | Bird precision / recall | Egg precision / recall | False boxes on 143 negatives |
| --- | --- | --- | --- |
| Camera and video | 85.4% / 47.7% | 100% / 74.0% | 0 |
| Detailed photo | 89.4% / 64.3% | 97.8% / 85.7% | 0 |

The two scans matched 175 and 236 of 367 bird labels, and 114 and 132 of 154 egg labels respectively. These exploratory validation frames helped select the approach. Crowded birds remain easy to miss. The independent final test remains reserved.

To repeat the checks with the private validation set, local model1 weights, Chrome and the vision environment, run `.\.edge\Scripts\python tests/combined_validation.py live` or replace `live` with `photo` for the longer multi-view pass. The benchmark uses original images. Phone input size and processing speed vary.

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
