"""
accounts/services/otp_service.py
=================================
Service centralisé pour la gestion des codes OTP avec comparaison en temps
constant (hmac.compare_digest), cooldown d'envoi (60s) et verrouillage brute-force.
"""

import hmac
import logging
import time
from django.conf import settings
from django.core.cache import cache
from django.core.mail import send_mail
from django.utils.crypto import get_random_string

logger = logging.getLogger(__name__)

_MAX_ATTEMPTS = 5
_CODE_TTL = 600           # 10 minutes — durée de validité du code
_COOLDOWN_TTL = 60        # 60 secondes — délai minimum entre deux envois
_VERIFIED_TTL = 3600      # 1 heure   — session "email vérifié" après inscription
_RESET_VERIFIED_TTL = 900  # 15 minutes — session "OTP reset" validé

_TEMPLATES = {
    "register": {
        "subject": "Vérification de votre email - Cpharma",
        "body": (
            "Bonjour {nom},\n\n"
            "Merci de vous être inscrit sur Cpharma. "
            "Pour finaliser votre inscription, veuillez utiliser le code de vérification suivant :\n\n"
            "{code_spaced}\n\n"
            "Ce code expire dans 10 minutes.\n\n"
            "Si vous n'avez pas créé de compte sur Cpharma, ignorez cet email.\n"
            "L'équipe Cpharma\n\n"
            "contact@cpharma.tn — Ne pas répondre à cet email automatique"
        ),
    },
    "reset": {
        "subject": "Réinitialisation de votre mot de passe - Cpharma",
        "body": (
            "Bonjour {nom},\n\n"
            "Vous avez demandé la réinitialisation de votre mot de passe. "
            "Utilisez ce code pour procéder :\n\n"
            "{code_spaced}\n\n"
            "Ce code expire dans 10 minutes.\n\n"
            "Si vous n'avez pas demandé cette réinitialisation, "
            "ignorez cet email et sécurisez votre compte.\n"
            "L'équipe Cpharma\n\n"
            "contact@cpharma.tn — Ne pas répondre à cet email automatique"
        ),
    },
}


class OTPService:
    """Service stateless pour la gestion du cycle de vie d'un OTP."""

    @staticmethod
    def _code_key(email: str, purpose: str) -> str:
        return f"otp_{purpose}_{email}"

    @staticmethod
    def _attempts_key(email: str, purpose: str) -> str:
        return f"otp_{purpose}_attempts_{email}"

    @staticmethod
    def _cooldown_key(email: str, purpose: str) -> str:
        return f"otp_{purpose}_cooldown_{email}"

    @staticmethod
    def _verified_key(email: str, purpose: str) -> str:
        if purpose == "register":
            return f"otp_verified_{email}"
        return f"otp_{purpose}_verified_{email}"

    @classmethod
    def cooldown_remaining(cls, email: str, purpose: str) -> int:
        """Retourne le nombre de secondes restantes avant un nouvel envoi autorisé."""
        expires_at = cache.get(cls._cooldown_key(email, purpose))
        if not expires_at:
            return 0
        remaining = int(expires_at - time.time())
        return max(0, remaining)

    @classmethod
    def generate_and_send(cls, email: str, purpose: str, nom: str) -> bool:
        """
        Génère un code OTP à 6 chiffres, réinitialise le compteur d'échecs,
        pose le cooldown 60s et envoie l'email.
        """
        if purpose not in _TEMPLATES:
            raise ValueError(
                f"Purpose OTP invalide : '{purpose}'. Valeurs acceptées : {list(_TEMPLATES)}"
            )

        code = get_random_string(length=6, allowed_chars="0123456789")
        code_spaced = " ".join(code)

        cache.set(cls._code_key(email, purpose), code, timeout=_CODE_TTL)
        cache.delete(cls._attempts_key(email, purpose))
        cache.set(
            cls._cooldown_key(email, purpose),
            time.time() + _COOLDOWN_TTL,
            timeout=_COOLDOWN_TTL,
        )

        tpl = _TEMPLATES[purpose]
        message = tpl["body"].format(nom=nom, code_spaced=code_spaced, email=email)

        try:
            send_mail(
                subject=tpl["subject"],
                message=message,
                from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@cpharma.tn"),
                recipient_list=[email],
                fail_silently=False,
            )
            logger.info("OTP [%s] envoyé avec succès", purpose)
            return True
        except Exception as exc:
            logger.error("Erreur envoi OTP [%s] : %s", purpose, exc)
            return False

    @classmethod
    def verify(cls, email: str, purpose: str, code: str) -> tuple[bool, str | None, int]:
        """
        Vérifie un code OTP en temps constant avec blocage après 5 tentatives.
        """
        attempts_key = cls._attempts_key(email, purpose)
        attempts = cache.get(attempts_key, 0)

        if attempts >= _MAX_ATTEMPTS:
            cache.delete(cls._code_key(email, purpose))
            return False, "Trop de tentatives. Veuillez renvoyer un nouveau code.", 429

        cached_code = cache.get(cls._code_key(email, purpose))

        if (
            cached_code
            and code
            and hmac.compare_digest(str(cached_code), str(code))
        ):
            cache.delete(attempts_key)
            return True, None, 200

        new_attempts = attempts + 1
        cache.set(attempts_key, new_attempts, timeout=_CODE_TTL)
        if new_attempts >= _MAX_ATTEMPTS:
            cache.delete(cls._code_key(email, purpose))
            return False, "Trop de tentatives. Veuillez renvoyer un nouveau code.", 429

        return False, "Code invalide ou expiré.", 400

    @classmethod
    def mark_verified(cls, email: str, purpose: str) -> None:
        ttl = _RESET_VERIFIED_TTL if purpose == "reset" else _VERIFIED_TTL
        cache.set(cls._verified_key(email, purpose), True, timeout=ttl)
        cache.delete(cls._code_key(email, purpose))

    @classmethod
    def is_verified(cls, email: str, purpose: str) -> bool:
        return bool(cache.get(cls._verified_key(email, purpose)))

    @classmethod
    def clear_verified(cls, email: str, purpose: str) -> None:
        cache.delete(cls._verified_key(email, purpose))
