from main import app
from fastapi.testclient import TestClient
import time

client = TestClient(app)

# Note: We need a valid JWT token to test the endpoint since it requires `Depends(auth_deps.get_active_user)`
# I'll just mock auth_deps.get_active_user to return a test user for this script.

import uuid
import auth_deps

async def override_get_active_user():
    return {"id": "11111111-1111-1111-1111-111111111111", "email": "test@example.com"}

app.dependency_overrides[auth_deps.get_active_user] = override_get_active_user

payload = {
    "url": "https://boards.greenhouse.io/openai/jobs/5277864004"
}

response = client.post("/api/jobs/capture-url", json=payload)
print(f"POST /api/jobs/capture-url: {response.status_code}")
data = response.json()
print(data)

if "task_id" in data:
    task_id = data["task_id"]
    for i in range(15):
        time.sleep(1)
        res = client.get(f"/api/jobs/capture-status/{task_id}")
        status_data = res.json()
        print(status_data)
        if status_data.get("status") in ["completed", "failed"]:
            break
