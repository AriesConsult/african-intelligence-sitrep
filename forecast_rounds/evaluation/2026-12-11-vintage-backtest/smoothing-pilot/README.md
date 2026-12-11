# Trailing averages and reporting spikes

We compared plain two- and four-week means and a four-week median with the published weighted average on the same national weekly forecast targets in the daily-cutoff replay from 1 August. The published model weights the four most recent complete weekly increases 10%, 20%, 30% and 40%, from oldest to newest. Each smoother used the weeks available at the archived forecast cutoff.

| Weeks ahead | Matched daily cutoffs | Cases, plain four-week | Cases, weighted four-week | Deaths, plain four-week | Deaths, weighted four-week |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 33 | 31.90 | 32.68 | 22.05 | 22.25 |
| 2 | 24 | 38.41 | 36.53 | 29.32 | 27.82 |
| 3 | 22 | 27.83 | 29.93 | 24.14 | 24.83 |
| 4 | 19 | 20.38 | 24.66 | 21.17 | 22.23 |

All scores are mean absolute errors in reported weekly cases or deaths. The plain two-week mean had higher average errors than the weighted four-week mean for both measures at all four horizons. The four-week median had the lowest mean absolute error for one-week case forecasts over the eligible daily cutoffs. Sunday-only results are included in the score file. Daily cutoffs can share reporting data.

We flagged a spike when the latest weekly increase was at least 20% above the median of the previous three weeks. This is a flag for unusual totals. At one week, there were two flagged case cutoffs and two flagged death cutoffs. The latter were adjacent days and shared much of the same reporting week. The subset is too small to rank smoothing methods after a spike. Checking which jumps arose from reporting delays requires dated reporting evidence.

[Scores](Smoothing_scores.csv) · [Predictions and study code](Smoothing_replay_details.zip)
