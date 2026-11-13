# B7: Deployment and Portfolio Package

Status: accepted complete.

## Goal

Make the project reproducible, demonstrable and explainable without requiring a
reader to inspect the implementation first.

## Delivered

- `Dockerfile`
- `docker-compose.yml`
- `.dockerignore`
- `.env.example`
- Existing Windows local launcher: `scripts/run_dev.ps1`
- Architecture SVG and Mermaid diagrams
- Reproducible six-frame demo GIF
- Demo script
- 10-minute interview walkthrough
- Resume bullets
- Portfolio package index

## Demo asset

`assets/demo-overview.gif` shows:

1. business question;
2. generated SQL;
3. MRR result;
4. three-month forecast;
5. MRR attribution;
6. quality gates.

It is generated with `scripts/generate_demo_gif.py` from project facts rather
than hand-written marketing screenshots.

## Local deployment

```powershell
python -m pip install -r requirements.txt
powershell -ExecutionPolicy Bypass -File scripts\run_dev.ps1
```

## Docker deployment

```powershell
docker compose up --build
```

Start Docker Desktop before this command. In the current development
environment, `docker compose config --quiet` passed but the Docker Linux engine
was not running, so the image build was not executed.

API: `http://127.0.0.1:8000`  
UI: `http://127.0.0.1:8501`

Provider settings are read from environment variables; `.env.example` lists the
required names without committing credentials.

## Portfolio acceptance

- One command starts both local UI and API.
- Docker Compose defines API, UI, health checks and shared data volume.
- README exposes quickstart, capabilities and verification.
- Architecture and state boundaries are documented.
- A query, SQL, table, forecast chart and attribution workflow are demonstrable.
- Interview walkthrough explains the project without reading code.

## Known limitations

- Docker uses one image for two services for simplicity, not minimal image size.
- Docker image build must be verified on a host with Docker Desktop/Linux engine
  running; local deployment is the verified execution path in this workspace.
- The GIF is a reproducible project overview, not a browser recording.
- Authentication, tenant isolation and production trace storage remain B8
  hardening work.
