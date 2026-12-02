# MLflow tracking UI for DriveWatch. The API image only has mlflow-skinny (no UI server), so the UI gets its own small image.
# Build from the repo root:  docker build -t drivewatch-mlflow docker/mlflow     (docker compose does this for you)
# The repo is mounted at /workspace: runs are in /workspace/mlflow.db, files in /workspace/mlruns.
FROM python:3.11-slim

RUN pip install --no-cache-dir mlflow==3.18.0

WORKDIR /workspace
EXPOSE 5000
CMD ["mlflow", "server", "--backend-store-uri", "sqlite:////workspace/mlflow.db", "--default-artifact-root", "/workspace/mlruns", "--host", "0.0.0.0", "--port", "5000"]
