# RSNA Badge2Study

Python application for collecting study information from QR codes, exposing a DICOM Modality Worklist (MWL), and receiving DICOM images.

The current stage provides an initial FastAPI web UI with a browser-based QR scanner and a starter SQLite schema. QR payload parsing and DICOM services are not implemented yet.

## Requirements

- Python 3.10+
- pip

## Development setup

Create a virtual environment in the project root. The `.venv/` directory is ignored by Git and should not be committed.

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[dev]"
cp .env.example .env
```

### Windows (PowerShell)

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
Copy-Item .env.example .env
```

## URL configuration and reverse proxy

The application registers its routes under a configurable path prefix. The default is `/badge2study`, so it serves:

- UI: `http://127.0.0.1:8000/badge2study/`
- Health: `http://127.0.0.1:8000/badge2study/health`
- API docs: `http://127.0.0.1:8000/badge2study/docs`

Set `RSNA_BADGE2STUDY_APP_BASE_PATH` in `.env` to change the prefix. Use an empty value or `/` to serve from the root.

**Nginx must preserve the URI path and must not strip the prefix.** For example:

```nginx
location /badge2study/ {
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

Notice that `proxy_pass` has no trailing slash or URI component. Nginx therefore forwards `/badge2study/...` unchanged to FastAPI. Do not use `rewrite` or a `proxy_pass` target ending in `/` for this location.

## Run the web application

```bash
uvicorn rsna_badge2study.main:app --host 127.0.0.1 --port 8000
```

The browser camera API requires a secure context (HTTPS or localhost) and user permission. QR detection currently uses the browser BarcodeDetector API, which is not available in every browser.

## Database

SQLite is used for the initial local persistence layer. By default, the database will live at `data/rsna_badge2study.sqlite3`. Override it with `RSNA_BADGE2STUDY_DATABASE` in `.env`.

## Run tests

```bash
pytest
```

## Project layout

```text
src/rsna_badge2study/
    config.py           Runtime configuration (.env)
    main.py             FastAPI application and URL-prefixed routes
    database.py         SQLite initialization and initial schema
    templates/index.html QR scanner UI
tests/
pyproject.toml
```

## Planned components

- Define and parse the QR payload format
- Validate and persist parsed patient/study data
- DICOM Modality Worklist SCP (C-FIND)
- DICOM Storage SCP (C-STORE)
- Configuration, logging, and deployment hardening
