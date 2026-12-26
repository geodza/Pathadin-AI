# Pathadin AI 5.2.1

This release keeps the existing data directory, launch commands, local port and supported model formats. Back up your private data before updating. Restart the local server and reload any open viewer tabs to pick up the new scripts.

## Changes for slide review

- A delayed response from an earlier slide, field or model selection no longer replaces the active overlay or preview. Concurrent edits to a tissue mask are rejected when the starting revision is stale. Reload the current mask before applying further edits.
- The file picker and folder scan share the same list of slide formats. Reopening an unchanged file at the same calibration reuses its registration. A different calibration or changed file creates a separate registration. Pathadin checks file size and modification time, including the MRXS companion files when opening a slide. A cached viewer tile request checks the primary file only. These checks do not establish content identity if size and modification time are both preserved.
- The viewer stores a bounded set of recently opened slides and one 1,024-pixel overview per cached slide. Active runs can retain their own slide references. A repeated status request can reuse the same field manifest. Overlay drawing reuses the unchanged grid.
- Legacy field planning stops at the last field that reaches each edge. Overlap between neighbouring fields remains intentional. An identical native detail crop is omitted when the parent already contains exactly those pixels at the same size. This can change field totals, request payloads and plan fingerprints on newly prepared runs. Check a fresh preview before analysis. Existing frozen image sets retain their original files.
- At a half-pixel centre, the legacy comparison workspace rounds the native crop origin once so a 512-pixel request stays 512 pixels wide before boundary clipping. Relative fields remain available when scanner spacing is missing. Physical measurements still require calibration.

## Runs and recovery

- The folder queue detects conflicting organ settings for the same file. A later tissue mask cannot be silently substituted for the one used by a prepared run. Create a fresh queue for the new mask.
- A forced repeat keeps prior results in history and clears the active final report and overlays. Repair reuses only eligible completed reads for matching batches. Cleared caches give a specific message when images are requested.
- H&E preparation verifies image hashes, accounts for base64 padding and records how many batches remain in each pass after splitting. Interrupted attempts count toward the request budget. A damaged checkpoint is preserved for recovery.
- Local ONNX jobs can reuse identical consecutive input windows at the slide edge. Each field still owns only the detections inside its own boundaries. Manual edits update the affected histogram bins. IHC workers verify the frozen mask once per run and recover a committed field without counting it again.
- Study calculations group readings once and batch the patient resampling calculations. The unit of resampling, analysis definitions and seeded drawing order are preserved.

## Local performance checks

Run `python tests/benchmark_paths.py` in the installed environment. For a comparison, use the same script and dependencies in each checkout. Close unrelated heavy workloads. Optional real-file checks use [a local iSyntax file](ISYNTAX.md#reproduce-the-file-checks).

The following are median times from three runs per version on the development Windows computer, using one generated 4,096 × 3,072 RGB image.

| Operation | 5.2.0 | 5.2.1 |
| --- | ---: | ---: |
| Generate the tissue mask | 1.451 s | 0.480 s |
| Prepare 48 fields in 12 batches, including maps and disk writes | 1.953 s | 0.784 s |
| Measure 16 separated polygons with 64 vertices each | 0.301 s | 0.007 s |

The mask pixels and prepared manifest had identical SHA-256 digests in this comparison. Preparation requested one overview instead of 13. A further 400 generated polygon sets matched the earlier area calculations within an absolute tolerance of 0.00000001. These figures vary with hardware, slide content and workload.

On the public OpenPhi iSyntax sample, the 5.2.1 SoftCTM preview reproduced all 1,805 detection centres, classes and scores from the same 5.2.0 preview on each tested device (CPU and CUDA). The timed operations above exclude model inference and provider calls. No clinical performance is implied.
