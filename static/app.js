const $ = (s) => document.querySelector(s),
  content = $("#content"),
  modal = $("#modal");
let farm,
  page = "Overview",
  metric = "temp",
  busy = false;
const esc = (s) =>
  String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
const stamp = (t) =>
  new Date(t * 1000).toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
const icons = [
  "M3 21V10L12 3l9 7v11H3M9 21v-8h6v8",
  "M9 14V5a3 3 0 0 1 6 0v9a5 5 0 1 1-6 0M12 10v8",
  "M12 2Q4 12 5 16a7 7 0 0 0 14 0Q20 12 12 2ZM9 15q0 3 3 3",
  "M3 11h18q-1 10-9 10T3 11ZM12 11Q11 3 19 3q0 7-7 8ZM12 11Q12 5 5 5q0 6 7 6",
];
// Migrate old tabs without retaining their long-lived access key.
sessionStorage.removeItem("keyFarm");
function farmHeaders() {
  return {"X-Farm-Tab": sessionStorage.farmTab || ""};
}
let notifier = null;
let previousFlags = new Map();
function notifyChanges(hens) {
  if (!notifier || document.hidden) return;
  const flags = new Map(hens.filter(h=>["Inspect","Watch"].includes(h.status))
    .map(h=>[h.tag,h.status]));
  const count = [...flags].filter(([tag,status])=>!previousFlags.has(tag) ||
    (status==="Inspect" && previousFlags.get(tag)==="Watch")).length;
  previousFlags = flags;
  if (count) notifier.showNotification("PoultrySense", {
    body:"New changes in your flock. Open My flock and select Check now.",
    tag:"poultrysense-review"
  }).catch(()=>{ notifier=null; });
}
async function toggleAlerts(button) {
  const note = $("#notification-status");
  if (notifier) {
    notifier = null;
    button.textContent = "Enable alerts for this tab";
    note.textContent = "Device notifications off. Dashboard warnings stay visible.";
    return;
  }
  try {
    if (!("Notification" in window && navigator.serviceWorker)) throw Error();
    if (await Notification.requestPermission() !== "granted" || !farm) throw Error();
    const registration = await navigator.serviceWorker.register("/static/health-notifications.js");
    const worker = registration.installing || registration.waiting;
    if (!registration.active && worker) await new Promise((resolve,reject)=>{
      worker.addEventListener("statechange",()=>{
        if (worker.state === "activated") resolve();
        if (worker.state === "redundant") reject();
      });
    });
    if (!farm || !registration.active) throw Error();
    previousFlags = new Map(farm.hens.filter(h=>["Inspect","Watch"].includes(h.status))
      .map(h=>[h.tag,h.status]));
    notifier = registration;
    button.textContent = "Turn off tab alerts";
    note.textContent = "Alerts on for new or escalated warnings in this visible tab.";
  } catch {
    note.textContent = "Device alerts unavailable. Check browser permissions or use Check now.";
  }
}
function forgetSession() {
  notifier = null;
  previousFlags.clear();
  sessionStorage.removeItem("farmTab");
  sessionStorage.removeItem("farmGuest");
}
async function api(path, body, method = "POST") {
  const res = await fetch("/api/" + path, {
    method: body || method === "DELETE" ? method : "GET",
    headers: {
      ...farmHeaders(),
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });
  if (res.status === 401) {
    $("#camera").hidden = true;
    $("#nest-workspace").hidden = $("#egg-history").hidden = true;
    $("#login").hidden = false;
    $("#page-heading").hidden = true;
    content.innerHTML = "";
    $("nav").hidden = true;
    const expired = !!sessionStorage.farmTab;
    forgetSession();
    if (modal.closest("dialog").open) modal.closest("dialog").close();
    modal.replaceChildren();
    farm = null;
    throw Error(expired ? "Session expired. Please sign in again." : "");
  }
  const data = await res.json();
  if (!res.ok)
    throw Error(
      typeof data.detail === "string" ? data.detail : "Please check all fields",
    );
  return data;
}
function chart() {
  const points = farm.chart,
    ys = points.map((p) => p[metric]).filter((n) => n != null);
  if (ys.length < 2)
    return '<p class="empty">Waiting for two hourly readings</p>';
  const lo = Math.min(...ys) - 1,
    hi = Math.max(...ys) + 1,
    x = (i) => 52 + (i * 524) / (points.length - 1),
    y = (n) => 180 - (150 * (n - lo)) / (hi - lo);
  let plot = "",
    path = "";
  points.forEach((p, i) => {
    if (p[metric] != null) {
      path +=
        (i && points[i - 1][metric] != null ? "L" : "M") +
        x(i) +
        " " +
        y(p[metric]);
      plot +=
        '<circle r="3" fill="#207873" cx="' +
        x(i) +
        '" cy="' +
        y(p[metric]) +
        '"><title>' +
        stamp(p.t) +
        " · " +
        p[metric] +
        "</title></circle>";
    }
    if (i % Math.ceil(points.length / 5) === 0)
      plot +=
        '<text x="' +
        x(i) +
        '" y="211" text-anchor="middle">' +
        new Date(p.t * 1000).getHours() +
        ":00</text>";
  });
  for (let i = 0; i <= 3; i++) {
    const v = lo + ((hi - lo) * i) / 3;
    plot +=
      '<text x="0" y="' +
      (y(v) + 5) +
      '">' +
      v.toFixed(1) +
      '</text><path stroke="#eff6f3" d="M49 ' +
      y(v) +
      'H590"/>';
  }
  return (
    '<svg role="img" aria-label="Hourly averages" class="chart" viewBox="0 0 610 225">' +
    plot +
    '<path fill="none" stroke="#207873" stroke-width="3" d="' +
    path +
    '"/></svg>'
  );
}
const table = (headers, rows) =>
  '<div class="scroll"><table><thead><tr>' +
  headers.map((h) => "<th>" + h + "</th>").join("") +
  "</tr></thead><tbody>" +
  rows
    .map(
      (row) => "<tr>" + row.map((c) => "<td>" + c + "</td>").join("") + "</tr>",
    )
    .join("") +
  "</tbody></table></div>";
function markerField(id) {
  return '<label>Visual marker number (optional)<input type="number" name="marker" min="0" max="49" step="1" placeholder="0 to 49" value="' +
    (id ?? "") + '"></label>';
}

function weighingForm(h) {
  const field = (key, label, value = "") =>
    '<label>' + label + ' (g)<input type="number" inputmode="decimal" name="' + key +
    '" required min="' + (key === "before_g" ? "0.01" : "0") +
    '" max="10000" step="0.01" value="' + value + '"></label>';
  return '<p>Weigh one tray before and after a single visit. Use the same scale and tare both times.</p>' +
    '<input type="hidden" name="tag" value="' + h.tag + '">' +
    '<input type="hidden" name="id" value="' + crypto.randomUUID() + '">' +
    '<div class="scale-inputs">' + field("before_g", "Before") + field("after_g", "After") + '</div>' +
    field("spill_g", "Spilled outside the scale", "0") +
    '<output class="notice" id="net-intake">Enter both weights to estimate intake.</output>' +
    '<label class="single-visit"><input type="checkbox" required name="confirmed_single_stable">One bird, steady readings and no refill.</label>' +
    '<div class="bird-actions"><button class="primary" value="intake">Save visit</button>' +
    '<button type="button" class="link" data-hen="' + h.tag + '">Back</button></div>';
}

modal.addEventListener("input", () => {
  const output = $("#net-intake");
  if (!output) return;
  const v = Object.fromEntries(new FormData(modal));
  const drop = v.before_g - v.after_g;
  const grams = drop - v.spill_g;
  output.textContent = !v.before_g || !v.after_g || !v.spill_g ? "Enter all three weights." :
    grams < -0.000001 || drop > 100.000001 ? "Check the weights and spills." :
    "Estimated intake · " + Math.max(0, grams).toFixed(2) + " g";
});

function routineLabel(h) {
  const r = h.routine;
  return r.score == null ? "Building baseline" : "Routine match " + r.score + "/100";
}
function trend(label, values, unit, dates) {
  const max = Math.max(unit === "%" ? 100 : 1,...values.filter(v => v != null));
  return '<div class="routine-trend"><b>'+esc(label)+'</b>' +
    values.map((v,i) => '<div><small>'+esc(dates[i])+'</small>' +
      (v == null ? '<span class="no-reading">—</span>' :
        '<meter min="0" max="'+max+'" value="'+v+'" aria-label="'+esc(label+" "+dates[i])+'"></meter>') +
      '<span>'+(v == null ? "Unknown" : v+unit)+'</span></div>').join("")+'</div>';
}
function routinePanel(h) {
  const r = h.routine;
  const date = h.laying.map(day => day.date.slice(5));
  const days = date.slice(0,6).map((d,i) => i ? d : "Now");
  const patterns = h.behaviour.map(p => {
    const now = p.history[0];
    const focus = p.key === "apart" ? "with clear peers" : "observed";
    const gap = p.key === "apart" ? "Needs another visible bird" :
      p.key === "eating" || p.key === "drinking" ? "Mark the station in Areas" : "No linked samples";
    const latest = now.observed ? now.seconds+"s of "+now.observed+"s "+focus +
      (now.uncertain > now.observed/2 ? " · Too much uncertain time" : "") : gap;
    return '<div class="pattern"><div class="row"><b>'+esc(p.label)+'</b><strong>'+
      (p.flag ? "Check · " : "")+(p.current == null ? "—" : p.current+"%")+'</strong></div><small>'+
      latest+" · "+(p.usual == null ? p.prior_days+"/3 earlier windows" : "Usual "+p.usual+"%")+'</small></div>';
  }).join("");
  return '<div class="routine"><div class="row"><strong>'+routineLabel(h)+'</strong><small>'+
    r.available.length+'/5 areas assessed</small></div><small>'+
    (r.changed.length ? "Changes in "+esc(r.changed.join(", "))+". " : "")+
    (r.available.length ? "Assessed · "+esc(r.available.join(", "))+". " : "")+
    'Share of assessed areas without flags. Missing data is excluded. Two areas needed. This is experimental.</small>'+
    '<p><b>Behaviour · Last hour</b></p>'+patterns+
    '<small>Percentages need 10 observed minutes. Movement and visit comparisons also need at least half the time classified. Usual is the median for this hour on at least 3 of 5 prior days. Station visits cannot confirm consumption. Separation overlaps other behaviours.</small>'+
    '<details class="routine-graphs"><summary>Compare daily patterns</summary>'+
    trend("Movement · 6-hour windows",h.history.map(x=>x.activity),"%",days)+
    trend("Feed removed · daily",h.laying.map(x=>x.intake_g)," g",date)+
    trend("Confirmed eggs · daily",h.laying.map(x=>x.eggs),"",date)+
    h.behaviour.map(p=>trend(p.label+" · 1-hour windows",p.history.map(x=>x.percent),"%",days)).join("")+
    '<small>Newest first · IST · Today is partial. Gaps are unknown. Movement alerts compare only matching hours.</small></details>'+
    '<small>Snapshot · '+esc(stamp(farm.observed_at))+'</small><button type="button" class="link" data-print-bird>Print or save PDF</button></div>';
}
function healthReview(h) {
  const identity = h.marker == null ? "Manual link" : "Marker " + h.marker;
  return '<section class="health-review"><div class="row"><b>Health checks · ' + esc(h.tag) +
    '</b><small>' + identity + '</small></div>' + routinePanel(h) +
    h.signals.map(s => '<div class="health-check"><div class="row"><b>' + esc(s.label) +
      '</b><span class="chip ' + esc(s.state.replaceAll(" ", "")) + '">' + esc(s.state) +
      '</span></div><small>' + esc(s.detail) + '</small></div>').join("") +
    '<small>Check the bird and the observations behind each flag. These checks cannot diagnose disease.</small></section>';
}

function birdDetails(h) {
  const recent = h.recent_activity == null ? "No recent sample" : h.recent_activity + "% moving";
  const still = h.still_seconds >= 60 ? " · Still for " + Math.floor(h.still_seconds / 60) + " min" : "";
  return '<div class="bird-history"><p class="notice">' + esc(h.reason) + '</p>' +
    healthReview(h) + '<b>Latest activity</b><p>' + recent + still + (h.last_seen ? " · " + stamp(h.last_seen) : "") +
    '</p><div class="row"><b>Feed · Last 24h</b><button type="button" data-weigh="' + h.tag +
    '" class="link">+ Weigh visit</button></div><p>' +
    (h.intake_g == null ? "No weighed visits" : h.intake_g + " g estimated · " + h.weighed_visits +
      (h.weighed_visits === 1 ? " visit" : " visits")) +
    (h.usual_g == null ? "" : " · Usual " + h.usual_g + " g") + '</p>' +
    '<details><summary>Daily feed estimates · IST</summary>' +
    table(["Date", "Feed"], h.laying.map(d => [d.date, d.intake_g == null ? "—" : d.intake_g + " g"])) +
    '<small>Only weighed visits count. Gaps are unknown. Uncollected spills can inflate the estimate.</small></details>' +
    '<b>Confirmed laying · IST</b><div class="laying-days">' +
    [...h.laying].reverse().map(day => '<div title="' + day.date + '"><small>' +
      day.date.slice(8) + "/" + day.date.slice(5,7) + '</small><strong>' + (day.eggs ?? "—") + '</strong></div>').join("") +
    '</div><small>— means unknown. Confirm zero only after checking the full day. Nest totals stay separate.</small>' +
    '<input type="hidden" name="tag" value="' + h.tag + '">' +
    '<div class="bird-actions"><button class="primary" value="egg">Record confirmed egg</button>' +
    '<button class="link" value="no_egg" ' + (h.laying[0].eggs != null ? 'disabled' : '') +
    '>Confirm no egg today</button></div>' +
    '<details><summary>Activity compared with earlier days</summary>' +
    '<small>Movement shows all sampled hours. Matched uses the same hours on each day. Feeder reads cover the full window. A dash means no reading.</small>' +
    table(["Window", "Movement", "Matched", "Feeder reads"], h.history.map((s, i) => [
      i ? i + (i === 1 ? " day ago" : " days ago") : "Last 6h",
      (s.activity == null ? "—" : s.activity + "%") + " · " + s.covered_hours + "/6 h",
      s.matched_activity == null ? "—" : s.matched_activity + "%", s.visits || "—",
    ])) + '</details>' +
    markerField(h.marker) + '<div class="bird-actions"><button value="marker" class="link">Save marker</button>' +
    markerDownload(h.marker) + '</div>' +
    '<small>Use a unique ArUco code per bird. A blank marker allows manual linking.</small>' +
    '<button type="button" class="remove" data-remove="' + h.tag + '">Remove bird</button></div>';
}

let flockFilter = "all";
function observationGaps(h) {
  const gaps = [];
  if (h.recent_activity == null) gaps.push("movement in the last 90 seconds");
  if (h.intake_g == null) gaps.push("weighed feed in 24 hours");
  if (!h.laying_checked_24h) gaps.push("a laying check in 24 hours");
  return gaps;
}
function downloadReview() {
  if(!farm || !farm.hens?.length || !farm.observed_at) return;
  // This is the timestamp of the dashboard snapshot, not the first alert.
  const at=new Date(farm.observed_at*1000).toISOString();
  const rows=[["snapshot_utc","bird_tag","review","reason","recent_movement_pct",
    "still_seconds","matched_movement_pct","usual_movement_pct","matched_hours",
    "baseline_days","feed_removed_g_24h","confirmed_eggs_24h","checked_days_previous_7",
    "laying_days_previous_7","missing_observations","routine_match","areas_assessed","changes",
    "walking_pct","resting_pct","possible_feeding_pct","possible_drinking_pct","apart_pct","keeper_observed_utc","keeper_findings"]];
  for(const h of farm.hens) {
    const checked=h.laying.slice(1,8).filter(day=>day.eggs!=null);
    rows.push([at,h.tag,h.status,h.reason,h.recent_activity,
      h.recent_activity==null ? null : h.still_seconds,h.matched_activity,h.baseline,
      h.matched_hours.length,h.baseline_days,h.intake_g,h.laying_checked_24h ? h.eggs : null,
      checked.length,checked.length ? checked.filter(day=>day.eggs>0).length : null,
      observationGaps(h).join(" / "),h.routine.score,h.routine.available.length,
      h.routine.changed.join(" / "),...h.behaviour.map(p=>p.current),"",""]);
  }
  const field=value=>{
    const s=String(value??"");
    return '"' + (/^\s*[=+@-]/.test(s) ? "'" : "") + s.replaceAll('"','""') + '"';
  };
  const csv=rows.map(row=>row.map(field).join(",")).join("\r\n");
  const url=URL.createObjectURL(new Blob(["\ufeff",csv],{type:"text/csv;charset=utf-8"}));
  const link=document.createElement("a");
  link.href=url;
  link.download="PoultrySense-review-"+at.slice(0,19).replaceAll(":","-")+"Z.csv";
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(()=>URL.revokeObjectURL(url),30000);
}
function dailyReview() {
  const rank = {Inspect:0, Watch:1, Unseen:2, Learning:3, Normal:4};
  const birds = [...farm.hens].sort((a,b) => rank[a.status] - rank[b.status]);
  const groups = {
    all: birds,
    check: birds.filter(h => ["Inspect","Watch"].includes(h.status)),
    gaps: birds.filter(h => observationGaps(h).length),
  };
  const labels = {all:"All", check:"Check now", gaps:"Missing data"};
  const filters = Object.entries(groups).map(([key, group]) =>
    '<button type="button" data-filter="' + key + '" aria-pressed="' + (key === flockFilter) +
    '">' + labels[key] + ' (' + group.length + ')</button>').join("");
  const hint = {
    all:"Open a bird to review its history or record a check. Birds needing attention appear first.",
    check:"Check each flagged bird and verify its records. These warnings cannot diagnose disease.",
    gaps:"These observations are missing. Leave unknown values blank. Only confirm zero eggs after checking the full day.",
  };
  const cards = groups[flockFilter].map(h => {
    const gaps = observationGaps(h);
    const detail = flockFilter === "gaps" ? "Missing " + gaps.join(", ") + "." :
      h.status === "Unseen" ? "Check the camera view and confirm this bird’s identity." :
      h.status === "Learning" ? "Still learning this bird’s routine." : h.reason;
    const stats = [
      routineLabel(h),
      h.recent_activity == null ? "No recent movement sample" : h.recent_activity + "% moving",
      h.visits + (h.visits === 1 ? " feeder read" : " feeder reads") + " in 6h",
      h.intake_g == null ? "Feed unknown" : h.intake_g + " g feed",
      !h.laying_checked_24h ? "Eggs unknown" : h.eggs + (h.eggs === 1 ? " egg" : " eggs"),
    ];
    return '<li><div class="row"><button class="link" data-hen="' + esc(h.tag) + '">' +
      esc(h.name) + ' · ' + esc(h.tag) + (h.marker == null ? '' : ' · M' + h.marker) + '</button><span class="chip ' + esc(h.status) + '">' +
      esc(h.status) + '</span></div><p>' + esc(detail) + '</p><small>' +
      esc(stats.join(" · ")) + '</small></li>';
  }).join("");
  return '<div class="flock-filters" role="group" aria-label="Bird review">' + filters +
    '</div><p>' + hint[flockFilter] + '</p>' +
    (cards ? '<ul class="daily-review">' + cards + '</ul><small>Latest movement sample within 90 seconds · Weighed feed and confirmed laying over 24 hours</small>' :
      '<p class="empty">' + (flockFilter === "check" ? "No current flags. Check for missing data too." :
        "Each bird has recent observations for all three measures.") + '</p>');
}
function flock() {
  if (page === "Flock" && farm.hens.length)
    return '<section class="panel section"><div class="row"><h2>Daily review</h2><button class="link" data-add>+ Register bird</button></div>' +
      dailyReview() + '<button type="button" class="link" data-download-review>Download whole flock review (CSV)</button></section>';
  return (
    '<section class="panel section"><div class="row"><h2>Individual birds</h2><button class="link" data-add>+ Register bird</button></div><p>Feeder reads over 6 hours · Measured feed and confirmed eggs over 24 hours · — means unmeasured</p>' +
    (farm.hens.length
      ? table(
          [
            "Bird",
            "Tag",
            "Movement",
            "Est. feed",
            "Feeder reads",
            "Eggs",
            "Status",
          ],
          farm.hens.map((h) => [
            '<button class="link" data-hen="' + h.tag + '">' + esc(h.name) + '</button>',
            h.tag + (h.marker != null ? " · M" + h.marker : ""),
            h.recent_activity == null ? "—" : h.recent_activity + "%" +
              (h.still_seconds >= 60 ? " · Still " + Math.floor(h.still_seconds / 60) + "m" : ""),
            h.intake_g == null ? "—" : h.intake_g + " g",
            h.visits,
            h.laying_checked_24h ? h.eggs : "—",
            '<span class="chip ' + h.status + '">' + h.status + "</span>",
          ]),
        )
      : '<p class="empty">Register a bird with a unique tag ID to start monitoring.</p>') +
    "</section>"
  );
}
function render() {
  $("#nest-workspace").hidden = $("#egg-history").hidden = page !== "Overview";
  $("#camera").hidden = page !== "Overview";
  $("#mobile-options").hidden = !!farm.local_camera;
  $("#camera").dataset.browser = String(!farm.local_camera);
  $("#camera-model").textContent = farm.camera_model
    ? "Webcam only · " + farm.camera_model
    : "Detect birds and eggs on this device";
  const { hens, alerts, latest: l, limits, stale, events } = farm;
  $("#mode").dataset.stale = String(stale);
  $("#mode").textContent = stale
      ? "Sensors offline"
      : "Connected";
  document
    .querySelectorAll("nav button")
    .forEach((b) => b.classList.toggle("active", b.dataset.page === page));
  $("#page-heading").innerHTML =
    '<div class="row"><div><h1>' +
    {
      Overview: "Farm overview",
      Flock: "My flock",
      Activity: "Event log",
      Settings: "Farm settings",
    }[page] +
    "</h1><p>" +
    (l.t
        ? "Last shed reading · " + stamp(l.t)
        : "Awaiting sensor data") +
    "</p></div></div>";
  let html = "";
  if (page === "Overview") {
    html +=
      '<div class="grid">' +
      [
        [
          "Flock size",
          hens.length,
          "hens",
          hens.filter((h) => ["Watch", "Inspect"].includes(h.status)).length +
            " need attention",
        ],
        ["Temperature", l.temp, "°C", "High at " + limits.temp + "°C"],
        ["Humidity", l.humidity, "%", "High at " + limits.humidity + "%"],
        ["Feed left", l.feed, "kg", "Low at " + limits.feed + " kg"],
      ]
        .map(
          ([label, val, unit, note], i) =>
            `<div class="panel metric"><div class="row"><b>${label}</b><span class="icon"><svg width="21" viewBox="0 0 24 24"><path d="${icons[i]}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg></span></div><div class="number">${i && stale ? "—" : (val ?? "—")} <span>${unit}</span></div><small>${note}</small></div>`,
        )
        .join("") +
      "</div>";
    html +=
      '<div class="split"><section class="panel"><div class="row"><h2>Shed trends</h2><select aria-label="Chart measurement" id="metric">' +
      Object.entries({
        temp: "Temperature °C",
        humidity: "Humidity %",
        feed: "Feed kg",
      })
        .map(
          ([k, v]) =>
            '<option value="' +
            k +
            '" ' +
            (k === metric ? "selected" : "") +
            ">" +
            v +
            "</option>",
        )
        .join("") +
      "</select></div><small>Past 24 hours · Hourly averages</small>" +
      chart() +
      '</section><section class="panel"><div class="row"><h2>Needs attention</h2><span class="chip">' +
      alerts.length +
      "</span></div>" +
      (alerts
        .map(
          (a) =>
            '<div class="notice"><b>Check farm</b><p>' + esc(a) + "</p></div>",
        )
        .join("") || '<p class="empty">No active alerts</p>') +
      "<p>Gas sensor · " +
      (stale || l.gas == null ? "No reading" : l.gas + " raw ADC") +
      "</p><small>Inspect flagged birds. These are screening signals only.</small></section></div>";
  }
  if (page === "Overview") {
    html += `<section class="panel section"><div class="row"><h2>Camera observations</h2><b>Birds in view · ${farm.visible?.birds_visible ?? "—"}</b><b>Visible eggs · ${farm.visible?.eggs_visible ?? "—"}</b></div><p>Latest visible counts only. A dash means no recent, stable reading. Confirmed eggs are recorded separately.</p></section>`;
  }
  if (["Overview", "Flock"].includes(page)) html += flock();
  if (page === "Activity")
    html +=
      '<section class="panel section"><h2>Latest 60 observations</h2>' +
      table(
        ["Time", "Event", "Tag", "Value"],
        events.map((e) => [
          stamp(e.t),
          e.kind === "intake" ? "Feed · " + e.source : e.kind.replaceAll("_"," "),
          e.tag ?? "Unassigned",
          e.kind === "intake" ? e.value + " g (" + e.before_g + " − " + e.after_g + " − " + e.spill_g + " spill)" :
          e.value == null ? "—" : e.value + (e.kind === "activity" ? "%" : ""),
        ]),
      ) +
      "</section>";
  if (page === "Settings")
    html +=
      '<section class="panel section"><h2>Bird alerts</h2><p>Notify this device when a bird enters Watch or Inspect, or a warning escalates. Keep the dashboard open and visible. Alerts stop when you reload or sign out.</p><button type="button" class="link" data-notify-bird>' +
      (notifier ? "Turn off tab alerts" : "Enable alerts for this tab") +
      '</button><small role="status" id="notification-status"></small></section>' +
      '<section class="panel section"><h2>Alert thresholds</h2><p>Set limits for your shed. Default values are examples.</p><form id="settings">' +
      [
        ["temp", "High temperature °C", -40, 85],
        ["humidity", "High humidity %", 0, 100],
        ["feed", "Low feed kg", 0, 10000],
        ["gas", "High raw gas reading · optional", 0, 4095],
      ]
        .map(
          ([k, n, min, max]) =>
            `<label>${n}<input type="number" step="any" min="${min}" max="${max}" name="${k}" value="${limits[k] ?? ""}" ${k === "gas" ? "" : "required"}></label>`,
        )
        .join("") +
      '<button class="primary">Save limits</button> <span id="saved"></span></form></section>' +
      '<section class="panel section"><h2>Reset farm</h2><p>Erase hens, events, readings, egg history and the nest balance. Restore default alert limits. Your login, models, videos and training dataset stay intact.</p><button class="remove" data-reset>Reset farm records</button></section>' +
      "<button data-logout>Sign out</button>";
  const focusFilter = document.activeElement.dataset.filter;
  content.innerHTML = html;
  if (focusFilter) $(".flock-filters [aria-pressed=true]")?.focus({preventScroll:true});
}

async function refresh() {
  if (busy) return;
  busy = true;
  try {
    if (!sessionStorage.farmTab) {
      $("#login").hidden = false;
      return;
    }
    farm = await api("state");
    notifyChanges(farm.hens);
    $("#production").hidden = false;
    $("#login").hidden = true;
    $("#page-heading").hidden = false;
    $("nav").hidden = false;
    $("#error").textContent = "";
    render();
  } catch (e) {
    $("#camera").hidden = true;
    $("#nest-workspace").hidden = $("#egg-history").hidden = true;
    $("#error").textContent = e.message;
    if (farm && $("#login").hidden) {
      content.innerHTML = '<p class="notice">Farm unavailable. Readings hidden until reconnection.</p><button class="primary" data-refresh>Retry</button>';
      $("nav").hidden = true;
    }
    $("#mode").textContent = "Disconnected";
    $("#page-heading").hidden = true;
    if (!farm) $("#login").hidden = false;
  } finally {
    busy = false;
  }
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  const d = b.dataset;
  if ("notifyBird" in d) return toggleAlerts(b);
  if ("printBird" in d) {
    const report = document.createElement("article");
    report.id = "bird-print";
    report.append(modal.querySelector("h2").cloneNode(true),
      modal.querySelector(".notice").cloneNode(true),modal.querySelector(".health-review").cloneNode(true));
    report.querySelector("details").open = true;
    document.body.append(report);
    try { window.print(); } finally { report.remove(); }
    return;
  }
  if ("downloadReview" in d && page === "Flock") return downloadReview();
  if (d.remove || "reset" in d) {
    const hen = farm.hens.find(h => h.tag === d.remove);
    if (d.remove && !hen) return;
    const question = hen
      ? `Remove ${hen.name} (${hen.tag}) and delete its individual history? Nest totals stay unchanged.`
      : "Permanently clear farm records and restore default thresholds? This cannot be undone.";
    if (!window.confirm(question)) return;
    b.disabled = true;
    try {
      if (hen) await api("hens/" + encodeURIComponent(hen.tag), undefined, "DELETE");
      else {
        if (window.prompt("Type RESET to permanently clear farm records.") !== "RESET") return;
        await api("reset", {confirmation: "RESET"});
        location.reload();
        return;
      }
      if ($("dialog").open) $("dialog").close();
      await refresh();
    } catch (err) {
      ($("dialog").open ? $("#modal [role=alert]") : $("#error")).textContent = err.message;
    } finally { b.disabled = false; }
    return;
  }
  if (d.filter && page === "Flock") {
    flockFilter = d.filter;
    render();
    return;
  }
  if (d.page) {
    flockFilter = "all";
    page = d.page;
    render();
    window.scrollTo(0,0);
    if (matchMedia("(prefers-reduced-motion:no-preference)").matches) {
      $("main").animate([{opacity:0.55,transform:"translateY(8px)"},{opacity:1,transform:"none"}],
        {duration:380,easing:"cubic-bezier(.16,1,.3,1)"});
    }
  }
  if ("refresh" in d) refresh();
  if ("logout" in d) {
    try { await api("session", null, "DELETE"); }
    catch { /* Also end access from this tab when the server is offline. */ }
    finally { forgetSession(); location.reload(); }
  }
  if ("close" in d) $("dialog").close();
  if ("add" in d || d.hen || d.weigh) {
    const tag = d.hen || d.weigh;
    const h = farm.hens.find((h) => h.tag === tag);
    if (tag && !h) return;
    modal.innerHTML =
      '<div class="row"><h2>' +
      (h ? esc(h.name) + " · " + h.tag : "Register bird") +
      '</h2><button type="button" data-close aria-label="Close">✕</button></div>' +
      (d.weigh ? weighingForm(h) : h ? birdDetails(h)
        : '<label>Name<input required maxlength="40" name="name"></label>' +
          '<label>Tag ID<input name="tag" required pattern="[A-Za-z0-9_\\-]{1,32}" placeholder="H01"></label>' +
          '<small>For a smart feeder, use the RFID code printed by the reader.</small>' + markerField() + '<small>Assign a number for automatic identification or leave blank to link a track by hand.</small>' +
          '<button class="primary">Register</button>') +
      '<p role="alert"></p>';
    if (!$("dialog").open) $("dialog").showModal();
    $("dialog").scrollTop = 0;
    if (d.weigh) modal.elements.before_g.focus();
  }
});
modal.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && e.target.name === "marker" && modal.querySelector(".bird-history")) {
    e.preventDefault();
    modal.requestSubmit(modal.querySelector('button[value="marker"]'));
  }
});
document.addEventListener("change", (e) => {
  if (e.target.id === "metric") {
    metric = e.target.value;
    render();
  }
});
document.addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target,
    v = Object.fromEntries(new FormData(f));
  e.submitter.disabled = true;
  try {
    if (f.id === "login") {
      f.reset();
      const result = await fetch("/api/session", {
        method:"POST", headers:{Authorization:"Bearer " + v.key.trim()}, redirect:"error",
      });
      if (!result.ok) throw Error(result.status === 429 ?
        "Too many attempts. Wait a minute before signing in." : "Invalid or expired access key");
      const session = await result.json();
      sessionStorage.farmTab = session.tab;
      page = "Overview";
    }
    if (f.id === "settings")
      await api(
        "limits",
        Object.fromEntries(
          Object.entries(v).map(([k, n]) => [k, n === "" ? null : Number(n)]),
        ),
        "PUT",
      );
    if (f === modal) {
      const marker = v.marker === "" ? null : Number(v.marker);
      if (v.name) await api("hens", { name: v.name, marker, tag: v.tag.toUpperCase() });
      else if (e.submitter.value === "intake") {
        await api("intake", {tag: v.tag, id: v.id, before_g: Number(v.before_g),
          after_g: Number(v.after_g), spill_g: Number(v.spill_g), confirmed_single_stable: !!v.confirmed_single_stable});
        $("dialog").close();
        await refresh();
        if ($("#login").hidden) {
          const link = content.querySelector('[data-hen="' + v.tag + '"]');
          link?.click();
        }
        return;
      }
      else if (e.submitter.value === "marker")
        await api("hens/" + encodeURIComponent(v.tag) + "/marker", {marker}, "PUT");
      else if (["egg","no_egg"].includes(e.submitter.value)) {
        await api("eggs", {tag: v.tag, kind: e.submitter.value, id: crypto.randomUUID()});
      }
      $("dialog").close();
    }
    await refresh();
    if (f.id === "settings" && $("#saved")) $("#saved").textContent = "Saved";
  } catch (err) {
    (f === modal ? $("#modal [role=alert]") : $("#error")).textContent =
      err.message;
  } finally {
    e.submitter.disabled = false;
  }
});
refresh();
setInterval(() => {
  if (
    page !== "Settings" &&
    !$("dialog").open &&
    $("#login").hidden &&
    !document.hidden &&
    document.activeElement.tagName !== "SELECT"
  )
    refresh();
}, 30000);
