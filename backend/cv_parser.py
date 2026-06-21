import os
import json
import pdfplumber
import docx
from llm_client import chat_with_retry

PROFILE_PATH = os.environ.get("PROFILE_PATH", "data/master_profile.json")

def extract_text(file_path: str, filename: str) -> str:
    ext = os.path.splitext(filename)[1].lower()
    text = ""
    if ext == '.pdf':
        with pdfplumber.open(file_path) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    text += page_text + "\n"
    elif ext == '.docx':
        doc = docx.Document(file_path)
        for para in doc.paragraphs:
            text += para.text + "\n"
    else:
        raise ValueError(f"Unsupported file type: {ext}")
    return text

def parse_master_profile(raw_text: str) -> dict:
    prompt = """
You are an expert Resume parser. Extract the candidate's profile from the following text and return it strictly as JSON matching this schema:
{
  "personal_info": {"full_name": "", "email": "", "phone": "", "location": "", "linkedin_url": "", "portfolio_url": ""},
  "professional_summary": "",
  "core_skills": [""],
  "technical_skills": {"category_name": [""]},
  "work_experience": [
    {"company": "", "title": "", "location": "", "start_date": "", "end_date": "", "is_current": true/false, "bullets": [""]}
  ],
  "education": [{"institution": "", "degree": "", "field": "", "start_date": "", "end_date": ""}],
  "certifications": [{"name": "", "issuer": "", "date": ""}],
  "projects": [{"name": "", "description": "", "tech_stack": [""], "bullets": [""]}]
}

CRITICAL RULES:
1. EXTRACT EVERY SINGLE JOB: You MUST extract ALL work experience entries, no matter how old or brief. Do not summarize, truncate, or skip any employers. If the resume has 7 jobs, your JSON must have 7 objects in the work_experience array.
2. If any field is missing in the resume, leave it as an empty string, empty array, or empty object as appropriate.
3. Do not invent information. Extract exactly what is written.

Resume Text:
""" + raw_text

    messages = [
        {"role": "system", "content": "You are a rigid JSON extraction API. Return ONLY valid JSON."},
        {"role": "user", "content": prompt}
    ]
    
    parsed_json = chat_with_retry(messages, temperature=0.1, model_alias="qwen")
    return parsed_json

from supabase_client import supabase_admin

def save_profile(user_id: str, profile_data: dict, profile_name: str = "default"):
    # UPSERT into master_profiles based on unique (user_id, profile_name) constraint
    data = {
        "user_id": user_id,
        "profile_name": profile_name,
        "profile_data": profile_data
    }
    supabase_admin.table('master_profiles').upsert(data, on_conflict='user_id,profile_name').execute()

def load_all_profiles(user_id: str) -> dict:
    response = supabase_admin.table('master_profiles').select('profile_name, profile_data').eq('user_id', user_id).execute()
    profiles = {}
    if response.data:
        for row in response.data:
            profiles[row["profile_name"]] = row["profile_data"]
    return profiles

def load_profile(user_id: str, profile_name: str = "default") -> dict:
    response = supabase_admin.table('master_profiles').select('profile_data').eq('user_id', user_id).eq('profile_name', profile_name).execute()
    if response.data:
        return response.data[0]["profile_data"]
    return None
