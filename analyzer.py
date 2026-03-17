import google.generativeai as genai
import os
import json

genai.configure(api_key=os.environ["GEMINI_API_KEY"])
model = genai.GenerativeModel("gemini-2.5-flash")

def analyze_tender(tender_text, company):
    prompt = f"""
You are a tender analysis expert.

Analyze this tender document and return a JSON response only. No extra text, no markdown, no backticks.

TENDER TEXT:
{tender_text[:3000]}

COMPANY PROFILE:
- Annual Turnover: {company['turnover']} lakhs
- Years of Experience: {company['experience']} years
- Certifications: {company['certifications']}

Return this exact JSON format:
{{
  "project_name": "...",
  "project_value": "...",
  "deadline": "...",
  "location": "...",
  "required_turnover": "...",
  "required_experience": "...",
  "eligibility_score": 75,
  "difficulty_score": 6,
  "summary": "2-3 line summary of the tender",
  "recommendations": [
    "Recommendation 1",
    "Recommendation 2",
    "Recommendation 3"
  ]
}}
"""
    response = model.generate_content(prompt)

    raw = response.text.strip()
    raw = raw.replace("```json", "").replace("```", "").strip()

    try:
        return json.loads(raw)
    except:
        return {
            "project_name": "Could not parse",
            "project_value": "N/A",
            "deadline": "N/A",
            "location": "N/A",
            "required_turnover": "N/A",
            "required_experience": "N/A",
            "eligibility_score": 0,
            "difficulty_score": 0,
            "summary": "Error analyzing tender. Please try again with a clearer PDF.",
            "recommendations": [
                "Upload a text-based PDF instead of a scanned one",
                "Make sure the PDF is not password protected",
                "Try again with a smaller PDF"
            ]
        }