# Personnel, style profiles, and ratings

Personnel imports accept local UTF-8 JSON exports with canonical IDs. Run
`python -m backend.personnel_import --database data/canonical/football.sqlite --export export.json`.
No detailed remote provider is enabled. The existing OpenFootball adapter supplies
results only; real player/manager coverage remains unavailable until a reviewed
export is supplied. Tests use synthetic evidence, never real coverage claims.

The envelope requires `provider`, `source`, `terms_reference`, explicit
`rights_confirmed: true`, `retrieved_at`, `data_type`, `records`, and `coverage`.
Each record contains `kind`, canonical `data`, and optional `first_known_at`.
Seed identities before dependent records; provider mappings are supported.
Each coverage declaration contains `competition_id`, optional `club_id`,
`effective_from`, exclusive `effective_to`, `status` (available/partial/unavailable),
`complete` (0/1), and `fields_json`. Completeness is a provider assertion about
that exact scope, not inferred from nonempty rows. Retained raw bytes are hashed;
imports are atomic, deterministic on replay, and carry terms and parser provenance.
Absent publication time uses retrieval time conservatively. Failed imports retain
raw evidence but roll back canonical records. Rights confirmation records the
operator's assertion; it does not independently verify a licence.

`player_statistics` records use `profile_input`: player subject, club, competition,
effective date, minutes, position, metric-count dictionary, and definition version.
Optional fixture ID and opposition strength retain match context. Missing metrics
remain missing, and unsupported definitions must not be treated as interchangeable.

`squads` exports use canonical `squad_membership` rows, with exact registration
intervals, first-team status and registration/loan-in/loan-out kinds. Completeness
declarations must include absent members as well as observed players.

`lineups` exports distinguish likely and confirmed starting XIs. Exactly eleven
distinct known players and a participating club are required; the date must match
the fixture. Announcement time belongs in `first_known_at`.

`availability` exports contain injury, suspension or available intervals. An absent
injury row does not establish fitness without complete club/date coverage.

`manager_tenures` exports preserve appointment/departure intervals and manager
identities. Formation and tactical observations require separate club style inputs;
an appointment alone never establishes tactical preferences.

Style v1 maps explicit GK/CB/FB/DM/CM/AM/W/ST positions to weighted attributes.
Inputs are nonnegative counts: passes_completed, chances_created, goals,
progressive_actions, pressures, tackles, aerial_wins, box_entries, saves. Attributes
describe observed action frequency, not proven causal quality. Unsupported positions
require an explicit provider mapping. Missing attributes are never filled with zero.

Roles are inferred scores: distributor, creator, ball winner, target forward,
runner, shot stopper. All role components must exist and be supported by position;
they are separate descriptive signals, not confirmed lineup assignments.

Normalization v1 aggregates per-90 counts within competition, calendar decade,
position, metric definition version, and subject kind. At least three distinct
subjects per metric are required for tie-aware empirical percentiles (0-100).
Missing observations do not add to that metric's minutes denominator. Supplied
dated opposition strength multiplies counts (allowed range 0.5-2); absent strength
uses 1 with an explicit unadjusted flag. Different competitions are normalized
within their own peer groups; no unvalidated absolute league-strength ranking is
claimed. Multi-cohort attributes average supported cohort percentiles equally.
All normalization evidence and its hash are retained. Windows exclude the entire
effective date, include only known/recorded revisions, and default to 365 days.

`player_profile` requires an effective date and knowledge cutoff. It exposes input
revisions/hashes, fitted peer evidence, position, roles, sample count, minutes,
recency and missing-data flags. Confidence combines minutes/900, samples/5,
exponential recency decay (180 days), and attribute coverage, each capped at 1.
This is an evidence heuristic, not a probability. `save_profile` stores a content
addressed dated snapshot; revised evidence produces a new ID and preserves originals.

`club_statistics` exports supply club profile inputs with consistent count definitions.
Manager styles use only club observations falling within an unambiguous dated
manager tenure. Possession is observed seconds divided by observed minutes*60;
tempo, pressing, high-regain defensive-line proxy, transitions, width, buildup,
and set pieces expose count-per-90 signals and per-attribute evidence denominators.
They describe observed teams under a manager, not proven personal preferences.
Absent metrics stay unavailable. Manager profiles include tenure revision references.

Team profiles reset observed evidence at the current unambiguous manager tenure,
retain dated registration references, and report confirmed historical formation
counts. Unknown/ambiguous tenures leave team styles unavailable. Date windows and
source revisions allow repeated dated snapshots to reflect new evidence and squad
changes. Run `python -m backend.profiles --database DB --kind player --subject ID
--as-of YYYY-MM-DD --known-at OFFSET_TIMESTAMP --save`; manager/club are also supported.

Sporting rating v1 is the weighted arithmetic mean of all position-required
attribute percentiles on 0-100. It requires 450 observed minutes and three rows,
plus three peers for every required metric. No missing component is silently
reweighted. Weights, full source profile, missing attributes and methodology are
retained. This initial cohort-relative heuristic is separate from market value;
it is not yet an empirically validated absolute cross-league quality scale.

Stored ratings have stable player/date/methodology IDs and immutable canonical
revision histories. Saving a changed calculation appends a revision; replay adds
none. New methods get distinct IDs. Derived outputs are observed when generated,
never backdated to imply historical publication. Historical calculations can be
recomputed from eligible source evidence; `dated_rating` selects only then-known
outputs with an eligible input cutoff and exact effective date.

`active_squad` resolves effective, then-known registrations; deduplicates players;
includes explicitly first-team loan-ins; and removes loan-outs from the owner.
Exclusive loan end dates restore owner membership. Unknown first-team designation
or incomplete/missing scoped squad coverage prevents a complete full-squad claim.

The primary `team_rating.full_squad` is the unweighted arithmetic mean over every
resolved first-team member. Each member lists its dated saved rating revision or
the recomputed evidence-bearing calculation. Confidence is the least member
confidence. Empty, incomplete, or partly unrated squads have no primary value.

Fallback v1 carries only a then-known rating from the same sporting methodology,
at most 180 days old. Confidence is half the source confidence times exp(-age/180),
and must remain at least 0.2. Every estimate exposes its source date, ID, revision,
age and fallback version. No default positional or league average is invented.

Unavailable means list every unrated player, preserve the full denominator/member
list, and expose `unrated_players_without_supported_fallback`. Even fully rated
observed players cannot establish a full mean when squad coverage is partial.

Starting-XI means require an explicitly selected fixture and one eligible lineup
on the rating date. Confirmed lineups take priority over likely ones, and status
remains visible. Eleven distinct active registered first-team players are required;
invalid or ambiguous membership is unavailable. The XI mean remains separate from
the full-squad mean and exposes its own member list and lineup revision.

Available-squad means remove then-known injuries and suspensions and require
complete scoped availability and squad coverage. Conflicting fit/unavailable
states prevent a value. Output includes included/excluded IDs, state revisions,
coverage revisions and a separate mean. The primary mean still includes absentees.
Run `python -m backend.ratings --database DB --kind club --subject CLUB_ID --as-of
YYYY-MM-DD --known-at OFFSET_TIMESTAMP --fixture FIXTURE_ID --save` (fixture and
save are optional). `--kind player` calculates a player rating. Saved team rating
components retain all separate means, members, coverage and source references.

Historical membership tests cover exclusive transfer dates, later registration
corrections, reserve exclusions and unknown first-team status. Eligibility filters
historical revision payloads rather than current projections.

Reproducibility checks compare complete player/team payloads, snapshot replay,
future-evidence isolation and five synthetic league cohorts. CLI checks exercise
independent profile and rating stages against temporary SQLite databases. These
prove implementation contracts; they do not establish real personnel coverage.

Loan acceptance verifies owner exclusion, borrower inclusion, explicit first-team
designation, arithmetic means on each side, exclusive return boundaries and later
loan-record corrections without changing earlier queries.

Missing-rating acceptance rejects expired, low-confidence, future and later-known
priors. Each required rating attribute must itself meet the minutes/sample minimum;
evidence for another metric or past position cannot satisfy it. Attribute-specific
sample/minutes/recency/confidence and revisions are exposed in the player profile.

Manager and team formation counts use confirmed, dated, tenure-attributable lineups
within the same 365-day window. Incompatible tactical metric definitions are not
merged into one attribute. Player rating confidence uses the least required
attribute confidence. Fixture-linked statistics must agree with the fixture's
competition, participating club and actual date; possession cannot exceed minutes.

Example export (synthetic; seed `example-player`, `example-club` and competition
identities first). A single row is deliberately insufficient for a sporting rating:

```json
{
  "provider": "example-local",
  "source": "synthetic:example",
  "terms_reference": "synthetic example owned by the operator",
  "rights_confirmed": true,
  "retrieved_at": "2026-10-09T09:00:00Z",
  "data_type": "player_statistics",
  "coverage": [{
    "competition_id": "eng-premier-league", "club_id": "example-club",
    "effective_from": "2026-10-01", "effective_to": "2026-10-09",
    "status": "partial", "complete": 0, "fields_json": ["passes_completed"]
  }],
  "records": [{
    "kind": "profile_input", "first_known_at": "2026-10-08T20:00:00Z",
    "data": {
      "id": "example-statistic", "subject_kind": "player", "subject_id": "example-player",
      "club_id": "example-club", "competition_id": "eng-premier-league",
      "effective_date": "2026-10-08", "position": "CM", "minutes": 90,
      "definition_version": "example-counts-v1", "metrics_json": {"passes_completed": 40}
    }
  }]
}
```

Exports must contain nonoverlapping observation windows and stable canonical IDs;
provider disagreement resolution remains an operator responsibility. Current
decade cohorts, action-frequency proxies, opposition multipliers, role weights and
confidence/fallback thresholds are initial heuristics. Validate their predictive
contribution chronologically in later milestones before using them as evidence of
absolute quality or tactical advantage.
