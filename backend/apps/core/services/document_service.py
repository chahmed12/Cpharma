"""
apps/core/services/document_service.py
======================================
Validation stricte des documents KYC (CIN, CNOM, autorisation, patente)
par magic bytes (python-magic), taille maximale et renommage UUID.
"""

import uuid
from django.core.exceptions import ValidationError

try:
    import magic
except (ImportError, OSError):  # libmagic absent sur certains environnements Windows locaux
    magic = None

MAX_DOCUMENT_SIZE = 5 * 1024 * 1024  # 5 Mo

ALLOWED_DOCUMENT_MIMES = {
    "application/pdf": ".pdf",
    "image/jpeg": ".jpg",
    "image/png": ".png",
}


def detect_mime_from_bytes(head: bytes) -> str:
    """
    Détecte le type MIME réel à partir des magic bytes.
    Utilise python-magic (libmagic) si disponible, sinon inspection stricte des signatures binaires.
    """
    if magic is not None:
        return magic.from_buffer(head, mime=True)

    if head.startswith(b"%PDF-"):
        return "application/pdf"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"

    stripped = head.lstrip().lower()
    if stripped.startswith((b"<!doctype html", b"<html", b"<script")):
        return "text/html"
    if stripped.startswith(b"<svg") or (
        stripped.startswith(b"<?xml") and b"<svg" in stripped[:512]
    ):
        return "image/svg+xml"
    return "application/octet-stream"


def validate_document_file(uploaded_file):
    """
    Valide un fichier document KYC :
    - non vide (> 0 octets)
    - taille <= 5 Mo
    - magic bytes dans {application/pdf, image/jpeg, image/png}
    - renommage aléatoire UUID pour prévenir les traversées de chemin / XSS stocké
    """
    if not uploaded_file:
        return uploaded_file

    size = getattr(uploaded_file, "size", 0) or 0
    if size == 0:
        raise ValidationError("Le fichier document est vide.")

    if size > MAX_DOCUMENT_SIZE:
        raise ValidationError("Le document ne doit pas dépasser 5 Mo.")

    pos = uploaded_file.tell() if hasattr(uploaded_file, "tell") else 0
    head = uploaded_file.read(2048)
    if hasattr(uploaded_file, "seek"):
        uploaded_file.seek(pos)

    detected_mime = detect_mime_from_bytes(head)
    if detected_mime not in ALLOWED_DOCUMENT_MIMES:
        raise ValidationError(
            f"Type de fichier non autorisé ({detected_mime}). Formats acceptés : PDF, JPEG, PNG."
        )

    ext = ALLOWED_DOCUMENT_MIMES[detected_mime]
    uploaded_file.name = f"{uuid.uuid4().hex}{ext}"
    return uploaded_file
