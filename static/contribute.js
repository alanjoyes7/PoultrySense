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
      if (file.size > maxSize * 1024 ** 2) throw Error("Reduce " + file.name + " to " + maxSize + " MiB or less.");
      let media = file;
      if (file.type.startsWith("image/") || /\.(jpe?g|png|webp)$/i.test(file.name)) {
        // Send pixels without the camera's EXIF location and device metadata.
        const image = await createImageBitmap(file);
        try {
          const surface = document.createElement("canvas");
          const scale = Math.min(1,2560/Math.max(image.width,image.height));
          surface.width = Math.max(1,Math.round(image.width*scale));
          surface.height = Math.max(1,Math.round(image.height*scale));
          surface.getContext("2d").drawImage(image,0,0,surface.width,surface.height);
          media = await new Promise(resolve=>surface.toBlob(resolve,"image/jpeg",.95));
          if (!media) throw Error("Could not read this photo. Try a JPG.");
        } finally { image.close(); }
      }
      await request("/upload", byId("code").value, media);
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
      a.download = item === "dataset" ? "PoultrySense-Shed.zip" : "PoultrySense_Colab.ipynb";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
      status.textContent = "Download started.";
    } catch (err) { status.textContent = err.message; }
    finally { button.disabled = false; }
  };
}
