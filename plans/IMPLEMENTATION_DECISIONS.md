# Implementation decisions

## Steps 57–60: Pre-match results features

Build results features directly from eligible canonical revisions, with mandatory forecast timestamps and independent recording cutoffs. Default contemporary queries require the target fixture and source results to have been known by forecast time. Explicit retrospective mode is separately labelled; it supports 2026-source reconstruction without asserting historical source availability.

Conservatively exclude all same-day results, target/future outcomes, awarded decisions, knockout rounds, and extra-time/shootouts. Use the target league across season boundaries, with configurable latest-N windows and source-revision evidence. Keep fixed 3/1/0 form indices separate from official league points/sanctions. Venue windows filter before selecting the latest N; neutral fixtures stay out of home/away splits. Goal features use actual sample denominators and null halftime averages whenever coverage is incomplete.

Estimate opposition strength from each opponent's independent prior league results at the target forecast cutoff, excluding matches against the subject club. Weight recent-opponent aggregates by encounters, disclose coverage, and withhold incomplete aggregate estimates. Do not invent cross-division weights or claim calibrated ratings. Tests and real-source samples establish the implemented cutoff contracts; broader backtest and leakage audits remain later steps.

See [feature contracts](../docs/result-features.md) and [verification](../reports/results-feature-verification.md).

## Steps 46–56: Validated histories and competition standings

Separate raw, canonical, derived, published-output, and cache storage. Retain `output_directory` as the compatible setting name for staged imports, now under `data/derived/imports`; publish reports under `data/output`. Preserve earlier local import runs rather than moving or deleting audit evidence.

Validate staged records against reparsed, hash-verified source rows, explicit identities, provider policies, competition/season scope, and strict score types. Quarantine invalid records with original content, hashes, codes, and reasons. Use per-record savepoints and clear rolled-back identity caches; derive memberships only from accepted rows. Version promotion attempts' reports independently and return a review-required CLI status for partial promotions.

Select historical revisions before applying payload filters. Keep match-date, first-known/observation, and database-recording cutoffs separate. Query squads and manager tenures with exclusive end dates; do not invent personnel or first-known timestamps for the results-only real import. Synthetic tests establish these contracts; real-date queries explicitly flag missing squads and managers.

Replace the standings script with canonical season tables and JSON/CSV artifacts. Preserve its home/away, halftime, and per-game statistics, with nulls when halftime coverage is incomplete. Use sourced, exact-season rule profiles for 2023/24 rather than projecting present rules across the full imported history. Unknown rules withhold points/ranks. Ties remain joint unless an applicable criterion resolves them; incomplete head-to-head, missing fair play, neutral playoffs, and Serie A playoff outcomes remain explicit. Qualification boundaries can be supplied when supported by season/cup outcomes. Canonical events represent dated sanctions and appeal deltas, with separate adjustment-review coverage.

Verify all five initial leagues' complete 2023/24 regular-season tables, the official Premier League final points/order including deductions, Leicester's dated division history, and retrospective versus contemporary source availability. Serie A's final cutoff includes the June 2 postponed match. See [query/rule contracts](../docs/historical-standings.md) and [verification evidence](../reports/milestone2-verification.md).

## Steps 27-45: Canonical records and dated history

Use SQLite schema version 1 with foreign keys, atomic writes, current entity projections, and append-only revision/observation ledgers. The canonical layer consumes retained imports without network access. Content hashes, source rows, retrieval times, parser/converter versions, all selected-source observations, and configuration snapshots remain available in provenance. Identical replays add no revisions.

Preserve the importer's canonical IDs and explicit aliases. Provider mappings distinguish native IDs from source names and derived fixture keys. Reject silent identity reassignment and ambiguous name matches. Date-based source keys cannot independently establish identity across corrections that change dates or teams; stable provider IDs or explicit identity decisions are needed.

Use inclusive start and exclusive end dates for club membership, registrations, loans, manager tenures, and contracts. Imported club memberships retain observed appearance boundaries rather than claiming exact registrations. Paired loan records support squad exclusion at the owning club and inclusion at the borrowing club.

Separate event, first-known, observation, and recording timestamps. Keep unknown first-known timestamps null and use source observation time conservatively in historical knowledge queries. Apply relationship filters to historical snapshots, not today's rows. This prevents later corrections from changing earlier as-of queries.

Normalize clocks only with verified source zones, preserve date-only precision, and retain source/venue zones independently. Add pinned `tzdata` for Windows and use Python 3.9+ `zoneinfo` with DST ambiguity/gap checks. OpenFootball's source timezone convention remains unverified; default imported clocks stay unresolved. Do not assign a country-based timezone or an actual kickoff instant from a scheduled clock.

Keep fixture IDs through explicit postponements and store old/new schedule events. Store regular-time, additional extra-time, and shootout goals separately; unknown values remain null. The canonical audit exposed text annotations that the prior parser misread as clubs. Parser `results-v4` correctly interprets supported modern/classic extra-time and shootout syntax and awarded scores, and rejects unsupported score annotations. Re-import retained raw files offline and rebuild the canonical store; retain the pre-release verification databases locally as archives. Awarded results are marked separately and do not imply an actual played date.

Preserve text round headings and unknown neutral-site flags. Player/manager and analysis schemas support future adapters, but this results-only promotion does not fabricate their data. Broader validation, standings, and the remaining milestone acceptance checks are still pending. Avoid rewriting identical projections on replay and use a bounded 64 MiB SQLite page cache; retain club identity observations once per raw source while preserving every fixture/result source row.

See [canonical data contracts](../docs/canonical-data.md) and [verification evidence](../reports/canonical-verification.md).

## Steps 1-2: Replace the legacy importer and standings scripts

The working tree already deleted `backend/dataset_import.py` and `backend/standings.py` before implementation of steps 1-10. The decision was to replace both scripts rather than restore the England-only implementations. Steps 11-26 now supply the replacement importer; competition-aware standings remain planned for milestone 2.

The old importer scans one hard-coded England directory and parses scores without retaining match dates. That cannot support configurable multi-league histories or date-aware forecasts. Its modern/classic score formats and local filename aliases remain useful compatibility requirements for the replacement.

The old standings script depends on that importer, hard-codes four English divisions, and applies one points/tiebreak ordering. Replace it with canonical, competition-aware standings during milestone 2. Preserve the documented English workbook columns and halftime handling where applicable; verify legacy parsing and aggregation behavior through fixtures when the replacements are implemented.

The replacement importer consumes the competition registry, provider mappings, historical range, cache settings, and refresh intervals introduced in steps 3-10. Public HTTP adapters reject configured credentials until a documented authentication scheme is implemented. The replacement standings code should consume canonical competition IDs and dated results.

## Steps 3-10: Configuration foundation

- Use source-controlled JSON and standard-library Python validation; no runtime dependency installation is needed for configuration.
- Keep stable competition IDs independent of display names and provider codes. Historical names are aliases, not a claim of dated identity resolution.
- Register the five initial top divisions, their second divisions, and England's League One and League Two. Division links describe adjacent registered competitions, not individual clubs' promotion events. An empty link means no further registered division, not an assertion that relegation cannot occur.
- Store country codes as ISO two-letter codes; English competitions use `GB`. Stable IDs distinguish divisions within the same country.
- Configure Football-Data.co.uk CSV result locations for all twelve leagues. Preserve the legacy local OpenFootball filename mappings for England as an optional disabled provider because no local dataset is currently present.
- Result-source mappings are candidates, not completed coverage or licensing audits. Steps 12-13 still verify actual season/field availability and provider terms.
- Interpret historical ranges as inclusive calendar years. Autumn/spring season downloads start one year earlier; the future importer must filter individual match dates to the configured range.
- Load configured credentials from environment variables only when a provider needs them. Neither current provider requires a credential. Do not put secret values in JSON, URLs, CLI output, or logs.
- Configure cache enablement, a directory, and TTL separately from each provider's results refresh interval. The default TTL and refresh interval are both 86,400 seconds. Loading configuration performs no downloads, creates no cache directories, and starts no scheduler; later import work applies these settings.

Provider mapping references:

- [England CSV listings](https://www.football-data.co.uk/englandm.php)
- [Germany CSV listings](https://www.football-data.co.uk/germanym.php)
- [Spain CSV listings](https://www.football-data.co.uk/spainm.php)
- [France CSV listings](https://www.football-data.co.uk/francem.php)
- [Italy CSV listings](https://www.football-data.co.uk/italym.php)

## Steps 11-26: Historical import and observed coverage

The earlier CSV source selection was provisional. The [access audit](../docs/provider-audit.md) found restrictions on Football-Data's automated data-training use. Keep its mappings disabled and block `restricted` and `unreviewed` policies, including cached reads. OpenFootball is now the enabled public-domain provider, with reviewed repository licence references in the audit.

Add a generic HTTP text adapter with configurable source paths and per-season path overrides. England's 1999/2000 archive is a mapping override; the importer contains no country-specific download paths. Retain local Football.TXT parsing and a generic CSV parser for sources with suitable rights. Missing source files remain explicit coverage gaps.

Keep immutable content-addressed raw bytes separately from cache manifests. Verify hashes on every cached read. Online reuse follows the shorter cache TTL/provider refresh interval; offline replay accepts stale verified files with freshness flags and never calls the network. Record downloads and failed retrievals in append-only logs. Each import creates a separate output run with safe settings, provenance, field/row counts, conflicts, rejected rows, memberships, and coverage.

Use sequential requests, per-host spacing within a run, bounded retry attempts, and server `Retry-After` instructions. Cache missing files without retries; defer long retry delays rather than retrying early. Failed downloads are not reported as proven historical absence.

Deduplicate by competition, season, match date, and country-scoped club identities. Lower configured provider priority wins; provider ID, source path, and row order break ties. Preserve all source observations and report differing scores, halftime scores, or kickoff fields. Do not synthesize a record from conflicting providers. Date/identity corrections that change a match key require the later canonical identity/revision work.

Resolve only explicit club aliases. Membership reports use observed league matches and retain full opponent context. Track Leicester across the Premier League, Championship, and League One as real promotion/relegation evidence. Report unobserved requested seasons and ambiguous membership; do not infer exact registration dates or changes across missing seasons.

Preserve explicit source dates and infer absent years from season boundaries and source order, including COVID-delayed summer finishes. Preserve only explicitly written local kickoff times; timezone verification and UTC conversion remain milestone 2 work. All imported dates are filtered to the inclusive configured calendar years.

Publish intentional audit artifacts in [coverage.md](../reports/coverage.md) and [verification.md](../reports/verification.md), keeping generated raw/import/cache data out of source control. The Portuguese extension check changes only registry and provider settings and imports a real season. Player, manager, and detailed tactical datasets are explicitly not imported; the provider audit defines their field, chronology, coverage, licensing, and access requirements.

## Step 61: Frequency baseline

Use per-league fixed Laplace smoothing and strict pre-day information cutoffs. Two baseline tests pass. See [baseline contracts](../docs/results-baselines.md).

## Step 62: Poisson baseline

Independent regular-time Poisson scores use training-only venue rates with fixed shrinkage. Three baseline tests pass. See [baseline contracts](../docs/results-baselines.md).

## Step 63: Chronological splits

Explicit half-open date partitions preserve same-day groups and reserve final test data. Split boundary and duplicate tests pass. See [baseline contracts](../docs/results-baselines.md).

## Step 64: Training-only transformations

Freeze identity baseline transforms and optional numeric scaling with training dataset hash and boundary. Two evaluation tests pass. See [baseline contracts](../docs/results-baselines.md).

## Step 65: Rolling backtests

Expanding daily refits freeze transformations and models before target-day results; contemporary runs re-query revisions. Three evaluation tests pass. See [baseline contracts](../docs/results-baselines.md).

## Step 66: Probability metrics

Use natural log loss with 1e-15 floor and unhalved multiclass Brier score. Hand-calculation and invalid-vector checks pass. See [baseline contracts](../docs/results-baselines.md).

## Step 67: Calibration assessment

Classwise reliability bins expose sample sizes and ECE; empty bins remain null. Two metric tests pass. See [baseline contracts](../docs/results-baselines.md).

## Step 68: Supporting metrics

Accuracy, fixed-three-class macro F1, and goal MAE/RMSE have explicit denominators. Three metric tests pass. See [baseline contracts](../docs/results-baselines.md).

## Step 69: Forecast persistence

Save content-addressed forecasts with training references, feature snapshots, versions, cutoffs, explanations, and named confidence semantics. Persistence and replay test passes. See [baseline contracts](../docs/results-baselines.md).

## Step 70: Immutable forecast revisions

SQLite prohibits prediction updates/deletes; revisions save new IDs with parent links atomically. Two forecast tests pass. See [baseline contracts](../docs/results-baselines.md).

## Step 71: Forecast settlement

Then-known completed played results produce idempotent settlement events with regular-time metrics and source versions. Three forecast tests pass. See [baseline contracts](../docs/results-baselines.md).

## Step 72: Forecast lifecycle events

Append immutable revision, postponement, void, correction, and settlement events without changing originals; historical state and replays are tested. Four forecast tests pass. See [baseline contracts](../docs/results-baselines.md).

## Step 73: Five-league forecast reproducibility

Both full baseline forecasts reproduce exactly for retained targets in all five leagues; training dates and target exclusion are checked. Published hashes and probability evidence are in reports/baseline-verification.md. See [baseline contracts](../docs/results-baselines.md).

## Step 74: Chronological evaluation reproducibility

Two complete rolling evaluations and full metrics reproduce across five leagues: 1438 fixtures, 539 validation, 899 test, no skips. Contemporary history-range test passes; hashes and measured scores are published. See [baseline contracts](../docs/results-baselines.md).

## Step 75: Future-information leakage audit

All five real-source evidence audits pass; five adversarial leakage tests enforce dates, UTC clocks, known/recorded revisions, and transform boundaries. Forecast saving requires audit, ineligible live targets are rejected, and revision links are queryable. Full suite passes 135 tests with pinned tzdata. README, plan, milestone checklist, contracts, canonical/feature docs, and measured verification report are updated. See [baseline contracts](../docs/results-baselines.md).


## Step 76: Dated player-statistics imports

Local rights-confirmed exports retain raw hashes, atomic revisions and scoped coverage. No real detailed feed is enabled. See docs/personnel-ratings.md. Relevant personnel tests pass.


## Step 77: Dated squad imports

Canonical registrations preserve exclusive end dates and explicit completeness. See docs/personnel-ratings.md. Relevant personnel tests pass.


## Step 78: Dated lineups

Validate eleven distinct known identities, fixture date and club participation; preserve likely and confirmed status. See docs/personnel-ratings.md. Relevant personnel tests pass.


## Step 79: Dated injuries and suspensions

Availability retains effective intervals and conservative publication cutoffs. See docs/personnel-ratings.md. Relevant personnel tests pass.


## Step 80: Dated manager tenures

Import exact tenure intervals with explicit scoped coverage; appointments do not imply style evidence. See docs/personnel-ratings.md. Relevant personnel tests pass.


## Step 81: Position-aware attributes

Version explicit position weights and count definitions; reject unknown positions. See docs/personnel-ratings.md. Relevant personnel tests pass.


## Step 82: Tactical roles

Role scores require every component and position support; label them inferred. See docs/personnel-ratings.md. Relevant personnel tests pass.


## Step 83: Dated peer normalization

Per-90 competition/era/position/definition peer percentiles require three subjects and dated opposition factors. See docs/personnel-ratings.md. Relevant personnel tests pass.


## Step 84: Dated player styles

Expose input and normalization revisions, heuristic confidence, recency and immutable content-addressed profile snapshots. See docs/personnel-ratings.md. Relevant personnel tests pass.


## Step 85: Dated manager styles

Attribute observed club statistics only within unambiguous eligible manager tenures; expose metric denominators and gaps. See docs/personnel-ratings.md. Relevant personnel tests pass.


## Step 86: Evolving team styles

Reset evidence by current tenure; retain dated squad and formation references; expose independently runnable profile CLI. See docs/personnel-ratings.md. Relevant personnel tests pass.


## Step 87: Sporting rating methodology

Weighted position percentiles require every component and minimum evidence; separate sporting heuristic from market value. See docs/personnel-ratings.md. Relevant personnel tests pass.


## Step 88: Versioned dated ratings

Canonical revision history preserves player/date/method IDs; derived snapshots are observed when generated, never backdated. See docs/personnel-ratings.md. Relevant personnel tests pass.


## Step 89: Active registered first teams

Dated registrations deduplicate members, exclude loan-outs and require first-team designation plus scoped completeness. See docs/personnel-ratings.md. Relevant personnel tests pass.


## Step 90: Full-squad arithmetic mean

Every active first-team member has an explicit rating source; primary mean is unweighted and requires complete membership. See docs/personnel-ratings.md. Relevant personnel tests pass.


## Step 91: Supported rating fallback

Carry eligible same-method priors up to 180 days with halved decaying confidence and explicit estimate/source labels. See docs/personnel-ratings.md. Relevant personnel tests pass.


## Step 92: Unavailable full averages

Missing supported ratings retain all members and expose reasons; partial coverage never produces a primary full-squad average. See docs/personnel-ratings.md. Relevant personnel tests pass.


## Step 93: Separate starting-XI mean

Require explicit fixture and eligible eleven-player registered lineup; distinguish likely and confirmed without replacing primary mean. See docs/personnel-ratings.md. Relevant personnel tests pass.


## Step 94: Separate available-squad mean

Require complete dated fitness coverage, exclude known injuries/suspensions, preserve primary mean; add rate CLI and team snapshots. See docs/personnel-ratings.md. Relevant personnel tests pass.


## Step 95: Historical membership acceptance

Adversarial transfer boundaries, later registration corrections, reserves and unknown first-team states pass. See docs/personnel-ratings.md. Relevant personnel tests pass.


## Step 96: Rating reproducibility acceptance

Complete payload replay, immutable snapshots, future isolation, five synthetic league cohorts and independent CLIs reproduce. See docs/personnel-ratings.md. Relevant personnel tests pass.


## Step 97: Loan average acceptance

Owner exclusion, borrower inclusion, exclusive loan return and later corrections preserve dated arithmetic means. See docs/personnel-ratings.md. Relevant personnel tests pass.

## Step 98: Missing-rating and fallback acceptance

Reject unsupported, future, expired and low-confidence priors; retain every unrated
member and require minimum evidence for each positional component. Final checks
also reject unknown identities, inconsistent fixture statistics and incompatible
tactical definitions, and retain dated formation evidence. Corrected checklist
number matching so only steps 76-98 are newly complete. All 167 tests pass in the
project environment with pinned tzdata, including 32 new personnel/profile/rating
tests. System Python lacked tzdata; its initial existing timezone failures were
resolved by using the documented environment. No real detailed provider was
enabled and synthetic coverage is not presented as real evidence. See
docs/personnel-ratings.md and reports/milestone4-verification.md.

- Step 99: Comparable tactical style interactions preserve evidence and confidence. See `docs/tactical-analytics.md` for contracts and validation.

- Step 100: Dated individual ratings and distinct arithmetic squad means retain membership and uncertainty. See `docs/tactical-analytics.md` for contracts and validation.

- Step 101: Pre-forecast availability preserves dated absences and coverage gaps. See `docs/tactical-analytics.md` for contracts and validation.

- Step 102: Lineups distinguish likely and confirmed with first-known boundaries. See `docs/tactical-analytics.md` for contracts and validation.

- Step 103: Rotation measures changes against the preceding confirmed match lineup. See `docs/tactical-analytics.md` for contracts and validation.

- Step 104: Positional balance uses complete dated lineup identities and supported positions. See `docs/tactical-analytics.md` for contracts and validation.

- Step 105: Rest days include prior imported commitments across competitions. See `docs/tactical-analytics.md` for contracts and validation.

- Step 106: Congestion counts observed commitments over seven fourteen and twenty-eight days. See `docs/tactical-analytics.md` for contracts and validation.

- Step 107: Travel uses reviewed pre-forecast coordinates with explicit distance semantics. See `docs/tactical-analytics.md` for contracts and validation.

- Step 108: Venue revisions and neutral-ground flags distinguish unknown from confirmed neutrality. See `docs/tactical-analytics.md` for contracts and validation.

- Step 109: Local kickoff uses a known UTC timestamp and venue timezone. See `docs/tactical-analytics.md` for contracts and validation.

- Step 110: Season phase requires exact season boundaries known at forecast time. See `docs/tactical-analytics.md` for contracts and validation.

- Step 111: Weather and pitch require reviewed timestamped observations valid at kickoff. See `docs/tactical-analytics.md` for contracts and validation.

- Step 112: Domestic cup context retains regular-time scores separately from extra periods. See `docs/tactical-analytics.md` for contracts and validation.

- Step 113: Continental competitions carry their own regular-time prediction context. See `docs/tactical-analytics.md` for contracts and validation.

- Step 114: Friendlies use explicit competition context without borrowing league intensity. See `docs/tactical-analytics.md` for contracts and validation.

- Step 115: Lower divisions use registry identity and explicit division context. See `docs/tactical-analytics.md` for contracts and validation.

- Step 116: Competition weights reject unsupported pooling and future opposition adjustments. See `docs/tactical-analytics.md` for contracts and validation.

- Step 117: Team condition statistics expose sample counts evidence and Wilson uncertainty. See `docs/tactical-analytics.md` for contracts and validation.

- Step 118: Manager statistics require explicit dated tenure attribution and club orientation. See `docs/tactical-analytics.md` for contracts and validation.

- Step 119: Sparse condition groups shrink toward supported history with explicit pooling evidence. See `docs/tactical-analytics.md` for contracts and validation.

- Step 120: Results-only form goals and opposition remain available as independent fallbacks. See `docs/tactical-analytics.md` for contracts and validation.

- Step 121: Every numeric input has a missing indicator and stable feature-group identity. See `docs/tactical-analytics.md` for contracts and validation.

- Step 122: Logistic regression compares against frozen baselines with train-only transformations. See `docs/tactical-analytics.md` for contracts and validation.

- Step 123: Deterministic gradient boosting compares on the same chronological validation fixtures. See `docs/tactical-analytics.md` for contracts and validation.

- Step 124: Goal regression calibrates on a disjoint inner chronological training holdout. See `docs/tactical-analytics.md` for contracts and validation.

- Step 125: Chronological ablations measure paired feature-group contributions and supported coverage. See `docs/tactical-analytics.md` for contracts and validation.

- Step 126: Performance comparisons retain league season transitions manager confidence and coverage segments. See `docs/tactical-analytics.md` for contracts and validation.

- Step 127: Model selection uses equally covered validation log loss and Brier with fixed tie rules. See `docs/tactical-analytics.md` for contracts and validation.

- Step 128: Selected models are frozen before final test confirmation and baseline comparison. See `docs/tactical-analytics.md` for contracts and validation.

- Step 129: Model registry preserves immutable metadata and content-verified fitted artifacts. See `docs/tactical-analytics.md` for contracts and validation.

- Step 130: Feature registry versions freeze columns groups missing semantics and source hashes. See `docs/tactical-analytics.md` for contracts and validation.

- Step 131: Profile and rating registries freeze methodology weights evidence thresholds and fallback versions. See `docs/tactical-analytics.md` for contracts and validation.

- Step 132: Evaluation dataset registry preserves exact rows knowledge mode revision evidence and split boundaries. See `docs/tactical-analytics.md` for contracts and validation.

- Step 133: Registered contextual forecasts preserve full canonical and numeric feature snapshots. See `docs/tactical-analytics.md` for contracts and validation.

- Step 134: Settlement audits resolve immutable score revisions and independently reproduce metrics. See `docs/tactical-analytics.md` for contracts and validation.

- Step 135: Forecast and result revision audits preserve lineage original probabilities and settlement parents. See `docs/tactical-analytics.md` for contracts and validation.

- Step 136: Rolling model performance uses complete dates and exposes requested and actual sample sizes. See `docs/tactical-analytics.md` for contracts and validation.

- Step 137: Drift reports distinguish feature shifts coverage changes and descriptive loss changes. See `docs/tactical-analytics.md` for contracts and validation.

- Step 138: Probability calibration reports expose classwise reliability bins ECE and sparse coverage. See `docs/tactical-analytics.md` for contracts and validation.

- Step 139: Historical standings analytics preserve existing dated rules knowledge cutoffs and gap flags. See `docs/tactical-analytics.md` for contracts and validation.

- Step 140: Player and team rating reports compare eligible dated values within each methodology. See `docs/tactical-analytics.md` for contracts and validation.

- Step 141: Historical condition reports retain dated boundaries supported groups pooling and source limitations. See `docs/tactical-analytics.md` for contracts and validation.

- Step 142: Document model limitations unsupported coverage sparse estimates and chronological interpretation. See `docs/tactical-analytics.md` for contracts and validation.

- Step 143: Publish measured five-league validation ablations and reserved test confirmation
  in `reports/milestones5-6-verification.md`. Condition features help French validation
  logistic loss and worsen it in the other four samples; real tactical/rating coverage
  is absent, so their benefit remains unproven. Registry artifacts replay all 899
  selected test forecasts; 218 tests pass. Final test outcomes do not revise model choice.

## Milestone 7 (steps 144-157)

- Step 144: Reviewed dated manager requirements define system-specific role targets;
  current-squad fit uses canonical profiles and loan-aware first-team membership.
- Step 145: Supplied external pools use the same evidence and scoring, with current
  squad members excluded and unknown profiles unavailable.
- Step 146: Roles rank target attainment with strengths/gaps; definite depth gaps
  require complete membership, and overlapping roles are not formation assignments.
- Step 147: Feasibility checks reviewed eligibility, availability, age policy,
  contracts/loans, fees, annual wages and individual budgets. Unknown facts remain
  unknown. Sporting ratings are a contribution proxy, not learned causal impact.
- Step 148: Immutable content-addressed recommendations remain separate from
  sourced reports and completed moves; publication is never backdated.
- Step 149: Market ranges require three independent earlier comparable transfers
  with pre-move performance, age, position, contract and injury evidence.
- Step 150: Published, estimated-market and expected-fee records remain separate;
  market value never fills a missing expected transfer fee.
- Step 151: Monetary values require explicit currency codes; mixed currencies
  are not pooled without documented conversion.
- Step 152: Direct exchange-rate conversion retains original value, dated rate,
  knowledge cutoff and revision; future/ambiguous/missing rates are rejected.
- Step 153: Missing or low-confidence evidence gives null amounts and explicit
  flags. The valuation CLI covers one or all dated tracked players.
- Step 154: Later reviewed role/performance observations evaluate saved fit;
  retrospective reconstructions and missing follow-up remain explicit.
- Step 155: Same-pool rating, fee and canonical-ID baselines compare later moves;
  mature horizons and complete transfer coverage are required to label non-moves.
- Step 156: Later disclosed fees evaluate each value kind/currency separately;
  undisclosed fees are excluded and genuine zero fees retained.
- Step 157: Publish selection/disclosure limitations and reproducible five-league
  synthetic acceptance. No real manager-fit, ranking or valuation benefit is
  claimed. See `reports/milestone7-verification.md` for validation and the existing
  scikit-learn DLL environment block affecting full-suite discovery.
