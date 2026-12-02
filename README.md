# Store Sale Project

Forecast daily sales for one Ecuadorian store and product family. Three owners share a versioned interface and can test independently. Start with the guide for your role.

| Owner | Guide | Independent input |
|---|---|---|
| Member 1 · suman-ju | [Data engineering](docs/member1.md) | Seven synthetic or supplied CSVs |
| Member 2 · tushartitaniitr | [Model training](docs/member2.md) | Synthetic Gold feature parts |
| Member 3 · Prasoon7488 | [API, emulators, Docker and CI](docs/member3.md) | Standalone fitted serving fixture |

## Windows setup

Run these commands from the parent directory for a new checkout. In the existing store_sale_project workspace start with the virtual environment commands. Python 3.14, Git, and Docker Desktop in Linux container mode are the workshop tools.

~~~powershell
git clone https://github.com/Prasoon7488/STORE-SALE-PROJECT.git store_sale_project
cd store_sale_project
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
~~~

Activation selects the project interpreter. If PowerShell blocks activation, run `.\.venv\Scripts\python.exe` in place of `python`. The installation pins the direct training and serialization libraries used by the container.

## Full integration

Place the seven original CSVs in the project root or supply their folder to `--source`. Run these commands in the activated shell. Each training run needs a fresh output directory. The version 2 feature release uses chronological 70% training, 10% validation and 20% test dates. Model selection and feature selection use validation only; final test scores are recorded once in `metrics.json`.

~~~powershell
python -m retail.data.prepare --source . --lake lake
python -m retail.data.eda --lake lake --out reports/eda
python -m retail.ml.train --lake lake --out artifacts-70-10-20 --scope full
python -m retail.ml.verify artifacts-70-10-20
python -m retail.api.publish --artifacts artifacts-70-10-20
python -m workshop.accounts --artifacts artifacts-70-10-20 --out .local/demo-v2
. .\scripts\emulators.ps1
python -m retail.data.blob --lake lake
python -m retail.api.publish --artifacts artifacts-70-10-20 --backend cosmos
python -m retail.api.identities --server-env .local/demo-v2/server.env
$env:PROJECTION_BACKEND='cosmos'
$env:AUTH_BACKEND='cosmos'
python -m uvicorn retail.api.app:app --env-file .local/demo-v2/server.env --host 127.0.0.1 --port 8001
~~~

Bronze preserves the source bytes. Silver writes typed tables and quarantine. Gold writes row-level feature parts. Training saves the fitted pipeline, metrics, inventory forecasts and sample-ordered submission. The next commands publish SQLite and Cosmos projections, upload the lake to Azurite, provision salted demo identities, and start the protected API. Use a second terminal for requests.

## Architecture

~~~mermaid
flowchart LR
 CSV[Seven original CSVs] --> B[Immutable Bronze and manifest]
 B --> S[Typed Silver tables and quarantine]
 S --> G[Gold point-in-time feature blocks]
 G --> M[Chronological selection and holdout]
 M --> A[Pipeline and metrics]
 M --> F[Gold forecasts and inventory]
 B --> Z[Azurite Blob]
 S --> Z
 G --> Z
 F --> Z
 F --> C[Cosmos serving projection]
 C --> API[JWT protected FastAPI]
 A --> API
 U[Cosmos hashed users] --> API
 API --> D[Docker smoke test]
 D --> P[Required GitHub merge gate]
~~~

Data engineering controls the lake writer. Training reads Silver-grain features and writes release-specific Gold results. Applications point-read the published horizon. In Azure use separate writer and reader identities and retention policies. In the workshop both emulators persist locally. SQLite and injected identity settings support independent testing.

See the [schema and feature dictionary](docs/contracts.md), [model card](docs/model-card.md), [verification and slide traceability](docs/verification.md), and [demonstration and viva](docs/demo.md).

