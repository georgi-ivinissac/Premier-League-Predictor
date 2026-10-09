# Canonical data and history

Steps 27–45 use SQLite schema version 1, defined in [schema.sql](../backend/schema.sql), through [CanonicalStore](../backend/canonical.py). No database server is required. Install [requirements.txt](../requirements.txt) into a Python 3.9+ environment; Windows needs the included IANA timezone data.

## Entities

| Domain | Records |
| --- | --- |
| Competition | Competitions, seasons, dated club competition memberships |
| Identity | Clubs, players, managers, venues, scoped aliases, provider mappings |
| Matches | Fixtures, results, statistics, events, fixture schedule changes |
| Personnel | Dated registrations, loans, manager tenures, contracts, transfers |
| Analysis | Ratings, valuations, predictions with methodology/model versions |
| Audit | Entity keys, immutable revisions and source observations |

All records have stable IDs. Foreign keys enforce references, including polymorphic references used for aliases and ratings. Ratings use a 0–100 range; valuations distinguish published values, estimated market values, and expected fees, with currency and explicit unavailable status. Prediction records carry forecast time, data cutoff, probability target, model/feature versions, and explanations. These schemas do not calculate ratings, valuations, or forecasts.

## Identity

Milestone 4 adds compatible schema-v1 tables for profile inputs, personnel coverage,
lineups, availability and style profiles. Existing databases receive these tables
when reopened. [Personnel contracts](personnel-ratings.md) describe validation,
dated knowledge eligibility and the implemented rating/profile calculations.

`map_provider(provider, entity_kind, provider_id, canonical_id, provenance)` creates a provider-scoped mapping. `resolve_provider` retrieves it, optionally at a knowledge cutoff. Reassigning an existing provider ID to another entity raises `DataError`.

OpenFootball has no native club or fixture IDs. Promotion labels its country-scoped club names as `source_name` identifiers and its fixture keys as `derived_source_key`; it does not claim these are native IDs. Existing explicit club aliases from configuration are retained. Synthetic date-based fixture keys cannot automatically link a later source correction that changes the date or teams; that requires an explicit identity decision or a provider's stable fixture ID.

Aliases normalize Unicode, whitespace, and case only. They retain country/provider scope and optional effective dates. Suffixes and accents are not removed. The same name may belong to multiple players or clubs; `resolve_alias` raises `AmbiguousIdentity` rather than choosing one. Use provider IDs or explicit disambiguation for these cases.

## Effective dates and knowledge

Memberships, registrations, loans, manager tenures, and contracts use inclusive `effective_from` and exclusive `effective_to`. A null end means open-ended. `register_loan` atomically creates the owner's loan-out and borrower's loan-in records. `squad_at` includes active registrations and loans in, and excludes active loans out; an underlying registration becomes active again when a loan ends. `first_team` may be unknown.

Imported club membership boundaries span first through last dated league result, with an exclusive end on the following day and `boundary_precision=observed`. These observations include administrative awards; they establish source-reported league association, not exact registration dates or proof of a played match on every result date. Season boundaries remain unknown unless supplied.

Every revision stores four distinct time fields:

- `event_at`: when the event happened, preserving a date-only value where necessary.
- `first_known_at`: when the information became known, if evidenced by the source.
- `observed_at`: when this source observation was retrieved.
- `recorded_at`: when the canonical store recorded it.

`get(..., known_at=...)` selects the latest eligible revision using first-known time, falling back to observation time if first-known is unknown. `recorded_at=...` provides a separate recording cutoff. `records_at(..., effective_date, known_at=...)` applies relation filters and effective dates to the historical snapshot, so later changes to clubs or end dates do not leak into old queries. Historical source retrieval in 2026 does not establish that its corrected contents were available in 2000. Imported first-known times remain null.

## Match time and score semantics

Fixtures separately retain scheduled and actual date, time, UTC, precision, and DST fold, plus source timezone, venue timezone, and timezone database version. `normalize_kickoff` converts an explicitly zoned local clock to UTC. It rejects nonexistent DST times and requires a fold for ambiguous times. Source timezone controls conversion; venue timezone is retained independently.

Date-only records have null UTC and `date_only` precision. Explicit local clocks without a verified source zone remain `local_time_unresolved`. Neither midnight nor a timezone inferred from the league's country is assigned. The current public source's timezone semantics are unverified, so its clock values remain unresolved by default. Reported match dates populate actual date; reported kickoff clocks populate scheduled time, not an invented actual kickoff instant.

`reschedule` keeps the fixture ID and atomically saves the updated fixture plus old/new schedule, precision, status, reason, and event timestamp. A postponement can have no new date yet. Original revisions remain available through `history`.

Results store regular-time goals, halftime goals, additional extra-time goals, and penalty-shootout goals separately. Null extra-time and penalty fields mean unknown/not supplied, not a zero score. Supported extra-time notation supplies the regular-time score in parentheses and the cumulative after-extra-time score outside them; the importer stores their difference as extra-time goals. Shootout scores remain separate, following the [Football.TXT score specification](https://openfootball.github.io/spec/). Unsupported annotations are rejected rather than parsed as team names.

Administrative `[awarded]` scores carry `result_status=awarded`, while ordinary results use `played`. An awarded result does not establish an actual played date. Text round headings are retained; absent rounds and neutral-site flags remain null. Event records support UTC instants, dates, match minutes, and details with explicit precision.

## Promotion and provenance

```powershell
python -m backend.canonical_import
python -m backend.canonical_import --import-directory data/derived/imports/runs/<run_id> --database data/canonical/football.sqlite
python -m backend.canonical_import --timezones config/timezones.local.json
```

Promotion reads the latest retained import by default and makes no network requests. It verifies raw SHA-256 hashes and commits the promotion in one transaction. Optional timezone declarations require a reference supporting the source's clock convention:

```json
{
  "openfootball": {
    "eng-premier-league": {
      "timezone": "Europe/London",
      "reference": "verified source documentation URL or audit reference"
    }
  }
}
```

Use a declaration only after checking that reference; this example is a format illustration, not a verified assertion about OpenFootball. Raw files must be present under the configured raw directory. `--config` supports a different configuration. Promotion requires output from the current parser (`results-v4`); replay old retained raw sources with `python -m backend.dataset_import --offline` before promoting an older import.

`put(entity_kind, fields, provenance, ...)` applies a partial correction and snapshots the complete resulting record. Provenance requires `provider` and `source`; imported records additionally retain raw hash, source row, parser/converter versions, source observations, retrieval time, and import run ID. Configuration-derived entities retain a hashed configuration snapshot without credential values.

Changed payloads or event/first-known metadata produce increasing revision numbers. Identical observations replay without extra revisions; additional source observations can be retained against an existing revision. Club aliases and mappings retain their first supporting row per raw source, while fixtures and results retain their individual rows. Alias display names collapse whitespace to prevent revision churn from text alignment. Database triggers prohibit updating or deleting revision and observation history. The current entity tables are projections; write through `CanonicalStore`, rather than editing them directly.

Player/manager, squad, contract, transfer, statistic, rating, valuation, and prediction schemas and APIs are available, but the public results import does not fabricate those datasets. See [provider requirements](provider-audit.md). Steps 46–56 add validation/quarantine, competition-aware standings, and dated query acceptance checks; see [historical standings](historical-standings.md).

Steps 61–75 add [baseline forecast generation and lifecycle tracking](results-baselines.md).
Prediction projections now prohibit updates/deletes through additive SQLite
triggers; issue a new forecast ID for a revision. Events whose type starts with
`forecast_` also prohibit updates/deletes. Forecast snapshots retain model and
feature versions, training references, probabilities, and explanations. Result
and fixture corrections still use canonical revisions; settlement records them
as separate linked lifecycle events rather than overwriting original forecasts.
