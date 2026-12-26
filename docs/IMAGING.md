# H&E slide preparation and image audit

Use **Cases & preview** to check what each model will receive. Preparation is local. It can take substantial time and disk space on a large whole-slide image (WSI). Keep the original slide, mask revisions and prepared files together in restricted storage.

## Review a slide before a run

1. Confirm the scanner spacing in micrometres per pixel (µm/px) on **both** axes. Missing or conflicting values block preparation. Reopen the slide with verified manual values if needed and document their source in the study. A change to a registered slide or its calibration may require registering the study again.
2. Open **Review mask** or **Edit mask** in the slide viewer. Check small, pale and disconnected tissue fragments at higher magnification. Correct exclusions and artefacts, then save the reviewed mask.
3. Return to the study and select **Refresh masks**, then **Prepare** for one case. **Preflight all locally** prepares the selected cases and reuses successful preparations. After changing a mask, use **New revision** on that case to apply it. Refreshing alone leaves the previous image plan intact.
4. Use **Inspect** to switch between the prepared views. Toggle the reviewed mask and individual grids. Check the mask revision, uncovered mask pixels, extra context fields and skipped positions. Rectangles show the valid field extents. Amber marks the selection and green marks linked fields. They do not delineate lesions.
5. Check the batch order, map, field IDs, dimensions, spacing and **Request sizes and checksums**. Choose **Open exact PNG** and **Actual pixels** to inspect a file at its stored resolution. Open the map separately from the request list. Check the pixels for labels or other identifying information before authorising external processing.

## What coverage means

The mask generator uses a colour and darkness threshold on a slide overview with a maximum edge of 4,096 pixels. It expands the candidate area by three overview pixels before manual correction. The algorithm identifier is `overview-color-v1-margin3`. Each save records a revision, parent when applicable, review state, dimensions, selected fraction and PNG SHA-256. A preparation stores a copy as `tissue-mask.png` and records its revision and digest in `manifest.json`.

A mask pixel spans `slide_width / mask_width` by `slide_height / mask_height` level-zero pixels. Multiply each by its corresponding scanner spacing for the physical footprint. The planner projects the source rectangle onto this mask, rounding lower bounds down and upper bounds up. A single positive pixel suffices for inclusion. For each grid it checks the union of included rectangles against the mask. An empty, unreviewed, mismatched or incompletely covered mask stops preparation.

**Zero uncovered mask pixels establishes coverage of the reviewed mask.** Pale tissue, tiny fragments and glass boundaries can be misrepresented at overview resolution. Adjacent fragments can merge. Inspect the WSI and correct the mask before relying on its coverage.

After a reading, open **Inspect coverage and image batches**. Planned fields come from the frozen view. Sent fields have a returned model text. Acknowledged fields have a valid batch answer listing each required ID once. Delivery may be uncertain after a timeout. The saved record separates attempted and unconfirmed delivery. Returned IDs cannot establish visual attention.

## Geometry and linkage

The [Endometrium H&E profile](../pathadinai/profiles/endometrium.yaml) uses 10% overlap along each axis and white padding.

| View | Fields | Slide map |
| --- | --- | --- |
| Detail only | All eligible 2,048 × 2,048 native-pixel fields | None |
| Architecture only | 2,000 × 2,000 µm at 1 µm/px, yielding 2,000 × 2,000 output pixels | First in each batch |
| Combined | The same PNGs from both grids, with explicit detail-to-architecture links | First in each batch |

A native field spans 512 µm at 0.25 µm/px and 1,024 µm at 0.5 µm/px along that axis. X and Y may differ. Custom profiles can specify native pixel dimensions or a physical size and output spacing for each grid, with optional per-grid overlap. The profile chooses white padding or clipping for partial fields. Either map option uses one whole-slide overview, with a default maximum edge of 1,024 pixels. The locator and tissue mask are separate images.

All rectangles use uncropped level-zero coordinates, with the top and left edges included and the bottom and right edges excluded. For each axis, let `L` be the native width or the physical width divided by scanner spacing. The same calculation applies to height. For zero-based index `i`, the planner computes these bounds with rational steps and rounds ties to the nearest even integer.

```text
start = i × L × (1 − overlap)
left  = round(start)
right = min(slide_extent, round(start + L))
```

The axis stops at the first field reaching the boundary. This avoids accumulating rounded steps. The manifest records `rect` as `[x, y, width, height]`, `valid_px` for the real content at the upper left and `output_px` for the saved PNG. White padding extends right and down. Clipping saves only valid pixels. Compare requested `mpp` with `effective_mpp` after rounding. OpenSlide and [Philips iSyntax](ISYNTAX.md) rendering select a pyramid level sufficiently fine on both axes where available and use Lanczos resampling. Enlarging coarse input cannot recover additional detail.

Each link uses the centre of the **valid, unpadded** detail rectangle. Among containing architecture rectangles, the nearest valid centre in physical space wins. Exact ties use the smallest field ID. If this selects a previously skipped rectangle on glass, the planner includes it as explicit `context_only` architecture in both modes. Architecture only can therefore use detail geometry without preparing or sending detail images. A missing containing rectangle stops preparation. The map is excluded from field counts and evidence citations.

## Grouping and request limits

Eight-connected components of the reviewed mask define fragments for packing. A field records every intersecting fragment, with the largest pixel count first and component ID breaking ties. Extra context inherits its first linked detail field’s fragment. This assignment is a spatial approximation when one rectangle contains several fragments.

The planner orders fields by dominant fragment, physical centre and stable ID, using the architecture centre as the anchor for linked detail fields. A new field must touch or overlap a field already in the group. If a batch exceeds a limit, the planner bisects it and rechecks connectivity. Linked images can travel in different batches. The links remain in the manifest. Each view assigns every required field exactly once. The repeated map counts toward transport limits.

| Check | Default |
| --- | --- |
| Fields per batch | 6 plus an optional map |
| One base64-encoded PNG | 8 MiB, or 8,388,608 bytes |
| All base64 images in one request | 12 MiB, or 12,582,912 bytes |
| Whole UTF-8 request body | 20,000,000 bytes |
| Per-model image count limit | 12, further constrained by the batch size |

For a PNG of `n` bytes, base64 occupies exactly `4 × ceil(n / 3)` bytes. Preflight serialises each selected model’s image request with empty image payloads, then adds the encoded sizes. This includes prompts, schemas, identifiers and transport JSON. HTTP headers are outside the body. The strictest configured limits govern one shared partition.

The 8 MiB encoded limit permits at most 6 MiB of PNG data. A detailed or noisy field can exceed that size even when its dimensions are correct. A single field that cannot fit with its required map stops preparation with a size or count error. Splitting other batches cannot solve this. Review the endpoint limits and any proposed change to field geometry before freezing another version. The planner preserves lossless PNG and full mask coverage.

The preview counts image batches, aggregation calls for each fragment and one final classification per reading. Retries add calls. The actual sizes of later text requests depend on the returned reports. See [Reading engine](ENGINE.md) for the aggregation tree, validation and retry rules.

## Reproducibility and limits

- Each prepared revision stores one RGB PNG per image ID. Source metadata is removed during encoding. Visible writing or identifiers within the image remain. PNG preserves the rendered pixels, including any resampling. Colour management and provider-side transformations can affect appearance.
- The manifest binds the profile, model settings, mask, geometry, ordered image hashes and batch plans. Before use the queue checks the saved fingerprint and the engine verifies image order, size and SHA-256. The original slide check uses file sizes and modification times, dimensions and spacing. Archive the original source separately for independent verification.
- Creating a new image revision preserves previous plans. A later reading using a different revision for the same case and model is flagged for comparability review. Use the reading’s saved revision to audit evidence.
- Guardrails include 8,192 output pixels per axis, one million candidate fields per grid, a minimum step of one source pixel and at most 67,108,864 source pixels per WSI field read. Near these limits, memory and disk requirements can still be substantial.
- Configured provider limits require verification against the selected endpoint. Local checks cannot establish provider acceptance, internal image resolution, diagnostic performance or clinical validity.

Run the offline imaging checks from the project directory with its dependencies installed.

```powershell
python -m unittest discover -s tests -p test_he_imaging.py -v
```
