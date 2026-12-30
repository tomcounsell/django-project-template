"""
The emailed sign-in code is a signed, expiring token for one user that
stops working once that user signs in.
"""

import time
from unittest import mock
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.core import signing
from django.test import TestCase, override_settings
from django.utils import timezone

User = get_user_model()


class LoginCodeTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="ana", email="ana@example.com", password="pass-1234"
        )
        self.other = User.objects.create_user(
            username="ben", email="ben@example.org", password="pass-1234"
        )

    def test_code_checks_for_its_user(self):
        self.assertTrue(self.user.check_login_code(self.user.login_code))

    def test_never_signed_in_user_code_works_until_first_sign_in(self):
        self.assertIsNone(self.user.last_login)
        code = self.user.login_code
        self.assertTrue(self.user.check_login_code(code))
        self.user.last_login = timezone.now()
        self.user.save()
        self.assertFalse(self.user.check_login_code(code))

    def test_code_stops_working_after_sign_in(self):
        self.user.last_login = timezone.now()
        self.user.save()
        code = self.user.login_code
        self.client.login(username="ana", password="pass-1234")
        self.user.refresh_from_db()
        self.assertFalse(self.user.check_login_code(code))

    def test_another_users_code_refused(self):
        self.assertFalse(self.user.check_login_code(self.other.login_code))

    def test_tampered_or_truncated_code_refused(self):
        code = self.user.login_code
        self.assertFalse(self.user.check_login_code(code[:-1] + "x"))
        self.assertFalse(self.user.check_login_code(code[:20]))
        self.assertFalse(self.user.check_login_code(""))

    def test_short_numeric_codes_refused(self):
        for code in ("1234", "0000", "123456"):
            self.assertFalse(self.user.check_login_code(code))

    def test_expired_code_refused(self):
        code = self.user.login_code
        later = time.time() + User.LOGIN_CODE_MAX_AGE + 1
        with mock.patch.object(signing.time, "time", return_value=later):
            self.assertFalse(self.user.check_login_code(code))
        self.assertTrue(self.user.check_login_code(code))

    def test_code_made_with_another_secret_key_refused(self):
        with override_settings(SECRET_KEY="another-key-" + "x" * 40):
            foreign = self.user.login_code
        self.assertFalse(self.user.check_login_code(foreign))

    def test_example_domain_gets_a_real_code(self):
        self.assertNotEqual(self.user.login_code, "1234")
        self.assertFalse(self.user.check_login_code("1234"))

    def test_login_url_carries_the_code(self):
        url = self.user.get_login_url(next_url="/team/?a=1&b=2")
        query = parse_qs(urlparse(url).query)
        self.assertTrue(self.user.check_login_code(query["code"][0]))
        self.assertEqual(query["next"], ["/team/?a=1&b=2"])
