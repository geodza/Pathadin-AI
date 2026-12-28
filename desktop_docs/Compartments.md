# Cells by structure

Count saved point detections inside individual slide annotations. This local calculation uses the selected result and the outlines on its slide. It requires no additional inference. Use it for research and inspect the underlying detections and contours before interpreting the measurements.

## Run an analysis

1. Open a point result for a field containing several structures. To use manual corrections, open the saved review. For a TestisAI v9 primary result the available populations follow the detector's five cell classes.
2. Draw and save individual rectangles or polygons on that slide, or approve proposals in **Tubule outlines**. Keep the analysed field separate from the individual annotations.
3. Return to the point result and open **Cells by structure**. The list includes other annotations whose bounding boxes intersect the source field. It initially selects the **Tubule** group when present. Otherwise it selects all current outlines. Group selection skips superseded revisions in the list.
4. Choose a group or check the individual structures to include. **Use none** clears the selection. **Skip partial** removes currently selected partial structures. Changing the selection recalculates both cell assignments and density denominators. Each analysis supports 1–512 structures and up to 256 cell classes.
5. Select a row to inspect the contours and assigned centres. Choose a **Cell class** to highlight its centres and show its count and percentage. Click a heading to sort. Double-clicking a row closes the dialog and takes you to the corresponding location on the slide.
6. Choose **Save measurement** to add the analysis to the project. Open that saved result with **Cells by structure** to inspect and export the original outline snapshots after edits. To change the selection, reopen the source point result.

## Interpret the measurements

Each centre is tested in the slide's full-resolution coordinates. Rectangles include the upper and left edges and exclude the lower and right edges. Polygons follow the viewer's even-odd rule, including holes.

- **Assigned** centres fall in exactly one selected structure. Only these enter the structure counts.
- **Ambiguous** centres fall in multiple selected structures. Each counts once in this separate total.
- **Unassigned** centres fall in none of the selected structures.

These three totals sum to the number of source points. Nested outlines are subject to the same overlap rule. For example, selecting both a tubule and its inner contour makes centres inside both ambiguous. Select the outline group appropriate to the question.

| Measurement | Definition |
| --- | --- |
| Full area | Entire saved outline with holes removed |
| Equivalent diameter | Diameter of a circle with the full area, √(4 × area / π) |
| Coverage | Percentage of full area inside the analysed field, respecting holes in both shapes |
| Exclusive area | Covered area after removing portions shared with any other selected structure |
| Density | Assigned cells divided by exclusive area |
| Share | Selected class count divided by all assigned cells in that structure, displayed as a percentage |
| Partial | The analysed field clips the outline, or a proposed outline was flagged as cut off at its field edge |
| Overlap | Another selected outline occupies part of the covered area |

Area uses the product of the horizontal and vertical pixel sizes. Calibrated outputs use µm², µm and cells/mm². Without both calibration values, outputs use px², px and cells/px². A zero denominator produces a dash in the table and an empty CSV field. Check coverage before interpreting a zero count. Coverage measures geometric intersection only. It cannot verify tissue quality or detection completeness. A partial outline can show 100% coverage when its saved contour already ends at the original image boundary.

## Export and reproduce

**Structures CSV** writes one row per selected structure and class. It includes class count, fraction from 0 to 1, class density, and repeated structure totals and areas. To aggregate the totals, use one row per structure ID. Approved contours retain their originating result, model, channel and map threshold in percent when available.

**Cells CSV** writes one row per source point, including ambiguous and unassigned points. It records the zero-based point index, full-resolution coordinates, class, assignment and unique structure ID where applicable. Reviewed points also carry the previous result's index where available.

Both UTF-8 files include the slide, source result, region and analysis identifiers, available calibration and assignment rule. The cell class selector affects only the preview and displayed class columns. Exports retain all populations. Keep the project and source slide with the CSV files to retain the contour geometry and original result history.
