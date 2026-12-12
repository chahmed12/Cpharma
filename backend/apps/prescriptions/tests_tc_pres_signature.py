"""
Cas 05-conception-signature-verification-ordonnance.md
TC-PRES-001..015
"""
import base64
import hashlib
import json
import tempfile

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings, tag
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import DoctorProfile, PharmacistProfile
from apps.consultations.models import Consultation
from apps.patients.models import Patient
from apps.prescriptions.models import Prescription

User = get_user_model()


def _rsa_pair():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    spki_der = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return private_key, base64.b64encode(spki_der).decode("ascii")


def _sign(private_key, data: dict) -> str:
    msg = json.dumps(data, separators=(",", ":"), sort_keys=True, ensure_ascii=False).encode("utf-8")
    sig = private_key.sign(msg, padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32), hashes.SHA256())
    return base64.b64encode(sig).decode("ascii")


def _pdf_bytes(label=b"test"):
    return b"%PDF-1.4\n%" + label + b"\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


@tag("tc_pres", "p1")
class TCPresSignatureVerificationTests(APITestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.private_key, self.public_key_b64 = _rsa_pair()

        self.medecin = User.objects.create_user(
            email="tc_pres_med@test.com", username="tc_pres_med@test.com",
            password="StrongPass2026!", role="MEDECIN", is_verified=True, is_active=True, nom="Med", prenom="Doc",
        )
        DoctorProfile.objects.create(user=self.medecin, status="ONLINE", public_key=self.public_key_b64)

        self.pharmacien = User.objects.create_user(
            email="tc_pres_phar@test.com", username="tc_pres_phar@test.com",
            password="StrongPass2026!", role="PHARMACIEN", is_verified=True, is_active=True, nom="Phar", prenom="Macy",
        )
        PharmacistProfile.objects.create(user=self.pharmacien)

        self.other_medecin = User.objects.create_user(
            email="tc_pres_med2@test.com", username="tc_pres_med2@test.com",
            password="StrongPass2026!", role="MEDECIN", is_verified=True, is_active=True, nom="Med2", prenom="Doc2",
        )
        DoctorProfile.objects.create(user=self.other_medecin, status="ONLINE", public_key=self.public_key_b64)

        self.tiers = User.objects.create_user(
            email="tc_pres_tiers@test.com", username="tc_pres_tiers@test.com",
            password="StrongPass2026!", role="PHARMACIEN", is_verified=True, is_active=True, nom="Tiers", prenom="X",
        )
        PharmacistProfile.objects.create(user=self.tiers)

        self.unverified = User.objects.create_user(
            email="tc_pres_unv@test.com", username="tc_pres_unv@test.com",
            password="StrongPass2026!", role="MEDECIN", is_verified=False, is_active=True, nom="Unv", prenom="Doc",
        )
        DoctorProfile.objects.create(user=self.unverified, status="ONLINE", public_key=self.public_key_b64)

        self.patient = Patient.objects.create(nom="P", prenom="T", telephone="20000001", date_naissance="1990-01-01")
        self.consultation = Consultation.objects.create(
            pharmacien=self.pharmacien, medecin=self.medecin, patient=self.patient, motif="Test", status="ACTIVE",
        )

    def _payload(self, consultation=None):
        cons = consultation or self.consultation
        return {"consultation_id": cons.id, "medicaments": ["Paracetamol 500mg"], "posologie": "1cp x3/j"}

    def _post_prescription(self, data=None, signature=None, pdf_bytes=None, sha256_hash=None, consultation=None):
        data = data or self._payload(consultation=consultation)
        pdf_bytes = _pdf_bytes() if pdf_bytes is None else pdf_bytes
        pdf_hash = hashlib.sha256(pdf_bytes).hexdigest() if sha256_hash is None else sha256_hash
        sig = _sign(self.private_key, data) if signature is None else signature
        pdf = SimpleUploadedFile("ordonnance.pdf", pdf_bytes, content_type="application/pdf")
        with override_settings(MEDIA_ROOT=self.tmp.name):
            return self.client.post(
                "/api/prescriptions/",
                {"ordonnance_data": json.dumps(data), "signature": sig, "sha256_hash": pdf_hash, "pdf": pdf},
                format="multipart",
            )

    def test_TC_PRES_001_creation_valide_ordonnance_signee(self):
        self.client.force_authenticate(user=self.medecin)
        res = self._post_prescription()
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        p = Prescription.objects.get(consultation=self.consultation)
        self.assertTrue(p.is_valid)
        self.assertEqual(p.signer_public_key, self.public_key_b64)
        self.assertTrue(p.sha256_hash)

    def test_TC_PRES_002_refus_creation_sans_authentification(self):
        self.client.force_authenticate(user=None)
        res = self._post_prescription()
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_TC_PRES_003_refus_creation_utilisateur_non_verifie(self):
        self.client.force_authenticate(user=self.unverified)
        res = self._post_prescription()
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_TC_PRES_004_refus_creation_par_pharmacien(self):
        self.client.force_authenticate(user=self.pharmacien)
        res = self._post_prescription()
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_TC_PRES_005_refus_creation_consultation_autre_medecin(self):
        self.client.force_authenticate(user=self.other_medecin)
        res = self._post_prescription()
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_TC_PRES_006_refus_creation_si_consultation_pending(self):
        self.consultation.status = "PENDING"
        self.consultation.save(update_fields=["status"])
        self.client.force_authenticate(user=self.medecin)
        res = self._post_prescription()
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_TC_PRES_007_refus_doublon_prescription(self):
        self.client.force_authenticate(user=self.medecin)
        res1 = self._post_prescription()
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED, res1.data)
        res2 = self._post_prescription()
        self.assertEqual(res2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Prescription.objects.filter(consultation=self.consultation).count(), 1)

    def test_TC_PRES_008_refus_sans_signature(self):
        self.client.force_authenticate(user=self.medecin)
        data = self._payload()
        pdf_bytes = _pdf_bytes()
        pdf_hash = hashlib.sha256(pdf_bytes).hexdigest()
        pdf = SimpleUploadedFile("ordonnance.pdf", pdf_bytes, content_type="application/pdf")
        with override_settings(MEDIA_ROOT=self.tmp.name):
            res = self.client.post(
                "/api/prescriptions/",
                {"ordonnance_data": json.dumps(data), "signature": "", "sha256_hash": pdf_hash, "pdf": pdf},
                format="multipart",
            )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_TC_PRES_009_refus_hash_pdf_non_concordant(self):
        self.client.force_authenticate(user=self.medecin)
        res = self._post_prescription(sha256_hash="0" * 64)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_TC_PRES_010_refus_pdf_depasse_10mo(self):
        self.client.force_authenticate(user=self.medecin)
        big_pdf = b"%PDF-1.4\n" + (b"A" * (10 * 1024 * 1024 + 1))
        res = self._post_prescription(pdf_bytes=big_pdf)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_TC_PRES_011_refus_signature_rsa_pss_invalide(self):
        self.client.force_authenticate(user=self.medecin)
        bad_sig = base64.b64encode(b"not-a-real-signature").decode("ascii")
        res = self._post_prescription(signature=bad_sig)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_TC_PRES_012_verification_par_pharmacien_acteur(self):
        self.client.force_authenticate(user=self.medecin)
        res = self._post_prescription()
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        p = Prescription.objects.get(consultation=self.consultation)
        self.client.force_authenticate(user=self.pharmacien)
        v = self.client.get(f"/api/prescriptions/verify/{p.sha256_hash}/")
        self.assertEqual(v.status_code, status.HTTP_200_OK)
        for key in ["ordonnance_data", "signature", "sha256_hash", "is_valid", "medecin_public_key"]:
            self.assertIn(key, v.data)

    def test_TC_PRES_013_refus_verification_par_tiers_non_acteur(self):
        self.client.force_authenticate(user=self.medecin)
        res = self._post_prescription()
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        p = Prescription.objects.get(consultation=self.consultation)
        self.client.force_authenticate(user=self.tiers)
        v = self.client.get(f"/api/prescriptions/verify/{p.sha256_hash}/")
        self.assertEqual(v.status_code, status.HTTP_403_FORBIDDEN)

    def test_TC_PRES_014_double_soumission_creation_ordonnance(self):
        self.client.force_authenticate(user=self.medecin)
        data = self._payload()
        pdf_bytes = _pdf_bytes(b"same")
        pdf_hash = hashlib.sha256(pdf_bytes).hexdigest()
        sig = _sign(self.private_key, data)

        def do_post():
            pdf = SimpleUploadedFile("ordonnance.pdf", pdf_bytes, content_type="application/pdf")
            with override_settings(MEDIA_ROOT=self.tmp.name):
                return self.client.post(
                    "/api/prescriptions/",
                    {"ordonnance_data": json.dumps(data), "signature": sig, "sha256_hash": pdf_hash, "pdf": pdf},
                    format="multipart",
                )

        r1 = do_post()
        r2 = do_post()
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED, r1.data)
        self.assertEqual(r2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Prescription.objects.filter(consultation=self.consultation).count(), 1)

    def test_TC_PRES_015_ordonnance_expiree_exigence_manquante(self):
        """Cas imposé. Attendu: refus/avertissement si expirée. Actuel: pas de champ/contrôle d'expiration."""
        self.client.force_authenticate(user=self.medecin)
        res = self._post_prescription()
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        p = Prescription.objects.get(consultation=self.consultation)
        # Pas de champ d'expiration dans le modèle (constat).
        self.assertFalse(hasattr(p, "expires_at"))
        self.client.force_authenticate(user=self.pharmacien)
        v = self.client.get(f"/api/prescriptions/verify/{p.sha256_hash}/")
        # Comportement actuel: 200 (pas d'expiration gérée) - écart spec/code consigné.
        self.assertEqual(v.status_code, status.HTTP_200_OK)
        self.assertNotIn("expired", str(v.data).lower())
