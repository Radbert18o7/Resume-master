let currentJobData = null;

document.getElementById('captureBtn').addEventListener('click', async () => {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  
  if (!tab) return;
  
  document.getElementById('statusMessage').innerText = 'Capturing...';
  
  chrome.tabs.sendMessage(tab.id, { action: "extract_job" }, (response) => {
    if (chrome.runtime.lastError) {
      if (chrome.runtime.lastError.message.includes("Receiving end does not exist")) {
        document.getElementById('statusMessage').innerText = 'Please refresh the page (F5) to enable the extension on this tab.';
      } else {
        document.getElementById('statusMessage').innerText = 'Error: ' + chrome.runtime.lastError.message;
      }
      return;
    }
    
    if (response && response.success) {
      currentJobData = response.data;
      
      // Populate preview
      document.getElementById('jobTitle').value = currentJobData.title || '';
      document.getElementById('companyName').value = currentJobData.company || '';
      document.getElementById('location').value = currentJobData.location || '';
      document.getElementById('jobDescription').value = currentJobData.description_clean || currentJobData.description_raw || '';
      
      document.getElementById('previewArea').classList.remove('hidden');
      document.getElementById('captureBtn').classList.add('hidden');
      document.getElementById('statusMessage').innerText = 'Job captured! Review and send.';
    } else {
      document.getElementById('statusMessage').innerText = 'Failed to extract job data.';
    }
  });
});

document.getElementById('sendBtn').addEventListener('click', () => {
  if (!currentJobData) return;
  
  // Update with any manual edits
  currentJobData.title = document.getElementById('jobTitle').value;
  currentJobData.company = document.getElementById('companyName').value;
  currentJobData.location = document.getElementById('location').value;
  currentJobData.description_clean = document.getElementById('jobDescription').value;
  currentJobData.description_raw = document.getElementById('jobDescription').value;
  currentJobData.company_context = document.getElementById('companyContext').value;
  
  document.getElementById('statusMessage').innerText = 'Sending to backend...';
  
  chrome.runtime.sendMessage({ action: "send_to_backend", data: currentJobData }, (response) => {
    if (response && response.success) {
      if (response.queued) {
        document.getElementById('statusMessage').innerText = response.message;
      } else {
        document.getElementById('statusMessage').innerText = 'Sent successfully!';
      }
      setTimeout(() => { window.close(); }, 2500);
    } else {
      document.getElementById('statusMessage').innerText = 'Error: ' + (response?.error || 'Unknown error');
    }
  });
});
