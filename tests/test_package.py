"""Tests for DICOM MWL configuration and response datasets."""
import sqlite3
from datetime import date
from pydicom.dataset import Dataset
from rsna_badge2study.config import Settings
from rsna_badge2study.database import initialize_database, save_scanned_patient
from rsna_badge2study.mwl_server import build_worklist_response, _matches, _date_matches


def test_mwl_listener_defaults() -> None:
    config = Settings(_env_file=None)
    assert config.mwl_port == 11112
    assert config.mwl_host == "0.0.0.0"
    assert config.mwl_ae_title == "BADGE2STUDY"


def test_mwl_port_validation() -> None:
    assert Settings(_env_file=None, mwl_port=11112).mwl_port == 11112
    try:
        Settings(_env_file=None, mwl_port=70000)
    except ValueError:
        pass
    else:
        raise AssertionError("Expected invalid port to be rejected")


def test_dicom_matching_helpers() -> None:
    assert _matches("206642", "206642")
    assert _matches("206642", "206*")
    assert not _matches("206642", "207*")
    assert _date_matches("20261202", "20261201-20261203")
    assert not _date_matches("20261204", "20261201-20261203")


def test_worklist_response_uses_standard_mwl_attributes(tmp_path) -> None:
    database_path = tmp_path / "test.sqlite3"
    initialize_database(database_path)
    saved = save_scanned_patient("206642", "Bozek^Oskar", database_path)
    with sqlite3.connect(database_path) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute("SELECT * FROM worklist_items WHERE id = ?", (saved["id"],)).fetchone()
    response = build_worklist_response(row)
    assert response.PatientID == "206642"
    assert response.PatientName == "Bozek^Oskar"
    assert response.AccessionNumber == saved["accession_number"]
    assert response.StudyID == saved["study_id"]
    assert response.RequestedProcedureDescription == "Ultrasound"
    step = response.ScheduledProcedureStepSequence[0]
    assert step.Modality == "US"
    assert step.ScheduledProcedureStepStartDate == date.today().strftime("%Y%m%d")
    assert step.ScheduledProcedureStepStartTime == "090000"
