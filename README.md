# Smartphone guilt and daily well-being in DISCONNECT

**Varchas Yogesh Hebbale**  
Alliance Academy for Innovation

Materials for version 3 of *Smartphone Guilt Reported Earlier in the Day Is Associated With Lower End-of-Day Well-Being After Adjustment for Time Pressure*. This secondary analysis links two releases from one cohort. The five predictions concern within-person coefficients, and the robustness checks reuse both partitions.

## Data sources and scope

Obtain the original records directly from the investigators. The two files below are sufficient to reproduce the analysis with the short procedure.

| Source project | Required download | Role in the analysis |
|---|---|---|
| [Guilt and daily well-being](https://osf.io/d9u6g/), de Segovia Vicente et al. (2024) | [esm_data_msmanuscript.csv](https://osf.io/download/qwjzn/) | Smartphone guilt, daily well-being, study days, survey times |
| [Time pressure](https://osf.io/ztxmh/), Van Gaeveren et al. (2026) | [rev_features.parquet](https://osf.io/download/pt4uv/) from [Data and Code](https://osf.io/8qu6r/) | Unscaled time pressure, activities, app minutes, survey times |

See the [guilt study](https://doi.org/10.1093/jcmc/zmad056), [time-pressure study](https://doi.org/10.1177/20501579251377010), and [item inventory](https://osf.io/download/d43jb/) for the original methods. Credit the original investigators when reusing their data.

This folder contains scripts, an internal analysis plan, and aggregate estimates. It omits raw records, participant identifiers, the crosswalk, and linked or split data. On December 12, 2026, the [guilt project metadata](https://api.osf.io/v2/nodes/d9u6g/) listed no license. The [pressure project](https://api.osf.io/v2/nodes/ztxmh/) and its [data component](https://api.osf.io/v2/nodes/8qu6r/) listed [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0). We could not confirm permission to redistribute a crosswalk spanning both sources.

**Run the steps below in a separate private working copy.** They create participant-level files locally. Keep the publication folder free of downloads, generated data, and any identifiers.

## File guide

| File | Purpose |
|---|---|
| `README.md` | Source links, file descriptions, commands, and expected checks. |
| `LOCK.md` | Five predictions, scoring ranges, eligibility rules, model definitions, versions, and hashes. This internal record was written after exploration. It was never a public preregistration. |
| `rebuild_linkage.py` | Two-input helper added for version 3. It checks the source file hashes and unique time matches, verifies the participant mapping in memory, and writes the linked Parquet file locally without exporting a separate ID list. |
| `work/linkage_keys_audit.py` | Original identifier and survey-time audit, including checks of ancillary files. The next script runs it automatically. |
| `work/linkage_timestamp_audit.py` | Original timestamp matching and crosswalk construction. It writes counts and a private row-matching plan. |
| `work/linkage_save_merge.py` | Original merge and crosswalk export. It rechecks all four timestamps, then writes the merged file, ID crosswalk, and audit locally. |
| `disconnect_split.py` | Assigns whole participants to exploration or holdout using the parity of MD5 applied to the UUID followed by `split-v1`. Checks that the groups are disjoint and complete. |
| `analyze.py` | Original analysis script. With `--core` it fits the four models that yield the five target coefficients. The full exploration run adds diagnostic fits, within-person R², and a participant bootstrap. |
| `holdout_estimates.csv` | Table 1 results transcribed programmatically from the original saved model output and lock. Each row includes the exploration estimate, forecast, permitted range, holdout coefficient, model-based standard error, 95% Wald interval, two-sided p value, sample sizes, and score. |
| `p5_exploratory.py` | Tests the robustness of the earlier-guilt association in the combined sample. Writes aggregate estimates and a local `p5_exploratory_checks.json` file. |
| `p5_exploratory_estimates.csv` | Original output for all 36 exploratory fits, including the Table 2 models, participant-bootstrap intervals, paired changes, variance estimates, and convergence warnings. |

## Reproduce the tables

Use Python 3.12 in an isolated environment. The analysis used Python 3.12.10. The original analysis packages and the PyArrow version used to verify the linkage are pinned below. The file-buffer interface also uses fsspec. Keep Python assertions enabled.

```sh
python -m pip install pyarrow==26.0.1 duckdb==2.0.1 pandas==3.1.2 numpy==2.4.6 scipy==1.18.1 statsmodels==0.15.0 threadpoolctl fsspec
```

### 1. Link the two public files and split by participant

Place the two downloads in a private `inputs` directory under the working copy, retaining their original names. Run these commands from the directory containing this README.

```sh
python rebuild_linkage.py inputs/esm_data_msmanuscript.csv inputs/rev_features.parquet
python disconnect_split.py
```

The helper checks exact sent, start, stop, and scheduled survey times in UTC. It requires the original source bytes and a new output file. Expected counts are 42,781 matched surveys from 774 people, split into 21,723 surveys from 397 people for exploration and 21,058 from 377 people for evaluation. The split counts are written to `work/disconnect_split_counts.json`. We tested both the short procedure and the original audit against the source files. Each reproduced the linked and split Parquet files byte for byte with PyArrow 26.0.1.

### 2. Check exploration and the holdout

```sh
python analyze.py outputs/disconnect_explore.parquet
python analyze.py outputs/disconnect_holdout.parquet --core
```

The exploration run reports within-person R² for the **same-questionnaire leisure-evening model**. Adding guilt to pressure raised R² from 3.03% to 4.69%. For the holdout, compare the printed coefficients in order with `LOCK.md` and `holdout_estimates.csv`. Scoring applies the inequalities to unrounded coefficients. All five fell inside their ranges, but P3 and P4 were near zero with intervals spanning zero. The holdout P5 coefficient was −0.1667 across 2,062 days from 349 people.

### 3. Reproduce the pooled exploratory checks

The exploratory script looks for the full linked file beside itself. Run these commands to place working copies of the two scripts beside that file and keep the archived estimates intact.

```sh
python -c "import shutil; shutil.copy2('analyze.py', 'outputs/analyze.py'); shutil.copy2('p5_exploratory.py', 'outputs/p5_exploratory.py')"
python outputs/p5_exploratory.py
```

Compare `outputs/p5_exploratory_estimates.csv` with the supplied CSV. Table 2 uses the rows labeled `Guilt only`, `P5`, `Joint except lag`, and `Joint`. The last requires a valid prior evening. The main samples contain 4,172 eligible days and 2,934 days with a prior rating. The positive-minutes sensitivity analysis uses 2,008 days. The script uses 10,000 participant resamples with seed 20261212.

In the CSV, `R` denotes feeling rushed during earlier leisure intervals, `DayR` covers all earlier prompts, `Lag` is the prior evening rating, `Weekend` identifies Saturday or Sunday, `Beeps` counts completed prompts, and `Minutes` sums earlier logged app minutes. On the 2,934-day sample, `Guilt + DayR` gives −0.1873 and `Joint replacing R with DayR` gives −0.1761. All changes use the same participants and days within each sample. Positive changes represent shifts toward zero for these negative slopes.

## Optional original linkage audit

Use a fresh private working copy for this alternative to step 1. The original scripts also inspect several ancillary files. Download each file to the exact path shown. Create `work/linkage` first. Only the first two files supply records to the final merge.

| Local path | OSF download |
|---|---|
| `work/linkage/guilt_esm.csv` | [Guilt survey](https://osf.io/download/qwjzn/) |
| `work/ztxmh_rev_features.parquet` | [Unscaled pressure features](https://osf.io/download/pt4uv/) |
| `work/linkage/guilt_baseline.csv` | [Guilt baseline](https://osf.io/download/py6mj/) |
| `work/linkage/pressure_scaled.parquet` | [Scaled pressure features](https://osf.io/download/azdk5/) |
| `work/linkage/pressure_intake.csv` | [Intake](https://osf.io/download/qyp36/) |
| `work/linkage/pressure_socdem.csv` | [Sociodemographics](https://osf.io/download/fwvjh/) |
| `work/linkage/example_app.csv` | [App example](https://osf.io/download/hf9p7/) |
| `work/linkage/example_notif.csv` | [Notification example](https://osf.io/download/g8epz/) |
| `work/linkage/example_screen.csv` | [Screen example](https://osf.io/download/uj84k/) |

```sh
python work/linkage_timestamp_audit.py
python work/linkage_save_merge.py
python disconnect_split.py
```

The original audit builds the mapping from unique sent, start, and stop times and verifies all scheduled times. It creates a private plan in `work/linkage/linkage_plan.json` and a crosswalk in `outputs/DISCONNECT_ID_crosswalk.csv`. Keep both files and all local data outside the public upload. Continue with steps 2 and 3.
