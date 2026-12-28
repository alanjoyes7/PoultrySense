// Elapsed seconds only. A station visit cannot establish actual consumption.
class QuailWatch {
  constructor(panel) {
    this.panel = panel;
    this.zone = panel.querySelector("#draw-target");
    this.output = panel.querySelector("#actions-now");
    this.download = panel.querySelector("#actions-save");
    this.download.onclick = () => this.export();
    this.reset();
  }
  reset() {
    this.zones = {};
    this.segment = 0;
    this.records = new Map();
    this.zone.value = "nest";
    this.output.textContent = "";
    this.download.disabled = true;
  }
  draw(ctx, width, height) {
    for (const [name, [l,t,r,b]] of Object.entries(this.zones)) {
      ctx.strokeStyle = ctx.fillStyle = name === "Feeder" ? "#f8cf7c" : "#a5dafa";
      ctx.strokeRect(l*width,t*height,(r-l)*width,(b-t)*height);
      ctx.fillText(name,l*width+3,Math.min(height-2,t*height+14));
    }
  }
  classify(track, tracks, now, width, height) {
    const b = track.box, x = b.cx*width, y = b.cy*height;
    const size = Math.max(b.w*width,b.h*height);
    const tag = track.tag || "";
    let h = track.watch;
    if (!h || h.tag !== tag || now-h.time > 1500 || now < h.time || h.zones !== this.zones) {
      h = track.watch = {time:now, tag, points:[], zones:this.zones, away:null, visit:null};
    }
    const dt = (now-h.time)/1000;
    h.time = now;
    const points = h.points;
    points.push({x,y,now});
    while (now-points[0].now > 6000) points.shift();
    const distance = p => Math.hypot(x-p.x,y-p.y)/size;
    const short = points.find(p => now-p.now <= 1800);
    const walking = now-short.now >= 800 && distance(short) >= .32;
    const still = now-points[0].now >= 5000 && points.every(p => distance(p) < .16);
    const near = Object.keys(this.zones).filter(name => {
      const [l,t,r,d] = this.zones[name];
      return b.cx >= l-b.w*.3 && b.cx <= r+b.w*.3 &&
        b.cy >= t-b.h*.3 && b.cy <= d+b.h*.3;
    });
    const station = near.length === 1 && !walking ? near[0] : null;
    if (station !== h.visit) {
      h.visit = station;
      h.entered = now;
    }
    const active = points.some(p => p.now >= h.entered && now-p.now <= 2000 && distance(p) >= .055);
    const visiting = station && now-h.entered >= 2000 && active;
    const action = walking ? "Walking" : visiting ? (station === "Feeder" ? "Eating" : "Drinking")
      : near.length ? "Uncertain" : still ? "Resting" : "Uncertain";
    // Separation is an independent signal. A missing flockmate is not evidence.
    const apart = tracks.length > 1 && tracks.every(t => t === track || (!t.blocked &&
      Math.hypot(x-t.box.cx*width,y-t.box.cy*height) >
      3*Math.max(size,t.box.w*width,t.box.h*height)));
    h.away = apart ? h.away ?? now : null;
    const isolated = apart && now-h.away >= 10000;
    // Attach only continuous, linked intervals to the existing movement packet.
    // A new motion session, reassignment or zone edit discards any partial window.
    if (tag && track.motion) {
      if (h.session !== track.motion.session) {
        h.session = track.motion.session;
        h.window = null;
      } else {
        const seconds = h.window ??= {walking:0,resting:0,uncertain:0,peers:0,apart:0,
          eating:this.zones.Feeder ? 0 : null, drinking:this.zones.Water ? 0 : null};
        seconds[action.toLowerCase()] += dt;
        if (tracks.length > 1 && tracks.every(t => !t.blocked)) seconds.peers += dt;
        if (isolated) seconds.apart += dt;
      }
    }
    const key = this.segment + ":" + track.id + ":" + tag;
    if (!this.records.has(key)) this.records.set(key, {
      segment:this.segment, track:track.id, tag, Walking:0, Resting:0, Eating:0, Drinking:0, Uncertain:0, Isolation:0
    });
    const totals = this.records.get(key);
    totals[action] += dt;
    if (isolated) totals.Isolation += dt;
    track.estimate = (visiting ? "Possible " : "") + action + (isolated ? " · Apart" : "");
    return totals;
  }
  takeWindow(track) {
    if (!track?.watch?.window || track.blocked || !track.tag) return null;
    const v = track.watch.window;
    track.watch.window = null;
    const duration = v.walking + v.resting + v.uncertain + (v.eating || 0) + (v.drinking || 0);
    if (duration < 28 || duration > 33) return null;
    return Object.fromEntries(Object.entries(v).map(([k,n]) => [k,n == null ? null : +n.toFixed(2)]));
  }
  update(tracks, now, width, height) {
    const rows = [];
    for (const t of tracks) {
      if (t.blocked) continue;
      const totals = this.classify(t,tracks,now,width,height);
      const summary = Object.entries(totals).slice(3).filter(([,v]) => v >= 1)
        .map(([k,v]) => k + " " + Math.floor(v) + "s").join(" · ");
      rows.push('<div class="action-line"><b>' + esc(t.tag || "Track " + t.id) +
        '</b><span>' + t.estimate + '</span><small>' + (summary || "Sampling…") + '</small></div>');
    }
    this.download.disabled = !this.records.size;
    const html = rows.join("") || "<small>No clear tracks. Keep birds in view.</small>";
    if (this.output.innerHTML !== html) this.output.innerHTML = html;
  }
  export() {
    const rows = [...this.records.values()];
    if (!rows.length) return;
    const csv = [Object.keys(rows[0]).join(","), ...rows.map(r => Object.values(r)
      .map((v,i) => i > 2 ? v.toFixed(2) : i === 2 && v.startsWith("-") ? "'" + v : v).join(","))].join("\r\n");
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([csv],{type:"text/csv"}));
    link.download = "bird-activity-seconds.csv";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href),1000);
  }
}
