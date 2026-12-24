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

[Project file guide](docs/FILE_GUIDE.md) · [Camera performance](docs/COMBINED_TRIAL.md)

## Check your flock

Choose **Start camera** or **Open photo or video**. The combined detector checks birds and eggs automatically. Camera previews and local files stay on your device. [Camera controls →](GUIDE.md#camera-controls)

The app [chooses CPU or GPU automatically](docs/COMBINED_TRIAL.md#automatic-acceleration). Open **Monitoring options** to see the selected processor and the duration of the last check.

For a crowded recording, pause it and open **Activity & zones**. Enable **Review every 0.5 seconds**, then press **Play** or **Resume**. Each check finishes before the clip advances. Use **Save CSV** before replaying to keep the activity estimates. This review leaves farm records unchanged.

For a fixed nest, open **Monitoring options**, mark the whole nest and enable **Save nest counts** on one device. Use **Collect eggs** after emptying the nest. [See how counting works →](GUIDE.md#where-one-egg-goes)

## Two workflows

![Live view runs YOLO11n on camera frames and can save counts. Training uses sampled videos, reviewed labels and Colab.](docs/workflows.svg)

| Start here | Explore |
| --- | --- |
| **Run locally** | [VS Code setup](GUIDE.md#local-setup) · [Camera controls](GUIDE.md#camera-and-sign-in) · [Track a bird](GUIDE.md#track-individual-birds) |
| **Monitor a bird** | [Weigh a feeding visit](GUIDE.md#measure-individual-food-intake) · [Feeder hardware](docs/HARDWARE.md) · [Behaviour research](GUIDE.md#behaviour-preview) |
| **Improve detection** | [Add photos or videos](GUIDE.md#build-the-dataset) · [Review labels](GUIDE.md#review-boxes) · [Train in Colab](GUIDE.md#train-on-a-gpu) · [Compare models](GUIDE.md#test-and-replace-the-detector) |
| **Understand the system** | [YOLO explained](GUIDE.md#what-yolo-predicts) · [Architecture](GUIDE.md#how-the-parts-fit) · [Deployment](GUIDE.md#hosting-and-collaboration) |

**Train on a T4** · Open the [Colab notebook](PoultrySense_Colab.ipynb) and upload one private file, `PoultrySense-T4.zip`. [Build the training package →](GUIDE.md#rebuild-after-adding-videos)

**Camera validation** · The temporary Balanced trial matched 207 of 367 bird labels and 131 of 154 eggs on development images. Crowded birds remain difficult. Look for **Trial** beside the camera counts. [Full comparison](docs/COMBINED_TRIAL.md)
