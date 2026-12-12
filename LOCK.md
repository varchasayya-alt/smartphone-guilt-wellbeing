# DISCONNECT | Locked predictions

**Locked 2026-12-12. Exactly five coefficient predictions.** These forecasts were fixed after exploring only `disconnect_explore.parquet`. No holdout data were sought, requested, opened or scored. The evaluation sample size was unknown. This lock applies to future evaluation only.

## Binding rules

Use the unrounded fixed-effect coefficient b from the specified model on the evaluation data alone. Each row passes exactly when its inequality holds. All other outcomes fail that row, including zero, unavailable or nonfinite coefficients, a nonidentified fit or failure to converge. A converged zero random-intercept variance is allowed if the fixed coefficient is identified. No p-value or confidence-interval criterion applies. Score rows individually and count passes out of five. Do not substitute models, change cutoffs, use the exploration means or tune the sign.

| ID | Model and coefficient | Direction | Point | Expected range | Pass if |
|---|---|---|---:|---:|---|
| P1 | L, g, adjusted leisure guilt slope | Negative | -0.123 | [-0.19, -0.05] | -0.19 <= b <= -0.05 |
| P2 | L, r, adjusted leisure rushed slope | Negative | -0.126 | [-0.19, -0.06] | -0.19 <= b <= -0.06 |
| P3 | LX, h, leisure guilt by rushed | Positive | +0.024 | (0, +0.09] | 0 < b <= 0.09 |
| P4 | C, L:g, guilt slope for leisure minus other | Negative | -0.006 | [-0.21, 0) | -0.21 <= b < 0 |
| P5 | A, g, earlier leisure guilt slope | Negative | -0.189 | [-0.28, -0.09] | -0.28 <= b <= -0.09 |

The positive P3 sign means the negative guilt slope weakens with greater time pressure. P4 predicts a very slightly more negative slope during leisure. Both signs are low-confidence choices. The discovery intervals for these terms span zero.

For each row, the point is the exploration estimate rounded to three decimals. I set a tolerance of three participant-bootstrap standard errors around each unrounded estimate, rounded the endpoints to two decimals and intersected with the strict predicted sign. The bootstrap standard errors in row order were 0.023693, 0.021413, 0.020487, 0.067508 and 0.031743. This rule allows for a smaller independent sample. These are directional scoring ranges, without a claimed coverage probability. The displayed bounds are final.

## Rows and variables

- Use `guilt_release__ppcode` as the participant, `guilt_release__day` as the within-participant study day and `guilt_release__beep` to check unique prompts. Keep all recorded study days, including day 15. There is at most one eligible evening rating per participant-day. Treat missing numeric entries (including the string `NA`) and values outside the integers 1 through 7 as missing. Retain the original scale.
- Y is `guilt_release__wellbeing_daily`, G is `guilt_release__guilt`, and R is `pressure_release__rushed_recoded`. Assume higher values mean more well-being, guilt and feeling rushed, respectively. Ignore the supplied centered and lagged fields.
- An evening is a row with `pressure_release__questionListName` equal to `ON/OFF AVOND`. Select by form even when the beep number is below 6. Require observed Y. Never carry Y to another prompt.
- A complete predictor row has observed G and R, a nonblank, nonmissing `pressure_release__activity_1_imageChoice_index`, and binary `pressure_release__activity_11` (indicator L). L=1 when activity 11, "Vrije tijd & ontspanning", is selected alone or with anything else. L=0 means known activities without 11. Missing activity is excluded.
- For L and LX, take complete predictor rows on eligible evenings with L=1. For C, take complete predictor rows on all eligible evenings, including L=0. Use every eligible observation, including those from participants who contribute only one.
- For A, take each eligible evening and use only complete non-evening L=1 prompts on that participant-day whose `pressure_release__timeStampStart_offset` precedes the evening start strictly. Require at least one such prompt. Compute separate simple arithmetic means of G and R over those prompts. Use those two means as G and R with that evening's Y, one row per day, equally weighted. No requirement on evening activity, G or R for A.

## Exact models

After row selection, compute mG and mR as arithmetic means of G and R in the centering unit. Set g = G - mG and r = R - mR. For L and LX the unit is the participant's eligible leisure evenings. For C it is the participant within activity class (participant by L). For A it is the participant across eligible daily rows, after aggregation. For LX compute p = g*r, mP = the participant mean of p and h = p - mP. Including mP separates within-person moderation from between-person differences in the product.

Fit Gaussian linear mixed models with REML, fixed intercept and slopes, one participant random intercept, independent identically distributed Gaussian residuals, no weights and no additional covariates. The random intercept is independent of residuals. In the formulas below pid is the participant. L on a right-hand side is the 0/1 leisure indicator, and a colon denotes multiplication.

```text
L    Y ~ 1 + mG + mR + g + r + (1 | pid)
LX   Y ~ 1 + mG + mR + g + r + mP + h + (1 | pid)
C    Y ~ 1 + L + mG + mR + g + r + L:mG + L:mR + L:g + L:r + (1 | pid)
A    Y ~ 1 + mG + mR + g + r + (1 | pid)     [earlier daily means]
```

Use statsmodels MixedLM with REML, Powell, maxiter=2000 and otherwise default options. The code prints the five coefficients in order with the option `--core`. For C the script names L:g as Lg. The auxiliary models, confidence intervals and sensitivity analyses do not affect scoring.

## Reproducibility

The exploration run used Python 3.12.10, duckdb 2.0.1, pandas 3.1.2, numpy 2.4.6, scipy 1.18.1 and statsmodels 0.15.0. Install these packages and run `python analyze.py disconnect_explore.parquet` with the exploration file path. The full analysis uses 10,000 participant resamples (NumPy default_rng seed 20261212) and independently checks the fitted within-person slopes against centered least squares. None of these auxiliary resamples enters the evaluation fits.

- Exploration data SHA-256 `ea0282b34d5ac5b76ca32897434ede2a238ca1f9b29617bcda15c1c1c3805e63`
- Analysis code SHA-256 `5643c70b274d3f6c0c736b1af1144dedb79e31448baf9c9c34206beb5590cb85`
