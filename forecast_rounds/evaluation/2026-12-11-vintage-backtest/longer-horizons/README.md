# Daily national forecast replay from 1 August 2026

We replayed the national forecasts at daily reporting cutoffs beginning 1 August and scored the next four weekly periods. The same analysis uses Sunday cutoffs alone and a common set of daily cutoffs with outcomes at all four horizons. The case models use reported case counts, and the death models use reported death counts. Apparent Rₜ is evaluated as a separate forecast.

Each simulated issue used the latest pinned INRB revision by 10:45 East Africa Time four days after the cutoff. We used reports dated through the cutoff in the forecast and scored the target week from its corresponding historical revision four days after it ended. The latest scored target ended 6 December. Declining cumulative series within a comparison week and missing reporting endpoints leave gaps. The primary comparison requires all published models to be available for the outcome.

Weekly forecasts estimate the net reported change in the seven days ending at each target. Cumulative forecasts add the projected weekly counts to the total at the cutoff. The last-week baseline and weighted four-week average hold the same weekly level at every horizon. The extended damped trend adds progressively smaller increments to its initial change. The equal-weight ensemble averages the applicable model forecasts.

| Horizon | Mean absolute weekly case error | Mean absolute weekly death error | Matched daily cutoffs |
| --- | ---: | ---: | ---: |
| One week | 32.68 | 22.25 | 33 |
| Two weeks | 36.53 | 27.82 | 24 |
| Three weeks | 29.93 | 24.83 | 22 |
| Four weeks | 24.66 | 22.23 | 19 |

The table reports the weighted-average model, which had the lowest absolute errors for weekly cases and deaths at every horizon among the available daily cutoffs. That model also led for both measures at three and four weeks in the Sunday-only and common-cutoff comparisons. Daily cutoffs share much of their target data. Six Sunday cutoffs support the four-week comparison. Differences across horizons can reflect the weeks each horizon includes.

Among the 13 daily cutoffs with comparable cumulative case and death targets at every horizon, the four-week cumulative case error was 88.85 for the equal-weight ensemble. The death error was 70.92 for the weighted four-week model. Relative errors in the cumulative rows use observed additions after the cutoff as the denominator.

The scores CSV includes all three evaluation cohorts. The details archive includes matched predictions, source revisions and replay code. The check against the earlier Sunday backtest reproduced 238 matched model records for dates from 1 August.
