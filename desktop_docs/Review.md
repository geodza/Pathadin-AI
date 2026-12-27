# Review, train and evaluate locally

Use **Models → Review queue** to teach a field classifier. For a pixel-level task see [Train from masks](Pixel-training.md). A classifier assigns one category to a whole rectangular region. A segmenter labels individual model pixels.

## Make a label set

1. In Library assign the same case ID to related slides. In Workspace draw rectangular fields. Avoid duplicates and overlapping fields. Check the source material before defining the split.
2. Choose **New label set**. Enter a name and 2–32 classes, one per line. Reserve complete test cases before collecting reference labels. Leave the reserve list empty only for training or exploratory review.
3. Select a row, examine the field and choose its reference class. **Save and next** adds a timestamped observation. A later correction links to the previous label. Unlabelled fields remain first. Save the workspace to keep edits on disk.
4. When at least one training field represents every class, choose **Train and rank**. Pathadin fits a local colour-centroid classifier and applies it to the remaining unlabelled training fields. Repeat after adding labels. The model stays available in Models. Training uses 2–256 distinct labelled rectangles. Each run can rank up to 512 unlabelled fields.

The queue accepts compatible saved classification results with the same set of class names. Choose A and optionally B. A disagreement (≠) comes first, then a smaller gap between the two highest scores from A. Fields without a score from A follow. These gaps are useful for choosing where to inspect. They are model-dependent and do not estimate the probability of an error. For the colour classifier, scores are 1 / (1 + distance) from a class centre.

**Show predictions** is off initially. For training fields it reveals predicted labels and records the result IDs shown during this queue session when you save a new label. Rankings can still influence review. The queue is a working aid. Use separate offline reader sets for independent readings.

![Review queue on the public example slide](Review.png)

## Evaluate on reserved cases

**Evaluate** fits a fresh RGB classifier from current training labels and runs it against labelled test fields. The queue suppresses scores and suggestions on reserved fields. When cases are reserved, unnamed slides must receive a case ID before use. Changed case assignments can block review until the original case ID is restored. The split applies within that label set only. Other tools, including segmentation training, require independent manual selection. Repeated evaluation on the same test cases can bias conclusions.

**History** shows evaluation runs. Inspect class support, predicted counts, precision, recall and F1. The accuracy denominator is the number of labelled test fields. A dash denotes an undefined ratio. Several fields from one case are related observations. The JSON export includes reference and model result IDs, the confusion matrix and field-level predictions. Double-click a test row to open its saved result.

## Export field data

The ZIP action exports **all labelled fields in this set**, including reserved test fields. The package contains unencrypted RGB PNG crops with opaque filenames and a dataset.json manifest with labels, optional pixel spacing, group IDs, split and image checksums. Reserve by case when possible. Without a case, a slide is its own group. Filenames and group IDs are new on each export. A class name or visible image can contain identifying information. Check before sharing and keep the split intact.

Use a new ZIP name. Export supports 512 rectangles, up to 16,777,216 pixels per field, 8,192 per side and 128 million pixels total.
