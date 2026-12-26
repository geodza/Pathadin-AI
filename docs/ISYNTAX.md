# Philips iSyntax in Pathadin AI 5.2

Pathadin opens the original `.isyntax` slide directly. A local worker reads the requested regions through [pyisyntax 0.1.7](https://pypi.org/project/pyisyntax/0.1.7/) and [libisyntax](https://github.com/amspath/libisyntax). You can pan, zoom, prepare fields and run local models without converting the slide or configuring a provider.

## Open a slide on Windows

For a shortcut, drag one `.isyntax` file onto **START PATHADIN.bat** while the app is closed. The launcher opens the viewer with the slide registered locally. Only an opaque slide ID appears in the browser address. From an installed environment you can also run `python launch.py --viewer` or `python launch.py "D:\slides\case.isyntax"`. The default local port for 5.2 is 8768.

To open slides from within Pathadin, follow these steps.

1. Install 64-bit Python 3.12. Run **START PATHADIN.bat** in a fresh copy. If you updated the source in an existing installation, close Pathadin, run **UPDATE DEPENDENCIES.bat**, then start Pathadin again.
2. In **H&E protocols**, select **Slide viewer**. Look for **Philips iSyntax ready** near the slide picker. Click the file picker next to **Slide or image** and select a complete local file. Alternatively, paste the path and choose **Open image / WSI**.
3. Check the image dimensions, level count and spacing on both axes against the scanner record. If spacing is unavailable or incorrect, expand **Missing calibration?**, enter both measured values in µm/px and reopen the same slide. Manual values are specific to that registration. Verify them before preparing a mask or run.
4. Zoom from the overview to an identifiable structure. Inspect the mask at high magnification, correct exclusions and save a reviewed mask before any mask-based analysis.

## Use the slide

| Workspace | First check |
| --- | --- |
| AI Models | Import a supported [ONNX detector](../static/local-guide.html). Centre on tissue and run a preview. Check the overlay before selecting a polygon, reviewed tissue or the entire slide. |
| H&E protocols | Register the slide or use a study registry. Review the mask, prepare a case locally and inspect the exact PNGs and field links. |
| H&E histology | Use **Folder analysis** to scan a folder containing iSyntax and other supported files. **Include subfolders** extends the scan. Use the local preflight to check files and generate masks. |
| IHC | Check the stain and calibration, select an area and inspect the extracted field. In the research study, select the registered slide and eligible polygons for sampling. |

Local inference uses the CPU by default. See [NVIDIA setup](../README.md#optional-nvidia-setup) to install the GPU runtime. Model weights are separate. Whole-slide work can take substantial time and disk space. Leave the source available at its original path and keep the same decoder, model and calibration when resuming.

## Pixels and coordinates

- The coordinate frame is `isyntax_uncropped_level_zero`. The WSI starts at the top left, with X increasing rightward and Y downward. Rectangles include the upper and left edges and exclude the lower and right edges. No macro-image offset is applied.
- The reader selects a native pyramid level and retains fractional positions when resampling. At rounded pyramid boundaries, missing edge cells come from a finer level. Fields outside the WSI are padded white. Viewer tiles use JPEG. Prepared H&E inputs use lossless PNG. RGB values come from the decoder without a separate ICC colour transformation.
- Local runs and study manifests identify the reader, its version, the coordinate frame and the calibration source. Use full-resolution pixel coordinates to align CSV or GeoJSON with the original slide. Check cropping, orientation and coordinate conventions before importing into another viewer.
- A separate worker keeps up to two native slides open. Each pixel transfer contains at most 2,097,152 pixels. Requests for large regions are split into blocks. A single rendered field is limited to 67,108,864 pixels. This limit applies per image, so a whole-slide job can process a much larger slide in tiles.

## Troubleshooting and privacy

If the reader is unavailable, update dependencies in the environment you actually launch. With the standard installation, run `.\.venv\Scripts\python.exe diagnostics.py` and check the Philips iSyntax line. If decoding fails, ensure the file is fully downloaded, is readable and opens in the scanner software. Unsupported scanner variants and damaged files may fail. If the file changed, reopen it and create a new run.

The reader requests only the WSI pyramid and its geometry. Pathadin does not display or export associated label images, macro images or barcode metadata from this reader. The WSI pixels themselves can still contain identifying marks. File paths and run data are saved locally. Keep `data/`, study archives and exports private. Optional remote workflows can send selected images and context to a provider. Review the inputs and obtain authorisation before starting those workflows.

## Reproduce the file checks

Windows testing used the public [OpenPhi example slide](https://zenodo.org/records/5037046) named `testslide.isyntax`. It opened as 37,382 × 73,222 pixels with eight native levels and 0.25 µm/px on both axes. The file is distributed separately. Run the following in PowerShell from the project directory, changing the file path to your authorised local copy.

```powershell
$env:PATHADINAI_TEST_ISYNTAX = 'D:\slides\testslide.isyntax'
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_isyntax*.py' -v
```

With the environment variable unset, the real-file checks skip. They compare pixels against direct reads, test zoom tiles, folder preflight, mask generation and recovery after a decoder restart, and verify H&E, IHC and detector inputs. The automated tests do not run a trained detector or contact a remote provider.

In a separate local check, SoftCTM 20× processed a preview on both CPU and CUDA. The whole-slide CUDA run resumed after a pause and completed all 861 fields. All retained detection centres fell within the slide bounds. These checks cover file handling and execution on one sample. Compatibility with other scanner versions and clinical performance remain unverified. Pathadin is for research use only.
