function browserCamera(panel, canvas, status, button) {
  const flip = panel.querySelector("#flip"),
    sync = panel.querySelector("#sync-counts");
  const note = panel.querySelector("#sync-note");
  const eggCheck = panel.querySelector("#egg-check");
  const watch = new QuailWatch(panel);
  const mode = panel.querySelector("#detector-mode");
  const speed = panel.querySelector("#detection-info");
  const trialBase = "16406c1c3f6bae0c235048c9e584c70dfd38165ca37c2b1d1c0c5fdb310a81db";
  const trialHash = "a6911760b5330d1128aefb165ef7b00190344d9409dc4d47df32d128db55b3e4";
  const hints = {
    combined:"Combined runs on this device · 63 MB of models. Photos use a detailed scan.",
    detail:"Detailed checks overlapping crops. Keep the camera still. Each scan can take several seconds.",
    trial:"Model1 checks four views. Use this to compare with the combined trial.",
    standard:"One model, one view. Best for slower devices.",
  };
  mode.onchange = () => { speed.textContent = hints[mode.value]; };
  const small = document.createElement("canvas");
  small.width = small.height = 224;
  const sceneContext = small.getContext("2d",{willReadFrequently:true});
  const summary = panel.querySelector("#watch");
  const clip = panel.querySelector("#clip-file");
  const photo = panel.querySelector("#photo-file");
  panel.querySelector("#open-photo").onclick = () => photo.click();
  photo.onchange = () => {
    const file = photo.files[0];
    photo.value = "";
    if (!file) return;
    stop();
    if (!["image/jpeg","image/png","image/webp"].includes(file.type) || file.size>24*1024*1024) {
      status.textContent = "Choose a JPG, PNG or WebP photo up to 24 MB.";
      return;
    }
    toggle(file,true);
  };
  const pause = panel.querySelector("#pause-clip");
  const elapsed = panel.querySelector("#clip-time");
  const zoneNote = panel.querySelector("#zone-note");
  panel.querySelector("#open-clip").onclick = () => clip.click();
  clip.onchange = () => {
    const file = clip.files[0];
    if (!file) return;
    clip.value = "";
    stop();
    toggle(file);
  };
  pause.onclick = async () => {
    const run = current;
    if (!run?.file || run.photo || !run.width) return;
    if (run.video.ended) {
      watch.resetPair();
      watch.records.clear();
      watch.download.disabled = true;
      watch.output.textContent = "";
      tracker = new BirdTracker();
      run.video.currentTime = 0;
    }
    if (run.video.paused) {
      await run.video.play();
      pause.textContent = "Pause";
    } else {
      run.video.pause();
      run.lastFrame = run.overlay;
      pause.textContent = "Resume";
    }
  };
  panel.querySelector("#clear-stations").onclick = () => {
    watch.zones = {};
    zoneNote.textContent = "Feeder and water zones cleared.";
    redraw();
  };
  watch.zone.onchange = () => {
    zoneNote.textContent = "Drag a box around the " + watch.zone.value.toLowerCase() + " on the video.";
  };
  function redraw() {
    if (current?.file && current.video.paused && current.width && current.lastFrame) {
      context.putImageData(current.lastFrame,0,0);
      watch.draw(context,current.width,current.height);
    }
  }
  const behaviour = new BehaviourPreview(panel);
  const monitoring = panel.querySelector("#monitor-birds");
  const linkPanel = panel.querySelector("#bird-links");
  const number = panel.querySelector("#track-number");
  const bird = panel.querySelector("#track-bird");
  const feedback = panel.querySelector("#track-note");
  const results = panel.querySelector("#track-results");
  const suggestion = panel.querySelector("#laying-suggestion");
  let tracker = new BirdTracker(), nestVisit = new NestVisit(), scanned = -Infinity;
  function resetBirds() {
    tracker = new BirdTracker();
    watch.segment++;
    nestVisit = new NestVisit();
    scanned = -Infinity;
    linkPanel.hidden = !monitoring.checked;
    results.textContent = "";
    suggestion.hidden = true;
    feedback.textContent = "Activity saves after 30 seconds of continuous identification.";
    number.replaceChildren();
    bird.replaceChildren();
  }
  monitoring.onchange = resetBirds;
  function choices(select, items, empty) {
    const key = JSON.stringify(items);
    if (select.dataset.choices === key && select.options.length) return;
    const previous = select.value;
    select.dataset.choices = key;
    select.replaceChildren(new Option(empty, ""));
    for (const [key, label] of items) select.add(new Option(label, key));
    if (items.some(item => String(item[0]) === previous)) select.value = previous;
  }
  panel.querySelector("#link-bird").onclick = () => {
    const hen = farm.hens.find(h => h.tag === bird.value);
    if (!hen || !tracker.link(Number(number.value), hen)) {
      feedback.textContent = "Choose a clear track and an available bird.";
      return;
    }
    feedback.textContent = hen.name + " linked. A lost or overlapping track needs a new link.";
    number.value = bird.value = "";
  };
  results.onclick = event => {
    const button = event.target.closest("[data-unlink]");
    if (button) tracker.link(Number(button.dataset.unlink), null);
  };
  function trackBirds(run, boxes) {
    const save = !run.file && monitoring.checked && !farm?.guest && !eggCheck.checked;
    const hens = save ? farm.hens : [];
    const now = run.file ? run.frameTime : run.started;
    let markers = null;
    if (save && hens.some(h => h.marker != null) && now - scanned >= 450) {
      scanned = now;
      markers = readMarkers(ctx.getImageData(run.left, run.top, run.width, run.height));
    }
    const previous = tracker.tracks.filter(t => t.tag).map(t => t.tag);
    const readings = tracker.update(boxes, now, hens, markers);
    watch.update(tracker.tracks,now,run.width,run.height);
    if (farm?.guest || run.file) behaviour.stop();
    else behaviour.sample(tracker.tracks, input, run, now);
    if (!save) return;
    const tracked = tracker.tracks.filter(t => t.tag);
    const lost = previous.filter(tag => !tracked.some(t => t.tag === tag));
    if (lost.length) feedback.textContent = "Link lost · " + lost.join(", ") +
      ". Saving paused for these birds. Show the marker again or relink a clear track.";
    choices(number, tracker.tracks.filter(t => !t.blocked && !t.tag && t.marker == null)
      .map(t => [t.id, "Track " + t.id]), "Track");
    choices(bird, hens.filter(h => h.marker == null && !tracked.some(t => t.tag === h.tag))
      .map(h => [h.tag, h.name + " · " + h.tag]), "Bird");
    const restored = tracked.filter(t => t.marker != null && !previous.includes(t.tag));
    if (!lost.length && restored.length) feedback.textContent = "Marker confirmed · " +
      restored.map(t => t.tag).join(", ") + ". Activity saves after 30 seconds of continuous identification.";
    const blocked = tracker.tracks.filter(t => t.blocked).length;
    const scanning = tracker.tracks.filter(t => !t.tag && t.marker != null).length;
    const html = '<small>' + tracked.length + ' of ' + boxes.length + ' linked' +
      (blocked ? ' · ' + blocked + ' ambiguous' : '') +
      (scanning ? ' · Confirming marker' : '') + '</small>' +
      (tracked.map(t => {
      const still = Math.floor((t.motion?.still || 0) / 1000);
      const activity = t.percent == null ? "Sampling" : t.percent + "% moving";
      return '<div class="track-row"><b>#' + t.id + ' · ' + esc(t.tag) + '</b> ' +
        '<span>' + activity + ' · Still ' + still + 's</span>' +
        (t.marker != null ? '<small>Marker ' + t.marker + '</small>' :
          '<small>Manual</small><button class="link" data-unlink="' + t.id + '">Unlink</button>') + '</div>';
    }).join("") || '<small>' + (hens.length ? "No linked birds in view." :
      "Register a bird in My flock first.") + '</small>');
    if (results.innerHTML !== html) results.innerHTML = html;
    for (const sample of readings) {
      const session = tracker;
      api("mobile/activity", sample).then(() => {
        if (tracker === session && tracker.tracks.some(t => t.tag === sample.tag)) feedback.textContent = "Saved activity · " + sample.tag +
          " · " + new Date().toLocaleTimeString();
      }).catch(() => {
        if (tracker === session) {
          monitoring.checked = false;
          resetBirds();
          note.textContent = "Activity saving stopped. Check your network and marker assignments.";
        }
      });
    }
  }
  eggCheck.onchange = () => {
    behaviour.stop();
    monitoring.checked = false;
    monitoring.disabled = eggCheck.checked || !!current?.file;
    resetBirds();
    sync.checked = false;
    sync.disabled = eggCheck.checked || !!current?.file;
    select([]);
    panel.querySelector("#zone-note").textContent =
      "Full frame · Drag to select a nest.";
  };
  const context = canvas.getContext("2d");
  const input = document.createElement("canvas");
  input.width = input.height = 416;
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
    note.textContent = current?.photo ? "Local photo · No upload, tracking or farm updates" : current?.file ? "Local playback · Farm saving disabled" : eggCheck.checked
      ? "Preview only. Show one whole egg against a dark, plain background."
      : farm?.guest
        ? "Camera pass · Private preview only"
        : sync.checked
          ? "Keep the nest steady. Stable counts update the farm ledger."
          : "Nest counts off. Enable only for a fixed nest on one device.";
  }
  sync.onchange = reset;
  function stop(message = "Camera off") {
    const run = current;
    if (!run) return;
    current = null;
    behaviour.stop();
    run.controller.abort();
    if (!run.photo) {
      run.video.srcObject?.getTracks().forEach((track) => track.stop());
      run.video.srcObject = null;
    }
    run.video.remove();
    mode.disabled = false;
    mode.onchange();
    if (run.file) {
      if (!run.photo) run.video.pause();
      run.video.removeAttribute("src");
      if (!run.photo) run.video.load();
      URL.revokeObjectURL(run.file);
    }
    pause.hidden = true;
    elapsed.textContent = "";
    flip.disabled = false;
    eggCheck.disabled = false;
    sync.disabled = monitoring.disabled = eggCheck.checked;
    summary.hidden = !watch.records.size;
    watch.output.textContent = watch.records.size ? "Session ended · Save the CSV before starting again." : "";
    run.worker?.terminate();
    run.base = null;
    clearInterval(run.photoTimer);
    clearTimeout(run.timer);
    clearTimeout(run.watchdog);
    monitoring.checked = false;
    resetBirds();
    panel.querySelector("#bird-options").hidden = true;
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
    nestVisit = new NestVisit();
    suggestion.hidden = true;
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
    if (run.file || eggCheck.checked || !sync.checked || pending || gesture) return;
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
  async function capture(run) {
    if (current !== run) return;
    const { video } = run;
    if (!run.photo && run.width && ((run.file && video.paused) || run.frameTime === video.currentTime * 1000)) {
      clearTimeout(run.watchdog);
      run.timer = setTimeout(() => capture(run),120);
      return;
    }
    if (!run.photo && (video.readyState < 2 || !video.videoWidth)) {
      run.timer = setTimeout(() => capture(run), 100);
      return;
    }
    run.frameTime = run.photo ? 0 : video.currentTime * 1000;
    run.started = performance.now();
    clearTimeout(run.watchdog);
    run.watchdog = setTimeout(run.unavailable,run.deep ? 120000 : 30000);
    if (run.file && !run.photo) {
      elapsed.textContent = video.currentTime.toFixed(1) + " / " + video.duration.toFixed(1) + "s";
    }
    const w = run.photo ? video.naturalWidth : video.videoWidth;
    const h = run.photo ? video.naturalHeight : video.videoHeight;
    const scale = 416 / Math.max(w,h);
    const width = Math.max(1,Math.round(w * scale)),
      height = Math.max(1,Math.round(h * scale));
    const left = Math.floor((416 - width) / 2),
      top = Math.floor((416 - height) / 2);
    if (run.width && run.width !== width) {
      select([]);
      watch.zones = {};
      resetBirds();
      sync.checked = false;
      reset();
      panel.querySelector("#zone-note").textContent =
        "View changed. Select the nest again.";
    }
    Object.assign(run, { width, height, left, top });
    ctx.fillStyle = "#727272";
    ctx.fillRect(0, 0, 416, 416);
    ctx.drawImage(video, left, top, width, height);
    const pixels = ctx.getImageData(0, 0, 416, 416).data;
    const packet = {pixels,left,top,width,height};
    const transfer = [pixels.buffer];
    if (run.trial) {
      sceneContext.drawImage(video,0,0,224,224);
      packet.scene = sceneContext.getImageData(0,0,224,224).data;
      transfer.push(packet.scene.buffer);
    }
    if (run.combined) {
      const worker = run.worker;
      try {
        const resize = Math.min(1, (run.deep ? 1600 : 960)/Math.max(w,h));
        const resizeWidth=Math.max(1,Math.round(w*resize)), resizeHeight=Math.max(1,Math.round(h*resize));
        // Some mobile browsers support bitmap transfers but cannot resize a video directly.
        let bitmap;
        if (!run.bitmapCanvas && typeof createImageBitmap==="function") {
          try { bitmap = await createImageBitmap(video,{resizeWidth,resizeHeight,resizeQuality:"low"}); }
          catch { /* Retry through a reusable canvas below. */ }
        }
        if (!bitmap) {
          if (current!==run || run.worker!==worker) return;
          if (run.bitmapCanvas?.width!==resizeWidth || run.bitmapCanvas.height!==resizeHeight)
            run.bitmapCanvas = new OffscreenCanvas(resizeWidth,resizeHeight);
          run.bitmapCanvas.getContext("2d").drawImage(video,0,0,resizeWidth,resizeHeight);
          bitmap=run.bitmapCanvas.transferToImageBitmap();
        }
        if (current!==run || run.worker!==worker) { bitmap.close(); return; }
        packet.full = run.deep;
        packet.bitmap = bitmap;
        transfer.push(bitmap);
      } catch {
        if (current===run && run.worker===worker) run.unavailable();
        return;
      }
    }
    try { run.worker.postMessage(packet,transfer); }
    catch { packet.bitmap?.close(); run.unavailable(); }
  }
  function display(run, boxes) {
    const { width, height } = run;
    // Video playback is independent of the worker. Only redraw the transparent overlay.
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    } else context.clearRect(0,0,width,height);
    const latency = performance.now()-run.started;
    run.mean = run.mean == null ? latency : .85*run.mean + .15*latency;
    if (!run.updateAt || performance.now()-run.updateAt > 1000) {
      run.updateAt = performance.now();
      const title = run.combined ? (run.deep ? "Combined · Detailed" : "Combined · Live trial") :
        run.trial ? "Model1 · 4 views" : run.fallback ? "Standard · Trial unavailable" : "Standard";
      speed.textContent = title + " · " + Math.round(run.mean) + " ms per check" +
        (run.photo ? " · Photo only" : " · Stop to change mode");
    }
    canvas.hidden = false;
    context.lineWidth = 2;
    context.font = "bold 15px sans-serif";
    let birds = 0,
      eggs = 0;
    panel.querySelector("#bird-options").hidden = !!farm?.guest || eggCheck.checked || !!run.file;
    summary.hidden = eggCheck.checked || run.photo;
    if (!run.photo && !eggCheck.checked) trackBirds(run, boxes.filter(b => !b.egg));
    for (const box of boxes) {
      // Single-egg mode allows weaker candidates, never writing them to the ledger.
      if (eggCheck.checked ? !box.egg : box.egg && box.score < 0.6) continue;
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
      const t = box.egg || run.photo ? null : tracker.tracks[birds - 1];
      const label = (box.egg ? "Egg " : run.photo ? "Bird " : (t.tag || "#" + t.id) + " ") +
        Math.round(box.score * 100) + "%" + behaviour.label(t) + (t?.estimate ? " · " + t.estimate : "");
      if (t && t.trail.length > 1) {
        context.beginPath();
        context.strokeStyle = "#fff9";
        for (const [x, y] of t.trail) context.lineTo(x * width, y * height);
        context.stroke();
      }
      context.fillStyle = context.strokeStyle = box.egg ? "#ffdc68" : "#84fac0";
      context.strokeRect(x, y, box.w * width, box.h * height);
      const size = Math.min(width, Math.ceil(context.measureText(label).width) + 10);
      const tx = Math.min(Math.max(x, 0), width - size),
        ty = Math.max(y - 21, 0);
      context.fillRect(tx, ty, size, 21);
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
    if (run.file && !run.photo) {
      run.overlay = context.getImageData(0,0,width,height);
      if (run.video.paused) run.lastFrame = run.overlay;
    }
    if (!run.photo && !eggCheck.checked) watch.draw(context,width,height);
    const counts = eggCheck.checked
      ? "Live · Possible eggs " + eggs
      : (run.photo ? "Photo" : run.file ? "Video" : "Live") + " · Birds " + birds + " · Eggs " + eggs;
    const version = run.combined ? "Combined" : run.version;
    status.textContent = version ? counts + " · " + version : counts;
    if (!run.file && monitoring.checked && !gesture && !eggCheck.checked) {
      const tag = nestVisit.update(tracker.tracks, region, eggs, performance.now());
      if (tag) {
        suggestion.hidden = false;
        suggestion.innerHTML = '<p>An extra egg appeared after ' + esc(tag) +
          ' visited the nest. Confirm only if you saw which bird laid it.</p>' +
          '<button class="link" data-hen="' + esc(tag) + '">Review bird</button> ' +
          '<button class="link" data-dismiss>Dismiss</button>';
        suggestion.onclick = e => { if (e.target.closest("button")) suggestion.hidden = true; };
      }
    }
    observe(run, birds, eggs);
  }
  async function toggle(file = null, isPhoto = false) {
    if (current) return stop();
    if (
      (!file && !navigator.mediaDevices?.getUserMedia) ||
      !window.Worker ||
      !window.WebAssembly
    ) {
      status.textContent =
        "Open the HTTPS dashboard directly in an updated Chrome or Safari browser.";
      return;
    }
    watch.reset();
    summary.hidden = true;
    zoneNote.textContent = "Drag around the nest to limit egg counting.";
    tracker = new BirdTracker();
    resetBirds();
    if (file) {
      sync.checked = monitoring.checked = eggCheck.checked = false;
      sync.disabled = monitoring.disabled = flip.disabled = eggCheck.disabled = true;
      select([]);
      resetBirds();
    }
    reset();
    const video = document.createElement(isPhoto ? "img" : "video");
    if (isPhoto) { video.className="local-photo"; video.alt="Selected photo"; }
    video.muted = true;
    video.playsInline = true;
    video.setAttribute("aria-hidden","true");
    canvas.before(video);
    mode.disabled = true;
    const run = (current = { video, photo:isPhoto, controller: new AbortController() });
    button.textContent = "Stop camera";
    status.textContent = "Allow camera access on this device…";
    try {
      if (isPhoto) {
        button.textContent = "Close photo";
        status.textContent = "Opening photo…";
        run.file = URL.createObjectURL(file);
        reset();
        zoneNote.textContent = "Photo preview only";
        video.src=run.file;
        await video.decode();
        if (Math.max(video.naturalWidth,video.naturalHeight)>12*Math.min(video.naturalWidth,video.naturalHeight))
          throw Error("Image too wide");
      } else if (file) {
        button.textContent = "Close video";
        status.textContent = "Opening local video…";
        run.file = URL.createObjectURL(file);
        reset();
        video.onerror = () => {
          if (current === run) stop("Cannot decode this clip. Try an H.264 MP4.");
        };
        video.onended = () => {
          if (current === run) pause.textContent = "Replay";
        };
        video.src = run.file;
        await video.play();
        video.pause();
        video.currentTime = 0;
      } else {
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
      }
      if (current !== run) return;
      status.textContent = "Loading detector · Keep this tab open…";
      const options = {headers:{ Authorization: "Bearer " + sessionStorage.keyFarm },
        signal:run.controller.signal};
      const fail = () => {
        if (current === run) stop("Detector unavailable. Try Standard or check your connection.");
      };
      run.watchdog = setTimeout(fail,120000);
      const res = await fetch("/api/mobile/model",options);
      if (!res.ok) return fail();
      run.version = res.headers.get("X-Model-Version");
      run.base = await res.arrayBuffer();
      const combined = mode.value==="combined" || mode.value==="detail";
      const supported = res.headers.get("X-Model-SHA256")===trialBase &&
        typeof OffscreenCanvas!=="undefined" && window.crypto?.subtle;
      let extras;
      if (combined && supported) {
        status.textContent="Loading combined trial · Keep this tab open…";
        try {
          const data = await Promise.all(["model3","check","cage"].map(async key=>{
            const asset=await fetch("/api/mobile/combined/"+key,options);
            if (!asset.ok) throw Error("Trial unavailable");
            return [key,await asset.arrayBuffer()];
          }));
          extras=Object.fromEntries(data);
        } catch { /* Fall back to the regular detector if the trial is unavailable. */ }
      }
      let verifier;
      if (mode.value === "trial" && res.headers.get("X-Model-SHA256") === trialBase &&
          typeof OffscreenCanvas !== "undefined" && crypto.subtle) {
        try {
          const check = await fetch("/api/mobile/scene14",options);
          if (check.ok) {
            const buffer = await check.arrayBuffer();
            const hash = new Uint8Array(await crypto.subtle.digest("SHA-256",buffer));
            if (Array.from(hash,b=>b.toString(16).padStart(2,"0")).join("") === trialHash)
              verifier = buffer;
          }
        } catch { /* The standard detector can continue without the trial. */ }
      }
      function launch(kind) {
        if (current !== run) return;
        run.combined = kind==="combined";
        run.deep = run.combined && (isPhoto || mode.value==="detail");
        run.trial = kind!=="standard";
        run.fallback = mode.value!=="standard" && !run.trial;
        const script = run.combined ? "combined" : run.trial ? "consensus" : "detector";
        const worker = (run.worker = new Worker("/static/"+script+".mjs",{type:"module"}));
        const unavailable = run.unavailable = () => {
          if (current !== run || run.worker!==worker) return;
          if (!run.trial || !run.base) return fail();
          clearTimeout(run.timer);
          clearInterval(run.photoTimer);
          clearTimeout(run.watchdog);
          worker.terminate();
          status.textContent = "Trial unavailable · Loading Standard…";
          run.width=0;
          run.mean=null;
          run.updateAt=0;
          resetBirds();
          reset();
          launch("standard");
        };
        clearTimeout(run.watchdog);
        run.watchdog=setTimeout(unavailable,60000);
        worker.onerror = unavailable;
        worker.onmessage = ({data}) => {
          if (current !== run || run.worker !== worker) return;
          if (data.error) return unavailable();
          clearTimeout(run.watchdog);
          if (data.ready) {
            if (isPhoto) {
              status.textContent = run.deep ? "Checking photo from several views…" : "Checking photo…";
              if (run.deep) run.photoTimer=setInterval(()=>{
                speed.textContent = "Detailed scan · " + Math.floor((performance.now()-run.started)/1000) +
                  "s elapsed · Close photo to cancel";
              },1000);
            }
            else if (run.file) {
              pause.hidden = false;
              pause.textContent = "Play";
              zoneNote.textContent = "Select Feeder or Water and draw on this frame, then press Play.";
            }
            return capture(run);
          }
          clearInterval(run.photoTimer);
          display(run,data.boxes);
          if (run.photo) {
            worker.terminate();
            run.base=null;
            return;
          }
          // Keep playback independent. Never queue frames. Leave idle time
          // for compositing, touch events and cooling on slower phones.
          const rest=run.combined ? Math.max(45,Math.min(350,run.mean*.22)) : 12;
          run.timer = setTimeout(() => capture(run),
            Math.max(rest,(run.combined ? 165 : 80)-(performance.now()-run.started)));
        };
        if(run.combined) {
          worker.postMessage({model:run.base,...extras},Object.values(extras));
          extras=null;
        } else if(run.trial) worker.postMessage({model:run.base,verifier},[verifier]);
        else worker.postMessage({model:run.base},[run.base]);
      }
      launch(extras ? "combined" : verifier ? "trial" : "standard");
    } catch (error) {
      if (current === run)
        stop(
          isPhoto ? "Could not check this photo. Try a JPG or PNG and check your connection." : error.name === "NotAllowedError"
            ? "Camera blocked. Allow camera access in browser settings and retry."
            : "Cannot start camera. Close other camera apps and check your connection.",
        );
    }
  }
  return {
    toggle,
    stop,
    select,
    station(bounds) {
      const key = watch.zone.value;
      if (!current || key === "nest" || eggCheck.checked) return false;
      if (bounds[2]-bounds[0] < .025 || bounds[3]-bounds[1] < .025)
        throw Error("Draw a larger station.");
      watch.zones = {...watch.zones, [key]:bounds};
      zoneNote.textContent = key + " marked. Keep the camera in place.";
      redraw();
      return true;
    },
    drag(value) {
      gesture = value;
    },
  };
}
