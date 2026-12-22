"""Tests for analyzer.py with a fake Groq client (no network/keys)."""
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import analyzer

COMPANY = {"turnover": 500, "experience": 5, "domain": "Construction",
           "certifications": "ISO 9001"}


def fake_client_returning(content):
    message = SimpleNamespace(content=content)
    choice = SimpleNamespace(message=message)
    response = SimpleNamespace(choices=[choice])
    create = lambda **kw: response  # noqa: E731
    return SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


def payload(**overrides):
    data = {
        "project_name": "Road Project", "project_value": "Rs 10 Cr",
        "deadline": "1 Jan 2027", "location": "Ahmedabad",
        "tender_domain": "Construction",
        "required_turnover": "Rs 1 Cr", "required_experience": "5 years",
        "required_certifications": "ISO",
        "eligibility_score": 75, "difficulty_score": 6,
        "domain_match": "Strong Match",
        "domain_match_reason": "Same domain",
        "summary": "A road project.",
        "recommendations": ["Apply soon"],
    }
    data.update(overrides)
    return json.dumps(data)


class TestAnalyzeTender(unittest.TestCase):
    def analyze(self, content):
        with patch.object(analyzer, "_get_client",
                          return_value=fake_client_returning(content)):
            return analyzer.analyze_tender("tender text...", COMPANY)

    def test_parses_plain_json(self):
        result = self.analyze(payload())
        self.assertFalse(result["_analysis_failed"])
        self.assertEqual(result["eligibility_score"], 75)
        self.assertEqual(result["difficulty_score"], 6)
        self.assertEqual(result["recommendations"], ["Apply soon"])

    def test_parses_fenced_json_with_prose(self):
        content = "Here is the result:\n```json\n" + payload() + "\n```"
        result = self.analyze(content)
        self.assertFalse(result["_analysis_failed"])
        self.assertEqual(result["project_name"], "Road Project")

    def test_coerces_string_scores_and_clamps_ranges(self):
        result = self.analyze(payload(eligibility_score="140%",
                                       difficulty_score="9/10"))
        self.assertEqual(result["eligibility_score"], 100)
        self.assertEqual(result["difficulty_score"], 9)

    def test_string_recommendations_wrapped_in_list(self):
        result = self.analyze(payload(recommendations="Apply soon"))
        self.assertEqual(result["recommendations"], ["Apply soon"])

    def test_missing_fields_default_to_empty(self):
        result = self.analyze(json.dumps({"eligibility_score": 10}))
        self.assertEqual(result["project_name"], "")
        self.assertEqual(result["difficulty_score"], 0)

    def test_invalid_json_returns_failed_result_without_leaking(self):
        result = self.analyze("not json at all")
        self.assertTrue(result["_analysis_failed"])
        self.assertEqual(result["eligibility_score"], 0)

    def test_missing_company_keys_do_not_raise(self):
        with patch.object(analyzer, "_get_client",
                          return_value=fake_client_returning(payload())):
            result = analyzer.analyze_tender("text", {})  # no KeyError
        self.assertFalse(result["_analysis_failed"])

    def test_missing_api_key_returns_failed_result_not_crash(self):
        with patch.dict(os.environ, {}, clear=True), \
             patch.object(analyzer, "_client", None):
            result = analyzer.analyze_tender("text", COMPANY)
        self.assertTrue(result["_analysis_failed"])
        # Internal error details must not be echoed to users.
        self.assertNotIn("GROQ_API_KEY", result["summary"])

    def test_import_does_not_require_api_key(self):
        # Importing the module (already done above) must not raise even
        # with no key configured — regression for the old import-time
        # os.environ["GROQ_API_KEY"] crash.
        self.assertTrue(hasattr(analyzer, "analyze_tender"))


if __name__ == "__main__":
    unittest.main()
