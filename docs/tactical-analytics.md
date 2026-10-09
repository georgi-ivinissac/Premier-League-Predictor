# Tactical forecasts and performance analytics

Milestones 5 and 6 extend the dated canonical pipeline. All inputs retain their
source revisions. Contemporary forecasts use the forecast timestamp as the
knowledge cutoff; retrospective reconstruction must be explicitly requested.
Dates alone never establish local kickoff times. Missing values remain null,
with training-only imputation and numeric missing indicators at the model boundary.
The target is always the regular-time home/draw/away result.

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
