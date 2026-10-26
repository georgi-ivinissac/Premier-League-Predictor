# Football Predictor

The project is expanding into the multi-league Football Predictor described in [the development plan](plans/PLAN.md). [The milestone checklist](plans/MILESTONES.md) tracks delivery.

Steps 1-75 provide historical imports, a versioned canonical store, validation/quarantine, dated queries, standings, pre-match results features, frequency and Poisson forecasts, chronological evaluation, and immutable forecast tracking/settlement. See [implementation decisions](plans/IMPLEMENTATION_DECISIONS.md), [canonical data](docs/canonical-data.md), [historical standings](docs/historical-standings.md), [results features](docs/result-features.md), and [baseline contracts](docs/results-baselines.md). [Baseline verification](reports/baseline-verification.md) publishes reproducible five-league forecasts, measured retrospective evaluations, and the leakage audit. Shipped standings rules are audited for 2023/24; other seasons explicitly flag missing rules. Imported player/manager histories remain unavailable.

Milestone 4 adds local personnel export imports, dated player/manager/team styles,
versioned sporting ratings and separate full-squad, starting-XI and available-squad
arithmetic averages. [Personnel contracts](docs/personnel-ratings.md) describe input
formats, cutoffs, confidence and fallback rules; [verification](reports/milestone4-verification.md)
records acceptance evidence. No detailed remote provider is enabled. Real personnel
coverage remains unavailable until reviewed exports are supplied; synthetic tests
do not establish real player coverage or measured predictive quality.

## Run and validate

Use Python 3.14 (the validated version) from the project root. Install the pinned numerical and timezone dependencies in a local environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m backend.config
python -m unittest discover -s tests -v
python -m backend.dataset_import
python -m backend.dataset_import --offline
python -m backend.canonical_import
python -m backend.standings --competition eng-premier-league --season 2023 --as-of 2024-05-20 --final --adjustments config/standings-adjustments.json
python -m backend.verify_milestone2 --adjustments config/standings-adjustments.json
python -m backend.forecasting --fixture match-2f765f385a046767db856626 --forecast-at 2023-10-01T00:00:00Z --model poisson --retrospective
python -m backend.verify_baselines
python -m backend.evaluate_baselines --retrospective
python -m backend.audit_baselines
python -m backend.dataset_import --competitions eng-premier-league eng-championship --seasons 1999 2023
```

Configuration validation prints a safe summary without downloading data. The default online import attempts all configured seasons and enabled competitions, including lower-division opponents. Public-domain OpenFootball files download sequentially with request spacing and bounded retries. Completed results are imported; structured fixtures remain later work. The legacy `python backend/dataset_import.py` invocation also works.

For a fresh checkout, start with `python -m backend --help`, then validate the central settings and run the tests:

```powershell
python -m backend --help
python -m backend.config
python -m unittest discover -s tests -v
```

Set `offline: true` or pass `--offline` to prohibit all network requests. Offline runs read retained, hash-verified cache entries, label stale data, and report absent or corrupt entries. A run with no imported results exits with code 1; invalid settings or unwritable output paths exit with code 2. Partial coverage still produces reports and must be reviewed.

## Unified application and startup

`python -m backend` lists the available commands; it is safe and does not start a download. `python -m backend run` prints the default stage order without side effects. To execute an offline incremental import and canonical promotion:

```powershell
python -m backend run --execute --offline --incremental
```

For online imports, inspect the request/storage/cost estimate first, then explicitly confirm source requests:

```powershell
python -m backend estimate
python -m backend run --execute --confirm-import --incremental
```

The workflow order is import, canonical promotion, optional model training, optional prediction, optional settlement, then optional service startup. Run analytics as its own stage after the data it needs is available. Add `--train` to train only when verified model artifacts are missing; use `--force-train` to retrain. Prediction requires both `--fixture ID` and `--forecast-at TIMESTAMP`; settlement requires `--settled-at TIMESTAMP`. Every completed run writes a manifest under `data/derived/application-runs/`; `--manifest PATH` selects another location. The manifest records the settings-file hash, import run and source hashes, canonical database hash, registered model IDs, and forecast model/feature/dataset versions where applicable. Existing stage CLIs are also exposed as `import`, `profiles`, `rate`, `train`, `predict`, `settle`, `recruit`, `value`, `analytics`, and `serve`.

Scheduled refreshes run incrementally inside the current process and use configured provider refresh intervals unless overridden:

```powershell
python -m backend schedule --runs 3 --interval-seconds 86400 --offline
```

Stop an unbounded schedule with Ctrl+C. This command does not install an operating-system task or service.

## Baseline forecasts and tracking

Forecasts default to contemporary information cutoffs. Supply a known scheduled canonical fixture and a timestamp before kickoff: `python -m backend.forecasting --fixture ID --forecast-at OFFSET_TIMESTAMP --model poisson --save`. Use `--model frequency` for the smoothed league outcome baseline. Omitting `--save` prints a forecast without saving a prediction. Forecasts include source revisions, feature snapshots, versions, cutoffs, probabilities, expected goals where supported, explanations, and named confidence semantics.

Historical sources were observed in 2026. Use explicit `--retrospective` to reconstruct earlier match-date features; this does not establish what was known at the historical forecast time. All same-day results are excluded. `--recorded-at` freezes recording eligibility across subsequent imports. Both baselines need at least 30 eligible league results and flag sparse club histories.

After completed results arrive in the canonical store, run `python -m backend.settlement --settled-at OFFSET_TIMESTAMP`. It appends settlement, postponement, void, and result-correction events while preserving original forecasts. Forecast revisions use `backend.forecasting.revise_forecast`; originals and lifecycle events are immutable. These stage commands run independently and do not start a scheduler.

`backend.evaluate_baselines` exposes history/validation/test boundaries and competition selection. Default retrospective verification uses 2022/23 training history, October–December 2023 validation, and January–May 2024 final test, with daily expanding refits. Evaluation JSON is saved under `data/derived/baselines/`; forecast verification and leakage evidence go under `data/output/`. Generated artifacts remain ignored; measured summaries are published in the verification report. Contextual prediction models, calibration, selection, registries and analytics are implemented in milestones 5 and 6.

## Contextual models and analytics

Milestones 5 and 6 add dated tactical and condition inputs, explicit results-only
fallbacks, chronological model selection, fitted goal calibration, immutable
registries and performance analytics. Install the updated pinned requirements, then:

```powershell
python -m backend.train_context --retrospective
python -m backend.verify_context --verify-artifacts
python -m backend.historical_analytics --database data/canonical/football.sqlite --kind ratings --as-of 2026-10-09
```

The training command freezes candidates before validation, selects by validation
log loss/Brier, and confirms the choice on the reserved final test period. Results,
datasets and registries are saved under `data/derived/context/`. Use the selected
registry model ID with `backend.context_forecasting` to create/save new forecasts;
settlement uses the existing command. Full commands, condition observation contracts,
and limitations are in [tactical analytics](docs/tactical-analytics.md).

All five league evaluations reproduce. Retained results do not contain real tactical,
player-rating or environmental evidence; those feature contributions remain unproven.
Measured condition contributions vary by league. See [the verification report](reports/milestones5-6-verification.md).

## Local web service

Start the read-only API and responsive browser UI from the project root:

```powershell
python -m backend.serve
```

The default address is `http://127.0.0.1:8000`; the default database is
`data/canonical/football.sqlite`. Use `--database`, `--host`, or `--port` to
select another local instance. The UI browses competitions and seasons,
upcoming saved forecasts, historical results, club histories and ratings,
manager styles, conditions, tactical matchups, transfer suggestions, and
player styles/rating history. Empty or unsupported evidence is labelled. The
service does not create forecasts or mutate canonical data. See the
[API contract and route reference](docs/api.md).

## Personnel profiles and ratings

Seed canonical identities and import a rights-confirmed local export. These stages
run independently and print evidence-bearing JSON; `--save` preserves snapshots:

```powershell
python -m backend.personnel_import --database data/canonical/football.sqlite --export personnel-export.json
python -m backend.profiles --database data/canonical/football.sqlite --kind player --subject PLAYER_ID --as-of 2026-10-09 --known-at 2026-10-09T12:00:00Z --save
python -m backend.ratings --database data/canonical/football.sqlite --kind club --subject CLUB_ID --as-of 2026-10-09 --known-at 2026-10-09T12:00:00Z --save
```

Use `--kind manager` or `club` for other styles, `--kind player` for individual
ratings, and `--fixture ID` for a separate lineup mean. Inputs exclude the rating
day and later-known revisions. Unknown publication times use retrieval times.
Incomplete squad coverage or an unsupported missing player rating produces an
unavailable primary mean, preserving every member. Availability needs its own
complete dated coverage. See [the export format](docs/personnel-ratings.md).

## Configuration

- `config/competitions.json` defines stable IDs, country, division, season format, historical names, competition type, and reciprocal division links. It registers the five initial top divisions, their second divisions, and England's League One and League Two.
- `config/settings.json` selects competitions, providers, historical years, offline mode, separate raw/canonical/derived/report directories, cache settings, aliases, and tracked clubs. All twelve registered competitions are enabled.
- `config/standings-rules.json` declares dated standings criteria; `config/standings-adjustments.json` contains sourced 2023/24 Premier League point changes.

### Provider requirements and coverage

The configured OpenFootball adapter supplies public-domain text results for the twelve enabled divisions. It requires no API key. Football-Data.co.uk mappings remain disabled because access terms have not been approved; restricted or unreviewed providers are not fetched, even from cache. See the [provider audit](docs/provider-audit.md) before enabling another source.

The enabled coverage is results-focused and date-bounded by `historical.start_year` and `end_year`. Imports include observed lower-division opponents, but do not claim exact registration dates, complete competition archives, or event-level match data. No detailed remote player or manager provider is enabled; dated personnel features need reviewed local exports with confirmed rights.

Run `python -m backend estimate` before an online workflow. It counts configured source locations and maximum retry attempts, estimates raw storage from the largest retained raw response when a sample exists, and calculates request costs only for providers with `cost_per_1000_requests` and `cost_currency` configured. Unpriced providers and currency-conversion gaps are reported as unknown, never assumed to be free. Event-level historical imports are not currently supported.

Paths resolve relative to the settings file. Copy settings to `config/settings.local.json` for private overrides:

```powershell
python -m backend.config --config config/settings.local.json
python -m backend.dataset_import --config config/settings.local.json
```

To add a league, add a unique registry entry, add its provider mapping, and include its ID in `enabled_competitions`. Registry types include `league`, `domestic_cup`, `continental`, and `friendly`; the initial adapters import autumn/spring league results only. Registry season formats are `autumn_spring` and `calendar_year`. Adding a mapping does not establish historical coverage.

The enabled `openfootball` provider maps all twelve divisions to public-domain text datasets. `season_paths` overrides a mapping's default `paths` for a particular starting year, as used for England's 1999/2000 archive. All candidate files are checked so disagreements remain visible. The optional `local-openfootball` provider preserves the legacy England directory and filename aliases; enable it after supplying local files.

Football-Data.co.uk CSV mappings remain as references but are disabled with a `restricted` policy after the terms audit. Restricted and unreviewed providers cannot be imported, including from cache. See [the provider audit](docs/provider-audit.md) for licensing, access findings, and missing player/manager requirements.

Providers define a nonnegative `priority`; lower values win overlapping records, followed by provider ID, source path, and row order for deterministic ties. Selection uses a whole source record. Identical observations deduplicate into one result with all provenance retained. Differing scores, halftime scores, or kickoff fields produce a conflict report.

`club_aliases` defines explicit country-scoped historical names. `tracked_clubs` selects history reports; imports retain every opponent's matches in enabled leagues. Membership reflects observed league appearances, not exact registration dates or today's top-flight club list. Only consecutive observed seasons produce division-change evidence; gaps and ambiguous seasons remain explicit.

## Historical range, caching, and retries

`historical.start_year` defaults to 2000 if omitted. `end_year: null` means the current calendar year. Bounds are inclusive and filter individual match dates. Autumn/spring ranges beginning in 2000 include 1999/2000 download candidates but retain only matches played from 2000 onward.

`cache.enabled` controls online cache reuse. Shipped settings use `../data/cache` and a TTL of 86,400 seconds. Each provider separately configures `refresh_seconds.results`, initially 86,400 seconds. Freshness uses the shorter interval. Offline mode can replay stale entries. Raw retention remains enabled even when online cache reuse is disabled.

Each provider configures positive integers for `min_request_interval_seconds`, `max_attempts`, and `timeout_seconds`. Retries handle HTTP 429, transient 5xx, and network failures. `Retry-After` seconds or HTTP dates extend backoff. Delays over 60 seconds defer a source with a retry timestamp. HTTP 404 is cached without retry. Refresh settings are applied when imports run; no automatic scheduler is started.

## Outputs

Each run stages a separate `data/derived/imports/runs/<run_id>/` directory. `data/derived/imports/latest.json` selects the latest run; published reports also appear under `data/output/imports/<run_id>/`. A subset run becomes latest too, so check the scope in `run.json`. Older `data/imports` runs remain retained.

- `matches.jsonl`: dated, merged results with stable match/club IDs, source observations, and missing-field flags.
- `memberships.json` and `tracked_clubs.json`: season/division observations, opponents, history gaps, ambiguity, and transitions.
- `provenance.json`: retrieval time, source, content hash, raw path, terms reference, parser version, row counts, field coverage, and freshness.
- `conflicts.json`: selected source and all differing observations.
- `quarantine.json`: rejected source rows and reasons.
- `coverage.json` and `coverage.md`: competition/season/data-type observations and gaps.
- `run.json`: parser version, settings, counts, provider precedence, and import scope.

Raw bytes are retained under `data/raw/<provider>/<sha256>.raw` with append-only retrieval logs. Cache manifests live under `data/cache`. Generated storage is ignored by Git. [The published coverage snapshot](reports/coverage.md) summarizes imported coverage.

Canonical promotion writes `data/canonical/football.sqlite` from the latest retained import, without downloading data. It preserves IDs, source evidence, rounds, date precision, and observed membership boundaries. Run it again to replay without duplicate revisions. See [canonical verification](reports/canonical-verification.md).

Promotion validates staged matches against retained raw rows, rolls back bad records, and publishes timestamped validation/quarantine reports under `data/output/canonical/`. It exits 1 for partial promotion requiring review. Standings save reproducible JSON snapshots in `data/derived/standings/` and publish CSV plus flags in `data/output/standings/`. [Milestone 2 verification](reports/milestone2-verification.md) records real-data checks.

Known source timezones convert to UTC in the canonical store. The current text source's timezone convention remains unverified, so its local clocks retain null UTC by default; optional evidenced declarations are documented in [canonical data](docs/canonical-data.md). Unknown times are not inherited from preceding matches. Text year inference handles delayed seasons ending in July/August. Date-only records remain date-only.

## Credentials

The enabled public text and optional local providers require no credentials. `credential_env` maps credential names to process environment variable names, for example:

```json
"credential_env": {"api_key": "FOOTBALL_PROVIDER_API_KEY"}
```

`provider.credentials()` resolves the environment on demand and rejects absent or blank required values. Its returned object hides values in its representation; `.values` is for an adapter that implements the provider's documented authentication protocol. Current public HTTP adapters reject configured credentials as unsupported authentication rather than guessing a scheme. The configuration CLI never prints secret values.

Environment files and local overrides are ignored by Git. Environment files are not automatically loaded. Keep secrets out of JSON and URLs.

## Recruitment and valuations

Milestone 7 adds dated manager/squad suitability, role alternatives and depth,
transfer feasibility, comparable-transfer market ranges and later-outcome evaluation.
Published values, estimated market values and expected fees remain separate.
Missing preferences, eligibility, budgets, wages or comparable evidence are explicit.
Reviewed local exports are required; real recruitment and valuation benefit remains
unmeasured. See [contracts and runnable commands](docs/recruitment-valuations.md)
and [five-league synthetic acceptance](reports/milestone7-verification.md).

```powershell
python -m backend.recruitment --database data/canonical/football.sqlite --club CLUB --manager MANAGER --candidates PLAYER1 PLAYER2 --as-of 2026-10-10 --known-at 2026-10-10T00:00:00Z --save
python -m backend.valuations --database data/canonical/football.sqlite --all --as-of 2026-10-10 --known-at 2026-10-10T00:00:00Z --currency EUR --save
python -m backend.recruitment_evaluation --database data/canonical/football.sqlite --evaluated-at 2026-10-10T00:00:00Z
```

## Troubleshooting

- **A package or import is missing:** activate the project environment and run `python -m pip install -r requirements.txt` from the repository root. Confirm that `python --version` reports Python 3.14.
- **Settings fail validation:** run `python -m backend.config --config config/settings.json`. Paths resolve relative to the settings file; keep local overrides in the ignored `config/*.local.json` files.
- **An offline import has missing or corrupt cache entries:** offline mode never uses the network. Review the staged coverage report, then run `python -m backend estimate` before choosing whether to enable an online refresh.
- **An import produced no matches or partial coverage:** inspect `data/derived/imports/latest.json` and its run's `coverage.md`, `conflicts.json`, and `quarantine.json`. Check the selected competitions, years, provider mappings, and access policy rather than assuming coverage.
- **Prediction cannot find its fixture or has sparse evidence:** promote imported results to the canonical database, use a scheduled fixture ID, and provide a valid timestamp before kickoff. The forecast's flags explain unsupported or sparse histories.
- **Training is unexpectedly skipped:** the workflow reuses verified registry models. Use `--force-train` only when an intentional retraining is needed.
- **The web service cannot bind its address:** choose another available port with `python -m backend serve --port 8001`. The default host is loopback-only (`127.0.0.1`).
- **Provider costs or storage are unknown:** configure a provider rate card before relying on a currency total. Storage estimates are projections from retained raw responses and exclude derived data and SQLite index overhead.

Workflow failures include a stage-specific message and a suggested next check. For source licensing, missing coverage, or evaluation limits, see the linked provider audit and verification reports before interpreting a result as complete.
