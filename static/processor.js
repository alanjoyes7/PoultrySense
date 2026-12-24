// A local speed decision, independent of farm accounts and camera frames.
// Bump the version when the trial weights, runtime or calibration scene change.
const cameraProcessor = (() => {
  const key = "poultrysense.camera.speed.v1";
  const day = 86400000;
  let memory;

  function remember(gpu, cpuMs, gpuMs, failed = false) {
    const result = {gpu, cpuMs, gpuMs, failed, at: Date.now()};
    memory = result;
    try { localStorage.setItem(key, JSON.stringify(result)); } catch { /* This tab only. */ }
    return result;
  }

  function saved() {
    let value = memory;
    try { value ??= JSON.parse(localStorage.getItem(key)); } catch { /* Ignore invalid data. */ }
    if (!value || typeof value.gpu !== "boolean") return null;
    const age = Date.now() - value.at;
    if (!(age >= 0 && age < (value.failed ? day : 7 * day))) return null;
    if (value.gpu && (value.failed || !faster(value.cpuMs, value.gpuMs))) return null;
    return value;
  }

  // Avoid switching for a marginal lead that could be ordinary timing noise.
  function faster(cpu, gpu) {
    return Number.isFinite(cpu) && Number.isFinite(gpu) && gpu > 0 && gpu <= cpu * .90;
  }

  function agree(a, b) {
    if (!a?.length || a.length !== b?.length) return false;
    const remaining = b.slice();
    return a.every(box => {
      const i = remaining.findIndex(other => box.egg === other.egg &&
        ["score","x","y","w","h"].every(k => Math.abs(box[k]-other[k]) < .01));
      if (i < 0) return false;
      remaining.splice(i, 1);
      return true;
    });
  }

  function compare(cpu, gpu) {
    if (!gpu || !agree(cpu.boxes, gpu.boxes)) return remember(false, null, null, true);
    return remember(faster(cpu.ms, gpu.ms), cpu.ms, gpu.ms);
  }

  async function plan(signal) {
    const cpu = {gpu:false,reason:"The GPU check could not start. Try reloading in Chrome."};
    if (!navigator.gpu)
      return {gpu:false,reason:"WebGPU is unavailable here. Try opening the site directly in Chrome."};
    if (navigator.connection?.saveData)
      return {gpu:false,reason:"Data Saver is on, so the GPU download was skipped."};
    if (typeof createImageBitmap !== "function")
      return {gpu:false,reason:"This browser cannot prepare the GPU speed check."};
    const result = saved();
    if (result) return result;
    let timer;
    try {
      const adapter = await Promise.race([
        navigator.gpu.requestAdapter(),
        new Promise(resolve => { timer=setTimeout(()=>resolve(null), 2000); }),
      ]);
      if (!adapter || adapter.info?.isFallbackAdapter || adapter.isFallbackAdapter || signal.aborted)
        return {gpu:false,reason:"The browser did not provide a hardware GPU in time."};
      const response = await fetch("/static/coop.webp", {signal});
      if (!response.ok) return cpu;
      return {gpu:false, sample:await response.blob()};
    } catch { return cpu; }
    finally { clearTimeout(timer); }
  }

  function describe(result) {
    if (result.reason) return "Using CPU. "+result.reason;
    if (result.failed) return "GPU check failed. Using CPU. The app will retry later.";
    if (!result.cpuMs || !result.gpuMs) return "Using CPU on this device.";
    return "Speed check · CPU " + Math.round(result.cpuMs) + " ms · GPU " +
      Math.round(result.gpuMs) + " ms. " + (result.gpu ? "GPU selected." : "CPU selected.");
  }
  return {plan, compare, describe, failed:()=>remember(false,null,null,true)};
})();
