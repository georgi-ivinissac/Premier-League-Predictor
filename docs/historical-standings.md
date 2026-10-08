# Validation, dated queries, and standings

Steps 46–56 complete the second milestone's query and verification contracts. The real import contains results and observed club memberships. Historical players and managers remain missing; synthetic tests verify those dated query contracts without presenting invented personnel as imported data.

## Storage roles

| Configuration key | Default directory | Contents |
| --- | --- | --- |
| `raw_directory` | `data/raw` | Immutable provider bytes, content hashes, retrieval logs |
| `canonical_directory` | `data/canonical` | SQLite entities and immutable revisions/observations |
| `derived_directory` | `data/derived` | Reusable intermediate data and standings snapshots |
| `output_directory` | `data/derived/imports` | Staged import runs; legacy configuration name retained |
| `reports_directory` | `data/output` | Published import reports, validation/quarantine reports, standings CSV |
| `cache.directory` | `data/cache` | Download lookup manifests and freshness metadata |

The raw, canonical, derived, published-output, and cache roots cannot share or nest inside one another. Staged imports may live under the derived root, but cannot overlap the other roots. All generated directories are ignored by Git. Relative paths resolve against the settings file. Older `data/imports` runs remain retained; an offline replay creates a new run under the configured derived location.

Staged run files retain their audit reports alongside machine inputs. The importer also publishes reports under `data/output/imports/<run_id>`. `data/derived/imports/latest.json` selects the most recent staged run, including subset runs. Canonical promotion's `--database` explicitly overrides the configured database path.

## Validation and quarantine

```powershell
python -m backend.dataset_import --offline
python -m backend.canonical_import
```

Promotion verifies raw-file hashes, reparses retained bytes with the current parser, and validates each staged match against its original row. Checks include provider access policy and mapping, competition/season scope, calendar bounds, field types, nonnegative scores, exact source values, retrieval timestamps, explicit country-scoped identities, derived fixture IDs, source observations, and duplicate fixture IDs. Canonical foreign keys, interval checks, timezone normalization, and identity reassignment rules provide additional constraints.

A bad match rolls back its entire write, including newly created clubs, aliases, mappings, and revisions. Valid neighbouring records continue. Observed division memberships are recomputed from accepted matches rather than trusting a separately staged membership file. Invalid JSON and nonfinite values remain quarantinable. Each quarantine entry retains the record or original text, content hash, line number, reason, and error code.

Every promotion attempt writes a separate timestamped `data/output/canonical/<run_id>/<attempt>/validation.json` and `quarantine.json`; replay cannot erase earlier rejection evidence. The CLI prints the report path and exits 1 if records were quarantined or none were accepted. Corrupt/missing raw evidence or an incompatible run version abort promotion and exit 2. Review partial promotions before using their coverage. Identical valid records do not create new entity revisions.

## Dated query contract

```python
from backend.canonical import CanonicalStore
from backend.historical import club_as_of, matches_as_of

with CanonicalStore('data/canonical/football.sqlite') as store:
    matches = matches_as_of(store, '2023-09-01',
        competition_id='eng-premier-league', season_id='eng-premier-league:2023')
    club = club_as_of(store, 'CANONICAL_CLUB_ID', '2023-09-01')
```

`effective_date` is an inclusive calendar-day cutoff for completed matches and standings events. Relationship intervals use an inclusive start and exclusive end. Owning-club loans exclude loaned-out players; borrowing clubs include loaned-in players. Manager identities and registrations are resolved using the same revision eligibility as their relationships.

Without `known_at`, queries reconstruct an earlier date using the sources available now (`knowledge_mode: retrospective`). Supply a UTC `known_at` to require information available at that time. A missing first-known timestamp falls back conservatively to the observation timestamp. `recorded_at` independently restricts when a revision entered this database. Filters apply after selecting each eligible historical payload, so a later club or result correction cannot alter an earlier information-cutoff query.

The real sources were retrieved in 2026. They cannot establish what this application knew in 2023; a 2023 `known_at` correctly returns no imported matches. Date-only fixtures do not become invented midnight kickoffs. Awarded scores use the provider's fixture date without claiming an actual played date; the provider does not supply a separate award-decision date. Flags expose missing matches/results, club identities, memberships, squads, managers, and observed membership boundaries.

## Standings

```powershell
python -m backend.standings --competition eng-premier-league --season 2023 --as-of 2024-05-20 --final --adjustments config/standings-adjustments.json
python -m backend.standings --competition esp-la-liga --season 2023 --as-of 2024-05-27 --final
python -m backend.standings --competition eng-premier-league --season 2023 --as-of 2023-09-01 --known-at 2023-09-01T23:59:59Z
python -m backend.verify_milestone2 --adjustments config/standings-adjustments.json
```

The season argument is its starting year. Only completed, eligible regular-season results enter the table. Playoff/relegation/promotion rounds and extra-time/shootout records are excluded. Observed playoff-only visitors are excluded from the league roster. A requested final table must contain the declared team count and exactly one match in each direction for every pair; otherwise it remains provisional and is flagged incomplete.

Each JSON snapshot includes rules, their hash, query cutoffs, implementation version, missing-data flags, and the exact canonical entity revisions used. Its content-derived ID selects `data/derived/standings/<id>.json`; published CSV and metadata live separately under `data/output/standings/<id>/`. Repeating a query against unchanged eligible revisions selects the same artifact. Stable club-ID ordering only arranges rows within a shared position; it never breaks a sporting tie.

CSV preserves the legacy statistics: W/D/L, regular goals, goals before/after halftime, home/away goals and earned points, and per-game averages. Net points and deductions are separate; home/away points exclude administrative adjustments. If any included match lacks halftime scores, halftime totals and before/after splits are null and flagged rather than partially summed as a complete season.

## Audited rule scope

`config/standings-rules.json` declares exact competition IDs and season-start years. Shipped profiles cover **2023/24 only**. Rules for older seasons, EFL divisions, and Serie B need dated evidence before profiles are added; they are not assumed to match current rules. Unconfigured seasons still expose match and goal totals, but withhold points and positions with `competition_rules_unavailable`. Interrupted-season procedures, such as France's 2019/20 points-per-game settlement, are outside these complete double-round-robin profiles.

| Profile | Distinguishing behavior and primary evidence |
| --- | --- |
| Premier League | Overall goal difference and goals first; decisive final ties then use direct points and away goals. Ordinary ties share a position. [2023/24 explanation](https://www.premierleague.com/en/news/3999865), [C.4–C.7/C.17 explanation](https://www.premierleague.com/ar/news/4183163). |
| Bundesliga / 2. Bundesliga | Overall goal difference/goals, aggregate direct goal difference, direct away goals, then overall away goals. Unplayed return legs halt the direct comparison. [DFL December 2023 rules, §2](https://media.dfl.de/sites/2/2023/12/Spielordnung-SpOL-2023-12-12-Stand.pdf). |
| Primera / Segunda | Direct comparisons precede overall goal difference/goals. Two-club and multi-club criteria differ; partially separated groups restart the applicable comparison. [RFEF July 2023 rules, Article 224](https://rfef.es/sites/default/files/2023-07/Reglamento%20General%20edici%C3%B3n%20julio%202023.pdf). |
| Ligue 1 / Ligue 2 | Overall goal difference precedes direct points/goal comparisons, then overall scoring and fair play. Direct criteria wait for both legs. [LFP 2023/24 rules, Article 518 bis](https://www.lfp.fr/assets/23_24_Reglement_Integral_24_01_2024_1b201bf975.pdf). |
| Serie A | Direct points/goal difference precede overall goal difference/goals. Final points ties at title or relegation boundaries require separate playoffs. [FIGC 2023/24 Article 51 exception](https://www.figc.it/media/208461/23-deroga-art-51-noif-determinazione-classifica-campionato-serie-a-ss-2023-2024.pdf). |

All shipped profiles use 3/1/0 points. Missing direct fixtures are flagged; provisional Spain/Italy tables skip incomplete direct comparisons. Missing fair-play data preserves joint positions. Neutral playoffs and lots are reported as unresolved outcomes. Serie A keeps the ordinary mini-league seeding separately and withholds final positions for the affected points-tie pool; it does not infer playoff winners. Premier League title/relegation boundaries are configured; use repeated `--decisive-position` arguments for qualification boundaries supported by that season's cup outcomes. An otherwise unresolved final joint tie flags unconfigured qualification boundaries.

Administrative point changes and cumulative fair-play scores are canonical events, with competition/season scope, effective dates, and ordinary revision eligibility. Import a reviewed declaration explicitly with `--adjustments`; point changes are signed deltas, including appeal restorations. A cumulative fair-play score applies only to its `covers_through` date. A `standings_review` event marks audited adjustment coverage; absent review produces `points_adjustments_unverified`, including for seasons where the results contain no sanctions.

The supplied Premier League declarations record Everton's initial [ten-point sanction](https://www.premierleague.com/en/news/3788486), [four-point appeal restoration](https://www.premierleague.com/en/news/3912574), [additional two-point sanction](https://www.premierleague.com/en/news/3960088), and Nottingham Forest's [four-point sanction](https://www.premierleague.com/es/news/3936397). Their publication dates are known, but exact first-known instants remain null. The final totals were checked against the [official handbook's historical 2023/24 table](https://resources.premierleague.pulselive.com/premierleague/document/2025/07/24/99839920-d274-42aa-a2ac-e5612b4f6c61/PL_Handbook_25-26_Digital_24.07.pdf).

See [milestone verification](../reports/milestone2-verification.md) for actual-run evidence and limitations.
