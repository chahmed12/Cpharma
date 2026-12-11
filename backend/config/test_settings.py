from .settings import *  # noqa: F401, F403

TESTING = True

# Remove whitenoise from middleware — not needed in tests
MIDDLEWARE = [m for m in MIDDLEWARE if "whitenoise" not in m]  # noqa: F405

# Override REST_FRAMEWORK settings for tests
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "apps.core.authentication.CookieJWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_THROTTLE_CLASSES": [],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "999/minute",
        "user": "999/minute",
        "login": "999/minute",
    },
}

AUTH_COOKIE_SECURE = False
USE_X_ACCEL_REDIRECT = True
