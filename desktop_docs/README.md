# Pathadin AI · Offline research workspace

**Windows x64 desktop preview 0.5.1**  ·  Research use only

Pathadin starts in English regardless of the system language. Use the globe in the header to change languages for the current session.

Extract the complete archive. Double-click **Pathadin Workspace.exe** and keep the adjacent `app` and `runtime` folders in place. The application is unsigned. It runs locally without a browser, web server, login, API key, Python installation or internet connection. The private Windows build includes [TestisAI Pyramid 9](Ready-models.md) for non-commercial research. The public source archive excludes weights. No slides are included.

[Coverage and limitations](Coverage.md)  ·  [Model formats](Models.md)  ·  [Migration from the full application](Feature-map.md)

## What to try first

1. Select a rectangle on a calibrated slide in **Workspace** and click **Guided mask**. Add foreground and background points. Correct the outline with the brush and save it.
2. Choose **Models → Training → Train from masks**. Tick the reviewed fields you intend to use, set the class names and pixel size, then train a binary ONNX segmenter. Keep independent cases for evaluation. See the [training guide](Pixel-training.md).
3. Use **Analysis → Local models** to run the new model on a different rectangle. Open its result in Activity. Choose a class to display and adjust overlay strength. The uncertainty checkbox switches to a separate ambiguity view.
4. Open **Tools** using the four squares in the header. Compare masks, inspect individual objects or prepare a figure. The original prediction remains in Activity after you save a correction.

![A locally trained model applied to a different region in the same example slide](Prediction.png)

| Where | What you can do |
|---|---|
| [Tools → Cell gallery](Cell-gallery.md) | Sort point detections by score, inspect real crops, correct labels and save review versions. |
| [Tools → Tubule outlines](Tubules.md) | Review experimental V9 field maps and trace structures manually. |
| [Tools → Cells by structure](Compartments.md) | Count named populations in saved outlines and export per-cell and per-structure CSV files. |
| [Layers and navigation](Layers.md) | Compare overlays, bookmark views with Ctrl+D and find anything in the workspace with Ctrl+K. |
| [Library → Metadata](Metadata.md) | Create numeric, text or choice variables, check missing values and preview CSV edits. |
| [Workspace → Guided mask](Masks.md) | Mark foreground and background, refine with a brush, compare masks and open disagreement areas. |
| [Analysis → Workflows](Workflows.md) | Combine up to eight protocols. Supply earlier detections directly to a spatial measurement. |
| [Models → Review queue](Review.md) | Label fields, separate test cases, rank disagreements, train a colour classifier and export labelled images. |
| [Models → Import model](Models.md) | Import local ONNX recipes or carry a registered model between machines in a checked package. |
| [Tools → Morphology](Morphology.md) | Inspect component measurements on tissue and search other regions for similar shapes. |
| [Tools → Figure](Figures.md) | Assemble one to four fields with scale bars, captions and optional overlays. |
| [Save and recovery](Guard.md) | Resolve conflicting edits and keep a separate copy of the workspace. |

Use **Save as…** with a new name before editing an earlier preview workspace. Keep that earlier file for its original application. Use 0.5 or newer for workspaces with saved layers, bookmarks, gallery reviews, tubule outlines or structure reports. Full-resolution counting protocols and workflows that use them require 0.5.1 or later.

![A real iSyntax slide open in the native Windows viewer](Workspace.png)

## Start with one question

1. **Library** opens local slides and folders. Optional case names group related sections. Add notes if needed. The slide menu in **Workspace** also lets you review calibration. Keep MRXS companions together. Supported formats include iSyntax, OpenSlide-compatible slides, JPEG and 16-bit PNG.
2. **Workspace** keeps each slide’s position, zoom and layers. Draw a rectangle or use the pencil to create a polygon, freehand contour or excluded area. Use a class name to group regions into compartments. Manual observations accept labels, values, units and point counts. Enter 0 explicitly when zero is the observed count.
3. **Analysis** lets you name a target and define a protocol. Choose a method, input channel, class limits, measurements and scope. Check which regions are listed on the right. Run the protocol or save it in the workspace. Use **Import** and **Export** for reusable JSON recipes. The `Protocols` folder contains examples you can modify.
4. **Activity** retains each result and its source. Stop a batch or retry unfinished fields. Double-click a row to return to the recorded field. Use the overlay checkbox to examine the original image, review points or correct a supported mask. Corrections create linked observations. Export result JSON for the complete record, CSV for summaries or a PDF for review.
5. **Results** compares compatible values across fields. A chart point or table entry returns to the underlying slide. Select a saved study draft to limit the cohort. The speech bubble in the header opens the local evidence assistant. Select the records it may use, then choose a calculation. No external model receives the data.

![A no-code protocol with editable classes and a two-field run](Analysis.png)

## Three example workflows

### Measure a user-defined population

Open a field, select **Manual observation**, name a feature and mark points. Do this for a second population in the same region. In **Analysis → Spatial analysis**, choose the two point layers. Verify the radius units. Save the result to inspect nearest-neighbour distances, point density and hotspots. Choosing the same population excludes the point itself from nearest-neighbour distances.

### Compare sections and models

Use the paired-panels icon in the viewer or **Library → Compare slides**. Linked views keep relative positions until aligned. For the first pair, use two corresponding landmark pairs and a separate third pair to check the fit. Inspect the blend before confirming transfer. Alignment is a similarity transform. Local distortion still needs visual review.

Use **Models** to attach trusted weights or train a local colour classifier. In **Analysis → Local models**, select several entries and the same fields. The queue keeps each result separate. Use **Results** to compare locations and classes. Inspect scores and detection settings before interpreting disagreement. The [model guide](Models.md) explains the formats and limits.

### Collect separate readings offline

Use **Add to study** to collect fields and define a question. **Export reader set** writes an independent package with shuffled opaque IDs, the question and cropped tissue images. Save the coordinator workspace when prompted. Keep it private. Read the question and inspect crops for identifiers before sharing any package. The package is unencrypted.

A reader can start an empty workspace, go to **Studies → Open reader set**, enter a distinct code and save responses. The coordinator imports each response file into the matching study. Each reader becomes a separate measurement source in Results. Use separate reader accounts or computers for confidential work. This mechanism provides masked presentation and consistency checks. It does not authenticate readers or restrict access to the coordinator’s computer.

## Measurement limits

- Geometry uses level-zero coordinates. Uncalibrated images use pixels. For calibrated data, verify both spacing axes. The radius is in µm for calibrated fields or pixels otherwise. Avoid mixing scales in a batch.
- [Object counting](Object-counting.md) uses original pixels for automatic segmentation and colour thresholds. Set the minimum area in µm² or original px². A target name labels the output. Colour classes use increasing upper bounds on mean channel intensity. Recheck earlier counts marked with a sampling warning.
- [QuPath import](QuPath-import.md) reports any polygons that fail geometry checks. Review the list before accepting the rest. [Morphology](Morphology.md) estimates perimeter and circularity on the stored mask grid.
- The spatial grid has 12 × 12 bins. Radius groups connect points through successive links within the chosen radius. Distance to a polygon boundary is approximate. An excluded hole also forms a boundary. The heatmap shows relative counts per grid bin, without area correction.
- **Slide quality** highlights low detail, unusual colour, dense areas, empty space and bright voids in a sampled image. Inspect flags at native resolution. No tissue is automatically discarded. These are exploratory cues, without validated artifact identification.
- **Stain count** is a generic nuclear DAB estimate for suitable preparations. Limit each region to 4,194,304 pixels and 4,096 pixels on either axis. Review the selected compartment and individual detections.
- Brush corrections operate on a stored mask grid up to 1,024 pixels on the longest side. A reviewed mask fraction uses the valid pixels of that grid. Retain the original result for comparison.
- A batch accepts up to 512 field/model or field/step combinations. Analysis supports 4,096 tiles per classifier or segmenter field. The quick region preview accepts 16. A workspace is limited to 128 MiB. Full-resolution region PNG export supports 16,777,216 pixels, maximum 8,192 per side.
- Reader sets accept 64 fields and a 64 MiB image package. Reader images are at most 1,024 pixels on the longest side. They are separate from the legacy protocol and adjudication engines.

## Local files and privacy

Use **Save** for a durable `.pathadin.json` file. A dot indicates unsaved changes. Your workspace contains absolute paths, case labels, metadata, observations and results. Source slides stay in place. Pathadin checks file size and modification time, frame, dimensions and scale before reuse. These checks do not prove file identity. Avoid moving or changing source images.

The lock in the header opens **Offline settings**. Recovery copies are enabled by default for unsaved changes. They use the local profile folder under `%LOCALAPPDATA%\Pathadin Workspace\recovery`. A successful save, discard or normal close clears the current session’s copy. After interruption, use **Recover workspace** and save the recovered content separately. Check and remove any retained crash copies according to your data policy. Attached model copies use the adjacent `models` folder. Hiding an entry preserves its files.

The native application disables cloud integrations, ignores provider keys and rejects common Python network operations and remote share paths. The policy does not install a firewall. Native libraries, mounted volumes, synchronised folders and other applications remain subject to the computer’s own controls. Use approved local storage, trusted model files and an isolated workstation when enforced network isolation is required.

## Desktop controls

| Shortcut | Action |
|---|---|
| Ctrl+O / Ctrl+Shift+O | Open slides / open a workspace |
| Ctrl+S / Ctrl+Shift+S | Save / save a copy |
| Ctrl+Shift+A / Ctrl+Shift+C | Annotate / compare |
| Ctrl+Shift+R / Ctrl+Shift+G | Review queue / guided mask |
| Ctrl+Shift+M / Ctrl+Shift+F | Morphology / figure |
| Ctrl+0 | Fit slide |
| F9 | Unlock panels for dragging and detaching. Press again to reset. |
| F10 / F11 | Hide panels / full screen |
| Ctrl+1 through Ctrl+7 | Workspace, Studies, Activity, Analysis, Models, Results, Library |

Choose English, Estonian, Russian, Georgian, German, French, Spanish or Italian from the globe menu. Some technical explanations and system dialogs remain English. Check **Offline settings → System resources** for local monitoring. GPU information requires a supported driver utility. Model inference in this Windows package uses the CPU.

This preview preserves existing installations. The separate source archive includes the original 5.2.1 application, native modules, local checks and Mac build instructions. The Mac path requires a compatible Mac and local Python environment. No macOS binary is included.

*Screenshots use the public [OpenPhi example slide](https://zenodo.org/records/5037046). The measurements illustrate the software workflow. Pathadin has not been clinically validated.*
