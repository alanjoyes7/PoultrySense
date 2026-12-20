function browserCamera(panel, canvas, status, button) {
  const flip = panel.querySelector("#flip"),
    sync = panel.querySelector("#sync-counts");
  const note = panel.querySelector("#sync-note");
  const context = canvas.getContext("2d");
  const input = document.createElement("canvas");
  input.width = input.height = 640;
  const ctx = input.getContext("2d", { willReadFrequently: true });
  let current,
    facing = "environment",
    region = [],
    gesture,
    candidate,
    saved,
    pending = false;
  function reset() {
    candidate = saved = null;
    note.textContent = farm?.guest
      ? "Camera pass · Private preview only"
      : sync.checked
        ? "Keep the nest steady. Stable counts update the farm ledger."
        : "Preview only. Enable saving for a fixed nest view on one device.";
  }
  sync.onchange = reset;
  function stop(message = "Camera off") {
    const run = current;
    if (!run) return;
    current = null;
    run.controller.abort();
    run.video.srcObject?.getTracks().forEach((track) => track.stop());
    run.video.srcObject = null;
    run.worker?.terminate();
    clearTimeout(run.timer);
    clearTimeout(run.watchdog);
    canvas.hidden = true;
    canvas.width = 0;
    button.textContent = "Start camera";
    status.textContent = message;
    sync.checked = false;
    gesture = null;
    reset();
  }
  function select(bounds) {
    if (
      bounds.length &&
      (bounds[2] - bounds[0] < 0.04 || bounds[3] - bounds[1] < 0.04)
    )
      throw Error("Drag a larger box around the nest.");
    region = bounds;
    reset();
  }
  flip.onclick = () => {
    const active = !!current;
    stop();
    facing = facing === "environment" ? "user" : "environment";
    flip.textContent =
      facing === "environment"
        ? "Switch to front camera"
        : "Switch to rear camera";
    select([]);
    panel.querySelector("#zone-note").textContent =
      "Full frame · Drag to select a nest.";
    if (active) toggle();
  };

  async function observe(run, birds, eggs) {
    if (!sync.checked || pending || gesture) return;
    const now = performance.now();
    if (!candidate || candidate.eggs !== eggs)
      candidate = { eggs, since: now, frames: 0 };
    candidate.frames++;
    if (candidate.frames < 4 || now - candidate.since < 2000) return;
    if (saved && now - saved.time < (saved.eggs === eggs ? 15000 : 3000))
      return;
    pending = true;
    const sample = candidate;
    try {
      await api("mobile/counts", { birds, eggs });
      if (current === run && sample === candidate && sync.checked) {
        saved = { time: now, eggs };
        note.textContent = "Saved to farm · Birds " + birds + " · Eggs " + eggs;
      }
    } catch {
      if (current === run && sync.checked) {
        sync.checked = false;
        reset();
        note.textContent =
          "Saving paused. Check your connection and sign in again if needed.";
      }
    } finally {
      pending = false;
    }
  }
  function capture(run) {
    if (current !== run) return;
    const { video } = run;
    if (video.readyState < 2 || !video.videoWidth) {
      run.timer = setTimeout(() => capture(run), 100);
      return;
    }
    const scale = 640 / Math.max(video.videoWidth, video.videoHeight);
    const width = Math.round(video.videoWidth * scale),
      height = Math.round(video.videoHeight * scale);
    const left = Math.floor((640 - width) / 2),
      top = Math.floor((640 - height) / 2);
    if (run.width && run.width !== width) {
      select([]);
      sync.checked = false;
      reset();
      panel.querySelector("#zone-note").textContent =
        "View changed. Select the nest again.";
    }
    Object.assign(run, { width, height, left, top });
    ctx.fillStyle = "#727272";
    ctx.fillRect(0, 0, 640, 640);
    ctx.drawImage(video, left, top, width, height);
    const pixels = ctx.getImageData(0, 0, 640, 640).data;
    run.worker.postMessage({ pixels, left, top, width, height }, [
      pixels.buffer,
    ]);
  }
  function display(run, boxes) {
    const { width, height, left, top } = run;
    canvas.width = width;
    canvas.height = height;
    context.drawImage(input, left, top, width, height, 0, 0, width, height);
    canvas.hidden = false;
    context.lineWidth = 2;
    context.font = "bold 15px sans-serif";
    let birds = 0,
      eggs = 0;
    for (const box of boxes) {
      if (
        box.egg &&
        region.length &&
        (box.cx < region[0] ||
          box.cy < region[1] ||
          box.cx > region[2] ||
          box.cy > region[3])
      )
        continue;
      if (box.egg) eggs++;
      else birds++;
      const x = box.x * width,
        y = box.y * height;
      const label =
        (box.egg ? "Egg " : "Bird ") + Math.round(box.score * 100) + "%";
      context.fillStyle = context.strokeStyle = box.egg ? "#ffdc68" : "#84fac0";
      context.strokeRect(x, y, box.w * width, box.h * height);
      const tx = Math.min(Math.max(x, 0), width - 84),
        ty = Math.max(y - 21, 0);
      context.fillRect(tx, ty, 84, 21);
      context.fillStyle = "#111827";
      context.fillText(label, tx + 4, ty + 16);
    }
    const bounds = gesture ? [...gesture.start, ...gesture.end] : region;
    if (bounds.length) {
      const [x, y, r, b] = bounds;
      context.strokeStyle = "#61ddff";
      context.strokeRect(
        x * width,
        y * height,
        (r - x) * width,
        (b - y) * height,
      );
    }
    status.textContent = "Live · Birds " + birds + " · Eggs " + eggs;
    observe(run, birds, eggs);
  }
  async function toggle() {
    if (current) return stop();
    if (
      !navigator.mediaDevices?.getUserMedia ||
      !window.Worker ||
      !window.WebAssembly
    ) {
      status.textContent =
        "Open the HTTPS dashboard directly in an updated Chrome or Safari browser.";
      return;
    }
    const video = document.createElement("video");
    video.muted = true;
    video.playsInline = true;
    const run = (current = { video, controller: new AbortController() });
    button.textContent = "Stop camera";
    status.textContent = "Allow camera access on this device…";
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: {
          facingMode: { ideal: facing },
          width: { ideal: 960 },
          height: { ideal: 720 },
        },
      });
      if (current !== run) return stream.getTracks().forEach((t) => t.stop());
      video.srcObject = stream;
      stream.getVideoTracks()[0].onended = () => {
        if (current === run) stop("Camera disconnected. Start again.");
      };
      await video.play();
      if (current !== run) return;
      status.textContent = "Loading detector · Keep this tab open…";
      const fail = () => {
        if (current === run)
          stop(
            "Detector unavailable. Check your network and try an updated Chrome or Safari browser.",
          );
      };
      run.watchdog = setTimeout(fail, 120000);
      const worker = (run.worker = new Worker("/static/detector.mjs", {
        type: "module",
      }));
      worker.onerror = fail;
      worker.onmessage = ({ data }) => {
        if (current !== run) return;
        if (data.error) return fail();
        clearTimeout(run.watchdog);
        run.watchdog = setTimeout(fail, 30000);
        if (data.ready) return capture(run);
        display(run, data.boxes);
        run.timer = setTimeout(() => capture(run), 80);
      };
      const res = await fetch("/api/mobile/model", {
        headers: { Authorization: "Bearer " + sessionStorage.keyFarm },
        signal: run.controller.signal,
      });
      if (!res.ok) return fail();
      const model = await res.arrayBuffer();
      if (current === run) worker.postMessage({ model }, [model]);
    } catch (error) {
      if (current === run)
        stop(
          error.name === "NotAllowedError"
            ? "Camera blocked. Allow camera access in browser settings and retry."
            : "Cannot start camera. Close other camera apps and check your connection.",
        );
    }
  }
  return {
    toggle,
    stop,
    select,
    drag(value) {
      gesture = value;
    },
  };
}
