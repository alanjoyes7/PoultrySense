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
function forgetSession() {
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
    $("#guest-exit").hidden = true;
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

function healthReview(h) {
  const identity = h.marker == null ? "Manual link" : "Marker " + h.marker;
  return '<section class="health-review"><div class="row"><b>Health checks · ' + esc(h.tag) +
    '</b><small>' + identity + '</small></div>' +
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
  if(!farm || farm.guest || !farm.hens?.length || !farm.observed_at) return;
  // This is the timestamp of the dashboard snapshot, not the first alert.
  const at=new Date(farm.observed_at*1000).toISOString();
  const rows=[["snapshot_utc","bird_tag","review","reason","recent_movement_pct",
    "still_seconds","matched_movement_pct","usual_movement_pct","matched_hours",
    "baseline_days","feed_removed_g_24h","confirmed_eggs_24h","checked_days_previous_7",
    "laying_days_previous_7","missing_observations","keeper_observed_utc","keeper_findings"]];
  for(const h of farm.hens) {
    const checked=h.laying.slice(1,8).filter(day=>day.eggs!=null);
    rows.push([at,h.tag,h.status,h.reason,h.recent_activity,
      h.recent_activity==null ? null : h.still_seconds,h.matched_activity,h.baseline,
      h.matched_hours.length,h.baseline_days,h.intake_g,h.laying_checked_24h ? h.eggs : null,
      checked.length,checked.length ? checked.filter(day=>day.eggs>0).length : null,
      observationGaps(h).join(" / "),"",""]);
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
      '<section class="panel section"><h2>Camera passes</h2><p>Give a friend seven days to try the camera, photos and videos. Farm records stay private.</p><form id="new-guest"><label>Friend or device name<input name="name" maxlength="80" required></label><button class="link">Add guest</button></form><div id="inbox">Loading…</div></section>' +
      (farm.sharing_available ? '<section class="panel section" id="sharing"><h2>Photo and video contributions</h2><div id="share-controls">Checking link…</div></section>' : '') +
      '<section class="panel section"><h2>Reset farm</h2><p>Erase hens, events, readings, egg history and the nest balance. Restore default alert limits. Your login, models, videos and training dataset stay intact.</p><button class="remove" data-reset>Reset farm records</button></section>' +
      "<button data-logout>Sign out</button>";
  const focusFilter = document.activeElement.dataset.filter;
  content.innerHTML = html;
  if (focusFilter) $(".flock-filters [aria-pressed=true]")?.focus({preventScroll:true});
  if ($("#sharing")) showSharing();
  if ($("#inbox")) showInbox($("#inbox"));
}

async function showInbox(inbox) {
  try {
    const items = await api("guests");
    inbox.textContent = items.length ? "" : "No guests yet.";
    for (const item of items) {
      const row = document.createElement("p");
      row.style.overflowWrap = "anywhere";
      row.textContent = [stamp(item.t), item.name].join(" · ") + " ";
      const button = document.createElement("button");
      button.textContent = "Remove guest";
      button.onclick = async () => {
        if (!confirm("Delete this contact and revoke any camera pass?")) return;
        try {
          await api("guests/" + item.id, null, "DELETE");
          await showInbox(inbox);
        } catch {
          alert("Could not delete this guest.");
        }
      };
      const path = "guests/" + item.id + "/pass";
      const active = item.expires * 1000 > Date.now();
      const grant = document.createElement("button");
      grant.className = "primary";
      grant.textContent = active ? "Replace camera pass" : "Grant camera access";
      grant.onclick = async () => {
        if (active && !confirm("Invalidate the previous camera pass?")) return;
        grant.disabled = true;
        try {
          const pass = await api(path, {});
          await showInbox(inbox);
          const message = document.createElement("section");
          const info = document.createElement("p");
          info.textContent = "Camera preview only for 7 days. Verify " + item.name +
            " and send this sign-in information privately. The pass is shown once.";
          const text = document.createElement("textarea");
          text.readOnly = true;
          text.rows = 4;
          text.value = location.origin + "/dashboard\nCamera pass: " + pass.key;
          const copy = document.createElement("button");
          copy.textContent = "Copy invitation";
          copy.onclick = async () => {
            try {
              await navigator.clipboard.writeText(text.value);
              copy.textContent = "Copied";
            } catch {
              text.select();
              copy.textContent = "Select and copy the text";
            }
          };
          message.append(info,text,copy);
          inbox.prepend(message);
        } catch {
          alert("Could not create pass. Refresh and try again.");
        } finally { grant.disabled = false; }
      };
      row.append(grant);
      if (active) {
        const revoke = document.createElement("button");
        revoke.textContent = "Revoke access";
        revoke.onclick = async () => {
          try {
            await api(path, null, "DELETE");
            await showInbox(inbox);
          } catch { alert("Unable to revoke access."); }
        };
        row.append(" Expires " + stamp(item.expires) + " ", revoke);
      }
      row.append(button);
      inbox.append(row);
    }
  } catch {
    inbox.textContent = "Could not load camera passes.";
  }
}
async function refresh() {
  if (busy) return;
  busy = true;
  try {
    if (!sessionStorage.farmTab) {
      $("#login").hidden = false;
      return;
    }
    if (sessionStorage.farmGuest === "yes") {
      await api("mobile/session");
      farm = {guest:true,cloud:true};
      $("#login").hidden = $("nav").hidden = $("#production").hidden = $("#egg-history").hidden = true;
      $("#error").textContent = "";
      $("#mode").textContent = "Camera guest";
      $("#camera").dataset.browser = "true";
      $("#camera-model").textContent = "Detect birds and eggs on this device";
      $("#guest-exit").hidden = $("#mobile-options").hidden = $("#nest-workspace").hidden = $("#camera").hidden = false;
      content.innerHTML = "";
      return;
    }
    farm = await api("state");
    $("#guest-exit").hidden = true;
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
    if (f.id === "new-guest") {
      try {
        await api("guests", v);
        f.reset();
        await showInbox($("#inbox"));
      } catch { alert("Could not add guest. Check the name and try again."); }
      return;
    }
    if (f.id === "login") {
      f.reset();
      const result = await fetch("/api/session", {
        method:"POST", headers:{Authorization:"Bearer " + v.key.trim()}, redirect:"error",
      });
      if (!result.ok) throw Error(result.status === 429 ?
        "Too many attempts. Wait a minute before signing in." : "Invalid or expired access key");
      const session = await result.json();
      sessionStorage.farmTab = session.tab;
      sessionStorage.farmGuest = session.guest ? "yes" : "no";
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
