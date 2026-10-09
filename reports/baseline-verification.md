# Results baseline verification: steps 61–73

Validated October 9, 2026 against retained canonical data. Contracts: [results baselines](../docs/results-baselines.md).

## Automated checks

The existing suite plus steps 61–72 passes 127 tests in the project virtual environment with pinned tzdata 2026.5. The additional verification test checks complete forecast replay and missing-target failure.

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
