"""
accounts/views.py
=================
Vues d'authentification et de gestion des profils utilisateurs.
"""

import base64
import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from cryptography.hazmat.primitives.serialization import load_der_public_key
from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ObjectDoesNotExist, ValidationError as DjangoValidationError
from django.core.mail import send_mail
from rest_framework import permissions, status
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.audit import log_action
from apps.core.models import AuditLog
from apps.core.permissions import IsVerified
from .models import DoctorProfile
from .serializers import (
    DoctorListSerializer,
    DoctorProfileSerializer,
    DoctorProfileUpdateSerializer,
    RegisterSerializer,
    UserSerializer,
)
from .services.otp_service import OTPService

User = get_user_model()
logger = logging.getLogger(__name__)

_LOGIN_MAX_FAILS = 5
_LOGIN_LOCKOUT_SECONDS = 900  # 15 minutes


# ─────────────────────────────────────────────────────────────────────────────
#  HELPERS PRIVÉS
# ─────────────────────────────────────────────────────────────────────────────


def _set_auth_cookies(response: Response, refresh: RefreshToken) -> None:
    """Positionne les deux cookies HttpOnly (access + refresh) sur la Response."""
    cookie_kwargs = dict(
        httponly=settings.AUTH_COOKIE_HTTP_ONLY,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite=settings.AUTH_COOKIE_SAMESITE,
        path=settings.AUTH_COOKIE_PATH,
    )
    response.set_cookie(
        key=settings.AUTH_COOKIE,
        value=str(refresh.access_token),
        **cookie_kwargs,
    )
    response.set_cookie(
        key=settings.AUTH_COOKIE_REFRESH,
        value=str(refresh),
        **cookie_kwargs,
    )


def _delete_auth_cookies(response: Response) -> None:
    """Supprime les deux cookies d'authentification."""
    response.delete_cookie(settings.AUTH_COOKIE, path=settings.AUTH_COOKIE_PATH)
    response.delete_cookie(settings.AUTH_COOKIE_REFRESH, path=settings.AUTH_COOKIE_PATH)


def _is_login_locked(email: str) -> bool:
    return bool(cache.get(f"login_lockout_{email}"))


def _record_login_failure(email: str) -> bool:
    """Incrémente le compteur d'échecs et verrouille au 5e échec. Retourne True si verrouillé."""
    fail_key = f"login_fails_{email}"
    lockout_key = f"login_lockout_{email}"
    fails = cache.get(fail_key, 0) + 1
    if fails >= _LOGIN_MAX_FAILS:
        cache.set(lockout_key, True, timeout=_LOGIN_LOCKOUT_SECONDS)
        cache.delete(fail_key)
        return True
    cache.set(fail_key, fails, timeout=3600)
    return False


def _clear_login_failures(email: str) -> None:
    cache.delete(f"login_fails_{email}")
    cache.delete(f"login_lockout_{email}")


def _check_inactive_account(email: str, password: str):
    """Distingue un compte désactivé (403) uniquement si le mot de passe est valide."""
    candidate = User.objects.filter(email=email, is_active=False).first()
    if candidate and candidate.check_password(password):
        return candidate
    return None


# ─────────────────────────────────────────────────────────────────────────────
#  AUTH — REGISTER / LOGIN / LOGOUT / ME / REFRESH
# ─────────────────────────────────────────────────────────────────────────────


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
def register(request):
    """
    Crée un nouveau compte (MEDECIN ou PHARMACIEN uniquement).
    Le compte est créé avec is_verified=False → en attente d'approbation admin.
    """
    serializer = RegisterSerializer(data=request.data, context={"request": request})
    if not serializer.is_valid():
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    user = serializer.save()
    log_action(
        user,
        AuditLog.Action.REGISTER,
        f"Inscription {user.role}",
        request=request,
    )

    admin_emails = [email for _, email in getattr(settings, "ADMINS", [])] or [
        getattr(settings, "DEFAULT_FROM_EMAIL", "admin@cpharma.tn")
    ]
    try:
        send_mail(
            subject="Nouvelle inscription Cpharma",
            message=(
                f"Un nouvel utilisateur ({user.role}) s'est inscrit : {user.email}.\n"
                "Veuillez valider son compte dans l'interface d'administration."
            ),
            from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@cpharma.tn"),
            recipient_list=admin_emails,
            fail_silently=True,
        )
    except Exception as exc:
        logger.warning("Échec de l'envoi de l'email admin: %s", exc)

    return Response(
        {"message": "Compte créé avec succès. En attente de validation par un administrateur."},
        status=status.HTTP_201_CREATED,
    )


class LoginRateThrottle(AnonRateThrottle):
    rate = "5/minute"


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
@throttle_classes([LoginRateThrottle])
def login(request):
    """
    Authentifie un utilisateur et positionne les tokens JWT en cookies HttpOnly.
    Protégé par authenticate(), LoginRateThrottle et lockout après 5 échecs.
    """
    email = request.data.get("email", "").strip().lower()
    password = request.data.get("password", "")

    if not email or not password:
        return Response(
            {"detail": "Email et mot de passe requis."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if _is_login_locked(email):
        return Response(
            {"detail": "Compte temporairement verrouillé. Réessayez dans 15 minutes."},
            status=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    user = authenticate(request, username=email, password=password)
    if user is None:
        inactive_user = _check_inactive_account(email, password)
        if inactive_user is not None:
            return Response(
                {"detail": "Ce compte a été désactivé."},
                status=status.HTTP_403_FORBIDDEN,
            )
        locked = _record_login_failure(email)
        if locked:
            return Response(
                {"detail": "Compte temporairement verrouillé. Réessayez dans 15 minutes."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        return Response(
            {"detail": "Email ou mot de passe incorrect."},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    _clear_login_failures(email)
    log_action(user, AuditLog.Action.LOGIN, "Connexion réussie", request=request)

    refresh = RefreshToken.for_user(user)
    response = Response({"user": UserSerializer(user).data}, status=status.HTTP_200_OK)
    _set_auth_cookies(response, refresh)
    return response


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
@throttle_classes([AnonRateThrottle])
def refresh_token_view(request):
    """
    Rafraîchit le token d'accès en lisant le refresh token depuis le cookie HttpOnly,
    avec rotation et mise en liste noire unique de l'ancien token.
    """
    raw_refresh = request.COOKIES.get(settings.AUTH_COOKIE_REFRESH)
    if not raw_refresh:
        return Response(
            {"detail": "Refresh token absent des cookies."},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    try:
        old_refresh = RefreshToken(raw_refresh)
        user_id = old_refresh.payload["user_id"]

        if settings.SIMPLE_JWT.get("BLACKLIST_AFTER_ROTATION", False):
            try:
                old_refresh.blacklist()
            except AttributeError:
                pass

        if settings.SIMPLE_JWT.get("ROTATE_REFRESH_TOKENS", False):
            user_obj = User.objects.get(id=user_id)
            new_refresh = RefreshToken.for_user(user_obj)
        else:
            new_refresh = old_refresh

        response = Response(
            {"message": "Token rafraîchi avec succès."}, status=status.HTTP_200_OK
        )
        _set_auth_cookies(response, new_refresh)
        return response

    except (TokenError, InvalidToken, User.DoesNotExist) as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_401_UNAUTHORIZED)


@api_view(["POST"])
@permission_classes([permissions.IsAuthenticated])
def logout(request):
    """Invalide la session côté serveur (blacklist) et supprime les cookies d'auth."""
    raw_refresh = request.COOKIES.get(settings.AUTH_COOKIE_REFRESH, "")
    if raw_refresh:
        try:
            RefreshToken(raw_refresh).blacklist()
        except (TokenError, InvalidToken):
            pass
    log_action(request.user, AuditLog.Action.LOGOUT, "Déconnexion", request=request)
    response = Response({"message": "Déconnexion réussie."}, status=status.HTTP_200_OK)
    _delete_auth_cookies(response)
    return response


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def me(request):
    """Retourne les informations publiques de l'utilisateur authentifié."""
    return Response(UserSerializer(request.user).data, status=status.HTTP_200_OK)


# ─────────────────────────────────────────────────────────────────────────────
#  DOCTORS — LISTE / STATUT / CLÉ PUBLIQUE
# ─────────────────────────────────────────────────────────────────────────────


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated, IsVerified])
def doctors_online(request):
    """Retourne la liste des médecins actuellement en ligne (status=ONLINE)."""
    profiles = DoctorProfile.objects.filter(status="ONLINE").select_related("user")
    serializer = DoctorListSerializer(profiles, many=True, context={"request": request})
    return Response(serializer.data, status=status.HTTP_200_OK)


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated, IsVerified])
def doctors_list(request):
    """Retourne la liste de tous les médecins (paginée)."""
    profiles = DoctorProfile.objects.select_related("user").all().order_by("id")
    paginator = PageNumberPagination()
    page = paginator.paginate_queryset(profiles, request)
    serializer = DoctorListSerializer(page, many=True, context={"request": request})
    return paginator.get_paginated_response(serializer.data)


@api_view(["GET", "PATCH"])
@permission_classes([permissions.IsAuthenticated, IsVerified])
def update_doctor_status(request):
    """GET: statut courant ; PATCH: met à jour le statut et notifie via WS."""
    if request.user.role != "MEDECIN":
        return Response({"detail": "Réservé aux médecins."}, status=status.HTTP_403_FORBIDDEN)

    try:
        profile = request.user.doctorprofile
    except ObjectDoesNotExist:
        return Response(
            {"detail": "Profil médecin introuvable pour cet utilisateur."},
            status=status.HTTP_404_NOT_FOUND,
        )

    if request.method == "GET":
        return Response({"status": profile.status}, status=status.HTTP_200_OK)

    new_status = request.data.get("status")
    valid_statuses = ("ONLINE", "OFFLINE", "BUSY")
    if new_status not in valid_statuses:
        return Response(
            {"detail": f"Statut invalide. Valeurs acceptées : {', '.join(valid_statuses)}."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    profile.status = new_status
    profile.save(update_fields=["status"])

    channel_layer = get_channel_layer()
    async_to_sync(channel_layer.group_send)(
        "pharmacists_broadcast",
        {
            "type": "doctor_status_changed",
            "doctor_id": request.user.id,
            "status": new_status,
        },
    )

    log_action(
        request.user,
        AuditLog.Action.DOCTOR_STATUS_CHANGED,
        f"Nouveau statut : {new_status}",
        request=request,
    )
    return Response({"status": new_status}, status=status.HTTP_200_OK)


@api_view(["PATCH"])
@permission_classes([permissions.IsAuthenticated, IsVerified])
def update_public_key(request):
    """Enregistre ou met à jour la clé publique RSA SPKI d'un médecin."""
    if request.user.role != "MEDECIN":
        return Response(
            {"detail": "Seul un médecin peut mettre à jour sa clé publique."},
            status=status.HTTP_403_FORBIDDEN,
        )

    public_key = request.data.get("public_key", "").strip()
    if not public_key:
        return Response({"detail": "Clé publique manquante."}, status=status.HTTP_400_BAD_REQUEST)

    try:
        clean_key = (
            public_key.replace("-----BEGIN PUBLIC KEY-----", "")
            .replace("-----END PUBLIC KEY-----", "")
            .replace("\n", "")
            .strip()
        )
        key_bytes = base64.b64decode(clean_key)
        load_der_public_key(key_bytes)
    except Exception:
        return Response(
            {"detail": "Clé publique RSA invalide ou mal formatée."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if public_key.startswith("-----BEGIN"):
        lines = public_key.strip().split("\n")
        public_key = "".join(lines[1:-1])

    try:
        profile = request.user.doctorprofile
    except ObjectDoesNotExist:
        return Response(
            {"detail": "Profil médecin introuvable pour cet utilisateur."},
            status=status.HTTP_404_NOT_FOUND,
        )

    profile.public_key = public_key
    profile.save(update_fields=["public_key"])

    log_action(
        request.user,
        AuditLog.Action.PUBLIC_KEY_UPLOADED,
        "Mise à jour de la clé publique PKI",
        request=request,
    )
    return Response({"ok": True}, status=status.HTTP_200_OK)


@api_view(["GET", "PATCH"])
@permission_classes([permissions.IsAuthenticated, IsVerified])
def doctor_profile(request):
    """GET: retourne le profil du médecin. PATCH: met à jour le profil."""
    try:
        profile = request.user.doctorprofile
    except ObjectDoesNotExist:
        return Response(
            {"detail": "Profil médecin introuvable."},
            status=status.HTTP_404_NOT_FOUND,
        )

    if request.method == "GET":
        return Response(DoctorProfileSerializer(profile, context={"request": request}).data)

    serializer = DoctorProfileUpdateSerializer(profile, data=request.data, partial=True)
    if serializer.is_valid():
        serializer.save()
        log_action(
            request.user,
            AuditLog.Action.PROFILE_UPDATED,
            "Profil médecin mis à jour",
            request=request,
        )
        return Response(DoctorProfileSerializer(profile, context={"request": request}).data)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


# ─────────────────────────────────────────────────────────────────────────────
#  OTP — INSCRIPTION ET RÉINITIALISATION DE MOT DE PASSE
# ─────────────────────────────────────────────────────────────────────────────


@api_view(["POST"])
@authentication_classes([])
@permission_classes([permissions.AllowAny])
@throttle_classes([AnonRateThrottle])
def send_register_otp(request):
    """Envoie un code OTP d'inscription avec cooldown 60s."""
    email = request.data.get("email", "").strip().lower()
    nom = request.data.get("nom", "Docteur").strip()

    if not email:
        return Response({"detail": "L'email est requis."}, status=status.HTTP_400_BAD_REQUEST)
    if User.objects.filter(email=email).exists():
        return Response({"detail": "Cet email est déjà utilisé."}, status=status.HTTP_400_BAD_REQUEST)

    remaining = OTPService.cooldown_remaining(email, "register")
    if remaining > 0:
        return Response(
            {"detail": f"Veuillez patienter {remaining} secondes avant de demander un nouveau code."},
            status=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    if OTPService.generate_and_send(email=email, purpose="register", nom=nom):
        return Response({"message": "Code envoyé avec succès."})
    return Response(
        {"detail": "Erreur lors de l'envoi de l'email OTP."},
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )


@api_view(["POST"])
@authentication_classes([])
@permission_classes([permissions.AllowAny])
@throttle_classes([AnonRateThrottle])
def verify_register_otp(request):
    """Vérifie le code OTP d'inscription."""
    email = request.data.get("email", "").strip().lower()
    code = request.data.get("otp_code", "").strip()

    success, detail, http_code = OTPService.verify(email=email, purpose="register", code=code)
    if success:
        OTPService.mark_verified(email=email, purpose="register")
        return Response({"message": "Email vérifié avec succès."})

    return Response({"detail": detail}, status=http_code)


@api_view(["POST"])
@authentication_classes([])
@permission_classes([permissions.AllowAny])
@throttle_classes([AnonRateThrottle])
def request_password_reset(request):
    """Demande de réinitialisation de mot de passe via OTP (cooldown 60s)."""
    email = request.data.get("email", "").strip().lower()
    if not email:
        return Response({"detail": "L'email est requis."}, status=status.HTTP_400_BAD_REQUEST)

    remaining = OTPService.cooldown_remaining(email, "reset")
    if remaining > 0:
        return Response(
            {"detail": f"Veuillez patienter {remaining} secondes avant de demander un nouveau code."},
            status=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    user = User.objects.filter(email=email).first()
    if user:
        OTPService.generate_and_send(email=email, purpose="reset", nom=user.nom)
    return Response({"message": "Si l'email existe, un code a été envoyé."})


@api_view(["POST"])
@authentication_classes([])
@permission_classes([permissions.AllowAny])
@throttle_classes([AnonRateThrottle])
def verify_password_reset(request):
    """Vérifie le code OTP de réinitialisation de mot de passe."""
    email = request.data.get("email", "").strip().lower()
    code = request.data.get("otp_code", "").strip()

    if not email or not code:
        return Response(
            {"detail": "Email et code OTP requis."}, status=status.HTTP_400_BAD_REQUEST
        )

    success, detail, http_code = OTPService.verify(email=email, purpose="reset", code=code)
    if success:
        OTPService.mark_verified(email=email, purpose="reset")
        return Response({"message": "Code valide. Vous pouvez réinitialiser le mot de passe."})

    return Response({"detail": detail}, status=http_code)


@api_view(["POST"])
@authentication_classes([])
@permission_classes([permissions.AllowAny])
@throttle_classes([AnonRateThrottle])
def confirm_password_reset(request):
    """Définit le nouveau mot de passe après vérification de l'OTP."""
    email = request.data.get("email", "").strip().lower()
    new_password = request.data.get("new_password", "")

    if not email or not new_password:
        return Response(
            {"detail": "Email et nouveau mot de passe requis."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if not OTPService.is_verified(email=email, purpose="reset"):
        return Response(
            {"detail": "Vous devez d'abord valider le code OTP."},
            status=status.HTTP_403_FORBIDDEN,
        )

    user = User.objects.filter(email=email).first()
    if not user:
        return Response({"detail": "Utilisateur introuvable."}, status=status.HTTP_404_NOT_FOUND)

    try:
        validate_password(new_password, user=user)
    except DjangoValidationError as exc:
        return Response({"detail": list(exc.messages)[0]}, status=status.HTTP_400_BAD_REQUEST)

    user.set_password(new_password)
    user.save()
    OTPService.clear_verified(email=email, purpose="reset")
    return Response({"message": "Mot de passe réinitialisé avec succès."})
