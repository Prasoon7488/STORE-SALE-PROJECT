# Dot-source from PowerShell. Services bind to loopback and reuse persistent volumes.
$ErrorActionPreference = 'Stop'
foreach ($service in @('azurite-blob','cosmos-emulator')) {
    $exists = docker ps -a --filter "name=^/$service$" --format '{{.Names}}'
    if ($exists -eq $service) {
        docker start $service | Out-Null
    } elseif ($service -eq 'azurite-blob') {
        docker volume create azurite_data | Out-Null
        docker run -d --name azurite-blob -p 127.0.0.1:10000:10000 -v azurite_data:/data mcr.microsoft.com/azure-storage/azurite:latest azurite-blob --blobHost 0.0.0.0 --blobPort 10000 --location /data --disableTelemetry
    } else {
        docker volume create cosmos_data | Out-Null
        docker run -d --name cosmos-emulator -p 127.0.0.1:8081:8081 -p 127.0.0.1:8080:8080 -p 127.0.0.1:1235:1234 -v cosmos_data:/data mcr.microsoft.com/cosmosdb/linux/azure-cosmos-emulator:vnext-latest --protocol http --data-path /data
    }
    if ($LASTEXITCODE -ne 0) { throw "Could not start $service" }
}
$env:AZURE_STORAGE_CONNECTION_STRING = 'UseDevelopmentStorage=true'
$env:COSMOS_ENDPOINT = 'http://localhost:8081'
if (-not $env:COSMOS_KEY) {
    # The vNext emulator accepts a generated base64 value for the SDK signer.
    $env:COSMOS_KEY = python -c "import base64,secrets;print(base64.b64encode(secrets.token_bytes(48)).decode())"
}
$env:COSMOS_DATABASE = 'day2_lab'
$env:COSMOS_CONTAINER = 'gold_demand_summary'
$env:COSMOS_USERS_CONTAINER = 'users'
