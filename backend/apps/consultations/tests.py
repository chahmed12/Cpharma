from rest_framework.test import APITestCase
from rest_framework import status
from django.contrib.auth import get_user_model
from apps.accounts.models import DoctorProfile, PharmacistProfile
from apps.consultations.models import Consultation
from apps.prescriptions.models import Prescription
from apps.payments.models import Payment
from django.test import tag
from apps.patients.models import Patient

User = get_user_model()

class ConsultationTests(APITestCase):
    def setUp(self):
        # Création Médecin en ligne
        self.medecin = User.objects.create_user(
            email="med@test.com", password="Password123!", role="MEDECIN", 
            is_verified=True, is_active=True, username="medtest", nom="Doc", prenom="Test"
        )
        DoctorProfile.objects.create(user=self.medecin, status="ONLINE")
        
        # Création d'un autre médecin occupé
        self.medecin_occupe = User.objects.create_user(
            email="med2@test.com", password="Password123!", role="MEDECIN", 
            is_verified=True, is_active=True, username="medtest2", nom="Doc2", prenom="Test2"
        )
        DoctorProfile.objects.create(user=self.medecin_occupe, status="BUSY")
        
        # Création Pharmacien
        self.pharmacien = User.objects.create_user(
            email="phar@test.com", password="Password123!", role="PHARMACIEN", 
            is_verified=True, is_active=True, username="phartest", nom="Pharma", prenom="Test"
        )
        PharmacistProfile.objects.create(user=self.pharmacien)
        
        # Création Patient
        self.patient = Patient.objects.create(
            nom="Test", prenom="Patient", telephone="12345678", date_naissance="1990-01-01"
        )

    @tag('fonctionnel')
    def test_creation_consultation_par_pharmacien(self):
        """Test fonctionnel : Un pharmacien peut créer une consultation."""
        self.client.force_authenticate(user=self.pharmacien)
        payload = {
            "patient_id": self.patient.id,
            "medecin": self.medecin.id,
            "motif": "Fièvre et toux"
        }
        res = self.client.post("/api/consultations/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Consultation.objects.count(), 1)
        self.assertEqual(Consultation.objects.first().status, "PENDING")

    @tag('securite')
    def test_creation_consultation_bloquee_pour_medecin(self):
        """Test Sécurité : Un médecin ne doit pas pouvoir initier une consultation (RBAC)."""
        self.client.force_authenticate(user=self.medecin)
        payload = {
            "patient_id": self.patient.id,
            "medecin": self.medecin.id,
            "motif": "Test securite"
        }
        res = self.client.post("/api/consultations/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(Consultation.objects.count(), 0)

    @tag('fonctionnel')
    def test_creation_consultation_medecin_occupe(self):
        """Test fonctionnel : Impossible de demander une consultation avec un médecin non ONLINE."""
        self.client.force_authenticate(user=self.pharmacien)
        payload = {
            "patient_id": self.patient.id,
            "medecin": self.medecin_occupe.id,
            "motif": "Test dispo"
        }
        res = self.client.post("/api/consultations/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Ce médecin n'est pas disponible", str(res.data))

    @tag('securite')
    def test_status_update_security(self):
        """Test Sécurité : Changer le statut est restreint aux participants."""
        consultation = Consultation.objects.create(
            pharmacien=self.pharmacien, medecin=self.medecin, patient_id=self.patient.id, motif="Test", status="PENDING"
        )
        
        # Un hacker essaie de changer le statut
        hacker = User.objects.create_user(
            email="hacker@test.com", password="Password123!", role="PHARMACIEN", 
            is_verified=True, username="hacker", nom="Hack", prenom="Test"
        )
        self.client.force_authenticate(user=hacker)
        res = self.client.patch(f"/api/consultations/{consultation.id}/status/", {"status": "ACTIVE"}, format="json")
        
        self.assertIn(res.status_code, [status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND])
        
    @tag('workflow')
    def test_workflow_complet_consultation(self):
        """Test Intégration (Workflow complet) : De la création → ACTIVE → COMPLETED → Prescription → Délivrance."""

        # ── Étape 1 : Pharmacien crée la consultation ────────────────────────
        self.client.force_authenticate(user=self.pharmacien)
        res_create = self.client.post("/api/consultations/", {
            "patient_id": self.patient.id,
            "medecin": self.medecin.id,
            "motif": "Workflow Test Complet"
        }, format="json")
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED, "Étape 1 : Création consultation")
        consultation_id = res_create.data['id']

        # Vérification statut initial
        consultation = Consultation.objects.get(id=consultation_id)
        self.assertEqual(consultation.status, "PENDING")

        # ── Étape 2 : Médecin accepte → ACTIVE ───────────────────────────────
        self.client.force_authenticate(user=self.medecin)
        res_accept = self.client.patch(
            f"/api/consultations/{consultation_id}/status/",
            {"status": "ACTIVE"},
            format="json"
        )
        self.assertEqual(res_accept.status_code, status.HTTP_200_OK, "Étape 2 : Passage à ACTIVE")

        consultation.refresh_from_db()
        self.assertEqual(consultation.status, "ACTIVE")

        # ── Étape 3 : Médecin termine la consultation → COMPLETED ────────────
        res_complete = self.client.patch(
            f"/api/consultations/{consultation_id}/status/",
            {"status": "COMPLETED"},
            format="json"
        )
        self.assertEqual(res_complete.status_code, status.HTTP_200_OK, "Étape 3 : Passage à COMPLETED")

        consultation.refresh_from_db()
        self.assertEqual(consultation.status, "COMPLETED")

        # Le signal doit avoir créé un Payment automatiquement
        self.assertTrue(
            Payment.objects.filter(consultation=consultation).exists(),
            "Étape 3bis : Le signal doit créer un Payment automatique après COMPLETED"
        )
        payment = Payment.objects.get(consultation=consultation)
        self.assertEqual(payment.status, "PENDING")

        # ── Étape 4 : Médecin rédige une ordonnance (via ORM — PKI bypassé en test) ──
        prescription = Prescription.objects.create(
            medecin=self.medecin,
            consultation=consultation,
            ordonnance_data={"medicaments": ["Paracetamol 1000mg", "Ibuprofène 400mg"], "posologie": "3x/j"},
            signature="TEST_SIGNATURE_BYPASS_PKI",
            sha256_hash="test_hash_workflow_complet",
            is_valid=True
        )
        self.assertEqual(prescription.is_dispensed, False, "Étape 4 : Prescription créée, non encore délivrée")

        # ── Étape 5 : Pharmacien confirme le paiement → Prescription délivrée ──
        self.client.force_authenticate(user=self.pharmacien)
        res_confirm = self.client.patch(f"/api/payments/{payment.id}/confirm/", format="json")
        self.assertEqual(res_confirm.status_code, status.HTTP_200_OK, "Étape 5 : Confirmation du paiement")

        payment.refresh_from_db()
        self.assertEqual(payment.status, "PAID", "Étape 5 : Paiement marqué PAID")

        prescription.refresh_from_db()
        self.assertTrue(prescription.is_dispensed, "Étape 5 : Prescription marquée comme délivrée (is_dispensed=True)")


class ConsultationSecurityAndTransitionsTests(APITestCase):
    def setUp(self):
        self.medecin = User.objects.create_user(
            email="med_sec_con@test.com",
            username="med_sec_con@test.com",
            password="StrongPassword2026!",
            role="MEDECIN",
            is_verified=True,
            is_active=True,
            nom="Doc",
            prenom="Con",
        )
        DoctorProfile.objects.create(user=self.medecin, status="ONLINE")

        self.pharmacien = User.objects.create_user(
            email="pharma_sec_con@test.com",
            username="pharma_sec_con@test.com",
            password="StrongPassword2026!",
            role="PHARMACIEN",
            is_verified=True,
            is_active=True,
            nom="Pharma",
            prenom="Con",
        )
        PharmacistProfile.objects.create(user=self.pharmacien)

        self.patient = Patient.objects.create(
            nom="Patient",
            prenom="Con",
            telephone="91223344",
            date_naissance="1995-04-04",
        )

    @tag("securite")
    def test_invalid_patient_or_medecin_returns_400(self):
        """CON-01: IDs inexistants ou malformés retournent 400 Bad Request."""
        self.client.force_authenticate(user=self.pharmacien)
        res_bad_pat = self.client.post(
            "/api/consultations/",
            {"patient_id": 999999, "medecin": self.medecin.id, "motif": "Test"},
            format="json",
        )
        self.assertEqual(res_bad_pat.status_code, status.HTTP_400_BAD_REQUEST)

        res_bad_med = self.client.post(
            "/api/consultations/",
            {"patient_id": self.patient.id, "medecin": 999999, "motif": "Test"},
            format="json",
        )
        self.assertEqual(res_bad_med.status_code, status.HTTP_400_BAD_REQUEST)

    @tag("securite")
    def test_pharmacien_cannot_force_active_or_completed_and_invalid_transitions_rejected(self):
        """CON-02/03: Seul le médecin passe ACTIVE/COMPLETED ; transitions invalides refusées."""
        consultation = Consultation.objects.create(
            pharmacien=self.pharmacien,
            medecin=self.medecin,
            patient=self.patient,
            motif="Guard test",
            status="PENDING",
        )

        # Pharmacien bloqué sur ACTIVE et COMPLETED (403 + état inchangé)
        self.client.force_authenticate(user=self.pharmacien)
        res_act = self.client.patch(
            f"/api/consultations/{consultation.id}/status/",
            {"status": "ACTIVE"},
            format="json",
        )
        self.assertEqual(res_act.status_code, status.HTTP_403_FORBIDDEN)
        consultation.refresh_from_db()
        self.assertEqual(consultation.status, "PENDING")

        # Médecin accepte → ACTIVE puis termine → COMPLETED
        self.client.force_authenticate(user=self.medecin)
        self.assertEqual(
            self.client.patch(
                f"/api/consultations/{consultation.id}/status/",
                {"status": "ACTIVE"},
                format="json",
            ).status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/consultations/{consultation.id}/status/",
                {"status": "COMPLETED"},
                format="json",
            ).status_code,
            status.HTTP_200_OK,
        )

        # Transition invalide COMPLETED -> ACTIVE → 400 + état inchangé
        res_rev = self.client.patch(
            f"/api/consultations/{consultation.id}/status/",
            {"status": "ACTIVE"},
            format="json",
        )
        self.assertEqual(res_rev.status_code, status.HTTP_400_BAD_REQUEST)
        consultation.refresh_from_db()
        self.assertEqual(consultation.status, "COMPLETED")

    @tag("securite")
    def test_queue_endpoint_restricted_to_medecin(self):
        """CON-04: /api/consultations/queue/ est réservé au rôle MEDECIN."""
        self.client.force_authenticate(user=self.pharmacien)
        res_pharma = self.client.get("/api/consultations/queue/")
        self.assertEqual(res_pharma.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.medecin)
        res_med = self.client.get("/api/consultations/queue/")
        self.assertEqual(res_med.status_code, status.HTTP_200_OK)
