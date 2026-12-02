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
```

### Windows (PowerShell)

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

## Run the web application

```bash
uvicorn rsna_badge2study.main:app --reload
```

Open http://127.0.0.1:8000. The browser camera API requires a secure context (HTTPS or localhost) and user permission. QR detection currently uses the browser BarcodeDetector API, which is not available in every browser.

The health endpoint is available at http://127.0.0.1:8000/health.

## Database

SQLite is used for the initial local persistence layer. By default, the database will live at `data/rsna_badge2study.sqlite3`. Override this path with the `RSNA_BADGE2STUDY_DATABASE` environment variable.

The initial `worklist_items` table contains the core fields that will later be mapped to DICOM Modality Worklist attributes. The database file is local runtime data and is not committed to Git.

## Run tests

```bash
pytest
```

## Project layout

```text
src/rsna_badge2study/
    main.py             FastAPI application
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
