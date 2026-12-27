# Guided masks and comparison

## Draw and correct

Select a region in Workspace. Choose **Guided mask**. Click inside the foreground with the left button and add a background example with the right button or the background control. Add a positive point in each disconnected object you want to retain. The estimate uses colour, proximity and connectivity. Changing the points recalculates the estimate. Paint and erase to correct errors. Review boundaries, holes and missed tissue.

**Save new result** records a separate binary layer. Reopening the guided result restores the prompts and brush overrides. **Edit mask** also accepts a selected model class, a threshold mask or automatic segmentation. The original prediction remains in Activity. Record the foreground name consistently if you intend to [train a segmenter](Pixel-training.md).

The grid has at most 1,024 samples on the longest side. Large fields can merge or lose small structures. Zooming magnifies that grid. Choose a smaller source field for finer corrections. The mask editor's PNG represents binary foreground and contains provenance. It can contain identifiers.

![Editing an example mask with foreground and background points](Guided.png)

## Compare two results

Open the four-square **Tools → Mask comparison**. Choose a region and two saved masks or model classes for that exact field. Use the opacity slider to check tissue underneath the comparison. **Differences** hides the common foreground. Teal shows agreement on foreground, orange shows A alone and violet shows B alone.

The table lists the largest 100 connected areas of disagreement. Select a row to centre it in the viewer. X and Y are the upper-left coordinates of its bounding box at level zero. Area uses both pixel spacings when available. Choose **A** or **B** to open an original result, **CSV** for the measurements or **Save** to add the comparison to Activity.

- Dice is twice the common foreground divided by the sum of the two foreground sizes.
- IoU divides the common foreground by its union. Both scores are undefined when both masks are empty.
- Disagreement divides the differing samples by all common valid samples. It includes valid background in the denominator.
- The comparison uses the smaller grid dimension on each axis with nearest-neighbour sampling and the intersection of valid samples. Two masks with different resolution can give different overlap after resampling. Use matching grids where practical.

A score measures spatial agreement. It cannot establish the correctness of either input. For cross-field shape measurements see [Morphology](Morphology.md).

![Comparing two methods on the same field](Comparison.png)
