"""
core/tests.py
=============
Tests de sécurité pour MediaProtectedView (X-Accel-Redirect, RBAC/IDOR, path traversal)
et AuditLog.
"""

import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import override_settings, tag
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import DoctorProfile, PharmacistProfile
from apps.consultations.models import Consultation
from apps.core.audit import log_action
from apps.core.models import AuditLog
from apps.patients.models import Patient
from apps.prescriptions.models import Prescription

User = get_user_model()


class MediaProtectedViewTests(APITestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.media_root = Path(self.tmp_dir.name)

        self.medecin = User.objects.create_user(
            email="med_media@test.com",
            username="med_media@test.com",
            password="StrongPassword2026!",
            role="MEDECIN",
            nom="Med",
            prenom="Media",
            is_verified=True,
            is_active=True,
        )
        self.doc_profile = DoctorProfile.objects.create(
            user=self.medecin,
            status="ONLINE",
            document_cin="doctors/documents/med_cin.pdf",
        )

        self.pharmacien = User.objects.create_user(
            email="pharma_media@test.com",
            username="pharma_media@test.com",
            password="StrongPassword2026!",
            role="PHARMACIEN",
            nom="Pharma",
            prenom="Media",
            is_verified=True,
            is_active=True,
        )
        PharmacistProfile.objects.create(
            user=self.pharmacien,
            nom_pharmacie="Officine Media",
            document_patente="pharmacies/documents/patente.pdf",
        )

        self.intruder = User.objects.create_user(
            email="intruder_media@test.com",
            username="intruder_media@test.com",
            password="StrongPassword2026!",
            role="PHARMACIEN",
            nom="Intruder",
            prenom="User",
            is_verified=True,
            is_active=True,
        )
        PharmacistProfile.objects.create(user=self.intruder)

        self.unverified = User.objects.create_user(
            email="unverified_media@test.com",
            username="unverified_media@test.com",
            password="StrongPassword2026!",
            role="MEDECIN",
            nom="Unver",
            prenom="Doc",
            is_verified=False,
            is_active=True,
        )

        self.admin = User.objects.create_user(
            email="admin_media@test.com",
            username="admin_media@test.com",
            password="StrongPassword2026!",
            role="ADMIN",
            nom="Admin",
            prenom="Root",
            is_verified=True,
            is_active=True,
        )

        self.patient = Patient.objects.create(
            nom="Med",
            prenom="Patient",
            telephone="21334455",
            date_naissance="1990-01-01",
        )
        self.consultation = Consultation.objects.create(
            pharmacien=self.pharmacien,
            medecin=self.medecin,
            patient=self.patient,
            motif="Media test",
            status="COMPLETED",
        )
        self.prescription_rel_path = "prescriptions/ord_test_1.pdf"
        self.prescription = Prescription.objects.create(
            consultation=self.consultation,
            medecin=self.medecin,
            ordonnance_data={"medicaments": ["Paracetamol"]},
            signature="SIG",
            sha256_hash="hash_media_1",
            is_valid=True,
            pdf=self.prescription_rel_path,
        )

        for rel in (
            self.prescription_rel_path,
            "doctors/documents/med_cin.pdf",
            "pharmacies/documents/patente.pdf",
        ):
            target = self.media_root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"%PDF-1.4\n%cpharma-test\n")

    def tearDown(self):
        self.tmp_dir.cleanup()

    @tag("securite")
    def test_media_prescription_access_matrix(self):
        """SEC-MED-01: TD-1 MediaProtectedView sur ordonnance PDF et documents KYC."""
        url = f"/media/{self.prescription_rel_path}"

        with override_settings(MEDIA_ROOT=str(self.media_root), USE_X_ACCEL_REDIRECT=True):
            # Anonyme → 401
            self.client.force_authenticate(user=None)
            res_anon = self.client.get(url)
            self.assertEqual(res_anon.status_code, status.HTTP_401_UNAUTHORIZED)

            # Non vérifié → 403
            self.client.force_authenticate(user=self.unverified)
            res_unver = self.client.get(url)
            self.assertEqual(res_unver.status_code, status.HTTP_403_FORBIDDEN)

            # Tiers non lié (IDOR) → 403
            self.client.force_authenticate(user=self.intruder)
            res_intruder = self.client.get(url)
            self.assertEqual(res_intruder.status_code, status.HTTP_403_FORBIDDEN)

            # Pharmacien de la consultation → 200 + X-Accel-Redirect
            self.client.force_authenticate(user=self.pharmacien)
            res_pharma = self.client.get(url)
            self.assertEqual(res_pharma.status_code, status.HTTP_200_OK)
            self.assertEqual(
                res_pharma["X-Accel-Redirect"],
                f"/protected-media/{self.prescription_rel_path}",
            )

            # Médecin de la consultation → 200 + X-Accel-Redirect
            self.client.force_authenticate(user=self.medecin)
            res_med = self.client.get(url)
            self.assertEqual(res_med.status_code, status.HTTP_200_OK)
            self.assertEqual(
                res_med["X-Accel-Redirect"],
                f"/protected-media/{self.prescription_rel_path}",
            )

            # Admin → 200 + X-Accel-Redirect
            self.client.force_authenticate(user=self.admin)
            res_admin = self.client.get(url)
            self.assertEqual(res_admin.status_code, status.HTTP_200_OK)

    @tag("securite")
    def test_kyc_document_isolation_and_path_traversal(self):
        """SEC-MED-02: Isolation KYC par propriétaire et rejet du path traversal."""
        kyc_url = "/media/doctors/documents/med_cin.pdf"

        with override_settings(MEDIA_ROOT=str(self.media_root), USE_X_ACCEL_REDIRECT=True):
            # Autre pharmacien ne peut pas lire le CIN du médecin
            self.client.force_authenticate(user=self.pharmacien)
            self.assertEqual(self.client.get(kyc_url).status_code, status.HTTP_403_FORBIDDEN)

            # Le médecin propriétaire y accède via X-Accel-Redirect
            self.client.force_authenticate(user=self.medecin)
            res_owner = self.client.get(kyc_url)
            self.assertEqual(res_owner.status_code, status.HTTP_200_OK)
            self.assertEqual(
                res_owner["X-Accel-Redirect"],
                "/protected-media/doctors/documents/med_cin.pdf",
            )

            # Path traversal rejeté
            res_trav = self.client.get("/media/doctors/documents/../../db.sqlite3")
            self.assertEqual(res_trav.status_code, status.HTTP_403_FORBIDDEN)

    @tag("securite")
    def test_audit_log_records_action_and_ip(self):
        """SEC-LOG-01: AuditLog enregistre l'action et l'adresse IP du client."""
        from django.test import RequestFactory

        req = RequestFactory().post("/api/auth/login/", REMOTE_ADDR="203.0.113.10")
        log_action(
            self.medecin,
            AuditLog.Action.LOGIN,
            "Connexion test audit",
            request=req,
        )
        entry = AuditLog.objects.filter(
            user=self.medecin,
            action=AuditLog.Action.LOGIN,
            details="Connexion test audit",
        ).first()
        self.assertIsNotNone(entry)
        self.assertEqual(entry.ip_address, "203.0.113.10")
