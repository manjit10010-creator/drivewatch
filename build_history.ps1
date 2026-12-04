# Builds the time machine data: features and scores for January to March 2026.
# Writes two NEW tables (features_history, fleet_scores_history). June's tables are not touched.
# Run from the repo root with Docker Desktop running and the API stopped (DuckDB allows one writer).
if (-not (Test-Path 'src\models\score_fleet.py')) { Write-Host 'Wrong folder: run this from the repo root.'; exit 1 }
$vol = "${PWD}:/workspace"

Write-Host '--- 1/2 features ---'
docker run --rm -v $vol drivewatch-spark python src/features/build_scoring_features.py `
    --start 2026-01-01 --end 2026-03-31 --table features_history
if ($LASTEXITCODE -ne 0) { Write-Host 'Feature build FAILED. Stopping.'; exit 1 }

Write-Host '--- 2/2 scores ---'
docker run --rm -e GIT_PYTHON_REFRESH=quiet -v $vol drivewatch-ml python src/models/score_fleet.py `
    --table features_history --out-table fleet_scores_history
if ($LASTEXITCODE -ne 0) { Write-Host 'Scoring FAILED. Stopping.'; exit 1 }
