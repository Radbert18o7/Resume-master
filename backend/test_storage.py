import os
import sys
from supabase_store import supabase_admin

user_id = "f97746b0-038a-40ce-99fc-53132f1a9394"
job_id = "4ab3d1088a477fc863786c0d4723dd1b8ec2e3a0f630d9f076c54e040d047bbf"
path = f"{user_id}/{job_id}"

res = supabase_admin.storage.from_("resume-files").list(path)
print("Files in storage:", res)
