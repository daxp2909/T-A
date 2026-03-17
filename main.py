from flask import Flask, render_template, request, session, redirect, url_for, flash
import pdfplumber
import os
from analyzer import analyze_tender
from auth import register_user, login_user, get_company_profile, save_tender_history, get_tender_history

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
        email = request.form.get("email")
        password = request.form.get("password")
        
        company_data = {
            "company_name": request.form.get("company_name"),
            "registration_number": request.form.get("registration_number"),
            "turnover": request.form.get("turnover"),
            "experience": request.form.get("experience"),
            "certifications": request.form.get("certifications"),
            "address": request.form.get("address"),
            "phone": request.form.get("phone"),
            "company_email": email
        }
        
        result = register_user(email, password, company_data)
        
        if result["success"]:
            flash("Registration successful! Please login.", "success")
            return redirect(url_for("login"))
        else:
            flash(f"Registration failed: {result['error']}", "error")
    
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if is_logged_in():
        return redirect(url_for("dashboard"))
    
    if request.method == "POST":
        email = request.form.get("email")
        password = request.form.get("password")
        
        result = login_user(email, password)
        
        if result["success"]:
            session["user_id"] = str(result["user"].id)
            session["user_email"] = result["user"].email
            return redirect(url_for("dashboard"))
        else:
            flash("Invalid email or password.", "error")
    
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))

# ─── Protected Pages ──────────────────────────────
@app.route("/dashboard", methods=["GET", "POST"])
def dashboard():
    if not is_logged_in():
        return redirect(url_for("login"))
    
    profile = get_company_profile(session["user_id"])
    result = None
    
    if request.method == "POST":
        pdf_file = request.files.get("tender_pdf")
        
        # Use company profile data automatically
        company = {
            "turnover": profile.get("turnover") if profile else request.form.get("turnover"),
            "experience": profile.get("experience") if profile else request.form.get("experience"),
            "certifications": profile.get("certifications") if profile else ""
        }
        
        # Extract text from PDF
        text = ""
        with pdfplumber.open(pdf_file) as pdf:
            for page in pdf.pages:
                text += page.extract_text() or ""
        
        # Analyze tender
        result = analyze_tender(text, company)
        
        # Save to history
        save_tender_history(session["user_id"], result)
    
    return render_template("dashboard.html", result=result, profile=profile, email=session.get("user_email"))

@app.route("/profile", methods=["GET", "POST"])
def profile():
    if not is_logged_in():
        return redirect(url_for("login"))
    
    profile = get_company_profile(session["user_id"])
    
    return render_template("profile.html", profile=profile, email=session.get("user_email"))

@app.route("/history")
def history():
    if not is_logged_in():
        return redirect(url_for("login"))
    
    records = get_tender_history(session["user_id"])
    
    return render_template("history.html", records=records, email=session.get("user_email"))

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)