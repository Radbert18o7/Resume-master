from typing import List, Optional
from models import Job
from supabase_client import supabase_admin

def save_job(user_id: str, job: Job):
    job_data = job.model_dump()
    job_data["user_id"] = user_id
    # Supabase allows upsert by unique constraint.
    # The schema has a UNIQUE(user_id, url) constraint.
    supabase_admin.table('jobs').upsert(job_data, on_conflict='user_id,url').execute()

def get_all_jobs(user_id: str) -> List[dict]:
    response = supabase_admin.table('jobs').select('*').eq('user_id', user_id).order('captured_at', desc=True).execute()
    return response.data

def get_job_by_id(user_id: str, job_id: str) -> Optional[dict]:
    response = supabase_admin.table('jobs').select('*').eq('user_id', user_id).eq('job_id', job_id).execute()
    if response.data:
        return response.data[0]
    return None

def get_job_by_title_and_company(user_id: str, title: str, company: str) -> Optional[dict]:
    response = supabase_admin.table('jobs').select('*').eq('user_id', user_id).eq('title', title).eq('company', company).execute()
    if response.data:
        return response.data[0]
    return None

def delete_job(user_id: str, job_id: str) -> bool:
    response = supabase_admin.table('jobs').delete().eq('user_id', user_id).eq('job_id', job_id).execute()
    # supabase-py v2 returns the deleted rows in response.data
    return len(response.data) > 0

def update_job_status(user_id: str, job_id: str, new_status: str) -> bool:
    response = supabase_admin.table('jobs').update({"status": new_status}).eq('user_id', user_id).eq('job_id', job_id).execute()
    return len(response.data) > 0

import os

import mimetypes

def upload_file(user_id: str, job_id: str, file_path: str, filename: str):
    """Uploads a local file to Supabase Storage."""
    path_on_storage = f"{user_id}/{job_id}/{filename}"
    
    # Determine the content type based on the filename
    content_type, _ = mimetypes.guess_type(filename)
    if not content_type:
        content_type = "application/octet-stream"
        
    with open(file_path, 'rb') as f:
        # Supabase storage upload
        supabase_admin.storage.from_("resume-files").upload(
            file=f,
            path=path_on_storage,
            file_options={"cache-control": "3600", "upsert": "true", "content-type": content_type}
        )
    return path_on_storage

def list_job_files(user_id: str, job_id: str) -> List[str]:
    """Lists files for a specific job in Supabase Storage."""
    path_on_storage = f"{user_id}/{job_id}"
    try:
        response = supabase_admin.storage.from_("resume-files").list(path_on_storage)
        if isinstance(response, list):
            return [file['name'] for file in response if file['name'] != '.emptyFolderPlaceholder']
    except Exception:
        pass
    return []

def create_signed_url(user_id: str, job_id: str, filename: str) -> str:
    """Creates a signed URL for secure download."""
    path_on_storage = f"{user_id}/{job_id}/{filename}"
    response = supabase_admin.storage.from_("resume-files").create_signed_url(
        path_on_storage, 60, {"download": True}
    )
    return response.get('signedURL', '') if isinstance(response, dict) else response

def get_match_report(user_id: str, job_id: str) -> Optional[dict]:
    """Downloads and parses match_report.json from Storage."""
    path_on_storage = f"{user_id}/{job_id}/match_report.json"
    try:
        response = supabase_admin.storage.from_("resume-files").download(path_on_storage)
        import json
        return json.loads(response.decode("utf-8"))
    except Exception:
        return None

def get_all_user_reports(user_id: str) -> List[dict]:
    """Fetches all match reports for analytics."""
    reports = []
    try:
        # List all job folders
        job_folders = supabase_admin.storage.from_("resume-files").list(f"{user_id}")
        if isinstance(job_folders, list):
            for folder in job_folders:
                job_id = folder.get('name')
                if job_id and job_id != '.emptyFolderPlaceholder':
                    report = get_match_report(user_id, job_id)
                    if report:
                        reports.append(report)
    except Exception:
        pass
    return reports
