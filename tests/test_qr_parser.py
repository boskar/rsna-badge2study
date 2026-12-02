"""Tests for badge QR parsing."""
import pytest
from rsna_badge2study.qr_parser import parse_badge_qr

def test_parse_badge_qr_maps_patient_name_to_dicom_order() -> None:
    patient = parse_badge_qr("206642$RSNA1226$Oskar$Bozek$Slaski Uniwersytet Medyczny w Katowicach")
    assert patient.patient_id == "206642"
    assert patient.patient_name == "Bozek^Oskar"

@pytest.mark.parametrize("payload", ["206642$RSNA1226$Oskar$Bozek", "206642$RSNA1226$Oskar$Bozek$Context$Extra", ""])
def test_rejects_invalid_field_count(payload: str) -> None:
    with pytest.raises(ValueError):
        parse_badge_qr(payload)

def test_rejects_missing_patient_name_parts() -> None:
    with pytest.raises(ValueError):
        parse_badge_qr("206642$RSNA1226$$Bozek$Context")
