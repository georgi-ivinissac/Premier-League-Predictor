# Read-only service API

Start the local API and browser application from the repository root:

```powershell
python -m backend.serve
```

The service reads `data/canonical/football.sqlite` by default. Use
`--database PATH` to select another canonical database, `--host` to change the
bind address, or `--port` to change the port. It binds to `127.0.0.1:8000` by
default. The API is read-only; importing, rating, forecasting, and settlement
remain explicit offline workflow commands.

All API routes use `GET /api/...` and return JSON in an envelope:

```json
{"data": {}}
```

Request errors return `{"error":{"code":"...","message":"..."}}` with an
appropriate 400, 404, or 500 status. Date-aware routes accept `as_of` as an
ISO date, `known_at` as an ISO-8601 UTC timestamp, and `recorded_at` as an
optional ISO-8601 UTC timestamp. `known_at` cannot follow `as_of`. List routes
accept `limit` from 1 to 500 (default 100). Responses preserve unavailable
coverage and evidence flags from the underlying domain calculations.

## Routes

| Route | Query parameters | Result |
|---|---|---|
| `/api/competitions` | `known_at`, `recorded_at` | Registered competitions |
| `/api/browser-catalog` | `known_at`, `recorded_at` | Combined startup catalog for competitions, coverage, clubs, players, and managers |
| `/api/competition-coverage` | `known_at`, `recorded_at` | Observed canonical season/fixture ranges and personnel coverage by competition |
| `/api/seasons` | `competition_id`, `known_at`, `recorded_at` | Registered seasons |
| `/api/clubs`, `/api/players`, `/api/managers` | `known_at`, `recorded_at` | Canonical identity pick-lists |
| `/api/manager-tenures` | `manager_id`, `club_id`, `known_at`, `recorded_at` | Dated manager-tenure filters |
| `/api/fixtures` | `competition_id`, `season_id`, `club_id`, `manager_id`, `tenure_id`, `condition` (`travel`, `weather`, `pitch`), `status`, `from`, `to`, `known_at`, `recorded_at`, `limit` | Fixture details, result and latest saved forecast |
| `/api/forecasts` | `fixture_id`, `known_at`, `recorded_at`, `limit` | Saved immutable forecasts and associated results |
| `/api/standings` | `competition_id`, `season_start`, `as_of`, `known_at`, `recorded_at`, `final` | Dated standings and rule/coverage flags |
| `/api/profiles` | `kind` (`player`, `club`, `manager`), `subject_id`, `as_of`, `known_at`, `recorded_at` | Dated player, team, or manager profile |
| `/api/ratings` | `kind` (`player`, `club`), `subject_id`, `as_of`, `known_at`, `recorded_at` | Player history/current calculation or team averages |
| `/api/recruitment` | `club_id`, optional `manager_id`, `candidate_ids` (comma-separated), `as_of`, `known_at`, `recorded_at` | Evidence-aware transfer ranking; uses reviewed candidates when no list is supplied |
| `/api/valuations` | `player_id`, `as_of`, `known_at`, `recorded_at` | Dated published, estimated, and expected-fee values |
| `/api/analytics` | `kind` (`standings`, `ratings`, `coverage`), relevant date/competition parameters | Historical ratings, standings, or personnel coverage |
| `/api/clubs/{id}/history` | `as_of`, `known_at`, `recorded_at` | Division memberships and match history |
| `/api/clubs/{id}/squad` | `as_of`, `known_at`, `recorded_at` | Dated squad, member ratings, and arithmetic squad averages |
| `/api/clubs/{id}/manager-history` | `as_of`, `known_at`, `recorded_at` | Dated manager tenures and current supported style profiles |
| `/api/clubs/{id}/conditions` | `as_of`, `known_at`, `recorded_at` | Results and condition observations available for the club |
| `/api/clubs/{id}/tactical-matchup` | `opponent_id`, `as_of`, `known_at`, `recorded_at` | Supported team-style comparison and explicit evidence gaps |
| `/api/clubs/{id}/transfers` | optional `manager_id`, `candidate_ids`, `as_of`, `known_at`, `recorded_at` | Manager-fit and feasibility ranking |
| `/api/players/{id}/profile` | `as_of`, `known_at`, `recorded_at` | Player role/style attributes and evidence |
| `/api/players/{id}/ratings` | `as_of`, `known_at`, `recorded_at` | Dated sporting rating history |
| `/api/players/{id}/suitability` | required `manager_id`, `as_of`, `known_at`, `recorded_at` | Player fit by the manager's evidenced role requirements |
| `/api/players/{id}/history` | `as_of`, `known_at`, `recorded_at` | Dated squad registrations and recorded transfers |
| `/api/players/{id}/valuations` | `as_of`, `known_at`, `recorded_at` | Dated valuation history and current value fields |

`status=upcoming` includes scheduled and postponed fixtures; `status=historical`
selects completed fixtures. Otherwise `status` is the canonical fixture status.
Fixtures distinguish known kickoff timestamps from date-only schedules.
Fixture API rows include a `kickoff` descriptor with `known`, `date_only`, or
`unknown` status; date-only rows explicitly flag an unavailable kickoff time.
Fixture rows also expose revision source metadata, observed/recorded/retrieved
timestamps, forecast confidence semantics, and flags for missing forecast or
result coverage.
Conditions and style comparisons only use observations present in the canonical
store. Transfer suggestions use the supplied candidate pool or reviewed
candidate inputs, not an exhaustive market search. Saved forecasts are never
recalculated or modified by this read-only service.
When kickoff UTC is known, the browser formats it in the browser's local
timezone and displays the resolved timezone name.

The browser's competition enablement and historical date range are local
preferences only. The selectable date range is bounded by the earliest and
latest observed canonical fixture dates across competitions. These preferences
do not enable a provider, request data, or claim coverage beyond those observed
records. The refresh preference applies only to the upcoming-predictions screen
and reloads its saved forecast records; it does not trigger provider imports or
generate new predictions.

The browser at `/` provides competition/season browsing, upcoming forecasts,
historical results, club history, squad ratings, manager/style history,
condition statistics, tactical matchups, transfer suggestions, player styles,
and player rating history. Selection states and empty coverage are reported
without implying that missing records exist.
