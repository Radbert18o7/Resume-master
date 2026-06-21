import json, asyncio, uuid
from dotenv import load_dotenv
load_dotenv()
from supabase_store import supabase_admin
from main import get_my_profile_stats

user_id = 'f97746b0-038a-40ce-99fc-53132f1a9394'
job_id = str(uuid.uuid4())

# insert a dummy run
supabase_admin.table('tailoring_runs').insert({
    "user_id": user_id,
    "job_id": job_id,
    "profile_name": "default"
}).execute()

# now "generate interview prep" for it
supabase_admin.table('tailoring_runs').update({
    "interview_prep_storage_path": f"{job_id}/interview_prep.docx"
}).eq("job_id", job_id).execute()

print(get_my_profile_stats({"id": user_id}))
