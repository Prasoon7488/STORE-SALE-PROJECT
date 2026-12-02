# Member 2 · Forecasting

Own retail/ml and tests/model. The independent synthetic Gold kit provides feature parts, split metadata and submission order. These commands select an estimator on inner chronological validation, refit on the outer training window, evaluate the holdout and write a new release.

~~~powershell
python -m workshop.fixtures gold --out work/m2/gold
python -m retail.ml.train --gold work/m2/gold --scope fixture --out work/m2/model
python -m retail.ml.verify work/m2/model
Get-Content work/m2/model/metrics.json
python -m pytest tests/model -q
~~~

For the real batch use --lake lake --scope full and a fresh output directory. Inspect metrics.json, model.joblib, forecasts.parquet and submission.csv. The split uses 70% training dates, the next 10% validation dates and the final 20% test dates. Candidate selection and three-repeat permutation feature importance use validation. A reduced feature set is accepted only if its validation MAE beats the full set. Training, validation and test metrics are saved separately. The final test set is scored after selection and is never used to choose features. Hand Member 3 the trusted bundle, digest through a trusted channel, feature version, coverage dates, library versions and one planned promotion request with its offline forecast. Call out any failed business gate. Each release has a unique version.

~~~powershell
git switch feature/model-training
git add retail/ml tests/model
git commit -m "Evaluate forecasts on chronological holdout and verify release"
git push -u origin feature/model-training
~~~

Demonstrate the date boundary, explain how same-weekday demand is repeated beyond seven days, compare both MAEs and reload the complete preprocessing pipeline. The competition test has no labels.
