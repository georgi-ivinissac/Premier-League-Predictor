# Historical results features

Step 57 adds `backend.features.build_fixture_features(store, fixture_id, forecast_at, window=5)`. The CLI exposes the same query:

```powershell
python -m backend.features --fixture CANONICAL_FIXTURE_ID --forecast-at 2023-09-15T10:00:00Z --window 5
```

The target fixture and past result revisions must be available at the forecast's UTC information cutoff. An independent `--recorded-at` freezes canonical recording eligibility. A forecast at or after a known target kickoff is rejected. Unknown target kickoff instants are explicitly flagged; date-only data cannot prove intraday forecast timing.

All same-day matches are conservatively excluded, including matches with known kickoff instants: a kickoff timestamp alone does not prove completion. Past completed played results are selected in the target competition, across season boundaries. Other divisions, awarded decisions, knockout rounds, extra-time/shootouts, the target result, and future matches are excluded. No present-day table or final-season aggregate supplies features. Administrative deductions do not change played form.

Each club's latest N eligible results produce W/D/L counts/rates, chronological outcomes, and a fixed 3/1/0 form index and its per-game average. This is a form index, not an official historical points table. Every block carries sample size, window size, missing/sparse flags, and the fixture/result revision IDs used. Same-date ordering within a club's history is flagged; canonical IDs stabilize presentation without claiming a known kickoff order.

The real sources were observed in 2026. A historical contemporary query cannot use them to establish what was known in 2023. `--retrospective` explicitly reconstructs earlier match-date features using currently available revisions and labels them `retrospective_sources_not_contemporary_evidence`; it does not certify historical availability or correction-free backtesting. It still excludes all target-day and future outcomes.

Feature JSON includes the implementation version, competition/season, target revision, forecast/information/recording cutoffs, and excluded-record reasons. Missing histories produce null rates rather than guessed averages. These steps produce features, not fitted models or forecasts.

## Step 58: Home and away performance

Each club has independent `venue.home` and `venue.away` form blocks. Filter by designated venue before taking each latest-N window, so a run of away matches cannot erase the club's older home history. Rates use each block's actual sample size; absent venue history remains null and flagged. Venue blocks use the same strict date and information cutoffs as overall form.

Known neutral-site fixtures remain in overall form but enter neither venue block. Unknown neutrality uses the provider's home/away designation and flags `neutral_site_unverified`, rather than asserting a verified venue advantage. The excluded neutral-match count covers all eligible club history in the queried competition.

## Step 59: Historical goals

Overall and each venue window expose regular-time goals for/against, goal difference, per-game averages, clean-sheet and scoreless rates, both-teams-scored frequency, and the frequency of totals above 2.5 goals. Club orientation determines scored/conceded values. Counts and observed totals remain zero for empty samples, while averages and rates remain null.

First/second-half scoring and conceding averages require halftime scores for every match in the block. Partial coverage exposes `halftime_sample_size`, null half averages, and `halftime_unavailable`; it never substitutes zero for missing halftime scores. Second-half goals subtract known halftime goals from regular-time totals. Neither additional extra-time nor shootout goals contribute. Each goals block identifies its source revisions and actual denominator.

## Step 60: Opposition strength

`opposition.target_opponent` summarizes the target opponent's latest-N eligible league matches, excluding matches against the subject club. `recent_opponents` does the same for each opponent in the subject's overall form window. These are **strength proxies at the target forecast cutoff**, not estimates of what each opponent's strength was before an earlier encounter. No result dated on/after the target forecast day is used.

Recent-opposition averages weight each opponent by its appearances in the club's form window. They expose mean fixed-index points per game and mean goal difference per game, plus the target opponent's points-index difference from that recent opposition. Excluding games against the subject prevents the subject's own results from mechanically driving its opponents' estimated strength. Every opponent has separate sample-size and source-revision evidence.

Coverage counts and ratios include opponents lacking independent history. If any encounter is uncovered, aggregate recent-opposition means remain null rather than silently dropping weaker-covered opponents. Missing target-opponent history and short opponent windows have explicit flags. Profiles stay in the target competition across seasons: promoted clubs with no observed history there are not assigned invented cross-division strength. This is an uncalibrated results proxy, not a player/team rating or fitted strength model; competition weighting and evaluation remain later milestones.

See [verification evidence](../reports/results-feature-verification.md) for tests and retained-data samples across the five initial leagues.

Steps 61–75 use these snapshots in [auditable baseline forecasts](results-baselines.md).
The frequency and Poisson estimators fit league results directly, while retaining
the form/venue/goals/opposition snapshots as evidence. The completed
[baseline verification](../reports/baseline-verification.md) includes chronological
evaluation and a revision-aware leakage audit; richer feature-driven models remain
later work.
