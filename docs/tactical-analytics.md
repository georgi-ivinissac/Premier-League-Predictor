# Tactical forecasts and performance analytics

Milestones 5 and 6 extend the dated canonical pipeline. All inputs retain their
source revisions. Contemporary forecasts use the forecast timestamp as the
knowledge cutoff; retrospective reconstruction must be explicitly requested.
Dates alone never establish local kickoff times. Missing values remain null,
with training-only imputation and numeric missing indicators at the model boundary.
The target is always the regular-time home/draw/away result.

## Limitations and interpretation

No remote personnel, weather, pitch, or travel provider is enabled. Reviewed
canonical observations are supported through `CanonicalStore.put`; missing real
observations remain null. Travel records require origin/destination latitude and
longitude, weather uses `weather-si-v1` (Celsius, metres/second, millimetres), and
pitch uses `pitch-v1` (`quality_0_1`). All need first-known time, reviewed reliability,
a validity interval covering the kickoff, and retained provenance. Unknown kickoff
times leave travel, weather and pitch observations unavailable.

Rest and congestion count imported completed commitments, so missing cups,
friendlies, or continental fixtures can overstate rest and understate congestion.
Competition weights remain one within each competition; cross-competition pooling
and absolute cross-league strength assumptions are rejected. Cups, Europe,
friendlies, and lower divisions are supported contexts with synthetic boundary
tests; missing provider results prevent empirical accuracy claims for those groups.

Profiles and sporting ratings are heuristic. Two supported tactical interactions
are pressing versus buildup and transitions versus defensive line. Unsupported
aerial comparisons remain unavailable. Style definitions must match. Real tactical
and rating contributions cannot be established from the retained results-only data.

Frozen train-only candidates are frequency, Poisson, logistic regression,
histogram gradient boosting, and goal regressions with an inner chronological
calibration holdout. These differ from the earlier daily-refit baseline experiment;
compare candidates within the same experiment. Transform medians/scales and
calibration parameters never fit on outer validation or test results. Hyperparameters
are fixed in code. Model choice uses validation log loss, Brier, then stable name.
Test results confirm that choice and never cause model retuning or replacement.
Expected goals and calibrated outcome probabilities are separate outputs.

Wilson win-rate intervals and paired loss standard errors are descriptive, with
independence assumptions that do not capture match or club dependence. Sparse
segments and calibration bins carry explicit warnings; drift is descriptive and
does not establish causality. Unknown manager changes and division transitions
remain their own segments. Missing rating dates break change chains; changes across
methodologies are not compared. Historical standings inherit the audited rule
scope and explicit gaps of the existing standings engine.

Registry artifacts are local trusted Python objects. Only verified artifacts from
the project registry are loaded; the JSON metadata and bytes retain content hashes.
Persisted forecasts retain original probabilities, full context and numeric input
snapshots, and registry references. Inclusive personnel information cutoffs are
stored separately from the strict prior-day results boundary. Settlement and
correction events retain exact immutable source revisions.

Model APIs follow the official [linear model](https://scikit-learn.org/stable/modules/linear_model.html),
[gradient boosting](https://scikit-learn.org/stable/modules/ensemble.html), and
[calibration](https://scikit-learn.org/stable/modules/calibration.html) documentation.

## Running the stages

Install the pinned requirements in a Python virtual environment. Run
`python -m backend.train_context --retrospective` against retained canonical data.
This builds five-league pre-match datasets, compares fixed candidates, selects on
validation, confirms the choice on the reserved test set, and writes immutable
registries plus rolling, drift, calibration and segment reports under
`data/derived/context/`. It also repeats comparisons, ablations and selected test
forecasts to check reproducibility. `--reuse-datasets` verifies retained dataset
hashes and boundaries before avoiding feature rebuilding.

`python -m backend.verify_context --verify-artifacts` replays every selected test
forecast from its registered artifact and publishes the measured Markdown report.
The JSON report gives each league's `registry.selected_model` identifier.
Pass that ID to `python -m backend.context_forecasting --database DATABASE
--registry data/derived/context/registry --model-id MODEL_ID --fixture FIXTURE_ID
--forecast-at OFFSET_TIMESTAMP --save`. Historical replay requires explicit
`--retrospective`; live forecasts require an artifact available before the forecast.
All saved forecasts use the existing settlement command.

`python -m backend.historical_analytics --database DATABASE --kind ratings
--as-of DATE` reports rating changes. Other `--kind` values are `standings`
(with `--competition` and `--season`), `conditions` (with `--dataset`, a `--club`
or `--manager`, and optional JSON `--conditions`), and `lifecycle` (with `--forecast`).
Standings and rating queries expose `--known-at` and `--recorded-at`. Conditions
use the dataset's retained knowledge mode and cannot silently become contemporary.

See [measured evidence](../reports/milestones5-6-verification.md). The available
condition features improved validation logistic loss in France and worsened it
in the other four leagues. Sparse tactical and rating coverage supports no empirical
claim of benefit. Selected final test models can underperform another model;
that result is retained without changing the validation-selected choice.

## Step contracts and validation

- Step 99: Comparable tactical style interactions preserve evidence and confidence. Validation: `test_contextual.py` passes.

- Step 100: Dated individual ratings and distinct arithmetic squad means retain membership and uncertainty. Validation: `test_contextual.py` passes.

- Step 101: Pre-forecast availability preserves dated absences and coverage gaps. Validation: `test_contextual.py` passes.

- Step 102: Lineups distinguish likely and confirmed with first-known boundaries. Validation: `test_contextual.py` passes.

- Step 103: Rotation measures changes against the preceding confirmed match lineup. Validation: `test_contextual.py` passes.

- Step 104: Positional balance uses complete dated lineup identities and supported positions. Validation: `test_contextual.py` passes.

- Step 105: Rest days include prior imported commitments across competitions. Validation: `test_contextual.py` passes.

- Step 106: Congestion counts observed commitments over seven fourteen and twenty-eight days. Validation: `test_contextual.py` passes.

- Step 107: Travel uses reviewed pre-forecast coordinates with explicit distance semantics. Validation: `test_contextual.py` passes.

- Step 108: Venue revisions and neutral-ground flags distinguish unknown from confirmed neutrality. Validation: `test_contextual.py` passes.

- Step 109: Local kickoff uses a known UTC timestamp and venue timezone. Validation: `test_contextual.py` passes.

- Step 110: Season phase requires exact season boundaries known at forecast time. Validation: `test_contextual.py` passes.

- Step 111: Weather and pitch require reviewed timestamped observations valid at kickoff. Validation: `test_contextual.py` passes.

- Step 112: Domestic cup context retains regular-time scores separately from extra periods. Validation: `test_contextual.py` passes.

- Step 113: Continental competitions carry their own regular-time prediction context. Validation: `test_contextual.py` passes.

- Step 114: Friendlies use explicit competition context without borrowing league intensity. Validation: `test_contextual.py` passes.

- Step 115: Lower divisions use registry identity and explicit division context. Validation: `test_contextual.py` passes.

- Step 116: Competition weights reject unsupported pooling and future opposition adjustments. Validation: `test_conditions.py` passes.

- Step 117: Team condition statistics expose sample counts evidence and Wilson uncertainty. Validation: `test_conditions.py` passes.

- Step 118: Manager statistics require explicit dated tenure attribution and club orientation. Validation: `test_conditions.py` passes.

- Step 119: Sparse condition groups shrink toward supported history with explicit pooling evidence. Validation: `test_conditions.py` passes.

- Step 120: Results-only form goals and opposition remain available as independent fallbacks. Validation: `test_contextual.py` passes.

- Step 121: Every numeric input has a missing indicator and stable feature-group identity. Validation: `test_contextual.py` passes.

- Step 122: Logistic regression compares against frozen baselines with train-only transformations. Validation: `test_models.py` passes.

- Step 123: Deterministic gradient boosting compares on the same chronological validation fixtures. Validation: `test_models.py` passes.

- Step 124: Goal regression calibrates on a disjoint inner chronological training holdout. Validation: `test_models.py` passes.

- Step 125: Chronological ablations measure paired feature-group contributions and supported coverage. Validation: `test_models.py` passes.

- Step 126: Performance comparisons retain league season transitions manager confidence and coverage segments. Validation: `test_analytics.py` passes.

- Step 127: Model selection uses equally covered validation log loss and Brier with fixed tie rules. Validation: `test_models.py` passes.

- Step 128: Selected models are frozen before final test confirmation and baseline comparison. Validation: `test_models.py` passes.

- Step 129: Model registry preserves immutable metadata and content-verified fitted artifacts. Validation: `test_registry.py` passes.

- Step 130: Feature registry versions freeze columns groups missing semantics and source hashes. Validation: `test_registry.py` passes.

- Step 131: Profile and rating registries freeze methodology weights evidence thresholds and fallback versions. Validation: `test_registry.py` passes.

- Step 132: Evaluation dataset registry preserves exact rows knowledge mode revision evidence and split boundaries. Validation: `test_registry.py` passes.

- Step 133: Registered contextual forecasts preserve full canonical and numeric feature snapshots. Validation: `test_context_tracking.py` passes.

- Step 134: Settlement audits resolve immutable score revisions and independently reproduce metrics. Validation: `test_context_tracking.py` passes.

- Step 135: Forecast and result revision audits preserve lineage original probabilities and settlement parents. Validation: `test_context_tracking.py` passes.

- Step 136: Rolling model performance uses complete dates and exposes requested and actual sample sizes. Validation: `test_analytics.py` passes.

- Step 137: Drift reports distinguish feature shifts coverage changes and descriptive loss changes. Validation: `test_analytics.py` passes.

- Step 138: Probability calibration reports expose classwise reliability bins ECE and sparse coverage. Validation: `test_analytics.py` passes.

- Step 139: Historical standings analytics preserve existing dated rules knowledge cutoffs and gap flags. Validation: `test_standings.py` passes.

- Step 140: Player and team rating reports compare eligible dated values within each methodology. Validation: `test_analytics.py` passes.

- Step 141: Historical condition reports retain dated boundaries supported groups pooling and source limitations. Validation: `test_analytics.py` passes.

- Step 142: Document model limitations unsupported coverage sparse estimates and chronological interpretation. Validation: `test_analytics.py` passes.

- Step 143: Publish five-league measured feature contributions, selected test results,
  registry replay and coverage limits. Validation: 218 tests pass; all five repeated
  comparisons and all 899 selected test forecasts reproduce; no targets are skipped.
