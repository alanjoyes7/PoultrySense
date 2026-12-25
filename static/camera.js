(() => {
  const panel = document.querySelector("#camera");
  const button = panel.querySelector("button");
  const status = panel.querySelector("#camera-status");
  const canvas = panel.querySelector("canvas");
  const ctx = canvas.getContext("2d");
  let running = false, generation = 0;
  let drag = null;
  const note = document.getElementById("zone-note");
  const clearNest = document.getElementById("full-frame");
  const point = e => {
    const rect = canvas.getBoundingClientRect();
    return [(e.clientX-rect.left)/rect.width,(e.clientY-rect.top)/rect.height].map(v=>Math.min(1,Math.max(0,v)));
  };
  const mobile = browserCamera(panel, canvas, status, button);
  const isMobile = () => panel.dataset.browser === "true";
  async function select(bounds) {
    try {
      if (isMobile() && bounds.length && mobile.station(bounds)) return;
      if (isMobile()) mobile.select(bounds);
      else {
        await api("camera/region",bounds);
        clearNest.hidden = !bounds.length;
      }
      note.textContent = bounds.length ? "Only egg centers inside the blue box count." : "Full frame · Drag on the video to select a nest.";
    } catch(e) {note.textContent=e.message;}
  }
  clearNest.onclick=()=>select([]);
  const canDraw = () => !isMobile() || (panel.querySelector("#watch").open && panel.dataset.tool === "areas");
  canvas.onpointerdown=e=>{
    if(!e.isPrimary || e.button!==0 || !canDraw())return;
    canvas.setPointerCapture(e.pointerId);
    drag={start:point(e),end:point(e)};
    mobile.drag(drag);
  };
  canvas.onpointermove=e=>{
    if(!drag || !e.isPrimary)return;
    drag.end=point(e);
    if(isMobile())mobile.drag(drag);
  };
  canvas.onpointercancel=()=>{drag=null;mobile.drag(null);};
  canvas.onpointerup=e=>{
    if(!drag || !e.isPrimary)return;
    const [x,y]=drag.start,[r,b]=point(e);
    drag=null;
    mobile.drag(null);
    if (!canDraw()) return;
    select([Math.min(x,r),Math.min(y,b),Math.max(x,r),Math.max(y,b)]);
  };

  function stop(message = "Camera off") {
    drag=null;
    if (isMobile()) return mobile.stop(message);
    if (!running) return;
    running = false;
    note.parentElement.hidden = true;
    generation++;
    canvas.hidden = true;
    canvas.width = 0;
    status.textContent = message;
    button.textContent = "Start camera";
    fetch("/api/camera/stop", {
      method: "POST", keepalive: true,
      headers: { Authorization: "Bearer " + sessionStorage.keyFarm },
    }).catch(() => {});
  }

  async function watch(id) {
    try {
      await api("camera/start", {});
      while (id === generation) {
        const res = await fetch("/api/camera/frame", {
          headers: { Authorization: "Bearer " + sessionStorage.keyFarm },
          signal: AbortSignal.timeout(8000),
        });
        if (id !== generation) return;
        if (!res.ok) throw Error((await res.json()).detail);
        if (res.status === 204) {
          status.textContent = "Waiting for camera frames…";
          canvas.hidden = true;
        } else {
          const bitmap = await createImageBitmap(await res.blob());
          if (id === generation) {
            canvas.width = bitmap.width;
            canvas.height = bitmap.height;
            ctx.drawImage(bitmap, 0, 0);
            if(drag){
              const [x,y]=drag.start,[r,b]=drag.end;
              ctx.strokeStyle="#61ddff";
              ctx.lineWidth=3;
              ctx.strokeRect(x*bitmap.width,y*bitmap.height,(r-x)*bitmap.width,(b-y)*bitmap.height);
            }
            canvas.hidden = false;
            status.textContent = "Live · Birds " + res.headers.get("X-Birds") +
              " · Eggs " + res.headers.get("X-Eggs");
          }
          bitmap.close();
        }
        await new Promise(resolve => setTimeout(resolve, 220));
      }
    } catch (err) {
      if (id === generation) stop(err.message || "Camera unavailable");
    }
  }

  button.onclick = () => {
    if (isMobile()) return mobile.toggle();
    if (running) return stop();
    running = true;
    note.parentElement.hidden = false;
    button.textContent = "Stop camera";
    status.textContent = "Loading the camera and detector…";
    watch(++generation);
  };
  window.addEventListener("pagehide", () => stop());
  document.addEventListener("visibilitychange", () => {
    // The browser camera controller stops live streams and pauses local files.
    if (document.hidden && !isMobile()) stop("Camera paused. Click Start camera to resume.");
  });
  new MutationObserver(() => { if (panel.hidden) stop(); })
    .observe(panel, {attributes: true, attributeFilter: ["hidden"]});
})();
