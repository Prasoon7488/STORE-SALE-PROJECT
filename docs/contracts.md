# Shared contracts and ownership

Contract release `favorita-direct-v2` uses Python 3.14 and the two pinned requirements files. All commands run at the repository root. Each member can start from the shared contract and fixtures on main. The version 2 chronological boundaries are 70% training dates, 10% validation dates and 20% test dates. The saved model may select a subset of the 25 input fields, but the published serving schema stays stable.

| Owner | Writes | Reads | Handover |
|---|---|---|---|
| Member 1 | retail/data, tests/data | Seven CSVs or generated raw fixtures | Versioned Bronze manifest, typed Silver, quarantine, Gold feature parts and manifest |
| Member 2 | retail/ml, tests/model | Gold feature parts or standalone Gold fixture | Evaluated model.joblib, metrics.json, forecast rows, submission.csv |
| Member 3 | retail/api, projection publishing, Docker, CI, tests/api and smoke | Model release or standalone serving fixture | Protected inference service, projection, build, PR gate and demo |
| Shared | retail/contract.py, workshop fixture kit and dependency pins | Agreed changes reviewed by affected owners | Version an incompatible schema before merging |

## Files and grain

| Table | Columns | Unique key |
|---|---|---|
| train | id, date, store_nbr, family, sales, onpromotion | id and (date, store_nbr, family) |
| test | id, date, store_nbr, family, onpromotion | same two keys, later dates |
| stores | store_nbr, city, state, type, cluster | store_nbr |
| transactions | date, store_nbr, transactions | date, store_nbr |
| oil | date, dcoilwtico | date |
| holidays_events | date, type, locale, locale_name, description, transferred | complete event identity, several events per day allowed |
| sample_submission | id, sales | id, same set and required output order as test |

Dates use ISO calendar days. IDs and promotion/transaction counts are nonnegative integers, store numbers and clusters are positive integers. Sales are nonnegative real quantities and may be fractional. Oil can be missing. Stores, families and calendar categories are nonempty text. Test families must have a training reference. The synthetic Day 2 slide example has 35,000 records and weather. The seven Favorita inputs use observed sales as a demand proxy and include closures, promotions and location-specific events. Latent demand during stockouts is unobserved.

## Time and feature contract

One direct prediction targets one calendar date, store and family, 1–16 days after a forecast origin. An origin is the last day whose sales could have been observed. During backtesting the origin advances in 16-calendar-day blocks and restarts at each chronological boundary. Later holdout blocks may use completed earlier blocks as observed history. No fit or model selection uses a holdout target. The competition test has one origin, the last observed training date.

| Features in retail/contract.py order | Availability at issue time |
|---|---|
| day, month, year, dow, weekend, payday | Known calendar. Monday is 0. Payday flags the 15th and month end. |
| horizon, onpromotion | Days from origin and scheduled promotion count supplied before issuance |
| holiday | Scheduled Holiday, Transfer, Bridge or Additional applying nationally or to the store city/state. Transferred-away dates are excluded. Unscheduled Event records are excluded. |
| oil_asof | Last nonmissing published oil observation on or before the close of the origin |
| lag7, lag14, lag28 | Exact target date minus calendar lag within this series. Null if missing or after the origin. |
| weekday_last, weekday_avg | Most recent eligible same-weekday observation within four eligible weeks and mean over those weeks |
| mean7, std7, mean28, std28 | Per-series observation mean and population standard deviation over calendar windows ending on the origin |
| store_code, family, city, state, store_type, cluster_code | Store and product catalog known in advance. Store and cluster codes are strings. |

## Filesystem and serving interfaces

- `lake/bronze/<batch>/` contains the original bytes and manifest.json. The batch ID hashes the seven source checksums.
- `lake/silver/<batch>/` contains one parquet per table and quarantine. `lake/gold/<batch>/<feature-version>/` contains partition files under fit, validation, holdout and forecast, manifest.json and submission_order.parquet. `lake/current.json` selects the completed Gold release.
- Gold feature rows contain id, date, store_nbr, family, origin, sales and the ordered FEATURES fields. Family occurs once. Sales is null for forecast rows. A sealed Gold manifest identifies source checksums, batch and feature version.
- Member 2 writes `artifacts/model.joblib`, `metrics.json`, `forecasts.parquet` and `submission.csv`. Gold keeps a versioned release with metrics, forecasts, inventory and store summaries. A separate artifact directory per concurrent run prevents mixing releases.
- Forecast rows retain the input features and add prediction, recommended_inventory, demand_risk, batch_id, pipeline_run, feature_version, model_version, source_checksum and created_at. Member 3 converts these rows to read-only serving documents. SQLite runs locally. Cosmos uses a point read by numeric store_nbr partition and a versioned document ID.
- POST /predict accepts date (YYYY-MM-DD), store_nbr (positive integer), family (text) and onpromotion (nonnegative integer). Lookup supplies historical features. The caller may vary the planned promotion. A 200 response has exactly one numeric field, prediction. Missing coverage gives 404. Admin and viewer may predict. The stored business forecast is available via GET /forecast with date, store_nbr and family query parameters.
- Serve only trusted release directories. A separately supplied SHA-256 digest is checked before deserialization. CI fixture releases and full-data releases use separate directories and explicitly identified metrics.

