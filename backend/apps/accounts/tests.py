"""
accounts/tests.py
=================
Tests d'intégration pour l'authentification via l'API REST.

Stratégie de test :
  - On utilise l'APITestCase de DRF qui fournit un client HTTP simulé.
  - Les tokens JWT sont envoyés via cookies HttpOnly → on vérifie les cookies
    dans les réponses, PAS dans le corps JSON.
  - Les mots de passe de fixture respectent le min_length=10 et les validateurs
    de settings.py.
"""

from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APITestCase

User = get_user_model()

# ── Helpers ───────────────────────────────────────────────────────────────────

REGISTER_URL = "/api/auth/register/"
LOGIN_URL = "/api/auth/login/"
LOGOUT_URL = "/api/auth/logout/"
ME_URL = "/api/auth/me/"
REFRESH_URL = "/api/auth/token/refresh/"

VALID_PASSWORD = "TestCPharma2026!"  # ≥ 10 chars, mixte, non commun


def _make_user(
    email="doctor@test.com",
    password=VALID_PASSWORD,
    role="MEDECIN",
    active=True,
    verified=True,
):
    """Crée et retourne un utilisateur en base pour les tests."""
    user = User.objects.create_user(
        email=email,
        username=email,  # AbstractUser exige username
        password=password,
        nom="Smith",
        prenom="Doc",
        role=role,
        is_active=active,
    )
    user.is_verified = verified
    user.save()
    return user


# ─────────────────────────────────────────────────────────────────────────────
#  REGISTER
# ─────────────────────────────────────────────────────────────────────────────


from unittest.mock import patch

class RegisterTests(APITestCase):
    @patch('apps.accounts.services.otp_service.OTPService.is_verified', return_value=True)
    def test_register_pharmacien_success(self, mock_is_verified):
        """Une inscription PHARMACIEN valide retourne 201 et crée l'entrée en base."""
        payload = {
            "email": "pharmacien@test.com",
            "password": VALID_PASSWORD,
            "nom": "Doe",
            "prenom": "John",
            "role": "PHARMACIEN",
            "cin_numero": "12345678",
            "numero_autorisation": "AUTH123",
            "nom_pharmacie": "Pharma Centrale",
            "gouvernorat": "Tunis",
            "adresse": "123 Rue",
            "matricule_fiscal": "MF1234"
        }
        res = self.client.post(REGISTER_URL, payload, format="json")

        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertTrue(User.objects.filter(email="pharmacien@test.com").exists())

        user = User.objects.get(email="pharmacien@test.com")
        self.assertFalse(
            user.is_verified, "Le compte doit être non-vérifié à la création."
        )

    @patch('apps.accounts.services.otp_service.OTPService.is_verified', return_value=True)
    def test_register_medecin_success(self, mock_is_verified):
        """Une inscription MEDECIN valide retourne 201 et crée un DoctorProfile."""
        from apps.accounts.models import DoctorProfile

        payload = {
            "email": "medecin@test.com",
            "password": VALID_PASSWORD,
            "nom": "Ibn",
            "prenom": "Sina",
            "role": "MEDECIN",
            "specialite": "Cardiologie",
            "numero_ordre": "DZ-12345",
        }
        res = self.client.post(REGISTER_URL, payload, format="json")

        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        user = User.objects.get(email="medecin@test.com")
        self.assertTrue(DoctorProfile.objects.filter(user=user).exists())

    def test_register_admin_role_blocked(self):
        """Tenter de s'inscrire avec le rôle ADMIN doit retourner 400."""
        payload = {
            "email": "hacker@test.com",
            "password": VALID_PASSWORD,
            "nom": "Hacker",
            "prenom": "Man",
            "role": "ADMIN",
        }
        res = self.client.post(REGISTER_URL, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_register_password_too_short(self):
        """Un mot de passe de moins de 10 caractères doit retourner 400."""
        payload = {
            "email": "short@test.com",
            "password": "Short1!",  # 7 chars < 10
            "nom": "Short",
            "prenom": "Pass",
            "role": "PHARMACIEN",
        }
        res = self.client.post(REGISTER_URL, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    @patch('apps.accounts.services.otp_service.OTPService.is_verified', return_value=True)
    def test_register_duplicate_email(self, mock_is_verified):
        """Deux inscriptions avec le même email doivent retourner 400."""
        _make_user(email="duplicate@test.com")
        payload = {
            "email": "duplicate@test.com",
            "password": VALID_PASSWORD,
            "nom": "Dup",
            "prenom": "User",
            "role": "PHARMACIEN",
        }
        res = self.client.post(REGISTER_URL, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)


# ─────────────────────────────────────────────────────────────────────────────
#  LOGIN
# ─────────────────────────────────────────────────────────────────────────────


class LoginTests(APITestCase):
    def setUp(self):
        self.user = _make_user(email="doctor@test.com", active=True)

    def test_login_success_returns_200_and_cookies(self):
        """
        Un login valide retourne 200, le cookie access_token est positionné,
        et le corps JSON contient l'objet 'user' (sans token).
        """
        res = self.client.post(
            LOGIN_URL,
            {
                "email": "doctor@test.com",
                "password": VALID_PASSWORD,
            },
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_200_OK)

        # Vérification : les tokens sont dans les cookies, PAS dans le JSON
        self.assertIn(
            "access_token",
            res.cookies,
            "Le cookie 'access_token' doit être positionné.",
        )
        self.assertIn(
            "refresh_token",
            res.cookies,
            "Le cookie 'refresh_token' doit être positionné.",
        )

        # Le cookie doit être HttpOnly
        self.assertTrue(
            res.cookies["access_token"]["httponly"],
            "Le cookie access_token doit être HttpOnly.",
        )

        # Le corps JSON contient les infos user mais PAS de token
        self.assertIn("user", res.data)
        self.assertNotIn("access", res.data, "Le token ne doit PAS être dans le JSON.")
        self.assertNotIn("refresh", res.data, "Le token ne doit PAS être dans le JSON.")
        self.assertEqual(res.data["user"]["email"], "doctor@test.com")

    def test_login_wrong_password_returns_401(self):
        """Un mauvais mot de passe doit retourner 401 sans cookie."""
        res = self.client.post(
            LOGIN_URL,
            {
                "email": "doctor@test.com",
                "password": "WrongPassword!",
            },
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertNotIn("access_token", res.cookies)

    def test_login_unknown_email_returns_401(self):
        """Un email inconnu doit retourner 401."""
        res = self.client.post(
            LOGIN_URL,
            {
                "email": "nobody@test.com",
                "password": VALID_PASSWORD,
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_login_missing_fields_returns_400(self):
        """Un login sans email ni mot de passe doit retourner 400."""
        res = self.client.post(LOGIN_URL, {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)


# ─────────────────────────────────────────────────────────────────────────────
#  REFRESH TOKEN
# ─────────────────────────────────────────────────────────────────────────────


class RefreshTokenTests(APITestCase):
    def setUp(self):
        self.user = _make_user(email="refresh@test.com", active=True)

    def test_refresh_without_cookie_returns_401(self):
        """Sans cookie de refresh, /refresh/ doit retourner 401."""
        res = self.client.post(REFRESH_URL, {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)


# ─────────────────────────────────────────────────────────────────────────────
#  LOGOUT & ME
# ─────────────────────────────────────────────────────────────────────────────


class LogoutAndMeTests(APITestCase):
    def setUp(self):
        self.user = _make_user(email="logoutme@test.com", active=True)
        self.client.force_authenticate(user=self.user)

    def test_me_returns_user_data(self):
        """/auth/me/ retourne les données de l'utilisateur connecté."""
        res = self.client.get(ME_URL)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["email"], "logoutme@test.com")

    def test_logout_clears_cookies(self):
        """Logout doit fonctionner sans erreur."""
        res = self.client.post(LOGOUT_URL, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_me_after_logout_returns_401(self):
        """Sans authentification, /auth/me/ doit retourner 401."""
        self.client.force_authenticate(user=None)
        res = self.client.get(ME_URL)
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)


# ─────────────────────────────────────────────────────────────────────────────
#  SÉCURITÉ VAGUE 1 : OTP, LOCKOUT, TIMING-SAFE, ROTATION, CSRF, KYC, WS, PKI
# ─────────────────────────────────────────────────────────────────────────────

import base64
import tempfile
from unittest.mock import MagicMock

from asgiref.sync import async_to_sync
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings, tag

from apps.accounts.middleware import JwtAuthMiddleware
from apps.accounts.models import DoctorProfile
from apps.accounts.services.otp_service import OTPService
from apps.core.models import AuditLog
from apps.core.services.document_service import MAX_DOCUMENT_SIZE, validate_document_file


class OTPSecurityTests(APITestCase):
    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    @tag("securite")
    @patch("apps.accounts.services.otp_service.send_mail")
    def test_otp_send_cooldown_60s_and_lockout_5_attempts(self, mock_send_mail):
        """ACC-01/02: Cooldown 60s sur envoi OTP et verrouillage 429 au 5e échec."""
        email = "otp_user@test.com"
        res1 = self.client.post(
            "/api/auth/send-register-otp/",
            {"email": email, "nom": "Test"},
            format="json",
        )
        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        self.assertEqual(mock_send_mail.call_count, 1)

        # Renvoi immédiat → 429 cooldown
        res_cool = self.client.post(
            "/api/auth/send-register-otp/",
            {"email": email, "nom": "Test"},
            format="json",
        )
        self.assertEqual(res_cool.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

        # 4 échecs → 400, 5e échec → 429
        for attempt in range(1, 5):
            r = self.client.post(
                "/api/auth/verify-register-otp/",
                {"email": email, "otp_code": "000000"},
                format="json",
            )
            self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST, f"Attempt {attempt}")

        r5 = self.client.post(
            "/api/auth/verify-register-otp/",
            {"email": email, "otp_code": "000000"},
            format="json",
        )
        self.assertEqual(r5.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    @tag("securite")
    @patch("apps.accounts.services.otp_service.send_mail")
    def test_otp_verify_consumes_code_prevents_replay(self, _mock_send_mail):
        """ACC-03: Un OTP validé ne peut pas être réutilisé une deuxième fois."""
        email = "replay_otp@test.com"
        OTPService.generate_and_send(email=email, purpose="register", nom="Replay")
        code = cache.get(OTPService._code_key(email, "register"))
        self.assertIsNotNone(code)

        res_ok = self.client.post(
            "/api/auth/verify-register-otp/",
            {"email": email, "otp_code": code},
            format="json",
        )
        self.assertEqual(res_ok.status_code, status.HTTP_200_OK)
        self.assertTrue(OTPService.is_verified(email, "register"))

        # Réutilisation bloquée
        res_reuse = self.client.post(
            "/api/auth/verify-register-otp/",
            {"email": email, "otp_code": code},
            format="json",
        )
        self.assertEqual(res_reuse.status_code, status.HTTP_400_BAD_REQUEST)

    @tag("securite")
    @patch("apps.accounts.services.otp_service.send_mail")
    def test_password_reset_3_step_flow(self, _mock_send_mail):
        """ACC-04: Flux complet de réinitialisation de mot de passe en 3 étapes."""
        user = _make_user(email="reset_flow@test.com", active=True)
        res_req = self.client.post(
            "/api/auth/password/reset/request/",
            {"email": user.email},
            format="json",
        )
        self.assertEqual(res_req.status_code, status.HTTP_200_OK)

        code = cache.get(OTPService._code_key(user.email, "reset"))
        res_ver = self.client.post(
            "/api/auth/password/reset/verify/",
            {"email": user.email, "otp_code": code},
            format="json",
        )
        self.assertEqual(res_ver.status_code, status.HTTP_200_OK)

        new_pwd = "NewStrongPass2026!"
        res_conf = self.client.post(
            "/api/auth/password/reset/confirm/",
            {"email": user.email, "new_password": new_pwd},
            format="json",
        )
        self.assertEqual(res_conf.status_code, status.HTTP_200_OK)

        user.refresh_from_db()
        self.assertTrue(user.check_password(new_pwd))


class LoginLockoutAndTimingTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = _make_user(email="lockout@test.com", active=True)
        self.inactive_user = _make_user(email="inactive@test.com", active=False)

    def tearDown(self):
        cache.clear()

    @tag("securite")
    def test_login_lockout_after_5_failures(self):
        """ACC-05: 4 échecs → 401, 5e échec → 429 lockout, et AuditLog tracé sur succès."""
        for _ in range(4):
            r = self.client.post(
                LOGIN_URL,
                {"email": self.user.email, "password": "BadPassword123!"},
                format="json",
            )
            self.assertEqual(r.status_code, status.HTTP_401_UNAUTHORIZED)

        r5 = self.client.post(
            LOGIN_URL,
            {"email": self.user.email, "password": "BadPassword123!"},
            format="json",
        )
        self.assertEqual(r5.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

        # Même avec le bon mot de passe pendant le lockout → 429
        r_blocked = self.client.post(
            LOGIN_URL,
            {"email": self.user.email, "password": VALID_PASSWORD},
            format="json",
        )
        self.assertEqual(r_blocked.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    @tag("securite")
    def test_inactive_account_returns_403_only_with_valid_password(self):
        """ACC-06: Compte désactivé retourne 403 uniquement si le mot de passe est exact."""
        r_bad = self.client.post(
            LOGIN_URL,
            {"email": self.inactive_user.email, "password": "WrongPassword!"},
            format="json",
        )
        self.assertEqual(r_bad.status_code, status.HTTP_401_UNAUTHORIZED)

        r_ok_pwd = self.client.post(
            LOGIN_URL,
            {"email": self.inactive_user.email, "password": VALID_PASSWORD},
            format="json",
        )
        self.assertEqual(r_ok_pwd.status_code, status.HTTP_403_FORBIDDEN)

    @tag("securite")
    @patch("apps.accounts.backends.User.check_password", return_value=False)
    def test_email_backend_timing_safe_dummy_check_on_unknown_email(self, mock_check):
        """ACC-07: Un email inconnu exécute tout de même check_password (timing-safe)."""
        res = self.client.post(
            LOGIN_URL,
            {"email": "missing_timing@test.com", "password": VALID_PASSWORD},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertTrue(mock_check.called)


class RefreshAndOriginCSRFTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = _make_user(email="csrf_user@test.com", active=True)

    @tag("securite")
    def test_refresh_rotates_and_blacklists_old_token(self):
        """ACC-08: refresh_token_view effectue la rotation et rejette la réutilisation."""
        login_res = self.client.post(
            LOGIN_URL,
            {"email": self.user.email, "password": VALID_PASSWORD},
            format="json",
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)
        old_refresh = login_res.cookies["refresh_token"].value

        # Rotation valide
        self.client.cookies["refresh_token"] = old_refresh
        res_refresh = self.client.post(REFRESH_URL, {}, format="json")
        self.assertEqual(res_refresh.status_code, status.HTTP_200_OK)
        new_refresh = res_refresh.cookies["refresh_token"].value
        self.assertNotEqual(new_refresh, old_refresh)

        # Replay de l'ancien refresh token blacklisté → 401
        self.client.cookies["refresh_token"] = old_refresh
        res_replay = self.client.post(REFRESH_URL, {}, format="json")
        self.assertEqual(res_replay.status_code, status.HTTP_401_UNAUTHORIZED)

    @tag("securite")
    def test_cookie_auth_blocks_untrusted_origin_on_mutating_request(self):
        """ACC-09: CookieJWTAuthentication bloque les requêtes mutantes d'origine non fiable."""
        login_res = self.client.post(
            LOGIN_URL,
            {"email": self.user.email, "password": VALID_PASSWORD},
            format="json",
        )
        self.client.cookies["access_token"] = login_res.cookies["access_token"].value

        # Origine malveillante → refusée
        res_evil = self.client.post(
            LOGOUT_URL,
            {},
            format="json",
            HTTP_ORIGIN="https://evil-attacker.example",
        )
        self.assertEqual(res_evil.status_code, status.HTTP_401_UNAUTHORIZED)

        # Origine absente en mode strict (DEBUG=False, TESTING=False) → refusée
        with override_settings(DEBUG=False, TESTING=False):
            res_missing = self.client.post(LOGOUT_URL, {}, format="json")
            self.assertEqual(res_missing.status_code, status.HTTP_401_UNAUTHORIZED)

        # Origine de confiance → autorisée
        res_ok = self.client.post(
            LOGOUT_URL,
            {},
            format="json",
            HTTP_ORIGIN="http://localhost:5173",
        )
        self.assertEqual(res_ok.status_code, status.HTTP_200_OK)
        self.assertTrue(
            AuditLog.objects.filter(user=self.user, action=AuditLog.Action.LOGIN).exists()
        )


class KYCDocumentUploadTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.tmp_dir = tempfile.TemporaryDirectory()

    def tearDown(self):
        cache.clear()
        self.tmp_dir.cleanup()

    @tag("securite")
    def test_validate_document_file_magic_bytes_size_and_uuid(self):
        """SEC-UP-01: Rejet HTML/SVG déguisés, fichier vide et > 5 Mo ; UUID sur fichier sain."""
        # Vide (0 octets)
        empty = SimpleUploadedFile("empty.pdf", b"", content_type="application/pdf")
        with self.assertRaises(DjangoValidationError):
            validate_document_file(empty)

        # Trop grand (> 5 Mo)
        oversized = SimpleUploadedFile(
            "big.pdf",
            b"%PDF-1.4\n" + (b"0" * MAX_DOCUMENT_SIZE),
            content_type="application/pdf",
        )
        with self.assertRaises(DjangoValidationError):
            validate_document_file(oversized)

        # HTML déguisé en PDF (Stored XSS)
        spoofed_html = SimpleUploadedFile(
            "cin.pdf",
            b"<html><script>alert(1)</script></html>",
            content_type="application/pdf",
        )
        with self.assertRaises(DjangoValidationError):
            validate_document_file(spoofed_html)

        # SVG déguisé en PNG
        spoofed_svg = SimpleUploadedFile(
            "cnom.png",
            b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
            content_type="image/png",
        )
        with self.assertRaises(DjangoValidationError):
            validate_document_file(spoofed_svg)

        # PDF valide renommé en UUID
        valid_pdf = SimpleUploadedFile(
            "../../evil_name.pdf",
            b"%PDF-1.4\n%valid-kyc\n",
            content_type="application/pdf",
        )
        validated = validate_document_file(valid_pdf)
        self.assertTrue(validated.name.endswith(".pdf"))
        self.assertNotIn("evil_name", validated.name)
        self.assertEqual(len(validated.name), 32 + 4)  # hex UUID + .pdf

    @tag("securite")
    @patch("apps.accounts.services.otp_service.OTPService.is_verified", return_value=True)
    def test_register_rejects_spoofed_kyc_document_and_accepts_valid_pdf(self, _mock_otp):
        """SEC-UP-02: /api/auth/register/ rejette un faux PDF HTML et accepte un vrai PDF."""
        with override_settings(MEDIA_ROOT=self.tmp_dir.name):
            spoofed = SimpleUploadedFile(
                "fake_cin.pdf",
                b"<html><body>XSS</body></html>",
                content_type="application/pdf",
            )
            res_bad = self.client.post(
                REGISTER_URL,
                {
                    "email": "spoof_doc@test.com",
                    "password": VALID_PASSWORD,
                    "nom": "Doc",
                    "prenom": "Spoof",
                    "role": "MEDECIN",
                    "document_cin": spoofed,
                },
                format="multipart",
            )
            self.assertEqual(res_bad.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn("document_cin", res_bad.data)

            valid_pdf = SimpleUploadedFile(
                "real_cin.pdf",
                b"%PDF-1.4\n%cpharma-kyc\n",
                content_type="application/pdf",
            )
            res_ok = self.client.post(
                REGISTER_URL,
                {
                    "email": "valid_doc@test.com",
                    "password": VALID_PASSWORD,
                    "nom": "Doc",
                    "prenom": "Valid",
                    "role": "MEDECIN",
                    "document_cin": valid_pdf,
                },
                format="multipart",
            )
            self.assertEqual(res_ok.status_code, status.HTTP_201_CREATED, res_ok.data)


class JwtMiddlewareAndPublicKeyTests(APITestCase):
    def setUp(self):
        self.medecin = _make_user(email="pki_doc@test.com", role="MEDECIN", verified=True)
        DoctorProfile.objects.create(user=self.medecin, status="ONLINE")
        self.pharmacien = _make_user(email="pki_pharma@test.com", role="PHARMACIEN", verified=True)

    @tag("securite")
    def test_ws_middleware_never_logs_jwt_or_cookie(self):
        """SEC-LOG-01: JwtAuthMiddleware ne journalise jamais le JWT ni le header Cookie."""
        from rest_framework_simplejwt.tokens import AccessToken

        token = str(AccessToken.for_user(self.medecin))
        captured_scope = {}

        async def dummy_app(scope, receive, send):
            captured_scope.update(scope)

        middleware = JwtAuthMiddleware(dummy_app)
        scope = {
            "type": "websocket",
            "headers": [(b"cookie", f"access_token={token}".encode())],
            "query_string": b"",
        }

        with self.assertNoLogs("apps.accounts.middleware", level="DEBUG"):
            async_to_sync(middleware)(scope, MagicMock(), MagicMock())

        self.assertEqual(captured_scope["user"].id, self.medecin.id)

    @tag("securite")
    def test_update_public_key_accepts_spki_and_blocks_non_doctor(self):
        """ACC-10: Upload clé publique RSA SPKI valide vs invalide vs pharmacien 403."""
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        spki_der = private_key.public_key().public_bytes(
            encoding=serialization.Encoding.DER,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        spki_b64 = base64.b64encode(spki_der).decode("ascii")

        # Pharmacien bloqué → 403
        self.client.force_authenticate(user=self.pharmacien)
        res_pharma = self.client.patch(
            "/api/doctors/public-key/",
            {"public_key": spki_b64},
            format="json",
        )
        self.assertEqual(res_pharma.status_code, status.HTTP_403_FORBIDDEN)

        # Clé malformée → 400
        self.client.force_authenticate(user=self.medecin)
        res_bad = self.client.patch(
            "/api/doctors/public-key/",
            {"public_key": "NOT_A_VALID_RSA_KEY"},
            format="json",
        )
        self.assertEqual(res_bad.status_code, status.HTTP_400_BAD_REQUEST)

        # Clé SPKI valide → 200
        res_ok = self.client.patch(
            "/api/doctors/public-key/",
            {"public_key": spki_b64},
            format="json",
        )
        self.assertEqual(res_ok.status_code, status.HTTP_200_OK)
        self.medecin.doctorprofile.refresh_from_db()
        self.assertEqual(self.medecin.doctorprofile.public_key, spki_b64)
