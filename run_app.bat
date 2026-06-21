@echo off
echo Starting Resume Master Environment...

echo Checking for backend\.env file...
if not exist backend\.env (
    echo WARNING: backend\.env not found!
    echo Please create backend\.env with your GOOGLE_API_KEY.
    echo E.g. GOOGLE_API_KEY=your_key_here
    timeout /t 5 /nobreak > nul
)

echo Starting FastAPI Backend...
cd backend
:: Start the Uvicorn server in the current window
python -m uvicorn main:app --reload
