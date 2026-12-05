// Store the default audit server once, so the settings page shows it.
chrome.runtime.onInstalled.addListener(async () => {
  const { apiBase } = await chrome.storage.sync.get("apiBase");
  if (!apiBase) await chrome.storage.sync.set({ apiBase: "http://localhost:5173" });
});
