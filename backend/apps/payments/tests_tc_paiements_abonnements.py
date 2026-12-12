"""
Cas 05-conception-paiements-abonnements.md
TC-PAY-001..013
"""
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import override_settings, tag
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import DoctorProfile, PharmacistProfile
from apps.consultations.models import Consultation
from apps.patients.models import Patient
from apps.payments.models import Payment, Subscription
from apps.prescriptions.models import Prescription

User = get_user_model()


def _user(email, role, verified=True):
    return User.objects.create_user(
        email=email, username=email, password="StrongPass2026!", role=role,
        is_verified=verified, is_active=True, nom="N", prenom="P",
    )


@tag("tc_pay", "p1")
class TCPaiementsAbonnementsTests(APITestCase):
    def setUp(self):
        self.medecin = _user("pay_med@test.com", "MEDECIN")
        DoctorProfile.objects.create(user=self.medecin, status="ONLINE", tarif_consultation=Decimal("50.00"))
        self.pharmacien = _user("pay_phar@test.com", "PHARMACIEN")
        PharmacistProfile.objects.create(user=self.pharmacien)
        self.other_phar = _user("pay_phar2@test.com", "PHARMACIEN")
        PharmacistProfile.objects.create(user=self.other_phar)
        self.patient = Patient.objects.create(nom="P", prenom="A", telephone="50000001", date_naissance="1990-01-01")
        # Créer en PENDING puis passer COMPLETED pour déclencher le signal (created=False)
        self.consultation = Consultation.objects.create(
            pharmacien=self.pharmacien, medecin=self.medecin, patient=self.patient, motif="m", status="PENDING"
        )
        self.consultation.status = "COMPLETED"
        self.consultation.save()

    def _make_payment(self, consultation=None, status_value=Payment.Status.PENDING):
        cons = consultation or self.consultation
        p = Payment.create_for_consultation(cons)
        p.status = status_value
        if status_value == Payment.Status.PAID:
            p.paid_at = timezone.now()
        p.save()
        return p

    def test_TC_PAY_001_creation_paiement_a_completion_consultation(self):
        # Déclenchement: consultation passe à COMPLETED (signal post_save, created=False)
        cons = Consultation.objects.create(
            pharmacien=self.pharmacien, medecin=self.medecin, patient=self.patient, motif="m2", status="PENDING"
        )
        self.assertFalse(Payment.objects.filter(consultation=cons).exists())
        cons.status = "COMPLETED"
        cons.save()
        p = Payment.objects.get(consultation=cons)
        self.assertEqual(p.montant_total, Decimal("50.00"))
        self.assertEqual(p.commission, Decimal("7.50"))
        self.assertEqual(p.honoraires_medecin, Decimal("42.50"))
        self.assertEqual(p.status, Payment.Status.PENDING)

    def test_TC_PAY_002_aucun_doublon_paiement_pour_meme_consultation(self):
        cons = Consultation.objects.create(
            pharmacien=self.pharmacien, medecin=self.medecin, patient=self.patient, motif="m3", status="PENDING"
        )
        cons.status = "COMPLETED"
        cons.save()
        initial = Payment.objects.filter(consultation=cons).count()
        self.assertEqual(initial, 1)
        # resave consultation completed -> ne doit pas créer de doublon
        cons.save()
        self.assertEqual(Payment.objects.filter(consultation=cons).count(), 1)

    def test_TC_PAY_003_lecture_paiement_par_acteur_medecin(self):
        p = Payment.objects.get(consultation=self.consultation)
        self.client.force_authenticate(user=self.medecin)
        res = self.client.get(f"/api/payments/consultation/{self.consultation.id}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data["id"], p.id)

    def test_TC_PAY_004_refus_lecture_paiement_par_tiers(self):
        self.client.force_authenticate(user=self.other_phar)
        res = self.client.get(f"/api/payments/consultation/{self.consultation.id}/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_TC_PAY_005_confirmation_paiement_par_pharmacien_acteur(self):
        p = Payment.objects.get(consultation=self.consultation)
        self.client.force_authenticate(user=self.pharmacien)
        res = self.client.patch(f"/api/payments/{p.id}/confirm/")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        p.refresh_from_db()
        self.assertEqual(p.status, Payment.Status.PAID)
        self.assertIsNotNone(p.paid_at)

    def test_TC_PAY_006_refus_confirmation_par_medecin(self):
        p = Payment.objects.get(consultation=self.consultation)
        self.client.force_authenticate(user=self.medecin)
        res = self.client.patch(f"/api/payments/{p.id}/confirm/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_TC_PAY_007_refus_confirmation_paiement_deja_paye(self):
        p = Payment.objects.get(consultation=self.consultation)
        p.status = Payment.Status.PAID
        p.paid_at = timezone.now()
        p.save()
        self.client.force_authenticate(user=self.pharmacien)
        res = self.client.patch(f"/api/payments/{p.id}/confirm/")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_TC_PAY_008_revenus_medecin_agreges(self):
        p = Payment.objects.get(consultation=self.consultation)
        p.status = Payment.Status.PAID
        p.paid_at = timezone.now()
        p.save()
        self.client.force_authenticate(user=self.medecin)
        res = self.client.get("/api/payments/revenus/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        from decimal import Decimal
        self.assertEqual(Decimal(str(res.data["total_brut"])), Decimal("50.00"))
        self.assertEqual(Decimal(str(res.data["total_net"])), Decimal("42.50"))
        self.assertEqual(res.data["nb_consultations"], 1)

    def test_TC_PAY_009_confirmation_payment_declenche_dispensation_si_prescription(self):
        # Créer prescription liée
        pres = Prescription.objects.create(
            consultation=self.consultation, medecin=self.medecin,
            ordonnance_data={"consultation_id": self.consultation.id, "medicaments": ["X"]},
            signature="SIG", sha256_hash="hash_pay009_" + "0" * 52, is_valid=True,
        )
        p = Payment.objects.get(consultation=self.consultation)
        self.client.force_authenticate(user=self.pharmacien)
        res = self.client.patch(f"/api/payments/{p.id}/confirm/")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        pres.refresh_from_db()
        self.assertTrue(pres.is_dispensed)

    def test_TC_PAY_010_export_csv_role_non_autorise(self):
        admin = _user("pay_admin@test.com", "ADMIN")
        admin.is_superuser = False
        admin.save()
        self.client.force_authenticate(user=admin)
        res = self.client.get("/api/payments/export-csv/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_TC_PAY_011_statut_abonnement_sans_abonnement(self):
        # user sans subscription liée (on supprime si créée par signal)
        user = _user("pay_nosub@test.com", "MEDECIN")
        Subscription.objects.filter(user=user).delete()
        self.client.force_authenticate(user=user)
        res = self.client.get("/api/subscriptions/")
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_TC_PAY_012_simulate_pay_interdit_role_non_professionnel(self):
        """Cas adapté: le système n'a pas de rôle PATIENT; on vérifie qu'un rôle non pro (ADMIN non superuser) est refusé."""
        admin = _user("pay_admin2@test.com", "ADMIN")
        admin.is_superuser = False
        admin.save()
        self.client.force_authenticate(user=admin)
        res = self.client.post("/api/subscriptions/simulate-pay/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_TC_PAY_013_simulate_pay_prolonge_abonnement(self):
        user = _user("pay_sub@test.com", "MEDECIN")
        sub, _ = Subscription.objects.get_or_create(user=user, defaults={"end_date": timezone.now().date()})
        sub.end_date = timezone.now().date() + timedelta(days=1)
        sub.save()
        before = sub.end_date
        self.client.force_authenticate(user=user)
        res = self.client.post("/api/subscriptions/simulate-pay/")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        sub.refresh_from_db()
        self.assertEqual(sub.end_date, before + timedelta(days=30))
        self.assertTrue(sub.is_active())
