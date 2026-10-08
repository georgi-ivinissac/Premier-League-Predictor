# Canonical data verification

Validated on 2026-10-07 for milestone steps 27–45. Scope: [canonical schema and contracts](../docs/canonical-data.md), retained historical import promotion, and dated revision behavior. This report does not mark the remaining standings and broad validation steps complete.

## Automated checks

`.\.venv\Scripts\python.exe -m unittest discover -s tests` passes all 65 tests. Of these, 23 cover the new canonical/temporal layer, score annotation regression, and integration with historical importing; the previous 42 configuration/import checks continue to pass.

Checks include provider ID reassignment rejection, ambiguous player names, scoped/date-limited aliases, exclusive effective-date boundaries, paired loans and squad returns, manager/contract intervals, postponements with stable fixture IDs, distinct score periods, UTC/DST conversion, date-only preservation, future correction exclusion, atomic foreign-key failures, immutable history, and replay without duplicate revisions.

The synthetic promotion check imports actual parser output, retains round/source evidence, converts a clock with an explicitly declared test timezone, preserves an unknown clock and neutral flag, separates regular/extra-time/shootout scores, marks awarded results without an actual played date, replays without extra revisions, and rejects a corrupted retained raw file. Synthetic records are confined to temporary test databases.

The canonical CLI help and Python syntax checks pass.

## Full retained-data promotion

The audit found 38 malformed modern rows and six malformed classic extra-time rows in the previous parser's output. Score annotations had been misinterpreted as team names; awarded results also needed explicit status. Parser `results-v4` correctly interprets supported extra-time/shootout notation in both syntaxes, rejects unsupported score annotations, and adds explicit score periods and result status. All retained sources were re-imported offline into run `20261008T040352482375Z`, still producing 92,632 results, with zero quarantine rows or provider conflicts. Older parser output is rejected by canonical promotion with an instruction to re-import retained raw files. Earlier verification databases are archived locally under ignored canonical storage.

`python -m backend.canonical_import` promoted that corrected run into `data/canonical/football.sqlite`, creating 284,705 initial revisions:

| Record/check | Count |
| --- | ---: |
| Competitions | 12 |
| Requested seasons, including unobserved seasons | 336 |
| Clubs | 558 |
| Fixtures / results | 92,632 each |
| Observed club memberships | 4,730 |
| Scoped aliases | 579 |
| Provider mappings | 93,226 |
| Initial source observations | 293,052 |
| Fixtures with retained rounds | 92,632 |
| Date-only scheduled records | 52,123 |
| Unresolved local-clock records | 40,509 |
| Extra-time results | 16 |
| Penalty-shootout results | 4 |
| Administrative awards | 32 |
| Club names containing match delimiters, scores, or result annotations | 0 |
| Awarded results with fabricated actual played dates | 0 |
| Foreign-key errors | 0 |

UTC kickoff values, neutral-site flags, and first-known timestamps remain null for this source, as required by the available evidence. Player and manager tables have zero imported rows. Historical coverage gaps remain documented in [coverage](coverage.md) and [provider requirements](../docs/provider-audit.md).

Replaying the same full run reports **92,632 fixtures and zero new revisions**. The canonical record counts and 284,705 revisions remain unchanged. Repeated configuration observations can be retained without changing record revisions. Raw hashes are verified on both promotion and replay.

## Data limitations

OpenFootball has no native player/club/fixture identifiers in these text files. Club source names and derived fixture keys are explicitly labelled; ambiguous names are not silently merged. Existing explicit aliases remain the only evidence for historical club name merges.

The current source timezone convention is unverified. Local kickoff clocks therefore stay unresolved by default, date-only records stay date-only, and no actual kickoff instant is fabricated. Verified-zone conversion is covered by tests, including winter/summer offsets and ambiguous/nonexistent DST clocks. Neutral-site flags and unprovided score periods remain null.

Membership intervals describe source-reported league association from dated results, including administrative awards, and are not exact registration dates. First-known timestamps are unknown for these historical downloads; historical knowledge queries conservatively use retrieval time. Personnel, event, statistic, rating, valuation, and prediction schemas are implemented, but those external datasets remain unavailable from this results source.
