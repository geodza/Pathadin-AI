# Pathadin AI · Feature map

This is a migration plan from 5.2.1 to a native desktop application. The destinations below describe the target experience. Keep the existing application available for every workflow until its replacement passes the corresponding checks. The prototype covers only part of this map.

## What stays together

Open a slide directly or group several slides in a case. Select a region once, then choose a method. The viewer keeps the location, zoom and visible layers as methods change. Each result records its own input, settings, scale and revision. Opening a result restores its original location even if the working region has since changed.

Three boundaries matter.

- **A case groups related slides.** Each section has its own coordinates and calibration. Never transfer an outline between sections automatically.
- **A method defines its requirements.** Opening, annotating and measuring a slide require no organ, marker, patient ID or provider. Request additional information only when the selected method needs it. Keep the existing marker requirement inside the specialised counting workflow.
- **A study freezes evidence.** Enrolment takes an explicit snapshot. Reader sessions get only their assigned material. Keep workspace notes, model overlays, recent files, other readers’ answers and coordinator controls out of those sessions.

## Workspace

| What the user wants to do | Current implementation → proposed home | Check before moving the workflow |
|---|---|---|
| Inspect a slide or ordinary image | `slide.py`, `sources.py`, `isyntax_reader.py` → Open slide | Open original iSyntax, SVS, MRXS with its companion folder, NDPI, supported TIFF, JPEG and 16-bit PNG. Check orientation and a landmark at overview and native scale. Opening triggers zero analysis or provider requests. |
| Measure and reuse an area | `regions.py`, `workspace.py`, `region-presets.js` → Regions | Draw and edit polygons and physical presets. Save, reopen and compare area and GeoJSON at full resolution. Respect both spacing axes. Without calibration offer pixel units and relative fields. Keep pathologist references out of provider inputs. |
| Decide which tissue to include | `tissue_mask.py`, `he_imaging.py` → Tissue layer | Detect on demand, include and exclude tissue, then save a reviewed revision. Reject stale edits. A frozen run must reopen the exact saved mask bytes and flag any mismatch. |
| Run a trained detector | `local_models.py`, `local_runtime.py`, `local_jobs.py` → Local model | Test SoftCTM and both supported custom ONNX formats. Preview a field, run a polygon, reviewed mask or full slide, then pause and resume. Compare detections at tile edges. Relabel, exclude and restore points. Density and score filters leave original and reviewed CSV and GeoJSON data intact. |
| Count cells and inspect stain | `ihc.py`, `ihc_measure.py`, `ihc_scoring.py`, `ihc_workflow.py` → Stain measurement | Retain automatic and manual planning, saved settings, nuclear, membrane and cytoplasmic compartments, generic DAB measurements and optional scoring rules. Label a preview partial when more fields remain. Pool eligible positive and negative cells across completed fields. |
| Correct a measurement | `ihc_api.py`, `ihc.js` → Review layers | Locate the field, inspect negative nuclei, edit intensity or completeness, exclude a cell, paint, erase and reset stain pixels. A stain edit clears that cell’s intensity and completeness overrides. Preserve original masks, exclusions, controls, notes and recalculated results. Export the complete ZIP. |
| Compare model readings and inspect evidence | `fields.py`, `packing.py`, `coverage.py`, `engine.py`, `workspace.py` → AI review | Preview exact images, overlap, native detail and optional second pass. Compare context at one location separately from full coverage. Follow citations back to fields and inspect batch and synthesis reports. Keep tile ZIP, JSON, GeoJSON and oversized-batch repair. |

## Studies

| What the user wants to do | Current implementation → proposed home | Check before moving the workflow |
|---|---|---|
| Design a histology study | `he_protocol.py`, `he_study.py`, `he_api.py` → Protocol library and enrolment | Import, edit, validate, freeze and export profiles. Keep endometrium as a selectable template. Reproduce single-slide and registry plans, pilot separation, fixed lists, quotas, seeded allocation, comparison views and repeats. Inspect exact fields locally before authorising dispatch. |
| Compare independent readings | `he_queue.py`, `he_engine.py`, `he_reader.js` → Readings and isolated reader | Enforce timing, call limits and model identity. Separate reference and evidence readers, adjudicate disputes and control unblinding. Keep invalid citations, abstentions, technical failures and pending reviews distinct. |
| Collect an independent cell or stain reference | `study.py`, `study_protocol.py`, `study_api.py`, `study-reader.js` → Field study and isolated reader | Sample eligible polygons, log exclusions and replacements, then freeze. Test online draft edits during a save and offline reader ZIP round trips. Preserve independent marks, categorical scores, adjudication and reference locking. Never substitute automatic counts for reader decisions. |
| Reproduce study results | `he_analysis.py`, `he_export.py`, `study_stats.py` → Analysis and export | Match counts, denominators, paired comparisons, agreement, repeatability and uncertainty on frozen fixtures. Keep recoding versioned. Verify histology tables and figures offline with `he-recalculate.py --verify`. Preserve reduced and private audit exports and the field study archive. |

## Activity and Settings

| What the user wants to do | Current implementation → proposed home | Check before moving the workflow |
|---|---|---|
| Process a folder | `queue.py`, `picker.py` → Activity · Folder queue | Retain recursive selection, per-slide context, reviewed or automatic masks, preflight, pause, skip, retry and per-slide/model CSV. A corrupt file containing “429” in its name must not pause the entire queue. |
| Resume, repair or repeat work | `engine.py`, `adapters.py`, `app.py` → Activity · Runs and history | Show method-specific controls and preserve prior reports. Reject a 16-call repeat when 16 of 20 calls are already used, before any dispatch. Count retries, retain receipts and include reported thinking tokens in estimates. Distinguish estimated cost from actual billing. |
| Configure and recover the installation | `launch.py`, `cache.py`, `diagnostics.py`, `local_models.py` → Settings | Keep private data, keys, model import, CPU and verified CUDA options, guides and diagnostics accessible. Protect live jobs on a second launch. Isolate damaged studies. Explain lost resume and tile export capabilities before clearing inactive image caches. |

## Release decision

Run the existing Python and JavaScript checks, then repeat the workflows above through the native interface on a copy of the same inputs. Compare field pixels, geometry, edits, missing outcomes and exports. Keep archived limited counts readable and preserve frozen protocols when algorithms change.

Test Windows and macOS separately, including file pickers, large displays, keyboard navigation, offline use and recovery after interruption. Check English, Estonian, Russian, Georgian, German, French, Spanish and Italian at narrow widths. Changing the interface language must leave identifiers, model inputs, frozen prompts, saved scores and machine-readable exports unchanged.

Record which platform, reader, model and provider paths actually passed. Leave unverified paths available in the existing application. These are software checks for a research tool. They do not establish clinical validity.
