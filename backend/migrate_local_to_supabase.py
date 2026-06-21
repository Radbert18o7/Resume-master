import os
import json
import sys
sys.path.append(os.path.abspath(os.path.dirname(__file__)))
from supabase_client import supabase_admin

def run_migration():
    print("Starting local file migration to Supabase Storage...")
    # Get the admin user to attach the files to
    res = supabase_admin.table('profiles').select('id').limit(1).execute()
    if not res.data:
        print("Error: No users found in database to attach files to. Please create your admin account first!")
        return
        
    user_id = res.data[0]['id']
    print(f"Assigning files to user ID: {user_id}")
    
    outputs_dir = "outputs"
    if not os.path.exists(outputs_dir):
        print("No 'outputs' directory found. Nothing to migrate.")
        return
        
    upload_count = 0
    for root, dirs, files in os.walk(outputs_dir):
        parts = root.replace("\\", "/").split("/")
        if len(parts) == 2:
            folder_name = parts[1]
            if "_" in folder_name:
                # folder format: {job_id}_{company_slug}
                job_id = folder_name.split("_", 1)[0]
                for file in files:
                    file_path = os.path.join(root, file)
                    storage_path = f"{user_id}/{job_id}/{file}"
                    print(f"  Uploading {file} -> {storage_path}...")
                    with open(file_path, 'rb') as f:
                        try:
                            supabase_admin.storage.from_("resume-files").upload(
                                file=f,
                                path=storage_path,
                                file_options={"upsert": "true"}
                            )
                            upload_count += 1
                        except Exception as e:
                            print(f"  Failed to upload {file}: {e}")
                            
    print(f"Migration complete! Successfully uploaded {upload_count} files.")

if __name__ == "__main__":
    run_migration()
