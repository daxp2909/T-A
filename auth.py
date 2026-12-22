"""Supabase-backed auth and company/tender-history storage.

Clients are created lazily (see ``_get_auth_client`` / ``_get_admin_client``)
so importing this module never requires env vars to be configured — the old
code called ``create_client(None, None)`` at import time, crashing startup
with a cryptic error and making the module untestable without real keys.

A fresh auth client is created per auth operation: the previous code shared
one module-level client across all requests, and Supabase auth calls mutate
that client's session, so concurrent sign-ins could race. The admin
(service-role) client is stateless for table operations, so it is cached.
"""
import logging
import os

from supabase import create_client

logger = logging.getLogger(__name__)

_admin_client = None


def _require(name):
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(
            f"{name} is not set. Copy .env.example to .env and fill it in."
        )
    return value


def _get_auth_client():
    """Per-call client for sign_up/sign_in (never shared between requests)."""
    return create_client(_require("SUPABASE_URL"), _require("SUPABASE_KEY"))


def _get_admin_client():
    """Cached service-role client for table operations (bypasses RLS)."""
    global _admin_client
    if _admin_client is None:
        _admin_client = create_client(
            _require("SUPABASE_URL"), _require("SUPABASE_SERVICE_KEY"))
    return _admin_client


def _to_float(value, field):
    """Parse a numeric form field, tolerating commas (e.g. '5,00,000')."""
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be a number.") from None


def _to_int(value, field):
    """Parse an integer form field; '5.0' is fine, '5.5'/'abc' are not."""
    number = _to_float(value, field)
    if number != int(number):
        raise ValueError(f"{field} must be a whole number.")
    return int(number)


def _profile_row(user_id, email, company_data):
    """Build a company_profiles row, validating numeric fields."""
    turnover = _to_float(company_data.get("turnover") or 0, "Turnover")
    experience = _to_int(company_data.get("experience") or 0, "Experience")
    employees = _to_int(
        company_data.get("employee_count") or 0, "Employee count")
    for field_name, number in (
            ("Turnover", turnover),
            ("Experience", experience),
            ("Employee count", employees)):
        if number < 0:
            raise ValueError(f"{field_name} cannot be negative.")
    return {
        "user_id": str(user_id),
        "company_name": company_data.get("company_name", ""),
        "registration_number": company_data.get("registration_number", ""),
        "pan_number": company_data.get("pan_number", ""),
        "turnover": turnover,
        "experience": experience,
        "domain": company_data.get("domain", ""),
        "sub_domains": company_data.get("sub_domains", ""),
        "employee_count": employees,
        "certifications": company_data.get("certifications", ""),
        "address": company_data.get("address", ""),
        "phone": company_data.get("phone", ""),
        "company_email": email,
    }


def _delete_orphan_auth_user(user_id):
    """Best-effort removal of an auth user whose profile was never saved.

    Without this, a failed profile insert leaves an account that can log in
    but has no profile, and re-registering just says "already registered".
    """
    try:
        _get_admin_client().auth.admin.delete_user(str(user_id))
    except Exception:
        logger.exception(
            "Could not clean up orphaned auth user %s", user_id)


def register_user(email, password, company_data):
    try:
        auth_client = _get_auth_client()
        response = auth_client.auth.sign_up({
            "email": email,
            "password": password,
        })

        user = response.user
        if not user:
            return {"success": False,
                    "error": "Could not create account. Please try again."}

        try:
            insert_response = _get_admin_client().table(
                "company_profiles").insert(
                    _profile_row(user.id, email, company_data)).execute()
        except ValueError as exc:
            _delete_orphan_auth_user(user.id)
            return {"success": False, "error": str(exc)}

        if not insert_response.data:
            _delete_orphan_auth_user(user.id)
            return {
                "success": False,
                "error": ("Account created but profile could not be saved. "
                          "Please contact support."),
            }

        return {"success": True, "user": user}

    except Exception as exc:
        error_msg = str(exc)
        if "already registered" in error_msg:
            return {"success": False, "error": "already registered"}
        elif "password" in error_msg.lower():
            return {"success": False,
                    "error": "Password must be at least 6 characters."}
        elif "rate limit" in error_msg.lower():
            return {"success": False,
                    "error": ("Too many attempts. Please wait a few minutes "
                              "and try again.")}
        else:
            # Log details server-side; don't leak raw provider errors.
            logger.exception("Registration failed")
            return {"success": False,
                    "error": "Registration failed. Please try again later."}


def login_user(email, password):
    try:
        response = _get_auth_client().auth.sign_in_with_password({
            "email": email,
            "password": password,
        })
        if not response.user:
            return {"success": False,
                    "error": "Invalid email or password. Please try again."}
        return {"success": True, "user": response.user,
                "session": response.session}
    except Exception as exc:
        error_msg = str(exc).lower()
        if "invalid" in error_msg or "credentials" in error_msg:
            return {"success": False,
                    "error": "Invalid email or password. Please try again."}
        elif "email not confirmed" in error_msg:
            return {"success": False,
                    "error": "Please confirm your email before logging in."}
        else:
            logger.exception("Login failed")
            return {"success": False,
                    "error": "Login failed. Please try again."}


def get_company_profile(user_id):
    try:
        response = _get_admin_client().table("company_profiles") \
            .select("*") \
            .eq("user_id", user_id) \
            .execute()
        return response.data[0] if response.data else None
    except Exception:
        # A failure here is indistinguishable from "no profile" to callers;
        # at minimum make sure it shows up loudly in server logs.
        logger.exception("Error fetching profile")
        return None


def update_company_profile(user_id, company_data):
    try:
        row = _profile_row(user_id, None, company_data)
        row.pop("user_id")
        row.pop("company_email", None)
        response = _get_admin_client().table("company_profiles") \
            .update(row) \
            .eq("user_id", user_id) \
            .execute()
        if not response.data:
            return {"success": False,
                    "error": "Profile not found. Please complete registration "
                             "again or contact support."}
        return {"success": True}
    except ValueError as exc:
        return {"success": False, "error": str(exc)}
    except Exception:
        logger.exception("Error updating profile")
        return {"success": False,
                "error": "Update failed. Please try again later."}


def save_tender_history(user_id, result):
    """Persist one analysis. Returns False (and saves nothing) for failures.

    Previously: failed analyses (score-0 fallbacks) were saved as real
    history, score coercion errors were swallowed, and the caller claimed
    success regardless.
    """
    if not result or result.get("_analysis_failed"):
        return False
    try:
        from analyzer import _coerce_score

        recommendations = result.get("recommendations") or []
        if isinstance(recommendations, str):
            recommendations = [recommendations]
        _get_admin_client().table("tender_history").insert({
            "user_id": user_id,
            "project_name": result.get("project_name", "N/A"),
            "project_value": result.get("project_value", "N/A"),
            "location": result.get("location", "N/A"),
            "deadline": result.get("deadline", "N/A"),
            "required_turnover": result.get("required_turnover", "N/A"),
            "required_experience": result.get("required_experience", "N/A"),
            "eligibility_score": max(
                0, min(100, _coerce_score(result.get("eligibility_score")))),
            "difficulty_score": max(
                0, min(10, _coerce_score(result.get("difficulty_score")))),
            "summary": result.get("summary", ""),
            "recommendations": [str(r) for r in recommendations],
        }).execute()
        return True
    except Exception:
        logger.exception("Error saving history")
        return False


def get_tender_history(user_id):
    try:
        response = _get_admin_client().table("tender_history") \
            .select("*") \
            .eq("user_id", user_id) \
            .order("created_at", desc=True) \
            .execute()
        return response.data or []
    except Exception:
        logger.exception("Error fetching history")
        return []
