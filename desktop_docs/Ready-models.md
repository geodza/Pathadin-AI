# TestisAI Pyramid 9 in Pathadin Workspace 0.5.1

**Models → Ready models** opens the local catalogue. Use **My models** to manage imported or trained models. The private Windows build includes the original Pyramid 9 + V2 detector for H&E testis tissue. It runs offline on CPU. The workstation launcher also offers CUDA when supported.

![The Ready models tab in English](Ready-models.png)

## First field

1. Open a slide and check the physical pixel size in **Workspace**. Keep the actual scanner calibration on both axes. Pathadin resamples to the model’s input scale. Do not overwrite the slide calibration with the network resolution.
2. Select **Models → Ready models → TestisAI Pyramid 9 → Select model**. This registers a verified local copy and returns to the workspace. Model selection alone does not run inference.
3. Pan to the area of interest. **Select centre field** makes a region up to 204.8 × 204.8 µm at the centre of the current view. At the edge the rectangle shifts inside the slide. It is smaller when the image is smaller. You can also draw a region yourself.
4. Choose **Run on region**. If a calibrated region is already selected, this action is available directly on the model card. The quick preview allows at most 16 input tiles. For larger regions use **Analysis → Local models**.
5. The results panel shows the five class counts. Select a class to isolate its points or choose **All classes**. The selector only changes the display. **Review points** opens manual corrections and per-cell CSV or GeoJSON export. The PDF report and results CSV contain counts for all five classes.

## How the count is obtained

The original network receives 1280 × 1280 RGB pixels at 0.16 µm/px. Pathadin decodes the first ONNX output as detections. For one complete rectangular field you can request the second output in [Tubule outlines](Tubules.md). These experimental maps require manual review. Adjacent structures can merge.

Use the [cell gallery](Cell-gallery.md) to review detected points in score order. Return to the original V9 result to propose outlines. After saving the regions, open the desired version of the point result and choose [Cells by structure](Compartments.md) for a measurement. Compare the original and corrected versions in [Layer manager](Layers.md).

The V9 profile retains detections with a score of at least **0.36** in the five primary classes. The original model uses seven output labels. The two auxiliary labels are excluded from the reported count. Region boundaries, exclusions and duplicate suppression apply before counting. **Details → detection_filter** records the number of candidates, the threshold, the number below threshold and the excluded auxiliary counts. Older results without this filter keep their original values.

| Overlay | Cell class | Raw label in exports |
|---|---|---|
| Blue | Spermatogonia | Spermatogonia |
| Red | Primary spermatocytes | Primary spermatocyte |
| Green | Spermatids | Spermatide |
| Amber | Spermatozoa | Spermatozoa |
| Purple | Sertoli cells | Sertoli cell |

## Local files and licence

The public source does not include model weights or slides. In a source build, use **Choose V9 files** to select the original TestisAI_Pyramid_9_Pathadin.zip, TestisAI_V9_Start.zip, or recipe.json alongside model.onnx, NOTICE.txt and LICENSE-Lunit.txt. The importer takes only these four files and checks the model digest, recipe identity and notices. No scripts or images from the package are installed. The ready model retains its original identity when it is hidden and restored.

Use is limited to non-commercial research under the supplied Lunit licence and notice. Open **Licence** on the model card for the original texts. The model is experimental. Review individual predictions before using counts for research. The example field is a check on reproducibility and does not establish accuracy on new patients.
