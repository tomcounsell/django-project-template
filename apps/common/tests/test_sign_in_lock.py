"""
Five wrong passwords for one username lock its password sign-in for
15 minutes, at the site login and the admin login alike.
"""

import time
import warnings
from unittest import mock

from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from apps.common import sign_in_lock
from apps.common.utilities.django.backends import EmailAuthBackend

User = get_user_model()
PASSWORD = "right-pass-1"
PLAIN_STATIC = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


FAST_HASHER = ["django.contrib.auth.hashers.MD5PasswordHasher"]


def fail(username, times):
    for _ in range(times):
        authenticate(username=username, password="wrong")


@override_settings(PASSWORD_HASHERS=FAST_HASHER)
class SignInLockTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username="ana", email="ana@example.com", password=PASSWORD
        )

    def test_four_failures_then_right_password_signs_in(self):
        fail("ana", 4)
        self.assertEqual(authenticate(username="ana", password=PASSWORD), self.user)

    def test_five_failures_lock_the_right_password_out(self):
        fail("ana", 5)
        self.assertIsNone(authenticate(username="ana", password=PASSWORD))

    def test_lock_ignores_case_and_surrounding_spaces(self):
        fail("ANA ", 5)
        self.assertTrue(sign_in_lock.is_locked("ana"))

    def test_lock_lifts_after_fifteen_minutes(self):
        fail("ana", 5)
        later = time.time() + sign_in_lock.LOCK_SECONDS + 1
        with mock.patch.object(sign_in_lock.time, "time", return_value=later):
            self.assertEqual(authenticate(username="ana", password=PASSWORD), self.user)

    def test_tries_during_the_lock_do_not_extend_it(self):
        fail("ana", 5)
        fail("ana", 10)
        self.assertIsNone(cache.get(sign_in_lock._key("failures", "ana")))

    def test_parallel_failures_each_count(self):
        """Two requests that both read the count before either writes still count twice."""
        real_get = cache.get
        seen = []

        def stale_get(key, default=None, version=None):
            # Every reader sees the count as it was before any of them wrote.
            value = real_get(key, default, version)
            if "failures" in key:
                seen.append(value)
                return seen[0]
            return value

        with mock.patch.object(cache, "get", side_effect=stale_get):
            for _ in range(sign_in_lock.MAX_FAILURES):
                sign_in_lock.record_failure("ana")
        self.assertTrue(sign_in_lock.is_locked("ana"))

    def test_success_clears_the_count(self):
        fail("ana", 4)
        self.client.login(username="ana", password=PASSWORD)
        fail("ana", 4)
        self.assertEqual(authenticate(username="ana", password=PASSWORD), self.user)

    def test_one_username_lock_leaves_another_alone(self):
        other = User.objects.create_user(username="ben", password=PASSWORD)
        fail("ana", 5)
        self.assertEqual(authenticate(username="ben", password=PASSWORD), other)

    def test_unknown_username_locks_the_same_way(self):
        fail("nobody", 5)
        self.assertTrue(sign_in_lock.is_locked("nobody"))

    def test_any_username_makes_a_valid_cache_key(self):
        odd = "has spaces and\nnewline " + "x" * 300
        with warnings.catch_warnings():
            warnings.simplefilter("error")  # CacheKeyWarning would raise
            fail(odd, 5)
        self.assertTrue(sign_in_lock.is_locked(odd))

    def test_email_backend_shares_the_lock(self):
        backend = EmailAuthBackend()
        with self.settings(
            AUTHENTICATION_BACKENDS=[
                "apps.common.utilities.django.backends.EmailAuthBackend"
            ]
        ):
            fail("ana@example.com", 5)
            self.assertTrue(sign_in_lock.is_locked("ana@example.com"))
            with self.assertRaises(PermissionDenied):
                backend.authenticate(
                    None, username="ana@example.com", password=PASSWORD
                )


@override_settings(STORAGES=PLAIN_STATIC, PASSWORD_HASHERS=FAST_HASHER)
class SignInLockViewsTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_superuser(
            username="ana", email="ana@example.com", password=PASSWORD
        )

    def post_login(self, url, password):
        return self.client.post(url, {"username": "ana", "password": password})

    def signed_in(self):
        return "_auth_user_id" in self.client.session

    def test_site_login_locks(self):
        url = reverse("public:account-login")
        for _ in range(5):
            self.post_login(url, "wrong")
        response = self.post_login(url, PASSWORD)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.signed_in())

    def test_site_login_right_password_before_lock(self):
        url = reverse("public:account-login")
        for _ in range(4):
            self.post_login(url, "wrong")
        self.post_login(url, PASSWORD)
        self.assertTrue(self.signed_in())

    def test_admin_login_locks(self):
        url = reverse("admin:login")
        for _ in range(5):
            self.post_login(url, "wrong")
        self.post_login(url, PASSWORD)
        self.assertFalse(self.signed_in())

    def test_password_reset_lifts_the_lock(self):
        fail("ana", 5)
        uid = urlsafe_base64_encode(force_bytes(self.user.pk))
        token = default_token_generator.make_token(self.user)
        url = reverse(
            "public:password-reset-confirm",
            kwargs={"uidb64": uid, "token": token},
        )
        set_url = self.client.get(url).url  # Django swaps the token for set-password
        new = "brand-new-pass-9"
        self.client.post(set_url, {"new_password1": new, "new_password2": new})
        self.assertFalse(sign_in_lock.is_locked("ana"))
        self.assertEqual(authenticate(username="ana", password=new), self.user)
