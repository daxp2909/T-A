import hmac
import logging
import os
import secrets

from flask import (Flask, abort, flash, redirect, render_template, request,
                   session, url_for)
import pdfplumber

from analyzer import analyze_tender
from auth import (get_company_profile, get_tender_history, login_user,
                  register_user, save_tender_history,
                  update_company_profile)

logger = logging.getLogger(__name__)

# Cap extracted PDF text. pdfplumber otherwise concatenates every page into
# memory with no bound (a huge/scanned PDF could exhaust a worker); the
# analyzer itself only consumes the first MAX_TENDER_CHARS characters.
MAX_EXTRACTED_CHARS = 20000
# Hard cap on request/upload size (Flask returns 413 above this).
MAX_UPLOAD_BYTES = 16 * 1024 * 1024

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES

# Session signing key comes from the environment. If SECRET_KEY is unset we
# fall back to a per-process random key with a loud warning: the app still
# boots and works (users simply re-login after a restart), instead of either
# crashing on deploy or silently trusting a previously hard-coded,
# publicly-known signing key. Set SECRET_KEY in the host's
# env vars for stable sessions across restarts/multiple workers.
app.secret_key = os.environ.get("SECRET_KEY") or os.environ.get(
    "FLASK_SECRET_KEY")
if not app.secret_key:
    app.secret_key = secrets.token_hex(32)
    logger.warning(
        "SECRET_KEY is not set; using a random per-process key. "
        "Sessions will not survive a restart. Set SECRET_KEY in the "
        "environment (see .env.example).")

# Harden the session cookie. HttpOnly/SameSite are safe defaults in all
# cases. Secure is opt-in via SESSION_COOKIE_SECURE=1 — set it once the
# deployment is served over HTTPS, otherwise browsers will refuse to send
# the cookie over plain HTTP and login will loop.
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get(
        "SESSION_COOKIE_SECURE", "").lower() in ("1", "true", "yes"),
)

# ─── CSRF protection ──────────────────────────────
# Lightweight token-in-session scheme (no extra dependency): a random token
# is stored in the signed, HttpOnly session cookie, rendered into every
# form, and verified with a constant-time comparison on every POST. This
# stops cross-site POSTs (e.g. silently rewriting a victim's profile).
_EXEMPT_POST_PATHS = set()


def _csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(32)
    return session["csrf_token"]


@app.context_processor
def inject_csrf_token():
    return {"csrf_token": _csrf_token()}


@app.before_request
def verify_csrf_token():
    if request.method != "POST":
        return None
    if request.path in _EXEMPT_POST_PATHS:
        return None
    expected = session.get("csrf_token", "")
    supplied = request.form.get("csrf_token", "")
    if not expected or not supplied or not hmac.compare_digest(
            str(expected), str(supplied)):
        abort(403)
    return None


# ─── Helpers ──────────────────────────────────────
def is_logged_in():
    return "user_id" in session


def _parse_non_negative_number(value, field):
    """Return float(value) >= 0, or raise ValueError with a friendly msg."""
    try:
        number = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be a number.") from None
    if number < 0:
        raise ValueError(f"{field} cannot be negative.")
    return number


def _parse_non_negative_int(value, field):
    number = _parse_non_negative_number(value, field)
    if number != int(number):
        raise ValueError(f"{field} must be a whole number.")
    return int(number)


def _company_form_data(form):
    """Raw company fields from a form (numeric conversion happens in auth)."""
    return {
        "company_name": form.get("company_name", ""),
        "registration_number": form.get("registration_number", ""),
        "pan_number": form.get("pan_number", ""),
        "turnover": form.get("turnover", 0),
        "experience": form.get("experience", 0),
        "domain": form.get("domain", ""),
        "sub_domains": form.get("sub_domains", ""),
        "employee_count": form.get("employee_count", 0),
        "certifications": form.get("certifications", ""),
        "address": form.get("address", ""),
        "phone": form.get("phone", ""),
    }


def _validate_company_numbers(data):
    """Raise ValueError if turnover/experience/employees are invalid."""
    _parse_non_negative_number(
        data.get("turnover") or 0, "Turnover")
    _parse_non_negative_int(
        data.get("experience") or 0, "Experience")
    _parse_non_negative_int(
        data.get("employee_count") or 0, "Employee count")


def _safe_score(value):
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


# ─── Public Pages ─────────────────────────────────
@app.route("/")
def index():
    return render_template("landing.html")


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/contact", methods=["GET", "POST"])
def contact():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        message = request.form.get("message", "").strip()
        if not name or not email or not message:
            flash("Please fill in your name, email and message.", "error")
            return render_template("contact.html")
        # NOTE: there is no mail backend wired up yet, so the message is
        # only logged server-side. This replaces the previous behaviour
        # (form submitted nowhere and the message silently vanished).
        logger.info("Contact message from %s <%s>: %s", name, email, message)
        flash("Thanks for reaching out — we'll get back to you soon.",
              "success")
        return redirect(url_for("contact"))
    return render_template("contact.html")


@app.route("/pricing")
def pricing():
    return render_template("pricing.html")


# ─── Auth Pages ───────────────────────────────────
@app.route("/register", methods=["GET", "POST"])
def register():
    if is_logged_in():
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip()
        # Do NOT .strip() passwords: surrounding spaces are significant.
        # (Previously both register and login stripped, so this is only
        # observable for passwords intentionally starting/ending in spaces.)
        password = request.form.get("password", "")

        if not email or not password:
            flash("Email and password are required.", "error")
            return render_template("register.html")

        if len(password) < 6:
            flash("Password must be at least 6 characters.", "error")
            return render_template("register.html")

        company_data = _company_form_data(request.form)
        try:
            _validate_company_numbers(company_data)
        except ValueError as exc:
            flash(str(exc), "error")
            return render_template("register.html")

        result = register_user(email, password, company_data)

        if result["success"]:
            flash("Registration successful! Please login.", "success")
            return redirect(url_for("login"))
        else:
            error = result["error"]
            if "already registered" in error.lower():
                flash("This email is already registered. "
                      "Please login instead.", "error")
                return redirect(url_for("login"))
            else:
                flash(error, "error")

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if is_logged_in():
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        if not email or not password:
            flash("Email and password are required.", "error")
            return render_template("login.html")

        result = login_user(email, password)

        if result["success"]:
            session["user_id"] = str(result["user"].id)
            session["user_email"] = result["user"].email
            # Rotate the CSRF token on privilege change.
            session["csrf_token"] = secrets.token_hex(32)
            return redirect(url_for("dashboard"))
        else:
            flash(result["error"], "error")

    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("index"))


# ─── Protected Pages ──────────────────────────────
@app.route("/dashboard")
def dashboard():
    if not is_logged_in():
        flash("Please login to access the dashboard.", "error")
        return redirect(url_for("login"))

    profile = get_company_profile(session["user_id"])
    history = get_tender_history(session["user_id"]) or []

    # Stats
    total_analyzed = len(history)
    last_tender = history[0] if history else None
    recent_history = history[:3]

    # Average eligibility score (NULL/non-numeric scores count as 0 rather
    # than crashing the page, which the previous .get(..., 0) allowed when
    # the DB value was None).
    avg_score = 0
    if history:
        avg_score = round(
            sum(_safe_score(r.get("eligibility_score")) for r in history)
            / len(history))

    return render_template("dashboard.html",
                           profile=profile,
                           email=session.get("user_email"),
                           total_analyzed=total_analyzed,
                           last_tender=last_tender,
                           recent_history=recent_history,
                           avg_score=avg_score)


@app.route("/analyze", methods=["GET", "POST"])
def analyze():
    if not is_logged_in():
        flash("Please login to analyze tenders.", "error")
        return redirect(url_for("login"))

    profile = get_company_profile(session["user_id"])
    result = None

    def render_form():
        return render_template("analyze.html", result=result,
                               profile=profile,
                               email=session.get("user_email"))

    if request.method == "POST":
        pdf_file = request.files.get("tender_pdf")

        if not pdf_file or pdf_file.filename == "":
            flash("Please upload a PDF file.", "error")
            return render_form()

        # Server-side file validation (the accept=".pdf" attribute in the
        # template is advisory only): extension + %PDF magic bytes.
        if not pdf_file.filename.lower().endswith(".pdf"):
            flash("Please upload a PDF file.", "error")
            return render_form()
        try:
            pdf_file.stream.seek(0)
            header = pdf_file.stream.read(5)
            pdf_file.stream.seek(0)
        except Exception:
            header = b""
        if header != b"%PDF-":
            flash("Please upload a valid PDF file.", "error")
            return render_form()

        # Use override values if provided otherwise use saved profile.
        # Note: compare against ""/None explicitly — the previous
        # `or`-chain treated a legitimate 0 turnover/experience as missing.
        def _pick(raw, fallback):
            return raw if raw not in (None, "") else fallback

        turnover_raw = _pick(
            request.form.get("override_turnover"),
            profile.get("turnover") if profile else None)
        experience_raw = _pick(
            request.form.get("override_experience"),
            profile.get("experience") if profile else None)
        domain = _pick(
            request.form.get("override_domain"),
            profile.get("domain") if profile else "") or ""
        certifications = profile.get("certifications", "") if profile else ""

        if turnover_raw in (None, "") or experience_raw in (None, ""):
            flash("Turnover and experience are required. "
                  "Please complete your profile first.", "error")
            return render_form()

        try:
            turnover = _parse_non_negative_number(turnover_raw, "Turnover")
            experience = _parse_non_negative_int(experience_raw, "Experience")
        except ValueError as exc:
            flash(str(exc), "error")
            return render_form()

        company = {
            "turnover": turnover,
            "experience": experience,
            "domain": domain,
            "certifications": certifications
        }

        try:
            # Extract text from PDF (bounded — see MAX_EXTRACTED_CHARS)
            text = ""
            with pdfplumber.open(pdf_file) as pdf:
                for page in pdf.pages:
                    text += page.extract_text() or ""
                    if len(text) >= MAX_EXTRACTED_CHARS:
                        text = text[:MAX_EXTRACTED_CHARS]
                        break

            if not text.strip():
                flash("Could not extract text from this PDF. Please make "
                      "sure it is not a scanned image.", "error")
                return render_form()

            # Analyze tender
            result = analyze_tender(text, company)

            # Persist only real analyses, and report the outcome honestly
            # (previously failures were saved and success always claimed).
            if result.get("_analysis_failed"):
                flash("Analysis could not be completed. "
                      "Please try again with a clearer PDF.", "error")
            elif save_tender_history(session["user_id"], result):
                flash("Tender analyzed and saved to history.", "success")
            else:
                flash("Tender analyzed, but it could not be saved to your "
                      "history.", "error")

        except Exception:
            # Log details server-side; never flash raw exception text.
            logger.exception("Error processing uploaded PDF")
            result = None
            flash("Error processing PDF. Please try a different file.",
                  "error")

    return render_form()


@app.route("/profile", methods=["GET", "POST"])
def profile():
    if not is_logged_in():
        flash("Please login to view your profile.", "error")
        return redirect(url_for("login"))

    if request.method == "POST":
        company_data = _company_form_data(request.form)
        try:
            _validate_company_numbers(company_data)
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("profile"))

        result = update_company_profile(session["user_id"], company_data)

        if result["success"]:
            flash("Profile updated successfully.", "success")
        else:
            flash(f"Update failed: {result['error']}", "error")
        return redirect(url_for("profile"))

    profile_data = get_company_profile(session["user_id"])
    return render_template("profile.html", profile=profile_data,
                           email=session.get("user_email"))


@app.route("/history")
def history():
    if not is_logged_in():
        flash("Please login to view your history.", "error")
        return redirect(url_for("login"))

    records = get_tender_history(session["user_id"]) or []
    return render_template("history.html", records=records,
                           email=session.get("user_email"))


@app.errorhandler(413)
def request_too_large(_error):
    flash("Uploaded file is too large. Please upload a PDF under 16 MB.",
          "error")
    return redirect(url_for("analyze"))


if __name__ == "__main__":
    # Honour the platform-assigned port ($PORT on Render/Heroku/Railway)
    # instead of hard-coding 8080; local default stays 8080 as before.
    port = int(os.environ.get("PORT", "8080"))
    app.run(host="0.0.0.0", port=port)
