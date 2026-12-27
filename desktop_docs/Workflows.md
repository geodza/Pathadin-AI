# Reusable research workflows

**Analysis → Workflows** runs two to eight steps on a common set of fields. First save individual protocols in Analysis to set thresholds, radius, colour classes, model and other parameters. Workflows also offers presets. A workflow copies each step’s settings, so later changes to the protocol library leave it intact.

## Example with two populations

1. Draw several fields. Use the same compartment definition for each. Check both pixel spacings before using physical units.
2. In Analysis save two detection protocols. For example, choose two colour thresholds or two local detectors. Give each a descriptive name. Use one model per step.
3. In **Workflows**, enter a name, choose a scope and add both protocols. For a new quality screen, include **Slide quality** before them. The quality screen records cues. It never silently removes tissue.
4. Choose **Spatial analysis** from the list on the left. For **Point layer** choose the first detection step. For **Reference layer** choose the second. **Same population** compares distinct detections within a single layer. Choose **Add step**. The source column refers to the displayed step numbers. Reordering steps updates these links.
5. Check the preview and field count. Choose **Save** for reuse within the workspace or **Export** for a JSON recipe. **Run analysis** sends the workflow to Activity. A report is available after successful fields finish.

Spatial steps consume fresh point coordinates from earlier steps in this run. They accept threshold, automatic segmentation, supported detector or stain-count outputs. Pixel segmenters and field classifiers do not produce point layers. For manual reference points, use the separate **Analysis → Manual points** or **Spatial analysis** protocol. Review dense fields and controls before drawing conclusions.

## What gets saved

Each output records the region, step settings, workflow revision and step number. Spatial outputs also store the source result IDs. Results keeps different workflow revisions separate. Activity lists each output individually. The progress bar counts fields and the report counts step outputs.

A field enters history only when all its steps succeed. A failed or interrupted field can be run again through **Retry unfinished**, preserving completed fields. Stop requests take effect between steps or at supported tile boundaries. The maximum is 512 field–step combinations. The preview lists the first 120 fields and reports the total. Keep the workspace under 128 MiB.

A JSON workflow is a data file. Weights and images are separate. Install the same trusted local models on the destination computer. Imported study and compartment scopes may need to be reselected for another workspace. Verify the selected fields before running.

![Four linked steps and four fields](Workflow.png)
