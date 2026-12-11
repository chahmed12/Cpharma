import base64
import hashlib
import json
import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response

from apps.consultations.models import Consultation
from apps.core.audit import log_action
from apps.core.models import AuditLog
from apps.core.permissions import IsVerified
from apps.core.services.document_service import detect_mime_from_bytes
from .models import Prescription
from .serializers import PrescriptionSerializer

logger = logging.getLogger(__name__)

MAX_PDF_SIZE = 10 * 1024 * 1024  # 10 Mo


def verify_rsa_signature(public_key_b64: str, signature_b64: str, data: dict) -> bool:
    """
    Vérifie la signature RSA-PSS avec la clé publique du médecin.
    Algorithme aligné Web Crypto API : RSA-PSS / SHA-256 / saltLength=32.
    """
    try:
        if public_key_b64.startswith("-----BEGIN"):
            lines = public_key_b64.strip().split("\n")
            pub_bytes = base64.b64decode("".join(lines[1:-1]))
        else:
            pub_bytes = base64.b64decode(public_key_b64)
        public_key: RSAPublicKey = serialization.load_der_public_key(pub_bytes)

        sig_bytes = base64.b64decode(signature_b64)
        msg_bytes = json.dumps(
            data, separators=(",", ":"), sort_keys=True, ensure_ascii=False
        ).encode("utf-8")

        public_key.verify(
            sig_bytes,
            msg_bytes,
            padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32),
            hashes.SHA256(),
        )
        return True
    except InvalidSignature:
        logger.warning("Signature RSA-PSS invalide pour l'ordonnance.")
        return False
    except Exception as exc:
        logger.error("Erreur technique lors de la vérification PKI : %s", exc)
        raise


def _parse_ordonnance_payload(raw_ordonnance) -> tuple[dict | None, Response | None]:
    if not raw_ordonnance:
        return None, Response(
            {"detail": "ordonnance_data requis."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if isinstance(raw_ordonnance, dict):
        return raw_ordonnance, None
    try:
        parsed = json.loads(raw_ordonnance)
    except (json.JSONDecodeError, TypeError):
        return None, Response({"detail": "JSON invalide."}, status=status.HTTP_400_BAD_REQUEST)
    if not isinstance(parsed, dict):
        return None, Response(
            {"detail": "ordonnance_data doit être un objet JSON."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return parsed, None


def _validate_pdf_and_hash(pdf_file, client_hash: str) -> Response | None:
    if pdf_file.size == 0:
        return Response({"detail": "Fichier PDF vide."}, status=status.HTTP_400_BAD_REQUEST)
    if pdf_file.size > MAX_PDF_SIZE:
        return Response(
            {"detail": "Fichier trop grand (max 10 Mo)."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    mime = detect_mime_from_bytes(pdf_file.read(2048))
    if mime != "application/pdf":
        return Response({"detail": "Fichier PDF invalide."}, status=status.HTTP_400_BAD_REQUEST)
    pdf_file.seek(0)
    computed_hash = hashlib.sha256(pdf_file.read()).hexdigest()
    pdf_file.seek(0)
    if computed_hash != client_hash:
        return Response(
            {"detail": "Hash PDF incohérent. Le document a peut-être été altéré."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return None


class PrescriptionViewSet(viewsets.ModelViewSet):
    serializer_class = PrescriptionSerializer
    permission_classes = [permissions.IsAuthenticated, IsVerified]
    parser_classes = [MultiPartParser, JSONParser]

    def get_queryset(self):
        user = self.request.user
        if user.role == "ADMIN":
            return Prescription.objects.all().select_related(
                "consultation", "consultation__patient", "consultation__medecin"
            )
        if user.role == "PHARMACIEN":
            return Prescription.objects.filter(
                consultation__pharmacien=user
            ).select_related(
                "consultation", "consultation__patient", "consultation__medecin"
            )
        return Prescription.objects.filter(medecin=user).select_related(
            "consultation", "consultation__patient"
        )

    def create(self, request):
        """Reçoit l'ordonnance, vérifie la signature PKI et enregistre le snapshot de clé."""
        if request.user.role != "MEDECIN":
            return Response(
                {"detail": "Seul un médecin peut créer une ordonnance."},
                status=status.HTTP_403_FORBIDDEN,
            )

        ordonnance_data, err_resp = _parse_ordonnance_payload(request.data.get("ordonnance_data"))
        if err_resp:
            return err_resp

        signature = (request.data.get("signature") or "").strip()
        client_hash = (request.data.get("sha256_hash") or "").strip()
        if not signature or not client_hash:
            return Response(
                {"detail": "signature et sha256_hash sont obligatoires."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        pdf_file = request.FILES.get("pdf")
        if pdf_file:
            pdf_err = _validate_pdf_and_hash(pdf_file, client_hash)
            if pdf_err:
                return pdf_err

        medecin = request.user
        if not hasattr(medecin, "doctorprofile") or not medecin.doctorprofile:
            return Response(
                {"detail": "Profil médecin introuvable."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        public_key_b64 = medecin.doctorprofile.public_key
        if not public_key_b64:
            return Response(
                {"detail": "Clé publique PKI absente. Veuillez vous reconnecter pour générer vos clés."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            is_valid = verify_rsa_signature(public_key_b64, signature, ordonnance_data)
        except Exception:
            return Response(
                {"detail": "Signature RSA-PSS mal formée ou clé invalide."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not is_valid:
            return Response(
                {"detail": "Signature RSA-PSS invalide. Ordonnance rejetée pour non-conformité."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        consultation_id = ordonnance_data.get("consultation_id")
        if not consultation_id:
            return Response(
                {"detail": "consultation_id manquant dans ordonnance_data."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            consultation = Consultation.objects.get(id=consultation_id)
        except Consultation.DoesNotExist:
            return Response(
                {"detail": "Consultation non trouvée."}, status=status.HTTP_404_NOT_FOUND
            )

        if consultation.medecin_id != medecin.id:
            return Response(
                {"detail": "Vous n'êtes pas autorisé à prescrire pour cette consultation."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if consultation.status not in [Consultation.Status.ACTIVE, Consultation.Status.COMPLETED]:
            return Response(
                {"detail": "La consultation n'est pas dans un état valide pour créer une ordonnance."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if Prescription.objects.filter(consultation=consultation).exists():
            return Response(
                {"detail": "Une ordonnance existe déjà pour cette consultation."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        prescription = Prescription.objects.create(
            consultation_id=consultation_id,
            medecin=medecin,
            ordonnance_data=ordonnance_data,
            signature=signature,
            sha256_hash=client_hash,
            signer_public_key=public_key_b64,
            is_valid=is_valid,
            pdf=pdf_file,
        )

        log_action(
            medecin,
            AuditLog.Action.PRESCRIPTION_CREATED,
            f"Ordonnance #{prescription.id} pour consultation #{consultation_id}",
            request=request,
        )

        channel_layer = get_channel_layer()
        async_to_sync(channel_layer.group_send)(
            f"pharmacien_{prescription.consultation.pharmacien_id}",
            {"type": "prescription_ready", "hash": client_hash},
        )

        return Response(
            PrescriptionSerializer(prescription).data, status=status.HTTP_201_CREATED
        )

    @action(
        detail=False,
        methods=["get"],
        url_path=r"verify/(?P<hash>[^/.]+)",
        permission_classes=[permissions.IsAuthenticated, IsVerified],
    )
    def verify(self, request, hash=None):
        """Endpoint sécurisé : retourne ordonnance + clé publique immuable de signature."""
        try:
            p = Prescription.objects.select_related(
                "medecin__doctorprofile", "consultation"
            ).get(sha256_hash=hash)
        except Prescription.DoesNotExist:
            return Response(
                {"detail": "Ordonnance introuvable"}, status=status.HTTP_404_NOT_FOUND
            )

        user = request.user
        is_actor = user.id in (p.medecin_id, p.consultation.pharmacien_id)
        if not (user.is_superuser or user.role == "ADMIN" or is_actor):
            return Response(
                {"detail": "Accès non autorisé à cette ordonnance."},
                status=status.HTTP_403_FORBIDDEN,
            )

        log_action(
            user,
            AuditLog.Action.PRESCRIPTION_VERIFIED,
            f"Vérification ordonnance #{p.id}",
            request=request,
        )

        return Response(
            {
                "ordonnance_data": p.ordonnance_data,
                "signature": p.signature,
                "sha256_hash": p.sha256_hash,
                "is_valid": p.is_valid,
                "medecin_public_key": p.signer_public_key or p.medecin.doctorprofile.public_key,
            }
        )
