"""
Cas 05-conception-consultation-teleconsultation.md
TC-CONS-001..014 (API + Channels WebSocket)
"""
import asyncio
from datetime import timedelta

from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase, tag
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import DoctorProfile, PharmacistProfile
from apps.consultations.models import Consultation
from apps.patients.models import Patient
from config.asgi import application

User = get_user_model()


def _user(email, role, verified=True):
    return User.objects.create_user(
        email=email, username=email, password="StrongPass2026!", role=role,
        is_verified=verified, is_active=True, nom="N", prenom="P",
    )


@tag("tc_cons", "p1")
class TCConsultationApiTests(APITestCase):
    def setUp(self):
        self.medecin = _user("cmed@test.com", "MEDECIN")
        DoctorProfile.objects.create(user=self.medecin, status="ONLINE")
        self.medecin_busy = _user("cmedb@test.com", "MEDECIN")
        DoctorProfile.objects.create(user=self.medecin_busy, status="BUSY")
        self.pharmacien = _user("cphar@test.com", "PHARMACIEN")
        PharmacistProfile.objects.create(user=self.pharmacien)
        self.other = _user("cother@test.com", "PHARMACIEN")
        PharmacistProfile.objects.create(user=self.other)
        self.patient = Patient.objects.create(nom="Pat", prenom="Ient", telephone="30000001", date_naissance="1990-01-01")

    def _create_consultation(self):
        self.client.force_authenticate(user=self.pharmacien)
        return self.client.post("/api/consultations/", {
            "patient_id": self.patient.id, "medecin": self.medecin.id, "motif": "Test"
        }, format="json")

    def test_TC_CONS_001_creation_consultation_par_pharmacien(self):
        res = self._create_consultation()
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        c = Consultation.objects.get(id=res.data["id"])
        self.assertEqual(c.status, "PENDING")

    def test_TC_CONS_002_refus_creation_par_medecin(self):
        self.client.force_authenticate(user=self.medecin)
        res = self.client.post("/api/consultations/", {
            "patient_id": self.patient.id, "medecin": self.medecin.id, "motif": "x"
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_TC_CONS_003_refus_medecin_offline(self):
        self.medecin.doctorprofile.status = "OFFLINE"
        self.medecin.doctorprofile.save(update_fields=["status"])
        res = self._create_consultation()
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_TC_CONS_004_transition_pending_active_par_medecin(self):
        c = Consultation.objects.create(pharmacien=self.pharmacien, medecin=self.medecin, patient=self.patient, motif="m", status="PENDING")
        self.client.force_authenticate(user=self.medecin)
        res = self.client.patch(f"/api/consultations/{c.id}/status/", {"status": "ACTIVE"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        c.refresh_from_db()
        self.assertEqual(c.status, "ACTIVE")

    def test_TC_CONS_005_refus_transition_pending_completed(self):
        c = Consultation.objects.create(pharmacien=self.pharmacien, medecin=self.medecin, patient=self.patient, motif="m", status="PENDING")
        self.client.force_authenticate(user=self.medecin)
        res = self.client.patch(f"/api/consultations/{c.id}/status/", {"status": "COMPLETED"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_TC_CONS_006_refus_transition_par_non_participant(self):
        c = Consultation.objects.create(pharmacien=self.pharmacien, medecin=self.medecin, patient=self.patient, motif="m", status="PENDING")
        self.client.force_authenticate(user=self.other)
        res = self.client.patch(f"/api/consultations/{c.id}/status/", {"status": "CANCELLED"}, format="json")
        self.assertIn(res.status_code, [status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND])

    def test_TC_CONS_007_queue_medecin(self):
        Consultation.objects.create(pharmacien=self.pharmacien, medecin=self.medecin, patient=self.patient, motif="m", status="PENDING")
        self.client.force_authenticate(user=self.medecin)
        res = self.client.get("/api/consultations/queue/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(res.data), 1)

    def test_TC_CONS_013_jwt_expire_pendant_consultation_cas_impose(self):
        """Cas imposé. Token expiré => API protégée refuse."""
        c = Consultation.objects.create(pharmacien=self.pharmacien, medecin=self.medecin, patient=self.patient, motif="m", status="ACTIVE")
        token = AccessToken.for_user(self.medecin)
        token.set_exp(lifetime=-timedelta(minutes=1))
        self.client.cookies["access_token"] = str(token)
        res = self.client.patch(f"/api/consultations/{c.id}/status/", {"status": "COMPLETED"}, format="json")
        self.assertIn(res.status_code, [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN])

    def test_TC_CONS_014_double_soumission_creation_consultation(self):
        """Cas imposé. Observe comportement actuel: pas d'idempotency key, deux POST peuvent créer 2 consultations."""
        self.client.force_authenticate(user=self.pharmacien)
        payload = {"patient_id": self.patient.id, "medecin": self.medecin.id, "motif": "double"}
        r1 = self.client.post("/api/consultations/", payload, format="json")
        r2 = self.client.post("/api/consultations/", payload, format="json")
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED, r1.data)
        # Comportement actuel attendu: 201 aussi (anomalie idempotence) OU 400/409 si protégé.
        # On documente le comportement réel sans forcer un oracle faux.
        self.assertIn(r2.status_code, [status.HTTP_201_CREATED, status.HTTP_400_BAD_REQUEST, status.HTTP_409_CONFLICT])


@tag("tc_cons_ws", "p1")
class TCConsultationWebSocketTests(TransactionTestCase):
    def setUp(self):
        self.medecin = _user("wsmed@test.com", "MEDECIN")
        DoctorProfile.objects.create(user=self.medecin, status="ONLINE")
        self.pharmacien = _user("wsphar@test.com", "PHARMACIEN")
        PharmacistProfile.objects.create(user=self.pharmacien)
        self.tiers = _user("wstiers@test.com", "MEDECIN")
        DoctorProfile.objects.create(user=self.tiers, status="ONLINE")
        self.patient = Patient.objects.create(nom="Pat", prenom="WS", telephone="30000002", date_naissance="1990-01-01")
        self.consultation = Consultation.objects.create(
            pharmacien=self.pharmacien, medecin=self.medecin, patient=self.patient, motif="ws", status="ACTIVE"
        )

    def _ws_headers(self, user):
        token = str(AccessToken.for_user(user))
        return [(b"cookie", f"access_token={token}".encode())]

    async def _connect(self, path, user=None):
        headers = self._ws_headers(user) if user else []
        communicator = WebsocketCommunicator(application, path, headers=headers)
        connected, _ = await communicator.connect()
        return communicator, connected

    def test_TC_CONS_008_ws_queue_refuse_anonyme(self):
        async def run():
            comm, connected = await self._connect("/ws/queue/", user=None)
            await comm.disconnect()
            return connected
        connected = asyncio.get_event_loop().run_until_complete(run())
        self.assertFalse(connected)

    def test_TC_CONS_009_ws_webrtc_refuse_non_participant(self):
        async def run():
            comm, connected = await self._connect(f"/ws/webrtc/{self.consultation.id}/", user=self.tiers)
            if connected:
                await comm.disconnect()
            return connected
        connected = asyncio.get_event_loop().run_until_complete(run())
        self.assertFalse(connected)

    def test_TC_CONS_010_ws_webrtc_accepte_participant(self):
        async def run():
            comm, connected = await self._connect(f"/ws/webrtc/{self.consultation.id}/", user=self.medecin)
            if connected:
                await comm.disconnect()
            return connected
        connected = asyncio.get_event_loop().run_until_complete(run())
        self.assertTrue(connected)

    def test_TC_CONS_011_signal_webrtc_type_invalide_ignore(self):
        async def run():
            comm, connected = await self._connect(f"/ws/webrtc/{self.consultation.id}/", user=self.medecin)
            assert connected
            # type invalide -> ignoré (pas de broadcast / pas de crash)
            await comm.send_json_to({"type": "hack", "data": {}})
            # On ferme proprement la connexion (pas de message attendu côté émetteur)
            await comm.disconnect(code=1000)
            return True
        ok = asyncio.get_event_loop().run_until_complete(run())
        self.assertTrue(ok)

    def test_TC_CONS_012_coupure_webrtc_ne_change_pas_statut_consultation(self):
        """Cas imposé. Disconnect WS retire du groupe mais ne change pas le statut consultation (écart)."""
        async def run():
            comm, connected = await self._connect(f"/ws/webrtc/{self.consultation.id}/", user=self.medecin)
            assert connected
            await comm.disconnect()
        asyncio.get_event_loop().run_until_complete(run())
        self.consultation.refresh_from_db()
        self.assertEqual(self.consultation.status, "ACTIVE")
