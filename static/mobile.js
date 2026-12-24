function browserCamera(panel, canvas, status, button) {
  const flip = panel.querySelector("#flip"),
    sync = panel.querySelector("#sync-counts");
  const note = panel.querySelector("#sync-note");
  const small = document.createElement("canvas");
  small.width = small.height = 224;
  const sceneContext = small.getContext("2d",{willReadFrequently:true});
  const watch = new QuailWatch(panel);
  const summary = panel.querySelector("#watch");
  const tools = panel.querySelector("#live-tools");
  const clip = panel.querySelector("#clip-file");
  const open = panel.querySelector("#open-clip");
  const pause = panel.querySelector("#pause-clip");
  const elapsed = panel.querySelector("#clip-time");
  const zoneNote = panel.querySelector("#zone-note");
  const clearStations = panel.querySelector("#clear-stations");
  const clearNest = panel.querySelector("#full-frame");
  summary.ontoggle = () => {
    if (!current) return;
    zoneNote.parentElement.hidden = !summary.open && clearNest.hidden && clearStations.hidden;
    if (!summary.open) watch.zone.value = "nest";
  };
  open.onclick = () => clip.click();
  clip.onchange = () => {
    const file = clip.files[0];
    if (!file) return;
    clip.value = "";
    const photo = file.type.startsWith("image/") || /\.(jpe?g|png|webp)$/i.test(file.name);
    if (photo && (file.size>24*1024*1024 ||
        !["","image/jpeg","image/png","image/webp"].includes(file.type))) {
      status.textContent = "Choose a JPG, PNG or WebP photo up to 24 MB.";
      return;
    }
    toggle(file, photo);
  };
  pause.onclick = async () => {
    const run = current;
    if (!run?.file || run.photo || !run.width) return;
    if (run.video.ended) {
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
  clearStations.onclick = () => {
    watch.zones = {};
    clearStations.hidden = true;
    watch.zone.value = "nest";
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
  monitoring.onchange = () => {
    resetBirds();
    reset();
  };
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
    const save = !run.file && monitoring.checked && !farm?.guest;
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
    note.hidden = !current;
    note.textContent = current?.photo ? "Photo preview · No farm updates" :
      current?.file ? "Video preview · No farm updates" :
      farm?.guest ? "Camera pass · Private preview only" :
      sync.checked && monitoring.checked ? "Nest counts and linked activity enabled" :
      sync.checked ? "Saving stable nest counts" :
      monitoring.checked ? "Saving linked bird activity" : "Preview only · Farm saving is off";
  }
  sync.onchange = reset;
  function stop(message = "Camera off") {
    const run = current;
    if (!run) return;
    current = null;
    run.controller.abort();
    if (!run.photo) {
      run.video.srcObject?.getTracks().forEach((track) => track.stop());
      run.video.srcObject = null;
    }
    run.video.remove();
    open.hidden = false;
    if (run.file) {
      if (!run.photo) run.video.pause();
      run.video.removeAttribute("src");
      if (!run.photo) run.video.load();
      URL.revokeObjectURL(run.file);
    }
    pause.hidden = true;
    elapsed.textContent = "";
    flip.hidden = true;
    tools.hidden = true;
    zoneNote.parentElement.hidden = true;
    summary.hidden = !watch.records.size;
    summary.open = false;
    watch.output.textContent = watch.records.size ? "Session ended · Save the CSV before starting again." : "";
    run.worker?.terminate();
    clearTimeout(run.timer);
    clearTimeout(run.watchdog);
    monitoring.checked = false;
    resetBirds();
    summary.querySelector("summary").textContent = "Last session";
    panel.querySelector("#bird-options").hidden = true;
    canvas.hidden = true;
    canvas.width = 0;
    button.textContent = "Start camera";
    status.textContent = message;
    sync.checked = false;
    gesture = null;
    reset();
  }
  // Release the camera on navigation. A hidden tab must never accrue inactivity.
  window.addEventListener("pagehide", () => stop());
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && current?.video.srcObject) stop("Camera stopped · Start again when ready");
  });
  function select(bounds) {
    if (
      bounds.length &&
      (bounds[2] - bounds[0] < 0.04 || bounds[3] - bounds[1] < 0.04)
    )
      throw Error("Drag a larger box around the nest.");
    region = bounds;
    clearNest.hidden = !bounds.length;
    if (current) zoneNote.parentElement.hidden = !summary.open && clearNest.hidden && clearStations.hidden;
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
    if (run.file || !sync.checked || pending || gesture) return;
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
    if (document.hidden && !run.photo) {
      clearTimeout(run.watchdog);
      run.timer = setTimeout(() => capture(run),500);
      return;
    }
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
    run.watchdog = setTimeout(run.unavailable,run.deep ? 120000 : 60000);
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
    if (run.width && (run.width !== width || run.height !== height)) {
      select([]);
      watch.zones = {};
      clearStations.hidden = true;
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
    if (run.combined) {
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
    canvas.hidden = false;
    context.lineWidth = 2;
    context.font = "bold 15px sans-serif";
    let birds = 0,
      eggs = 0;
    if (!run.photo) trackBirds(run, boxes.filter(b => !b.egg));
    for (const box of boxes) {
      if (box.egg && box.score < 0.60) continue;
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
        Math.round(box.score * 100) + "%" + (t?.estimate ? " · " + t.estimate : "");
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
    if (!run.photo) watch.draw(context,width,height);
    const source = run.photo ? "Photo" : run.file ? "Video" : "Live";
    status.textContent = source + " · Birds " + birds + " · Eggs " + eggs +
      (run.combined ? " · Trial" : " · Basic fallback");
    if (!run.file && monitoring.checked && !gesture) {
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
    summary.open = false;
    open.hidden = true;
    clearStations.hidden = true;
    zoneNote.textContent = "Drag around a nest to count eggs in that area.";
    sync.checked = monitoring.checked = false;
    sync.disabled = monitoring.disabled = !!file || !!farm?.guest;
    select([]);
    resetBirds();
    const video = document.createElement(isPhoto ? "img" : "video");
    if (isPhoto) { video.className="local-photo"; video.alt="Selected photo"; }
    video.muted = true;
    video.playsInline = true;
    video.setAttribute("aria-hidden","true");
    canvas.before(video);
    const run = (current = { video, photo:isPhoto, controller: new AbortController() });
    summary.querySelector("summary").textContent = file ? "Activity & zones" : "Monitoring options";
    button.textContent = "Stop camera";
    status.textContent = "Allow camera access on this device…";
    try {
      if (isPhoto) {
        button.textContent = "Close photo";
        status.textContent = "Opening photo…";
        run.file = URL.createObjectURL(file);
        reset();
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
        if (current === run) stop("Detector unavailable. Check your connection and try again.");
      };
      run.watchdog = setTimeout(fail,120000);
      // A signed-in trial download checks eligibility before loading the specialists.
      // Fetch the regular detector only on fallback and transfer each buffer once.
      async function load(path) {
        const res = await fetch("/api/mobile/"+path,options);
        if (!res.ok) throw Error("Detector unavailable");
        return res.arrayBuffer();
      }
      async function basic() {
        if(current !== run) return;
        status.textContent = "Loading basic fallback…";
        clearTimeout(run.watchdog);
        run.watchdog = setTimeout(fail,120000);
        try {
          const model=await load("model");
          launch(false,{model});
        } catch { fail(); }
      }
      if (typeof OffscreenCanvas==="undefined" || !window.crypto?.subtle)
        return basic();
      let assets;
      try {
        const model=await load("combined/balanced");
        if(current !== run)return;
        const [model3,check,cage]=await Promise.all(
          ["model3","verify","cage"].map(key=>load("combined/"+key)));
        assets={model,model3,check,cage};
      } catch { return basic(); }
      function launch(combined,buffers) {
        if (current !== run) return;
        run.combined = combined;
        run.deep = combined && isPhoto;
        const script = combined ? "balanced" : "detector";
        const worker = run.worker = new Worker("/static/"+script+".mjs",{type:"module"});
        const unavailable = run.unavailable = () => {
          if (current !== run || run.worker !== worker) return;
          if (!combined) return fail();
          worker.terminate();
          clearTimeout(run.timer);
          clearTimeout(run.watchdog);
          run.width = 0;
          run.frameTime = null;
          run.mean = null;
          sync.checked = monitoring.checked = false;
          resetBirds();
          reset();
          run.worker = null;
          void basic();
        };
        worker.onerror = unavailable;
        worker.onmessage = ({data}) => {
          if (current !== run || run.worker !== worker) return;
          if (data.error) return unavailable();
          clearTimeout(run.watchdog);
          if (data.ready) {
            if (run.photo) status.textContent = run.deep ? "Checking photo · Trial…" : "Checking photo…";
            return capture(run);
          }
          if (!run.showing) {
            run.showing = true;
            summary.hidden = tools.hidden = run.photo;
            panel.querySelector("#bird-options").hidden = !!farm?.guest || !!run.file;
            flip.hidden = !!run.file;
            if (run.file && !run.photo) {
              pause.hidden = false;
              pause.textContent = "Play";
            }
            reset();
          }
          display(run,data.boxes);
          if (run.photo) {
            worker.terminate();
            return;
          }
          // Keep video playback independent. Sample the latest frame after each check.
          const rest = Math.max(16,Math.min(250,run.mean*.15));
          run.timer = setTimeout(() => capture(run),
            Math.max(rest,100-(performance.now()-run.started)));
        };
        clearTimeout(run.watchdog);
        run.watchdog = setTimeout(unavailable,60000);
        worker.postMessage(buffers,Object.values(buffers));
      }
      launch(true,assets);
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
      if (!current || key === "nest") return false;
      if (bounds[2]-bounds[0] < .025 || bounds[3]-bounds[1] < .025)
        throw Error("Draw a larger station.");
      watch.zones = {...watch.zones, [key]:bounds};
      clearStations.hidden = false;
      zoneNote.textContent = key + " marked. Keep the camera in place.";
      redraw();
      return true;
    },
    drag(value) {
      gesture = value;
    },
  };
}
