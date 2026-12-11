from urllib.parse import urlparse

from django.conf import settings
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed, InvalidToken, TokenError

MUTATING_METHODS = {"POST", "PATCH", "PUT", "DELETE"}


def _extract_request_origin(request) -> str | None:
    """Extrait l'origine (scheme://netloc) depuis Origin ou Referer."""
    origin = request.META.get("HTTP_ORIGIN")
    if origin:
        return origin.rstrip("/")
    referer = request.META.get("HTTP_REFERER")
    if referer:
        parsed = urlparse(referer)
        if parsed.scheme and parsed.netloc:
            return f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
    return None


def _is_trusted_origin(origin: str, request) -> bool:
    """Vérifie que l'origine appartient à CORS_ALLOWED_ORIGINS ou au même hôte."""
    allowed = {o.rstrip("/") for o in getattr(settings, "CORS_ALLOWED_ORIGINS", [])}
    if origin in allowed:
        return True
    try:
        host = request.get_host()
        parsed = urlparse(origin)
        return bool(host and parsed.netloc == host)
    except Exception:
        return False


class CookieJWTAuthentication(JWTAuthentication):
    """
    Spécialise JWTAuthentication pour lire le token depuis un cookie HttpOnly
    tout en vérifiant Origin/Referer contre les attaques CSRF sur les requêtes mutantes.
    """

    def authenticate(self, request):
        header = self.get_header(request)
        using_cookie = False

        if header is None:
            raw_token = request.COOKIES.get(settings.AUTH_COOKIE)
            using_cookie = raw_token is not None
        else:
            raw_token = self.get_raw_token(header)

        if raw_token is None:
            return None

        if using_cookie and request.method in MUTATING_METHODS:
            origin = _extract_request_origin(request)
            if origin is not None:
                if not _is_trusted_origin(origin, request):
                    raise AuthenticationFailed(
                        "Origine non autorisée pour une requête mutante authentifiée par cookie."
                    )
            elif not getattr(settings, "DEBUG", False) and not getattr(settings, "TESTING", False):
                raise AuthenticationFailed(
                    "En-tête Origin ou Referer requis pour une requête mutante."
                )

        try:
            validated_token = self.get_validated_token(raw_token)
            return self.get_user(validated_token), validated_token
        except (InvalidToken, TokenError):
            return None
