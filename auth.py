from supabase import create_client
import os

# Regular client for auth operations
supabase = create_client(
    os.environ.get("SUPABASE_URL"),
    os.environ.get("SUPABASE_KEY")
)

# Service client for database operations (bypasses RLS safely)
supabase_admin = create_client(
    os.environ.get("SUPABASE_URL"),
    os.environ.get("SUPABASE_SERVICE_KEY")
)

def register_user(email, password, company_data):
    try:
        # Register user with Supabase Auth
        response = supabase.auth.sign_up({
            "email": email,
            "password": password
        })

        user = response.user

        if not user:
            return {"success": False, "error": "Could not create account. Please try again."}

        # Save company profile using admin client to bypass RLS timing issue
        insert_response = supabase_admin.table("company_profiles").insert({
            "user_id": str(user.id),
            "company_name": company_data.get("company_name", ""),
            "registration_number": company_data.get("registration_number", ""),
            "pan_number": company_data.get("pan_number", ""),
            "turnover": float(company_data.get("turnover") or 0),
            "experience": int(company_data.get("experience") or 0),
            "domain": company_data.get("domain", ""),
            "sub_domains": company_data.get("sub_domains", ""),
            "employee_count": int(company_data.get("employee_count") or 0),
            "certifications": company_data.get("certifications", ""),
            "address": company_data.get("address", ""),
            "phone": company_data.get("phone", ""),
            "company_email": email
        }).execute()

        if not insert_response.data:
            return {"success": False, "error": "Account created but profile could not be saved. Please contact support."}

        return {"success": True, "user": user}

    except Exception as e:
        error_msg = str(e)
        if "already registered" in error_msg:
            return {"success": False, "error": "already registered"}
        elif "password" in error_msg.lower():
            return {"success": False, "error": "Password must be at least 6 characters."}
        elif "rate limit" in error_msg.lower():
            return {"success": False, "error": "Too many attempts. Please wait a few minutes and try again."}
        else:
            return {"success": False, "error": f"Registration failed: {error_msg}"}

def login_user(email, password):
    try:
        response = supabase.auth.sign_in_with_password({
            "email": email,
            "password": password
        })
        return {"success": True, "user": response.user, "session": response.session}
    except Exception as e:
        error_msg = str(e)
        if "invalid" in error_msg.lower() or "credentials" in error_msg.lower():
            return {"success": False, "error": "Invalid email or password. Please try again."}
        elif "email not confirmed" in error_msg.lower():
            return {"success": False, "error": "Please confirm your email before logging in."}
        else:
            return {"success": False, "error": "Login failed. Please try again."}

def get_company_profile(user_id):
    try:
        response = supabase_admin.table("company_profiles")\
            .select("*")\
            .eq("user_id", user_id)\
            .execute()
        return response.data[0] if response.data else None
    except Exception as e:
        print(f"Error fetching profile: {e}")
        return None

def update_company_profile(user_id, company_data):
    try:
        response = supabase_admin.table("company_profiles")\
            .update({
                "company_name": company_data.get("company_name", ""),
                "registration_number": company_data.get("registration_number", ""),
                "pan_number": company_data.get("pan_number", ""),
                "turnover": float(company_data.get("turnover") or 0),
                "experience": int(company_data.get("experience") or 0),
                "domain": company_data.get("domain", ""),
                "sub_domains": company_data.get("sub_domains", ""),
                "employee_count": int(company_data.get("employee_count") or 0),
                "certifications": company_data.get("certifications", ""),
                "address": company_data.get("address", ""),
                "phone": company_data.get("phone", ""),
            })\
            .eq("user_id", user_id)\
            .execute()
        return {"success": True}
    except Exception as e:
        return {"success": False, "error": str(e)}

def save_tender_history(user_id, result):
    try:
        supabase_admin.table("tender_history").insert({
            "user_id": user_id,
            "project_name": result.get("project_name", "N/A"),
            "project_value": result.get("project_value", "N/A"),
            "location": result.get("location", "N/A"),
            "deadline": result.get("deadline", "N/A"),
            "required_turnover": result.get("required_turnover", "N/A"),
            "required_experience": result.get("required_experience", "N/A"),
            "eligibility_score": int(result.get("eligibility_score") or 0),
            "difficulty_score": int(result.get("difficulty_score") or 0),
            "summary": result.get("summary", ""),
            "recommendations": result.get("recommendations", [])
        }).execute()
        return True
    except Exception as e:
        print(f"Error saving history: {e}")
        return False

def get_tender_history(user_id):
    try:
        response = supabase_admin.table("tender_history")\
            .select("*")\
            .eq("user_id", user_id)\
            .order("created_at", desc=True)\
            .execute()
        return response.data
    except Exception as e:
        print(f"Error fetching history: {e}")
        return []
