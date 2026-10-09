# Provider coverage and access audit

Reviewed on October 7, 2026 (America/Chicago). Actual file and field observations are published in [the coverage report](../reports/coverage.md); its JSON counterpart lives alongside the imported results. Missing files, failed retrievals, and missing fields remain separate statuses.

## Enabled results provider

OpenFootball's repositories publish their datasets under public-domain dedications or CC0. The default importer reads their raw text files, retains downloaded bytes, and records source references and hashes. It does not call the GitHub REST API.

| Repository | Configured competition mappings | Licence reference |
| --- | --- | --- |
| `openfootball/england` | Premier League, Championship, League One, League Two | [England licence](https://github.com/openfootball/england/blob/master/LICENSE.md) |
| `openfootball/deutschland` | Bundesliga, 2. Bundesliga | [Germany licence](https://github.com/openfootball/deutschland/blob/master/LICENSE.md) |
| `openfootball/espana` | La Liga, Segunda Division | [Spain licence](https://github.com/openfootball/espana/blob/master/LICENSE.md) |
| `openfootball/europe` | Ligue 1, Ligue 2; Portugal used in the extension check | [Europe licence](https://github.com/openfootball/europe/blob/master/LICENSE.md) |
| `openfootball/italy` | Serie A, Serie B | [Italy licence](https://github.com/openfootball/italy/blob/master/LICENSE.md) |

English 1999/2000 results use the repository's `archive/1990s/1999-00` directory. Season-specific paths are configuration overrides, not country-specific importer code. Later English division files retain historical filename aliases. Other missing historical files are reported; the importer does not manufacture coverage back to 2000.

The optional local OpenFootball adapter preserves the England text-file layout. Enable it only after placing the corresponding files in the configured directory. The same parser, raw retention, and provenance rules apply.

## Restricted and unreviewed providers

[Football-Data.co.uk's current data page](https://football-data.co.uk/data) limits its free data to private use and explicitly restricts automated use for commercial or data-training products. Its result mappings remain documented, but the provider is disabled and marked `restricted`. The importer blocks restricted providers even if enabled or cached. Availability of a free CSV is not evidence of permission for this project's automated training workflow.

Future providers must have reviewed terms and an appropriate access policy before automated imports. An `unreviewed` policy is also blocked. The `licensed` policy represents separately established rights; it does not establish them by itself. Current HTTP adapters support public endpoints, not a paid provider's authentication protocol. Credential-bearing adapters return `unsupported_authentication` instead of guessing a header or ignoring credentials.

## Access limits and retry behavior

No numeric quota for raw GitHub dataset requests was established in this audit. The configured one-second minimum interval is this application's conservative request spacing, not a claimed provider allowance. [GitHub's REST API quotas](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api) are not treated as raw-file quotas.

Requests run sequentially within an import process. HTTP 429 and transient 5xx responses use bounded attempts and exponential backoff. `Retry-After` seconds and HTTP dates take precedence when they require a longer delay. A delay over 60 seconds defers that source and records when to retry. HTTP 404 is recorded and cached without retry. Other permanent HTTP errors are reported without retry. Network failures retry up to the configured maximum. The audit report distinguishes retrieval failure from missing historical coverage.

Fresh cache entries use the shorter of cache TTL and provider refresh interval. Offline mode reads retained, hash-verified cached downloads regardless of freshness, labels stale data, and never opens a network connection. Missing or corrupt offline entries remain explicit gaps. Raw downloads and retrieval history are retained independently of cache enablement.

## Missing player and manager provider requirements

The enabled adapters import dated league results, supported halftime scores, and explicitly written local kickoff times. They do not import the following datasets. Every competition/season report includes an explicit `not_imported` row for these types; this does not claim that the entire OpenFootball repository lacks every such file.

| Data type | Required provider evidence and fields |
| --- | --- |
| Structured fixtures | Stable fixture IDs, scheduled and actual dates/times, timezone, precision, status, postponements, competition and round, publication timestamps. |
| Detailed match statistics | Consistent definitions for shots, expected goals, possession, pressing, passing, defensive and goalkeeping events; competition/season coverage and field-level missingness. |
| Squads and registrations | Stable player/club IDs; first-team designation; registration, loan-in, and loan-out effective dates; complete dated squad snapshots. |
| Lineups and player minutes | Confirmed versus likely status, announcement time, roles, formations, minutes and substitutions. |
| Player statistics and profiles | Stable identity mappings, positions/roles, minutes, time-windowed tactical statistics, competition/era definitions, earliest supported season, uncertainty. |
| Manager tenures | Stable manager/club IDs; appointment and departure dates; dated formation/style evidence; publication time. |
| Transfers | Stable player/club IDs, move and loan dates, completed versus reported status, disclosed fee/currency, source time. |
| Contracts | Effective dates, expiry, loan status, supported wages and currency; explicit unknown fields. |
| Injuries and availability | Injury/suspension dates, status updates and first-known time, source, scope and historical archive availability. |
| Valuations | Published versus estimated values, dated currency/ranges, confidence, contract context, comparable completed fees. |

For each prospective provider, verify all twelve registered divisions and every requested season independently. Record commercial, training, retention, and redistribution rights; authentication; request quotas; cost; update frequency; historical revisions; and publication timestamps. Detailed tactical data need not extend as far back as result data. Cups, continental tournaments, and friendlies also need their own mappings and audits before enabling them.

## Identity and interpretation limits

Milestone 4 supplies a local UTF-8 JSON export adapter for player statistics,
club statistics, squads, lineups, availability and manager tenures. This does not
enable a remote provider or change the results importer's `not_imported` coverage.
The operator must supply reviewed rights, terms, timestamps and canonical IDs;
raw exports and scoped dated coverage are retained. See [personnel contracts](personnel-ratings.md)
and [Milestone 4 coverage limitations](../reports/milestone4-verification.md).

Club names are normalized for whitespace, Unicode, and case, with explicit country-scoped aliases. Leicester's known source names are mapped for the promoted/relegated-club check. Other historical names remain distinct until an explicit alias is supplied; names are not merged by automatically stripping `FC`, `United`, or other meaningful words.

Membership records are inferred from observed league appearances in each season, with first/last observed match dates and opponent IDs. They are not exact registration periods. Division-change evidence requires consecutive observed seasons; gaps do not produce invented transitions. Multiple observed divisions in one season are flagged as ambiguous.

Text dates without a year use the configured season and source date sequence, including delayed seasons that run into July/August. Explicit source years are retained. Kickoff times remain local and UTC remains null until timezone normalization is implemented in milestone 2. Implicit kickoff times are not filled from the preceding row.
