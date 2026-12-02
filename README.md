# RSNA Badge2Study

RSNA Badge2Study is a proof-of-concept application for turning conference badge QR codes into DICOM Modality Worklist (MWL) entries, receiving ultrasound images, and browsing performed studies.

The application combines:

- FastAPI web application with an English-language browser UI
- RSNA badge QR code scanner using the browser camera and `BarcodeDetector`
- SQLite-backed DICOM Modality Worklist SCP (C-FIND)
- DICOM Storage SCP (C-STORE)
- Performed Studies gallery with browser previews
- Worklist Management page
- Optional idle-based AI-assisted ultrasound image review using the OpenAI Responses API

> **Proof of concept only.** This project is not a clinical information system and its generated demographics, image previews, and AI-assisted reports are not suitable for clinical decision-making. AI output must be reviewed by a qualified professional. Do not use identifiable patient data unless your organization has approved the data flow and applicable privacy, security, and regulatory requirements.

## Requirements

- Python 3.10+
- pip
- A DICOM modality or test SCU for MWL C-FIND and Storage C-STORE testing
- For the optional AI feature: an OpenAI API key and network access to the OpenAI API

## Development setup

Create a virtual environment in the project root. The `.venv/` directory is ignored by Git.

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

Edit `.env` as needed. It is excluded from Git. Never put API keys, passwords, or other credentials in `.env.example`, source files, or commits.

## Run the application

From the project root, with the virtual environment activated:

```bash
uvicorn rsna_badge2study.main:app --host 127.0.0.1 --port 8000
```

The application starts both the HTTP server and the combined DICOM MWL/Storage SCP. The default web endpoints are:

| Page / endpoint | URL |
|---|---|
| RSNA Badge QR Code Scanner | `http://127.0.0.1:8000/badge2study/` |
| Performed Studies | `http://127.0.0.1:8000/badge2study/performed-studies` |
| Worklist Management | `http://127.0.0.1:8000/badge2study/worklist-management` |
| Health check | `http://127.0.0.1:8000/badge2study/health` |
| OpenAPI docs | `http://127.0.0.1:8000/badge2study/docs` |

The QR scanner requires camera permission and a secure browser context (HTTPS or localhost). It uses the browser `BarcodeDetector` API, which is not supported by every browser; current Chrome- or Edge-based browsers are recommended.

## URL prefix and reverse proxy

HTTP routes are registered under a configurable path prefix. The default is `/badge2study`. Change it with `RSNA_BADGE2STUDY_APP_BASE_PATH`. An empty value or `/` serves the app from the URL root.

**Nginx must preserve the URI path and must not strip the prefix.** Example:

```nginx
location /badge2study/ {
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

The `proxy_pass` target intentionally has no trailing slash or URI component. Do not add a rewrite that removes `/badge2study`.

## QR badge format

The RSNA badge scanner accepts the RSNA badge payload format only. It expects exactly five dollar-separated fields:

```text
PatientID$Issuer$FirstName$LastName$Context
```

Example:

```text
206642$RSNA1226$Oskar$Bozek$Slaski Uniwersytet Medyczny w Katowicach
```

The parser extracts the following values from that RSNA badge format:

- `PatientID` as DICOM Patient ID
- `FirstName` and `LastName` to build DICOM Patient Name in `Family^Given` order (example: `Bozek^Oskar`)

Issuer and Context are currently ignored. Patient ID, first name, and last name must be non-empty.

## DICOM MWL and Storage SCP

The application starts one DICOM SCP listener that accepts:

- Modality Worklist Information Model - FIND (C-FIND)
- Standard DICOM Storage SOP Classes (C-STORE), using the Storage Presentation Contexts provided by pynetdicom

Both services use the same listener address, TCP port, and Called AE Title. Defaults:

```dotenv
RSNA_BADGE2STUDY_MWL_HOST=0.0.0.0
RSNA_BADGE2STUDY_MWL_PORT=11112
RSNA_BADGE2STUDY_MWL_AE_TITLE=BADGE2STUDY
RSNA_BADGE2STUDY_SCHEDULED_STATION_AE_TITLE=AE_Vscan_Air
RSNA_BADGE2STUDY_DICOM_STORAGE_DIRECTORY=data/dicom
```

Configure the ultrasound modality with the server IP, TCP port `11112`, and Called AE Title `BADGE2STUDY`. The Scheduled Station AE Title defaults to `AE_Vscan_Air`; configure the device and application consistently.

Received DICOM instances are stored in their original DICOM representation at:

```text
data/dicom/<AccessionNumber>/<SOPInstanceUID>.dcm
```

The receiver validates Accession Number and SOP Instance UID before using them in filesystem paths. Invalid identifiers are rejected. The initial C-FIND implementation supports matching on Patient ID, Accession Number, Modality, and Scheduled Procedure Step Start Date (including date ranges). Responses include patient demographics, study/request identifiers, Accession Number, Requested Procedure Description, and Scheduled Procedure Step details.

The listener binds to all network interfaces by default. Restrict inbound TCP/11112 in the host firewall to trusted modality devices or network segments. Do not expose DICOM directly to the public internet.

## Worklist data and proof-of-concept demographics

Each accepted badge scan creates an initial worklist entry containing:

- Patient ID and Patient Name parsed from the QR payload
- Patient Birth Date: deterministically derived from Patient ID using SHA-256, within 1950-01-01 through 2025-12-31
- Patient Sex: configurable, default `O` (DICOM Other)
- Accession Number: `RSNA` plus six random digits
- Study ID: same value as Accession Number
- Study Instance UID: generated DICOM UID, persisted with the worklist item
- Requested Procedure ID and Scheduled Procedure Step ID: same value as Accession Number
- Requested Procedure Description and Scheduled Procedure Step Description: default `Ultrasound`
- Scheduled Procedure Step Start Date: current server-local date
- Scheduled Procedure Step Start Time: `09:00:00`
- Modality: default `US`
- Scheduled Station AE Title: default `AE_Vscan_Air`

**The generated birth date is synthetic and must never be treated as a real patient demographic.** It is deterministic so repeated worklist entries for the same Patient ID receive the same value. Patient Sex defaults to `O` as a POC placeholder, not as a statement about the patient. Existing SQLite databases are migrated automatically when the application starts.

## Performed Studies

Open **Performed Studies** from the navigation or visit `/badge2study/performed-studies`.

Studies are grouped by Accession Number and show Patient Name, Accession Number, Study Date, Study Time, image count, and a thumbnail for each received instance. Thumbnails are PNG previews generated from the stored DICOM files; the original instances are not modified. The preview currently displays the first frame of multi-frame objects. Pixel rendering is a convenience preview, not a diagnostic-quality viewer. Decoding depends on the transfer syntax and installed pydicom pixel-data handlers; some compressed transfer syntaxes may need an additional decoder plugin.

## Worklist Management

Open **Worklist Management** from the navigation or visit `/badge2study/worklist-management`.

The page lists scheduled worklist entries and allows a user to delete an entry after confirmation. Deleting a worklist entry removes its SQLite row only; it does **not** delete already received DICOM files or their AI analysis record.

## Optional AI-assisted ultrasound image review

AI analysis is disabled by default. When enabled, the application:

1. Records each successfully stored C-STORE instance against its Accession Number.
2. Resets a per-study inactivity timer whenever another instance arrives.
3. Marks the study stable after the configured quiet period (default: 30 seconds).
4. Converts each received DICOM instance to a PNG image for model input.
5. Sends the study images together with one structured research/educational prompt in a single OpenAI Responses API request.
6. Saves the returned report, model name, prompt version, image count, status, and timestamps in SQLite.
7. Displays the analysis status and report below the image gallery in Performed Studies.

Possible analysis states are `receiving`, `stable`, `pending_analysis`, `processing`, `completed`, and `failed`. If automatic analysis is disabled, a study becomes `stable` and the UI does not start an analysis request. If analysis is enabled, the application attempts to resume interrupted work after a restart. Failed analyses can be retried from the Performed Studies page.

### API key: keep it outside Git

The API key is read from a separate local file. It is never configured as a literal value in the repository. On a Linux server, create the file as follows:

```bash
sudo install -d -m 700 /etc/rsna-badge2study
sudo sh -c 'umask 077; printf "%s" "YOUR_OPENAI_API_KEY" > /etc/rsna-badge2study/openai_api_key'
sudo chmod 600 /etc/rsna-badge2study/openai_api_key
```

The file must be readable by the operating-system account running the application. If the service runs as a non-root user, set the file owner and group accordingly. Do not paste the key into README, `.env.example`, source code, shell history, or a Git-tracked file.

Enable the feature in the local `.env` file:

```dotenv
RSNA_BADGE2STUDY_STUDY_STABLE_SECONDS=30
RSNA_BADGE2STUDY_AI_ENABLED=true
RSNA_BADGE2STUDY_AI_PROVIDER=openai
RSNA_BADGE2STUDY_AI_MODEL=gpt-5.6-sol
RSNA_BADGE2STUDY_AI_API_KEY_FILE=/etc/rsna-badge2study/openai_api_key
RSNA_BADGE2STUDY_AI_MAX_IMAGES=100
RSNA_BADGE2STUDY_AI_MAX_IMAGE_DIMENSION=1600
RSNA_BADGE2STUDY_AI_REQUEST_TIMEOUT_SECONDS=300
```

All settings use the `RSNA_BADGE2STUDY_` environment prefix. The default model is configurable; verify model availability and account access for the API project before enabling automatic analysis.

### AI configuration reference

| Setting | Default | Description |
|---|---:|---|
| `STUDY_STABLE_SECONDS` | `30` | Quiet period after the last C-STORE before the study is marked stable |
| `AI_ENABLED` | `false` | Enables automatic analysis after a study becomes stable |
| `AI_PROVIDER` | `openai` | Currently supported provider |
| `AI_MODEL` | `gpt-5.6-sol` | Responses API model name |
| `AI_API_KEY_FILE` | `/etc/rsna-badge2study/openai_api_key` | Path to the local key file |
| `AI_MAX_IMAGES` | `100` | Maximum DICOM instances accepted for one analysis |
| `AI_MAX_IMAGE_DIMENSION` | `1600` | Maximum width or height of each converted PNG |
| `AI_REQUEST_TIMEOUT_SECONDS` | `300` | HTTP timeout for the Responses API request |

The current image preparation uses the first frame of a multi-frame DICOM object. Images are normalized to PNG; this is not a full diagnostic DICOM rendering pipeline. Very large studies may exceed practical request-size or processing limits even when they are below the configured instance-count limit.

**Privacy and data handling:** enabling the feature sends image pixel data to the configured external AI provider. DICOM metadata is not deliberately added as separate text fields, but image pixels may contain burned-in identifiers or other sensitive information. Use only data approved for this purpose, and review your organization's privacy, consent, retention, and regulatory requirements before enabling external processing.

The generated output is an AI-assisted research/educational interpretation, not a diagnosis, and must be reviewed by a qualified professional.

## Configuration reference

The complete list of supported settings and their current defaults is in `.env.example`. Common settings include:

```dotenv
RSNA_BADGE2STUDY_APP_BASE_PATH=/badge2study
RSNA_BADGE2STUDY_DATABASE=data/rsna_badge2study.sqlite3
RSNA_BADGE2STUDY_DICOM_STORAGE_DIRECTORY=data/dicom
RSNA_BADGE2STUDY_MODALITY=US
RSNA_BADGE2STUDY_STUDY_DESCRIPTION=Ultrasound
RSNA_BADGE2STUDY_PATIENT_SEX=O
RSNA_BADGE2STUDY_MWL_HOST=0.0.0.0
RSNA_BADGE2STUDY_MWL_PORT=11112
RSNA_BADGE2STUDY_MWL_AE_TITLE=BADGE2STUDY
RSNA_BADGE2STUDY_SCHEDULED_STATION_AE_TITLE=AE_Vscan_Air
```

## Data storage and backups

By default:

- SQLite database: `data/rsna_badge2study.sqlite3`
- Received DICOM instances: `data/dicom/`

Both are local application data and the `data/` directory is excluded from Git. Back up the SQLite database and DICOM directory together if you need to preserve the relationship between worklist items, received studies, and analysis reports. The API key file is stored separately and is not part of the application data backup.

## API endpoints

The main application endpoints are:

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/badge2study/api/scan` | Parse badge payload and create a worklist item |
| `GET` | `/badge2study/api/worklist` | List scheduled worklist items |
| `DELETE` | `/badge2study/api/worklist/{item_id}` | Delete a scheduled worklist row |
| `GET` | `/badge2study/api/performed-studies` | List received studies and analysis state |
| `GET` | `/badge2study/api/performed-studies/{accession}/instances/{uid}/preview` | Return a PNG preview |
| `POST` | `/badge2study/api/performed-studies/{accession}/analyze` | Start/retry analysis when AI is enabled |
| `GET` | `/badge2study/health` | Health check |

All paths are relative to the configured `APP_BASE_PATH`.

## Tests and lint

Run the test suite:

```bash
pytest
```

Run Ruff:

```bash
ruff check .
```

## Project layout

```text
src/rsna_badge2study/
    ai_analysis.py      Study inactivity detection and optional OpenAI image review
    config.py           Runtime configuration from environment and .env
    database.py         SQLite schema, migrations, worklist and analysis persistence
    main.py             FastAPI routes, performed studies and application lifecycle
    mwl_server.py       Combined DICOM MWL C-FIND and Storage C-STORE SCP
    qr_parser.py        Badge QR payload parser
    templates/
        index.html              RSNA Badge QR Code Scanner
        performed_studies.html  Performed Studies gallery and AI report
        worklist_management.html Worklist Management
tests/
pyproject.toml
.env.example
```

## Current limitations

- MWL matching is intentionally limited to Patient ID, Accession Number, Modality, and Scheduled Procedure Step Start Date; review the target modality's DICOM Conformance Statement for additional matching/return-key requirements.
- The browser scanner depends on `BarcodeDetector` support.
- Image previews and AI image preparation use the first frame of multi-frame DICOM objects.
- Pixel conversion is a lightweight preview pipeline, not a diagnostic viewer or full VOI LUT / modality LUT implementation.
- The AI feature currently supports the OpenAI Responses API provider only.
- Study stability is inferred from a configurable period without incoming C-STORE instances; it is not an explicit modality end-of-exam signal.
- The application does not currently provide user authentication or role-based access control. Deploy only behind an appropriately secured network/reverse proxy; do not expose it publicly as-is.
