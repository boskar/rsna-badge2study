"""Parser for RSNA badge QR payloads."""
from dataclasses import dataclass

@dataclass(frozen=True, slots=True)
class BadgePatient:
    """Patient identity extracted from a badge QR code."""
    patient_id: str
    patient_name: str

def parse_badge_qr(payload: str) -> BadgePatient:
    """Parse PatientID$Issuer$FirstName$LastName$Context badge payloads."""
    fields = [field.strip() for field in payload.split("$")]
    if len(fields) != 5:
        raise ValueError("Kod QR musi zawierać dokładnie 5 pól oddzielonych znakiem '$'.")
    patient_id, _issuer, first_name, last_name, _context = fields
    if not patient_id:
        raise ValueError("Kod QR nie zawiera PatientID.")
    if not first_name or not last_name:
        raise ValueError("Kod QR musi zawierać imię i nazwisko pacjenta.")
    # DICOM PN order: Family Name^Given Name^Middle Name^Prefix^Suffix.
    return BadgePatient(patient_id=patient_id, patient_name=f"{last_name}^{first_name}")
