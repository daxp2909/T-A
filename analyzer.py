import google.generativeai as genai
import os
import json

genai.configure(api_key=os.environ["GEMINI_API_KEY"])
model = genai.GenerativeModel("gemini-2.5-flash")

def analyze_tender(tender_text, company):
    prompt = f"""
You are an expert tender analysis system for Indian government and private tenders.

Analyze the tender document and company profile below. Return ONLY a valid JSON object. No extra text, no markdown, no backticks.

TENDER DOCUMENT:
{tender_text[:4000]}

COMPANY PROFILE:
- Annual Turnover: {company['turnover']} Lakhs
- Years of Experience: {company['experience']} years
- Primary Domain: {company['domain']}
- Certifications: {company['certifications']}

INSTRUCTIONS:
1. Extract all key tender details
2. Identify the tender's domain/sector
3. Compare company domain with tender domain and give a match rating
4. Calculate eligibility score (0-100) based on turnover, experience and domain match
5. Calculate difficulty score (1-10) based on project value, competition and requirements
6. Give 3 specific actionable recommendations

Return this exact JSON format with no deviations:
{{
  "project_name": "full project name from tender",
  "project_value": "value in INR with units",
  "deadline": "submission deadline date",
  "location": "project location",
  "tender_domain": "domain/sector of this tender",
  "required_turnover": "minimum turnover required",
  "required_experience": "minimum experience required",
  "required_certifications": "certifications required if any",
  "eligibility_score": 75,
  "difficulty_score": 6,
  "domain_match": "Strong Match or Partial Match or No Match",
  "domain_match_reason": "one line explanation of why domain matches or not",
  "summary": "3-4 line plain english summary of what this tender is about and key requirements",
  "recommendations": [
    "Specific recommendation 1 based on gaps found",
    "Specific recommendation 2 based on gaps found",
    "Specific recommendation 3 based on gaps found"
  ]
}}
"""

    try:
        response = model.generate_content(prompt)
        raw = response.text.strip()

        # Clean response
        raw = raw.replace("```json", "").replace("```", "").strip()

        # Find JSON object in response
        start = raw.find("{")
        end = raw.rfind("}") + 1
        if start != -1 and end != 0:
            raw = raw[start:end]

        return json.loads(raw)

    except json.JSONDecodeError:
        return {
            "project_name": "Could not parse tender",
            "project_value": "N/A",
            "deadline": "N/A",
            "location": "N/A",
            "tender_domain": "N/A",
            "required_turnover": "N/A",
            "required_experience": "N/A",
            "required_certifications": "N/A",
            "eligibility_score": 0,
            "difficulty_score": 0,
            "domain_match": "N/A",
            "domain_match_reason": "Could not analyze tender document",
            "summary": "Error parsing tender response. Please try again with a clearer PDF.",
            "recommendations": [
                "Make sure the PDF is text-based and not a scanned image",
                "Try a smaller PDF with fewer pages",
                "Make sure the PDF is not password protected"
            ]
        }
    except Exception as e:
        return {
            "project_name": "Analysis failed",
            "project_value": "N/A",
            "deadline": "N/A",
            "location": "N/A",
            "tender_domain": "N/A",
            "required_turnover": "N/A",
            "required_experience": "N/A",
            "required_certifications": "N/A",
            "eligibility_score": 0,
            "difficulty_score": 0,
            "domain_match": "N/A",
            "domain_match_reason": "Analysis could not be completed",
            "summary": f"Error during analysis: {str(e)}",
            "recommendations": [
                "Please try again",
                "Check your internet connection",
                "Contact support if problem persists"
            ]
        }
