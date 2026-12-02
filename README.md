# RSNA Badge2Study

Python application for collecting study information from QR codes, exposing a DICOM Modality Worklist (MWL), and receiving DICOM images.

The current stage provides a FastAPI web UI with a browser-based QR scanner, QR payload parsing, SQLite persistence of initial DICOM worklist attributes, and a DICOM MWL SCP supporting C-FIND.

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
Copy-Item .env.example .env
```

## URL configuration and reverse proxy

The application registers its HTTP routes under a configurable path prefix. The default is `/badge2study`:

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

## DICOM Modality Worklist SCP

The application starts a DICOM MWL SCP alongside FastAPI. It accepts the Modality Worklist Information Model - FIND SOP Class and responds to C-FIND requests using rows stored in SQLite.

Default listener configuration in `.env`:

```dotenv
RSNA_BADGE2STUDY_MWL_HOST=0.0.0.0
RSNA_BADGE2STUDY_MWL_PORT=11112
RSNA_BADGE2STUDY_MWL_AE_TITLE=BADGE2STUDY
RSNA_BADGE2STUDY_SCHEDULED_STATION_AE_TITLE=
```

Configure the modality workstation with the server IP, TCP port `11112`, and Called AE Title `BADGE2STUDY`. Set `RSNA_BADGE2STUDY_SCHEDULED_STATION_AE_TITLE` to the actual AE Title configured on the ultrasound device. Do not guess this value: the Scheduled Station AE Title in each MWL item must identify the intended modality station. The listener binds to all network interfaces by default. Allow inbound TCP/11112 in the host firewall only from trusted modality devices or network segments; do not expose DICOM directly to the public internet.

The initial C-FIND implementation supports matching on Patient ID, Accession Number, Modality, and Scheduled Procedure Step Start Date (including date ranges). Responses include patient demographics, study/request identifiers, Accession Number, Requested Procedure Description, and Scheduled Procedure Step details.

## DICOM worklist fields

Each accepted badge scan creates an initial worklist row with:

- Patient ID and Patient Name parsed from the QR payload
- Patient Birth Date: generated randomly once per record between 1950-01-01 and 2010-12-31 (proof of concept only; not real patient data)
- Patient Sex: configurable through `RSNA_BADGE2STUDY_PATIENT_SEX`, default `O` (DICOM Other)
- Accession Number: random `RSNA` plus six digits (10 characters total), within DICOM VR SH length limits
- Study ID: same value as Accession Number
- Study Instance UID: generated DICOM UID, persisted with the worklist item
- Requested Procedure ID and Scheduled Procedure Step ID: currently set to the Accession Number
- Requested Procedure Description and Scheduled Procedure Step Description: configured by `RSNA_BADGE2STUDY_STUDY_DESCRIPTION`, default `Ultrasound`
- Scheduled Procedure Step Start Date: current server-local date (DICOM DA, `YYYYMMDD`)
- Scheduled Procedure Step Start Time: `09:00:00` (DICOM TM, `HHMMSS`)
- Modality: configured by `RSNA_BADGE2STUDY_MODALITY`, default `US`
- Scheduled Station AE Title: configured by `RSNA_BADGE2STUDY_SCHEDULED_STATION_AE_TITLE`; it must match the target modality's AE Title

The random birth date is generated only for proof-of-concept testing. It must not be mistaken for a real patient's demographic data. Existing SQLite databases are migrated automatically; existing worklist rows receive generated birth dates and identifiers during migration.

Example configuration:

```dotenv
RSNA_BADGE2STUDY_MODALITY=US
RSNA_BADGE2STUDY_STUDY_DESCRIPTION=Ultrasound
RSNA_BADGE2STUDY_PATIENT_SEX=O
RSNA_BADGE2STUDY_SCHEDULED_STATION_AE_TITLE=
```

## Run the web application

```bash
uvicorn rsna_badge2study.main:app --host 127.0.0.1 --port 8000
```

The browser camera API requires a secure context (HTTPS or localhost) and user permission. QR detection currently uses the browser BarcodeDetector API, which is not available in every browser.

## Database

SQLite is used for local persistence. By default, the database lives at `data/rsna_badge2study.sqlite3`. Override it with `RSNA_BADGE2STUDY_DATABASE` in `.env`.

## Run tests

```bash
pytest
```

## Project layout

```text
src/rsna_badge2study/
    config.py           Runtime configuration (.env)
    main.py             FastAPI application and lifecycle
    database.py         SQLite initialization, migrations and worklist persistence
    mwl_server.py       DICOM MWL C-FIND SCP
    qr_parser.py        Badge QR payload parser
tests/
pyproject.toml
```

## Planned components

- DICOM Storage SCP (C-STORE)
- Complete MWL matching-key and return-key conformance review
- Configuration, logging, and deployment hardening
