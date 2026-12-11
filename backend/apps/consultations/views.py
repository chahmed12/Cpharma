from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.audit import log_action
from apps.core.models import AuditLog
from apps.core.permissions import IsVerified
from apps.patients.models import Patient
from .models import Consultation
from .serializers import ConsultationSerializer

User = get_user_model()

VALID_TRANSITIONS = {
    "PENDING": ["ACTIVE", "CANCELLED"],
    "ACTIVE": ["COMPLETED", "CANCELLED"],
}

_STATUS_AUDIT_ACTION = {
    "ACTIVE": AuditLog.Action.CONSULTATION_ACCEPTED,
    "COMPLETED": AuditLog.Action.CONSULTATION_COMPLETED,
    "CANCELLED": AuditLog.Action.CONSULTATION_CANCELLED,
}


class ConsultationViewSet(viewsets.ModelViewSet):
    serializer_class = ConsultationSerializer
    permission_classes = [IsAuthenticated, IsVerified]

    def get_queryset(self):
        user = self.request.user
        queryset = Consultation.objects.select_related("patient", "medecin", "pharmacien")
        if user.role == "ADMIN":
            qs = queryset.all()
        elif user.role == "MEDECIN":
            qs = queryset.filter(medecin=user)
        else:
            qs = queryset.filter(pharmacien=user)

        status_filter = self.request.query_params.get("status")
        if status_filter:
            statuses = [s.strip() for s in status_filter.split(",")]
            qs = qs.filter(status__in=statuses)
        return qs

    def _validate_patient_id(self, patient_id) -> int:
        if not patient_id:
            raise ValidationError({"patient_id": "Ce champ est obligatoire."})
        try:
            pid = int(patient_id)
        except (TypeError, ValueError):
            raise ValidationError({"patient_id": "Identifiant patient invalide."})
        if not Patient.objects.filter(id=pid).exists():
            raise ValidationError({"patient_id": "Patient introuvable."})
        return pid

    def _validate_medecin(self, medecin_id):
        if not medecin_id:
            raise ValidationError({"medecin": "Ce champ est obligatoire."})
        try:
            mid = int(medecin_id)
            medecin = User.objects.select_related("doctorprofile").get(id=mid, role="MEDECIN")
        except (TypeError, ValueError, User.DoesNotExist):
            raise ValidationError({"medecin": "Médecin introuvable."})
        if not hasattr(medecin, "doctorprofile"):
            raise ValidationError({"medecin": "Profil médecin introuvable."})
        if medecin.doctorprofile.status != "ONLINE":
            raise ValidationError({"medecin": "Ce médecin n'est pas disponible actuellement."})
        return medecin

    def perform_create(self, serializer):
        if self.request.user.role != "PHARMACIEN":
            raise PermissionDenied("Seul un pharmacien peut créer une consultation.")

        pid = self._validate_patient_id(self.request.data.get("patient_id"))
        self._validate_medecin(self.request.data.get("medecin"))

        consultation = serializer.save(pharmacien=self.request.user, patient_id=pid)
        consultation = Consultation.objects.select_related(
            "patient__medical_record", "medecin"
        ).get(pk=consultation.pk)

        log_action(
            self.request.user,
            AuditLog.Action.CONSULTATION_CREATED,
            f"Consultation #{consultation.id}",
            request=self.request,
        )

        channel_layer = get_channel_layer()
        async_to_sync(channel_layer.group_send)(
            f"medecin_{consultation.medecin_id}",
            {
                "type": "new_patient",
                "consultation": ConsultationSerializer(consultation).data,
            },
        )

    @action(detail=True, methods=["patch"], url_path="status")
    def update_status(self, request, pk=None):
        consultation = self.get_object()
        user = request.user
        new_status = request.data.get("status")

        if user.id not in (consultation.medecin_id, consultation.pharmacien_id):
            return Response({"detail": "Non autorisé"}, status=status.HTTP_403_FORBIDDEN)

        if new_status not in dict(Consultation.Status.choices):
            return Response({"detail": "Statut invalide"}, status=status.HTTP_400_BAD_REQUEST)

        if new_status not in VALID_TRANSITIONS.get(consultation.status, []):
            return Response(
                {"detail": "Transition non autorisée"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if new_status in ("ACTIVE", "COMPLETED") and user.id != consultation.medecin_id:
            return Response(
                {"detail": "Seul le médecin assigné peut démarrer ou terminer une consultation."},
                status=status.HTTP_403_FORBIDDEN,
            )

        with transaction.atomic():
            consultation.status = new_status
            consultation.save()

        log_action(
            user,
            _STATUS_AUDIT_ACTION.get(new_status, AuditLog.Action.OTHER),
            f"Consultation #{consultation.id} -> {new_status}",
            request=request,
        )

        if new_status == "ACTIVE":
            channel_layer = get_channel_layer()
            async_to_sync(channel_layer.group_send)(
                f"pharmacien_{consultation.pharmacien_id}",
                {"type": "consultation_accepted", "consultation_id": consultation.id},
            )

        return Response(ConsultationSerializer(consultation).data)

    @action(detail=False, methods=["get"], url_path="queue")
    def queue(self, request):
        """Endpoint réservé aux médecins pour consulter leur file d'attente."""
        if request.user.role != "MEDECIN":
            return Response(
                {"detail": "Seul un médecin peut consulter sa file d'attente."},
                status=status.HTTP_403_FORBIDDEN,
            )
        qs = (
            Consultation.objects.filter(medecin=request.user, status="PENDING")
            .select_related("patient", "patient__medical_record", "pharmacien")
            .order_by("created_at")
        )
        return Response(ConsultationSerializer(qs, many=True).data)
