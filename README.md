# ![PoultrySense — on-device flock monitoring and egg counting](docs/cover.svg)

<p align="center">
  <a href="https://poultrysense.onrender.com/dashboard"><strong>Open dashboard</strong></a> &nbsp; · &nbsp;
  <a href="GUIDE.md">Field guide</a> &nbsp; · &nbsp;
  <a href="GUIDE.md#phone-corrections-on-a-t4">Colab training</a> &nbsp; · &nbsp;
  <a href="docs/RECOVERY.md">Recovery</a>
</p>

**PoultrySense** uses a phone or laptop camera to detect birds and eggs, estimate daily production in one nest and log collections. Video stays on the device. [Save selected stills privately](GUIDE.md#private-training-samples) for training. Owners can link a bird to a visual marker and review movement, weighed food intake and confirmed laying changes. Alerts help prioritize inspection.

![PoultrySense dashboard showing two detected birds and the egg production ledger](docs/dashboard.jpg)

<sub>Demo with a simulated camera and sample records. The camera sees zero eggs right now. Three eggs remain on the books until someone confirms collection.</sub>

[Project file guide](docs/FILE_GUIDE.md) · [Camera performance](docs/COMBINED_TRIAL.md)

## Check your flock

Choose **Start camera** or **Open photo or video**. The combined detector checks birds and eggs automatically. Camera previews and local files stay on your device. [Camera controls →](GUIDE.md#camera-controls)

Leave **Camera tools** closed for normal use. Open **Areas** to mark a nest, **Save** to log stable counts or linked bird movement, and **Activity** to download estimates. **Setup** handles sideways footage and shows the [automatic CPU or GPU choice](docs/COMBINED_TRIAL.md#automatic-acceleration).

For a crowded recording, pause it and choose **Video tools → Setup → Review every 0.5 seconds**. Each check finishes before playback advances. File previews leave farm records unchanged.

For a fixed nest, save counts on one device only. Use **Collect eggs** after emptying the nest. [See how counting works →](GUIDE.md#where-one-egg-goes)

Open a bird’s [routine report](GUIDE.md#individual-routine-monitoring) for behaviour changes, daily graphs and a printable summary. In **My flock**, use **Check now** to review unusual patterns and **Missing data** to find gaps in observations.

## Two workflows

![Live view runs YOLO11n on camera frames and can save counts. Training uses sampled videos, reviewed labels and Colab.](docs/workflows.svg)

| Start here | Explore |
| --- | --- |
| **Run locally** | [VS Code setup](GUIDE.md#local-setup) · [Camera controls](GUIDE.md#camera-and-sign-in) · [Track a bird](GUIDE.md#track-individual-birds) |
| **Monitor a bird** | [Weigh a feeding visit](GUIDE.md#measure-individual-food-intake) · [Feeder hardware](docs/HARDWARE.md) · [Behaviour research](GUIDE.md#behaviour-preview) |
| **Improve detection** | [Add photos or videos](GUIDE.md#build-the-dataset) · [Review labels](GUIDE.md#review-boxes) · [Train in Colab](GUIDE.md#train-on-a-gpu) · [Compare models](GUIDE.md#test-and-replace-the-detector) |
| **Understand the system** | [YOLO explained](GUIDE.md#what-yolo-predicts) · [Architecture](GUIDE.md#how-the-parts-fit) · [Deployment](GUIDE.md#hosting-and-collaboration) |

**Train on a T4** · [Correct boxes on your phone](GUIDE.md#private-training-samples), then [build the matching notebook and ZIP](GUIDE.md#phone-corrections-on-a-t4). The owner keeps these files private.

**Camera validation** · Balanced with Model5 matched 214 of 367 bird labels and 132 of 154 eggs on development images. On separate test images it matched 78 of 95 birds and 44 of 83 eggs. Crowded birds and distant eggs remain difficult. [Full comparison](docs/COMBINED_TRIAL.md)
