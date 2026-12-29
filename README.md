# Pathadin AI

**Whole-slide image analysis for pathology research**

## Pathadin Workspace 0.5.1 · Native desktop preview

Open a slide in a native Qt window, mark tissue, build reusable analysis workflows and run local ONNX models. The desktop preview includes Philips iSyntax viewing, guided mask editing, binary segmentation training, linked slide comparisons and eight interface languages. It runs offline after dependencies are installed. The public source includes the [ready models tab](desktop_docs/Ready-models.md) for the original TestisAI Pyramid 9 package. It excludes slides and private weights.

Review individual detections in the [cell gallery](desktop_docs/Cell-gallery.md), compare [layers](desktop_docs/Layers.md) and [count cells per structure](desktop_docs/Compartments.md) with custom annotations. For a complete V9 field, you can also review [experimental tubule outlines](desktop_docs/Tubules.md). Press **Ctrl+K** to find commands, bookmarks and results.

Version 0.5.1 adds [full-resolution object counts](desktop_docs/Object-counting.md), a review step for [QuPath imports](desktop_docs/QuPath-import.md) and four-direction Crofton perimeter estimates in [Morphology](desktop_docs/Morphology.md). Recheck earlier counts flagged for downsampling before comparing results.

[Run the desktop app from source](DESKTOP.md) · [User guide](desktop_docs/README.md) · [Eesti](desktop_docs/Start-ET.md) · [Русский](desktop_docs/Start-RU.md) · [Verification](desktop_docs/Verification.md)

![Local model predictions on a public example iSyntax slide](desktop_docs/Prediction.png)

Windows x64 is the tested desktop platform. The [macOS build instructions](mac/README.md) are experimental. Keep existing 5.2.1 studies in the original application. The [feature map](desktop_docs/Feature-map.md) covers workflows still being migrated. This preview is for research use only.

## Pathadin AI 5.2.1 · Original application

Open a digital slide, mark the tissue of interest, run a local detector and review its predictions at the original slide coordinates. Pathadin uses a Python service on your computer and a browser-based viewer.

[What's changed in 5.2.1](docs/MAINTENANCE.md) covers slide switching, repeat analysis, mask revisions, duplicate fields and local performance checks.

**Research use only.** Pathadin has not been clinically validated. A qualified pathologist should review the output.

## Workspaces

| Workspace | What you can do | Processing |
| --- | --- | --- |
| H&E · Protocols | Freeze a study design, inspect the exact fields, schedule repeated readings, collect independent ratings and recalculate results. | Local preflight and optional authorised remote analysis |
| AI Models | Preview a field, analyse a polygon, a reviewed tissue mask or an entire slide, then inspect, correct and export detections. | Local ONNX Runtime |
| H&E · Histology | Review tissue coverage, inspect exact model inputs, compare model responses and revisit cited fields. | Local slide preparation and optional remote analysis |
| IHC · Cell counting | Measure DAB staining, review positive and negative nuclei and edit stain masks. | Local image processing |
| IHC · Research study | Sample fields, freeze a protocol, collect independent readings and compare model estimates with a locked reference. | Local study files and optional remote analysis |

## Quick start on Windows

### Desktop installer

Run `Pathadin-AI-5.2.1-Setup-x64.exe` if you have the Windows installer. It includes a private Python runtime, OpenSlide, the Philips iSyntax reader and ONNX Runtime for CPU. Installation works offline. Open **Pathadin AI** or **Pathadin AI – Slide viewer** from Start. The interface opens in your browser. The notification area icon provides access to the data folder, API settings and **Exit**.

The desktop version keeps data in `%LOCALAPPDATA%\Pathadin AI\data` and optional API settings in `%LOCALAPPDATA%\Pathadin AI\.env`. It starts with a separate workspace and leaves existing source installations untouched. Import trusted models in **AI Models → Manage models**. For updates, exit the app and run the new installer. Removing the app from Windows Settings preserves this workspace.

See [Building and testing the installer](packaging/windows/README.md) to create the executable from a checkout.

### Running from source

1. Install 64-bit Python 3.12. Clone this repository or extract the source archive into a new folder.
2. Double-click **START PATHADIN.bat**. The first launch creates a private Python environment and installs the dependencies. Keep the console window open.
3. The app opens **H&E protocols**. Choose **Slide viewer**, open an authorised slide and check its calibration. For a study, follow the [local preflight](#local-he-preflight) below.
4. To run a local detector, choose **AI Models → Manage models** in the slide viewer. Import a detector and choose **Run preview** on a tissue field before analysing a larger area.

For a command-line setup, run the following commands in the repository folder.

```powershell
py -3.12 setup.py
.\.venv\Scripts\python.exe launch.py
```

**Philips iSyntax** slides open directly in the viewer. Choose the original `.isyntax` using the file picker next to **Slide or image**, or include it in a folder scan. For an existing installation run **UPDATE DEPENDENCIES.bat** once, then restart. See [iSyntax setup and checks](docs/ISYNTAX.md) for calibration, image coordinates and verification.

You can also drag a slide onto **START PATHADIN.bat** while the app is closed. This opens the viewer directly with the selected slide. Opening a file starts no analysis.

OpenSlide reads supported whole-slide files, including SVS, MRXS, NDPI and compatible pyramidal TIFFs. Keep each MRXS file together with its companion directory. Ordinary JPEG and PNG images also work. Physical measurements and local model runs require calibration.

## Local H&E preflight

You can inspect the exact images and planned requests without a provider key. Preflight sends no images to a provider and incurs no API charges.

1. In **Slide viewer**, check the tissue outline against the slide, correct the mask and choose **Save reviewed mask**.
2. Return to **H&E protocols**. Select a suitable protocol, choose **Validate → Freeze version → New study**, then select **One registered slide**. Choose **Pilot** only for a patient set aside from the main cohort.
3. Enter pseudonymous case and patient IDs, source, material and the intended provider and model ID. Choose one reading and leave comparison views unchecked. Select **Create local study**.
4. In **Cases & preview**, select **Refresh masks → Prepare**. Inspect the grid, exact PNGs, request sizes and estimated calls. Stop here for a local check. **Start / resume study** in the reading queue requires separate authorisation for external processing.

Open **Guide** in the app for the detailed [pathologist’s guide](static/he-guide.html).

## Local detectors

Model weights are distributed separately. Local inference needs no provider key.

- **SoftCTM 20×** detects tumour and background cells on H&E fields. Obtain `cell_detection_20x.onnx` and `tissue_sgm.onnx` from the [authors' download section](https://github.com/lely475/SoftCTM#download-pretrained-models). Select the SoftCTM format in the model library and import both files. The app checks each file against the supported release.
- **Custom ONNX detectors** support raw YOLO class scores and decoded XYXY boxes. Enter the class order, stain, input size, resolution and preprocessing used for training. Only import trusted, self-contained files. See the [detector guide](static/local-guide.html) for the accepted shapes.
- **Compute devices** default to CPU on a fresh install. Compatible NVIDIA systems can use the GPU package in a separate environment. See the [CUDA setup notes](#optional-nvidia-setup).

Zoom in to review individual detections or switch to the density view. Click a centre to relabel, exclude or restore a detection. The score filter changes visibility only. CSV and GeoJSON retain original and reviewed labels in full-resolution slide coordinates. Pause and resume runs with the original slide and model files in place.

## Optional NVIDIA setup

On a Windows system with a compatible NVIDIA driver, the following commands create a separate environment with the GPU build of ONNX Runtime. Run them from the repository root in PowerShell.

```powershell
py -3.12 -m venv .venv-gpu
Get-Content requirements.lock.txt | Where-Object { $_ -notmatch '^onnxruntime==' } | Set-Content -Encoding ascii .venv-gpu\base.txt
.\.venv-gpu\Scripts\python.exe -m pip install -r .venv-gpu\base.txt
.\.venv-gpu\Scripts\python.exe -m pip install "onnxruntime-gpu[cuda,cudnn]==1.32.0" "nvidia-cublas~=13.0"
.\.venv-gpu\Scripts\python.exe launch.py
```

The device selector offers CUDA after a successful runtime check. Consult the [ONNX Runtime CUDA documentation](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html) for driver and library compatibility. The standard Windows launcher continues to use the CPU environment.

## Data handling

- Slide paths, annotations, imported models and run records are stored in `data/` by default. Change the location with `PATHADINAI_DATA`. Keep that directory private.
- The local detector and IHC counting workspaces process images on this computer. Remote analysis sends selected slide-derived images and context to the providers you configure. Use only material you are authorised to send. Provider charges may apply.
- To enable remote analysis, copy `.env.example` to `.env`, enter your own keys and model IDs, then restart. Keep keys, slide files, study packages and exports out of version control.

## Guides and checks

- [H&E research review and verification](docs/RESEARCH.md) · [Imaging](docs/IMAGING.md) · [Requests and recovery](docs/ENGINE.md) · [Sampling and analysis](docs/ANALYSIS.md)
- Recalculate an H&E archive locally with `python he-recalculate.py study.zip --output tables --verify`. Preserve the source version and locked dependencies.

- [Local model guide](static/local-guide.html) · [IHC counting](IHC%20-%20START%20HERE.txt) · [IHC study](IHC%20STUDY%20-%20START%20HERE.txt) · [Folder analysis](FOLDER%20ANALYSIS%20-%20START%20HERE.txt)
- Open **OPEN MANUAL.bat** for the H&E guide. Run `python -m unittest discover -s tests -q` in the installed environment for automated software checks. The H&E tests use generated images and prepared responses. They do not measure clinical accuracy or verify live provider behaviour.

## Acknowledgements

Pathadin reads slides with [OpenSlide](https://openslide.org/) and [pyisyntax](https://github.com/anibali/pyisyntax) backed by [libisyntax](https://github.com/amspath/libisyntax). [OpenSeadragon](https://openseadragon.github.io/) displays the slides. The viewer's [licence](static/vendor/LICENSE-OpenSeadragon.txt) is included.

The 20× integration adapts the [SoftCTM](https://github.com/lely475/SoftCTM) workflow by Lydia Anette Schoenpflug and Viktor Hendrik Koelzer. Pathadin processes overlapping tiles independently and retains detections according to the tile containing their centres. The authors' reference implementation averages overlapping probability maps, so results may differ at tile boundaries. See the [upstream licence](LICENSE-SoftCTM.txt) and [OCELOT dataset description](https://lunit-io.github.io/research/ocelot_dataset/).
