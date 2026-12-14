# Motor portfolio data contract

**Unit of analysis** is one scheduled policyholder–product term, keyed by `(ID, Date_last_renewal)`. Treat a sequence of terms as one contract history for this study. The economic question is the value of continued coverage on this product. The files provide no reliable link across products or households.

## Provenance and parsing

The local run uses Lledó and Pavía’s [Mendeley V2 release](https://data.mendeley.com/datasets/5cxyb5fp4f/2) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The workbook `Descriptive of the variables.xlsx` defines both CSVs. [Segura-Gisbert, Lledó and Pavía, sections 3–5](https://link.springer.com/article/10.1007/s13385-024-00398-0) clarify the identifier, collection window, economics and claim sample. The release and article describe operations from November 2015 through December 2018. All figures below are computed from V2.

- [sources.json](../src/insurance_ltv/resources/sources.json) pins the filename, download URL, size and SHA-256 for each original. `insurance_ltv.fetch.verify()` checks bytes and fetches missing originals from V2. A checksum failure stops the run. Keep originals out of Git and within private storage.
- The main CSV is semicolon-delimited with 30 named fields. [source.py](../src/insurance_ltv/source.py) checks the header, reads strings without automatic NA conversion, and parses six date fields strictly as `dd/MM/yyyy`. ID, inception, start, due and Lapse are required. Duplicate keys fail the run. Preserve the raw missingness counts before typing.
- [Field profile](profiles/fields.csv) shows 70,408 blanks in `Date_lapse` and literal `NA` in 1,764 fuel types and 10,329 lengths. Treat each marker as missing. A blank termination gives no observed date. It cannot establish retention.
- The claim-type sample has 7,366 rows and 5,255 IDs. It lacks a term start, and the annual cost repeats on claim components. Joining by ID would multiply terms and losses. Keep the sample separate until identifiers, allocation and monetary totals reconcile.

## What the keys and dates establish

The workbook refers to an annual contract identifier. Section 3 of the [article](https://link.springer.com/article/10.1007/s13385-024-00398-0) clarifies the continuity of the policyholder–product pair. Both interpretations need the start date to identify a single row.

| Observation | Interpretation |
| --- | --- |
| 105,555 unique term keys, 53,502 IDs, 32,923 IDs with multiple rows | ID persists across anniversaries. |
| Inception and risk type are constant within IDs. 19,909 IDs report multiple policies in force at least once. | Keep ID for grouping. Multiple policies can share customer attributes. |
| 96,264 scheduled spans of 365 days and 9,291 of 366 days | Every scheduled end is one calendar year from the start. This describes the schedule only. |
| 52,053 adjacent pairs, zero schedule gaps or overlaps | Starts line up exactly, including cancellation records. |
| 68 starts before stated contract inception | Quarantine inconsistent terms. Histories already in force at the first observation enter late. |

See the [ID profile by first observed year and claim history](profiles/history.csv) and [checks by start year](profiles/quality.csv). Some IDs entered years before the observation window. Use elapsed tenure from inception where valid and never invent unobserved risk intervals.

### Customer cancellations and contract termination

The workbook defines `Lapse` as a **customer-level count** of cancellations or nonpayment terminations in the maturity year, excluding replacements. Values range from 0 to 7. There are 1,540 rows above one, 2,376 positive counts without a date and 15,975 zero counts with a date. It cannot identify which policy ended. The publisher's `Date_lapse` field is a contract termination date. A single termination can appear on many earlier rows.

| Date relative to the scheduled term | Rows | Rows followed by another row of the same ID |
| --- | ---: | ---: |
| Missing | 70,408 | 37,099 |
| Before start | 404 | 0 |
| At start | 14,432 | 0 |
| Strictly inside | 3,523 | 306 |
| At scheduled end | 11,594 | 9,455 |
| After scheduled end | 5,194 | 5,193 |

The 35,147 dated rows represent 20,193 IDs, including 11,478 with a repeated stop. No ID has two different nonmissing stop dates. In 12,470 earlier rows, **some** later term starts on the recorded stop, including 3,015 where that happens beyond the immediately following term. These are row counts, so one stop can contribute more than once.

For 9,455 expiring terms, the next row begins on termination day. Of those successor rows, 43 have positive cost. Across all starts on termination day, 57 have positive cost. A plausible explanation for a zero-day row is an administrative renewal that was cancelled immediately. The source cannot establish that explanation or the service dates of the conflicting claims. See [transitions by due year and positive-cost history](profiles/transitions.csv).

## Leakage and economics

**Direct evidence of future dates.** Imagine scoring 30 days before renewal. A stop on the renewal date already reveals the outcome under study. In 11,594 rows the stop equals the scheduled renewal, and in 5,194 it falls later. The same stop appears on multiple rows for 11,478 IDs. Supplying the stored date, a flag for its presence or days until termination could inflate validation scores. A chronological split alone cannot fix information already embedded in a row.

**Unverified availability of aggregates.** Annual claim counts vary for 11,678 IDs, yet neither historical claims field varies within any ID. In 919 inception rows the history count exceeds first-year claims and a later claim is recorded. This pattern is consistent with retrospective updates. The extract lacks the timestamps needed to establish when these counts became known. The same concern applies to lifetime maxima. See [field variation](profiles/fields.csv) and [annual checks](profiles/quality.csv).

**Decision rule.** Keep termination and later coverage evidence in outcomes. For any future feature, require an observation date and an availability date no later than scoring. Rebuild historical claims only from completed, reported terms with an appropriate delay. Until such timestamps exist, exclude those aggregates.

| Fields | Evidence and handling |
| --- | --- |
| `Date_lapse`, `Lapse`, later rows | The 5,194 stops beyond the scheduled end directly demonstrate future information. Keep them on the outcome side. |
| `N_claims_history`, `R_Claims_history` | Both stay constant within ID. In 919 inception rows the history count exceeds that year's count and another claim is recorded later. In 1,750 IDs the final count is below the sum of observed annual counts. These aggregates lack a usable as-of date. |
| `Seniority`, `Max_policies`, `Max_products`, `Policies_in_force`, `Payment` | Relationship maxima, year-level aggregates or last-known values have no transaction timestamps. Exclude until point-in-time availability is established. |
| `Value_vehicle` | Workbook valuation date is 2019-12-31, after all starts. Exclude. Verify other risk attributes against historical snapshots before use. |
| `Cost_claims_year`, `N_claims_year` | 19,646 positive-cost rows. No negative annual costs, negative counts or decreases in the history count were observed. The net annual extract cannot resolve individual reversals. Keep corrections for investigation. Do not truncate a negative loss to zero. |
| `Premium` | Positive in every row, even on all zero-day rows. Same-day median is €310.78. For paired zero-day rows the median ratio to prior premium is near one across payment frequencies. See [premium by timing and payment](profiles/premium.csv). |

The [article, section 3](https://link.springer.com/article/10.1007/s13385-024-00398-0) reports euros, premiums received net of tax with expenses included, and claim costs containing payments and reserves. The 2019 extraction includes claims through 2018 with development pending. Neither source establishes a booking date, earned allocation, premium refund treatment or annualized quote. The observed pattern argues against mechanically prorating these amounts as earned premium. Written and annualized bases remain unverified.

## Observation boundary

[Monthly coverage](profiles/calendar.csv) counts actual starts, scheduled ends, successor matches and distinct dated ID–stop pairs. Starts run from 2015-11-02 to 2018-11-30. October and November 2018 have 3,556 and 3,421 starts. December has **zero starts against 2,882 scheduled ends**. Scheduled ends continue to 2019-11-30 and some recorded stops extend into 2019. Neither series extends reliable enrollment observation. Positive-cost starts decline from 501 in January 2018 to 44 in October and 13 in November, consistent with short follow-up or immature reporting.

Use **2018-10-31** as an inclusive evidence cutoff, leaving the last observed start month as a buffer. It is a study assumption. Compare September, November and an optimistic December cutoff in the [waterfall](cohort_waterfall.md). The cutoff does not certify loss maturity. [Target definitions](label_decision.md) apply separate follow-up and lag requirements.
