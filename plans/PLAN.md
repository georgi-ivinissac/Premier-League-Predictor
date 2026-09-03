# Premier League Predictor - Development Plan

## Current state

- `backend/dataset_import.py` loads local OpenFootball-style match files when a
  dataset is available.
- `backend/standings.py` calculates season and aggregate tables and writes
  `data/standings.xlsx`.
- The project does not yet have a prediction model, model evaluation workflow,
  prediction tracking, analytics, frontend, or one command that runs the full
  product.

## Target outcome

Build one reproducible application that can:

1. Import and validate historical match data.
2. Train and compare several prediction models without leaking future results.
3. Generate predictions for upcoming fixtures.
4. Track predictions against completed results.
5. Report model and prediction performance over time.
6. Present the results in a usable frontend.
7. Run the complete workflow from one documented entry point.

## Work plan

### 1. Make data sources configurable

- Replace the hard-coded `data/england` path with a configuration file and
  environment-variable overrides. At minimum configure source name, source
  URL or local path, competitions, seasons, cache directory, and refresh mode.
- Define a provider interface with operations for historical results, upcoming
  fixtures, and optional team or match statistics. Each provider must return
  the canonical match schema rather than leaking its raw format into the model.
- Implement the following providers in this order:
  - **Football-Data.co.uk CSV:** broad free historical coverage for England,
    including full-time and half-time results, match statistics, and odds.
    Use this as the first alternative for bulk historical training data.
  - **OpenFootball / football.json:** open structured fixtures and results for
    English leagues, with raw Football.TXT sources and generated JSON. Keep it
    as the compatible local-file provider and a useful fallback for current
    fixtures.
  - **FiveThirtyEight Soccer SPI:** optional enrichment source for historical
    team ratings, pre-match probabilities, projected scores, and expected goals
    in its match files. Treat it as auxiliary data, not the ground-truth result
    source, and verify freshness before relying on it.
  - **A live football API:** optional provider for upcoming fixtures and near
    real-time results. Keep credentials in environment variables, respect rate
    limits, and confirm the provider's redistribution and commercial terms
    before using it in the frontend.
- Add a source registry that records provider name, retrieval timestamp, source
  URL, content hash, license or terms reference, parser version, and row counts.
- Cache downloads locally, use timeouts and retries, and support an offline mode
  that uses the last verified cache.
- Add deterministic merge and deduplication rules for records received from
  multiple providers. Prefer an explicitly selected primary source and retain
  conflicting raw records for review instead of silently choosing one.
- Add a source comparison report covering coverage by season and competition,
  missing or conflicting results, team-name differences, score differences, and
  date completeness.

**Done when:** changing one configuration value selects a different provider,
the same canonical output is produced from local or downloaded data, and every
record can be traced back to its source and retrieval metadata.

### 2. Establish the shared data layer

- Define a canonical match schema with season, competition, date or sequence,
  home team, away team, full-time result, and optional half-time fields.
- Add stable identifiers for matches and normalized team names.
- Keep raw imported data separate from derived features, predictions, and
  evaluation results.
- Add validation for malformed rows, duplicate matches, missing teams, invalid
  scores, and incomplete fixtures.
- Add focused tests for parsing, competition mapping, team normalization, and
  standings calculations.

**Done when:** importing the dataset produces a validated, reproducible table
and reports rejected or incomplete records without silently losing them.

### 3. Continue developing the prediction model

- Define the prediction target: match outcome (`home`, `draw`, `away`) and,
  where useful, expected home and away goals.
- Build leakage-safe features using only information available before kickoff:
  recent form, home and away strength, goals for and against, points per game,
  head-to-head history where statistically useful, and rest or fixture context
  when available.
- Create chronological train, validation, and test splits by season or match
  date. Do not use random splits for the primary evaluation.
- Implement a baseline first, such as historical home/draw/away frequencies or
  a simple Poisson model.
- Add candidate models incrementally, for example multinomial logistic
  regression, gradient boosting, and a calibrated goal model.
- Produce probabilities, not only a single predicted label, and record the
  model version and feature configuration with every prediction.

**Done when:** a repeatable training command produces versioned model artifacts
and an evaluation report against a time-ordered holdout set.

### 4. Add model selection and analytics

- Define primary metrics before comparing models: multiclass log loss and
  Brier score for probability quality, plus accuracy and macro F1 as supporting
  metrics.
- Compare models across seasons, competitions, and confidence bands rather than
  relying only on one overall score.
- Add calibration analysis and a naive baseline comparison.
- Select the production model using validation performance; reserve the final
  test period for one-time confirmation.
- Store training metadata, metrics, feature versions, and the selected model in
  a machine-readable registry.
- Generate analytics for model drift, performance by outcome, recent form, and
  prediction confidence.

**Done when:** model selection is reproducible, the chosen model is justified by
stored metrics, and analytics can be regenerated from tracked data.

### 5. Build prediction tracking

- Add a prediction record containing fixture ID, creation time, model version,
  probabilities, predicted outcome, and feature snapshot or feature version.
- Add a result-matching process that joins completed fixtures to predictions
  without overwriting the original forecast.
- Track settled and unsettled predictions separately.
- Record corrections or data revisions as new events, preserving an audit trail.
- Expose rolling and season-to-date performance, including calibration and
  accuracy by confidence band.

**Done when:** a prediction made before a fixture remains unchanged after the
result arrives and its evaluation appears automatically in the reports.

### 6. Create the frontend

- Choose a small initial scope: upcoming fixtures and probabilities, recent
  prediction results, standings, and model-performance analytics.
- Build the frontend against a stable service or generated API contract rather
  than reading internal model files directly.
- Include clear states for loading, no fixtures, unavailable predictions,
  unplayed fixtures, and data refresh failures.
- Show probability values and timestamps so users can distinguish forecasts from
  confirmed results.
- Add filters for competition, season, date range, and model where relevant.
- Make the first release responsive and usable on desktop and mobile.

**Done when:** a user can open the app, find upcoming predictions, inspect why
the displayed data is current, and review historical performance.

### 7. Converge into one runnable application

- Introduce one top-level entry point, such as `app.py` or a package command,
  with explicit subcommands for `import`, `train`, `predict`, `settle`,
  `analytics`, and `serve`.
- Keep each stage callable independently for development and scheduled jobs,
  while making the default command run the complete safe workflow.
- Centralize configuration for dataset paths, storage paths, model selection,
  season range, and server settings.
- Make outputs deterministic where possible and write structured logs for each
  stage.
- Define a clean storage layout for raw data, processed data, model artifacts,
  prediction history, analytics, and frontend/API output.
- Update `README.md` with installation, one-command startup, development
  commands, and troubleshooting.

**Done when:** a fresh checkout can be configured and run from one documented
command, and a failure identifies the stage that needs attention.

## Suggested implementation order

1. Configurable providers, source registry, and source comparison.
2. Shared schema, validation, and tests.
3. Baseline model and chronological evaluation.
4. Prediction storage and result settlement.
5. Model comparison, registry, and analytics.
6. API or service boundary.
7. Frontend views and filters.
8. Unified entry point, documentation, and end-to-end tests.

## Cross-cutting requirements

- Never train on a fixture's final result or features derived from the future.
- Preserve raw source data and original prediction records.
- Version models, feature definitions, and evaluation datasets.
- Prefer probability calibration and proper scoring rules over accuracy alone.
- Add tests at every data boundary and one end-to-end test for the full run.
- Keep generated files out of source control unless they are intentional
  fixtures or release artifacts.

## First concrete milestone

Create the source configuration and provider interface, then establish the
canonical match and prediction data structures, add validation tests, and
implement a baseline chronological evaluation. This establishes the contracts
that the tracker, analytics layer, frontend, and unified runner will all depend
on.