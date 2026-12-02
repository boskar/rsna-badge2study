# RSNA Badge2Study

Python application for collecting study information from QR codes, exposing a DICOM Modality Worklist (MWL), and receiving DICOM images.

The application provides a FastAPI web UI with a browser-based QR scanner, SQLite-backed DICOM Modality Worklist (C-FIND), DICOM Storage (C-STORE), and a Performed Studies page that lists received studies, image counts, and browser previews.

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

## DICOM MWL and Storage SCP

The application starts one DICOM SCP alongside FastAPI. It accepts:

- Modality Worklist Information Model - FIND (C-FIND)
- Standard DICOM Storage SOP Classes (C-STORE), using the Storage Presentation Contexts provided by pynetdicom

Both services use the same listener address, TCP port, and Called AE Title. The default configuration is:

```dotenv
RSNA_BADGE2STUDY_MWL_HOST=0.0.0.0
RSNA_BADGE2STUDY_MWL_PORT=11112
RSNA_BADGE2STUDY_MWL_AE_TITLE=BADGE2STUDY
RSNA_BADGE2STUDY_SCHEDULED_STATION_AE_TITLE=AE_Vscan_Air
RSNA_BADGE2STUDY_DICOM_STORAGE_DIRECTORY=data/dicom
```

Configure the ultrasound workstation with the server IP, TCP port `11112`, and Called AE Title `BADGE2STUDY`. The default Scheduled Station AE Title is `AE_Vscan_Air`, configurable through `RSNA_BADGE2STUDY_SCHEDULED_STATION_AE_TITLE`. It identifies the destination ultrasound device in each MWL item.

Received instances are stored without conversion or modification in:

```text
data/dicom/<AccessionNumber>/<SOPInstanceUID>.dcm
```

The storage directory is configurable through `RSNA_BADGE2STUDY_DICOM_STORAGE_DIRECTORY`. The default `data/` directory is excluded from Git, so neither the SQLite database nor received DICOM files are committed to the repository. The receiver requires a safe Accession Number (1-16 alphanumeric characters, underscore, dot or hyphen) and a valid SOP Instance UID to construct the storage path. Invalid identifiers are rejected instead of being used as filesystem paths.

The initial C-FIND implementation supports matching on Patient ID, Accession Number, Modality, and Scheduled Procedure Step Start Date (including date ranges). Responses include patient demographics, study/request identifiers, Accession Number, Requested Procedure Description, and Scheduled Procedure Step details.

The listener binds to all network interfaces by default. Allow inbound TCP/11112 in the host firewall only from trusted modality devices or network segments; do not expose DICOM directly to the public internet.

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
- Scheduled Station AE Title: configured by `RSNA_BADGE2STUDY_SCHEDULED_STATION_AE_TITLE`, default `AE_Vscan_Air`

The random birth date is generated only for proof-of-concept testing. It must not be mistaken for a real patient's demographic data. Existing SQLite databases are migrated automatically; existing worklist rows receive generated birth dates and identifiers during migration.

Example configuration:

```dotenv
RSNA_BADGE2STUDY_MODALITY=US
RSNA_BADGE2STUDY_STUDY_DESCRIPTION=Ultrasound
RSNA_BADGE2STUDY_PATIENT_SEX=O
RSNA_BADGE2STUDY_SCHEDULED_STATION_AE_TITLE=AE_Vscan_Air
```

## Run the web application

```bash
uvicorn rsna_badge2study.main:app --host 127.0.0.1 --port 8000
```

The browser camera API requires a secure context (HTTPS or localhost) and user permission. QR detection currently uses the browser BarcodeDetector API, which is not available in every browser.

## Performed Studies\n\nOpen **Performed Studies** from the QR scanner home page (or visit `/badge2study/performed-studies`) to browse received studies. Studies are grouped by Accession Number and display Patient Name, Accession Number, Study Date, Study Time, image count, and a thumbnail for each received instance. Thumbnails are generated as PNG previews from the original DICOM files; the original instances remain unchanged on disk. The first frame is shown for multi-frame objects. Preview decoding depends on the pixel data transfer syntax and installed pydicom handlers; unsupported compressed syntaxes may require an additional decoder plugin.\n\n## Database and image storage

SQLite is used for local persistence. By default, the database lives at `data/rsna_badge2study.sqlite3`. DICOM instances are stored under `data/dicom/`. Override the database path with `RSNA_BADGE2STUDY_DATABASE` and the image directory with `RSNA_BADGE2STUDY_DICOM_STORAGE_DIRECTORY` in `.env`.

## Run tests

```bash
pytest
```

## Project layout

```text
src/rsna_badge2study/
    config.py           Runtime configuration (.env)
    main.py             FastAPI application and DICOM server lifecycle
    database.py         SQLite initialization, migrations and worklist persistence
    mwl_server.py       Combined DICOM MWL C-FIND and Storage C-STORE SCP
    qr_parser.py        Badge QR payload parser
tests/
pyproject.toml
```

## Planned components

- DICOM image conversion and presentation in the web UI
- Complete MWL matching-key and return-key conformance review
- Configuration, logging, and deployment hardening
