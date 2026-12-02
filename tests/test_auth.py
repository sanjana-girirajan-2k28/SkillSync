import unittest

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import auth
import models


class PasswordAuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                                    poolclass=StaticPool)
        models.Base.metadata.create_all(self.engine)
        self.session = sessionmaker(bind=self.engine)()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_password_hash_is_verified_without_storing_plaintext(self):
        account = auth.create_password_account(self.session, "Test User", "test@example.com", "correct-horse")

        self.assertNotEqual(account.password_hash, "correct-horse")
        self.assertTrue(auth.verify_password("correct-horse", account.password_hash))
        self.assertFalse(auth.verify_password("wrong-password", account.password_hash))

    def test_password_login_normalizes_email_and_rejects_wrong_password(self):
        account = auth.create_password_account(self.session, "Test User", "test@example.com", "correct-horse")

        self.assertEqual(auth.authenticate_password(self.session, "TEST@example.com", "correct-horse").id,
                         account.id)
        self.assertIsNone(auth.authenticate_password(self.session, "test@example.com", "wrong-password"))

    def test_duplicate_email_is_rejected_case_insensitively(self):
        auth.create_password_account(self.session, "Test User", "test@example.com", "correct-horse")

        with self.assertRaises(HTTPException) as context:
            auth.create_password_account(self.session, "Other User", "TEST@example.com", "another-password")

        self.assertEqual(getattr(context.exception, "status_code", None), 409)

    def test_session_signature_rejects_tampering(self):
        token = auth.make_session(123)

        self.assertEqual(auth.read_session(token), 123)
        self.assertIsNone(auth.read_session(token + "tampered"))


if __name__ == "__main__":
    unittest.main()
