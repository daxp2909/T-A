from supabase import create_client
import os

supabase = create_client(
    os.environ.get("SUPABASE_URL"),
    os.environ.get("SUPABASE_KEY")
)

def register_user(email, password, company_data):
    try:
        # Register user with Supabase Auth
        response = supabase.auth.sign_up({
            "email": email,
            "password": password
        })
        
        user = response.user
        
        if user:
            # Save company profile
            supabase.table("company_profiles").insert({
                "user_id": str(user.id),
                "company_name": company_data.get("company_name"),
                "registration_number": company_data.get("registration_number"),
                "turnover": company_data.get("turnover"),
                "experience": company_data.get("experience"),
                "certifications": company_data.get("certifications"),
                "address": company_data.get("address"),
                "phone": company_data.get("phone"),
                "company_email": company_data.get("company_email")
            }).execute()
            
        return {"success": True, "user": user}
    except Exception as e:
        return {"success": False, "error": str(e)}

def login_user(email, password):
    try:
        response = supabase.auth.sign_in_with_password({
            "email": email,
            "password": password
        })
        return {"success": True, "user": response.user, "session": response.session}
    except Exception as e:
        return {"success": False, "error": str(e)}

def get_company_profile(user_id):
    try:
        response = supabase.table("company_profiles")\
            .select("*")\
            .eq("user_id", user_id)\
            .execute()
        return response.data[0] if response.data else None
    except:
        return None

def save_tender_history(user_id, result):
    try:
        supabase.table("tender_history").insert({
            "user_id": user_id,
            "project_name": result.get("project_name"),
            "project_value": result.get("project_value"),
            "location": result.get("location"),
            "deadline": result.get("deadline"),
            "required_turnover": result.get("required_turnover"),
            "required_experience": result.get("required_experience"),
            "eligibility_score": result.get("eligibility_score"),
            "difficulty_score": result.get("difficulty_score"),
            "summary": result.get("summary"),
            "recommendations": result.get("recommendations")
        }).execute()
        return True
    except:
        return False

def get_tender_history(user_id):
    try:
        response = supabase.table("tender_history")\
            .select("*")\
            .eq("user_id", user_id)\
            .order("created_at", desc=True)\
            .execute()
        return response.data
    except:
        return []