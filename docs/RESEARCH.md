# Pathadin AI 5.1.0 · H&E research review

**Research use only.** Pathadin AI stores the H&E protocol, planned readings, model responses and independent reviewer decisions separately. The study format is `he-study-1`. The software has not been clinically validated.

[Pathologist’s guide](../static/he-guide.html) · [Imaging and limits](IMAGING.md) · [Response contracts and recovery](ENGINE.md) · [Statistical methods](ANALYSIS.md)

## Critical review of the study design

**The main interpretive risk is counting only answers a model chose to classify.** A model can improve accuracy among classifications by abstaining on difficult cases. Preselect a primary endpoint and contrast. Report K/C next to C/N and K/N, and show E/N only after the required evidence decisions. Publish both the counts and the reasons for missing outcomes. An unresolved assessment remains pending.

| Risk | What to do before interpretation |
| --- | --- |
| The 703-case design fixes class counts. Source, scanner and material can be confounded. | Describe the enrolled spectrum and selection process. Report source, material and class-specific denominators. A pooled percentage estimates performance in that selected mix. Population estimates would require an appropriate sampling frame and weighting plan. |
| One index slide may omit relevant tissue. Its choice may depend on the diagnosis. | Prespecify the selection rule, record exclusions, keep pilots separate and retain one slide per pseudonymous patient. Restrict conclusions to the submitted slide. Document uncertain or ungradable reference slides before selection. |
| The locked reference may itself be uncertain. | Preserve both initial diagnoses and the adjudication. Examine agreement strata and class counts. Cohen’s κ depends on the marginal frequencies. Report raw cross-tabs and undefined estimates. |
| A valid label can rest on weak or invalid evidence. An invalid ID may coexist with a correct label. | Review every classified primary report. Preserve the label in the confusion matrix, expose the invalid ID and fail automated traceability separately. Keep the two human decisions independent of both the automatic outcome and reference agreement. |
| Overlapping fields are correlated. Overview masks can miss tiny or pale fragments. | Inspect representative slides at native scale and verify all masks. Examine uncovered pixels and extra context. Aggregate by physical neighbourhood and fragment. Carry whole cases together in statistical resampling. Acknowledging an ID establishes only a returned identifier. |
| Combined and single-grid views differ in context, number of calls and order. The primary view is read first. | Compare the matched plans and report field counts, map presence, order and failure rates. This design cannot separate the effects of resolution, context, order and provider drift. Flag changed image plans or reported model versions and report excluded pairs. |
| Three repeated readings are correlated. A provider can cache, resize or update a model without reporting it. | Preserve requested and returned settings, time gaps and version deviations. Report stable wrong series and incomplete series. A 24-hour delay or zero temperature cannot ensure independent or deterministic output. |
| Retrospective grouping and multiple comparisons can favour a preferred conclusion. | Freeze definitions and primary comparisons prospectively. Retain the original labels. Identify secondary mappings by version. The reported intervals are individual intervals with no multiplicity correction. Sparse strata can give unstable intervals. |
| A protocol file cannot establish historical conduct. | Retain the contemporary study plan, slide inventory, raw receipts, reader records and deviations. Original allocation lists can be imported. Neither a matching sample size nor this implementation establishes what settings produced earlier results. |

**Before collecting real data**, run a separate, authorised feasibility pilot across scanners and tissue sizes. Check mask sensitivity, edge fields, exact PNG sizes, provider body limits, aggregation truncation, expected cost and the clarity of the reviewer rubric. Define the handling of unreadable slides, failed requests, ambiguous deliveries and changing model versions in the analysis plan. Plan for independent clinical evaluation before considering diagnostic use.

## Local preflight for a registered slide

Install 64-bit Python 3.12 and double-click **START PATHADIN.bat** in the project folder on Windows. The first setup downloads dependencies. You can also start the application from PowerShell.

~~~powershell
py -3.12 setup.py
.\.venv\Scripts\python.exe launch.py
~~~

1. In **Slide viewer**, open an authorised slide. Verify horizontal and vertical pixel spacing, inspect the tissue mask and choose **Save reviewed mask**.
2. In **H&E protocols**, select an appropriate profile, review its rules and choose **Validate → Freeze version → New study**.
3. Select **One registered slide**. Choose the correct cohort. Patients enrolled in the pilot cannot also enter the main cohort. Enter pseudonymous case and patient IDs, source, material and the source of any manual calibration.
4. Enter the intended provider and model ID. Use one primary reading with no comparison views and choose **Create local study**.
5. In **Cases & preview**, select **Refresh masks → Prepare**. Inspect the grid, exact PNGs, links, request sizes and planned calls. Use **New revision** after a mask edit.

**Stop here for a local check.** Preflight needs no provider key, sends no images externally and incurs no API charges. **Start / resume study** asks for separate authorisation to send images and may incur charges. Follow the [pathologist’s guide](../static/he-guide.html) for the registry, independent review, disclosure and export procedures.

## Implementation and design decisions

- **Profiles.** [The supplied profile](../pathadinai/profiles/endometrium.yaml) and Custom H&E use the same validated representation. [Protocol schema](protocol.schema.json) and [response schemas](endometrium.responses.json) are exported from the application. The editor supports a closed vocabulary or open text. The three stage prompts are literal. Metadata is restricted to allowed profile fields. There is no labelled-example, retrieval or training stage. Authors must inspect custom text for answer leakage and privacy.
- **Observations.** The snapshot contains rules, version and canonical hash. A separate frozen plan binds the selection, exact model IDs, budget, views, repeat indices and run IDs. Each execution retains receipts and deviations. A single case and a registry use the same pipeline. The legacy viewer continues to use its original validators.
- **Geometry.** The preset uses 10% overlap, full 2,048 px native fields and 2,000 µm architecture fields sampled at 1 µm/px. A valid-region centre, physical distance and stable ID resolve links. Sparse extra context is explicit. Grids, overlap, edge treatment, map use, field limits and grouping size are configurable. The containment tie-break and component algorithm are implementation conventions. See [Imaging](IMAGING.md).
- **Transport.** The shared adapters handle OpenAI, Google Gemini and Anthropic. Model IDs and capabilities are user-specified. Image requests use a common partition, exact base64 sizes and a whole-body limit. The preset 8 MiB encoded limit admits at most 6 MiB of raw PNG. One oversize image can prevent the reading. No silent reduction is applied. A format correction removes only JSON fences or trailing structural commas. Up to two transport retries count toward the cap. See [ENGINE](ENGINE.md) for all field names, citation error codes and replay details.
- **Scheduling.** The interval is configurable from 24 hours and applies across views as well as repeats of a case by the same model. Keep the process running. Restart requires explicit resume. An ambiguous dispatch without a receipt stops automatic re-dispatch. Remaining readings can stay pending at the budget cap. A call estimate is separate from billing.
- **Selection and inference.** Independent SHA-256 rankings by arm and stratum use a configurable seed. The preset uses 7031220. This permits overlap between subsets. Recalculation uses the saved observation rows, including failures and pending readings. The default 5,000 case-level bootstrap draws use PCG64, source × reference strata and percentile limits. See [ANALYSIS](ANALYSIS.md) for all denominators, Wilson intervals and version exclusions.
- **Access.** Reader links limit returned fields for one role and session on a trusted computer. They do not authenticate a person or isolate the computer’s owner. Supervise separate sessions and keep the coordinator screen private. Free text and visible markings can reveal identity. The private audit ZIP contains linkable data, image fields and raw logs and has no built-in encryption. Store it under restricted access. The reduced export strips direct keys and raw responses and codes open or regrouped labels. Review rare strata and user-defined names before sharing.
- **Limits.** One study accepts up to 10,000 registry rows, 16 models, 20 total readings per eligible repeat series and 50,000 planned observations. Full-slide work can consume substantial disk space and time. The 703-case check covers selection and planning only. No full-size multi-scanner collection was processed. WSI source checks use file metadata and geometry. Retain the original files independently.

### Prompt integrity

The three parsed English strings from the supplied YAML were compared directly with the stored profile and checked after JSON and safe YAML round trips. These SHA-256 digests cover their UTF-8 bytes, including any terminal newline supplied by YAML.

| Stage | SHA-256 |
| --- | --- |
| `image_batch` | `027c7dcf3d9756691e621e983e5e196f2d8ba517a2499225349900aea1afbe59` |
| `adjacent_aggregation` | `311dfc58e4c16fff96f84eebee6293f5826ecb50390493b8a9963287d4ecc384` |
| `final_slide` | `7e293b309cfec2cc555a0fd4168a3a68eea8ea8d5d8d6a65a503d814d3a51279` |

## Software verification

The [automated tests](../tests/) use generated images, prepared provider responses, controlled clocks and scripted reader decisions. No patient slides or live provider calls were used in these checks. The results describe software behaviour. They provide no estimate of diagnostic accuracy. Test names below omit the common `test_` prefix.

| Requirement | Implementation | Check | Status |
| --- | --- | --- | --- |
| Preserve existing workspaces | Separate H&E routes and storage | Viewer and queue regression tests | Passed |
| Edit, freeze and exchange protocols | Versioning, schema, hash and prompts | `prompts_yaml_and_json`, `unsafe_yaml`, `immutable_revisions_and_validation` | Passed |
| Custom organs and labels | Editable classes, one grid, independent final call and versioned mappings | `custom_profile_and_mandatory_final_request`, `versioned_recoding_preserves_originals` | Passed offline |
| Local preflight | Registered slides, checked calibration, reviewed masks and explicit authorisation | `preflight_controlled_registry_and_calibration`, `manual_authorization_and_preflight` | Passed on generated images |
| Geometry and coverage | Separate X/Y spacing, edge padding, reviewed masks, tie-breaks, coverage audit | `native_footprints_and_common_architecture`, `tiny_disconnected_components_and_extra_context`, `native_edge_content_and_explicit_clip`, `missing_coverage_even_after_rehash` | Passed on generated images |
| Identical inputs and byte limits | Same PNGs and ordering, map by view, common request partition | `exact_limit_and_one_byte_over_for_image_and_batch`, `strictest_model_splits_common_plan_and_detects_tampering`, `transport_composition_common_hashes_and_exact_lengths` | Passed on serialised requests |
| Three-stage reading | Spatial grouping, child tree, final classification even for one batch | `spatial_hierarchy_by_fragment`, `multilevel_all_children_must_be_accounted_for`, `context_and_links_reach_aggregation_only_when_enabled` | Passed with prepared responses |
| Diagnosis and evidence | Separate coverage, strict labels, original citations and status | `classifier_and_evidence_independence`, `missing_duplicate_unexpected_assessed_ids_and_missing_children`, `abstention_schema_and_invalid_class`, `claim_count_rejected_without_truncation`, `format_only_correction_and_unrecoverable_json` | Passed with prepared responses |
| Time, cost, recovery and drift | Persistent queue, receipts, budgets, fresh runs and excluded pairs | `primary_reused_then_wait_restart_and_fresh_reads`, `ambiguous_interruption_no_duplicate_dispatch`, `budget_and_estimate_caps_are_not_observations`, `revisions_and_version_change_are_preserved` | Passed with controlled clocks and prepared responses |
| Registry and blinding | Separate links, duplicate and pilot checks, two initial assessments and adjudication | `pilot_overlap_and_duplicate_patient_guard`, `independent_tasks_unblinding_and_arbiter`, `api_cards_exact_fields_privacy_and_archive_replay` | Passed with scripted decisions |
| Allocation | Independent stratified subsets and fixed lists | `exact_design_and_frozen_ids`, `api_protocol_roundtrip_and_offline_planning` | Passed, 2,109 + 1,080 + 540 = 3,729 observations |
| Denominators and transitions | Full plan, paired diagnoses, stability, κ, Wilson and bootstrap | `five_responses`, `transition_and_version_drift`, `repeat_runs`, `case_bootstrap_and_kappa`, `equal_models_and_wilson` | Passed, C/N = 3/5, K/C = 2/3, K/N = 2/5, E/N = 1/5 |
| Offline verification | Two ZIP variants, checksums, tables and SVG | `archive_recalculation`, `api_cards_exact_fields_privacy_and_archive_replay` | Passed, byte comparison |
| User workflow | Editor, preview, queue, six reader sessions and disclosure | `tests/he_ui/test.cjs` with FastAPI, jsdom and a substitute image viewer | Automated interface checks only |

## Reproduce the checks

Run from the installed project folder. The optional JavaScript checks require Node.js and the final one requires jsdom 26.1.0. The Python suite and the application do not require Node.js.

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -q
Get-ChildItem tests -Filter '*.cjs' | ForEach-Object { node $_.FullName }
npm install --no-save --package-lock=false jsdom@26.1.0
$env:PATHADIN_PYTHON = (Resolve-Path .\.venv\Scripts\python.exe).Path
node tests/he_ui/test.cjs
.\.venv\Scripts\python.exe he-recalculate.py study.zip --output tables --verify
~~~

Replace `study.zip` in the last command with an exported study archive. The command compares calculated tables and figures to the originals using the stored analysis input. A checksum detects changes relative to the stored index. Verification cannot authenticate provenance, reconstruct provider processing or reassess the pixels.

**Scope of verification.** The automated checks do not establish live endpoint acceptance, provider billing, visual fidelity at native magnification, independence of human readers or clinical performance. Inspect the local previews and verify the review procedure before collecting data.

## Source map

| Area | Files |
| --- | --- |
| Core | `pathadinai/app.py`, `he_protocol.py`, `profiles/endometrium.yaml`, `he_imaging.py`, `he_engine.py`, `he_study.py`, `he_queue.py`, `he_api.py`, `he_analysis.py`, `he_export.py` under the same package, plus `he-recalculate.py` |
| Web | Under `static/`, `index.html`, `app.js`, `he.html`, `he.css`, `he.js`, `he_editor.js`, `he_enrol.js`, `he_preview.js`, `he_reader.html`, `he_reader.js` and `he_report.js` |
| Checks | `tests/test_he_protocol.py`, `test_he_imaging.py`, `test_he_engine.py`, `test_he_integration.py`, `test_he_analysis.py`, `tests/he_fixtures.py`, `tests/he_ui/client.py` and `tests/he_ui/test.cjs` |
| Startup and docs | `launch.py`, `setup.py`, `requirements*.txt`, `.gitignore`, `VERSION.txt`, `OPEN MANUAL.bat`, `README.md`, `static/he-guide.html`, `docs/*.md`, `docs/*.json` and version labels in the existing IHC guides |
