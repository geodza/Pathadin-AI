# Cell gallery

Select a result with point detections and open **Cell gallery** with **Ctrl+Shift+E**. The gallery works offline with [TestisAI Pyramid 9](Ready-models.md), other point detectors, manual counts and saved gallery reviews. Use **Review points** on the slide to add missing objects.

## Review a field

1. Start with **Pending** and **Lowest score first**. Model scores come from the original run. Low scores can help prioritize inspection, but cannot establish whether a detection is correct. The gallery includes only the points saved in that result. For results without detector scores, use **Source order**.
2. Inspect up to 12 crops per page. The coloured crosshair marks the target. **2×** shows a wider field. Select one tile and choose **Show on slide** to return to the same location in Workspace. If you have edits, you can save them before leaving.
3. Click one or more tiles or choose **Select page**. **Confirm** accepts the current labels. A class button immediately relabels the selection. **Other class** accepts a custom name. **Exclude** removes the selection from the count. To restore a point, filter by **Excluded** and confirm or relabel it.
4. **Undo last** reverses one action, including a batch. Filters use the current label and review state. Changing the page, context or filters clears the selection. The sidebar compares original and current counts over the entire result. Current counts include pending points.
5. Choose **Save new result** to record a review, even if some points are pending. Save the workspace to keep it on disk. Reopen that review from Activity to continue. Reopening the original starts an independent review. Each revision links to the original and the preceding result. Earlier results stay intact.

## Image context

Each crop comes from the source slide. With both pixel sizes available, the default field is approximately 24 × 24 µm, limited to 24–1,024 level-zero pixels per axis. Otherwise the gallery uses a 112 × 112 pixel field. The wider view doubles the field within these limits. White padding marks space beyond the slide. A crop can show tissue outside the analysis region for context.

## Export the current decisions

Exports cover the entire result, independent of filters. Use a new local filename. The tile number starts at 1 and the exported source index starts at 0. Two points at the same location remain distinct.

| Format | Contents |
| --- | --- |
| CSV | Every source point, including exclusions, with its decision, original and current class, coordinates and available detector score. |
| GeoJSON | Retained points in slide level-zero coordinates, with classification and review status. |
| ZIP | A training crop, retained points in CSV and GeoJSON, provenance and a full decisions.csv log. Polygon exteriors and holes are masked in the crop. |

The training ZIP requires all points to be reviewed and at least one retained. Its region must fit within 8,192 pixels per side and 16,777,216 pixels total. Check for missed objects before training. The export contains unencrypted images and labels. Keep identifying information local and follow the source model licence.
