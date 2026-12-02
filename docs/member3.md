# Member 3 · Your serving and CI handover

The version 2 model trained with chronological 70/10/20 dates is available at http://127.0.0.1:18081/docs. Use the viewer password in .local/demo-v2/client.json there. The earlier version 1 container is at port 18080. Port 8000 belongs to a separate FastAPI application. The commands below start an independent fixture service on port 8001.

Own retail/api, retail/passwords.py, Dockerfile, .dockerignore, docker-compose.yml, workshop/smoke.py, tests/api, the cross-module integration test and .github. Member 1 supplies the feature schema. Member 2 supplies a trusted fitted release. You can exercise your complete service before either handover.

## Independent development

Run these commands in the activated PowerShell terminal at the repository root. The fixture creates a fitted constant model with a published forecast of 120. Publish its projection, generate local random passwords and start the server. The account generator requires a fresh output folder.

~~~powershell
python -m workshop.fixtures serving --out work/member3
python -m retail.api.publish --artifacts work/member3
python -m workshop.accounts --artifacts work/member3 --out .local/member3
python -m pytest tests/api -q
python -m uvicorn retail.api.app:app --env-file .local/member3/server.env --host 127.0.0.1 --port 8001
~~~

## Authenticate and predict

In another PowerShell terminal in the same directory use the following example. For the real release substitute .local/demo/client.json. Open http://127.0.0.1:8001/docs and select Authorize with the generated viewer username and password to repeat it in Swagger UI.

~~~powershell
$base='http://127.0.0.1:8001'
$users=Get-Content .local/member3/client.json -Raw | ConvertFrom-Json
$login=Invoke-RestMethod "$base/login" -Method Post -Body @{username='viewer';password=$users.viewer}
$headers=@{Authorization="Bearer $($login.access_token)"}
$body=@{date='2017-08-16';store_nbr=1;family='BEVERAGES';onpromotion=0} | ConvertTo-Json
Invoke-RestMethod "$base/predict" -Method Post -Headers $headers -ContentType application/json -Body $body
Invoke-RestMethod "$base/forecast?date=2017-08-16&store_nbr=1&family=BEVERAGES" -Headers $headers
$curlLogin=curl.exe -s -X POST "$base/login" -d "username=viewer" --data-urlencode "password=$($users.viewer)" | ConvertFrom-Json
$body | curl.exe -s "$base/predict" -H "Authorization: Bearer $($curlLogin.access_token)" -H "Content-Type: application/json" --data-binary '@-'
~~~

Admin and viewer can predict. Only admin can read /model/info. Auditor receives 403. A missing, expired or invalid token returns 401. Invalid fields return 422. Unpublished dates return 404. Health and readiness are public. HS256 tokens carry issuer, audience, subject, role and a 30-minute expiry. Each request checks the current user role.

## Day 2 emulators

Use README’s full integration sequence. Dot-sourcing scripts/emulators.ps1 reuses azurite-blob and cosmos-emulator, their loopback ports and persistent volumes. The Azurite SDK shortcut resolves the standard local endpoint and development account. The vNext emulator accepts a generated base64 SDK key or your existing local key. Put URLs into PowerShell as plain strings. The existing gold_demand_summary container partitions on /product_id. Forecast documents use store-sale:store:<number> inside that field and a model-versioned ID. The API reads by both values. A new forecast container can use /store_nbr directly. The users container uses /username and stores salted scrypt hashes. Set AUTH_BACKEND and PROJECTION_BACKEND to cosmos for emulator-backed login and prediction. [Microsoft emulator behavior](https://learn.microsoft.com/en-us/azure/cosmos-db/emulator-linux)

## Docker and CI

~~~powershell
docker build -t store-sale-project:workshop .
python -m workshop.smoke --image store-sale-project:workshop --artifacts work/member3
docker compose up -d --build api
python -m workshop.smoke --url http://127.0.0.1:18080 --client .local/demo/client.json
python -m pytest -q --junitxml=reports/pytest.xml
python -m workshop.red_green
~~~

The first smoke test creates its own container, checks the image file list and UID, mounts three files read-only, discovers the mapped port, authenticates and checks HTTP responses. Compose uses the full local release and SQLite by default. The host Uvicorn commands exercise Cosmos. For fixture-only Compose set RETAIL_BUNDLE to ./work/member3 and RETAIL_ENV_FILE to .local/member3/server.env before startup.

For an emulator-backed Compose demonstration, dot-source scripts/emulators.ps1, provision the two Cosmos containers as in README, and set PROJECTION_BACKEND and AUTH_BACKEND to cosmos before starting Compose. The container connects to the host emulator through host.docker.internal.

For a new change branch from an updated main. The original integration PR used feature/model-ci. Use feature/serving-ci for your next change.

~~~powershell
git switch main
git pull --ff-only
git switch feature/serving-ci
git add retail/api tests/api .github Dockerfile docker-compose.yml
git diff --cached --stat
git commit -m "Verify protected predictions and container readiness"
git push -u origin feature/serving-ci
gh pr create --base main --head feature/serving-ci --fill
~~~

For a fresh workshop integration branch use `git switch -c feature/model-ci` when that branch name is available. The GitHub web Compare & pull request button works without gh. In Settings → Branches protect main, require status checks, select merge-gate, require up-to-date branches and enforce for administrators. The final job checks both job conclusions even when Docker is skipped. Hand over the URL, release digest, schema, CI run links and status-code evidence. Keep client.json and server.env local.

