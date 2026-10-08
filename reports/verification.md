# Historical import verification

Verified run: `20261008T013507963224Z`. Generated at 2026-10-08T01:35:07.963302+00:00 (UTC).

## Results

- 92,632 unique results across all 12 enabled competitions, including all five top divisions.
- 988 retained matches from the 1999/2000 English archive, all played in calendar year 2000.
- Every retained date falls within the configured 2000-2026 calendar-year range.
- Raw downloads replayed with a network opener that raises on any attempted connection; all source reads used cache.
- Repeated offline replay produced byte-identical matches.jsonl output.
- Imported-results SHA-256: `87540325849846f44dcefc8af8f64cff68f299236c4f157f9f7c7057eaf5e31e`.
- 0 rejected rows and 0 conflicts in this real-source run. Synthetic tests separately verify conflict preservation and invalid-row rejection.
- July 2020 Premier League results remain dated 2020 rather than resetting to 2019.
- Kickoff UTC remains null; explicit local times and date-only precision are retained.

## Promoted/relegated club evidence

Leicester City has 27 observed seasons across the Premier League, Championship, and League One. All lower-division opponents are retained.

| Season start | From competition | To competition | Observed change |
| ---: | --- | --- | --- |
| 2002 | eng-premier-league | eng-championship | relegation |
| 2003 | eng-championship | eng-premier-league | promotion |
| 2004 | eng-premier-league | eng-championship | relegation |
| 2008 | eng-championship | eng-league-one | relegation |
| 2009 | eng-league-one | eng-championship | promotion |
| 2014 | eng-championship | eng-premier-league | promotion |
| 2023 | eng-premier-league | eng-championship | relegation |
| 2024 | eng-championship | eng-premier-league | promotion |
| 2025 | eng-premier-league | eng-championship | relegation |

Requested seasons without observed Leicester matches: `[2026]`. Ambiguous seasons: `[]`.
Missing seasons do not establish where the club played; no transition is invented across a gap.

## Configuration-only league extension

Run `20261008T012629730913Z` imported 306 Portuguese Primeira Liga results for 2023/24.
The check added one registry entry, one OpenFootball mapping, and an enabled-competition ID through ignored local configuration files; importer/model code was unchanged.

## Automated checks

`python -m unittest discover -s tests -v`: 42 tests passed.
Tests cover configuration validation, aliases, source paths, calendar ranges, parsers, delayed seasons, raw retention, cache integrity, offline gaps, refresh intervals, HTTP retries and Retry-After, terms restrictions, deterministic merging/conflicts, and division histories.

## Limits

See [coverage.md](coverage.md) for every attempted competition/season and observed field coverage. Historical gaps remain outside England, and some lower-division files stop before the present date. Observed result counts do not certify complete seasons. Player, manager, detailed match-statistics, fixture, recruitment, valuation, cup, and friendly data are not imported.
Generated data stays in ignored data/raw, data/cache, and data/imports directories. These reports are intentional versioned audit artifacts.
