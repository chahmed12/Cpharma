from django.db import models
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.core.permissions import IsVerified
from .models import MedicalRecord, Patient
from .serializers import MedicalRecordSerializer, PatientSerializer


class PatientViewSet(viewsets.ModelViewSet):
    serializer_class = PatientSerializer
    permission_classes = [permissions.IsAuthenticated, IsVerified]

    def create(self, request, *args, **kwargs):
        telephone = (request.data.get("telephone") or "").strip()
        if telephone:
            existing_patient = Patient.objects.filter(telephone=telephone).first()
            if existing_patient:
                same_pharmacy = existing_patient.consultations.filter(
                    pharmacien=request.user
                ).exists()
                if same_pharmacy or request.user.role == "ADMIN":
                    serializer = self.get_serializer(existing_patient)
                    return Response(serializer.data, status=status.HTTP_200_OK)
                return Response(
                    {
                        "detail": (
                            "Un patient avec ce numéro de téléphone est déjà enregistré "
                            "dans une autre officine."
                        )
                    },
                    status=status.HTTP_409_CONFLICT,
                )
        return super().create(request, *args, **kwargs)

    def get_permissions(self):
        if self.action in ("create", "update", "partial_update", "destroy"):
            user = getattr(self.request, "user", None)
            if not user or not user.is_authenticated:
                return [permissions.IsAuthenticated()]
            if user.role != "PHARMACIEN":
                raise PermissionDenied("Seul un pharmacien peut modifier les patients.")
            return [permissions.IsAuthenticated(), IsVerified()]
        return super().get_permissions()

    def get_queryset(self):
        user = self.request.user
        if user.role == "ADMIN":
            qs = Patient.objects.all().select_related("medical_record")
        elif user.role == "PHARMACIEN":
            qs = (
                Patient.objects.filter(consultations__pharmacien=user)
                .select_related("medical_record")
                .distinct()
            )
        elif user.role == "MEDECIN":
            qs = (
                Patient.objects.filter(consultations__medecin=user)
                .select_related("medical_record")
                .distinct()
            )
        else:
            qs = Patient.objects.none()

        query = self.request.query_params.get("search", None)
        if query:
            qs = qs.filter(
                models.Q(nom__icontains=query) | models.Q(telephone__icontains=query)
            )
        return qs.order_by("-created_at")

    @action(detail=True, methods=["get"])
    def medical_record(self, request, pk=None):
        patient = self.get_object()
        record, _ = MedicalRecord.objects.get_or_create(patient=patient)
        return Response(MedicalRecordSerializer(record).data)
