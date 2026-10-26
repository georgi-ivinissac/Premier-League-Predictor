# Football Predictor - Milestones

Based on [PLAN.md](PLAN.md). Steps are numbered continuously across milestones, with one independently checkable action per step. Work through these milestones in order; mark a step complete only when its implementation and relevant validation are finished. Decisions for steps 1-98 are recorded in [IMPLEMENTATION_DECISIONS.md](IMPLEMENTATION_DECISIONS.md). Historical import evidence is published in [the verification report](../reports/verification.md), with [coverage](../reports/coverage.md) and [provider requirements](../docs/provider-audit.md). Steps 27-45 are documented in [canonical data contracts](../docs/canonical-data.md) and [canonical verification](../reports/canonical-verification.md). Steps 46-56 have [query and standings contracts](../docs/historical-standings.md) and [acceptance evidence](../reports/milestone2-verification.md).

## Current progress

Milestones 1-7 are implemented (steps 1-157), with the real-data limits below. The checklist marks
**157 of 212 steps complete**. Frontend steps 161-175 remain pending.
The merged results-only baseline work includes frequency and Poisson forecasts,
chronological evaluation, immutable forecast tracking, settlement, and leakage
audits. The milestone 6 verification recorded **218 passing tests**; five-league baseline evaluations reproduce
across **1,438 fixtures**. See [baseline verification](../reports/baseline-verification.md)
for measured results and historical-source limitations.

Milestone 4 adds local personnel exports, dated evidence-bearing styles, versioned
sporting ratings and reproducible full-squad, starting-XI and available-squad
arithmetic means. No detailed remote provider is enabled; real personnel coverage
remains unavailable until reviewed exports are supplied. See [personnel contracts](../docs/personnel-ratings.md)
and [verification](../reports/milestone4-verification.md).

Milestones 5 and 6 add dated tactical and condition inputs, results-only fallbacks,
chronological model comparison, validation-based selection, immutable registries,
forecast snapshots, lifecycle audits and historical performance analytics. All five
leagues reproduce **539 validation and 899 final test fixtures**. Missing real
personnel and environmental coverage prevents measured tactical/rating benefit
claims. See [contracts](../docs/tactical-analytics.md) and
[measured verification](../reports/milestones5-6-verification.md).

Milestone 7 adds dated manager fit, role/depth rankings, transfer feasibility,
separate value/fee fields, comparable-transfer ranges, currency conversions and
chronological evaluation with explicit selection bias. **26 focused tests pass**
and the five-league synthetic acceptance reproduces; real recruitment/valuation
benefit remains unmeasured. Full-suite validation currently encounters a Windows
Application Control block on an existing scikit-learn DLL. See
[contracts](../docs/recruitment-valuations.md) and [verification](../reports/milestone7-verification.md).

**Next: step 158**, the API contract, begins milestone 8.
Steps 158-212 remain pending.

## Milestone 1: Competition configuration and historical imports

**Status: complete (steps 1-26).**

1. [x] Decide whether to restore or replace the deleted dataset importer.
2. [x] Decide whether to restore or replace the deleted standings script.
3. [x] Define the competition registry schema, including stable IDs, divisions, season formats, historical names, types, and promotion/relegation links.
4. [x] Register the five initial top divisions: Bundesliga, Premier League, La Liga, Ligue 1, and Serie A.
5. [x] Register the lower divisions needed to follow tracked clubs historically.
6. [x] Configure provider-to-competition mappings.
7. [x] Configure secure provider credential loading.
8. [x] Configure the historical range with a default start year of 2000.
9. [x] Configure download caching.
10. [x] Configure provider refresh intervals.
11. [x] Configure offline operation.
12. [x] Audit provider coverage for each required competition, season, and data type.
13. [x] Verify provider licensing and access limits.
14. [x] Import available historical results, including 1999/2000 records needed to capture matches played in 2000.
15. [x] Resolve each tracked club's division membership by season.
16. [x] Import the opponent context needed for lower-division analysis.
17. [x] Retain raw provider downloads.
18. [x] Record download provenance, including retrieval time, source, hash, parser version, and row counts.
19. [x] Implement retries that respect provider rate limits.
20. [x] Implement deterministic record deduplication.
21. [x] Define provider precedence for overlapping records.
22. [x] Produce a report of conflicting provider records.
23. [x] Publish the competition/season/data-type coverage report.
24. [x] Document provider requirements for missing player and manager data.
25. [x] Verify a promoted/relegated club's imported history across divisions.
26. [x] Verify that an additional league can be enabled without changing the prediction pipeline.

**Complete when:** all five initial leagues import successfully, a club's division changes are demonstrated, and coverage gaps are documented.

## Milestone 2: Canonical data, dated histories, and standings

**Status: complete (steps 27-56).**

27. [x] Define canonical competition and season schemas.
28. [x] Define canonical club, player, manager, and venue schemas.
29. [x] Define canonical fixture, result, and match-statistics schemas.
30. [x] Define canonical squad, contract, and transfer schemas.
31. [x] Define canonical rating, valuation, and prediction schemas.
32. [x] Map provider identifiers to canonical entity IDs.
33. [x] Resolve historical aliases without merging distinct clubs or players.
34. [x] Store club competition membership with effective dates.
35. [x] Store player registrations and loans with effective dates.
36. [x] Store manager tenures with effective dates.
37. [x] Store contracts with effective dates.
38. [x] Normalize known kickoff times to UTC while preserving source timezones.
39. [x] Preserve date-only precision when kickoff times are unknown.
40. [x] Record fixture postponement history.
41. [x] Store regular-time, extra-time, and penalty results separately.
42. [x] Record competition rounds and neutral-venue flags.
43. [x] Store event timestamps.
44. [x] Store first-known timestamps where available.
45. [x] Version record revisions with provenance.
46. [x] Separate raw, canonical, derived, and output storage.
47. [x] Implement imported-record validation.
48. [x] Quarantine invalid records with reasons.
49. [x] Calculate standings using applicable competition rules.
50. [x] Test provider record parsing.
51. [x] Test identity resolution.
52. [x] Test historical division membership.
53. [x] Test dated player registration and loan handling.
54. [x] Test timezone and date-only handling.
55. [x] Test competition-specific standings rules.
56. [x] Verify historical as-of-date queries for matches, squads, managers, and standings.

Implementation and rule scope: [historical standings](../docs/historical-standings.md). Evidence: [milestone 2 verification](../reports/milestone2-verification.md). Shipped rules are audited for 2023/24; unconfigured historical rules and missing personnel data are explicitly flagged.

**Complete when:** historical matches, squads, managers, and standings can be queried for a date with correct membership and explicit missing-data flags.

## Milestone 3: Results-only forecasts and initial tracking

**Status: complete (steps 57-75).**

57. [x] Build historical form features using only pre-match information.
58. [x] Build home/away performance features.
59. [x] Build historical goals features.
60. [x] Build opposition-strength features.

Steps 57–60: [results feature contracts](../docs/result-features.md) and [verification](../reports/results-feature-verification.md). Features enforce pre-match information/date cutoffs and expose sparse-history flags; historical source reconstruction requires explicit retrospective mode.

61. [x] Implement the home/draw/away frequency baseline.
62. [x] Implement a Poisson baseline for regular-time outcome probabilities and expected goals.
63. [x] Define chronological train/validation/test splits.
64. [x] Fit feature transformations using training data only.
65. [x] Implement rolling chronological backtests.
66. [x] Calculate log loss and Brier score.
67. [x] Assess probability calibration.
68. [x] Calculate supporting accuracy, macro F1, and goal-error metrics where applicable.
69. [x] Save forecasts with forecast time, data cutoff, versions, confidence, and explanations.
70. [x] Preserve original forecasts when revisions are issued.
71. [x] Settle forecasts after completed fixture results arrive.
72. [x] Record forecast revisions, postponements, voids, and result corrections as separate events.
73. [x] Verify reproducible baseline forecasts across all five leagues.
74. [x] Verify reproducible chronological baseline evaluations.
75. [x] Audit baseline features for future-information leakage.

**Complete when:** repeatable results-only predictions are evaluated chronologically and remain auditable after results arrive. Together, milestones 1-3 deliver the plan's first concrete milestone.

Steps 61–75: [baseline and tracking contracts](../docs/results-baselines.md) and
[five-league verification, chronological measurements, and leakage audit](../reports/baseline-verification.md).
Historical measurements explicitly reconstruct currently retained sources; original
historical source availability remains unproven. Forecast records and lifecycle
events preserve versions, snapshots, and original probabilities.

## Milestone 4: Playing styles, player ratings, and team averages

**Status: complete (steps 76-98), with real personnel coverage unavailable until reviewed exports are supplied.**

76. [x] Import available player statistics with dated coverage.
77. [x] Import available squad membership with dated coverage.
78. [x] Import available lineups with dated coverage.
79. [x] Import available injuries and suspensions with dated coverage.
80. [x] Import available manager tenures with dated coverage.
81. [x] Define position-aware player attributes.
82. [x] Define tactical roles.
83. [x] Normalize profile inputs for competition, era, minutes, and opposition strength.
84. [x] Build dated player style profiles with evidence, sample size, recency, and confidence.
85. [x] Build dated manager style profiles with evidence, sample size, recency, and confidence.
86. [x] Build evolving team style profiles with evidence, sample size, recency, and confidence.
87. [x] Define the player-rating methodology on an initial 0-100 scale, separately from market value.
88. [x] Version player ratings by effective date and methodology.
89. [x] Resolve active registered first-team squads for each rating date, including loaned-in players and excluding loaned-out players.
90. [x] Calculate the primary team rating as the unweighted arithmetic mean of the dated full-squad player ratings.
91. [x] Define supported fallback estimates for unrated players with explicit confidence.
92. [x] Mark the full-squad average unavailable when an unrated player has no supported fallback.
93. [x] Calculate a separate starting-XI average with explicit membership.
94. [x] Calculate a separate available-squad average with explicit membership.
95. [x] Test historical squad membership used in ratings.
96. [x] Test reproducibility of player and team ratings.
97. [x] Test loan inclusion and exclusion in team averages.
98. [x] Test missing-rating and fallback behavior.

**Complete when:** dated profiles and player/team ratings expose their evidence and uncertainty, and team averages can be reproduced from squad membership.

Steps 76-98: [personnel/style/rating contracts](../docs/personnel-ratings.md) and
[acceptance evidence with explicit real-data gaps](../reports/milestone4-verification.md).
Initial rating and style methods are transparent heuristics; their predictive
contribution and absolute cross-league quality are not yet validated.

## Milestone 5: Tactical and condition-aware predictions

**Status: complete (steps 99-125), with explicit real personnel/environmental and non-league coverage limits.**

99. [x] Derive tactical matchup features from supported style profiles.
100. [x] Add dated player and team rating features.
101. [x] Add pre-forecast player availability features.
102. [x] Add lineup features that distinguish likely from confirmed lineups.
103. [x] Add rotation features.
104. [x] Add positional-balance features.
105. [x] Add rest-day features.
106. [x] Add fixture-congestion features.
107. [x] Add travel features.
108. [x] Add venue and neutral-ground features.
109. [x] Add known local kickoff-time features.
110. [x] Add season-phase features.
111. [x] Add reliable weather and pitch features where available before the forecast.
112. [x] Enable domestic-cup prediction context.
113. [x] Enable continental-competition prediction context.
114. [x] Enable friendly-match prediction context.
115. [x] Enable lower-division prediction context.
116. [x] Validate competition weighting and opposition-strength adjustments.
117. [x] Calculate condition-based team statistics with sample sizes and uncertainty.
118. [x] Calculate condition-based manager statistics with sample sizes and uncertainty.
119. [x] Implement pooled estimates for sparse condition groups.
120. [x] Implement results-only fallback features for absent tactical or timing data.
121. [x] Add explicit missing-data indicators.
122. [x] Evaluate logistic regression against the baselines where supported by the data.
123. [x] Evaluate gradient boosting against the baselines where supported by the data.
124. [x] Evaluate calibrated goal models against the baselines where supported by the data.
125. [x] Measure the contribution of tactical, rating, and condition features using chronological evaluation.

**Complete when:** forecasts across the five leagues use supported tactical and contextual inputs with documented fallback behavior and measured performance.

## Milestone 6: Model selection and performance analytics

**Status: complete (steps 126-143).** See [measured verification](../reports/milestones5-6-verification.md).

126. [x] Compare model performance by league, season, division transition, competition type, manager change, confidence, and data coverage.
127. [x] Select models using validation results.
128. [x] Confirm selected model performance on the reserved final test period.
129. [x] Maintain a versioned model registry.
130. [x] Maintain a versioned feature registry.
131. [x] Maintain a versioned profile and rating registry.
132. [x] Maintain a versioned evaluation dataset registry.
133. [x] Preserve forecast feature snapshots.
134. [x] Verify prediction settlement history.
135. [x] Verify forecast and result revision history.
136. [x] Report rolling model performance.
137. [x] Report model drift.
138. [x] Report probability calibration.
139. [x] Report historical standings.
140. [x] Report player and team rating changes.
141. [x] Report statistics under supported historical conditions.
142. [x] Document model limitations and sparse samples.
143. [x] Document the measured contribution of each feature group.

**Complete when:** reproducible reports explain model selection and performance, and every settled forecast can be traced to its original inputs and versions.

## Milestone 7: Manager fit, transfer candidates, and valuations

**Status: implemented (steps 144-157), with real personnel/transfer evidence unavailable.**

144. [x] Score current squad members against each manager's preferred roles and system.
145. [x] Score external candidates against each manager's preferred roles and system.
146. [x] Rank suitable players by role with explanations of strengths, gaps, squad balance, and depth.
147. [x] Rank plausible transfers using fit, contribution, age, availability, contract/loan status, fees, available wages, budget, and eligibility.
148. [x] Label recommendations, sourced transfer reports, and completed transfers separately with timestamps and uncertainty.
149. [x] Estimate dated player market-value ranges from supported performance, age, position, contract, injury, and comparable-transfer evidence.
150. [x] Store published values, model-estimated market values, and expected transfer fees as separate fields.
151. [x] Record valuation currencies.
152. [x] Record exchange-rate dates for currency conversions.
153. [x] Mark values unavailable when evidence is insufficient.
154. [x] Evaluate manager-player fit against later role and performance observations.
155. [x] Evaluate transfer rankings against simple baselines.
156. [x] Evaluate valuations against later observed fees.
157. [x] Document undisclosed fees and selection bias in valuation evaluation.

**Complete when:** club/manager views explain suitable players and feasible candidates, and player profiles show dated values or explicit evidence gaps.

## Milestone 8: API and responsive frontend

**Status: in progress (steps 158-170 complete; steps 171-186 pending).**

158. [x] Define the API contract for fixtures, forecasts, standings, profiles, ratings, recruitment, valuations, and analytics.
159. [x] Implement the defined API endpoints.
160. [x] Build league and season browsing.
161. [x] Build the upcoming-predictions view.
162. [x] Build the historical-results view.
163. [x] Build club histories spanning top and lower divisions.
164. [x] Build the club squad and average-rating view.
165. [x] Build the club manager and style-history view.
166. [x] Build the club condition-statistics view.
167. [x] Build the club tactical-matchup view.
168. [x] Build the club transfer-suggestions view.
169. [x] Build the player role and style view.
170. [x] Build the player rating-history view.
171. [x] Build the player manager-suitability view.
172. [x] Build the player club-history view.
173. [x] Build the player valuation view with dates and confidence.
174. [x] Add competition-enablement settings with provider-coverage limits.
175. [x] Add historical-range settings.
176. [x] Add refresh-preference settings.
177. [x] Add competition, season, club, manager-tenure, date-range, and condition filters.
178. [ ] Display known kickoff times in the user's timezone.
179. [ ] Flag date-only fixtures.
180. [ ] Display sources, freshness, confidence, and missing coverage.
181. [ ] Label forecasts, results, recommendations, and estimates distinctly.
182. [ ] Implement loading states.
183. [ ] Implement empty and sparse-data states.
184. [ ] Implement failed-request states.
185. [ ] Verify desktop workflows.
186. [ ] Verify mobile workflows.

**Complete when:** users can explore the five leagues, inspect prediction evidence and historical club records, and review recruitment, values, and coverage on desktop and mobile.

## Milestone 9: Unified application and release readiness

187. [ ] Add the top-level application entry point.
188. [ ] Expose each implemented stage through its matching `import`, `profiles`, `rate`, `train`, `predict`, `settle`, `recruit`, `value`, `analytics`, or `serve` subcommand.
189. [ ] Verify that each workflow stage can run independently.
190. [ ] Define the default workflow's execution order and dependency checks.
191. [ ] Make the default workflow respect caches, refresh settings, and trained-model availability.
192. [ ] Centralize application configuration.
193. [ ] Organize data, features, models, forecast history, recruitment/valuation outputs, and service artifacts.
194. [ ] Add structured logging.
195. [ ] Add incremental imports.
196. [ ] Add scheduled refreshes.
197. [ ] Make supported runs deterministic.
198. [ ] Provide actionable failure messages.
199. [ ] Estimate storage requirements before enabling extensive historical event-level imports.
200. [ ] Estimate provider API costs before enabling extensive historical event-level imports.
201. [ ] Update project-facing naming to Football Predictor.
202. [ ] Document setup instructions in the README.
203. [ ] Document provider requirements and data coverage in the README.
204. [ ] Document application startup in the README.
205. [ ] Document troubleshooting in the README.
206. [ ] Exclude credentials from source control.
207. [ ] Exclude generated artifacts from source control except intentional fixtures or release outputs.
208. [ ] Run an end-to-end check from import through prediction settlement and service output.
209. [ ] Run representative multi-league recruitment checks.
210. [ ] Run representative multi-league rating checks.
211. [ ] Verify the documented workflow from a fresh checkout.
212. [ ] Verify that outputs can be traced to configuration, data, and model versions.

**Complete when:** the full application runs from one documented entry point with reproducible outputs and verified end-to-end behavior.
