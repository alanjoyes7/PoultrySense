(() => {
  const panel = document.querySelector("#training-samples");
  const auto = panel.querySelector("input");
  const status = panel.querySelector("small");
  let source, worker, busy, next, last, previous, timer;
  function finish(message) {
    clearTimeout(timer);
    busy = false;
    status.textContent = message;
    panel.querySelectorAll("button").forEach(b => b.disabled = false);
  }
  function stop() {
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
      timer = setTimeout(failed, 20000);
      const active = worker;
      const bitmap = await createImageBitmap(source());
      if (source !== session || worker !== active || (reason === "auto" && !auto.checked)) {
        bitmap.close();
        if (source === session && worker === active) finish("Manual saves only");
        return;
      }
      worker.postMessage({bitmap, reason, tab: sessionStorage.farmTab}, [bitmap]);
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
    start(read) {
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
