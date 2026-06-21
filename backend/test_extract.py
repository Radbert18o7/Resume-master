from main import app, extract_generic_job
from fastapi.testclient import TestClient

client = TestClient(app)

payload = {
    "raw_text": "We are hiring a software engineer to build web applications. We need Python and React. No sidebars.",
    "page_title": "Software Engineer | Acme Corp | Remote",
    "url": "https://acme.com/jobs/123",
}

response = client.post("/api/extract", json=payload)
print(response.status_code)
print(response.json())
