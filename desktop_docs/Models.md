# Pathadin Research 0.5.1 · Local models

Open [Models → Ready models](Ready-models.md) to select a preconfigured detector. Use **My models** to inspect your own imports and training results.

For quick local training choose **Models → Training → Train from regions** to fit a colour classifier to labelled rectangles. For a reusable label history, reserved cases and ranked review, use the [review queue](Review.md). To fit a binary ONNX model, choose [Train from masks](Pixel-training.md).

![A reviewed field selected for local training](Training.png)

## Move a model between computers

1. In **Models**, select the entry and choose **Verify files**.
2. Choose **Export package** and save a new **.pathadin-model.zip** file. Check the names, class labels, metadata and permission to share the weights before sending the file.
3. On the other computer, choose **Import model** and select that ZIP. Keep the ZIP intact. The application reads it directly.
4. Choose **Use model**, select a region and run it. Before starting a comparison, check a familiar image at the intended calibration.

The package contains a version marker, the saved model settings, and the required ONNX files or the trained RGB class centres. The supported SoftCTM pair also carries its license. Pathadin excludes workspace files, regions, slide images, run history, original file paths and device preferences. A user-supplied model can carry its own metadata. A trained RGB classifier contains aggregate colour features, labels, per-class sample counts and a digest of its training inputs.

Import uses a private staging folder. It checks the fixed file list, sizes, model identity, weight hashes, supported ONNX operators and test output before changing the local library. Hashes check consistency. They cannot establish who supplied a model. Only open packages and weights you trust.

**Hide** retains the local copy. **Restore** verifies a hidden entry before returning it to the library. Existing results keep their original model identity.

## Configure an ONNX file

For a standalone ONNX file fill out the adapter form. For a JSON recipe, place model.onnx beside it. To attach the original SoftCTM 20× pair, select cell_detection_20x.onnx beside tissue_sgm.onnx. The two files must match the expected pair. Supply weights you have permission to use.

Choose the input channel order, tensor layout and preprocessing used during training. Pathadin accepts a single float32 image input, batch size one, three channels and a square edge of 128–2048 pixels. The slide must have measured or manually entered resolution on both axes. The model's µm/px value sets the physical field size.

The adapter puts the channels in RGB or BGR order, then applies **(pixel × scale − mean) ÷ standard deviation** per channel. Enter means and deviations in the selected channel order. Presets cover raw 0–255, 0–1, −1 to 1 and ImageNet normalisation. Input tensors can use NCHW or NHWC. Defaults preserve the earlier RGB and NCHW settings.

| Adapter | Required output |
| --- | --- |
| XYXY | Rows of left, top, right, bottom, score and zero-based class index |
| YOLO · 4 + C | Centre x, centre y, width, height and one probability per class |
| YOLO · 5 + C | The same four coordinates followed by objectness and class probabilities. The final score is objectness multiplied by the largest class probability. |
| Classifier | One vector of class logits or probabilities |
| Segmentation | One full-resolution NCHW or NHWC class map with logits or probabilities |

For a binary classifier or segmenter with one output channel, put the negative class first and positive class second. For ordinary detectors, choose input pixels or normalised coordinates in 0–1. Both YOLO layouts support channel-first and row-first matrices. For an ambiguous square output, 4 + C uses channel-first and 5 + C uses row-first.

In a JSON recipe the optional keys are **channel_order** (RGB or BGR), **layout** (NCHW or NHWC), **output_layout** for segmentation, **coordinates** (pixels or normalized) for detectors and **objectness** (true or false) for YOLO. A legacy recipe can omit all five. SoftCTM keeps its fixed two-file recipe.

## Choose a device

CPU is the default. On an installation with the ONNX Runtime CUDA provider, select **CUDA** under **Device** for the selected model. Pathadin checks the provider and runs a test input through that model before accepting the change. Failure leaves the previous selection in place. Device selection applies to this session and model only. Local RGB classifiers always run on CPU. Run details retain the selected device. The runtime can still assign individual operations to the CPU.

The CPU-only build requires no GPU components and offers CPU inference only. Importing a package cannot enable an accelerator or install anything.

## Optional Windows GPU launch from source

The tested source setup used Windows x64, CPython 3.12.14, ONNX Runtime GPU 1.32.0, compatible NVIDIA CUDA 13 and cuDNN 9 libraries, and the native PySide6 dependencies. Use a separate, prepared Python environment with the GPU build of ONNX Runtime. Keep the CPU portable runtime intact. Its Python 3.13 extension cannot load the Python 3.12 GPU binding.

From the extracted source directory containing desktop_main.py, run these checks with your prepared interpreter. The first command checks the desktop with a temporary workspace. The second explicitly requests a small CUDA operation. The third launches the native app.

~~~powershell
python -B -s desktop_main.py --self-test
python -B -s -c "import offline; offline.enable(); import onnxruntime as ort; from pathadinai.local_runtime import _cuda_works; print(ort.__version__, ort.get_available_providers()); raise SystemExit(0 if _cuda_works() else 'CUDA probe failed. Choose CPU.')"
python -B -s desktop_main.py
~~~

Select **Models**, choose an ONNX entry and select **CUDA**. After a successful run, open the result details and check that **device** is **cuda**. Compare the output against CPU on the same field before starting a larger run. If the device is absent or the probe fails, use CPU. The tested host passed a generated image classifier on both providers. This checks execution and does not establish a model's research performance.

## Limits

Pathadin writes uncompressed, versioned packages with a fixed set of filenames. Repacked archives, additional files, links, encrypted entries and external ONNX data are unsupported. Each ONNX file is limited to 1 GiB. Keep space for a private copy during import and inference. For large detector runs use the analysis builder. The region preview accepts at most 16 model tiles.

A successful import verifies compatibility with the chosen adapter. Evaluate performance on independent, representative material before drawing research conclusions.

## Large classification and segmentation runs

Use **Analysis → Local models** for up to **4,096 tiles per model and rectangular field**. The Workspace preview keeps its 16-tile limit. Calibrate both slide axes first. Polygonal regions and holes are unsupported for these two methods. If a field exceeds the limit, split it into smaller rectangles.

Pathadin loads one model session per field and processes tiles from left to right, then top to bottom. Border tiles use white padding at the requested physical resolution. Eligible model pixels exclude that padding. Classification pools tile probabilities in proportion to each tile’s eligible pixel count. Segmentation counts the winning class at each eligible output pixel. The model still sees the white border while predicting, which may affect edge scores.

The saved result includes the original rectangle, slide level and calibration, grid dimensions, nominal and final tile sizes, valid model pixel counts, model identity and selected device. The compact plan replaces a list of individual tile predictions. Only complete fields enter the results. Cancelling abandons the current field and leaves earlier completed fields available.

The colour overlay shows the winning class at each display pixel’s centre. For a classifier, each prediction describes its entire tile. For segmentation, each prediction describes one model output pixel. The uncertainty layer displays the spatial average of **1 − highest class probability**. A higher value means the model assigned less probability to its leading class. This measure does not estimate a calibrated error rate.

Both overlays have a maximum edge of 1,024 pixels. Small features may disappear at this display scale. Counts and pooled scores use the full set of eligible model pixels. Inspect smaller fields for fine detail.
