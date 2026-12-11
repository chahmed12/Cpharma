from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.hashers import make_password

User = get_user_model()
_DUMMY_PASSWORD_HASH = make_password(None)


class EmailBackend(ModelBackend):
    """
    Backend d'authentification pour CustomUser avec USERNAME_FIELD='email'.
    Inclut une vérification factice en temps constant si l'utilisateur n'existe pas
    afin d'éviter l'énumération par canal auxiliaire temporel.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get(User.USERNAME_FIELD)
        if username is None or password is None:
            return None

        try:
            user = User.objects.get(email=username.strip().lower())
        except User.DoesNotExist:
            # Exécute un hachage factice pour homogénéiser le temps de réponse
            dummy = User()
            dummy.password = _DUMMY_PASSWORD_HASH
            dummy.check_password(password)
            return None

        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
