"""
apps/core/views.py
==================
Vue protégée pour l'accès aux fichiers médias sensibles (ordonnances PDF,
documents KYC CIN/CNOM/autorisation/patente) via X-Accel-Redirect Nginx.
"""

import mimetypes
from pathlib import Path, PurePosixPath

from django.conf import settings
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse
from rest_framework import permissions
from rest_framework.views import APIView

from apps.accounts.models import DoctorProfile, PharmacistProfile
from apps.core.permissions import IsVerified
from apps.prescriptions.models import Prescription


def _normalize_media_path(raw_path: str) -> str | None:
    """Normalise et rejette toute tentative de path traversal."""
    if not raw_path:
        return None
    posix = PurePosixPath(raw_path.lstrip("/"))
    if ".." in posix.parts or any(part.startswith("/") for part in posix.parts):
        return None
    clean = str(posix)
    return None if clean in ("", ".") else clean


def _is_authorized_for_media(user, clean_path: str) -> bool:
    """Vérifie le droit d'accès RBAC/IDOR à la ressource média demandée."""
    if user.is_superuser or getattr(user, "role", None) == "ADMIN":
        return True

    if clean_path.startswith("prescriptions/"):
        return Prescription.objects.filter(
            pdf=clean_path,
        ).filter(
            Q(medecin=user) | Q(consultation__pharmacien=user)
        ).exists()

    if clean_path.startswith("doctors/documents/"):
        return DoctorProfile.objects.filter(
            user=user,
        ).filter(
            Q(document_cin=clean_path) | Q(document_cnom=clean_path)
        ).exists()

    if clean_path.startswith("pharmacies/documents/"):
        return PharmacistProfile.objects.filter(
            user=user,
        ).filter(
            Q(document_cin=clean_path)
            | Q(document_autorisation=clean_path)
            | Q(document_patente=clean_path)
        ).exists()

    if clean_path.startswith(("doctors/photos/", "pharmacies/photos/")):
        return True

    return False


class MediaProtectedView(APIView):
    """
    Protège /media/<path> derrière JWT + IsVerified + RBAC/IDOR.
    En production derrière Nginx, délègue l'envoi via X-Accel-Redirect.
    """

    permission_classes = [permissions.IsAuthenticated, IsVerified]

    def get(self, request, path: str = ""):
        clean_path = _normalize_media_path(path)
        if not clean_path:
            return HttpResponse(status=403)

        if not _is_authorized_for_media(request.user, clean_path):
            return HttpResponse(status=403)

        media_root = Path(settings.MEDIA_ROOT).resolve()
        full_path = (media_root / clean_path).resolve()
        if not str(full_path).startswith(str(media_root)):
            return HttpResponse(status=403)

        if not full_path.is_file():
            raise Http404("Fichier introuvable.")

        content_type, _ = mimetypes.guess_type(str(full_path))
        content_type = content_type or "application/octet-stream"

        if getattr(settings, "USE_X_ACCEL_REDIRECT", False):
            response = HttpResponse(status=200, content_type=content_type)
            response["X-Accel-Redirect"] = f"/protected-media/{clean_path}"
            return response

        return FileResponse(open(full_path, "rb"), content_type=content_type)
