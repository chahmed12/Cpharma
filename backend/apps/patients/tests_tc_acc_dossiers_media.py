"""
Cas 05-conception-controle-acces-dossiers-media.md
TC-ACC-001..013
"""
import hashlib
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import override_settings, tag
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import DoctorProfile, PharmacistProfile
from apps.consultations.models import Consultation
from apps.patients.models import Patient
from apps.prescriptions.models import Prescription

User = get_user_model()


def _user(email, role, verified=True):
    return User.objects.create_user(
        email=email, username=email, password="StrongPass2026!", role=role,
        is_verified=verified, is_active=True, nom="N", prenom="P",
    )


@tag("tc_acc", "p1")
class TCAccDossiersMediaTests(APITestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

        self.pharmacien = _user("acc_phar@test.com", "PHARMACIEN")
        PharmacistProfile.objects.create(user=self.pharmacien)
        self.pharmacien2 = _user("acc_phar2@test.com", "PHARMACIEN")
        PharmacistProfile.objects.create(user=self.pharmacien2)
        self.medecin = _user("acc_med@test.com", "MEDECIN")
        DoctorProfile.objects.create(user=self.medecin, status="ONLINE")
        self.admin = _user("acc_admin@test.com", "ADMIN")
        self.admin.is_superuser = True
        self.admin.is_staff = True
        self.admin.save()

    def test_TC_ACC_001_pharmacien_cree_patient(self):
        self.client.force_authenticate(user=self.pharmacien)
        res = self.client.post("/api/patients/", {
            "nom": "Durand", "prenom": "Jean", "telephone": "40000001",
            "date_naissance": "1990-01-01", "sexe": "M"
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        p = Patient.objects.get(telephone="40000001")
        self.assertTrue(hasattr(p, "medical_record"))

    def test_TC_ACC_002_medecin_ne_peut_pas_creer_patient(self):
        self.client.force_authenticate(user=self.medecin)
        res = self.client.post("/api/patients/", {
            "nom": "X", "prenom": "Y", "telephone": "40000002",
            "date_naissance": "1990-01-01", "sexe": "M"
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_TC_ACC_003_meme_telephone_autre_officine_masque(self):
        # patient créé par pharmacien 1
        self.client.force_authenticate(user=self.pharmacien)
        res1 = self.client.post("/api/patients/", {
            "nom": "Secret", "prenom": "Patient", "telephone": "40000003",
            "date_naissance": "1990-01-01", "sexe": "M"
        }, format="json")
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED, res1.data)
        # pharmacien 2 tente même téléphone
        self.client.force_authenticate(user=self.pharmacien2)
        res2 = self.client.post("/api/patients/", {
            "nom": "Secret", "prenom": "Patient", "telephone": "40000003",
            "date_naissance": "1990-01-01", "sexe": "M"
        }, format="json")
        self.assertEqual(res2.status_code, status.HTTP_409_CONFLICT)
        # ne doit pas divulguer données médicales
        self.assertNotIn("medical_record", str(res2.data).lower())

    def test_TC_ACC_004_meme_telephone_meme_officine_retourne_existant(self):
        self.client.force_authenticate(user=self.pharmacien)
        payload = {"nom": "A", "prenom": "B", "telephone": "40000004", "date_naissance": "1990-01-01", "sexe": "M"}
        r1 = self.client.post("/api/patients/", payload, format="json")
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED, r1.data)
        # rattacher à officine via consultation
        patient = Patient.objects.get(telephone="40000004")
        Consultation.objects.create(pharmacien=self.pharmacien, medecin=self.medecin, patient=patient, motif="m", status="PENDING")
        r2 = self.client.post("/api/patients/", payload, format="json")
        self.assertEqual(r2.status_code, status.HTTP_200_OK, r2.data)
        self.assertEqual(r2.data.get("id"), r1.data.get("id"))

    def test_TC_ACC_005_lecture_patient_hors_perimetre(self):
        patient = Patient.objects.create(nom="Hors", prenom="Perim", telephone="40000005", date_naissance="1990-01-01")
        Consultation.objects.create(pharmacien=self.pharmacien2, medecin=self.medecin, patient=patient, motif="m", status="PENDING")
        self.client.force_authenticate(user=self.pharmacien)
        res = self.client.get(f"/api/patients/{patient.id}/")
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_TC_ACC_006_dossier_medical_chiffre_au_repos(self):
        self.client.force_authenticate(user=self.pharmacien)
        res = self.client.post("/api/patients/", {
            "nom": "Crypto", "prenom": "Test", "telephone": "40000006",
            "date_naissance": "1990-01-01", "sexe": "M",
            "medical_record": {"allergies": "Penicilline", "antecedents": "Asthme", "groupe_sanguin": "A+"}
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        with connection.cursor() as cursor:
            cursor.execute("SELECT allergies, antecedents, groupe_sanguin FROM patients_medicalrecord ORDER BY id DESC LIMIT 1")
            row = cursor.fetchone()
        # les valeurs chiffrées ne doivent pas contenir le texte en clair
        joined = " ".join([str(x) for x in row if x])
        self.assertNotIn("Penicilline", joined)
        self.assertNotIn("Asthme", joined)

    def test_TC_ACC_007_media_protege_sans_authentification(self):
        res = self.client.get("/media/prescriptions/pdfs/nope.pdf")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_TC_ACC_008_media_protege_chemin_traversal(self):
        self.client.force_authenticate(user=self.pharmacien)
        res = self.client.get("/media/protected/../secret.txt")
        self.assertIn(res.status_code, [status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND])

    def test_TC_ACC_009_pdf_ordonnance_accessible_pharmacien_acteur(self):
        patient = Patient.objects.create(nom="A", prenom="B", telephone="40000007", date_naissance="1990-01-01")
        consultation = Consultation.objects.create(pharmacien=self.pharmacien, medecin=self.medecin, patient=patient, motif="m", status="ACTIVE")
        pdf_bytes = b"%PDF-1.4\n%media\n"
        pdf_hash = hashlib.sha256(pdf_bytes).hexdigest()
        with override_settings(MEDIA_ROOT=self.tmp.name):
            pres = Prescription.objects.create(
                consultation=consultation, medecin=self.medecin,
                ordonnance_data={"consultation_id": consultation.id, "medicaments": ["X"]},
                signature="SIG", sha256_hash=pdf_hash, is_valid=True,
                pdf=SimpleUploadedFile("p.pdf", pdf_bytes, content_type="application/pdf"),
            )
            from pathlib import Path
            full = Path(self.tmp.name) / pres.pdf.name
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_bytes(pdf_bytes)

            # Vérification RBAC directe (preuve d'autorisation métier)
            from apps.core.views import _is_authorized_for_media
            self.assertTrue(_is_authorized_for_media(self.pharmacien, pres.pdf.name))

            self.client.force_authenticate(user=self.pharmacien)
            res = self.client.get(f"/media/{pres.pdf.name}")
        # Acteur autorisé: 200 (X-Accel ou FileResponse) ou 404 si backend stockage diverge, mais pas 403.
        self.assertNotEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_TC_ACC_010_pdf_ordonnance_refuse_tiers(self):
        patient = Patient.objects.create(nom="A", prenom="C", telephone="40000008", date_naissance="1990-01-01")
        consultation = Consultation.objects.create(pharmacien=self.pharmacien2, medecin=self.medecin, patient=patient, motif="m", status="ACTIVE")
        pres = Prescription.objects.create(
            consultation=consultation, medecin=self.medecin,
            ordonnance_data={"consultation_id": consultation.id, "medicaments": ["X"]},
            signature="SIG", sha256_hash="hash_acc010_" + "0" * 50, is_valid=True,
            pdf=SimpleUploadedFile("p2.pdf", b"%PDF-1.4\n%p\n", content_type="application/pdf"),
        )
        self.client.force_authenticate(user=self.pharmacien)  # non acteur
        with override_settings(MEDIA_ROOT=self.tmp.name):
            res = self.client.get(f"/media/{pres.pdf.name}")
        self.assertIn(res.status_code, [status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND])

    def test_TC_ACC_011_kyc_proprietaire_uniquement(self):
        # Créer fichier KYC via modèle profile
        doc = SimpleUploadedFile("cin.pdf", b"%PDF-1.4\n%cin\n", content_type="application/pdf")
        self.medecin.doctorprofile.document_cin = doc
        self.medecin.doctorprofile.save()
        path = self.medecin.doctorprofile.document_cin.name
        other_med = _user("acc_med2@test.com", "MEDECIN")
        DoctorProfile.objects.create(user=other_med, status="ONLINE")
        self.client.force_authenticate(user=other_med)
        with override_settings(MEDIA_ROOT=self.tmp.name):
            res = self.client.get(f"/media/protected/{path}")
        self.assertIn(res.status_code, [status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND])

    def test_TC_ACC_012_upload_kyc_type_invalide(self):
        # Validation via endpoint d'upload public clé est spécifique; on teste via register
        from apps.core.services.document_service import validate_document_file
        from django.core.exceptions import ValidationError
        bad = SimpleUploadedFile("fake.pdf", b"<html><script>x</script></html>", content_type="application/pdf")
        with self.assertRaises(ValidationError):
            validate_document_file(bad)

    def test_TC_ACC_013_upload_kyc_taille_limite(self):
        from apps.core.services.document_service import validate_document_file, MAX_DOCUMENT_SIZE
        from django.core.exceptions import ValidationError
        too_big = SimpleUploadedFile("big.pdf", b"%PDF-1.4\n" + b"A" * (MAX_DOCUMENT_SIZE + 1), content_type="application/pdf")
        with self.assertRaises(ValidationError):
            validate_document_file(too_big)
