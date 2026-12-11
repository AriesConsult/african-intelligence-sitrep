# BDBV forecast evaluation through 11 December 2026

## National results

Lower mean absolute error is better. Counts refer to the net change in reported cumulative totals during the target week. Apparent Rₜ is scored against the reporting-based estimate available for the target week.

| Measure | 1 week ahead, 10 matched cutoffs | 2 weeks ahead, 8 matched cutoffs |
| --- | --- | --- |
| Reported cases | Last-week baseline, 19.70 cases | Last-week baseline, 25.25 cases |
| Reported deaths | Weighted recent average, 19.83 deaths | Weighted recent average, 23.81 deaths |
| Apparent Rₜ | Damped recent trend, 0.050 | Last-week baseline, 0.068 |

Baseline cases also had the lowest error for projected cumulative cases at both horizons. Mean absolute errors were 19.7 and 49.2 cases. The weighted average led for projected cumulative deaths with errors of 19.8 and 47.0 deaths. The cumulative two-week comparison uses nine cutoffs because a target can have a reported cumulative value even when the preceding Sunday is missing.

The weighted deaths model underpredicted weekly totals by 12.8 deaths at one week and 15.3 at two weeks on average. Its lower absolute errors therefore coexist with a downward bias in this sample. The national rankings were the same when the replayed forecasts were scored against the later revised snapshot on 11 December.

## Subnational results

The last-week baseline had the lowest pooled health-zone error for weekly cases, deaths and apparent Rₜ at both horizons. The cases comparison covers 66 zones across nine one-week cutoffs and 65 zones across eight two-week cutoffs. Observations within a reporting week can move together.

The damped trend had lower pooled provincial errors for weekly cases and deaths. The comparison spans two one-week cutoffs and one two-week cutoff. Provincial model rankings remain provisional.

## Evaluation design

We replayed the deployed forecasting models at Sunday cutoffs from 24 May through 6 December. Each simulated issue used the last archived upstream main-branch commit by Thursday at 10:45 East Africa Time and observations dated through the cutoff Sunday. Git committer timestamps approximate when a revision became available. The national and health-zone series are taken from those pinned revisions. Provincial data use original SitRep versions whose PDF content hashes match files in the source tree at the simulated issue. The study uses the established geographic name crosswalk throughout.

We scored forecasts against the target Sunday as represented at its subsequent Thursday check. We repeated scoring with the latest pinned source for the same date targets. The forecast inputs stayed at their original cutoffs. The latest scoreable target ended 6 December. The forecasts published for 13 and 20 December will have their own observations after those weeks close. Missing endpoints, failed validations and downward revisions can exclude a weekly comparison.

Each point-score comparison uses the location, cutoff and target combinations for which all published models of that measure returned a forecast. Scores are given by forecast horizon, indicator and geography. Pooled rows give equal weight to each matched location and target. The tables include mean absolute error, signed bias, relative skill versus the baseline, and the share of comparisons with the lowest absolute error. Ties divide that share equally.

Interval coverage is the share of observed values within the displayed bounds. The interval score penalizes width and misses. Each row uses the bounds available from that model, and models can have different numbers of valid intervals. At national level, the last-week 90% ranges covered all nine one-week checks and all seven two-week checks for each indicator. These samples are small. No eligible historical 95% intervals could be scored.

## Files

- [Model scores](Model_scores.csv) gives the matched point comparisons.
- [Interval calibration](Interval_calibration.csv) gives coverage, width and interval score by measure and horizon.
- [Vintage manifest](Vintage_manifest.json) gives revisions, data cutoffs and validation outcomes.
- [Full evaluation](Forecast_evaluation_details.zip) includes each prediction and observation, geographic scorecards and the replay scripts.
