# Morphology · Explore saved masks

![A highlighted component and its measurements](Morphology.png)

Open **Morphology** and choose one or more masks. To compare fields, use **Select masks** to include more than one region. You can measure a threshold or automatic segmentation, a specific model class, or a separately saved brush correction. Select only the layers relevant to the question. Measuring an original and its correction together gives two sets of objects.

**Select a row** to centre its object and see the highlight on the slide. Choose **Fit** to see the region. Click a foreground object to select its row. Click a column heading to sort. The eye button hides the overlay for inspection. **Open region** returns to the saved result in the main viewer. If a slide is missing or changed, its stored mask measurements remain available without a tissue preview.

## How to interpret an object

One object is a set of foreground mask pixels connected through shared sides. Corner contact alone leaves two objects separate. The program respects the region polygon and its holes. On a class mask, only the selected class contributes. Corrections have their own result ID and retain a link to their source. A density map is eligible only when its separate object mask was saved. Quality maps, point layers and table-only results without a mask do not define foreground.

Measurement uses the **saved mask grid**. This can be coarser than the input slide or model output. In this build saved overlays have a maximum side of 1,024 pixels. Resampling can join nearby objects, remove small features or change boundaries. A connected component can contain several cells or part of one. Check the original image, particularly before comparing results across scales.

| Measurement | Definition |
|---|---|
| Position | The centroid averages the centres of included mask pixels. Centroids and bounding boxes use full-resolution slide pixels, with the origin at top left. A centroid may fall outside a concave object. |
| Scale | Each grid step spans the region width or height divided by the corresponding grid dimension. If both slide spacings are available, each axis is scaled independently to µm. Otherwise lengths use full-resolution pixels. |
| Area | Number of included grid cells multiplied by one cell’s area. |
| Crofton perimeter | Estimated boundary length from horizontal, vertical and both diagonal lines through the grid. The estimate includes hole boundaries and any boundary along the edge of the mask or region. |
| Equivalent diameter | Diameter of a circle with the same area, √(4A/π). |
| Major and minor axes | Four times the square roots of the larger and smaller covariance eigenvalues. The moments include the rectangular area inside each grid cell. These axes describe an equivalent ellipse. |
| Eccentricity | √(1 − minor² / major²). Zero means equal axis lengths. |
| Extent and circularity | Extent is area divided by bounding-box area. Circularity is 4πA/P² using area A and the Crofton perimeter P. |
| Touches edge | At least one exposed side meets the grid edge or excluded tissue. **Exclude edge objects** removes these potentially clipped objects from the displayed set and CSV. |

### Reading the perimeter and circularity

The four-direction Crofton method reduces the bias from counting every step along a diagonal edge. Each uninterrupted run through an object represents two boundary crossings. Pathadin weights runs by the perpendicular distance between adjacent lines and the angular interval each direction represents. Both weights use the actual grid spacing on each axis. With square pixels the four angles have equal weight.

The estimate still depends on resolution and orientation. For example, on a square grid a disk with an 80-pixel radius measures about 0.99 in circularity. Large squares aligned with the grid or rotated by 45° measure about 0.88, compared with π/4 (about 0.79) for a continuous square.

**Circularity can exceed 1**, especially for objects only a few pixels across. Pathadin shows the ratio without clipping it to 1. Treat values above 1 as a sampling effect and check the mask before interpreting small objects.

**Comparing exports** · The CSV keeps the `grid_perimeter` column and identifies the new method with `perimeter_method` set to `crofton_4`. Earlier exports counted exposed grid sides. Reopening a saved mask recalculates perimeter, circularity and similarity distances without changing the saved result or earlier CSV files. Re-export all masks with the same method before pooling results or applying thresholds.

## Finding similar objects

Select an object, then **Find similar**. The first matching row has the smallest distance. Search considers selected masks in other regions with the same calibration status. This can include different slides, different classes and overlapping regions, so check the source labels. **All objects** returns to the complete filtered table.

The score is Euclidean distance using eccentricity, extent and circularity. With physical calibration, a fourth term is the base-2 logarithm of the diameter ratio. Doubling physical diameter alone adds one unit of distance. Uncalibrated comparisons use shape alone. A zero distance means that these descriptors coincide. The score ignores colour, texture, class labels and diagnosis.

**CSV** exports the current rows, including source IDs, class, mask dimensions, per-axis spacing, units, object coordinates and boundary flags. Similarity exports also identify the query result, class index, object number and distance. Keep the matching workspace to resolve IDs. Rows can contain identifying slide and region names. Store the file privately.

Processing stays local. The explorer accepts up to 100,000 components per selection and leaves the original masks unchanged. For larger sets, analyse smaller groups and keep the chosen scale consistent. Research use only.
