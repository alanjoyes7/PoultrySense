(() => {
  const panel = document.querySelector("#training-samples");
  const auto = panel.querySelector("input");
  const status = panel.querySelector("small");
  let suggestions, source, worker, busy, next, last, previous, timer;
  const editor = document.querySelector("#label-editor");
  function review(bitmap, initial, reason) {
    const canvas = editor.querySelector("canvas");
    const ctx = canvas.getContext("2d");
    const checked = editor.querySelector("input");
    const done = editor.querySelector("#save-labels");
    const undo = editor.querySelector("#undo-box");
    const clamp = n => Math.round(Math.min(1, Math.max(0, n))*10000);
    let boxes = initial.map(([c,...xy]) => [c,...xy.map(clamp)])
      .filter(([,x,y,r,b]) => x < r && y < b);
    let mode = reason === "wrong" ? 2 : 0, start;
    const history = [];
    canvas.width = bitmap.width;
    canvas.height = bitmap.height;
    function draw(extra) {
      ctx.drawImage(bitmap,0,0);
      const unit = canvas.width / 10000, vertical = canvas.height / 10000;
      const size = Math.max(14, Math.round(canvas.width / 36));
      ctx.font = "bold " + size + "px sans-serif";
      for (const [c,x,y,r,b] of extra ? [...boxes,extra] : boxes) {
        ctx.strokeStyle = c ? "#ffda44" : "#60ffd4";
        ctx.lineWidth = Math.max(2, size/7);
        ctx.strokeRect(x*unit,y*vertical,(r-x)*unit,(b-y)*vertical);
        ctx.fillStyle = "#123330";
        ctx.fillRect(x*unit,y*vertical,size,size);
        ctx.fillStyle = ctx.strokeStyle;
        ctx.fillText(c ? "E" : "B",x*unit,y*vertical+size*.85);
      }
    }
    function refresh() {
      checked.checked = false;
      done.disabled = true;
      undo.disabled = !history.length;
      const eggs = boxes.filter(b => b[0]).length;
      editor.querySelector("#editor-count").textContent = boxes.length > 100 ?
        "Too many boxes. Choose Review later." : boxes.length ?
        (boxes.length-eggs)+" birds · "+eggs+" eggs" : "Empty photo. Save only if no birds or eggs are visible.";
      draw();
    }
    const controls = editor.querySelectorAll("[data-mode]");
    function choose(n) {
      mode = n;
      controls.forEach(b => b.setAttribute("aria-pressed", Number(b.dataset.mode)===mode));
    }
    controls.forEach(b => b.onclick = () => choose(Number(b.dataset.mode)));
    choose(mode);
    const point = e => {
      const rect = canvas.getBoundingClientRect();
      return [clamp((e.clientX-rect.left)/rect.width),clamp((e.clientY-rect.top)/rect.height)];
    };
    const rectangle = ([x,y]) => [mode,Math.min(start[0],x),Math.min(start[1],y),
      Math.max(start[0],x),Math.max(start[1],y)];
    canvas.onpointerdown = e => {
      if (!e.isPrimary) return;
      canvas.setPointerCapture(e.pointerId);
      start = point(e);
    };
    canvas.onpointermove = e => {
      if (start && e.isPrimary && mode !== 2) draw(rectangle(point(e)));
    };
    canvas.onpointercancel = () => { start = null; draw(); };
    canvas.onpointerup = e => {
      if (!start || !e.isPrimary) return;
      const [c,x,y,r,b] = rectangle(point(e));
      const [u,v] = start;
      start = null;
      draw();
      if (c === 2) {
        const area = a => (a[3]-a[1])*(a[4]-a[2]);
        const hit = boxes.filter(([,l,t,h,k]) => l<=u && u<=h && t<=v && v<=k)
          .sort((a,b) => area(a)-area(b))[0];
        if (!hit) return;
        history.push(boxes);
        boxes = boxes.filter(a => a !== hit);
      } else {
        if (r-x < 45 || b-y < 45) return;
        history.push(boxes);
        boxes = [...boxes,[c,x,y,r,b]];
      }
      refresh();
    };
    undo.onclick = () => { if (history.length) boxes = history.pop(); refresh(); };
    checked.onchange = () => done.disabled = !checked.checked || boxes.length > 100;
    refresh();
    editor.returnValue = "cancel";
    editor.showModal();
    return new Promise(resolve => {
      done.onclick = () => editor.close("save");
      editor.querySelector("#save-draft").onclick = () => editor.close("later");
      editor.querySelector("#cancel-labels").onclick = () => editor.close("cancel");
      editor.onclose = () => {
        canvas.width = canvas.height = 1;
        canvas.onpointerdown = canvas.onpointermove = canvas.onpointerup = canvas.onpointercancel = null;
        controls.forEach(b => b.onclick = null);
        undo.onclick = checked.onchange = editor.onclose = null;
        resolve(editor.returnValue === "save" ? boxes : editor.returnValue === "later" ? null : false);
      };
    });
  }
  function finish(message) {
    clearTimeout(timer);
    busy = false;
    status.textContent = message;
    panel.querySelectorAll("button").forEach(b => b.disabled = false);
  }
  function stop() {
    if (editor.open) editor.close("cancel");
    worker?.terminate();
    worker = source = null;
    panel.hidden = true;
    auto.checked = false;
    finish("Manual saves only");
  }
  function failed() {
    worker?.terminate();
    worker = null;
    auto.checked = false;
    finish("Save unconfirmed. Check your connection and sign in again if needed.");
  }
  async function save(reason) {
    if (!source || busy) return;
    busy = true;
    panel.querySelectorAll("button").forEach(b => b.disabled = true);
    status.textContent = "Saving photo…";
    const session = source;
    try {
      if (!worker) {
        worker = new Worker("/static/sample-worker.mjs");
        worker.onerror = failed;
        worker.onmessage = ({data}) => {
          if (data.error) auto.checked = false;
          finish(data.message);
        };
      }

      const active = worker;
      const initial = reason === "auto" ? null : suggestions();
      const bitmap = await createImageBitmap(source());
      let boxes;
      if (initial && session === source && worker === active) {
        boxes = await review(bitmap, initial, reason);
        if (boxes === false) {
          bitmap.close();
          if (session === source) finish("Cancelled");
          return;
        }
      }
      if (source !== session || worker !== active || (reason === "auto" && !auto.checked)) {
        bitmap.close();
        if (source === session && worker === active) finish("Manual saves only");
        return;
      }
      timer = setTimeout(failed, 20000);
      worker.postMessage({bitmap, reason, boxes, tab: sessionStorage.farmTab}, [bitmap]);
    } catch (error) { console.error(error.message);
      if (source === session) failed();
    }
  }
  panel.querySelectorAll("button").forEach(b => b.onclick = () => save(b.dataset.sample));
  auto.onchange = () => {
    previous = null;
    next = last = performance.now();
    if (!busy) status.textContent = auto.checked ? "Watching for changes" : "Manual saves only";
  };
  window.trainingSamples = {
    start(read, propose) {
      suggestions = propose;
      stop();
      source = read;
      panel.hidden = false;
    },
    stop,
    observe(boxes) {
      if (!source || !auto.checked || busy || !Array.isArray(boxes)) return;
      const now = performance.now();
      if (now < next) return;
      next = now + 1000;
      const signature = boxes.length + "/" + boxes.filter(b => b.egg).length;
      if (signature === previous && !boxes.some(b => b.score < .55) && now - last < 60000) return;
      previous = signature;
      last = now;
      next = now + 15000;
      save("auto");
    }
  };
})();
