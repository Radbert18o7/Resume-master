from pydantic import BaseModel, Field
from typing import Optional

class Job(BaseModel):
    job_id: str
    url: str
    source_site: str
    captured_at: str
    title: str
    company: str
    location: Optional[str] = ""
    employment_type: Optional[str] = ""
    seniority_level: Optional[str] = None
    salary_range: Optional[str] = None
    posted_date: Optional[str] = None
    description_raw: Optional[str] = None
    description_clean: Optional[str] = None
    required_skills: Optional[str] = None
    company_context: Optional[str] = None
    status: str = "new"
