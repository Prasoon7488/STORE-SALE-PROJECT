# Chronological 70/10/20 model release

The Favorita training file has 1,684 unique labeled dates. The version 2 Gold release assigns the first 1,178 dates to training, the next 169 to validation, and the last 337 to a final labeled test. The uploaded `test.csv` remains a separate unlabeled 16-day forecast set.

| Split | Dates | Rows | MAE | RMSE | R2 | RMSLE |
|---|---|---:|---:|---:|---:|---:|
| Training sample | 2013-01-01 to 2016-03-26 | 160,000 fitted | 40.02 | 186.35 | 0.964 | 0.878 |
| Validation | 2016-03-27 to 2016-09-11 | 301,158 | 66.88 | 445.44 | 0.879 | 0.628 |
| Final labeled test | 2016-09-12 to 2017-08-15 | 600,534 | 77.61 | 350.84 | 0.934 | 0.639 |

The fitted training rows are a reproducible 160,000-row sample from the 2,099,196 training rows. The final test MAE of 77.61 beats the median baseline MAE of 472.77 and seven-day historical baseline MAE of 100.18. All raw values are in `artifacts-70-10-20/metrics.json` and `metrics_by_split.csv`.

Candidate models and feature selection were evaluated on validation dates. Extra Trees achieved 66.88 validation MAE and Histogram Gradient Boosting achieved 74.57. Permutation importance used 4,000 validation rows and three shuffles per field. The strongest reliance was on `mean7`, `weekday_avg`, `family`, `weekday_last`, `mean28`, and `onpromotion`. These values are in `feature_importance.csv`.

A reduced feature model scored 68.54 validation MAE. The full 25-feature model scored 66.88, so the saved release retains all 25. The labeled test period was used only after selection to estimate final error. The model version is `full-109c56df57b0`, with feature version `favorita-direct-v2`.

To inspect the release in PowerShell, run `Get-Content artifacts-70-10-20/metrics_by_split.csv` and `Import-Csv artifacts-70-10-20/feature_importance.csv | Select-Object -First 10`. The deployment bundle also contains `model.joblib`, `forecasts.parquet`, `submission.csv`, and `projection.sqlite`.
