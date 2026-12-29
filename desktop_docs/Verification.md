# Pathadin Research 0.5.1 · Verification notes

## Desktop 0.5.1

On Windows x64, 219 desktop tests and six separate interface checks passed with the large count, GPU, iSyntax and V9 fixtures enabled. The original application passed 308 Python tests and eight JavaScript checks. To include the 144-megapixel regression test in a local run, set the environment variable PATHADIN_TEST_LARGE_COUNTS to 1 before running python check_desktop.py.

At 0.25 µm per pixel, a reference grid of 7.5 µm disks spaced 50 µm apart gave 1,600, 2,025, 2,500 and 3,600 objects for fields of side 2, 2.25, 2.5 and 3 mm respectively. Density stayed at 400 objects/mm². Tests also cover polygon exclusions, tile seams, threshold selection, calibration checks, the CSV metadata preview, partial QuPath imports and Crofton perimeter estimates. These software tests do not establish clinical accuracy.

## Desktop 0.5

On Windows x64, the desktop suite passed 190 tests and six separate interface checks with the local GPU, iSyntax and V9 fixtures enabled. Tests exercised the eight interface languages, rejected invalid references, checked overlap accounting and reopened saved workspaces. The iSyntax gallery check used the public OpenPhi example described below.

In an isolated CPU walkthrough, the V9 cell positions, classes and scores matched the original reference CSV for all 155 retained detections. The walkthrough confirmed a point and excluded another in a temporary review, saved two layers and a bookmark, measured four provisional inner regions and reopened the original and revised results. These edits exercised the controls and carry no research interpretation.

At the exploratory map threshold of 0.50, the outer map produced one connected area with six holes and the inner map produced four fragments. All touched the field boundary. This field cannot establish the count of whole tubules or the accuracy of the outlines. No slide or private screenshot is distributed with the software.

The CUDA walkthrough reproduced all five class counts. Relative to the reference CSV, its largest position difference was below 0.001 full-resolution pixel and its largest score difference was below 0.000001. A separate 0.4 test workspace containing V9 and iSyntax results opened in 0.5. Adding two overlapping test rectangles assigned 119 points exclusively, 25 to the overlap and 11 to neither rectangle. Saving to a new file left the previous workspace byte-for-byte unchanged.

## TestisAI Pyramid 9 in 0.4

The original private model was identified by its 44,991,049-byte ONNX file, SHA-256 `258fd14ce4722b9e3b2a6242ab81a36c0c2bfa1a27da96b20c4f2c46e5563eb5` and complete recipe. The desktop walkthrough loaded the original reference field with its known 0.16 µm/px calibration. CPU and CUDA each reported 263 initial candidates and 155 detections retained at 0.36. The class totals in [catalogue order](Ready-models.md) were 23, 35, 49, 31 and 17. CPU preview and expanded analysis agreed on coordinates. These are reproducibility checks on one field. They do not measure clinical accuracy.

The Windows walkthrough checked the catalogue in all eight languages, selected and reselected the same central field, filtered each colour layer and saved and reopened the workspace. Separate checks covered CSV counts, PDF generation and preservation of both licence files in model packages. The original control image is excluded from distribution.

## Earlier 0.3 release checks

The following build details and test counts refer to the 0.3 baseline.

This preview is for research. The checks below exercise the software. They do not measure clinical accuracy or establish the quality of predictions on new specimens.

## What ran on Windows x64

| Build | Checks | Result |
|---|---|---|
| Freshly extracted desktop source with Python 3.12 and Qt 6.10.2 | Desktop suite with CUDA enabled | 144 passed |
| Same source | Six additional checks covering mask editing, comparison, label review, resource indicators, guided masks and figure export | All six passed |
| Freshly extracted portable archive with private Python 3.13 runtime | Selected tests available without the development QtTest module | 118 passed and one CUDA-only test skipped |
| Original 5.2.1 source in the source archive | 308 Python tests with FastAPI and httpx, plus eight JavaScript checks | All passed |

The portable and workstation launchers passed their startup self-tests. The portable runtime blocked both deliberate network probes in the offline check. The desktop tests used an isolated data directory. No paid inference or hosted model service was used.

The offscreen Qt walkthrough opened the seven main sections in English, Estonian, Russian, Georgian, German, French, Spanish and Italian at 1080 × 655. This checks layout and navigation. Some technical messages are still in English. A 0.2 test workspace containing a mask and region geometry opened in 0.3 and saved to a separate file with the same results. The original file remained byte-for-byte unchanged. Keep a separate copy when moving a project to this preview.

## End-to-end iSyntax check

The input was the public [OpenPhi Philips iSyntax example on Zenodo](https://zenodo.org/records/5037046). The slide measured 37,382 × 73,222 pixels at 0.25 µm per pixel and had eight pyramid levels. It is not included in the release.

1. Four fields ran through image quality assessment, Otsu segmentation, thresholding and spatial measurement. The run produced 16 results. The morphology view measured 739 mask components.
2. The walkthrough supplied foreground and background points, then trained a small binary network locally on 32,768 pixels sampled from one field. It exported and reopened the model package.
3. Inference covered another 1,000 × 800 pixel field on the **same slide** in 56 tiles. The CPU and CUDA runs both counted 634,313 background and 165,687 selected pixels. Matching totals do not establish pixel-by-pixel identity. The walkthrough also exercised the CPU-only portable build.

These results demonstrate that the example can be read, analysed and reopened. For an evaluation, reserve independent cases before training and compare the predictions with independent reviewed annotations. The mask training tool does not reserve those cases automatically.

## Windows setup checks

The per-user installer compiled for x64. A separate test variant redirected all program and shortcut paths to temporary folders and omitted uninstall registration. Two installation and removal cycles passed. All 4,092 installed files matched their individual SHA-256 digests in the extracted portable archive. The test rejected an occupied destination and an attempted directory override. It preserved an existing shortcut and an unrelated file. The optional desktop shortcut was created only when requested. The production installer was not run on the workstation.

## Distribution and limits

- The Windows ZIP and per-user setup contain the CPU runtime. The separate workstation launcher uses this development computer’s existing CUDA environment. CPU is the default in both. The workstation launcher depends on the local folder layout.
- The example exercises selected fields. Larger runs have explicit tile limits and saved overlays may be sampled. Check [model details](Models.md) before comparing measurements at different resolutions.
- The source includes the unchanged 5.2.1 application alongside the new desktop modules. [Feature coverage](Feature-map.md) lists workflows that still require the earlier application.
- The macOS packaging source passed a staging and metadata check on Windows. There is no tested Mac application or signed Mac installer in this release.
- The Windows executables are unsigned. The checksums supplied beside the archives can detect transfer errors.
