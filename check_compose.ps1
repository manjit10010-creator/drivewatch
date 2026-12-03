# The Phase 5 gate: does `docker compose up` work from a FRESH clone (no data/, no mlflow.db, no mlruns/)?
# Clones the repo from GitHub (so push your changes first), starts both services, checks them, and shuts them down.
# From any folder:   powershell -ExecutionPolicy Bypass -File .\check_compose.ps1
# Needs Docker Desktop running and the ports 8000 and 5000 free (stop other API or MLflow containers first).
# The first run builds the MLflow image (a few minutes). The clone stays in $Dir; delete it when you are done.

param([string]$Dir = "$env:TEMP\drivewatch-fresh")

if (Test-Path $Dir) { Remove-Item -Recurse -Force $Dir }
git clone https://github.com/manjit10010-creator/drivewatch $Dir
Push-Location $Dir
docker compose up --build -d

Write-Host "--- waiting for the API on port 8000 (up to 2 minutes)"
for ($i = 0; $i -lt 30; $i++) {
    curl.exe -s -f -o NUL http://localhost:8000/docs
    if ($LASTEXITCODE -eq 0) { break }
    Start-Sleep -Seconds 4
}
Write-Host "--- GET /health  (expect HTTP 503: the data has not been built in a fresh clone)"
curl.exe -s -w "\nHTTP %{http_code}\n" http://localhost:8000/health
Write-Host "--- GET /docs  (expect HTTP 200)"
curl.exe -s -o NUL -w "HTTP %{http_code}\n" http://localhost:8000/docs
Write-Host "--- MLflow UI  (expect HTTP 200)"
curl.exe -s -o NUL -w "HTTP %{http_code}\n" http://localhost:5000/
Write-Host "--- app page on port 8080  (expect HTTP 200)"
curl.exe -s -o NUL -w "HTTP %{http_code}\n" http://localhost:8080/
Write-Host "--- a drive page address  (expect HTTP 200)"
curl.exe -s -o NUL -w "HTTP %{http_code}\n" http://localhost:8080/drive/ABC123
Write-Host "--- API through the app  (expect HTTP 503, same as /health above)"
curl.exe -s -w "\nHTTP %{http_code}\n" http://localhost:8080/api/health
Write-Host "--- containers"
docker compose ps
docker compose down
Pop-Location
