const input = document.getElementById("api");
chrome.storage.sync.get({ apiBase: "http://localhost:5173" }).then(({ apiBase }) => { input.value = apiBase; });
document.getElementById("save").onclick = async () => {
  const value = input.value.trim().replace(/\/+$/, "");
  try { new URL(value); } catch { document.getElementById("msg").textContent = "Not a valid address."; return; }
  await chrome.storage.sync.set({ apiBase: value });
  document.getElementById("msg").textContent = "Saved.";
};
