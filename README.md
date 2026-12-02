# Retail demand forecasting and MLOps

This project uses past sales to forecast daily demand for each product family at each store in Ecuador. Inventory planners can use the forecasts to prepare for promotions and decide how much stock to keep on hand.

## System architecture

~~~mermaid
flowchart TD
    subgraph Offline[Data preparation and model training]
        CSV[Seven source CSVs] --> B[Bronze: original bytes and checksums]
        B --> S[Silver: typed tables]
        S --> Q[Quarantine and quality report]
        S --> E[Exploratory analysis]
        S --> G[Gold: features by date, store and family]
        G --> T[Train and validate candidate pipelines]
        T --> M[Fitted pipeline and release metadata]
        T --> F[Forecasts, metrics and inventory recommendations]
    end
    B --> Blob[Azurite Blob: versioned lake files]
    S --> Blob
    G --> Blob
    F --> Blob
    F --> C[Cosmos DB: forecast documents]
    F --> L[SQLite: local projection]
    subgraph Serving[Member 3 serving application]
        A[FastAPI inside Docker]
    end
    M -->|Read-only mount at startup| A
    A -->|Point read by partition and document ID| C
    A -->|Local serving option| L
    A -->|Verify identity and role| U[Cosmos users or local hashed accounts]
    Client[Swagger or API client] -->|Login, then bearer token and forecast request| A
~~~

Azurite and Cosmos run as local emulators. Blob stores the governed lake files. Cosmos holds the small set of documents needed for serving. Each forecast carries its batch, origin, feature version and model version so a prediction can be traced to its release.

## Workflow and team ownership

| Owner | Input and work completed | Handover |
|---|---|---|
| Member 1 ? suman-ju | Ingested sales, stores, transactions, oil, holidays, test rows and submission IDs. Validated types, keys and references, quarantined invalid rows and analyzed sales patterns. | Versioned feature partitions, source manifest and submission order. [Data guide](docs/member1.md) |
| Member 2 ? tushartitaniitr | Compared models and baselines on chronological data, evaluated feature importance, saved the fitted preprocessing pipeline and generated forecasts. | Trusted model, checksum, metrics, forecast rows and submission. [Training guide](docs/member2.md) |
| Member 3 ? Prasoon7488 | Implemented FastAPI, JWT login, role checks, Cosmos publishing and lookup, Docker packaging, API tests and GitHub PR checks. | A runnable service with an authenticated prediction endpoint and a required merge check. [Serving guide](docs/member3.md) |

## Member 3 workflow from login to prediction

1. **Publish the release.** The publisher writes forecast documents to Cosmos and writes a release marker after the documents are available. A SQLite projection supports independent development.
2. **Start the API.** FastAPI checks the trusted model checksum, feature schema, library versions and projection marker. It loads the fitted pipeline once during startup.
3. **Authenticate.** The client submits its username and password to `POST /login`. The service verifies the salted scrypt password hash and issues a JWT valid for 30 minutes.
4. **Predict.** An admin or viewer sends a bearer token, date, store number, product family and promotion count to `POST /predict`. The API runs the saved pipeline and returns predicted sales.

| Endpoint | Access and purpose |
|---|---|
| `GET /health`, `GET /ready` | Public process and release-readiness checks |
| `POST /login` | Exchange credentials for a bearer token |
| `POST /predict` | Admin or viewer requests a sales prediction |
| `GET /forecast` | Admin or viewer retrieves the published forecast and inventory estimate |
| `GET /model/info` | Admin inspects the active model release |

A successful prediction returns 200. Missing or expired tokens return 401, insufficient roles return 403, unpublished forecast keys return 404 and invalid fields return 422. The inventory recommendation rounds predicted sales plus a 10% buffer up to a whole unit.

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

Place the seven original CSVs in the project root or supply their folder to `--source`. Run these commands in the activated shell. Each training run needs a fresh output directory. The version 2 feature release uses chronological 70% training, 10% validation and 20% test dates. Validation MAE determines model and feature selection. The final evaluation is recorded in `metrics.json`.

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
$env:COSMOS_USERS_CONTAINER='store-sale-users-v2'
python -m retail.api.identities --server-env .local/demo-v2/server.env
$env:PROJECTION_BACKEND='cosmos'
$env:AUTH_BACKEND='cosmos'
python -m uvicorn retail.api.app:app --env-file .local/demo-v2/server.env --host 127.0.0.1 --port 8001
~~~

Bronze preserves the source bytes. Silver writes typed tables and quarantine. Gold writes row-level feature parts. Training saves the fitted pipeline, metrics, inventory forecasts and sample-ordered submission. The next commands publish SQLite and Cosmos projections, upload the lake to Azurite, provision salted demo identities, and start the protected API. Use a second terminal for requests.

## Pull request checks

~~~mermaid
flowchart LR
    PR[Pull request to main] --> Q[Build fixture release and run pytest]
    Q -->|Success| D[Build Docker image and test authenticated prediction]
    Q --> Gate[Required merge-gate]
    D --> Gate
    Gate -->|Both jobs pass| Ready[Eligible to merge]
~~~

CI generates a small synthetic release so collaborators can run the checks without the original CSVs or a cloud account. The quality job uploads the pytest report, metrics and feature importance. The Docker job checks the image contents, non-root runtime, readiness and prediction on the container port. The required check fails if either mandatory job fails or is skipped. The recorded suite passed 43 local tests. [Workflow](.github/workflows/ci.yml) ? [Successful PR run](https://github.com/Prasoon7488/STORE-SALE-PROJECT/actions/runs/46868763277)

Run these checks from a second activated PowerShell terminal after starting the host service above.

~~~powershell
python -m pytest -q
python -m workshop.smoke --url http://127.0.0.1:8001 --client .local/demo-v2/client.json
~~~

For a presentation, show readiness, a viewer prediction, a rejected request and the PR checks. The sales history ends on 15 August 2017. Serving a newer period requires updated observations and a newly published forecast window. [Instructor demonstration guide](docs/demo.md)
