"""
A deactivated user cannot sign in by email and password or use an API key.
"""

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIRequestFactory

from apps.common.models import UserAPIKey
from apps.common.utilities.django.backends import EmailAuthBackend
from apps.common.utilities.drf_permissions.api_key import (
    HasAnyAPIKey,
    HasUserAPIKey,
)

User = get_user_model()


class EmailAuthBackendTestCase(TestCase):
    def setUp(self):
        self.backend = EmailAuthBackend()
        self.user = User.objects.create_user(
            username="ana", email="ana@example.com", password="right-pass-1"
        )

    def authenticate(self, email, password):
        return self.backend.authenticate(None, username=email, password=password)

    def test_active_user_with_right_password_signs_in(self):
        self.assertEqual(
            self.authenticate("ana@example.com", "right-pass-1"), self.user
        )

    def test_wrong_password_refused(self):
        self.assertIsNone(self.authenticate("ana@example.com", "wrong"))

    def test_unknown_email_refused(self):
        self.assertIsNone(self.authenticate("nobody@example.com", "right-pass-1"))

    def test_inactive_user_refused(self):
        self.user.is_active = False
        self.user.save()
        self.assertIsNone(self.authenticate("ana@example.com", "right-pass-1"))

    def test_email_shared_by_two_accounts_refused(self):
        User.objects.create_user(
            username="ana2", email="ana@example.com", password="right-pass-1"
        )
        self.assertIsNone(self.authenticate("ana@example.com", "right-pass-1"))


class UserAPIKeyInactiveTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="ben", email="ben@example.com", password="pass-1234"
        )
        _, self.key = UserAPIKey.objects.create_key(name="test", user=self.user)

    def request(self):
        return APIRequestFactory().get(
            "/api/", HTTP_AUTHORIZATION=f"Api-Key {self.key}"
        )

    def test_active_user_key_accepted(self):
        request = self.request()
        self.assertTrue(HasUserAPIKey().has_permission(request, None))
        self.assertEqual(request.user, self.user)

    def test_inactive_user_key_refused(self):
        self.user.is_active = False
        self.user.save()
        request = self.request()
        self.assertFalse(HasUserAPIKey().has_permission(request, None))
        self.assertFalse(HasAnyAPIKey().has_permission(request, None))
        self.assertNotEqual(getattr(request, "user", None), self.user)
