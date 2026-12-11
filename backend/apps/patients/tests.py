"""
patients/tests.py
=================
Tests de sécurité, isolation cross-officines (409 Conflict) et chiffrement FERNET_KEYS.
"""

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import tag
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import DoctorProfile, PharmacistProfile
from apps.consultations.models import Consultation
from apps.patients.models import MedicalRecord, Patient

User = get_user_model()
PATIENTS_URL = "/api/patients/"


class PatientSecurityAndFernetTests(APITestCase):
    def setUp(self):
        self.pharma_a = User.objects.create_user(
            email="pharma_a@test.com",
            username="pharma_a@test.com",
            password="StrongPassword2026!",
            role="PHARMACIEN",
            nom="Pharma",
            prenom="Alpha",
            is_verified=True,
            is_active=True,
        )
        PharmacistProfile.objects.create(user=self.pharma_a, nom_pharmacie="Officine A")

        self.pharma_b = User.objects.create_user(
            email="pharma_b@test.com",
            username="pharma_b@test.com",
            password="StrongPassword2026!",
            role="PHARMACIEN",
            nom="Pharma",
            prenom="Beta",
            is_verified=True,
            is_active=True,
        )
        PharmacistProfile.objects.create(user=self.pharma_b, nom_pharmacie="Officine B")

        self.medecin = User.objects.create_user(
            email="med_pat@test.com",
            username="med_pat@test.com",
            password="StrongPassword2026!",
            role="MEDECIN",
            nom="Doc",
            prenom="Pat",
            is_verified=True,
            is_active=True,
        )
        DoctorProfile.objects.create(user=self.medecin, status="ONLINE")

    @tag("securite")
    def test_anonymous_create_patient_returns_401_not_500(self):
        """PAT-01: Un appel anonyme à POST /api/patients/ doit retourner 401 (jamais 500)."""
        res = self.client.post(
            PATIENTS_URL,
            {
                "nom": "Ben Ali",
                "prenom": "Sami",
                "telephone": "20111222",
                "date_naissance": "1990-05-10",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    @tag("securite")
    def test_medecin_create_patient_forbidden(self):
        """PAT-02: Un médecin ne peut pas créer un patient (403 Forbidden)."""
        self.client.force_authenticate(user=self.medecin)
        res = self.client.post(
            PATIENTS_URL,
            {
                "nom": "Ben Ali",
                "prenom": "Sami",
                "telephone": "20111223",
                "date_naissance": "1990-05-10",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    @tag("securite")
    def test_duplicate_phone_same_vs_cross_pharmacy(self):
        """
        PAT-03/04: Un téléphone déjà enregistré dans une autre officine renvoie 409 Conflict
        sans fuiter le MedicalRecord, alors que la même officine retrouve le patient (200).
        """
        patient = Patient.objects.create(
            nom="Trabelsi",
            prenom="Nadia",
            telephone="99887766",
            date_naissance="1985-03-12",
        )
        MedicalRecord.objects.create(
            patient=patient,
            allergies="Penicilline severe",
            antecedents="Asthme chronique",
            groupe_sanguin="O+",
        )
        Consultation.objects.create(
            pharmacien=self.pharma_a,
            medecin=self.medecin,
            patient=patient,
            motif="Suivi",
            status="COMPLETED",
        )

        # Même officine → 200 OK
        self.client.force_authenticate(user=self.pharma_a)
        res_same = self.client.post(
            PATIENTS_URL,
            {
                "nom": "Trabelsi",
                "prenom": "Nadia",
                "telephone": "99887766",
                "date_naissance": "1985-03-12",
            },
            format="json",
        )
        self.assertEqual(res_same.status_code, status.HTTP_200_OK)
        self.assertEqual(res_same.data["id"], patient.id)

        # Autre officine → 409 Conflict sans aucune donnée médicale
        self.client.force_authenticate(user=self.pharma_b)
        res_other = self.client.post(
            PATIENTS_URL,
            {
                "nom": "Autre",
                "prenom": "Nom",
                "telephone": "99887766",
                "date_naissance": "1992-01-01",
            },
            format="json",
        )
        self.assertEqual(res_other.status_code, status.HTTP_409_CONFLICT)
        self.assertNotIn("medical_record", res_other.data)
        self.assertNotIn("Penicilline", str(res_other.data))

        # Isolation des listes et accès direct IDOR
        res_list_b = self.client.get(PATIENTS_URL)
        self.assertEqual(res_list_b.status_code, status.HTTP_200_OK)
        items = res_list_b.data.get("results", []) if isinstance(res_list_b.data, dict) else res_list_b.data
        ids_b = [item["id"] for item in items]
        self.assertNotIn(patient.id, ids_b)

        res_record_idor = self.client.get(f"{PATIENTS_URL}{patient.id}/medical_record/")
        self.assertEqual(res_record_idor.status_code, status.HTTP_404_NOT_FOUND)

    @tag("securite")
    def test_medical_record_fernet_encrypted_in_raw_db(self):
        """PAT-05: Les champs sensibles de MedicalRecord sont chiffrés par FERNET_KEYS en SQL brut."""
        patient = Patient.objects.create(
            nom="Chiffre",
            prenom="Test",
            telephone="55443322",
            date_naissance="1991-07-19",
        )
        secret_allergy = "AllergieSulfamidesConfidentielle"
        secret_history = "DiabeteType1Confidentiel"
        record = MedicalRecord.objects.create(
            patient=patient,
            allergies=secret_allergy,
            antecedents=secret_history,
            groupe_sanguin="AB-",
        )

        # Lecture ORM → déchiffrée
        record_db = MedicalRecord.objects.get(pk=record.pk)
        self.assertEqual(record_db.allergies, secret_allergy)
        self.assertEqual(record_db.antecedents, secret_history)

        # Lecture SQL brute → chiffrée (jamais en clair)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT allergies, antecedents, groupe_sanguin FROM patients_medicalrecord WHERE id = %s",
                [record.pk],
            )
            raw_allergies, raw_antecedents, raw_blood = cursor.fetchone()

        self.assertNotEqual(raw_allergies, secret_allergy)
        self.assertNotIn(secret_allergy, str(raw_allergies))
        self.assertNotEqual(raw_antecedents, secret_history)
        self.assertNotIn(secret_history, str(raw_antecedents))
        self.assertNotEqual(raw_blood, "AB-")
