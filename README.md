# ![PoultrySense — on-device flock monitoring and egg counting](docs/cover.svg)

<p align="center">
  <a href="https://poultrysense.onrender.com/dashboard"><strong>Open dashboard</strong></a> &nbsp; · &nbsp;
  <a href="https://poultrysense.onrender.com/contribute">Contribute footage</a> &nbsp; · &nbsp;
  <a href="GUIDE.md">Field guide</a> &nbsp; · &nbsp;
  <a href="PoultrySense_Colab.ipynb">Colab notebook</a> &nbsp; · &nbsp;
  <a href="docs/RECOVERY.md">Recovery</a>
</p>

**PoultrySense** uses a phone or laptop camera to detect birds and eggs, estimate daily production in one nest and log collections. Video stays on the device. Owners can link a bird to a visual marker and review movement, weighed food intake and confirmed laying changes. Alerts help prioritize inspection.

![PoultrySense dashboard showing two detected birds and the egg production ledger](docs/dashboard.jpg)

<sub>Demo with a simulated camera and sample records. The camera sees zero eggs right now. Three eggs remain on the books until someone confirms collection.</sub>

## Watch two quails

Choose **Combined · Live trial** and tap **Start camera**. Open **Two-quail check** to see how often two boxes appear. You can also **Test a photo** or **Test a video** privately. [Camera modes and photo training →](docs/COMBINED_TRIAL.md) · [Review actions and save a CSV →](GUIDE.md#test-a-video-or-watch-two-quails)

## Try it with one egg

1. [Sign in](https://poultrysense.onrender.com/dashboard) with an owner key or a private seven-day camera pass from the owner.
2. Tap **Start camera** and allow access. Turn on **Egg check** for a private preview.
3. Place an egg on a plain, dark surface. Keep the entire shell in view.

For production, turn off Egg check, draw one box around the **whole nest** and enable **Save counts to farm** on one device. [See how counting works →](GUIDE.md#where-one-egg-goes)

## Two workflows

![Live view runs YOLO11n on camera frames and can save counts. Training uses sampled videos, reviewed labels and Colab.](docs/workflows.svg)

| Start here | Explore |
| --- | --- |
| **Run locally** | [VS Code setup](GUIDE.md#local-setup) · [Camera controls](GUIDE.md#camera-and-sign-in) · [Track a bird](GUIDE.md#track-individual-birds) |
| **Monitor a bird** | [Weigh a feeding visit](GUIDE.md#measure-individual-food-intake) · [Feeder hardware](docs/HARDWARE.md) · [Experimental behaviour model](GUIDE.md#behaviour-preview) |
| **Improve detection** | [Add videos](GUIDE.md#build-the-dataset) · [Review labels](GUIDE.md#review-boxes) · [Train in Colab](GUIDE.md#train-on-a-gpu) · [Compare models](GUIDE.md#test-and-replace-the-detector) |
| **Understand the system** | [YOLO explained](GUIDE.md#what-yolo-predicts) · [Architecture](GUIDE.md#how-the-parts-fit) · [Deployment](GUIDE.md#hosting-and-collaboration) |

**Train on a T4** · Open the [Colab notebook](PoultrySense_Colab.ipynb) and upload one private file, `PoultrySense-T4.zip`. [Build the training package →](GUIDE.md#rebuild-after-adding-videos)

**Temporary camera trial** · Combined Live found 19 of 22 bird boxes in 11 two-bird validation frames, with one extra box. Crowded scenes remain challenging. Stop and choose **Standard · Faster** for quicker updates. [Validation and limitations →](docs/COMBINED_TRIAL.md#what-the-numbers-mean)
