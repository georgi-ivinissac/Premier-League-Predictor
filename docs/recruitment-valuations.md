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
