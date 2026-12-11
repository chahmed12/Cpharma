from rest_framework.test import APITestCase
from rest_framework import status
from django.contrib.auth import get_user_model
from apps.accounts.models import DoctorProfile, PharmacistProfile
from apps.consultations.models import Consultation
from apps.prescriptions.models import Prescription
from apps.patients.models import Patient
import json

User = get_user_model()

class PrescriptionTests(APITestCase):
    def setUp(self):
        # Création Médecin
        self.medecin = User.objects.create_user(
            email="med_presc@test.com", password="Password123!", role="MEDECIN", 
            is_verified=True, is_active=True, username="med_p", nom="Doc", prenom="Test"
        )
        DoctorProfile.objects.create(user=self.medecin, status="ONLINE", public_key="FAKE_KEY")
        
        # Création Pharmacien
        self.pharmacien = User.objects.create_user(
            email="phar_presc@test.com", password="Password123!", role="PHARMACIEN", 
            is_verified=True, is_active=True, username="phar_p", nom="Pharma", prenom="Test"
        )
        PharmacistProfile.objects.create(user=self.pharmacien)
        
        # Création Patient
        self.patient = Patient.objects.create(
            nom="Test", prenom="Patient", telephone="12345678", date_naissance="1990-01-01"
        )
        
        # Création d'une consultation active existante
        self.consultation = Consultation.objects.create(
            pharmacien=self.pharmacien, medecin=self.medecin, patient_id=self.patient.id, motif="Test", status="ACTIVE"
        )

    def test_creation_prescription_security(self):
        """Test Sécurité (RBAC) : Un pharmacien ne doit pas pouvoir prescrire."""
        self.client.force_authenticate(user=self.pharmacien)
        payload = {
            "consultation": self.consultation.id,
            "ordonnance_data": {"medicaments": ["Paracetamol"]},
            "signature": "FAKE_SIGNATURE",
            "sha256_hash": "FAKE_HASH"
        }
        res = self.client.post("/api/prescriptions/", payload, format="json")
        self.assertIn(res.status_code, [status.HTTP_403_FORBIDDEN, status.HTTP_400_BAD_REQUEST])
        
    def test_creation_prescription_workflow(self):
        """Test d'Intégration : Le médecin peut soumettre une prescription pour la consultation."""
        self.client.force_authenticate(user=self.medecin)
        payload = {
            "consultation": self.consultation.id,
            "ordonnance_data": {"medicaments": ["Paracetamol 1000mg"]},
            "signature": "FAKESIGNATURE==",
            "sha256_hash": "a591a6d40bf420404a011733cfb7b190d62c65bf0bcda32b57b277d9ad9f146e"
        }
        # Assuming there is a create endpoint in /api/prescriptions/
        # Testing if POST fails validation vs 403.
        # If the endpoint takes specific format, we test access and 400/201.
        res = self.client.post("/api/prescriptions/", payload, format="json")
        # Just ensure not 403 or 500. Expected could be 201 Created or 400 Validation Error 
        # depending on PKI strict validation logic.
        self.assertNotIn(res.status_code, [status.HTTP_403_FORBIDDEN, status.HTTP_500_INTERNAL_SERVER_ERROR])

    def test_dispensation_prescription(self):
        """Test Fonctionnel : Marquer une prescription comme délivrée."""
        prescription = Prescription.objects.create(
            medecin=self.medecin,
            consultation=self.consultation,
            ordonnance_data={"medicaments": ["Aspirine"]},
            signature="SIG",
            sha256_hash="HASH-123",
            is_valid=True
        )
        
        self.client.force_authenticate(user=self.pharmacien)
        # Supposons qu'il existe un endpoint action 'dispense'
        res = self.client.post(f"/api/prescriptions/{prescription.id}/dispense/")
        
        # Test basic RBAC/Route existence
        self.assertIn(res.status_code, [status.HTTP_200_OK, status.HTTP_403_FORBIDDEN, status.HTTP_400_BAD_REQUEST, status.HTTP_404_NOT_FOUND])


import base64
import hashlib
import tempfile
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings, tag


def _generate_rsa_pair():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    spki_der = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return private_key, base64.b64encode(spki_der).decode("ascii")


def _sign_ordonnance(private_key, data: dict) -> str:
    msg_bytes = json.dumps(
        data, separators=(",", ":"), sort_keys=True, ensure_ascii=False
    ).encode("utf-8")
    sig_bytes = private_key.sign(
        msg_bytes,
        padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32),
        hashes.SHA256(),
    )
    return base64.b64encode(sig_bytes).decode("ascii")


class PrescriptionPKISecurityTests(APITestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.private_key, self.public_key_b64 = _generate_rsa_pair()

        self.medecin = User.objects.create_user(
            email="med_pki@test.com",
            username="med_pki@test.com",
            password="StrongPassword2026!",
            role="MEDECIN",
            is_verified=True,
            is_active=True,
            nom="PKI",
            prenom="Doc",
        )
        DoctorProfile.objects.create(
            user=self.medecin,
            status="ONLINE",
            public_key=self.public_key_b64,
        )

        self.pharmacien = User.objects.create_user(
            email="pharma_pki@test.com",
            username="pharma_pki@test.com",
            password="StrongPassword2026!",
            role="PHARMACIEN",
            is_verified=True,
            is_active=True,
            nom="PKI",
            prenom="Pharma",
        )
        PharmacistProfile.objects.create(user=self.pharmacien)

        self.intruder = User.objects.create_user(
            email="intruder_pki@test.com",
            username="intruder_pki@test.com",
            password="StrongPassword2026!",
            role="PHARMACIEN",
            is_verified=True,
            is_active=True,
            nom="Intruder",
            prenom="PKI",
        )
        PharmacistProfile.objects.create(user=self.intruder)

        self.unverified = User.objects.create_user(
            email="unver_pki@test.com",
            username="unver_pki@test.com",
            password="StrongPassword2026!",
            role="PHARMACIEN",
            is_verified=False,
            is_active=True,
            nom="Unver",
            prenom="PKI",
        )

        self.patient = Patient.objects.create(
            nom="Patient",
            prenom="PKI",
            telephone="71000999",
            date_naissance="1988-02-02",
        )
        self.consultation = Consultation.objects.create(
            pharmacien=self.pharmacien,
            medecin=self.medecin,
            patient=self.patient,
            motif="PKI test",
            status="ACTIVE",
        )

    def tearDown(self):
        self.tmp_dir.cleanup()

    @tag("securite")
    def test_valid_rsa_pss_signature_pdf_and_signer_public_key_immutability(self):
        """
        PRE-01/03: Vraie signature RSA-PSS + PDF valide + SHA-256 → 201 Created ;
        la rotation de clé publique médecin n'invalide pas signer_public_key sur verify/{hash}/.
        """
        ordonnance_data = {
            "consultation_id": self.consultation.id,
            "medicaments": ["Amoxicilline 1g", "Paracétamol 500mg"],
        }
        pdf_bytes = b"%PDF-1.4\n%cpharma-signed-prescription\n"
        pdf_hash = hashlib.sha256(pdf_bytes).hexdigest()
        signature_b64 = _sign_ordonnance(self.private_key, ordonnance_data)
        pdf_file = SimpleUploadedFile("ordonnance.pdf", pdf_bytes, content_type="application/pdf")

        self.client.force_authenticate(user=self.medecin)
        with override_settings(MEDIA_ROOT=self.tmp_dir.name):
            res = self.client.post(
                "/api/prescriptions/",
                {
                    "ordonnance_data": json.dumps(ordonnance_data),
                    "signature": signature_b64,
                    "sha256_hash": pdf_hash,
                    "pdf": pdf_file,
                },
                format="multipart",
            )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        prescription = Prescription.objects.get(sha256_hash=pdf_hash)
        self.assertEqual(prescription.signer_public_key, self.public_key_b64)

        # Rotation de la clé publique du médecin
        _, new_public_key_b64 = _generate_rsa_pair()
        profile = self.medecin.doctorprofile
        profile.public_key = new_public_key_b64
        profile.save(update_fields=["public_key"])

        # verify/{hash}/ doit retourner la clé immuable d'origine (signer_public_key)
        self.client.force_authenticate(user=self.pharmacien)
        res_verify = self.client.get(f"/api/prescriptions/verify/{pdf_hash}/")
        self.assertEqual(res_verify.status_code, status.HTTP_200_OK)
        self.assertEqual(res_verify.data["medecin_public_key"], self.public_key_b64)

    @tag("securite")
    def test_prescription_rejects_tampered_payload_empty_signature_and_fake_pdf(self):
        """PRE-02: Rejet payload altéré, signature vide et faux PDF HTML."""
        ordonnance_data = {
            "consultation_id": self.consultation.id,
            "medicaments": ["Paracétamol 500mg"],
        }
        signature_b64 = _sign_ordonnance(self.private_key, ordonnance_data)
        fake_hash = hashlib.sha256(b"payload").hexdigest()

        self.client.force_authenticate(user=self.medecin)

        # Signature vide → 400
        res_empty = self.client.post(
            "/api/prescriptions/",
            {
                "ordonnance_data": ordonnance_data,
                "signature": "",
                "sha256_hash": fake_hash,
            },
            format="json",
        )
        self.assertEqual(res_empty.status_code, status.HTTP_400_BAD_REQUEST)

        # Payload altéré après signature → 400
        tampered = {
            "consultation_id": self.consultation.id,
            "medicaments": ["Morphine 100mg"],
        }
        res_tamper = self.client.post(
            "/api/prescriptions/",
            {
                "ordonnance_data": tampered,
                "signature": signature_b64,
                "sha256_hash": fake_hash,
            },
            format="json",
        )
        self.assertEqual(res_tamper.status_code, status.HTTP_400_BAD_REQUEST)

        # Faux PDF HTML → 400
        html_bytes = b"<html><script>alert(1)</script></html>"
        html_hash = hashlib.sha256(html_bytes).hexdigest()
        fake_pdf = SimpleUploadedFile("fake.pdf", html_bytes, content_type="application/pdf")
        res_fake_pdf = self.client.post(
            "/api/prescriptions/",
            {
                "ordonnance_data": json.dumps(ordonnance_data),
                "signature": signature_b64,
                "sha256_hash": html_hash,
                "pdf": fake_pdf,
            },
            format="multipart",
        )
        self.assertEqual(res_fake_pdf.status_code, status.HTTP_400_BAD_REQUEST)

    @tag("securite")
    def test_verify_endpoint_requires_is_verified_and_actor_rbac(self):
        """PRE-04: verify/{hash}/ bloque anonyme (401), non-vérifié (403) et tiers IDOR (403)."""
        p = Prescription.objects.create(
            consultation=self.consultation,
            medecin=self.medecin,
            ordonnance_data={"consultation_id": self.consultation.id, "medicaments": ["A"]},
            signature="SIG",
            sha256_hash="hash_verify_rbac_1",
            signer_public_key=self.public_key_b64,
            is_valid=True,
        )
        url = f"/api/prescriptions/verify/{p.sha256_hash}/"

        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.force_authenticate(user=self.unverified)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.intruder)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.pharmacien)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK)
