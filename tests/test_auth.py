import unittest

from security.auth import is_authorized_telegram_user
from security.config import Settings


class AuthorizationTests(unittest.TestCase):
    def test_allowed_user_is_authorized(self):
        settings = Settings("placeholder", frozenset({12345}))
        self.assertTrue(is_authorized_telegram_user(12345, settings))

    def test_unknown_user_is_rejected(self):
        settings = Settings("placeholder", frozenset({12345}))
        self.assertFalse(is_authorized_telegram_user(99999, settings))

    def test_empty_allowlist_denies_everyone(self):
        settings = Settings("placeholder", frozenset())
        self.assertFalse(is_authorized_telegram_user(12345, settings))

    def test_missing_user_is_rejected(self):
        settings = Settings("placeholder", frozenset({12345}))
        self.assertFalse(is_authorized_telegram_user(None, settings))


if __name__ == "__main__":
    unittest.main()
