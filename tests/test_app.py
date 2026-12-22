"""Route-level tests for main.py.

Supabase (auth.py functions) and Groq (analyzer.analyze_tender) are mocked
at the ``main`` namespace, and pdfplumber is faked, so running these tests
never touches a real database or API.
"""
import io
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import main

CSRF = "test-csrf-token"
FAKE_USER = SimpleNamespace(id="user-1", email="a@b.com")
PROFILE = {"turnover": 500, "experience": 5, "domain": "Construction",
           "certifications": "ISO 9001"}


def login_session(client):
    with client.session_transaction() as sess:
        sess["user_id"] = "user-1"
        sess["user_email"] = "a@b.com"
        sess["csrf_token"] = CSRF


def pdf_upload(content=b"%PDF-1.4 fake", filename="tender.pdf"):
    return (io.BytesIO(content), filename)


class FakePdf:
    def __init__(self, text="Tender requires ISO certification. "
                             "Deadline 1 Jan 2027."):
        self.pages = [SimpleNamespace(extract_text=lambda: text)]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


GOOD_RESULT = {
    "project_name": "Road Project", "project_value": "Rs 10 Cr",
    "deadline": "1 Jan 2027", "location": "Ahmedabad",
    "tender_domain": "Construction", "required_turnover": "Rs 1 Cr",
    "required_experience": "5 years", "required_certifications": "ISO",
    "eligibility_score": 80, "difficulty_score": 5,
    "domain_match": "Strong Match", "domain_match_reason": "Same domain",
    "summary": "A road project.", "recommendations": ["Apply"],
    "_analysis_failed": False,
}


class Base(unittest.TestCase):
    def setUp(self):
        self.client = main.app.test_client()

    def post(self, path, data=None, **kw):
        # A real browser GETs the form first, which sets the session CSRF
        # token; mirror that here. (Direct assignment, not setdefault —
        # setdefault doesn't mark the Flask session as modified.)
        with self.client.session_transaction() as sess:
            sess["csrf_token"] = CSRF
        payload = {"csrf_token": CSRF}
        payload.update(data or {})
        return self.client.post(path, data=payload, **kw)


class TestAuthGuards(Base):
    def test_dashboard_redirects_when_logged_out(self):
        resp = self.client.get("/dashboard")
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/login", resp.headers["Location"])

    def test_analyze_redirects_when_logged_out(self):
        resp = self.client.get("/analyze")
        self.assertEqual(resp.status_code, 302)

    def test_post_without_csrf_is_403(self):
        # Login form endpoint must reject token-less POSTs (CSRF).
        resp = self.client.post("/login", data={
            "email": "a@b.com", "password": "secret1"})
        self.assertEqual(resp.status_code, 403)

    def test_logout_is_post_only(self):
        login_session(self.client)
        resp = self.client.get("/logout")
        self.assertEqual(resp.status_code, 405)

    def test_logout_post_clears_session(self):
        login_session(self.client)
        resp = self.post("/logout")
        self.assertEqual(resp.status_code, 302)
        with self.client.session_transaction() as sess:
            self.assertNotIn("user_id", sess)


class TestLoginRegister(Base):
    def test_login_success_sets_session(self):
        with patch.object(main, "login_user",
                          return_value={"success": True,
                                        "user": FAKE_USER}) as mock_login:
            resp = self.post("/login", data={
                "email": " a@b.com ", "password": "  spaced pass  "})
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/dashboard", resp.headers["Location"])
        # Email is trimmed, password is NOT (spaces are significant).
        self.assertEqual(mock_login.call_args[0], ("a@b.com", "  spaced pass  "))
        with self.client.session_transaction() as sess:
            self.assertEqual(sess["user_id"], "user-1")

    def test_login_failure_shows_error(self):
        with patch.object(main, "login_user", return_value={
                "success": False, "error": "Invalid email or password."}):
            resp = self.post("/login", data={
                "email": "a@b.com", "password": "wrongpass"})
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Invalid email or password.", resp.data)

    def test_register_rejects_negative_turnover_before_auth(self):
        with patch.object(main, "register_user") as mock_register:
            resp = self.post("/register", data={
                "email": "a@b.com", "password": "secret1",
                "turnover": "-5", "experience": "3"})
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"cannot be negative", resp.data)
        mock_register.assert_not_called()

    def test_register_rejects_non_integer_experience(self):
        with patch.object(main, "register_user") as mock_register:
            resp = self.post("/register", data={
                "email": "a@b.com", "password": "secret1",
                "turnover": "100", "experience": "5.5"})
        self.assertIn(b"whole number", resp.data)
        mock_register.assert_not_called()

    def test_register_success_redirects_to_login(self):
        with patch.object(main, "register_user",
                          return_value={"success": True,
                                        "user": FAKE_USER}):
            resp = self.post("/register", data={
                "email": "a@b.com", "password": "secret1",
                "turnover": "1,00,000", "experience": "5",
                "employee_count": "50"})
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/login", resp.headers["Location"])


class TestProfile(Base):
    def test_profile_rejects_fractional_experience(self):
        login_session(self.client)
        with patch.object(main, "update_company_profile") as mock_update:
            resp = self.post("/profile", data={"experience": "2.5"})
        self.assertEqual(resp.status_code, 302)  # redirect back with flash
        mock_update.assert_not_called()

    def test_profile_update_success(self):
        login_session(self.client)
        with patch.object(main, "update_company_profile",
                          return_value={"success": True}) as mock_update:
            resp = self.post("/profile", data={
                "turnover": "750", "experience": "7", "employee_count": "20"})
        self.assertEqual(resp.status_code, 302)
        mock_update.assert_called_once()


class TestDashboard(Base):
    def test_dashboard_tolerates_null_scores(self):
        login_session(self.client)
        history = [{"eligibility_score": None, "difficulty_score": 3,
                    "project_name": "P1", "location": "Ahmedabad",
                    "summary": None, "created_at": "2026-01-01T00:00:00"},
                   {"eligibility_score": 100, "difficulty_score": 7,
                    "project_name": "P2", "location": "Surat",
                    "summary": "A project.", "created_at": "2026-01-02T00:00:00"}]
        with patch.object(main, "get_company_profile", return_value=PROFILE), \
             patch.object(main, "get_tender_history", return_value=history):
            resp = self.client.get("/dashboard")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"50%", resp.data)  # (0 + 100) / 2


class TestAnalyze(Base):
    def setUp(self):
        super().setUp()
        login_session(self.client)

    def _post_analyze(self, data=None):
        payload = {"tender_pdf": pdf_upload()}
        payload.update(data or {})
        return self.post("/analyze", data=payload,
                         content_type="multipart/form-data")

    def test_missing_file_shows_error(self):
        with patch.object(main, "get_company_profile", return_value=PROFILE):
            resp = self.post("/analyze", data={},
                             content_type="multipart/form-data")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Please upload a PDF file.", resp.data)

    def test_non_pdf_extension_rejected(self):
        with patch.object(main, "get_company_profile", return_value=PROFILE):
            resp = self.post("/analyze",
                             data={"tender_pdf": pdf_upload(b"%PDF-1.4", "x.txt")},
                             content_type="multipart/form-data")
        self.assertIn(b"Please upload a PDF file.", resp.data)

    def test_pdf_extension_with_bad_magic_bytes_rejected(self):
        with patch.object(main, "get_company_profile", return_value=PROFILE):
            resp = self.post("/analyze",
                             data={"tender_pdf": pdf_upload(b"not a pdf", "x.pdf")},
                             content_type="multipart/form-data")
        self.assertIn(b"valid PDF file", resp.data)

    def test_success_saves_and_reports(self):
        with patch.object(main, "get_company_profile", return_value=PROFILE), \
             patch.object(main.pdfplumber, "open", return_value=FakePdf()), \
             patch.object(main, "analyze_tender",
                          return_value=dict(GOOD_RESULT)) as mock_analyze, \
             patch.object(main, "save_tender_history",
                          return_value=True) as mock_save:
            resp = self._post_analyze()
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"saved to history", resp.data)
        self.assertIn(b"80%", resp.data)
        mock_save.assert_called_once()
        company = mock_analyze.call_args[0][1]
        self.assertEqual(company["turnover"], 500.0)
        self.assertEqual(company["experience"], 5)

    def test_override_zero_is_accepted(self):
        # Regression: `request.form.get(...) or profile_value` treated a
        # legitimate 0 as "missing".
        with patch.object(main, "get_company_profile", return_value=PROFILE), \
             patch.object(main.pdfplumber, "open", return_value=FakePdf()), \
             patch.object(main, "analyze_tender",
                          return_value=dict(GOOD_RESULT)) as mock_analyze, \
             patch.object(main, "save_tender_history", return_value=True):
            resp = self._post_analyze(data={
                "override_turnover": "0", "override_experience": "0"})
        self.assertIn(b"saved to history", resp.data)
        company = mock_analyze.call_args[0][1]
        self.assertEqual(company["turnover"], 0.0)
        self.assertEqual(company["experience"], 0)

    def test_failed_analysis_is_not_saved(self):
        failed = dict(GOOD_RESULT, _analysis_failed=True,
                      eligibility_score=0, difficulty_score=0)
        with patch.object(main, "get_company_profile", return_value=PROFILE), \
             patch.object(main.pdfplumber, "open", return_value=FakePdf()), \
             patch.object(main, "analyze_tender", return_value=failed), \
             patch.object(main, "save_tender_history") as mock_save:
            resp = self._post_analyze()
        mock_save.assert_not_called()
        self.assertIn(b"could not be completed", resp.data)

    def test_save_failure_is_reported_honestly(self):
        with patch.object(main, "get_company_profile", return_value=PROFILE), \
             patch.object(main.pdfplumber, "open", return_value=FakePdf()), \
             patch.object(main, "analyze_tender",
                          return_value=dict(GOOD_RESULT)), \
             patch.object(main, "save_tender_history", return_value=False):
            resp = self._post_analyze()
        self.assertIn(b"could not be saved", resp.data)

    def test_empty_pdf_text_shows_error(self):
        with patch.object(main, "get_company_profile", return_value=PROFILE), \
             patch.object(main.pdfplumber, "open",
                          return_value=FakePdf(text="   ")):
            resp = self._post_analyze()
        self.assertIn(b"Could not extract text", resp.data)

    def test_invalid_override_numbers_show_error(self):
        with patch.object(main, "get_company_profile", return_value=PROFILE):
            resp = self._post_analyze(data={"override_turnover": "abc"})
        self.assertIn(b"must be a number", resp.data)


class TestContact(Base):
    def test_contact_post_with_csrf_redirects_with_flash(self):
        resp = self.post("/contact", data={
            "name": "Patel", "email": "a@b.com", "message": "Hello"})
        self.assertEqual(resp.status_code, 302)
        resp = self.client.get("/contact")
        self.assertIn(b"Thanks for reaching out", resp.data)

    def test_contact_post_without_csrf_is_403(self):
        resp = self.client.post("/contact", data={
            "name": "Patel", "email": "a@b.com", "message": "Hello"})
        self.assertEqual(resp.status_code, 403)


class TestPublicPages(Base):
    def test_public_pages_render(self):
        for path in ["/", "/about", "/contact", "/pricing",
                     "/login", "/register"]:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)


if __name__ == "__main__":
    unittest.main()
