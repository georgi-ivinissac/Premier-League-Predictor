# Results-only baselines and tracking

## Step 61: Frequency baseline

`backend.baselines.result_rows` loads eligible canonical played league results,
excluding awards, knockout rounds, extra time, and penalties. Revision-aware
information and recording cutoffs are supported. `training_rows` excludes all
target-day and future results, and requires source knowledge before the forecast
unless retrospective reconstruction is explicitly enabled.

Fit `FrequencyBaseline` independently per league. Home/draw/away probabilities
are `(count + 1) / (training matches + 3)`. The fixed Laplace prior prevents zero
probabilities without validation/test tuning. Empty training data is rejected;
fewer than 30 matches is flagged as sparse. This baseline has no goal estimates.

## Step 62: Poisson baseline

`PoissonBaseline` fits home/away league scoring means and club venue scoring and
conceding rates from training results. Five fixed pseudo-matches shrink each rate
to its league mean. Expected goals multiply league scoring by attack and opposing
defence ratios, bounded to [0.05, 10]. Independent Poisson score masses produce
regular-time H/D/A probabilities, with marginal tails below 1e-12 and final
normalization. These estimates are predicted goals, not provider shot-based xG.
New clubs use league rates and sparse flags. Known neutral fixtures use equal
pooled league goal means; neutral history does not train club venue rates.
Unknown neutrality remains flagged. No hyperparameters are tuned on holdouts.

## Step 63: Chronological splits

`chronological_split` takes explicit validation and final-test start dates, plus
an optional exclusive test end. Train is before validation; validation ends at
test start. All matches on a date stay together. Empty partitions, duplicate
fixture IDs, malformed dates, and non-increasing boundaries are rejected.
Final test data stays separate from validation and model selection.

## Step 64: Training-only transformations

`TrainingTransform.fit` requires an explicit date boundary and rejects any
training row on/after it. Baselines use an identity transform for regular goals:
count/rate estimators need no imputation or scaling. The fitted snapshot freezes
its training-data hash and version. Optional numeric feature standardization
uses training means/population scales only, with unit scale for constants;
`apply` never refits on validation/test data and rejects nonfinite values.

## Step 65: Rolling chronological backtests

`rolling_backtest` refits both fixed baselines and their training-only transform
once per forecast date using expanding history strictly before that date.
Forecasts on a day share training. Earlier validation/test outcomes may enter
later refits, as in an operational daily workflow; they never select parameters.
Validation and final-test scores remain separate. Minimum training defaults to
30 matches; skipped fixtures and reasons are retained. Contemporary runs require
a canonical store and re-query eligible revisions and target schedules at each
forecast time, preventing later corrections from replacing then-known history.
Retrospective runs explicitly flag their use of current historical revisions.
Dataset/training hashes, fit dates, sample sizes, predictions and labels persist.

## Step 66: Probability scores

`backend.metrics.probability_metrics` reports mean negative natural-log
probability of the actual H/D/A class (floor 1e-15) and multiclass Brier score
`mean(sum((p - one_hot_actual)^2))`, range 0–2. Probability vectors must be finite,
bounded, and normalized. Empty evaluations return null scores and a flag.
`summarize_backtest` keeps each model's validation and test metrics separate.

## Step 67: Calibration assessment

`calibration` reports equal-width reliability bins for each H/D/A class, counts,
mean predicted probability, observed outcome rate, and weighted absolute ECE.
Probability 1 belongs to the last bin; empty bins have null statistics. Fewer
than 100 forecasts is flagged as sparse. This assesses the original baseline
probabilities; it does not fit a calibrator using reserved test outcomes.

## Step 68: Supporting scores

`supporting_metrics` reports argmax accuracy, a confusion matrix, class F1, and
macro F1 over all three classes (undefined class F1 = 0). Ties use fixed H/D/A
order. Goal MAE/RMSE average over both team goal errors, using only forecasts
that provide expected goals. The fixture denominator is explicit; frequency
forecasts return null goal metrics. `evaluate` and `summarize_backtest` include
all probability, supporting, and calibration metrics per partition/model.

## Step 69: Persisted forecasts

`python -m backend.forecasting --fixture ID --forecast-at OFFSET_TIMESTAMP
--model poisson --save` generates and saves a canonical regular-time forecast.
Without `--save`, it only prints the forecast. Historical reconstruction requires
`--retrospective`. The same pre-match feature cutoff applies to league training.
Forecasts preserve probabilities, expected goals, forecast/data cutoffs, model,
feature, transform and tracking versions, dataset hash, all training revision
references, full feature snapshots, sample sizes, flags, and explanations.
Confidence is explicitly maximum outcome probability, not calibrated certainty.
Content-derived IDs and canonical revision deduplication make replays stable.

## Step 70: Forecast revisions preserve originals

SQLite triggers prohibit updates/deletes of prediction projections. A replay
of the same forecast remains a no-op. `revise_forecast` saves a new content ID
and an atomic linking event, requiring the same fixture, a later forecast time,
and a reason. Original probabilities, metadata, and snapshots remain unchanged.
These additive triggers also protect existing prediction rows on store opening.

## Step 71: Forecast settlement

`python -m backend.settlement --settled-at OFFSET_TIMESTAMP` scans saved
forecasts and then-known fixture/results. Completed played results settle
regular-time scores into separate events with result/fixture revision references,
actual outcome and metrics. Unknown, unplayed, awarded, future or incomplete
fixtures remain pending. Stable event IDs make repeated settlement a no-op.
Settlement never overwrites probabilities or snapshots. No scheduler is started;
run this command after canonical imports publish new completed results.

## Step 72: Lifecycle events

Settlement also records then-known schedule revisions as `forecast_postponement`,
cancelled/abandoned/awarded results as `forecast_void`, and new result revisions
after settlement as `forecast_result_correction`, linking superseded settlement
IDs. The corrected played result receives its own settlement. Withdrawn completed
status voids previous settlement; later completion may settle again. These
events and `forecast_revision` links are immutable, replay-safe canonical rows.
`forecast_history` supports information cutoffs for inspecting prior states;
the latest settlement or void defines current settlement state. Revisions remain
separate predictions, and all saved predictions are tracked independently.

## Step 73: Five-league forecast reproducibility

`python -m backend.verify_baselines` selects the first retained fixture on/after
October 1, 2023 in each initial top division. It computes each baseline forecast
twice, compares complete JSON, checks every training evidence date and target
exclusion, and writes hashes/probabilities to ignored local output. This performs
retrospective reconstruction without downloads or saved historical predictions.

## Step 74: Reproducible chronological evaluation

`python -m backend.evaluate_baselines --retrospective` evaluates all five initial
leagues with history from July 1, 2022, validation from October 1, 2023, final
test from January 1, 2024, and exclusive end June 1, 2024. These explicit CLI
boundaries may be overridden. Both forecast runs and complete metrics must
reproduce exactly; SHA-256 hashes, all fit records, predictions, outcomes,
skipped targets, and class calibration bins are retained under
`data/derived/baselines/evaluation.json`. Contemporary runs use the same selected
history range with revision queries at each forecast time; insufficient historical
knowledge produces skipped targets and null scores. Scores appear separately
for each model and validation/test partition. See the published verification
report for retained-data measurements and limitations.

## Step 75: Leakage audit and remaining limits

`python -m backend.audit_baselines` audits source revisions for each retained
verification target and writes `data/output/baseline-leakage-audit.json`.
`audit_forecast` independently walks all training and nested feature evidence,
checks target kickoff/date, source competition and club IDs, played result
association, event-day and UTC cutoffs, information and recording eligibility,
and transform fitting boundary/dataset references. Saving a forecast requires
this audit to pass. Future UTC kickoffs are excluded even when the source local
date is earlier. Cancelled, abandoned, in-progress and already-completed targets
cannot receive contemporary forecasts.

Adversarial tests add same-day/future results, extreme later-known corrections,
future UTC timestamps, and tampered evidence/transform boundaries. Contemporary
forecasts and backtest training fits retain their original eligible revisions.
Audit reconstruction explicitly flags that historical availability is unproven.

Both baselines use only played score/outcome training counts. The form, venue,
goal and opposition feature snapshots are preserved for audit, but their richer
derived rates are not fitted predictors in these simple baselines. Identity
transformation is intentional. Missing personnel/tactical data is not fabricated;
advanced models, fitted calibration, registries, scheduling and frontend remain
later milestones. Predictions and tracking target regular time only.

Evaluation labels use the retained result revisions at the selected recording
cutoff. Retrospective fixture schedules, identities and scores may contain later
corrections. The audit proves temporal selection against those retained revisions,
not the provider's unobserved original historical publications. Pin `--recorded-at`
for reproduction across future imports. Lifecycle history includes revision links
for both parent and revised forecasts; settlement requires a then-known fixture.
