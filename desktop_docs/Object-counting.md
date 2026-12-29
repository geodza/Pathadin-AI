# Count objects at full resolution

In **Analysis**, choose **Automatic segmentation** or **Colour threshold**, then select a region. The count operates on the original slide pixels. It measures connected foreground objects. Verify that each object corresponds to the structure you intend to count.

## Choose a minimum area

1. Check both pixel spacings in **Workspace**. For a calibrated slide, the builder starts at **20 µm²**. This is an editable example. Choose a value appropriate to the experiment.
2. **µm²** keeps the physical minimum constant across calibrated slides. The preview shows the equivalent minimum number of original pixels, or a range for several slides. Pathadin divides the area by the product of the two pixel spacings and rounds up. For example, 20 µm² at 0.25 × 0.25 µm/px requires 320 pixels. The input supports three decimal places.
3. **Original px²** sets a whole number of level-zero pixels. This is the default for uncalibrated images and the portable JSON examples. At 0.25 × 0.25 µm/px, 20 px² covers 1.25 µm². When switching units, enter the intended value in the new unit.
4. Verify the preview and save a named protocol. Review the objects at native zoom before extending the protocol to a cohort.

For a physical cutoff, both spacings must be present. The diameter of a disk with the chosen minimum area must span at least three original pixels on the coarser axis. This technical check cannot establish whether a particular cell type is resolved. If it fails, verify the calibration and source resolution. A failed field prevents the batch from starting.

## How the count is calculated

- Automatic segmentation uses a single Otsu threshold from the whole field, then a one-pixel binary opening. The colour method includes values at the specified threshold. Class limits apply to the mean channel intensity of the complete object.
- The program reads tiles up to 1,024 pixels per side with neighbouring pixels for the opening. It joins objects across all tile borders before filtering by area. Pixels must share a side to connect. Each included pixel contributes once.
- A polygon includes pixels whose centres fall inside its outline and outside its holes. An object crossing the boundary contributes only its included portion. When the centroid falls outside the region, its marker is placed on the first included object pixel in row order.
- Density uses the geometric area of the selected region, excluding holes. Area fraction uses the foreground and valid pixel counts on the original grid.
- **Count**, **Density**, point locations and mean intensities use full resolution. The saved visual mask has at most 1,024 pixels on its longer side. Brush review and [morphology](Morphology.md) operate on this mask and may resolve fewer objects. Inspect fine features in smaller fields.
- Each field allows up to 4,096 tiles, 500,000 retained fragments before joining and 50,000 final objects. Crossing a limit returns an error. Large fields take longer, especially with automatic segmentation, which reads the field twice. Avoid adding counts from independently cropped fields when objects straddle the cuts.

## Recheck earlier results

In earlier versions a large field could be reduced to the protocol's sample edge, typically 1,536 pixels. The same object then occupied fewer pixels and could disappear from the count. The risk depends on field size, calibration and object shape. It can affect nonzero counts and fields smaller than 2 mm.

Check **Activity**, the result inspector or the **Sampling warning** row in the results CSV. Saved counts are preserved. Statistics keep reduced-grid counts in a separate series. Prioritise flagged fields before comparing densities or using their points for spatial analysis.

Open the original field. Load the old protocol, select **µm²** or **Original px²**, set the minimum area and save a new protocol. Replace affected steps in saved workflows and rerun dependent analyses. Old protocols still run on fields that fit their original sample edge. A larger field requires an explicit choice of area units. The software cannot infer the physical cutoff intended by an older sample-pixel setting.
