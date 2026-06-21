# AI Job Application Tailoring System

A system for capturing job descriptions from the web and generating ATS-optimized tailored resumes using Google Gemini API (`gemini-4-31b-it`).

## Prerequisites
1. **Gemini API Key**: Obtain an API key from Google AI Studio.
2. **Python 3.9+**
3. **Microsoft Word** or **LibreOffice** (for PDF conversion).

## Setup
1. **Setup Env**: Create a `.env` file in the `backend/` folder and add your key: `GOOGLE_API_KEY=your_key_here`.
2. Navigate to the `backend` folder.
3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Run the backend:
   ```bash
   uvicorn main:app --reload
   ```
4. **Chrome Extension**:
   - Open Chrome and navigate to `chrome://extensions`.
   - Enable "Developer mode" in the top right.
   - Click "Load unpacked" and select the `extension` folder in this project.
   - Click the extension icon, open "Settings", and ensure the backend URL is `http://localhost:8000`.

## Workflow
1. Upload your master CV PDF/DOCX via the web interface (`http://localhost:8000/profile`) to generate your profile. Review and save it.
2. Browse job postings (LinkedIn, Indeed, etc.) and click the Chrome Extension icon to capture them.
3. Open `http://localhost:8000/jobs` to select jobs.
4. Click "Tailor Selected" to generate tailored DOCX and PDF resumes, which will be saved in the `backend/outputs` directory and downloaded.
