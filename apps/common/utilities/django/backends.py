from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend

from apps.common.sign_in_lock import raise_if_locked


class LockingModelBackend(ModelBackend):
    """Django's ModelBackend, refusing a username locked by wrong passwords."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get(get_user_model().USERNAME_FIELD)
        raise_if_locked(username)
        return super().authenticate(request, username, password, **kwargs)


class EmailAuthBackend(ModelBackend):
    """Sign in with an email address and password."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        raise_if_locked(username)
        UserModel = get_user_model()
        try:
            user = UserModel.objects.get(email=username)
        except (UserModel.DoesNotExist, UserModel.MultipleObjectsReturned):
            # Hash anyway so an unknown email takes as long as a known one.
            UserModel().set_password(password)
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
