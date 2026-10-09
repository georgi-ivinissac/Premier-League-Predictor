# Results baseline verification: steps 61–75

Validated October 9, 2026 against retained canonical data. Contracts: [results baselines](../docs/results-baselines.md).

## Automated checks

The full suite passes **135 tests** in the project virtual environment with pinned tzdata 2026.5. Baseline, split/transform, metrics, forecast tracking, reproducibility, and leakage tests cover hand-calculated probabilities/scores, sparse fallbacks, immutable originals/events, pending/completed settlement, postponements, cancellation, corrections, revision links, information/recording boundaries, future results, and future UTC kickoffs. Run `python -m unittest discover -s tests -v` after activating the documented environment.

## Five-league forecast replay

For the first retained fixture on/after October 1, 2023, both frequency and Poisson full forecast JSON reproduce exactly on repeated calls. All training dates precede the target/forecast day and exclude the target fixture. Each forecast preserves a dataset hash and revision evidence.

| League | Fixture | Training matches | Frequency H/D/A | Poisson H/D/A | Poisson home/away goals |
| --- | --- | ---: | --- | --- | --- |
| eng-premier-league | `match-2f765f385a046767db856626` | 8992 | 0.459922/0.248249/0.291829 | 0.410480/0.248833/0.340686 | 1.508387/1.352867 |
| ger-bundesliga | `match-82f405bfb4154219daf16af9` | 4030 | 0.453013/0.242003/0.304984 | 0.294164/0.242862/0.462974 | 1.259624/1.639817 |
| esp-la-liga | `match-0e57430de02cc83da2f46170` | 4254 | 0.460888/0.251821/0.287292 | 0.715783/0.191594/0.092624 | 1.995208/0.554925 |
| fra-ligue-one | `match-240164bfd68148798b74ad7e` | 3375 | 0.440201/0.259621/0.300178 | 0.250954/0.246631/0.502415 | 1.075901/1.628914 |
| ita-serie-a | `match-17048401a02588a13dd00e5c` | 3861 | 0.432971/0.251553/0.315476 | 0.515073/0.258630/0.226298 | 1.522928/0.913849 |

Forecast SHA-256 hashes (frequency / Poisson):

- eng-premier-league: `902ffd24b171e37575b46b5ca565f5b3e0d918d36e0f011b4ef26ca181c6f0dc` / `34b5512ac512360675697453abd68bb67e65e1a54137ecafbb644fcd6fb8e3c8`.
- ger-bundesliga: `caed5d5d5b6dbf76cba27840c6f352f9f4af74c9310b817dcb6a0bea8891fa32` / `6e0ed981d41d2c38e3ad3faa0933228f7bad7c2c6c6b9d699290fa1025c8f80e`.
- esp-la-liga: `1265dea8241fad2410eae481c82740314183a7799265a48b3ccb487230d53749` / `045e6fa6020311ce6f7a1f341da3501f706df0d57d0278093985222ec6a3a7bb`.
- fra-ligue-one: `34e4fc0484361911084047a33a314e464274de3425a1bf39f575169d72c979aa` / `8ef2c898110a7da955eccd4228cd9b395dfc853843061fbaa866188f911223ca`.
- ita-serie-a: `23d5a6780d4bab7d7af314aa7ac03b7c8a9f11cc778bac787acd583807128e72` / `7159286ed8b82f5186559dcb670118767eab8fbfa63c15e30f6eb0c8b7d01b4d`.

Run `python -m backend.verify_baselines` in the documented environment. Machine evidence is retained in ignored `data/output/baseline-verification.json`.

## Source limitations

These are retrospective match-date reconstructions from sources observed in 2026. They do not prove original historical fixture, result revision, or source availability in 2023. Contemporary forecasts enforce information cutoffs and reject unavailable targets. Date-only/unverified kickoff timing excludes all same-day results. Personnel, tactical features, cross-league normalization, and advanced models remain later work.

## Chronological evaluation replay

Run `python -m backend.evaluate_baselines --retrospective`. History starts July 1, 2022; validation is October–December 2023; final test is January–May 2024. Models refit once per day using prior-day results only. Earlier holdout outcomes may train later days, with fixed model settings throughout. All forecast/fit JSON and full metrics, including calibration bins, reproduce exactly on two runs for each league.

Across five leagues: **1,438 fixtures**, **539 validation** and **899 test**, both models per fixture, and **zero skipped targets**. This is a historical reconstruction, not prospective/live accuracy evidence. No model selection or calibration fitting used the test results.

| League | Test fixtures | Frequency log loss | Poisson log loss | Frequency Brier | Poisson Brier | Poisson accuracy | Poisson macro F1 | Poisson goal MAE |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| eng-premier-league | 184 | 1.076356 | 0.940096 | 0.651228 | 0.555421 | 0.565217 | 0.422544 | 1.008160 |
| ger-bundesliga | 163 | 1.100110 | 1.023260 | 0.668015 | 0.614058 | 0.496933 | 0.382595 | 0.982266 |
| esp-la-liga | 200 | 1.074803 | 0.974300 | 0.650342 | 0.580294 | 0.535000 | 0.391621 | 0.914700 |
| fra-ligue-one | 153 | 1.088855 | 1.039352 | 0.661752 | 0.628716 | 0.470588 | 0.353341 | 0.894407 |
| ita-serie-a | 199 | 1.100524 | 1.032371 | 0.667930 | 0.625243 | 0.472362 | 0.370320 | 0.854282 |

Poisson has lower test log loss and Brier score in these five samples. This does not establish general superiority or justify a final production-model selection. Goal errors use both team scores; frequency has no goal estimates.

Classwise test ECE (home/draw/away), with ten equal-width probability bins:

| League | Frequency ECE H/D/A | Poisson ECE H/D/A |
| --- | --- | --- |
| eng-premier-league | 0.033765/0.026928/0.052538 | 0.044277/0.031620/0.048542 |
| ger-bundesliga | 0.061858/0.035282/0.026576 | 0.142069/0.078147/0.061800 |
| esp-la-liga | 0.022908/0.009895/0.032803 | 0.053541/0.008380/0.067544 |
| fra-ligue-one | 0.057540/0.029224/0.086764 | 0.071358/0.056350/0.100818 |
| ita-serie-a | 0.049529/0.048004/0.059664 | 0.097720/0.072438/0.064264 |

Evaluation SHA-256 hashes:

- eng-premier-league: `bc1e3606af60d6d534fe5883144ea4883f2d49ad4f03a18f7313d9bdf4c1c923`; complete summary `6964f03e159185f779d18c3702b4f9e390e222fa4eb1615218669c6af11ad08c`.
- ger-bundesliga: `bf918d89c8483d7739b70d83a65a5772376dde73fa35d6d55bbcb17886f4c90d`; complete summary `6045f29b0487ca607fe7d648120281a3c11e2219ed44f7fffa4d971007bc654d`.
- esp-la-liga: `de5782971f46a9e1389d2180a46d2ae3e3a3be3c7f4963171557e02356c82811`; complete summary `3f5eeab4b39c0d014256b1569c73d974efb84e391f4e53823b1e44aa4a4239d9`.
- fra-ligue-one: `efdc15f8ab1c9464d561e60622bdaac1eb850d87c43ed42f05b6d581e7054359`; complete summary `2d284a9a91c218e8e1bf3d41229ad48401d409f6c8638c93fbc4df54b45ed556`.
- ita-serie-a: `14b2446f9c594df9c6048d4a14e5662d6a57d7b0c3b54d4f1f8154fa7bfe0f5a`; complete summary `4dd18025ecbf94bacb07f7550bc913fb8b4936a38f090120f93d10c04939f5e1`.

Complete validation metrics, test goal RMSE, confusion matrices, reliability bin counts, and fit/dataset hashes are retained in ignored `data/derived/baselines/evaluation.json`. Sparse calibration groups remain explicit. Same-day results never enter training; source revision/availability limits still apply.

## Future-information leakage audit

Run `python -m backend.audit_baselines`. The audit independently resolves immutable fixture/result revisions from every training and nested feature reference, checking target/date/UTC boundaries, competition and club identities, result association, known/recorded timestamps where applicable, and training-transform boundaries. All five retained-data targets pass:

| League | Unique evidence matches checked | Training matches | Passed |
| --- | ---: | ---: | --- |
| eng-premier-league | 8992 | 8992 | Yes |
| ger-bundesliga | 4030 | 4030 | Yes |
| esp-la-liga | 4254 | 4254 | Yes |
| fra-ligue-one | 3375 | 3375 | Yes |
| ita-serie-a | 3861 | 3861 | Yes |

Adversarial contemporary tests show that same-day/future outcomes and extreme later-known score corrections do not change either baseline forecast; chronological training fits retain their original revisions. Injected future evidence and changed transform boundaries fail audit. A previous local match date cannot hide a kickoff after the UTC forecast cutoff. Forecast persistence runs the audit before saving.

The real evidence has no verified actual UTC kickoffs, so timezone crossing behavior is established by synthetic tests; date-only real-data selection remains conservative. Retrospective audit success does not prove historical publication availability. Machine evidence is retained in ignored `data/output/baseline-leakage-audit.json`.
