# H&E research reading engine

The research queue runs one frozen slide, view, model and reading per run directory. The operation is resumable. An independent repeat gets a new directory and new calls. Only verified PNG files can be reused across repeats.

## Three reports

`pathadinai.he_engine.schemas(profile)` produces the schemas sent with each request. The literal prompt for that stage is the system message. The user message contains instructions, class settings, stage inputs and the schema. Of the optional slide descriptors only `organ`, `stain`, `material`, `task` and `unit` in the profile's `allowed_metadata` can pass through. The registry, source filename, reference labels and reviewer data stay out of these messages. Authors must also check custom prompt text, free-text profile fields and pixels for identifying information or answers.

| Stage | Required answer properties beyond the common fields |
| --- | --- |
| `image_batch` | `assessed_field_ids` and `observations` are arrays of strings. `provisional_class` is a label. |
| `adjacent_aggregation` | `considered_report_ids` is the complete list of direct children. `provisional_class` is a label. |
| `final_slide` | `diagnosis` is one label. `morphological_label` is a string and may be empty. |

Every report also requires strings `explanation` and `uncertainty`, and an `evidence` array. Each claim has one nonempty `claim` string and an array `field_ids` with at least one original field ID. The final limit `pipeline.max_final_claims` defaults to three claims. A claim can cite several fields. An empty evidence array is retained for review. The engine rejects excessive claims without trimming the reply. Closed profiles enumerate classes and any allowed abstention. Open profiles accept free-text classes. Set `abstention` to null to disable abstaining, with a matching rule in the profile.

The image stage includes the field geometry and scale. The view determines whether a context map and cross-scale links are present. A map is excluded from field coverage and cannot support an evidence citation. An image report must acknowledge exactly its assigned fields, each once.

Each tissue fragment is reduced independently. The topmost, then leftmost unassigned centre starts a group. Neighbours are chosen by Euclidean distance in micrometres, with deterministic identifier tie breaks. Parent centres are weighted by field count for grouping only. `inference.aggregation_size` defaults to six children and can range from 2 to 32. Each aggregation request includes the full child answers, preserving disagreements and uncertainties. Each child must be acknowledged exactly once. A single batch still receives an aggregation and a separate final call. The final request receives one root per fragment. Aggregation and final requests carry text only. If any request exceeds its configured byte limit the engine stops with a technical failure. It never silently truncates a tree.

## Independent outcomes

| Outcome | Meaning |
| --- | --- |
| `classified` | A valid label was returned. Technical status is `ok`. |
| `indeterminate` | The model explicitly used the configured abstention label and supplied a reason in `uncertainty`. Technical status is `ok`. |
| `technical_failure` | Transport, integrity, budget, schema or completeness failed. Inspect `stage`, `report_id` and `reason`. |
| `paused` | Work can resume from the same directory. This is an interim state. |

A classified reading starts with evidence status `pending`. A final citation violation sets it to `fail` and preserves the diagnosis. No automatic test awards a pass. Evidence ID strings have no provider-side enumeration. The original `field_ids` remain intact. Only `valid_field_ids` may open an image. Codes identify an unknown ID (`unknown_field`), another registered slide (`other_slide`), an unfamiliar slide prefix (`other_slide_token`), a field outside the presented set (`field_not_shown`), a broken chain of child citations (`missing_child_citation`) or a repeated reference within a claim (`duplicate_reference`). The engine reports intermediate errors separately. A valid chain establishes traceability only. Assessing whether morphology supports a claim requires human review.

Coverage is recorded as ordered lists of field IDs. `planned` is the frozen set. `attempted` includes uncertain deliveries. `sent` requires a returned model text and `delivery_unconfirmed` contains attempted fields without that evidence. `confirmed` requires a structurally valid batch answer with an exact acknowledgement. None of these metrics can establish how a provider processed the pixels.

## Transport and recovery

The shared OpenAI, Gemini and Anthropic adapters serialize exactly the ordered PNG bytes in the manifest. The engine verifies their hashes, order and whole UTF-8 request body size. Headers are excluded from this size. Model settings are explicit. Unsupported temperature and seed are recorded as `provider_default / unknown`. Only a supporting Gemini profile can send a seed. No explicit prompt cache is requested. Provider-side cache use, processing and determinism cannot be guaranteed. The requested and reported versions are recorded separately.

`inference.transport_retries` allows up to two retries for transient connection errors, timeouts and HTTP 408, 429, 500, 502, 503, 504 or 529. Every dispatch consumes an attempt. A timeout can occur after the provider has received a request. Retries can therefore incur additional charges. A model answer never triggers a repeat because of its content. If enabled, `inference.format_repair_passes` permits one local pass to remove a JSON code fence or trailing structural commas. The engine retains the raw text and any corrected text. It never invents missing content or substitutes an ID.

| File under `runs/<run_id>/` | Contents |
| --- | --- |
| `state.json` | Identity of the frozen run, plan and start time |
| `inflight.json` | Temporary marker persisted before each dispatch |
| `attempts.jsonl` | Per-attempt request ID when available, times, prompts and hashes, settings, image order and hashes, body length and hash, provider result, usage, errors, transport status and receipt hash |
| `reports.json` | Parsed tree, links, validation errors and any format correction |
| `result.json` | Engine outcome, coverage and model versions |
| `reading.json` | Queue record with study-specific fields |

The attempt journal is flushed before answer validation. Restart replays matching receipts in the same run. A pending attempt without a recorded receipt becomes `ambiguous_delivery` and consumes one attempt. The engine avoids redispatching it. A damaged journal or changed plan prevents automatic continuation. Cost estimates and billing records remain separate. Unavailable provider data stays null or explicitly unknown. Treat the run folder as sensitive research material.

## Offline verification

Run the following from the project directory with its dependencies installed.

```powershell
python -m unittest discover -s tests -p test_he_engine.py -v
python -m unittest discover -s tests -p test_he_integration.py -v
```

These tests use generated images, injected answers, controlled clocks and an in-process API client. They exercise provider serialization, recovery on both sides of the receipt write, repeat scheduling, blind review, budgets, exports and offline recalculation. Live model compatibility, actual billing, diagnostic performance and clinical validity remain unverified.
