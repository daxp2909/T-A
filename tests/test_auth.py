"""Tests for auth.py with fake Supabase clients (no network/keys)."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import auth

COMPANY = {"company_name": "Patel Constructions", "turnover": "5,00,000",
           "experience": "5", "employee_count": "50", "domain": "Construction"}


class FakeTable:
    """Chainable fake for supabase_admin.table(...).insert/update..."""

    def __init__(self, data):
        self._data = data
        self.inserted = None
        self.updated = None

    def insert(self, row):
        self.inserted = row
        return self

    def update(self, row):
        self.updated = row
        return self

    def select(self, *_a):
        return self

    def eq(self, *_a):
        return self

    def order(self, *_a):
        return self

    def execute(self):
        return SimpleNamespace(data=self._data)


class FakeAdmin:
    def __init__(self, table_data=({"ok": 1},)):
        self.table_obj = FakeTable(list(table_data))
        self.deleted_users = []
        admin = self

        class _AuthAdmin:
            def delete_user(self, user_id):
                admin.deleted_users.append(user_id)

        self.auth = SimpleNamespace(admin=_AuthAdmin())

    def table(self, _name):
        return self.table_obj


def fake_auth_client(user_id="user-1"):
    sign_up = lambda _creds: SimpleNamespace(  # noqa: E731
        user=SimpleNamespace(id=user_id))
    return SimpleNamespace(auth=SimpleNamespace(sign_up=sign_up))


class TestRegisterUser(unittest.TestCase):
    def test_success_inserts_profile_with_parsed_numbers(self):
        admin = FakeAdmin()
        with patch.object(auth, "_get_auth_client",
                          return_value=fake_auth_client()), \
             patch.object(auth, "_get_admin_client", return_value=admin):
            result = auth.register_user("a@b.com", "secret1", dict(COMPANY))
        self.assertTrue(result["success"])
        row = admin.table_obj.inserted
        self.assertEqual(row["turnover"], 500000.0)  # commas tolerated
        self.assertEqual(row["experience"], 5)
        self.assertEqual(admin.deleted_users, [])

    def test_failed_profile_insert_cleans_up_orphan_user(self):
        admin = FakeAdmin(table_data=[])  # insert returns no rows
        with patch.object(auth, "_get_auth_client",
                          return_value=fake_auth_client()), \
             patch.object(auth, "_get_admin_client", return_value=admin):
            result = auth.register_user("a@b.com", "secret1", dict(COMPANY))
        self.assertFalse(result["success"])
        self.assertEqual(admin.deleted_users, ["user-1"])  # orphan removed

    def test_invalid_numbers_fail_cleanly_and_clean_up(self):
        admin = FakeAdmin()
        bad = dict(COMPANY, experience="5.5")
        with patch.object(auth, "_get_auth_client",
                          return_value=fake_auth_client()), \
             patch.object(auth, "_get_admin_client", return_value=admin):
            result = auth.register_user("a@b.com", "secret1", bad)
        self.assertFalse(result["success"])
        self.assertIn("whole number", result["error"])
        self.assertEqual(admin.deleted_users, ["user-1"])
        self.assertIsNone(admin.table_obj.inserted)

    def test_negative_numbers_rejected(self):
        admin = FakeAdmin()
        bad = dict(COMPANY, turnover="-100")
        with patch.object(auth, "_get_auth_client",
                          return_value=fake_auth_client()), \
             patch.object(auth, "_get_admin_client", return_value=admin):
            result = auth.register_user("a@b.com", "secret1", bad)
        self.assertFalse(result["success"])
        self.assertIn("negative", result["error"])


class TestUpdateProfile(unittest.TestCase):
    def test_no_rows_updated_is_failure_not_success(self):
        admin = FakeAdmin(table_data=[])
        with patch.object(auth, "_get_admin_client", return_value=admin):
            result = auth.update_company_profile("user-1", dict(COMPANY))
        self.assertFalse(result["success"])

    def test_update_success(self):
        admin = FakeAdmin()
        with patch.object(auth, "_get_admin_client", return_value=admin):
            result = auth.update_company_profile("user-1", dict(COMPANY))
        self.assertTrue(result["success"])
        self.assertNotIn("user_id", admin.table_obj.updated)
        self.assertNotIn("company_email", admin.table_obj.updated)


class TestSaveHistory(unittest.TestCase):
    def test_failed_analysis_is_not_saved(self):
        admin = FakeAdmin()
        with patch.object(auth, "_get_admin_client", return_value=admin):
            saved = auth.save_tender_history(
                "user-1", {"_analysis_failed": True})
        self.assertFalse(saved)
        self.assertIsNone(admin.table_obj.inserted)

    def test_string_scores_are_coerced_not_crash(self):
        admin = FakeAdmin()
        result = {"eligibility_score": "75%", "difficulty_score": "6/10",
                  "recommendations": "Apply"}
        with patch.object(auth, "_get_admin_client", return_value=admin):
            saved = auth.save_tender_history("user-1", result)
        self.assertTrue(saved)
        row = admin.table_obj.inserted
        self.assertEqual(row["eligibility_score"], 75)
        self.assertEqual(row["difficulty_score"], 6)
        self.assertEqual(row["recommendations"], ["Apply"])


class TestLazyClients(unittest.TestCase):
    def test_missing_env_raises_clear_error_only_when_used(self):
        import os
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError) as ctx:
                auth._get_auth_client()
        self.assertIn("SUPABASE_URL", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
