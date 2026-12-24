// Experimental preview. No API writes and no access to bird records.
class BehaviourPreview {
  constructor(panel) {
    this.toggle = panel.querySelector("#behaviour-preview");
    this.note = panel.querySelector("#behaviour-status");
    this.toggle.onchange = () => this.toggle.checked ? this.start() : this.stop();
    this.crop = document.createElement("canvas");
    this.crop.width = this.crop.height = 128;
    this.ctx = this.crop.getContext("2d", {willReadFrequently:true});
  }

  stop(message = "") {
    this.session?.worker?.terminate();
    this.session?.controller.abort();
    this.session = null;
    this.toggle.checked = false;
    this.note.textContent = message;
  }

  async start() {
    if (farm?.guest) return this.stop();
    const s = this.session = {controller: new AbortController(), last: -Infinity, cursor: 0};
    const fail = () => {
      if (this.session === s) this.stop("Preview unavailable. Bird and egg detection can continue.");
    };
    this.note.textContent = "Loading behaviour preview…";
    try {
      const res = await fetch("/api/mobile/behaviour", {
        headers: {Authorization: "Bearer " + sessionStorage.keyFarm},
        signal: s.controller.signal,
      });
      if (!res.ok) return fail();
      const model = await res.arrayBuffer();
      if (this.session !== s) return;
      s.worker = new Worker("/static/behaviour.mjs", {type:"module"});
      s.worker.onerror = fail;
      s.worker.onmessage = ({data}) => {
        if (s !== this.session) return;
        if (data.error) return fail();
        if (data.ready) {
          s.ready = true;
          this.note.textContent = "Research preview · 44% test agreement. Unreliable. No feeding or health records saved.";
        } else if (s.pending) {
          // Each uninterrupted track owns its own object. Crossings create new objects.
          // Measure freshness from the result, not the start of the detector pass.
          // Track continuity is checked separately by BirdTracker.
          s.pending.action = {label: data.action, time:performance.now(), session:s};
          s.pending = null;
        }
      };
      s.worker.postMessage({model}, [model]);
    } catch { fail(); }
  }

  label(track) {
    const a = track?.action;
    return a && a.session === this.session && performance.now() - a.time < 1500 ?
      " · " + a.label : "";
  }

  sample(tracks, image, run, now) {
    const s = this.session;
    if (!s?.ready || s.pending || now - s.last < 240) return;
    const clear = tracks.filter(t => !t.blocked &&
      Math.min(t.box.w * run.width, t.box.h * run.height) >= 12);
    if (!clear.length) return;
    const t = clear[s.cursor++ % clear.length];
    const b = t.box, w = b.w * run.width, h = b.h * run.height;
    const x = run.left + b.cx * run.width, y = run.top + b.cy * run.height;
    const side = Math.max(w, h) * 1.25;
    const ctx = this.ctx;
    ctx.fillStyle = "#727272";
    ctx.fillRect(0, 0, 128, 128);
    ctx.drawImage(image, x - side/2, y - side/2, side, side, 0, 0, 128, 128);
    const pixels = ctx.getImageData(0, 0, 128, 128).data;
    // Match vision/train_behaviour.py. Missing half-second history gets a mask of zero.
    const motion = [0, 0, 0, Math.max(-2, Math.min(2, Math.log(w/h))), 0];
    const p = t.previousBox;
    if (p && now - p.now >= 350 && now - p.now <= 800 && p.width === run.width) {
      const scale = Math.max(w,h,p.w,p.h);
      motion[0] = Math.min(2, Math.abs(x-p.x)/scale);
      motion[1] = Math.min(2, Math.abs(y-p.y)/scale);
      motion[2] = Math.min(2, Math.abs(Math.log(w*h/(p.w*p.h))));
      motion[4] = 1;
    }
    if (!p || now-p.now >= 350) t.previousBox = {now, x, y, w, h, width:run.width};
    s.pending = t;
    s.last = now;
    s.worker.postMessage({pixels, motion}, [pixels.buffer]);
  }
}
