# RSNA Badge2Study

A Python project built around [pynetdicom](https://pypi.org/project/pynetdicom/) for exposing a DICOM Modality Worklist (MWL) and receiving DICOM images.

> Early scaffold: the DICOM services are not implemented yet.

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

## Run tests

```bash
pytest
```

## Project layout

```text
src/rsna_badge2study/   Application package
tests/                  Automated tests
pyproject.toml          Project metadata and dependencies
```

## Planned components

- DICOM Modality Worklist SCP
- DICOM Storage SCP for receiving images
- Configuration and runtime entry point

The DICOM networking behavior, persistence layer, and deployment configuration will be designed and implemented in subsequent steps.
