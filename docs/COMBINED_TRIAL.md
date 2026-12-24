# Archived combined detector experiment

The dashboard switched to one detector on 24 December 2026. [Current camera controls](../GUIDE.md#camera-controls) cover live monitoring and private file checks. The following results belong to the earlier trial. Its browser workers and weights remain available for offline comparison only.

## What the numbers mean

On 24 December 2026 the Combined Live browser worker matched 175 of 367 bird labels with 30 extra boxes and 114 of 154 egg labels with no extra egg boxes. That gives bird precision of 85.4% and recall of 47.7%, and egg precision of 100% and recall of 74.0%. The 239 validation frames included 143 negative frames with zero false boxes. Among 11 two-bird shed frames it matched 19 of 22 birds with one extra box. Each frame counts separately. The trial still misses birds, especially in crowded scenes. This is exploratory validation with a small two-bird subset. The final test remains reserved.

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
