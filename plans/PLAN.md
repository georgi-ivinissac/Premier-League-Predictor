# Football Predictor - Development Plan

## Current state

- Steps 1-45 of [MILESTONES.md](MILESTONES.md) establish configuration, historical importing, canonical SQLite schemas, provider identity mappings, dated personnel and club histories, timezone precision, and immutable revisions with provenance. See [canonical data](../docs/canonical-data.md) and [verification](../reports/canonical-verification.md).
- `backend/dataset_import.py` implements registry-based historical importing. `backend/standings.py` calculates dated tables with audited 2023/24 rules and explicit gaps for other seasons. `backend/features.py` builds pre-match form, venue, goals, and opposition features. Steps 1–75 are implemented: frequency/Poisson baselines, chronological splits and daily backtests, metrics/calibration assessment, immutable forecast tracking and settlement, five-league reproducibility, and source-evidence leakage audit. See [baseline contracts](../docs/results-baselines.md), [verification](../reports/baseline-verification.md), and [IMPLEMENTATION_DECISIONS.md](IMPLEMENTATION_DECISIONS.md). Retrospective source reconstruction does not establish historical publication availability.
- OpenFootball is the enabled public-domain source. Football-Data automated imports are disabled after the access audit. [Coverage](../reports/coverage.md), [verification](../reports/verification.md), and [provider requirements](../docs/provider-audit.md) document actual observations and historical/player/manager gaps.
- Milestone 4 implements local rights-confirmed personnel exports with dated coverage, evidence-bearing player/manager/team styles, versioned sporting ratings, and separate arithmetic team means. Full-squad averages require complete dated first-team membership, loan handling and a supported rating or explicit fallback for every player. See [personnel contracts](../docs/personnel-ratings.md) and [verification](../reports/milestone4-verification.md). No detailed remote provider is enabled; real personnel coverage remains unavailable until reviewed exports are supplied.
- Milestones 5 and 6 implement dated tactical/condition features with explicit results-only fallbacks; fixed logistic, gradient-boosting and calibrated goal candidates; validation-only selection and reserved test confirmation; content-addressed registries; immutable forecast snapshots; and calibration, rolling, drift, historical condition/rating/standings analytics. Five-league comparisons reproduce, with real personnel/environmental gaps retained. See [contracts](../docs/tactical-analytics.md) and [measured evidence](../reports/milestones5-6-verification.md).
- Milestone 7 implements dated manager fit, role/depth rankings, evidence-aware transfer feasibility, comparable-transfer market ranges, separate published/estimated/fee fields, dated currency conversions and chronological evaluations. [Contracts](../docs/recruitment-valuations.md) and [synthetic five-league verification](../reports/milestone7-verification.md) retain explicit real personnel/transfer gaps; no real benefit is claimed.
- Milestone 8 steps 158–170 implement a local read-only API and responsive browser views for fixture/results exploration, club history/ratings/styles, conditions, tactical matchups, recruitment, and player profiles/rating history. API coverage and route behavior are documented in [the service contract](../docs/api.md). Remaining milestone 8 settings, filters, deeper player views, and release integration are still pending.
- Milestone 8 steps 171–185 add player suitability/history/value views, browser preferences and filters, local kickoff/time/coverage labels, request states, and verified desktop workflows. See [milestone 8 verification](../reports/milestone8-verification.md). Mobile verification and subsequent release integration remain.

## Target outcome and scope

Build a reproducible Football Predictor covering:

1. Bundesliga (Germany), Premier League (England), La Liga (Spain), Ligue 1 (France), and Serie A (Italy) as the initial top divisions.
2. Historical matches from calendar year 2000 onward wherever available, including the 1999/2000 season where necessary to capture matches played in 2000.
3. Settings to add leagues and competitions without rewriting model code or hard-coding country paths.
4. Each tracked club's history in the division it actually played in, including the Championship, 2. Bundesliga, Serie B, Ligue 2, Spain's second division, and other divisions as needed and available.
5. League and domestic cup fixtures, friendlies, UEFA Champions League, and other relevant continental competitions, including dates and kickoff times.
6. Player, manager, and team playing styles that inform match predictions and explain tactical matchups.
7. Player ratings, team ratings calculated as the average of player ratings, manager-player suitability, potential next transfers, and player valuations.
8. Upcoming match probabilities, historical statistics under different conditions, prediction tracking, and model-performance analytics.
9. A usable frontend and one documented entry point for the complete workflow.

Historical results and detailed player/tactical data may have different coverage. Report earliest available dates and missing fields for every competition and data type; do not imply complete coverage where it is absent.

## Work plan

### 1. Configure competitions, historical coverage, and providers

- Introduce a competition registry with stable IDs, country, division level, season format, historical names, promotion/relegation links, and competition type: league, domestic cup, continental tournament, or friendly.
- Enable the five initial top divisions in configuration. Support additional leagues, divisions, cups, and friendlies through registry entries and provider mappings without changing the prediction pipeline.
- Configure providers, URLs/local paths, credentials, enabled competitions, start year (default 2000), seasons, refresh intervals, cache, and offline mode.
- Track each club's competition membership by season and import its matches from the actual historical division. Handle repeated promotions/relegations rather than assuming today's top-flight clubs have always played there.
- Import sufficient opponent and league context from lower divisions to calculate meaningful standings, form, and opposition strength.
- Define provider interfaces for results, fixtures, match statistics, squads, lineups, player statistics, manager tenures, transfers, contracts, injuries, and valuations. Support optional capabilities and explicit missing data.
- Assess historical result sources such as Football-Data.co.uk and OpenFootball as candidates. Select statistics/player and live-fixture providers after verifying actual competition, season, field, and licensing coverage. Do not assume one provider supplies every field back to 2000.
- Record retrieval time, source URL, content hash, terms reference, parser version, field coverage, and row counts. Retain raw downloads, respect rate limits, use retries, and keep credentials out of source control.
- Define deterministic merging, deduplication, and provider precedence. Preserve conflicting records and produce a conflict report.
- Produce a coverage report by competition, season, and data type, explicitly showing gaps in lower-division results, friendlies, kickoff times, and player/manager data.

**Done when:** configuration enables all five leagues and an additional league, imports follow a promoted/relegated club across divisions, and a coverage report identifies records available since 2000 and known gaps.

### 2. Establish the shared, time-aware data layer

- Define canonical entities for competitions, seasons, clubs, players, managers, venues, fixtures, results, events/statistics, lineups, squad membership, manager tenures, contracts, transfers, ratings, valuations, and predictions.
- Use stable IDs and provider mappings. Normalize historical names and aliases without merging distinct clubs or players with similar names.
- Store club membership, player registrations/loans, and manager appointments with effective start/end dates so historical analysis uses the correct squad, manager, club, and division.
- Store scheduled and actual kickoff in UTC where known, source and venue timezones, timestamp precision, fixture status, and postponement history. Preserve date-only records without inventing kickoff times.
- Include competition/round, venue, neutral-site flag, regular-time score, and separate extra-time and penalty-shootout results. Store optional halftime scores, formations, player minutes, events, and detailed statistics.
- Keep event time and first-known/publication time where available so historical forecasts use only information available at the forecast timestamp.
- Separate raw records, canonical data, derived features, and outputs. Version revisions and retain provenance for imported and derived records.
- Validate identifiers, duplicates, scores, date ranges, squad membership, missing fields, and lineup consistency. Quarantine invalid records with reasons.
- Add focused tests for parsing, historical competition mappings, promotion/relegation, identity resolution, timezones, and standings rules by competition.

**Done when:** a club's historical matches, players, and manager can be queried as of a date with correct division membership, provenance, and missing-data flags.

### 3. Build player, manager, and team playing-style profiles

- Define player positions and tactical roles, with attributes for passing, chance creation, finishing, ball progression, pressing, defending, aerial play, movement, and goalkeeping where relevant and supported.
- Estimate profiles from time-windowed statistics, minutes, roles, and opposition strength. Normalize for position, competition, and era; record sample size, recency, confidence, and whether attributes are observed or inferred.
- Describe manager preferences by tenure: formations, possession, tempo, pressing, defensive line, transitions, width, buildup, and set pieces.
- Describe team styles by season and manager tenure, reflecting appointments, squad changes, and formation changes. Allow styles to evolve.
- Derive tactical matchup features such as pressing versus buildup, aerial attack versus aerial defense, and transition threat versus defensive vulnerability.
- Use style features in prediction models and explain supported influences. Mark sparse profiles as uncertain and provide documented fallbacks where tactical data is unavailable.

**Done when:** dated player, manager, and team profiles support tactical predictions with visible evidence, confidence, and missing-data handling.

### 4. Define player ratings and average-based team ratings

- Define a common player-rating scale (initially 0-100), position-aware components, competition-strength adjustments, rolling windows, and minimum evidence requirements.
- Version ratings by effective date and methodology. Separate sporting quality from market value and retain uncertainty where statistics are sparse.
- Calculate the primary team rating as the unweighted arithmetic mean of all active registered first-team player ratings on the chosen date:
  `team_rating = sum(player_ratings) / number_of_players`.
- Include registered loaned-in players and exclude loaned-out players during their loans. Historical averages use the squad registered at that time.
- Define transparent fallback estimates for unrated players and identify every estimate and its confidence. Do not silently omit unrated players; show the full-squad average as unavailable if no supported fallback exists.
- Optionally display starting-XI and available-squad ratings as separate arithmetic means with explicit membership. Keep the primary full-squad mean visible.
- Use squad average, likely lineup strength, availability, and positional balance as distinct prediction inputs when known before the forecast.

**Done when:** team ratings can be reproduced from dated squads and player ratings, with estimates and lineup/squad differences clearly identified.

### 5. Train predictions using tactics and match conditions

- Predict regular-time home/draw/away probabilities and expected home/away goals first. Treat qualification and extra-time forecasts as separate later targets.
- Build features from information available before each forecast: recent form, home/away performance, opposition strength, goals, available expected-goals statistics, player/team ratings, manager tenure, and tactical matchups.
- Incorporate injuries, suspensions, likely lineups, rotation, and substitution patterns where historically available. Distinguish likely from confirmed lineups.
- Account for competition type, friendlies, domestic/continental commitments, rest days, fixture congestion, travel, venue, neutral grounds, local kickoff time, season phase, and weather/pitch conditions where reliably available.
- Maintain team and manager-tenure statistics under these conditions. Show sample sizes and uncertainty, using pooled estimates where narrow condition combinations contain too few matches.
- Include friendlies and lower-division matches with explicit context and validated weighting. Adjust for league/opponent strength, rotation, and competitive intensity rather than treating every match as equal evidence.
- Handle missing tactical and timing data with fallback features and missing-data indicators; preserve a results-only historical baseline.
- Start with home/draw/away frequency and Poisson baselines, then compare logistic regression, gradient boosting, and calibrated goal models as justified.
- Use chronological train/validation/test splits and rolling backtests. Fit transformations, ratings, and cross-league normalization using past/training data only.
- Store probability distributions, forecast time, data cutoff, model and feature versions, confidence, and explanations.

**Done when:** repeatable forecasts work across all five leagues, use supported tactical/context features, and are evaluated against baselines on time-ordered data without future-information leakage.

### 6. Recommend manager-player fits, transfers, and player values

- Score how well current squad members and external candidates fit each manager's preferred roles and system. Explain strengths, skill gaps, and evidence.
- Identify the best-suited players for each manager/club and rank alternatives by role, accounting for existing squad balance and depth.
- Rank plausible next transfers using tactical fit, predicted contribution, age/development, availability, contract/loan status, estimated fee, wages where available, club budget, positional need, and registration/eligibility rules.
- Separate model recommendations from sourced transfer reports and completed transfers. Show basis, timestamp, feasibility, and uncertainty; suggestions are possibilities rather than confirmed moves.
- Estimate market value for every tracked player using performance, age, position, minutes, league strength, contract duration where known, injury history, and comparable completed transfers. Return a dated range, currency, confidence, and key drivers.
- Keep provider-published values, model-estimated market values, and expected transfer fees separate. Mark values unavailable when evidence is insufficient and record exchange-rate dates for currency conversions.
- Evaluate valuations against later observed fees where available, acknowledging undisclosed fees and selection bias. Evaluate manager fit against subsequent role/performance and transfer rankings against simple baselines.

**Done when:** club/manager views rank suitable players and feasible transfer candidates, and player profiles show explainable dated values or explicit data gaps.

### 7. Add model selection, tracking, and analytics

- Use log loss and Brier score as primary probability metrics, with accuracy, macro F1, goal error, and calibration as supporting measures.
- Compare results by league, season, division transitions, competition type, manager changes, confidence band, and data coverage. Measure whether tactical, rating, and condition features improve baseline performance.
- Select models on validation results and reserve the final test period for final confirmation. Maintain versioned model, feature, and evaluation dataset registries.
- Preserve original forecasts and feature snapshots. Settle completed fixtures automatically, keeping forecast revisions, postponements, void predictions, and source corrections as separate versioned records/events.
- Report rolling performance, drift, calibration, standings, player/team rating changes, and historical team statistics under supported conditions.

**Done when:** forecasts remain auditable after results arrive and reproducible reports explain performance and limitations across competitions.

### 8. Create the frontend and service boundary

- Expose a stable API/service contract for fixtures, forecasts, standings, profiles, ratings, manager-player fit, transfer candidates, values, and analytics.
- Provide league/season browsing, upcoming predictions, historical results since 2000 where available, and club histories spanning top and lower divisions.
- Add club pages with squads and average ratings, manager/style history, condition-based statistics, tactical matchups, and suggested transfers.
- Add player pages with role/style, rating history, manager suitability, club history, and estimated/published valuations with dates and confidence.
- Provide settings for enabling additional leagues, competition types, historical ranges, and refresh preferences. Report unsupported provider coverage explicitly.
- Filter by competition, season, club, manager tenure, date range, and conditions. Display kickoff in the user's timezone and flag date-only fixtures.
- Distinguish forecasts, confirmed results, recommendations, and estimates. Show freshness, sources, missing coverage, and loading/empty/error states.
- Make the initial frontend responsive for desktop and mobile.

**Done when:** users can explore all five leagues, trace historical club records, inspect prediction evidence, and review recruitment, valuations, and coverage.

### 9. Converge into one runnable application

- Add a top-level command with subcommands for `import`, `profiles`, `rate`, `train`, `predict`, `settle`, `recruit`, `value`, `analytics`, and `serve`.
- Keep stages independently callable and define a default workflow respecting dependencies, cached data, refresh settings, and trained-model availability.
- Centralize configuration and organize raw data, canonical storage, features, models, prediction history, recruitment/value outputs, and frontend/API artifacts.
- Add structured logs, deterministic runs where possible, incremental imports, scheduled refreshes, and actionable failures. Estimate storage/API costs before enabling extensive historical event-level imports.
- Update project-facing naming and README to Football Predictor during implementation, with setup, provider requirements, coverage, startup, and troubleshooting guidance.
- Add an end-to-end fixture covering import through prediction settlement and service output, plus representative multi-league recruitment and rating checks.

**Done when:** a fresh checkout runs from one documented entry point and outputs are traceable to configuration, data, and model versions.

## Suggested implementation order

1. Competition/provider configuration, coverage audit since 2000, and five-league results import with historical lower-division membership.
2. Canonical schemas, identities, timestamps, validation, and standings.
3. Results-only prediction baselines, chronological evaluation, and tracking.
4. Player/squad data, manager tenures, style profiles, and average team ratings.
5. Tactical and condition-aware forecasts, including cups, friendlies, and Europe.
6. Model comparison, calibration, registry, and historical analytics.
7. Manager-player suitability, transfer ranking, and valuation models.
8. Service boundary, frontend views, configurable league settings, and filters.
9. Unified runner, documentation, refresh scheduling, and end-to-end verification.

## Cross-cutting requirements

- Never use future results, later transfers, revised ratings, or post-match statistics as though they were known before a historical forecast.
- Preserve raw data, provenance, original forecasts, and dated entity histories.
- Version schemas, profiles, ratings, features, models, and evaluation datasets.
- Respect provider licensing, access terms, and redistribution limits.
- Treat missing data, sparse samples, and uncertain estimates explicitly.
- Keep the primary team rating an arithmetic average of dated player ratings.
- Compare new prediction features and recruitment recommendations against meaningful baselines.
- Test data boundaries and material temporal/aggregation rules. Keep generated artifacts out of source control unless intentional fixtures or release outputs.

## First concrete milestone

Create the competition registry and provider configuration for the five initial leagues, audit coverage since 2000, and import historical results with a promoted/relegated club example. Establish canonical club/competition/fixture schemas, provenance, validation, and a chronological baseline evaluation. Publish coverage gaps and player/manager/provider requirements for the next milestone before promising complete historical tactical or valuation data.
