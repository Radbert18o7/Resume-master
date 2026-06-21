// Load current setting
chrome.storage.local.get(['backendUrl'], (result) => {
  if (result.backendUrl) {
    document.getElementById('backendUrl').value = result.backendUrl;
  } else {
    document.getElementById('backendUrl').value = 'http://localhost:8000';
  }
});

document.getElementById('saveBtn').addEventListener('click', async () => {
  const backendUrl = document.getElementById('backendUrl').value.replace(/\/$/, '');
  const statusDiv = document.getElementById('status');
  
  statusDiv.textContent = 'Saving and testing connection...';
  statusDiv.className = '';
  
  // Save to storage
  chrome.storage.local.set({ backendUrl }, async () => {
    try {
      const response = await fetch(`${backendUrl}/api/health`);
      if (response.ok) {
        const data = await response.json();
        if (data.status === 'ok') {
          statusDiv.textContent = `Success! Connected to backend. (NVIDIA API: ${data.nvidia}, CSV: ${data.csv})`;
          statusDiv.className = 'status success';
        } else {
          statusDiv.textContent = 'Connected, but backend reports issues.';
          statusDiv.className = 'error';
        }
      } else {
        statusDiv.textContent = `Error: Server responded with status ${response.status}`;
        statusDiv.className = 'error';
      }
    } catch (error) {
      statusDiv.textContent = `Error connecting to backend: ${error.message}`;
      statusDiv.className = 'error';
    }
  });
});
