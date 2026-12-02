"""Tests for DICOM MWL configuration and Storage SCP persistence."""
import sqlite3
from pathlib import Path
from datetime import date, datetime
from types import SimpleNamespace

from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, SecondaryCaptureImageStorage, generate_uid

from rsna_badge2study.config import Settings
from rsna_badge2study.database import initialize_database, save_scanned_patient
from rsna_badge2study.main import _dicom_preview, _read_study_summary\nfrom rsna_badge2study.mwl_server import (
    build_worklist_response,
    _matches,
    _date_matches,
    store_dicom_instance,
    handle_store,
)


def test_mwl_listener_defaults() -> None:
    config = Settings(_env_file=None)
    assert config.mwl_port == 11112
    assert config.mwl_host == "0.0.0.0"
    assert config.mwl_ae_title == "BADGE2STUDY"
    assert config.patient_sex == "O"
    assert config.scheduled_station_ae_title == "AE_Vscan_Air"
    assert config.dicom_storage_directory == Path("data/dicom")


def test_patient_sex_validation() -> None:
    assert Settings(_env_file=None, patient_sex="O").patient_sex == "O"
    assert Settings(_env_file=None, patient_sex="f").patient_sex == "F"
    try:
        Settings(_env_file=None, patient_sex="OTHER")
    except ValueError:
        pass
    else:
        raise AssertionError("Expected invalid DICOM Patient Sex value to be rejected")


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


def _example_dicom() -> tuple[Dataset, FileMetaDataset]:
    instance_uid = generate_uid()
    dataset = Dataset()
    dataset.PatientName = "Bozek^Oskar"
    dataset.PatientID = "206642"
    dataset.AccessionNumber = "RSNA123456"
    dataset.SOPClassUID = SecondaryCaptureImageStorage
    dataset.SOPInstanceUID = instance_uid
    file_meta = FileMetaDataset()
    file_meta.MediaStorageSOPClassUID = SecondaryCaptureImageStorage
    file_meta.MediaStorageSOPInstanceUID = instance_uid
    file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    return dataset, file_meta


def test_storage_instance_is_saved_under_accession_and_instance_uid(tmp_path) -> None:
    dataset, file_meta = _example_dicom()
    saved_path = store_dicom_instance(dataset, file_meta, tmp_path)
    assert saved_path == tmp_path / "RSNA123456" / f"{dataset.SOPInstanceUID}.dcm"
    assert saved_path.is_file()

    from pydicom import dcmread

    stored = dcmread(saved_path)
    assert stored.PatientID == "206642"
    assert stored.AccessionNumber == "RSNA123456"
    assert stored.SOPInstanceUID == dataset.SOPInstanceUID


def test_storage_rejects_missing_or_unsafe_accession_number(tmp_path) -> None:
    dataset, file_meta = _example_dicom()
    dataset.AccessionNumber = "../outside"
    try:
        store_dicom_instance(dataset, file_meta, tmp_path)
    except ValueError:
        pass
    else:
        raise AssertionError("Expected unsafe Accession Number to be rejected")


def test_c_store_handler_returns_success(tmp_path, monkeypatch) -> None:
    dataset, file_meta = _example_dicom()
    monkeypatch.setattr(
        "rsna_badge2study.mwl_server.settings.dicom_storage_directory", tmp_path
    )
    status = handle_store(SimpleNamespace(dataset=dataset, file_meta=file_meta))
    assert status == 0x0000
    assert (tmp_path / "RSNA123456" / f"{dataset.SOPInstanceUID}.dcm").is_file()


def test_worklist_response_includes_vscan_patient_and_request_fields(tmp_path) -> None:
    database_path = tmp_path / "test.sqlite3"
    initialize_database(database_path)
    saved = save_scanned_patient("206642", "Bozek^Oskar", database_path)
    with sqlite3.connect(database_path) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            "SELECT * FROM worklist_items WHERE id = ?", (saved["id"],)
        ).fetchone()
    response = build_worklist_response(row)
    assert response.PatientID == "206642"
    assert response.PatientName == "Bozek^Oskar"
    assert response.PatientBirthDate == saved["patient_birth_date"]
    assert date(1950, 1, 1) <= datetime.strptime(
        response.PatientBirthDate, "%Y%m%d"
    ).date() <= date(2010, 12, 31)
    assert response.PatientSex == "O"
    assert response.AccessionNumber == saved["accession_number"]
    assert response.StudyID == saved["study_id"]
    assert response.StudyInstanceUID == saved["study_instance_uid"]
    assert response.RequestedProcedureID == saved["requested_procedure_id"]
    assert response.RequestedProcedureDescription == "Ultrasound"
    step = response.ScheduledProcedureStepSequence[0]
    assert step.Modality == "US"
    assert step.ScheduledStationAETitle == "AE_Vscan_Air"
    assert step.ScheduledProcedureStepStartDate == date.today().strftime("%Y%m%d")
    assert step.ScheduledProcedureStepStartTime == "090000"
    assert step.ScheduledProcedureStepID == saved["scheduled_procedure_step_id"]
    assert step.ScheduledProcedureStepDescription == "Ultrasound"



def test_performed_study_summary_groups_instances_by_accession(tmp_path) -> None:
    first, first_meta = _example_dicom()
    first.StudyDate = "20261202"
    first.StudyTime = "091500"
    second, second_meta = _example_dicom()
    second.AccessionNumber = first.AccessionNumber
    second.StudyDate = "20261202"
    second.StudyTime = "091500"
    store_dicom_instance(first, first_meta, tmp_path)
    store_dicom_instance(second, second_meta, tmp_path)

    summary = _read_study_summary(tmp_path / "RSNA123456", "RSNA123456")
    assert summary is not None
    assert summary["patient_name"] == "Bozek^Oskar"
    assert summary["accession_number"] == "RSNA123456"
    assert summary["study_date"] == "20261202"
    assert summary["study_time"] == "091500"
    assert summary["image_count"] == 2
    assert len(summary["instances"]) == 2


def test_dicom_preview_returns_png_for_uncompressed_monochrome_image() -> None:
    dataset = Dataset()
    dataset.file_meta = FileMetaDataset()
    dataset.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    dataset.Rows = 2
    dataset.Columns = 2
    dataset.SamplesPerPixel = 1
    dataset.PhotometricInterpretation = "MONOCHROME2"
    dataset.BitsAllocated = 8
    dataset.BitsStored = 8
    dataset.HighBit = 7
    dataset.PixelRepresentation = 0
    dataset.PixelData = bytes([0, 64, 128, 255])

    png = _dicom_preview(dataset)
    assert png.startswith(b"\\x89PNG\\r\\n\\x1a\\n")
