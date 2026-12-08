# Runs the DriveWatch API tests inside the slim API image (it has fastapi, duckdb and lightgbm).
# From the repo root:   powershell -ExecutionPolicy Bypass -File .\run_tests.ps1
# Docker Desktop must be running. Needs the image drivewatch-api:slim (docker build -f docker/api/Dockerfile.slim -t drivewatch-api:slim docker/api).

# The test image is the slim image plus pinned pytest and httpx. The build is cached after the first time.
docker build -q -t drivewatch-api:test -f docker/api/Dockerfile.test docker/api | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Host "Could not build drivewatch-api:test"; exit 1 }
docker rm -f dwtest *> $null
docker run -d --rm --name dwtest -v "${PWD}:/workspace" drivewatch-api:test sleep 600 | Out-Null
docker exec dwtest python -m pytest -q -p no:cacheprovider tests/test_predict.py tests/test_feedback.py tests/test_fleet.py tests/test_fresh_clone.py tests/test_explain.py tests/test_whatif.py tests/test_status.py tests/test_timemachine.py tests/test_runs_drift.py tests/test_retrain.py tests/test_drift.py tests/test_daily.py
$code = $LASTEXITCODE
docker rm -f dwtest | Out-Null
exit $code
