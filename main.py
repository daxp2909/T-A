from flask import Flask, render_template, request
import pdfplumber
import os
from analyzer import analyze_tender

app = Flask(__name__)
app.secret_key = "tender-ai-secret-123"

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/upload", methods=["POST"])
def upload():
    pdf_file = request.files.get("tender_pdf")

    company = {
        "turnover": request.form.get("turnover"),
        "experience": request.form.get("experience"),
        "certifications": request.form.get("certifications")
    }

    text = ""
    with pdfplumber.open(pdf_file) as pdf:
        for page in pdf.pages:
            text += page.extract_text() or ""

    result = analyze_tender(text, company)

    return render_template("result.html", result=result)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)