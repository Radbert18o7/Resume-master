import os
from dotenv import load_dotenv
load_dotenv()
from supabase_store import supabase_admin
import json

res = supabase_admin.table('tailoring_runs').select('*').limit(1).execute()
print(res)
