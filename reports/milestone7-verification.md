# Milestone 7 verification

Validated October 10, 2026.

All personnel, manager preferences, constraints, transfers, fees and observations
in this acceptance run are **synthetic**. The five actual registry competition IDs
demonstrate shared pipeline behavior, not real provider coverage or predictive benefit.

| League | Feasibility | Fit observations | Rankings evaluated | Values evaluated | Market range (EUR) |
| --- | --- | ---: | ---: | ---: | --- |
| eng-premier-league | feasible | 2 | 1 | 2 | 1,000,000-3,000,000 |
| ger-bundesliga | feasible | 2 | 1 | 2 | 1,000,000-3,000,000 |
| esp-la-liga | feasible | 2 | 1 | 2 | 1,000,000-3,000,000 |
| fra-ligue-one | feasible | 2 | 1 | 2 | 1,000,000-3,000,000 |
| ita-serie-a | feasible | 2 | 1 | 2 | 1,000,000-3,000,000 |

Each league repeats rankings and valuations exactly and excludes later completed
moves from the earlier analysis. Unavailable currency evidence returns no value.
Fit and recruitment snapshots preserve full evidence, methodology and publication time.
Evaluation identifies these newly generated historical snapshots as retrospective.

Reproduce with `python -m backend.verify_recruitment --report reports/milestone7-verification.md`.
Full JSON is written to ignored `data/output/milestone7.json`.

## Real-data limits and selection bias

No real manager preferences, eligible candidate pools, budgets, wages, contracts,
injury coverage, comparable transfer fees or later role observations are supplied.
Consequently real manager-fit benefit, ranking quality and valuation accuracy remain
unavailable. Rights-confirmed local exports are required; no remote provider is enabled.

Undisclosed fees are missing values, never zero-fee transfers. Evaluation reports
disclosure rates and exclusion counts. Completed disclosed transfers select a subset
of players; non-transferred players and private failed negotiations are absent.
Club choices depend on private scouting, budgets and eligibility. Fee definitions may
differ over add-ons, loan obligations, taxes and currency dates. Estimated market values
and negotiated fees are separate concepts. Observed range coverage is descriptive,
not a calibrated interval or proof of fair value.

Contracts, commands and evidence thresholds: [recruitment and valuations](../docs/recruitment-valuations.md).

## Validation on October 10, 2026

`python -m unittest tests.test_recruitment tests.test_valuations tests.test_recruitment_evaluation`
passes 26 focused tests, including all three CLI output contracts.
The full discovery attempt ran 230 tests with three errors in existing model-related
checks: Windows Application Control blocked the scikit-learn
`_csr_polynomial_expansion` DLL. The retry outside the sandbox had the same result.
This is an environment limitation; a clean full-suite result is not claimed.

## Reproducibility hashes

- eng-premier-league: `0be8f5d41c7af0aaec3009240f6a259302e2673df5d696ee37ff4e776fd70f59`.
- ger-bundesliga: `055ea71e52983ce6cfc0b06e151a90d1c9610f76b6d9fec1ed145341dabe9847`.
- esp-la-liga: `dd6da218f0baabcefb7ef28be8ca77d70eb69184281278f950205863e5bec9df`.
- fra-ligue-one: `382a2994d1ed066403fc6160a1c053fd942094a9c7de3ed2eecd49733d268886`.
- ita-serie-a: `4c961faa23ea89e086a49773ea85cc775d067c78a6ef47f2a6c62ee5e349439e`.
