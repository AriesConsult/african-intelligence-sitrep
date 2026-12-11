# Past-case-increase multipliers

This national replay tests two proposed count forecasts using the same historical INRB vintages as the daily-cutoff benchmark from 1 August. The 7-day forecast covers the next week. The 14-day forecast covers the full next fortnight. Each forecast uses exactly the reports dated through its own cutoff. The 14-day comparison uses comparable endpoints throughout each window and an origin total that agrees between forecast and outcome vintages.

For cases, we multiply the prior period's case increase by the apparent Rₜ at the cutoff. A sensitivity test replaces Rₜ with its power of period days divided by 15.3. That power assumes a fixed transmission interval. For deaths, we multiply the prior period's case increase by the cutoff's reported deaths divided by reported confirmed cases. The death forecast uses a crude cumulative ratio across reported cases and outcomes.

| Next reporting period | Cases × apparent Rₜ | Weighted case forecast | Cases × cumulative CFR | Weighted death forecast | Matched windows |
| --- | ---: | ---: | ---: | ---: | ---: |
| 7 days | 57.90 | 32.68 | 27.43 | 22.25 | 33 |
| 14 days | 104.47 | 66.11 | 55.21 | 48.61 | 28 |

All errors are mean absolute errors in reported counts. The interval-adjusted case multiplier gave a 14-day error of 101.73. Carrying forward the prior 14-day totals gave errors of 84.61 cases and 62.57 deaths. The CFR rule improved on that simple death baseline and underpredicted by 38.09 deaths on average. At the same period length, the weighted case and death forecasts had lower errors than the corresponding multipliers. The Sunday-only check gives the same ranking against the weighted forecasts, with nine one-week and eight two-week tests.

The 15.3-day mean used in our apparent Rₜ estimate comes from the serial-interval estimate in the 2014 West African Zaire ebolavirus outbreak. The standard deviation was 9.3 days. [WHO Ebola Response Team, Table 2](https://www.nejm.org/doi/full/10.1056/NEJMoa1411100)

[Scores by model](Multiplier_scores.csv) · [Predictions and replay code](Multiplier_replay_details.zip)
