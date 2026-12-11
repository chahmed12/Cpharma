import logging
from http.cookies import SimpleCookie
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from rest_framework_simplejwt.tokens import AccessToken

User = get_user_model()
logger = logging.getLogger(__name__)


@database_sync_to_async
def get_user_from_token(token):
    try:
        access_token = AccessToken(token)
        user_id = access_token["user_id"]
        return User.objects.get(id=user_id)
    except Exception:
        return AnonymousUser()


class JwtAuthMiddleware:
    """
    Middleware personnalisé pour authentifier les WebSockets via JWT.
    Priorité : Cookie HttpOnly, Fallback dev-only : Query String (?token=...).
    Ne journalise jamais de token ou d'en-tête Cookie.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        cookies = scope.get("headers", [])
        cookie_header = next((v for k, v in cookies if k == b"cookie"), b"").decode()

        token = None
        if cookie_header:
            cookie = SimpleCookie(cookie_header)
            if settings.AUTH_COOKIE in cookie:
                token = cookie[settings.AUTH_COOKIE].value

        if not token and settings.DEBUG:
            query_string = scope.get("query_string", b"").decode()
            query_params = parse_qs(query_string)
            token = query_params.get("token", [None])[0]

        if token:
            try:
                scope["user"] = await get_user_from_token(token)
            except Exception:
                scope["user"] = AnonymousUser()
        else:
            scope["user"] = AnonymousUser()

        return await self.app(scope, receive, send)
