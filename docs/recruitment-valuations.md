# Recruitment and valuations

## Step 144: current squad fit

`backend.recruitment.squad_fit` resolves dated first-team membership (including
loans) and scores supported roles with `player_fit`. Reviewed manager requirements
declare a system, role positions, attribute targets on the existing peer-percentile
scale and required depth. They are assumptions with source revisions, not inferred
automatically from team results. Observed manager profiles accompany them.
Each score is mean target attainment, capped at 100 per attribute, with strengths,
gaps, incompatible positions, missing attributes and evidence confidence exposed.
Unknown requirements and incomplete squad coverage remain explicit.

Import rights-confirmed local exports with `data_type: recruitment` through
`python -m backend.personnel_import`; the existing envelope retains raw bytes,
source hashes, publication timestamps and dated coverage. `recruitment_input`
supports `manager_requirements`, `candidate` and `club_constraints`, with canonical
subject IDs, effective intervals, definition versions and reviewed `details_json`.
Analyses enforce effective and knowledge dates and optional recording cutoffs.

Step 145: `external_fit` scores a supplied, deduplicated pool through the same
dated manager requirements and excludes active first-team squad members.
Unknown identities, incompatible positions and unsupported profiles have no score.
The candidate pool is explicitly incomplete; inclusion does not imply interest.

Step 146: `rank_roles` orders current players and alternatives by fit, breaking
ties by canonical ID. Strengths and gaps accompany every entry. Required depth is
compared with players meeting every target; depth gaps require complete squad
coverage. Role counts overlap and do not assert a feasible starting formation.

Step 147: `rank_transfers` sorts feasibility, role depth need, then a transparent
70% fit / 30% sporting-rating contribution proxy. Reviewed club constraints declare
currency, individual fee budget, annual wage budget and age range. Candidate inputs
declare transfer availability, per-club eligibility, optional annual wage/currency
and loan release permission. Dated contracts, registrations, availability and
expected-fee ranges supply further evidence. Unknown facts stay unknown; explicit
failures are blockers. The fee upper bound must fit the budget. Different currencies
require conversion before affordability comparisons. Depth needs require complete
membership. This is a candidate ranking, not a spending plan or a causal contribution
model; eligibility is reviewed evidence rather than an implementation of every
jurisdiction's registration law. Age is an explicit club policy, not a learned bonus.

Step 148: `transfer_activity` keeps timestamped suggestions, sourced reports,
cancelled reports and completed transfers distinct. `save_recommendation` retains
an immutable, content-addressed input/output snapshot as an event, known only when
generated; historical reconstruction never backdates its publication. Sources and
uncertainty accompany each category. Run rankings with:

```powershell
python -m backend.recruitment --database data/canonical/football.sqlite --club CLUB --manager MANAGER --candidates PLAYER1 PLAYER2 --as-of 2026-10-10 --known-at 2026-10-10T00:00:00Z --save
```

Step 149: `estimate_market_value` selects up to ten distinct players' earlier
completed permanent transfers from the preceding three years, same position and
currency, with ages within five years. Similarity uses dated sporting rating, age,
remaining contract duration and known injury status. Comparable features must have
been available at the transfer date; later corrections do not enter them. At least
three independent comparables and complete target features are required. The range
is the observed fee span; the center is inverse-distance weighted. Neither the span
nor confidence is a calibrated probability. This transparent heuristic does not
establish absolute cross-league value or infer transfer fees from sporting ratings.
`save_valuation` stores the full dated evidence and methodology in canonical history.

Step 150: `player_values` exposes `published`, `estimated_market` and `expected_fee`
independently, selecting the latest eligible effective date for each. Ambiguous
same-date sources stay unavailable. A market estimate never substitutes for an
expected asking/transfer fee. Published values and expected fees arrive as separate
canonical valuation records through reviewed local exports, with source provenance.

Step 151: every available value, disclosed fee and known wage records its currency.
Currency fields and reviewed monetary constraints require explicit uppercase
three-letter codes; syntax validation does not certify a currency's legal status.
Comparable fees from different currencies are excluded rather than silently pooled.

Step 152: reviewed local `exchange_rate` records declare base currency, quote
currency, effective date, positive direct rate and definition version. `convert_value`
selects the latest unique rate available by both the value date and knowledge cutoff.
The converted record retains original amounts, rate/source revision and
`exchange_rate_date`. Missing, ambiguous and future rates are rejected. No live rate
is fetched, inversion assumed, or missing rate invented. Historical rates may be
old; their dates remain visible. Save a converted value explicitly if it should
be used for a club's fee comparison; ambiguous same-date value records need source
resolution rather than automatic precedence.

Step 153: unsupported positions, unknown ages, missing or ambiguous contract
duration, unavailable injury status, stale/missing ratings, rating confidence below
0.2 and fewer than three independent comparables produce `unavailable`, null amounts
and explicit flags. No zero or invented price fills a gap. Run one player or every
dated tracked player (including unavailable outputs):

```powershell
python -m backend.valuations --database data/canonical/football.sqlite --all --as-of 2026-10-10 --known-at 2026-10-10T00:00:00Z --currency EUR --save
```

Step 154: `save_fit` retains immutable fit snapshots. `evaluate_fit` pairs each
with the first later reviewed `recruitment_fit_observation` within 180 days for the
same player and manager. Imports declare role, minutes, a 0-100 performance index
and its definition version. Outputs include role adoption and pairwise performance
concordance, grouped by metric definition; absent observations remain unavailable.
Same-day/prior outcomes and other managers are excluded. Retrospective snapshots
are identified; observed associations do not establish causal benefit.

Step 155: `evaluate_transfers` compares saved ranking order with sporting-rating,
lowest-fee and canonical-ID baselines on the identical supplied pool. Precision and
recall at k and reciprocal rank use later completed permanent/loan moves within
180 days. Mature horizons and complete destination-club transfer coverage are
required before non-moves become negatives. Outside-pool moves are reported.
Mixed currencies disable the fee baseline. Completion is a choice proxy, not
sporting success. Use `transfers`, `contracts` and `valuations` local export
capabilities to declare their coverage independently of recruitment assumptions.

Step 156: `evaluate_valuations` pairs the latest eligible value of each kind and
currency with its first later completed permanent transfer within 180 days. It
reports absolute/signed error and empirical range coverage separately by kind and
currency, with snapshot/source revisions. Undisclosed fees are excluded, disclosed
zero fees remain observations and currency mismatches are excluded. Retrospective
estimates are identified. No later fee trains the earlier comparable estimate.

Step 157: valuation evaluations expose disclosure rate, paired/scored counts and
exclusion reasons. Undisclosed fees remain null, distinct from disclosed free moves.
The evaluated population excludes non-transferred players and private negotiations;
disclosure and candidate-pool selection can bias results. Add-ons, taxes, wages and
loan obligations can make sourced fees incomparable. These metrics describe the
observed sample, not general valuation accuracy or causal recruitment benefit.
No real benefit is measured until reviewed personnel and transfer evidence arrives.
See [five-league acceptance](../reports/milestone7-verification.md).

```powershell
python -m backend.recruitment_evaluation --database data/canonical/football.sqlite --evaluated-at 2026-10-10T00:00:00Z
python -m backend.verify_recruitment --report reports/milestone7-verification.md
python -m unittest tests.test_recruitment tests.test_valuations tests.test_recruitment_evaluation
```

Recruitment and value outputs keep effective dates, knowledge/recording cutoffs,
methodology versions and exact source revisions. Saved derived outputs become
known when generated. Currency-converted expected fees are selected in the club's
budget currency. Candidate availability and fee budgets are individual constraints;
a returned list does not authorize or forecast any transfer.

Example reviewed manager input (inside the local export's canonical data object):

```json
{
  "id": "manager-requirements-2026",
  "kind": "manager_requirements",
  "subject_id": "MANAGER",
  "effective_from": "2026-07-01",
  "effective_to": "2027-07-01",
  "definition_version": "reviewed-requirements-v1",
  "details_json": {
    "reviewed": true,
    "system": "4-3-3 possession",
    "roles": {
      "creator": {"positions": ["CM"], "targets": {"passing": 60, "creation": 60}, "depth": 2}
    }
  }
}
```

The surrounding export must cite the source/terms, confirm rights, retain retrieval
time and declare coverage. A reviewer supplies requirements and eligibility; the
system does not invent manager preferences or legal permission from missing data.
