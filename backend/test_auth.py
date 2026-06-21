from fastapi import FastAPI, Depends, Request
from fastapi.testclient import TestClient
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

app = FastAPI()
security = HTTPBearer(auto_error=False)

def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security), request: Request = None):
    token = None
    if credentials:
        token = credentials.credentials
    elif request and "test_cookie" in request.cookies:
        token = request.cookies.get("test_cookie")
    
    if not token:
        return {"status": "Not authenticated", "has_request": request is not None}
    return {"status": "Authenticated", "token": token}

@app.post("/test-post")
def test_post(user: dict = Depends(get_current_user)):
    return user

client = TestClient(app)
client.cookies.set("test_cookie", "my_token")
print(client.post("/test-post").json())
