from flask import Flask, render_template, request, session, redirect, url_for, flash
import pdfplumber
import os
from analyzer import analyze_tender
from auth import (register_user, login_user, get_company_profile,
                  update_company_profile, save_tender_history, get_tender_history)

app = Flask(__name__)
app.secret_key = "tender-ai-secret-123"

# ─── Helper ───────────────────────────────────────
def is_logged_in():
    return "user_id" in session

# ─── Public Pages ─────────────────────────────────
@app.route("/")
def index():
    return render_template("landing.html")

@app.route("/about")
def about():
    return render_template("about.html")

@app.route("/contact")
def contact():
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
        password = request.form.get("password", "").strip()

        if not email or not password:
            flash("Email and password are required.", "error")
            return render_template("register.html")

        if len(password) < 6:
            flash("Password must be at least 6 characters.", "error")
            return render_template("register.html")

        company_data = {
            "company_name": request.form.get("company_name", ""),
            "registration_number": request.form.get("registration_number", ""),
            "pan_number": request.form.get("pan_number", ""),
            "turnover": request.form.get("turnover", 0),
            "experience": request.form.get("experience", 0),
            "domain": request.form.get("domain", ""),
            "sub_domains": request.form.get("sub_domains", ""),
            "employee_count": request.form.get("employee_count", 0),
            "certifications": request.form.get("certifications", ""),
            "address": request.form.get("address", ""),
            "phone": request.form.get("phone", ""),
        }

        result = register_user(email, password, company_data)

        if result["success"]:
            flash("Registration successful! Please login.", "success")
            return redirect(url_for("login"))
        else:
            error = result["error"]
            if "already registered" in error.lower():
                flash("This email is already registered. Redirecting to login...", "error")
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
        password = request.form.get("password", "").strip()

        if not email or not password:
            flash("Email and password are required.", "error")
            return render_template("login.html")

        result = login_user(email, password)

        if result["success"]:
            session["user_id"] = str(result["user"].id)
            session["user_email"] = result["user"].email
            flash("Welcome back!", "success")
            return redirect(url_for("dashboard"))
        else:
            flash(result["error"], "error")

    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("index"))

# ─── Protected Pages ──────────────────────────────
@app.route("/dashboard", methods=["GET", "POST"])
def dashboard():
    if not is_logged_in():
        flash("Please login to access the dashboard.", "error")
        return redirect(url_for("login"))

    profile = get_company_profile(session["user_id"])
    result = None
    error = None

    if request.method == "POST":
        pdf_file = request.files.get("tender_pdf")

        if not pdf_file or pdf_file.filename == "":
            flash("Please upload a PDF file.", "error")
            return render_template("dashboard.html", result=None, profile=profile, email=session.get("user_email"))

        # Use override values if provided otherwise use saved profile
        turnover = request.form.get("override_turnover") or (profile.get("turnover") if profile else None)
        experience = request.form.get("override_experience") or (profile.get("experience") if profile else None)
        domain = request.form.get("override_domain") or (profile.get("domain") if profile else "")
        certifications = profile.get("certifications", "") if profile else ""

        if not turnover or not experience:
            flash("Turnover and experience are required.", "error")
            return render_template("dashboard.html", result=None, profile=profile, email=session.get("user_email"))

        company = {
            "turnover": turnover,
            "experience": experience,
            "domain": domain,
            "certifications": certifications
        }

        try:
            # Extract text from PDF
            text = ""
            with pdfplumber.open(pdf_file) as pdf:
                for page in pdf.pages:
                    text += page.extract_text() or ""

            if not text.strip():
                flash("Could not extract text from PDF. Make sure it is not a scanned image.", "error")
                return render_template("dashboard.html", result=None, profile=profile, email=session.get("user_email"))

            # Analyze tender
            result = analyze_tender(text, company)

            # Save to history
            save_tender_history(session["user_id"], result)
            flash("Tender analyzed and saved to history.", "success")

        except Exception as e:
            flash(f"Error processing PDF: {str(e)}", "error")

    return render_template("dashboard.html", result=result, profile=profile, email=session.get("user_email"))

@app.route("/profile", methods=["GET", "POST"])
def profile():
    if not is_logged_in():
        flash("Please login to view your profile.", "error")
        return redirect(url_for("login"))

    profile_data = get_company_profile(session["user_id"])

    if request.method == "POST":
        company_data = {
            "company_name": request.form.get("company_name", ""),
            "registration_number": request.form.get("registration_number", ""),
            "pan_number": request.form.get("pan_number", ""),
            "turnover": request.form.get("turnover", 0),
            "experience": request.form.get("experience", 0),
            "domain": request.form.get("domain", ""),
            "sub_domains": request.form.get("sub_domains", ""),
            "employee_count": request.form.get("employee_count", 0),
            "certifications": request.form.get("certifications", ""),
            "address": request.form.get("address", ""),
            "phone": request.form.get("phone", ""),
        }

        result = update_company_profile(session["user_id"], company_data)

        if result["success"]:
            flash("Profile updated successfully.", "success")
            return redirect(url_for("profile"))
        else:
            flash(f"Update failed: {result['error']}", "error")
            return redirect(url_for("profile"))

    profile_data = get_company_profile(session["user_id"])
    return render_template("profile.html", profile=profile_data, email=session.get("user_email"))

@app.route("/history")
def history():
    if not is_logged_in():
        flash("Please login to view your history.", "error")
        return redirect(url_for("login"))

    records = get_tender_history(session["user_id"])

    return render_template("history.html", records=records, email=session.get("user_email"))

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)