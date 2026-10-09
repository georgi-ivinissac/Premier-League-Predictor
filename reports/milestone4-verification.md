# Milestone 4 verification

Verified October 9, 2026. Steps 76-98 implement dated personnel imports, styles and
sporting ratings with explicit evidence and uncertainty. Contracts and commands
are documented in [personnel and ratings](../docs/personnel-ratings.md).

## Coverage boundary

No detailed remote provider is enabled and no real personnel export was supplied.
The enabled OpenFootball results adapter remains unchanged. Dated local imports
support reviewed exports and explicit available/partial/unavailable declarations;
they do not establish historical publication dates or actual league coverage.

| Initial competition | Player statistics | Squads | Lineups | Injuries/suspensions | Managers |
| --- | --- | --- | --- | --- | --- |
| eng-premier-league | Not supplied | Not supplied | Not supplied | Not supplied | Not supplied |
| ger-bundesliga | Not supplied | Not supplied | Not supplied | Not supplied | Not supplied |
| esp-la-liga | Not supplied | Not supplied | Not supplied | Not supplied | Not supplied |
| fra-ligue-one | Not supplied | Not supplied | Not supplied | Not supplied | Not supplied |
| ita-serie-a | Not supplied | Not supplied | Not supplied | Not supplied | Not supplied |

The earliest real personnel date is unavailable for every league. Synthetic
fixtures establish software contracts only. Initial ratings are cohort-relative
sporting heuristics, separate from market value; neither absolute cross-league
quality nor improved prediction performance has been measured.

## Acceptance evidence

- Personnel imports retain exact raw bytes, hashes, parser/terms provenance and
  dated coverage. Replays preserve revisions; invalid imports roll back atomically.
  Unknown publication times use retrieval eligibility. Tests include all five
  personnel capabilities, explicit unavailable coverage and rights rejection.
- Lineups require eleven distinct known identities and matching fixture context.
  Fixture-linked statistics retain actual dates; injuries and suspensions use
  exclusive end dates and information cutoffs.
- Player styles expose position-aware peer rates, role scores, per-attribute
  sample/minutes/recency/confidence and normalization evidence. Normalization
  separates competition, era and definitions, and applies supported opposition
  factors. Sparse peers and missing metrics remain unavailable.
- Manager styles use unambiguous dated tenure evidence; team styles reset at
  manager changes. Both retain source/tenure revisions and confirmed formation
  evidence. Incompatible tactical definitions are never merged.
- Ratings require every positional component and minimum attribute evidence;
  saved dates/methodologies retain immutable revisions without backdating outputs.
  Full payloads reproduce, including five synthetic cohorts using configured
  initial-league IDs. Profile/rating CLI stages run against temporary databases.
- Full-squad means include all active registered first-team players exactly once.
  Transfer boundaries, reserve designations, loan-in/out and loan return dates are
  tested. Later-known corrections do not alter earlier queries.
- Missing ratings use only eligible, recent same-method priors with explicit
  confidence decay. Unsupported, future, expired or weak priors leave the mean
  unavailable. No player is silently omitted. Separate XI and available-squad
  means expose their own membership, coverage, exclusions and sources.

## Reproduce validation

Use the project virtual environment with `tzdata==2026.5` from requirements.txt:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -q
.\.venv\Scripts\python.exe -m unittest tests.test_personnel tests.test_profiles tests.test_ratings -q
git diff --check
```

The system Python initially lacked tzdata and failed existing timezone checks;
validation uses the project environment containing the pinned dependency.

Final result: **167 tests pass**, including **32 Milestone 4 tests**.
`git diff --check` passes. Steps 76-98 have separate validated commits.
