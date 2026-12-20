const byId = id => document.getElementById(id);
const maxSize = location.pathname === "/contribute" ? 24 : 80;
byId("max-size").textContent = maxSize;
async function request(path, code, body) {
  if (!code.trim()) throw Error("Enter your invitation code.");
  const response = await fetch(path, {
    method: body ? "POST" : "GET",
    headers: {Authorization: "Bearer " + code.trim()},
    body
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw Error(data.detail || "Connection failed. Check the link with the owner.");
  }
  return response;
}
byId("send").onsubmit = async event => {
  event.preventDefault();
  const button = event.submitter, result = byId("result");
  const files = Array.from(byId("clips").files);
  button.disabled = true;
  let sent = 0;
  try {
    for (const file of files) {
      result.textContent = "Sending " + (sent+1) + " of " + files.length + "…";
      if (file.size > maxSize * 1024 ** 2) throw Error("Shorten " + file.name + " to " + maxSize + " MiB or less.");
      await request("/upload", byId("code").value, file);
      sent++;
    }
    result.textContent = sent + " received for review. Thank you!";
    byId("clips").value = "";
  } catch (err) { result.textContent = sent + " sent. " + err.message; }
  finally { button.disabled = false; }
};
for (const button of document.querySelectorAll("[data-download]")) {
  button.onclick = async () => {
    const status = byId("training-result"), item = button.dataset.download;
    button.disabled = true;
    status.textContent = "Downloading…";
    try {
      const res = await request("/training/" + item, byId("trainer").value);
      const a = document.createElement("a");
      a.href = URL.createObjectURL(await res.blob());
      a.download = item === "dataset" ? "PoultrySense-Shed.zip" : "PoultrySense_Retry.ipynb";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
      status.textContent = "Download started.";
    } catch (err) { status.textContent = err.message; }
    finally { button.disabled = false; }
  };
}
