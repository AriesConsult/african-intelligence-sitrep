"""Score a pre-specified bias correction and a Bayesian local-level pilot."""
from collections import defaultdict
from datetime import datetime
import csv
import json
from math import erf, exp, expm1, log, log1p, sqrt
from pathlib import Path
from statistics import mean

DIRECTORY = Path(__file__).resolve().parent
EVALUATION = DIRECTORY.parent / "output" / "Forecast_outcomes.csv"
MODELS = {"baseline", "recent_weighted_mean", "damped_trend"}


def read_trials():
    paired = defaultdict(dict)
    prior = defaultdict(list)
    with EVALUATION.open() as handle:
        for row in csv.DictReader(handle):
            if not (row["truth_vintage"] == "scheduled_report" and row["scope"] == "national"
                    and row["measure"] == "weekly" and row["metric"] in {"cases", "deaths"}):
                continue
            group = (row["metric"], int(row["horizon_weeks"]))
            row["issued"] = datetime.fromisoformat(row["forecast_as_of"])
            row["known"] = datetime.fromisoformat(row["outcome_as_of"])
            row["estimate"] = float(row["estimate"])
            row["observed"] = float(row["observed"])
            if row["model"] == "recent_weighted_mean":
                prior[group].append(row)
            if row["in_matched_comparison"] == "1":
                paired[group, row["origin_cutoff"]][row["model"]] = row
    return paired, prior


def multiplier(row, prior):
    completed = sorted((entry for entry in prior if entry["known"] <= row["issued"]
                        and entry["issued"] < row["issued"]), key=lambda entry: entry["known"])[-8:]
    if len(completed) < 4:
        return 1.0, len(completed)
    shifts = [log1p(entry["observed"]) - log1p(entry["estimate"]) for entry in completed]
    return exp(sum(shifts) / (len(shifts) + 4)), len(completed)


def forecast_local_level(values, horizon):
    """Posterior predictive median of log(1 + reports) with a Gaussian random-walk level."""
    components = []
    for measurement_sd in (0.03, 0.06, 0.12, 0.24, 0.48):
        for level_sd in (0.015, 0.03, 0.06, 0.12, 0.24):
            r, q = measurement_sd ** 2, level_sd ** 2
            level, variance = log1p(100), 4.0
            likelihood = 0.0
            for value in values:
                variance += q
                if value is None:
                    continue
                error = log1p(value) - level
                innovation_variance = variance + r
                likelihood -= 0.5 * (log(innovation_variance) + error ** 2 / innovation_variance)
                gain = variance / innovation_variance
                level += gain * error
                variance *= 1 - gain
            components.append((likelihood, level, sqrt(variance + horizon * q + r)))
    peak = max(component[0] for component in components)
    weights = [exp(likelihood - peak) for likelihood, _, _ in components]
    norm = sum(weights)
    lower = min(level - 8 * scale for _, level, scale in components)
    upper = max(level + 8 * scale for _, level, scale in components)
    for _ in range(64):
        median = (lower + upper) / 2
        probability = sum(weight * (1 + erf((median - level) / (sqrt(2) * scale))) / 2
                          for weight, (_, level, scale) in zip(weights, components)) / norm
        if probability < 0.5:
            lower = median
        else:
            upper = median
    return max(0, expm1((lower + upper) / 2))


def main():
    paired, prior = read_trials()
    histories = json.loads((DIRECTORY / "weekly_histories.json").read_text())
    predictions = []
    model_errors = defaultdict(list)
    active_errors = defaultdict(list)
    for ((metric, horizon), cutoff), trials in sorted(paired.items()):
        assert set(trials) == MODELS and len({row["observed"] for row in trials.values()}) == 1
        row = trials["recent_weighted_mean"]
        factor, n_earlier = multiplier(row, prior[metric, horizon])
        history = histories[cutoff]
        assert history[-1]["date"] == cutoff
        forecasts = {name: trial["estimate"] for name, trial in trials.items()}
        forecasts["equal_average"] = mean(forecasts.values())
        forecasts["bayesian_local_level"] = forecast_local_level([week[metric] for week in history], horizon)
        if metric == "deaths":
            forecasts["weighted_mean_corrected"] = (1 + row["estimate"]) * factor - 1
        for name, estimate in forecasts.items():
            error = estimate - row["observed"]
            model_errors[metric, horizon, name].append(error)
            if metric == "deaths" and n_earlier >= 4:
                active_errors[metric, horizon, name].append(error)
            predictions.append({
                "metric": metric, "horizon_weeks": horizon, "cutoff": cutoff, "forecast_as_of": row["forecast_as_of"],
                "target_week_end": row["target_week_end"], "outcome_as_of": row["outcome_as_of"],
                "model": name, "observed": row["observed"], "forecast": round(estimate, 6),
                "signed_error": round(error, 6), "previous_observed_targets": n_earlier if metric == "deaths" else "",
                "multiplier_on_one_plus_count": round(factor, 6) if name == "weighted_mean_corrected" else ""
            })
    scores = [{
        "comparison": cohort, "metric": metric, "horizon_weeks": horizon, "model": name, "n": len(errors),
        "mae": round(mean(map(abs, errors)), 6), "bias": round(mean(errors), 6)
    } for cohort, group in (("all_matched", model_errors), ("correction_eligible", active_errors))
      for (metric, horizon, name), errors in sorted(group.items())]
    for name, rows in (("calibration_predictions.csv", predictions), ("calibration_scores.csv", scores)):
        with (DIRECTORY / name).open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=rows[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    main()
