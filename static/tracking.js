// Keep the same marker IDs as OpenCV's DICT_4X4_50 in vision/worker.py.
AR.DICTIONARIES.POULTRY = {
  nBits: 16, tau: 1,
  codeList: AR.DICTIONARIES.ARUCO_4X4_1000.codeList.slice(0, 50),
};
const birdMarkers = new AR.Detector({dictionaryName: "POULTRY", maxHammingDistance: 0});

function markerDownload(id) {
  if (id == null) return "";
  const svg = birdMarkers.dictionary.generateSVG(id);
  return '<a class="marker-download" download="aruco-' + id + '.svg" href="data:image/svg+xml,' +
    encodeURIComponent(svg) + '">Download marker ' + id + ' ↓</a>';
}

function readMarkers(image) {
  return birdMarkers.detect(image).map(({id, corners}) => ({
    id,
    x: corners.reduce((sum, p) => sum + p.x, 0) / (4 * image.width),
    y: corners.reduce((sum, p) => sum + p.y, 0) / (4 * image.height),
  }));
}

function containsPoint(box, point) {
  return point.x >= box.x && point.x <= box.x + box.w &&
    point.y >= box.y && point.y <= box.y + box.h;
}

// A match is valid only when a single marker belongs to a single bird box.
function markerMatches(boxes, markers) {
  const matches = new Map();
  for (const marker of markers) {
    const owners = boxes.filter(box => containsPoint(box, marker));
    if (owners.length === 1 &&
        markers.filter(m => m.id === marker.id).length === 1 &&
        markers.filter(m => containsPoint(owners[0], m)).length === 1) {
      matches.set(owners[0], marker);
    }
  }
  return matches;
}

function trackingCost(a, b) {
  const ratio = (a.w * a.h) / (b.w * b.h);
  if (ratio > 2.5 || ratio < 0.4) return Infinity;
  return Math.hypot((a.cx - b.cx) / Math.max(a.w, b.w),
                    (a.cy - b.cy) / Math.max(a.h, b.h));
}

// A pair can exchange places between checks without overlapping in either
// frame. Use one motion step only to reject a doubtful match, never to assign
// an identity. A bird stopping at the crossing can look identical to a swap.
function possibleCrossings(boxes, prev, costs, nearest, now) {
  const blocked = new Set();
  if (prev.length < 2 || boxes.length < 2) return blocked;
  const projected = prev.map(t => {
    const last = t.prior;
    if (!last || t.blocked || now <= t.time || t.time <= last.time) return null;
    const dt = Math.min(1.25, (now - t.time) / (t.time - last.time));
    const b = t.box;
    return {...b, cx:b.cx + dt * (b.cx - last.cx), cy:b.cy + dt * (b.cy - last.cy)};
  });
  for (let i=0; i<boxes.length; i++) {
    const a = nearest[i];
    if (!projected[a] || costs[i][a] >= .7) continue;
    for (let j=i+1; j<boxes.length; j++) {
      const b = nearest[j];
      if (a === b || !projected[b] || costs[j][b] >= .7) continue;
      if (costs[i][b] >= .85 || costs[j][a] >= .85) continue;
      const swappedA = trackingCost(projected[a], boxes[j]);
      const swappedB = trackingCost(projected[b], boxes[i]);
      if (swappedA < .45 && swappedB < .45 &&
          swappedA + .16 < trackingCost(projected[a], boxes[i]) &&
          swappedB + .16 < trackingCost(projected[b], boxes[j])) {
        blocked.add(i);
        blocked.add(j);
      }
    }
  }
  return blocked;
}

// Only the second match matters for a possible merge or split.
function multipleMatches(values, predicate) {
  let found = false;
  for (const value of values) {
    if (!predicate(value)) continue;
    if (found) return true;
    found = true;
  }
  return false;
}

// A screen number can outlast a missed observation. A farm link cannot.
// Require mutual, separated matches and similar extents. Nearby alternative
// detections or other plausible histories veto the recovery.
function recoveryCost(a, b) {
  const width = Math.abs(Math.log(a.w / b.w));
  const height = Math.abs(Math.log(a.h / b.h));
  if (width > .54 || height > .54) return Infinity;
  return trackingCost(a, b) + .12 * (width + height);
}

function recoverNumbers(tracks, previous, pending, now, crossings) {
  const present = new Set(tracks.map(t => t.id));
  const missing = previous.filter(t => !present.has(t.id));
  const recent = pending.filter(t => now > t.time && now-t.time < 1500);
  const choices = [...missing, ...recent];
  if (!choices.length) return [];
  const costs = tracks.map(t => choices.map(p => recoveryCost(p.box, t.box)));
  const used = new Set();
  for (let i=0; i<tracks.length; i++) {
    const t = tracks[i];
    if (t.prior || crossings.has(i)) continue;
    const row = costs[i];
    const distance = Math.min(...row);
    if (distance > .4) continue;
    const j = row.indexOf(distance), p = choices[j];
    if (used.has(p.id) || (j >= missing.length && distance > .31)) continue;
    // If a box could absorb multiple tracks (or the reverse), require
    // separate good matches for each neighbour. A single blob gets a new ID.
    if (choices.some((other,k) => k !== j && containsPoint(t.box, {x:other.box.cx,y:other.box.cy}) &&
        !costs.some((r,m) => m !== i && r[k] < .4))) continue;
    if (tracks.some((other,k) => k !== i && containsPoint(p.box, {x:other.box.cx,y:other.box.cy}) &&
        !costs[k].some((c,m) => m !== j && c < .4))) continue;
    if (row.some((cost,k) => k !== j && cost < distance+.22) ||
        costs.some((other,k) => k !== i && other[j] < distance+.22)) continue;
    // Keep the number only. In particular, do not copy watch, marker,
    // motion, trail, hits, or the previous bird's health observations.
    t.id = p.id;
    used.add(t.id);
  }
  // Hold geometry only for a brief dropout. Never render an absent bird.
  // Do not cache a merged box or one side of a split as a new candidate.
  return choices.filter(p => !used.has(p.id) && !p.blocked &&
    !tracks.some(t => containsPoint(t.box, {x:p.box.cx, y:p.box.cy}) ||
      containsPoint(p.box, {x:t.box.cx, y:t.box.cy})))
    .slice(0,64).map(({id, time, box}) => ({id, time, box}));
}

class BirdTracker {
  constructor() {
    this.next = 1;
    this.tracks = [];
    this.pending = [];
  }

  // A manual identity is valid for one continuous, unambiguous track only.
  link(id, hen) {
    const t = this.tracks.find(row => row.id === id);
    if (!t || t.marker != null || t.blocked || hen?.marker != null ||
        (hen && this.tracks.some(row => row !== t && row.tag === hen.tag))) return false;
    t.tag = hen?.tag;
    t.motion = null;
    t.percent = null;
    return true;
  }

  update(boxes, now, hens, markers = null) {
    const readings = [];
    const prev = this.tracks.filter(t => now >= t.time && now - t.time < 1500);
    const matches = markerMatches(boxes, markers || []);
    const centres = prev.map(t => ({x: t.box.cx, y: t.box.cy}));
    const costs = boxes.map(b => prev.map(t => trackingCost(t.box, b)));
    const nearest = costs.map(row => row.indexOf(Math.min(...row)));
    const crossings = possibleCrossings(boxes, prev, costs, nearest, now);
    // Preserve a verified pair through partial overlap only while BOTH
    // markers are unambiguously readable in their separate parts of the boxes.
    // Work from the prior state before any track is updated in place.
    const verified = boxes.map((b,i) => {
      const mark = matches.get(b), j = nearest[i], old = prev[j];
      return !!mark && old?.tag && old.marker === mark.id && !old.blocked &&
        hens.some(h => h.tag === old.tag && h.marker === mark.id) &&
        !crossings.has(i) && costs[i][j] < .4 &&
        !costs[i].some((d,k) => k !== j && d <= costs[i][j]+.16) &&
        !costs.some((row,k) => k !== i && row[j] <= costs[i][j]+.16);
    });
    const verifiedOld = new Set(verified.flatMap((ok,i) => ok ? [nearest[i]] : []));
    const tracks = boxes.map((b, i) => {
      const j = nearest[i];
      const distance = costs[i][j] ?? Infinity;
      // Discard both sides of a close crossing. Avoid transferring histories.
      const crowded = boxes.some((other,k) => other !== b && !(verified[i] && verified[k]) &&
        (containsPoint(other, {x: b.cx, y: b.cy}) ||
         containsPoint(b, {x: other.cx, y: other.cy})));
      // A merged detection can be closest to one bird while covering both.
      // A split can similarly place the old centre inside two new boxes.
      const merge = verified[i]
        ? centres.some((point,k) => !verifiedOld.has(k) && containsPoint(b, point))
        : multipleMatches(centres, point => containsPoint(b, point));
      const split = distance < .7 && (verified[i]
        ? boxes.some((other,k) => !verified[k] && containsPoint(other, centres[j]))
        : multipleMatches(boxes, other => containsPoint(other, centres[j])));
      const ambiguous = crowded || crossings.has(i) || merge || split;
      const unique = !ambiguous && distance < 0.7 &&
        !costs[i].some((d,k) => k !== j && d <= distance + 0.16) &&
        !costs.some((row,k) => k !== i && row[j] <= distance + 0.16);
      const t = unique && !ambiguous && !prev[j].blocked ? prev[j] :
        {id: this.next++, trail: []};
      t.prior = t.box && {cx:t.box.cx, cy:t.box.cy, time:t.time};
      t.time = now;
      t.box = b;
      t.blocked = ambiguous;
      t.trail.push([b.cx,b.cy]);
      if (t.trail.length > 16) t.trail.shift();
      if (t.tag && !hens.some(h => h.tag === t.tag && h.marker == t.marker)) {
        t.tag = t.marker = t.motion = t.percent = null;
      }
      if (markers && !ambiguous) {
        const mark = matches.get(b);
        const bird = mark && hens.find(h => h.marker === mark.id);
        if (bird) {
          if (t.marker !== mark.id) {
            t.marker = mark.id;
            t.tag = t.motion = t.percent = null;
            t.hits = 0;
          }
          // Require two matching scans. Never use a guessed marker position.
          if (++t.hits >= 2) t.tag = bird.tag;
        } else if (t.marker != null || markers.some(m => containsPoint(b, m))) {
          t.tag = t.marker = t.motion = t.percent = null;
          t.blocked = true;
        }
      }
      return t;
    });
    this.pending = recoverNumbers(tracks, prev, this.pending, now, crossings);
    for (const t of tracks) {
      if (!t.tag) continue;
      const point = t.marker == null ? {x: t.box.cx, y: t.box.cy} : matches.get(t.box);
      if (!point || (t.motion && now - t.motion.last < 450)) continue;
      if (!t.motion || now - t.motion.last > 1500) {
        t.percent = null;
        t.motion = {start: now, last: now, anchor: point, samples: 0, moves: 0,
          still: 0, session: crypto.randomUUID()};
        continue;
      }
      const s = t.motion;
      const threshold = Math.max(0.009, Math.min(t.box.w, t.box.h) * 0.10);
      if (Math.hypot(point.x - s.anchor.x, point.y - s.anchor.y) >= threshold) {
        s.moves++;
        s.anchor = point;
        s.still = 0;
      } else s.still += now - s.last;
      s.last = now;
      s.samples++;
      t.percent = Math.round(100 * s.moves / s.samples);
      if (now - s.start >= 30000 && s.samples >= 20) {
        readings.push({tag: t.tag, marker: t.marker ?? null, value: t.percent,
          id: "M_" + s.session + "_" + crypto.randomUUID()});
        s.samples = s.moves = 0;
        s.start = now;
      }
    }
    this.tracks = tracks;
    return readings;
  }
}

// Only suggest a possible layer after exclusive occupancy of a selected nest
// and a stable one-egg increase. The owner decides whether to record anything.
class NestVisit {
  update(tracks, region, count, now) {
    if (!region.length) return;
    const [l, top, r, bottom] = region;
    const inside = tracks.filter(({box:b}) =>
      b.cx >= l && b.cx <= r && b.cy >= top && b.cy <= bottom);
    if (this.time != null && (now - this.time >= 1500 || now < this.time)) {
      this.previous = this.count = this.visit = null;
    }
    this.time = now;
    if (this.visit && now - this.visit.last > 15000) this.visit = null;
    if (inside.length) {
      const tag = inside.length === 1 && inside[0].tag;
      if (!this.visit) this.visit = {tag, first: now, baseline: this.previous};
      if (!tag || tag !== this.visit.tag) this.visit.tag = null;
      this.visit.last = now;
    }
    if (count !== this.count) {
      this.count = count;
      this.since = now;
      this.frames = 0;
    }
    if (++this.frames < 4 || now - this.since < 2000 || count === this.previous) return;
    const old = this.previous;
    this.previous = count;
    if (old == null) return;
    const visit = this.visit;
    // The visitor can hide existing eggs. A drop and recovery cannot
    // establish a new egg, even when both counts lasted several seconds.
    if (visit && count <= visit.baseline) return;
    this.visit = null;
    if (visit?.tag && visit.baseline != null && count === visit.baseline + 1 &&
        visit.last - visit.first >= 3000) return visit.tag;
  }
}
