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
    if (data.active) {
      if (data.url) {
        add("p", "Share this temporary link and the upload code privately. Keep this laptop awake.");
        add("code", data.url);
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
        "Open a temporary upload link through Cloudflare. The dashboard, camera and database stay local.");
      button("Start sharing", "sharing/start");
    }
    button("Refresh inbox", "");
    add("h3", "Awaiting approval · " + data.inbox.length);
    if (data.inbox.length) add("p", "Check files in data/inbox. Only approve trusted footage. Approved clips go to videos for the next dataset update.");
    for (const name of data.inbox) {
      add("code", name);
      button("Approve clip", "inbox/" + name, "Move this trusted clip into videos?");
    }
  } catch (err) { box.textContent = err.message; }
}
