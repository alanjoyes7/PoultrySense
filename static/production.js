(() => {
  const get = id => document.getElementById(id);
  const workspace = get("nest-workspace");
  const collect = get("collect"), undo = get("undo-egg");
  let data, busy = false, lastChart = "";

  function graph(rows, field, title, color) {
    const max = Math.max(1,...rows.map(row=>row[field]));
    const step = 490/rows.length;
    const total = rows.reduce((n,row)=>n+row[field],0);
    const bars = rows.map((row,i)=>{
      const x=10+(i+.5)*step, value=row[field], height=82*value/max;
      const width=Math.min(36, step*.68);
      const showDate=rows.length===7 || [0,6,12,18,24,29].includes(i);
      return `<g><title>${row.date} · ${value} eggs</title>
        <rect x="${x-width/2}" y="${112-height}" width="${width}" height="${height || 2}" rx="3" fill="${value?color:'#dfeeea'}"/>
        ${value || rows.length===7?`<text x="${x}" y="${104-height}" font-size="${rows.length===7?15:11}">${value}</text>`:""}
        ${showDate?`<text x="${x}" y="135" font-size="13">${row.date}</text>`:""}</g>`;
    }).join("");
    return `<div><div class="row"><b>${title}</b><strong>${total} total</strong></div>
      <svg viewBox="-10 0 530 145" role="img" aria-label="${title}, ${total} in the last ${rows.length} days">
      <path d="M10 30H500 M10 71H500 M10 113H500" stroke="#eff6f3" fill="none"/>
      <g text-anchor="middle" fill="#506762">${bars}</g></svg></div>`;
  }

  const choices = document.querySelectorAll(".chart-choice button");
  for (const button of choices) {
    button.onclick = () => {
      get("egg-graphs").dataset.chart = button.dataset.chart;
      choices.forEach(item => item.setAttribute("aria-pressed", String(item === button)));
    };
  }

  function draw() {
    const days=data.days.slice(-Number(get("egg-days").value));
    const key=JSON.stringify([days,data.history]);
    if (key===lastChart) return;
    lastChart=key;
    get("egg-graphs").innerHTML=graph(days,"seen","Estimated production","#207873")+graph(days,"collected","Collected","#c37b22");
    const actions={seen:"Detected",collected:"Collected",undo:"Correction"};
    get("egg-log").innerHTML=data.history.length?table(["Time · IST","Action","Eggs"],data.history.map(e=>[
      new Date(e.t*1000).toLocaleString("en-IN",{timeZone:"Asia/Kolkata",month:"short",day:"numeric",hour:"numeric",minute:"2-digit"}),
      e.voided?"Detection reversed":actions[e.kind], e.qty
    ])):"<p>No counts yet. Show the camera an egg for a few seconds.</p>";
  }

  function show(result) {
    data=result;
    const today=data.days.at(-1);
    get("egg-today").textContent=today.seen;
    get("egg-picked").textContent=today.collected;
    get("egg-balance").textContent=data.balance;
    get("egg-note").textContent=data.paused
      ? (data.balance ? `Waiting for a stable view of ${data.balance} or fewer eggs before counting again.` : "Waiting for an empty view. Keep the camera on and remove all eggs for a few seconds.")
      : data.balance ? "Remove all eggs, then confirm collection. Today's production stays the same." : "Ready to count. Hold an egg in view for a few seconds.";
    collect.disabled=undo.disabled=!data.balance || !!data.paused;
    undo.hidden=undo.disabled || !data.undo;
    collect.textContent=data.balance?`Collect ${data.balance} egg${data.balance===1?"":"s"}`:"Collect eggs";
    draw();
  }

  async function update(action) {
    if (farm?.guest || busy || workspace.hidden || document.hidden) return;
    busy=true;
    try {
      const result=await api("production",action?{action,revision:data.revision}:undefined);
      if(!workspace.hidden) show(result);
    } catch(err) {
      collect.disabled=undo.disabled=true;
      get("egg-note").textContent=err.message || "Unable to refresh egg counts";
    } finally {busy=false;}
  }
  function confirmAction(action) {
    const prompt=action==="collect"
      ? `Have you removed all ${data.balance} eggs from the nest? Confirm to record collection. Production will stay unchanged.`
      : `Remove the last increase of ${data.undo} from estimated production? Use this only for a false detection.`;
    if(window.confirm(prompt)) update(action);
  }
  collect.onclick=()=>confirmAction("collect");
  undo.onclick=()=>confirmAction("undo");
  get("egg-days").onchange=()=>{if(data) draw();};
  new MutationObserver(()=>{if(!workspace.hidden)update();}).observe(workspace,{attributes:true,attributeFilter:["hidden"]});
  function poll() { update(); setTimeout(poll, typeof farm !== "undefined" && farm.cloud ? 15000 : 1500); }
  setTimeout(poll,1500);
  update();
})();
