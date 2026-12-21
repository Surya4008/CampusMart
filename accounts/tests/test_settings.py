import os
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase

from config.settings import env_bool, env_list


class SettingsHelperTests(SimpleTestCase):
    def test_env_list_parses_commas(self):
        with mock.patch.dict(os.environ, {"X_LIST": " a.com, https://b.com ,,"}):
            self.assertEqual(env_list("X_LIST"), ["a.com", "https://b.com"])

    def test_env_list_default_empty(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("X_MISSING", None)
            self.assertEqual(env_list("X_MISSING"), [])

    def test_env_bool(self):
        with mock.patch.dict(os.environ, {"X_BOOL": "Yes"}):
            self.assertTrue(env_bool("X_BOOL"))
        with mock.patch.dict(os.environ, {"X_BOOL": "0"}):
            self.assertFalse(env_bool("X_BOOL", True))

    def test_security_middleware_present(self):
        self.assertIn("django.middleware.csrf.CsrfViewMiddleware", settings.MIDDLEWARE)
        self.assertIn("whitenoise.middleware.WhiteNoiseMiddleware", settings.MIDDLEWARE)

    def test_password_min_length_is_eight(self):
        validator = next(v for v in settings.AUTH_PASSWORD_VALIDATORS
                         if v["NAME"].endswith("MinimumLengthValidator"))
        self.assertEqual(validator["OPTIONS"]["min_length"], 8)
