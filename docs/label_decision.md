# Milestone 1 target decision

**Hold model development.** The extract supports a reproducible study of renewal evidence and a complete-term pure premium scenario. It lacks independently verified coverage, sufficient time for a prospective renewal holdout under the selected rules, and loss valuations matched to earned days. No empirical loss ratio or customer LTV is supported.

[Data contract](data_contract.md) · [Cohort waterfall](cohort_waterfall.md) · [Implementation](../src/insurance_ltv/targets.py)

## Evidence for continued coverage

Let `s` be the last renewal, `n` the scheduled next renewal, `d` the recorded termination, and `C` the inclusive observation cutoff. Treat coverage as half-open, from and including `s` up to but excluding the first uncovered day. This is a convention pending confirmation. Inspect the same ID only through the earlier of `C` and the anniversary one calendar year after `n`. Mask stops and ignore successor starts beyond that point. Report full-file anomalies separately.

The word **confirmed** below means the record satisfies a specified evidence rule. Only an in-force ledger or equivalent confirmation could establish actual coverage. Positive claims are never required to show renewal. A claim on a purported zero-day cancellation contradicts the assumed duration.

| Outcome | Evidence rule | Rows |
| --- | --- | ---: |
| Confirmed renewal | An annual term starts exactly at `n` under the same inception. It has a dated positive span ending by its next anniversary, or the next two anniversary links are contiguous with no contradicting stop. | 19,006 |
| Confirmed exit | A stop falls strictly within the term with no conflicting follow-up (3,089), or at `n` with corroboration (10,343). | 13,432 |
| Right-censored | Start or due is beyond the cutoff, or the time available to verify the successor or terminal stop is incomplete. An observed earlier midterm exit takes precedence over a future due date. | 58,022 |
| Ambiguous | Impossible inception, pre-start or zero-day term, contradictory rows, broken schedule, or inadequate evidence despite sufficient follow-up. | 15,095 |

For a stop exactly at `n`, the base rule accepts a final matching cancellation row with zero claim count and cost, or a full year of follow-up with no subsequent term. A matching cancellation row records the prior exit and is itself excluded as a risk interval. An absent successor without documented exit is unresolved. A midterm stop followed by another record stays ambiguous in the base rule. [Reasons by year](profiles/exclusions.csv) show the first applicable exclusion for each stage.

**Sensitivity matters.** Of the 19,006 renewals, 4,240 have dated successor evidence and 14,766 depend on linked anniversaries. Requiring dated evidence selects contracts that subsequently end. Accepting an on-time annual schedule with a positive possible span would raise renewals to 40,102, including unverified open terms. Requiring a cancellation row for every nonrenewal removes 1,167 terminal exits. Allowing a zero-claim row that repeats an earlier midterm stop adds 287 midterm exits. The evidence rules materially change the population. These counts are unsuitable as portfolio retention rates.

## Discrete-time survival

Use `a = n − 30 days` as the proposed decision point. Adopt symmetric outcome maturity `n + 1 calendar year ≤ C` for the study, even if a stop appears sooner. Otherwise recent exits could enter the denominator before comparable continuations can be corroborated. Start at the first observed term and stop after the first unresolved boundary or exit. Do not stitch across gaps. A censored final term contributes no invented event or completed period. Earlier observed intervals remain available.

[Interval counts](profiles/intervals.csv) use the scheduled renewal year. `survival_intervals` returns one row per `(ID, start, phase)` with an as-of date, interval bounds, maturity date, completed years since inception and binary **exit** indicator. The decision date and the point where an outcome occurs have distinct roles.

| Phase | Risk set and event | Rows | Exits |
| --- | --- | ---: | ---: |
| Early | From entry through `a`. Exit if `s < d ≤ a`. Use information available at entry. | 25,941 | 1,253 |
| Lead | Active at `a`. Exit if `a < d < n`. Score at `a`. | 24,688 | 3 |
| Renewal | Active immediately before `n`. Exit if nonrenewal occurs at `n`. Use the snapshot frozen at `a`. | 24,685 | 6,011 |

The boundary target `renewal_target` is 1 for 18,674 renewals and 0 for 6,011 nonrenewals. It is null everywhere else. It is the complement of the renewal-phase exit indicator. For a contract active at decision, the probability of next-term entry is `(1 − lead hazard) × (1 − renewal hazard)`. A term-entry forecast also needs survival through the early phase. Count each mechanism once. Three lead exits give little support for a separate fitted hazard.

**Why a time split fails.** With the October cutoff, the latest eligible score is 2017-10-01. The earliest label matures on 2017-11-02. A training label must mature before the first validation decision. Splitting at January 2017 would let future evidence enter training. Obtain a longer observation window or validate a shorter confirmation horizon using dated in-force snapshots. Then evaluate a discrete-time logistic hazard with phase and tenure effects on later cohorts.

### Feature boundaries

Keep the term key for joins. Use only values known at each phase's as-of date. Exclude stops, cancellation counts, successor evidence, reason codes, future vehicle values, maxima, retrospective history and current-term totals. Require versioned snapshots for policy attributes. A proposed reporting lag allows a prior completed term's claims only when its end plus 90 days and its actual reporting timestamp are both no later than the decision. V2 lacks report timestamps, so withhold claims features. Freeze covariates before projection.

## Exposure and pure premium

The calendar proxy in `observed_days` is `max(0, min(n, C, observed d) − s)`, omitting a missing stop. It measures elapsed days to a date boundary. It cannot identify suspension, reinstatement, backdating or the earned period. A stop on day one produces zero. Quarantine every such row with activity, including 57 positive-cost rows. Never replace a zero denominator with an epsilon.

1. **Screen the expiring term independently.** Require a coherent annual schedule, valid inception, evidence through the scheduled end, and finite nonnegative cost and count. A matching annual successor with no immediate stop or a documented boundary stop without conflicting activity can support this limited scenario. It need not prove a full year of subsequent coverage. Exclude pre-start, same-day, midterm, open, unsupported and immature spans. Preserve zero-cost policies.
2. **Keep an explicit assumption.** `pp_scenario(terms, assume_full_terms=True)` assumes term-aligned losses and one policy-year for each complete anniversary span, including leap years. Its default raises an error. At 90 days of assumed reporting delay, 44,481 rows qualify. Zero and 180 days yield 51,157 and 37,028. This selects survivors, favors older cohorts and omits early cancellations. See [exposure and cost exclusions](profiles/exposure.csv). Recorded costs include reserves and can still change.
3. **Define the future estimand.** For aligned term cost `L ≥ 0` in EUR and verified earned policy-years `E > 0`, set `y = L / E` in EUR per policy-year and `sample_weight = E`. A log-link Tweedie GLM with power between 1 and 2 would predict annual pure premium. Expected term loss is `E × predicted PP`. Check that `sum(E × y) = sum(L)`. Avoid a second exposure offset on this rate. To score a future term, join that term's outcomes to the prior decision by ID and exact scheduled entry. Never use realized future attributes to score it.
4. **Require validation before fitting.** Reconcile an earned-day ledger and a claim occurrence and valuation timeline. Establish whether loss totals refer to the policy year or calendar year, then validate development and reconcile partial terms. The 90-day lag is an assumption and cannot resolve these questions.

### Pricing scenarios

Supply an explicit annual net price in EUR and annual expenses to [projected_value](../src/insurance_ltv/ltv.py). For a sensitivity exercise, a user-supplied annual base quote `P` could be varied at `0.95P`, `P` and `1.05P` while holding entry probabilities fixed. These are pricing assumptions with no causal elasticity interpretation. If a genuine earned premium becomes available, reconcile it to the same loss period and exposure before computing a loss ratio. Never infer a rate by dividing the unverified `Premium` field by the proxy duration.

## Reproducible comparisons

[Annual sensitivity](profiles/sensitivity.csv) changes one parameter at a time. `sep`, `nov` and `dec` change the last observed day of 2018 to the corresponding month end. `dated_only` and `scheduled_span` vary continuation proof. `stub_only` and `allow_midterm_stub` vary termination evidence. `lead_7` and `lead_60` change decision timing. `delay_0` and `delay_180` vary loss reporting delay. Structurally impossible rows stay excluded. Each [reason table](profiles/exclusions.csv) reconciles by year to the same 105,555 input rows across all years.
