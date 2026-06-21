import csv
import os
from filelock import FileLock
from models import Job
from typing import List, Optional

# Load env variables if needed, or pass explicitly
CSV_PATH = os.environ.get("JOBS_CSV_PATH", "data/jobs.csv")
LOCK_PATH = f"{CSV_PATH}.lock"

FIELDNAMES = [
    "job_id", "url", "source_site", "captured_at", "title", "company",
    "location", "employment_type", "seniority_level", "salary_range",
    "posted_date", "description_raw", "description_clean", "required_skills", "status", "company_context"
]

def init_csv():
    os.makedirs(os.path.dirname(CSV_PATH), exist_ok=True)
    if not os.path.exists(CSV_PATH):
        with open(CSV_PATH, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
            writer.writeheader()

def save_job(job: Job):
    init_csv()
    lock = FileLock(LOCK_PATH)
    with lock:
        jobs = []
        updated = False
        if os.path.exists(CSV_PATH):
            with open(CSV_PATH, "r", newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    if row["url"] == job.url:
                        # Update existing
                        jobs.append(job.model_dump())
                        updated = True
                    else:
                        jobs.append(row)
        
        if not updated:
            jobs.append(job.model_dump())
            
        with open(CSV_PATH, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
            writer.writeheader()
            writer.writerows(jobs)

def get_all_jobs() -> List[dict]:
    init_csv()
    lock = FileLock(LOCK_PATH)
    with lock:
        jobs = []
        with open(CSV_PATH, "r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                jobs.append(row)
        return jobs

def get_job_by_id(job_id: str) -> Optional[dict]:
    jobs = get_all_jobs()
    for job in jobs:
        if job["job_id"] == job_id:
            return job
    return None

def delete_job(job_id: str) -> bool:
    init_csv()
    lock = FileLock(LOCK_PATH)
    deleted = False
    with lock:
        jobs = []
        with open(CSV_PATH, "r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if row["job_id"] == job_id:
                    deleted = True
                else:
                    jobs.append(row)
                    
        if deleted:
            with open(CSV_PATH, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
                writer.writeheader()
                writer.writerows(jobs)
    return deleted

def update_job_status(job_id: str, new_status: str) -> bool:
    init_csv()
    lock = FileLock(LOCK_PATH)
    updated = False
    with lock:
        jobs = []
        with open(CSV_PATH, "r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if row["job_id"] == job_id:
                    row["status"] = new_status
                    updated = True
                jobs.append(row)
                    
        if updated:
            with open(CSV_PATH, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
                writer.writeheader()
                writer.writerows(jobs)
    return updated
