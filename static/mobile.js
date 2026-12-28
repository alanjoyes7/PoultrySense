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
  const timing = panel.querySelector("#check-time");
  const scanSummary = panel.querySelector("#scan-summary");
  const outlineHelp = panel.querySelector("#outline-help");
  const processorNote = panel.querySelector("#processor-note");
  const angle = panel.querySelector("#view-angle");
  const turn = panel.querySelector("#detection-turn");
  const turnNote = panel.querySelector("#turn-note");
  const fixedView = panel.querySelector("#fixed-view");
  fixedView.onchange=()=>{
    const run=current;
    if(!run || run.file) return;
    run.fixed=fixedView.checked;
    resetTiming(run);
    invalidate(run);
    run.refresh=true;
    outlineHelp.hidden=!run.combined || run.fixed;
    if(!run.busy) schedule(run,0);
  };
  const scanState = panel.querySelector("#scan-state");
  turn.onchange=()=>{
    const run=current;
    if(!run?.combined || run.photo) return;
    if(run.reviewing || run.seeking) {turn.value=String(run.turn);return;}
    run.turn=Number(turn.value);
    resetTiming(run);
    sync.checked=monitoring.checked=false;
    invalidate(run);
    if(run.file) resetBirds();
    run.observed=run.previousView=null;
    reset();
    run.refresh=true;
    status.textContent="Checking orientation…";
    if(!run.busy) schedule(run,0);
  };
  const reviewOptions = panel.querySelector("#review-options");
  const review = panel.querySelector("#step-review");
  const gap = panel.querySelector("#observation-gap");
  const clip = panel.querySelector("#clip-file");
  const open = panel.querySelector("#open-clip");
  const pause = panel.querySelector("#pause-clip");
  const elapsed = panel.querySelector("#clip-time");
  const zoneNote = panel.querySelector("#zone-note");
  const clearStations = panel.querySelector("#clear-stations");
  const clearNest = panel.querySelector("#full-frame");
  const tabs = [...panel.querySelectorAll("#camera-tabs button")];
  function selectTool(name) {
    panel.dataset.tool = name;
    for (const tab of tabs) {
      const selected = tab.dataset.tool === name;
      tab.setAttribute("aria-pressed", String(selected));
      panel.querySelector("#" + tab.getAttribute("aria-controls")).hidden = !selected;
    }
    zoneNote.parentElement.hidden = !current || !summary.open || name !== "areas";
  }
  for (const tab of tabs) tab.onclick = () => selectTool(tab.dataset.tool);
  summary.ontoggle = () => {
    if (current) selectTool(panel.dataset.tool);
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
  // Review stays paused at the media element level. Seek only after the
  // preceding frame finishes, so a slow detector cannot skip observations.
  function pauseClip(run) {
    clearTimeout(run.advance);
    run.reviewing=false;
    turn.disabled=false;
    if (!run.video.paused) {
      run.video.pause();
      freeze(run);
    }
    review.disabled=false;
    pause.textContent=run.complete ? "Replay" : "Resume";
  }
  function advance(run) {
    if(current!==run || !run.reviewing || run.busy || run.seeking || run.refresh) return;
    const video=run.video;
    const target=run.nextTime ?? (run.frameTime+500)/1000;
    if(target>=video.duration) {
      run.complete=true;
      pauseClip(run);
      note.textContent="Review complete · Save the activity CSV before replaying.";
      return;
    }
    run.nextTime=null;
    run.seeking=true;
    run.refresh=true;
    run.layer=run.outlines=null;
    paint(run);
    run.seekLimit=setTimeout(()=>{
      if(current!==run || !run.seeking) return;
      run.seeking=run.refresh=false;
      pauseClip(run);
      review.checked=false;
      status.textContent="Could not seek in this file. Resume normal playback.";
    },10000);
    video.currentTime=target;
  }
  function nextCheck(run) {
    clearTimeout(run.advance);
    // Let the user see the completed boxes, even on a very fast device.
    run.advance=setTimeout(()=>advance(run),Math.max(350,500-(performance.now()-run.started)));
  }
  pause.onclick = async () => {
    const run = current;
    if (!run?.file || run.photo || !run.width) return;
    if(run.reviewing || !run.video.paused) return pauseClip(run);
    if(run.seeking || (run.complete && run.busy)) return;
    if (run.video.ended || run.complete) {
      watch.records.clear();
      watch.download.disabled = true;
      watch.output.textContent = "";
      tracker = new BirdTracker();
      invalidate(run);
      run.complete=false;
      run.observed=null;
      run.refresh=false;
      reset();
      if(review.checked) run.nextTime=0;
      else run.video.currentTime=0;
    }
    review.disabled=true;
    pause.textContent="Pause";
    if(review.checked) {
      turn.disabled=true;
      run.reviewing=true;
      advance(run);
      return;
    }
    try {
      await run.video.play();
      if(current===run && !run.busy) schedule(run,0);
    } catch {
      if(current===run) pauseClip(run);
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
    if (current?.width && !current.photo && !canvas.hidden) paint(current);
  }
  const monitoring = panel.querySelector("#monitor-birds");
  const linkPanel = panel.querySelector("#bird-links");
  const number = panel.querySelector("#track-number");
  const bird = panel.querySelector("#track-bird");
  const feedback = panel.querySelector("#track-note");
  const results = panel.querySelector("#track-results");
  const suggestion = panel.querySelector("#laying-suggestion");
  let tracker = new BirdTracker(), nestVisit = new NestVisit(), scanned = -Infinity;
  function showLinks(count) {
    if (!current || current.file) return;
    const heading = summary.querySelector("summary");
    const text = "Camera tools" + (!monitoring.checked ? "" :
      count ? " · " + count + " linked" : " · No birds linked");
    if (heading.textContent !== text) heading.textContent = text;
  }
  function resetBirds() {
    showLinks(0);
    tracker = new BirdTracker();
    watch.segment++;
    nestVisit = new NestVisit();
    scanned = -Infinity;
    linkPanel.hidden = !monitoring.checked;
    results.textContent = "";
    suggestion.hidden = true;
    feedback.textContent = "";
    number.replaceChildren();
    bird.replaceChildren();
  }
  monitoring.onchange = () => {
    if(current) resetTiming(current);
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
    const save = !run.file && monitoring.checked;
    const hens = save ? farm.hens : [];
    const now = run.file ? run.frameTime : run.started;
    // A cut between checks (including paused, seeked frames) can otherwise
    // transfer a track to an unrelated bird at the same position.
    if(run.previousView && changed(run.previousView,run.reference)) {
      resetBirds();
      candidate=null;
    }
    run.previousView=run.reference;
    const interrupted=run.observed!=null && now-run.observed>=1500;
    run.observed=now;
    if(interrupted) {
      gap.hidden=false;
      gap.textContent=run.file ?
        "A gap interrupted tracking. Pause and turn on half-second review for closer checks." :
        "Some checks took too long for continuous tracking. Gaps are excluded from activity.";
    }
    let markers = null;
    const needPairScan = save && run.markerFrame &&
      tracker.tracks.filter(t => t.tag && t.marker != null).length >= 2 &&
      boxes.some((a,i) => boxes.some((b,j) => i !== j && containsPoint(a,{x:b.cx,y:b.cy})));
    if (save && run.markerFrame && hens.some(h => h.marker != null) &&
        (now - scanned >= 450 || needPairScan)) {
      scanned = now;
      markers = readMarkers(ctx.getImageData(run.left, run.top, run.width, run.height));
    }
    const previous = tracker.tracks.filter(t => t.tag).map(t => t.tag);
    const readings = tracker.update(boxes, now, hens, markers);
    watch.update(tracker.tracks,now,run.width,run.height);
    if (!save) return;
    const tracked = tracker.tracks.filter(t => t.tag);
    showLinks(tracked.length);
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
      const summary = watch.takeWindow(tracked.find(t => t.tag === sample.tag));
      if (summary) sample.behaviour = summary;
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
      sync.checked && monitoring.checked ? "Nest counts and linked activity enabled" :
      sync.checked ? "Saving stable nest counts" :
      monitoring.checked ? "Only linked birds save activity" : "Preview only · Farm saving is off";
  }
  sync.onchange = () => {
    if(current) resetTiming(current);
    reset();
  };
  function stop(message = "Camera off") {
    const run = current;
    if (!run) return;
    window.trainingSamples?.stop();
    current = null;
    releaseFrames(run);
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
    gap.hidden = true;
    tools.hidden = true;
    selectTool("activity");
    delete panel.dataset.engine;
    resetTiming(run);
    scanState.hidden=angle.hidden=turnNote.hidden=true;
    zoneNote.parentElement.hidden = true;
    summary.hidden = !watch.records.size;
    summary.open = false;
    watch.output.textContent = watch.records.size ? "Session ended · Save the CSV before starting again." : "";
    run.worker?.terminate();
    releasePreview(run);
    clearTimeout(run.advance);
    clearTimeout(run.seekLimit);
    clearTimeout(run.timer);
    clearInterval(run.motion);
    if(run.motionFrame!=null) run.video.cancelVideoFrameCallback(run.motionFrame);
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
    if (document.hidden && current && !current.file) stop("Camera stopped · Start again when ready");
    else if (document.hidden && current?.file && !current.photo &&
        (current.reviewing || !current.video.paused)) pauseClip(current);
  });
  function select(bounds) {
    if (
      bounds.length &&
      (bounds[2] - bounds[0] < 0.04 || bounds[3] - bounds[1] < 0.04)
    )
      throw Error("Drag a larger box around the nest.");
    region = bounds;
    clearNest.hidden = !bounds.length;
    const paused = sync.checked;
    sync.checked = false;
    nestVisit = new NestVisit();
    suggestion.hidden = true;
    reset();
    if (paused) note.textContent = "Nest saving paused after area change." +
      (monitoring.checked ? " Linked activity is still on." : " Turn it back on under Save.");
    redraw();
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
  function schedule(run,delay) {
    clearTimeout(run.timer);
    run.timer=setTimeout(()=>capture(run),delay);
  }
  function freeze(run) {
    // Recheck the exact paused frame once, then leave the processor idle.
    if (run.frameTime===run.video.currentTime*1000) return;
    status.textContent="Checking paused frame…";
    invalidate(run);
    run.refresh=true;
    if (!run.busy) schedule(run,0);
  }
  function resetTiming(run) {
    run.samples=[];
    run.lastTime="";
    timing.textContent=scanSummary.textContent="";
    scanSummary.hidden=true;
  }
  function duration(ms) {
    return ms<1000 ? Math.round(ms)+" ms" : (ms/1000).toFixed(1)+" s";
  }
  // Session-only diagnostics. A discarded view is neither an empty detection
  // nor a completed check. Ignore warm-up, preview, pause and manual controls.
  function recordCheck(run,ms) {
    const samples=run.samples;
    samples.push({ms,at:performance.now()});
    if(samples.length>10) samples.shift();
    const completed=samples.filter(sample=>sample.ms!==null);
    const valid=completed.map(s=>s.ms).sort((a,b)=>a-b);
    const n=valid.length;
    const median=n ? duration((valid[Math.floor((n-1)/2)]+valid[Math.floor(n/2)])/2) : "—";
    let text="Last "+samples.length+" · Median "+median+" · "+(samples.length-n)+" discarded";
    // Confirmation cadence includes time waiting for decoded camera frames
    // and intervening discarded work. Preview outlines never enter the rate.
    if(!run.file && n>=3) {
      const span=completed[n-1].at-completed[0].at;
      if(span>0) text+="\n"+((n-1)*1000/span).toFixed(1)+" checks/s · Slowest "+duration(valid[n-1]);
    }
    if(scanSummary.textContent!==text) scanSummary.textContent=text;
    scanSummary.hidden=false;
  }
  function invalidate(run,viewChanged=false) {
    if(viewChanged && run.busy && !run.stale) recordCheck(run,null);
    if (run.busy && !run.stale && run.combined)
      run.worker?.postMessage({cancel:run.frame});
    run.stale=true;
    releaseFrames(run);
    run.nextForeground=0;
    run.estimate=0;
    run.layer=run.outlines=null;
    candidate=null;
    if(!run.file) {
      run.previousView=null;
      resetBirds();
    }
    if (run.width) paint(run);
  }
  // Compare tiny grayscale frames. Only the presentation layer follows motion.
  // Counts, identities, activity and nest events always use the original boxes.
  const side=96;
  const proxy=document.createElement("canvas");
  proxy.width=proxy.height=side;
  const thumb=proxy.getContext("2d",{willReadFrequently:true});
  thumb.imageSmoothingQuality="high";
  function snapshot(video) {
    thumb.drawImage(video,0,0,side,side);
    const rgba=thumb.getImageData(0,0,side,side).data;
    const pixels=new Uint8Array(side*side);
    for(let i=0;i<pixels.length;i++)
      pixels[i]=(rgba[4*i]+2*rgba[4*i+1]+rgba[4*i+2])>>2;
    return pixels;
  }
  function changed(a,b) {
    // A small pan across high-contrast cage bars can change every pixel
    // without changing the scene. Also require a large brightness shift.
    const bins=new Int32Array(16);
    let diff=0, shift=0;
    for(let i=0;i<a.length;i++) {
      diff+=Math.abs(a[i]-b[i]);
      bins[a[i]>>4]++;
      bins[b[i]>>4]--;
    }
    for(const count of bins) shift+=Math.abs(count);
    return diff>36*a.length && shift>.90*a.length;
  }
  // A tray of similar eggs can keep the same color distribution after a
  // large pan or zoom. Match the whole arrangement instead of letting each
  // old box independently attach itself to a different egg.
  function trayShift(ref,now,limit=44) {
    let best=Infinity, x=0,y=0;
    function check(dx,dy) {
      const shift=dy*side+dx;
      let cost=0;
      for(let row=16;row<80;row+=4) {
        for(let i=row*side+16;i<row*side+80;i+=4) cost+=Math.abs(ref[i]-now[i+shift]);
        if(cost>=best) return;
      }
      best=cost; x=dx; y=dy;
    }
    check(0,0);
    if(best<5*256) return {x:0,y:0};
    // A flat reference has no landmarks. A moving bird could otherwise
    // pull the entire arrangement toward a patch of empty background.
    let lo=255,hi=0;
    for(let y=16;y<80 && hi-lo<16;y+=4) {
      for(let i=y*side+16;i<y*side+80;i+=4) {
        lo=Math.min(lo,ref[i]);
        hi=Math.max(hi,ref[i]);
      }
    }
    if(hi-lo<16) return best<=limit*256 ? {x:0,y:0} : null;
    for(let dy=-16;dy<=16;dy+=2) for(let dx=-16;dx<=16;dx+=2) check(dx,dy);
    const bx=x,by=y;
    for(let dy=by-1;dy<=by+1;dy++) for(let dx=bx-1;dx<=bx+1;dx++)
      if(Math.abs(dx)<=16 && Math.abs(dy)<=16) check(dx,dy);
    return best<=limit*256 ? {x,y} : null;
  }
  function lostView(run,now) {
    if(changed(run.reference,now)) return true;
    if(run.dense) return !trayShift(run.reference,now);
    // A sideways pan over the same bird and eggs may leave brightness
    // unchanged. Discard a check if the arrangement no longer lines up.
    return run.mixed && !trayShift(run.reference,now,56);
  }
  function scanFeedback(run) {
    if(run.photo || !run.combined) return;
    const elapsed=performance.now()-run.started;
    let msg=run.lastTime ? (run.fixed ? "Fixed · "+run.lastTime+" per check" : "Only solid boxes count") : "Checking";
    if(run.stale) msg="View changed";
    else if(run.layer?.overlap) msg="Check overlapping birds";
    else if(run.outlines?.foreground && run.outlines.items.some(i=>!i.hidden))
      msg="Possible sighting · Unconfirmed";
    else if(run.busy && (elapsed>=1000 || run.estimate)) {
      const preview=run.estimate && !run.layer?.items.length;
      const oldCount=run.layer?.items.length && performance.now()-run.layer.at>1500;
      const label=preview ? run.estimate+" possible eggs" : run.dense ? "Checking tray" :
        oldCount ? "Updating last count" : "Checking";
      msg=label+(elapsed>=1000 ? " · "+Math.floor(elapsed/1000)+"s" : "");
    }
    if(scanState.textContent!==msg) scanState.textContent=msg;
  }
  function follow(item,ref,now) {
    const b=item.box;
    const x=Math.round(b.cx*side), y=Math.round(b.cy*side);
    const rx=Math.min(9,Math.max(2,Math.round(b.w*side*.36)),x,side-1-x);
    const ry=Math.min(9,Math.max(2,Math.round(b.h*side*.36)),y,side-1-y);
    if(rx<1 || ry<1) return false;
    const sx=Math.ceil(rx/3), sy=Math.ceil(ry/3);
    // Match against the actual detection frame, never a chain of predictions.
    // Penalize displacement, and hide the outline if its patch disappeared.
    function error(dx,dy) {
      if(x+dx<rx || x+dx+rx>=side || y+dy<ry || y+dy+ry>=side) return Infinity;
      const shift=dy*side+dx;
      let diff=0,n=0;
      for(let j=y-ry;j<=y+ry;j+=sy) for(let k=x-rx;k<=x+rx;k+=sx) {
        const i=j*side+k;
        diff+=Math.abs(ref[i]-now[i+shift]);
        n++;
      }
      return diff/n + .55*(Math.abs(dx)+Math.abs(dy));
    }
    let best=error(0,0), bx=0, by=0;
    if(best>7) {
      for(let dy=item.dy-4;dy<=item.dy+4;dy++) for(let dx=item.dx-4;dx<=item.dx+4;dx++) {
        if(Math.abs(dx)>12 || Math.abs(dy)>12)continue;
        const cost=error(dx,dy);
        if(cost+1<best) {best=cost; bx=dx; by=dy;}
      }
    }
    const hidden=best>32;
    const moved=hidden!==!!item.hidden || item.dx!==bx || item.dy!==by;
    item.hidden=hidden;
    item.dx=bx;
    item.dy=by;
    return moved;
  }
  // Keep at most one optional job for the latest view during a long scan.
  // Reuse two downloaded weights. A failure here must never stop monitoring.
  function releasePreview(run) {
    clearTimeout(run.quick?.timeout);
    run.quick?.worker.terminate();
    run.quick=run.previewWeights=run.outlines=null;
  }
  function canPreview(run) {
    return current===run && !run.fixed && !document.hidden && !run.video.paused &&
      !run.stale && run.busy && !run.reviewing && run.video.readyState>=2;
  }
  function previewChanged(a,b) {
    // An egg entering a corner barely changes the average over the frame.
    // Look for a local change in an 8x8 patch of the 96x96 motion image.
    for(let y=0;y<side;y+=8) for(let x=0;x<side;x+=8) {
      let strong=0;
      for(let j=y;j<y+8;j+=2) for(let i=j*side+x;i<j*side+x+8;i+=2)
        if(Math.abs(a[i]-b[i])>=18 && ++strong>=5) return true;
    }
    return false;
  }
  async function refreshPreview(run,ref,at) {
    if(!canPreview(run) || run.quick?.busy || (!run.quick && !run.previewWeights)) return;
    try {
      if(!run.quick) {
        // Initialize in parallel with the first check, before any movement.
        const worker=new Worker("/static/balanced.mjs",{type:"module"});
        const q=run.quick={worker,busy:true,next:0};
        const failed=()=>{if(run.quick===q) releasePreview(run);};
        worker.onerror=worker.onmessageerror=failed;
        q.timeout=setTimeout(failed,5000);
        worker.onmessage=({data})=>{
          if(run.quick!==q) return;
          clearTimeout(q.timeout);
          q.busy=false;
          if(data.previewReady) return;
          const cost=performance.now()-q.at;
          if(!data.outlines) return failed();
          q.next=q.at+Math.max(100,cost*1.4);
          if(cost>700 || !canPreview(run) || run.frame!==q.frame || !data.outlines.length ||
              changed(q.ref,snapshot(run.video))) return;
          display(run,data.outlines,true,q.ref,q.at,{checkedHints:true});
        };
        worker.postMessage(run.previewWeights,Object.values(run.previewWeights));
        run.previewWeights=null;
        return;
      }
      const q=run.quick;
      if(at<q.next || at-run.started<65 || run.dense) return;
      const last=q.frame===run.frame ? q.ref : run.reference;
      if(!previewChanged(ref,last)) return;
      Object.assign(q,{busy:true,frame:run.frame,at,ref});
      const {width,height,top,left,zoom}=run;
      const scale=zoom ? Math.min(2,run.video.videoWidth/width) : 1;
      const bitmap=await createImageBitmap(run.video,{
        resizeWidth:Math.round(width*scale),resizeHeight:Math.round(height*scale),resizeQuality:"low"
      });
      if(q!==run.quick || !canPreview(run) || q.frame!==run.frame) {
        q.busy=false;
        bitmap.close();
        return;
      }
      q.timeout=setTimeout(()=>{if(run.quick===q) releasePreview(run);},3000);
      try { q.worker.postMessage({quick:true,zoom,bitmap,width,height,top,left,turn:run.turn},[bitmap]); }
      catch { bitmap.close(); releasePreview(run); }
    } catch { releasePreview(run); }
  }
  function align(layer,now,arrangement) {
    let moved=false;
    if(layer.compact) {
      // Dots on a clutch belong to one arrangement. Matching their tiny
      // patches individually can pull an egg onto a feather or a cage bar.
      const shift=arrangement ?? trayShift(layer.ref,now,layer.mixed ? 56 : 44);
      for(const item of layer.items) {
        if(!item.box.egg) {
          if(follow(item,layer.ref,now)) moved=true;
          continue;
        }
        const x=shift?.x??0, y=shift?.y??0;
        const cx=item.box.cx+x/side,cy=item.box.cy+y/side;
        const hidden=!shift || cx<0 || cx>1 || cy<0 || cy>1;
        if(item.dx!==x || item.dy!==y || !!item.hidden!==hidden) moved=true;
        Object.assign(item,{dx:x,dy:y,hidden});
      }
      return moved;
    }
    for(let i=0;i<Math.min(40,layer.items.length);i++)
      if(follow(layer.items[i],layer.ref,now)) moved=true;
    return moved;
  }
  // Age from capture, including worker latency. Patch matching can follow
  // the background long after a small bird has walked away.
  function expireBirds(run,layer,at,preview,now) {
    if(run.photo || run.video.paused || at-layer.at<1250) return false;
    const before=layer.items.length;
    // A fixed camera can still have a usable result on a slow processor.
    // Require the original, unshifted bird patch to be nearly unchanged.
    layer.items=layer.items.filter(({box:b})=>{
      if(b.egg) return true;
      if(at-layer.at>=3000 || run.video.readyState<2) return false;
      now??=snapshot(run.video);
      let diff=0,n=0;
      for(let y=Math.max(0,Math.floor(b.y*side));y<Math.min(side,(b.y+b.h)*side);y++)
        for(let x=Math.max(0,Math.floor(b.x*side));x<Math.min(side,(b.x+b.w)*side);x++) {
          const i=y*side+x;
          diff+=Math.abs(layer.ref[i]-now[i]);
          n++;
        }
      return diff<6*n;
    });
    const removed=before!==layer.items.length;
    if(removed) layer.overlap=false;
    if(!preview && (removed || !before))
      status.textContent=status.textContent.replace(/^(Live|Video) · /,"Last check · ");
    return removed;
  }
  function startMotion(run) {
    if(run.motionFrame!=null || run.motion!=null) return;
    const video=run.video;
    if(!video.requestVideoFrameCallback || !video.cancelVideoFrameCallback) {
      run.motion=setInterval(()=>motion(run),80);
      return;
    }
    // Follow decoded frames, not a timer drifting against camera playback.
    // React to new arrivals as well as small flocks while tracking is cheap.
    let next=0, cost=0;
    function tick(now) {
      if(current!==run) return;
      run.motionFrame=video.requestVideoFrameCallback(tick);
      run.freshFrame=true;
      // A fast check can finish before the next decoded camera frame.
      // Wake it here instead of polling past that frame.
      if(run.waitingFrame && video.currentTime*1000!==run.frameTime && !video.paused) {
        clearTimeout(run.timer);
        void capture(run);
      }
      if(now<next) return;
      const active=(run.layer?.items.length || 0)+(run.outlines?.items.length || 0);
      const start=performance.now();
      motion(run);
      cost=.75*cost+.25*(performance.now()-start);
      next=now+(run.fixed ? 100 : active<=8 && cost<5 && !run.dense ? 30 : 75);
    }
    run.motionFrame=video.requestVideoFrameCallback(tick);
  }
  function motion(run) {
    const video=run.video;
    if(current!==run || !run.worker || document.hidden || video.paused || video.readyState<2 ||
       video.currentTime===run.lastMotion || !run.reference) return;
    run.lastMotion=video.currentTime;
    const now=snapshot(video);
    scanFeedback(run);
    if(!run.stale && lostView(run,now)) {
      invalidate(run,true);
      status.textContent=(run.file ? "Video" : "Live")+" · Checking new view…";
      if(!run.busy && !run.seeking) schedule(run,0);
      return;
    }
    if(run.fixed) return;
    const at=performance.now();
    if(run.busy && at-run.started>1000) run.slowPreview=true;
    run.history.push({at,now});
    if(run.history.length>6) {
      // Keep the start of the scan as well as the latest motion. Dropping
      // only the oldest samples left a large jump on slow checks.
      let drop=1;
      for(let i=2;i<run.history.length-1;i++)
        if(run.history[i+1].at-run.history[i-1].at <
           run.history[drop+1].at-run.history[drop-1].at) drop=i;
      run.history.splice(drop,1);
    }
    void refreshPreview(run,now,at);
    let moved=false;
    for(const key of ["layer","outlines"]) {
      const layer=run[key];
      if(!layer) continue;
      if(expireBirds(run,layer,at,key==="outlines",now)) moved=true;
      if(!layer.items.length) continue;
      const liveHint=key==="outlines" && layer.mixed && run.busy && layer.at>=run.started;
      const arrangement=layer.mixed ? trayShift(layer.ref,now,56) : undefined;
      if(changed(layer.ref,now) || (layer.mixed && !arrangement) ||
          (key==="outlines" && !layer.tray && !liveHint && at-layer.at>(layer.foreground ? 450 : 1100))) {
        run[key]=null;
        if(key==="layer" && layer.mixed) {
          candidate=null;
          status.textContent="Checking new view…";
        }
        moved=true;
      } else if(align(layer,now,arrangement)) {
        moved=true;
        if(layer.tray && layer.items.every(i=>i.hidden)) {
          run[key]=null;
          if(key==="layer") {
            candidate=null;
            status.textContent="Checking new view…";
          }
        }
      }
    }
    if(moved) paint(run);
  }
  function releaseFrames(run) {
    run.shown?.close?.();
    run.scanSurface?.close?.();
    run.scanSurface=run.shown=null;
  }
  function freezeCameraFrame(run,video) {
    // Compatibility path for basic and older workers without bitmap return.
    const surface=run.spareCanvas ?? document.createElement("canvas");
    run.spareCanvas=null;
    if(surface.width!==video.videoWidth) surface.width=video.videoWidth;
    if(surface.height!==video.videoHeight) surface.height=video.videoHeight;
    surface.getContext("2d",{alpha:false}).drawImage(video,0,0);
    return surface;
  }
  async function capture(run) {
    run.waitingFrame=false;
    if (current !== run || run.busy || run.seeking || !run.worker) return;
    const { video } = run;
    if (document.hidden && !run.photo) {
      clearTimeout(run.watchdog);
      run.timer = setTimeout(() => capture(run),500);
      return;
    }
    if (!run.photo && run.width && !run.refresh && run.file && video.paused) return;
    if (!run.photo && !run.refresh && run.frameTime === video.currentTime * 1000) {
      clearTimeout(run.watchdog);
      run.waitingFrame=true;
      schedule(run,32);
      return;
    }
    if (!run.photo && (video.readyState < 2 || !video.videoWidth)) {
      run.timer = setTimeout(() => capture(run), 100);
      return;
    }
    run.frameTime = run.photo ? 0 : video.currentTime * 1000;
    run.freshFrame=false;
    run.started = performance.now();
    run.busy=true;
    run.frame++;
    run.estimate=0;
    run.dense=run.mixed=false;
    run.stale=run.refresh=run.zoom=false;
    // The combined worker returns the very bitmap used for inference.
    // Only pin a separate frame for workers without that capability.
    let source=video;
    if(run.fixed && !run.returnsFrame) {
      run.scanSurface=source=freezeCameraFrame(run,video);
    }
    if(!run.photo) {
      run.reference=snapshot(source);
      run.history=[];
      startMotion(run);
    }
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
      run.shown?.close?.();
      run.shown=null;
      run.layer=run.outlines=null;
      canvas.hidden=true;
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
    const packet = {left,top,width,height,turn:run.turn};
    const transfer = [];
    // Marker scans need the original canvas. Keep the original preprocessing
    // for photos and downscaled sources to avoid resampling them twice.
    run.markerFrame=!run.file && monitoring.checked && farm?.hens?.some(h=>h.marker!=null);
    const prepareHere=!run.combined || run.photo || run.markerFrame || (!run.turn && Math.max(w,h)>960);
    if (prepareHere) {
      ctx.fillStyle = "#727272";
      ctx.fillRect(0, 0, 416, 416);
      ctx.drawImage(source, left, top, width, height);
      packet.pixels = ctx.getImageData(0, 0, 416, 416).data;
      transfer.push(packet.pixels.buffer);
    }
    if (run.combined && prepareHere) {
      sceneContext.drawImage(source,0,0,224,224);
      packet.scene = sceneContext.getImageData(0,0,224,224).data;
      transfer.push(packet.scene.buffer);
    }
    if (run.combined) {
      packet.waitForModel5=run.photo || video.paused;
      if (!run.photo) {
        packet.frame=run.frame;
        packet.moving=!video.paused;
        packet.confirmOnly=run.fixed;
        packet.returnFrame=run.fixed && run.returnsFrame;
        packet.fastHints=packet.moving && !run.reviewing && !run.fixed;
        if(packet.fastHints && !run.quick && run.previewWeights)
          void refreshPreview(run,run.reference,run.started);
        const responsive=run.slowPreview || matchMedia("(pointer: coarse)").matches;
        run.quickCrowd=packet.quickCrowd=!!(packet.moving && responsive &&
          !run.reviewing && !monitoring.checked && !sync.checked);
        packet.foreground=!run.fixed && run.quickCrowd && run.started>=(run.nextForeground || 0);
        if(packet.foreground) run.nextForeground=run.started+350;
      }
      const worker = run.worker;
      try {
        const resize = Math.min(1, (run.deep ? 1600 : 960)/Math.max(w,h));
        const resizeWidth=Math.max(1,Math.round(w*resize)), resizeHeight=Math.max(1,Math.round(h*resize));
        // Some mobile browsers support bitmap transfers but cannot resize a video directly.
        let bitmap;
        if (!run.bitmapCanvas && typeof createImageBitmap==="function") {
          try { bitmap = resize===1 && !prepareHere ? await createImageBitmap(source) :
            await createImageBitmap(source,{resizeWidth,resizeHeight,resizeQuality:"low"}); }
          catch {
            // A decoder may reject bitmap resizing asynchronously. If the
            // camera advanced, rebuild all inputs from one new frame.
            if(current!==run || run.worker!==worker) return;
            if(run.fixed && video.currentTime*1000!==run.frameTime) {
              run.bitmapCanvas=new OffscreenCanvas(resizeWidth,resizeHeight);
              clearTimeout(run.watchdog);
              run.busy=false;
              return schedule(run,0);
            }
          }
        }
        if (!bitmap) {
          if (current!==run || run.worker!==worker) return;
          if (run.stale) {
            clearTimeout(run.watchdog);
            run.busy=false;
            return schedule(run,0);
          }
          if (run.bitmapCanvas?.width!==resizeWidth || run.bitmapCanvas.height!==resizeHeight)
            run.bitmapCanvas = new OffscreenCanvas(resizeWidth,resizeHeight);
          run.bitmapCanvas.getContext("2d").drawImage(source,0,0,resizeWidth,resizeHeight);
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
    if(run.stale) {
      packet.bitmap?.close();
      clearTimeout(run.watchdog);
      run.busy=false;
      return schedule(run,0);
    }
    try { run.worker.postMessage(packet,transfer); }
    catch { packet.bitmap?.close(); run.unavailable(); }
  }
  // Never replace a confirmed ID with a tentative label. When the same bird
  // is visible in both layers, show only its motion-aligned solid box.
  function overlaps(a,b) {
    if(b.hidden) return false;
    const dx=Math.abs(a.box.cx-b.box.cx+(a.dx-b.dx)/side);
    const dy=Math.abs(a.box.cy-b.box.cy+(a.dy-b.dy)/side);
    return dx<.35*(a.box.w+b.box.w) && dy<.35*(a.box.h+b.box.h);
  }
  // A small detection can be a second bird or just part of a closer bird.
  // Flag the ambiguity without discarding true positives in crowded cages.
  function overlappingBirds(items) {
    const birds=items.filter(i=>!i.box.egg).map(i=>i.box);
    return birds.some(b=>birds.some(t=>{
      const a=b.w*b.h;
      if(a<=0 || t.w*t.h<4*a || t.w*t.h<.13 || t.score<=b.score) return false;
      const w=Math.min(t.x+t.w,b.x+b.w)-Math.max(t.x,b.x);
      const h=Math.min(t.y+t.h,b.y+b.h)-Math.max(t.y,b.y);
      return w>0 && h>0 && w*h>=.85*a;
    }));
  }
  function paint(run) {
    const { width, height } = run;
    const shown=run.fixed && run.shown;
    const cw=shown?.width || width, ch=shown?.height || height;
    if(canvas.width!==cw) canvas.width=cw;
    if(canvas.height!==ch) canvas.height=ch;
    context.setTransform(cw/width,0,0,ch/height,0,0);
    if(shown) context.drawImage(shown,0,0,width,height);
    else context.clearRect(0,0,width,height);
    canvas.hidden = false;
    context.lineWidth = 2;
    context.font = "bold 15px sans-serif";
    const confirmed=run.layer?.items || [];
    // Keep the eggs themselves visible. An open ring is tentative, while a
    // filled dot belongs to a completed check.
    function markEgg(item,solid) {
      const {box,dx,dy}=item;
      const r=Math.max(2,Math.min(4,Math.min(box.w*width,box.h*height)*.16));
      context.save();
      context.setLineDash([]);
      context.beginPath();
      context.arc((box.cx+dx/side)*width,(box.cy+dy/side)*height,r,0,2*Math.PI);
      context.strokeStyle="#19232b";
      context.lineWidth=solid?2.5:3;
      context.stroke();
      context.fillStyle=context.strokeStyle="#ffdc68";
      context.lineWidth=1.5;
      if(solid) context.fill();
      else context.stroke();
      context.restore();
    }
    if(run.outlines) {
      context.setLineDash([5,4]);
      for(const item of run.outlines.items) {
        if(item.hidden || confirmed.some(b=>overlaps(item,b))) continue;
        if(run.outlines.compact && item.box.egg) {markEgg(item,false); continue;}
        const {box,dx,dy}=item;
        const x=(box.x+dx/side)*width,y=(box.y+dy/side)*height;
        const color=box.egg ? "#ffdc68" : "#84fac0";
        context.strokeStyle="#132529";
        context.lineWidth=3;
        context.strokeRect(x,y,box.w*width,box.h*height);
        context.strokeStyle=color;
        context.lineWidth=1.5;
        context.strokeRect(x,y,box.w*width,box.h*height);
        if(!run.outlines.compact && run.outlines.items.length<=3) {
          const left=Math.min(width-39,Math.max(0,x)),top=Math.max(0,y-16);
          context.fillStyle="#132529";
          context.fillRect(left,top,39,16);
          context.fillStyle=color;
          context.font="bold 12px sans-serif";
          context.fillText(box.egg ? "Egg?" : "Bird?",left+3,top+12);
        }
      }
      context.setLineDash([]);
      context.font="bold 15px sans-serif";
      context.lineWidth=2;
    }
    for (const item of confirmed) {
      const {box,track:t,dx,dy,hidden}=item;
      if(hidden) continue;
      if(run.layer.compact && box.egg) {markEgg(item,true); continue;}
      const x=(box.x+dx/side)*width, y=(box.y+dy/side)*height;
      const action = t?.estimate?.replace(/^Uncertain( · )?/, "");
      const label = (box.egg ? "Egg " : run.photo ? "Bird " : (t.tag || "#" + t.id + (t.blocked ? "?" : "")) + " ") +
        Math.round(box.score * 100) + "%" + (action ? " · " + action : "");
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
    if (!run.photo) watch.draw(context,width,height);
  }
  function display(run, boxes, preview=false, ref=run.reference, at=run.started,
                   {foreground=false,checkedHints=false}={}) {
    if(preview && run.outlines?.at>at) return;
    if(run.turn) {
      // Undo detector rotation before tracking, nest filtering or rendering.
      boxes=boxes.map(b=>{
        const cx=run.turn===1 ? b.cy : 1-b.cy;
        const cy=run.turn===1 ? 1-b.cx : b.cx;
        return {...b,cx,cy,x:cx-b.h/2,y:cy-b.w/2,w:b.h,h:b.w};
      });
    }
    let birds=0, eggs=0;
    const items=[];
    if (!preview && !run.photo) trackBirds(run, boxes.filter(b=>!b.egg));
    for(const box of boxes) {
      if(box.egg && (box.score<(preview && checkedHints ? .50 : .60) || (region.length && (
          box.cx<region[0] || box.cy<region[1] || box.cx>region[2] || box.cy>region[3])))) continue;
      const track=preview || box.egg || run.photo ? null : tracker.tracks[birds];
      if(box.egg) eggs++;
      else birds++;
      items.push({box,track,dx:0,dy:0});
    }
    const layer={items,ref,at,foreground,compact:eggs>=6,tray:eggs>=10 && !birds,mixed:run.mixed,
      overlap:!preview && birds>1 && overlappingBirds(items)};
    // Catch up before the first paint. Each match still compares with the
    // detector's original pixels. Tracker inputs never use visual offsets.
    if(!run.fixed && !run.photo && !run.video.paused && items.length) {
      if(!layer.compact) for(const sample of run.history) if(sample.at>at) align(layer,sample.now);
      if(run.video.readyState>=2) align(layer,snapshot(run.video));
    }
    if(preview) {
      run.outlines=layer;
      if(run.dense) {run.estimate=eggs;scanFeedback(run);}
    }
    else {
      run.layer=layer;
      // The optional foreground hint arrives just before an empty full-view
      // result. Leave it dashed briefly. It never enters the count or tracker.
      if(run.outlines?.at<=at && !(run.outlines.foreground && !items.length &&
          !run.video.paused && performance.now()-run.outlines.at<450)) run.outlines=null;
    }
    if(preview) {
      expireBirds(run,layer,performance.now(),true);
      paint(run);
      return;
    }
    const source = run.photo ? "Photo" : run.file ? "Video" : "Live";
    status.textContent = source + " · Birds " + birds + " · Eggs " + eggs +
      (run.combined ? "" : " · Basic fallback");
    if(run.fixed) {
      // Double buffer so zone edits during the next scan still redraw the
      // last confirmed pixels. No projected movement enters this view.
      if(run.shown?.close) run.shown.close();
      else run.spareCanvas=run.shown;
      run.shown=run.scanSurface;
      run.scanSurface=null;
    } else expireBirds(run,layer,performance.now(),false);
    paint(run);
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
    review.checked=review.disabled=false;
    reviewOptions.hidden=!file || isPhoto;
    gap.hidden=true;
    processorNote.hidden=true;
    processorNote.textContent="";
    summary.hidden = true;
    summary.open = false;
    open.hidden = true;
    clearStations.hidden = true;
    zoneNote.textContent = "Drag around a nest to count eggs in that area.";
    sync.checked = monitoring.checked = false;
    sync.disabled = monitoring.disabled = !!file;
    select([]);
    resetBirds();
    const video = document.createElement(isPhoto ? "img" : "video");
    if (isPhoto) { video.className="local-photo"; video.alt="Selected photo"; }
    video.muted = true;
    video.playsInline = true;
    video.setAttribute("aria-hidden","true");
    canvas.before(video);
    turn.disabled=false;
    turn.value="0";
    const run = (current = { video, photo:isPhoto, frame:0, turn:0, controller: new AbortController() });
    run.fixed=!file && fixedView.checked;
    panel.querySelector("#fixed-options").hidden=!!file;
    summary.querySelector("summary").textContent = file ? "Video tools" : "Camera tools";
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
        video.onseeked=()=>{
          if(current!==run || !run.seeking) return;
          clearTimeout(run.seekLimit);
          run.seeking=false;
          if(!run.busy) schedule(run,0);
        };
        video.onended = () => {
          if (current === run) {
            run.complete=true;
            pauseClip(run);
            freeze(run);
          }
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
            frameRate: { ideal: 24 },
            width: { ideal: 960 },
            height: { ideal: 720 },
          },
        });
        if (current !== run) return stream.getTracks().forEach((t) => t.stop());
        video.srcObject = stream;
        window.trainingSamples?.start(() => run.fixed && run.shown || video, () =>
          (run.layer?.items || []).filter(i => !i.hidden).map(({box:b,dx,dy}) => [
            Number(!!b.egg), b.x+dx/side, b.y+dy/side, b.x+b.w+dx/side, b.y+b.h+dy/side
          ]));
        stream.getVideoTracks()[0].onended = () => {
          if (current === run) stop("Camera disconnected. Start again.");
        };
        await video.play();
      }
      if (current !== run) return;
      status.textContent = "Loading detector · Keep this tab open…";
      const options = {headers:farmHeaders(),
        signal:run.controller.signal};
      const fail = () => {
        if (current === run) stop("Detector unavailable. Check your connection and try again.");
      };
      run.watchdog = setTimeout(fail,120000);
      // A signed-in trial download checks eligibility before loading the specialists.
      // Fetch the regular detector only on fallback and transfer each buffer once.
      async function requestAsset(path) {
        const res = await fetch("/api/mobile/"+path,options);
        if (!res.ok) throw Error("Detector unavailable");
        return res;
      }
      async function basic() {
        if(current !== run) return;
        status.textContent = "Loading basic fallback…";
        clearTimeout(run.watchdog);
        run.watchdog = setTimeout(fail,120000);
        try {
          const model=await (await requestAsset("model")).arrayBuffer();
          launch(false,{model});
        } catch { fail(); }
      }
      if (typeof OffscreenCanvas==="undefined" || !window.crypto?.subtle)
        return basic();
      async function loadCombined(calibrate) {
        try {
          const primary=await requestAsset("combined/balanced");
          if(current !== run)return;
          // Revalidate the private assets for each start, including CPU retries.
          const [plan,model,model3,check,cage]=await Promise.all([
            calibrate ? cameraProcessor.plan(run.controller.signal) : run.plan,
            primary.arrayBuffer(),
            ...["model3","verify","cage"].map(async key=>
              (await requestAsset("combined/"+key)).arrayBuffer())]);
          if(current!==run) return;
          run.plan=plan;
          launch(true,{model,model3,check,cage},plan.gpu,plan.sample);
        } catch { return basic(); }
      }
      function launch(combined,buffers,gpu=false,sample=null,cpuTiming=null) {
        if (current !== run) return;
        run.combined = combined;
        panel.dataset.engine = combined ? "balanced" : "basic";
        run.gpu = gpu;
        run.deep = combined && isPhoto;
        if(sample) status.textContent=gpu ? "Checking GPU speed · 2 of 2…" : "Checking CPU speed · 1 of 2…";
        else if(gpu) status.textContent="Starting GPU detector…";
        const script = combined ? "balanced" : "detector";
        const worker = run.worker = new Worker("/static/"+script+".mjs",{type:"module"});
        const unavailable = run.unavailable = () => {
          if (current !== run || run.worker !== worker) return;
          if (!combined) return fail();
          worker.terminate();
          releasePreview(run);
          clearTimeout(run.timer);
          clearTimeout(run.watchdog);
          clearTimeout(run.advance);
          run.width = 0;
          run.waitingFrame=false;
          run.frameTime = null;
          run.reference=null;
          releaseFrames(run);
          run.turn=0;
          turn.value="0";
          scanState.hidden=angle.hidden=turnNote.hidden=true;
          run.previousView=null;
          run.observed=null;
          canvas.hidden=true;
          run.layer=null;
          run.busy=false;
          sync.checked = monitoring.checked = false;
          resetBirds();
          reset();
          run.worker = null;
          if(threads>1) {
            // Restart the same detector if the browser cannot start WASM threads.
            run.singleThread=true;
            run.watchdog=setTimeout(fail,120000);
            void loadCombined(false);
            return;
          }
          if(gpu || sample) {
            run.plan=cameraProcessor.failed();
            status.textContent="Starting CPU detector…";
            run.watchdog=setTimeout(fail,120000);
            void loadCombined(false);
            return;
          }
          void basic();
        };
        worker.onerror = unavailable;
        worker.onmessage = ({data}) => {
          if (current !== run || run.worker !== worker) {data.checkedFrame?.close(); return;}
          if (data.requestModel5) {
            // Keep live playback on Balanced during the one optional download.
            // A stopped camera or replaced worker must not receive the reply.
            void (async()=>{
              let bytes=null;
              try {
                bytes=await (await requestAsset("combined/model5")).arrayBuffer();
              } catch { /* The worker will keep using Balanced. */ }
              if(current===run && run.worker===worker)
                worker.postMessage({model5Reply:bytes},bytes ? [bytes] : []);
            })();
            return;
          }
          if (data.error) return unavailable();
          if (data.preview) {
            if (run.stale || data.frame!==run.frame) return;
            run.zoom=!!data.zoom;
            run.dense=!!data.dense;
            run.mixed=!!data.mixed;
            if(run.mixed && !run.video.paused && run.video.readyState>=2 && lostView(run,snapshot(run.video))) {
              invalidate(run,true);
              status.textContent="Checking new view…";
              return;
            }
            if(run.fixed || !data.preview.length) return;
            display(run,data.preview,true,run.reference,run.started,data);
            if (!run.showing) status.textContent="Checking outlines…";
            return;
          }
          clearTimeout(run.watchdog);
          if (data.ready) {
            run.returnsFrame=combined && !!data.returnsFrame;
            if(gpu && !data.gpu) return unavailable();
            if(sample) {
              if(!data.timing || !data.buffers) return unavailable();
              if(!gpu) {
                worker.terminate();
                return launch(true,data.buffers,true,sample,data.timing);
              }
              run.plan=cameraProcessor.compare(cpuTiming,data.timing);
              if(!run.plan.gpu) {
                worker.terminate();
                status.textContent="Starting CPU detector…";
                return launch(true,data.buffers,false);
              }
              // Keep the warm GPU worker. No benchmark sample reaches display().
            }
            if(allowPreview && data.buffers)
              run.previewWeights={previewModel:data.buffers.model,check:data.buffers.check};
            processorNote.hidden=!combined;
            if(combined) processorNote.textContent=cameraProcessor.describe(run.plan);
            if (run.photo) status.textContent = "Checking photo…";
            else status.textContent="Checking first frame…";
            outlineHelp.hidden=!combined || run.fixed;
            angle.hidden=turnNote.hidden=scanState.hidden=!combined || run.photo;
            scanState.textContent=combined ? "Checking" : "";
            resetTiming(run);
            return capture(run);
          }
          run.busy=false;
          if (run.stale || data.skipped || (run.quickCrowd &&
              (monitoring.checked || sync.checked || run.video.paused || run.reviewing))) {
            data.checkedFrame?.close();
            if(run.quickCrowd && !run.stale && !data.skipped) run.refresh=true;
            if (run.reviewing && !run.refresh) return advance(run);
            return schedule(run,0);
          }
          if (!run.photo && !run.video.paused && run.video.readyState>=2) {
            const latest=snapshot(run.video);
            if(lostView(run,latest)) {
              data.checkedFrame?.close();
              recordCheck(run,null);
              invalidate(run);
              status.textContent="Checking new view…";
              return schedule(run,0);
            }
          }
          if (!run.showing) {
            run.showing = true;
            summary.hidden = tools.hidden = run.photo;
            const canSave = !run.file;
            panel.querySelector('[data-tool="save"]').hidden = !canSave;
            selectTool(canSave ? "save" : run.file ? "setup" : "activity");
            flip.hidden = !!run.file;
            if (run.file && !run.photo) {
              pause.hidden = false;
              pause.textContent = "Play";
            }
            reset();
          }
          if(run.fixed && run.returnsFrame) {
            if(!data.checkedFrame) return unavailable();
            run.scanSurface=data.checkedFrame;
          }
          display(run,data.boxes);
          if (!run.file) window.trainingSamples?.observe(data.boxes);
          if (run.photo) {
            worker.terminate();
            return;
          }
          // No FIFO and no proportional cooldown on slow devices.
          const ms=performance.now()-run.started;
          run.lastTime=duration(ms);
          recordCheck(run,ms);
          scanFeedback(run);
          const message="Last check took "+run.lastTime+
            (gpu ? " · GPU" : " · CPU");
          if(timing.textContent!==message) timing.textContent=message;
          if(run.reviewing) nextCheck(run);
          else if(!run.file || !run.video.paused) {
            // A decoded frame is already waiting. Skip the timeout without
            // scheduling any inference against duplicate camera pixels.
            if(run.fixed && !document.hidden && video.currentTime*1000!==run.frameTime)
              return void capture(run);
            // Consume the latest decoded frame immediately, or let tick()
            // wake us. Retain a timer for browsers that stop callbacks.
            run.waitingFrame=run.motionFrame!=null && !run.freshFrame;
            schedule(run,run.waitingFrame ? 80 : run.motionFrame!=null ? 0 : Math.max(0,40-ms));
          }
        };
        clearTimeout(run.watchdog);
        run.watchdog = setTimeout(unavailable,60000);
        const capable=combined && navigator.hardwareConcurrency>=4 &&
          (navigator.deviceMemory==null || navigator.deviceMemory>=4);
        const allowPreview=capable && !run.photo && typeof createImageBitmap==="function" &&
          !navigator.connection?.saveData;
        const parallel=capable && !gpu;
        const threads=parallel && !run.singleThread && self.crossOriginIsolated &&
          typeof SharedArrayBuffer!=="undefined" && navigator.hardwareConcurrency>=6 ? 2 : 1;
        const enableFusion=combined && !navigator.connection?.saveData &&
          (navigator.deviceMemory==null || navigator.deviceMemory>=4);
        worker.postMessage({...buffers,parallel,threads,gpu,sample,allowPreview,enableFusion},Object.values(buffers));
      }
      await loadCombined(true);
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
      redraw();
    },
  };
}
