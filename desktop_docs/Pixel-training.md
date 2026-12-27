# Train a binary segmentation model from reviewed masks

Use **Train from masks** to teach Pathadin which pixels in a field belong to one foreground class. Training runs locally on the CPU. The model learns from colour and nearby texture. It has a small field of view and may fail when stain, illumination, focus or tissue preparation changes.

## Prepare and train

1. Open a slide with a known pixel size on both axes. If a raster has no calibration, enter a known calibration before creating its training regions.
2. Save a **Guided mask** or open a segmentation result, choose a class, correct it with the brush and save a new reviewed result. Check the entire valid field. Every unpainted valid pixel is a background label. Polygon exteriors and holes contribute no labels.
3. Reserve independent cases for testing. Select one saved review per training field. Use the same foreground definition in every field and avoid overlapping regions. Review the displayed overlays before training.
4. Enter a model name, a background label, a foreground label and the target pixel size in µm/px. Larger values cover a wider area per tile and can lose small structures. Avoid identifiers in names and labels since they travel with the model.
5. Choose **Train model**. Save the workspace to retain the training history. Use the model on a rectangular field in Workspace or Analysis. Compare its outputs with independent reviewed masks at the intended resolution before drawing research conclusions.

There is no automatic holdout or performance estimate. Nearby pixels are correlated. The training sample count does not measure how many independent cases the model has seen. Class balancing changes the effective prevalence, so output scores should be treated as relative model scores.

## Sampling and limits

- Select 1–64 saved binary reviews from the mask editor. Only observation records with engine `mask-review/1` are eligible. Multiple revisions of the same field and repeated source rectangles are rejected.
- Training checks the registered source, coordinate frame, calibration, region geometry, mask grid and recorded pixel counts. The source check uses the workspace file signature. It cannot detect all content changes that preserve the same file metadata.
- All slides use the same target of 0.01–25 µm/px. Each source axis is resampled independently with the inference tile reader. The training and inference grids use 128 × 128 tiles and white padding for partial tiles. Padding is excluded from labels and can influence context near the edge.
- Sampling pairs a mask cell with a model pixel only when their centres map to each other on both axes. This avoids counting a coarse review cell many times. A large spacing mismatch can remove small objects from the training set.
- Both classes need at least 32 distinct paired pixels across the selected fields. Each contributing field must fit in the class budget. The trainer selects equal numbers of both classes, up to 16,384 per class, with quotas shared across fields. Sampling uses a fixed seed and no replacement.
- Each field may span up to 4,096 tiles. Selected samples may occupy at most 2,048 tiles in total. Individual tile reads are limited to 16 million source pixels at the chosen pyramid level. Smaller regions can help when exceeding these limits.
- A fit that sees no feature variation or predicts only one class across its training pixels is rejected. Check class labels and add fields with varied appearances.

## Reproducibility and transfer

The network receives RGB values scaled to [0, 1] plus their 5 × 5 neighbourhood means. A 1 × 1 convolution maps six features to 12 hidden units, followed by ReLU and a second 1 × 1 convolution producing a foreground logit. The deterministic sampling and optimization seed is 27539. Adam runs 36 epochs with batches of up to 512, learning rate 0.018 and L2 weight penalty 0.001. Feature standardization is folded into the exported weights.

The local training record includes the selected review IDs, source signatures, mask hashes, per-field sample counts in background and foreground order, calibration, optimizer settings, library versions, sampled-data hash and final model hash. Repeat runs use sorted review IDs. Changes in image readers or numerical libraries can affect the fitted weights.

The registry validates and probes the self-contained ONNX graph on CPU. The standard model package includes the deployment recipe, weights and package information. It omits images, review IDs, workspace paths and training history. Share only models you are authorized to distribute and check the visible model and label names first.
