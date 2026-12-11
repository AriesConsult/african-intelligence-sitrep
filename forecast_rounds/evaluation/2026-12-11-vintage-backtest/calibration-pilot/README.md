# Bias correction and Bayesian local-level forecast pilot

This pilot uses the matched national weekly case and death targets in the December 11 point-in-time backtest. A forecast of a given horizon uses the archived data available at its own issue date.

## Bias coefficient

The correction applies to the weighted-average death model separately at each horizon. From the eight most recent outcomes available by issue time, it takes each log ratio of the reported count plus one to the forecast plus one. The sum is divided by the count of prior outcomes plus four, which shrinks the ratio towards one. Four prior completed targets are needed before the first adjustment. The reported all-matched scores include unadjusted forecasts when fewer outcomes are available.

The correction reduced one-week mean underprediction from 12.8 to 6.8 deaths while increasing mean absolute error from 19.83 to 23.47. For two weeks, it reduced mean absolute error from 23.81 to 23.49. The coefficient was active on six one-week and three two-week cutoffs.

## Bayesian local level

The model separates a latent weekly level following a random walk from observation noise on the log(count + 1) scale. It gives equal prior weight to the combinations of measurement standard deviations 0.03, 0.06, 0.12, 0.24 and 0.48 and level innovation standard deviations 0.015, 0.03, 0.06, 0.12 and 0.24. The initial log-level prior is normal with mean log(101) and variance 4. A Kalman filter supplies each combination's likelihood from the available history. The forecast is the median of the posterior-weighted predictive mixture.

The pilot's mean absolute death errors were 20.75 at one week and 22.26 at two weeks. The two-week result covers eight matched targets. The model and correction are candidates for forward testing. The archived scores compare them with the existing models and the equal-weight ensemble. Positive signed errors indicate forecasts above observed counts.
