# Guided tubule outlines in Pathadin Workspace

This experimental, offline review tool uses the second output of TestisAI Pyramid 9 + V2. It creates candidate polygons for non-commercial research. Every candidate needs visual review. A connected area can contain several tubules, isolated tissue or only part of a structure. The tool assigns no diagnosis, grade or score.

## Review a field

1. Open a calibrated H&E slide and check the pixel size on both axes. Activate TestisAI Pyramid 9 in **Models**. Keep the verified model in your local library.
2. Pan to your field, click **Select centre field**, then **Run on region**. The result must cover one complete rectangular field of 204.8 × 204.8 µm, rounded to the source pixel grid. The model input is 1280 × 1280 pixels at 0.16 µm/px. Larger regions, cropped fields and polygons are ineligible.
3. With the V9 result selected, click **Tubule outlines** or press **Ctrl+Shift+T**. Pathadin checks the original slide and region and runs the same verified model locally on this field. It uses the device currently selected for the model.
4. Choose **Outer area**, **Inner area** or **Wall**. The first two show the native model maps. Wall shows the positive part of outer minus inner. Greater colour opacity indicates a higher map value. Use **Map opacity** to compare the overlay with the slide. Set it to zero to inspect the tissue without the heatmap.
5. Adjust **Map threshold** to regenerate outlines. The initial value of 0.50 is an exploratory setting independent of the V9 cell detection threshold of 0.36. Changing the map or threshold clears checked drafts. Changing opacity keeps them.
6. Click inside an outline or check its entry. Double-click an entry to zoom to it. The list shows area in µm² after subtracting holes. Edge-touching outlines are marked **Partial** in the list and drawn in amber. Review them carefully before accepting the additional confirmation.
7. Click **Save selected** to add the checked polygons to your workspace. Identical stored contours are skipped. **Cancel** discards the drafts. Save the workspace to keep accepted regions.

## Correct or replace a draft

Choose **Trace manually** for fused areas or uncertain boundaries. The standard annotation editor opens with the current map and opacity. Trace a polygon or draw freehand, close it and exclude holes as needed. A manual drawing is saved as a regular annotation with its own geometry. Unaccepted drafts are discarded.

For a saved model outline, select its region and use **Annotations** → **Edit selected**. A correction creates a revision and retains the original geometry. The accepted outline records its field, source result, model identity, device, map, threshold in percent, number of grid samples, edge flag and geometry checksum. A workspace can reopen accepted polygons without loading model weights.

## Interpreting the contours

The native maps contain 160 × 160 samples, nominally 1.28 µm apart. Pathadin maps their positions back to full-resolution slide pixels, accounting for separate X and Y calibrations and padding. Boundaries are interpolated between thresholded samples and rounded to the source grid. Inspect boundaries before taking measurements.

Only four-connected areas with at least 24 qualifying samples are considered. At most the 64 largest such areas are traced. **Withheld** includes excess candidates, fully positive fields without an internal boundary and outlines that cannot preserve valid polygon or hole geometry. A blank list can reflect these limits or low model response. It does not establish that the field lacks tubules.
