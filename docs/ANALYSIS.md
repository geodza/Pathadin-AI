# H&E study design and statistical analysis

The H&E workspace records the sampling design, planned readings and analysis settings for each study. A saved protocol alone cannot establish how previous studies were conducted.

## From registry to observations

The study coordinator chooses the eligible cohort and one index slide per patient. To inspect one registered slide before collecting ratings, prepare it in **Cases & preview**. This local preflight needs no provider key, sends no images to a provider and incurs no API charges.

The plan uses the locked reference to allocate class quotas. A pilot without reference-based quotas can be planned before the reference is available. The main cohort requires locked independent references before freezing the plan. Scoring waits for disclosure.

The planner accepts a list of model identities and the following settings.

| Setting | Meaning |
| --- | --- |
| primary_view | The first reading in this view contributes to the primary analysis. |
| comparison_views | Each selected case gets one reading in every additional view. An empty list turns this arm off. |
| readings | Total readings of the primary view for the repeatability cohort. Use 1 for no repeats. |
| strata | Ordered registry columns. Supported fields are reference, source, material, scanner and stratum. For combined strata join values with a vertical bar in the declared order. An empty list defines a single stratum named all. |
| quotas | One dictionary per arm, named primary, comparison and repeatability. Specify non-negative integer counts by stratum. A stratum absent from a nonempty dictionary receives no allocation. |
| fixed | Optional ordered case ID lists keyed by arm. Each supplied list is authoritative, subject to eligibility, uniqueness and quota checks. Omit an arm to let the algorithm select it. |
| seed | A non-negative integer. The endometrium example uses 7031220. |

An enabled arm without quotas or a fixed list takes its entire eligible pool. Subset membership draws from the primary cohort only. Both subsets start from the complete primary cohort and may overlap. The original reading is reused for every applicable comparison and as reading one in each repeat series. Each result key includes study, case, model, view and reading index. Transport retries remain inside that reading.

The selection algorithm **he-rank-v1** ranks each eligible case within its stratum by the SHA-256 digest of a compact UTF-8 JSON array containing seed, arm, stratum and case ID in that order. The case ID breaks a digest tie. The first requested number in each sorted stratum enters the allocation. Different arm names give independent rankings. This deterministic design does not rely on a platform-specific random-number library or the incidental order of CSV rows. The plan records the input order, selected lists, algorithm, seed, stratum totals and actual overlap. To reproduce an external allocation, use its fixed lists.

The editable example uses 703 primary cases, 180 comparisons of two additional views, 90 repeat series of two additional readings and three models. The resulting 2,109 + 1,080 + 540 = 3,729 observations count final slide readings. The number of provider calls depends on the image batches, aggregation tree and individual attempts.

## Primary metrics

One row in the calculation input represents one planned observation, including unfinished ones. Only the first reading of the primary view enters the primary metrics. The study also shows counts for all planned observations, pending work and missing human assessments.

| Symbol | Definition |
| --- | --- |
| N | Planned observations |
| C | Observations assigned a diagnostic class |
| K | Classified observations that match the disclosed reference |
| E | Correct observations with accepted evidence |
| K_no_invalid | Correct observations without a recorded invalid reference |

Coverage is C/N. Accuracy conditional on classification is K/C. The rate of correct diagnoses across the entire plan is K/N. The rate of correct and supported diagnoses is E/N. K_no_invalid/N is a separate check on linkage. Resolving a field ID alone cannot establish that the morphology supports a conclusion.

The program retains indeterminate answers and technical failures as separate outcomes. They remain in the denominator of recall. Each class recall divides correct predictions of that reference class by all its planned observations. The main balanced accuracy is the unweighted mean of class recalls, available when every declared class is represented. An absent class has no recall. The optional present-class mean includes represented classes only. Open-label analyses use observed reference labels and exact matching. A versioned recoding creates a distinct analysis.

Pooled metrics combine counts. Equal-weight summaries average individual model estimates. These two forms can differ when the number of classified observations varies across models. A missing model estimate prevents calculation of the corresponding all-model mean. The source, material and initial human agreement breakdowns follow the same rules.

Null in JSON and NA in tables mean unavailable. A missing denominator, pending reading or withheld reference can prevent estimation. E/N also waits for all required evidence decisions. Pending assessments are counted separately from failures. Automatic citation rejection stays distinct from a missing independent rating. Initial decisions alone enter inter-reader agreement. Missing initial assessment pairs keep the report provisional, including automatic failures whose final evidence outcome is already known. The coordinator must complete independent readings and resolve disputes before unblinding.

## Paired and repeated readings

Paired comparisons join case and model across each pair of views at reading one. Exact diagnoses remain visible in the transition table, including changes between two different incorrect labels. A four-state table counts correct, incorrect, indeterminate and technical-failure transitions. Pending pairs and incompatible runs have separate counts. Differences use the second view minus the first. The forest plot shows the difference in correct diagnoses among all matched observations, multiplied by 100 for percentage points. The all-model contrast averages the available model-level contrasts with equal weights.

A complete repeat series contains a valid classified answer on every scheduled reading. A stable series also has the same diagnosis throughout. Stability is reported among eligible series and among complete series. A stable wrong diagnosis is counted separately. Incompatible image revisions or model-version deviations are excluded from paired estimates and repeatability, while their records remain auditable.

## Uncertainty

Unweighted Cohen's kappa compares the two initial reference diagnoses once per case. Evidence kappa uses only paired initial human report ratings and also reports results by model. No automatic rejection substitutes for a human assessment. An undefined coefficient, including a zero denominator from complete chance agreement, appears as NA.

The bootstrap resamples whole cases with replacement inside each source × locked reference-class stratum. A case's linked observations move together. The implementation uses NumPy PCG64, the stored seed, the original observation order and the configured number of draws, normally 5,000. The 95% limits are the 2.5th and 97.5th percentiles with linear interpolation. The exported tables identify how many resamples had a defined estimate. Single-case strata cannot contribute within-stratum variation. There is no bootstrap interval with fewer than two eligible cases. The interval for each single-model class recall in an initial-agreement stratum uses the two-sided Wilson score method with no continuity correction.

## Recalculate an archive

From a matching installed source version run the following command using the environment that has the project dependencies.

~~~powershell
.\.venv\Scripts\python.exe he-recalculate.py path\to\study.zip --output recalculated --verify
~~~

The command reads only the stored analysis input and, when available, its checksum index. No provider or slide access is needed. The optional verification step compares every archived table and figure byte for byte with the recalculation. It accepts archives containing a selected subset of the output formats. It does not authenticate the provenance of the archive or revalidate raw model calls. For that purpose, use the protected audit records. Without the verification flag the command also accepts an extracted directory or an analysis_input.json file.

The output includes the full report in JSON, a study progress table, diagnostic metrics, recall, confusion counts, paired estimates, four-state transitions, exact transitions, repeatability, individual series, kappa, raw rating cross-tabs and a paired-difference SVG. Preserve the analysis input's row order, seed and dependency versions for byte-level comparison. Review rare groups before sharing an export.

## Software checks

Run the following command inside the installed environment.

~~~powershell
python -m unittest discover -s tests -p test_he_analysis.py -v
~~~

The tests use generated fixtures to check quota allocation, imported lists, duplicate detection, multiple strata, reading denominators, missing outcomes, wrong-to-wrong transitions, model drift, clustered intervals, zero-denominator handling and offline archive verification. They provide no estimate of diagnostic performance.
