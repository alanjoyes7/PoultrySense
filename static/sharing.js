// Only the authenticated local dashboard receives invitation codes.
let shareTimer;
async function showSharing(action = "") {
  const box = document.querySelector("#share-controls");
  if (!box) return;
  clearTimeout(shareTimer);
  box.textContent = "Checking link…";
  try {
    const data = action ? await api(action, {}) : await api("sharing");
    if (!box.isConnected) return;
    box.replaceChildren();
    function add(tag, text) {
      const element = document.createElement(tag);
      element.textContent = text;
      box.appendChild(element);
      return element;
    }
    function button(text, path, question) {
      const b = add("button", text);
      b.onclick = () => { if (!question || confirm(question)) showSharing(path); };
    }
    if (data.cloud) {
      add("p", "Atlas media · " + (data.used / 1048576).toFixed(1) + " of 200 MiB in use. Clips up to 24 MiB.");
      add("p", (data.archive ? "Replace" : "Publish") + " the reviewed Colab ZIP (up to 48 MiB). Only invited trainers can download it while training access is on.");
      const input = add("input", "");
      input.type = "file";
      input.accept = ".zip";
      input.onchange = async () => {
        const file = input.files[0];
        if (!file) return;
        if (!/^PoultrySense-Shed.*\.zip$/i.test(file.name) || file.size > 48 * 1048576)
          return alert("Select PoultrySense-Shed.zip up to 48 MiB.");
        if (!confirm("Upload this reviewed ZIP to Atlas and replace any previous training archive?")) return;
        input.disabled = true;
        try {
          const response = await fetch("/api/dataset", {method:"POST", body:file, headers:{Authorization:"Bearer "+sessionStorage.keyFarm}});
          if (!response.ok) throw Error((await response.json()).detail);
          showSharing();
        } catch(err) { alert(err.message); input.disabled = false; }
      };
    }
    if (data.active) {
      if (data.url) {
        add("p", data.cloud ? "Send the link and upload code privately. The laptop can be off." : "Share this temporary link and the upload code privately. Keep this laptop awake.");
        add("code", data.cloud ? location.origin + data.url : data.url);
        add("p", "Upload code");
        add("code", data.upload);
        if (data.training) {
          add("p", "Training code · grants access to the latest reviewed ZIP and notebook");
          add("code", data.training);
          button("Disable training downloads", "sharing/disable");
        } else {
          button("Enable training downloads", "sharing/enable",
            "Give trainers with a separate code access to all images in the latest reviewed ZIP, including future updates while enabled?");
        }
      } else {
        add("p", "Opening a private-code upload page. If this takes over a minute, stop and retry.");
        shareTimer = setTimeout(() => showSharing(), 1800);
      }
      button("Stop sharing", "sharing/stop");
    } else {
      add("p", data.failed ? "Tunnel stopped. Check the connection and retry." :
        data.cloud ? "Generate a private invitation code for the cloud upload page." :
        "Open a temporary upload link through Cloudflare. The dashboard, camera and database stay local.");
      button("Start sharing", "sharing/start");
    }
    button("Refresh inbox", "");
    add("h3", "Awaiting approval · " + data.inbox.length);
    if (data.inbox.length) add("p", data.cloud ? "Download trusted photos or clips into videos and run the dataset update. Delete cloud copies only after saving them." : "Check files in data/inbox. Approved photos and clips go to videos for the next dataset update.");
    for (const name of data.inbox) {
      add("code", name);
      if (data.cloud) {
        add("button", /\.(jpg|png|webp)$/i.test(name) ? "Download photo" : "Download clip").onclick = async () => {
          try {
            const res = await fetch("/api/inbox/"+name, {headers:{Authorization:"Bearer "+sessionStorage.keyFarm}});
            if (!res.ok) throw Error("Download failed. Refresh the inbox.");
            const a = document.createElement("a");
            a.href=URL.createObjectURL(await res.blob());
            a.download=name;
            a.click();
            setTimeout(()=>URL.revokeObjectURL(a.href),60000);
          } catch(err) {alert(err.message);}
        };
        add("button","Delete cloud copy").onclick = async () => {
          if (!confirm("Permanently delete this uploaded file from Atlas?")) return;
          try {await api("inbox/"+name,undefined,"DELETE"); showSharing();} catch(err) {alert(err.message);}
        };
      } else button("Approve file", "inbox/" + name, "Move this trusted file into videos?");
    }
  } catch (err) { box.textContent = err.message; }
}
