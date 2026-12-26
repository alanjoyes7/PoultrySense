// Optional specialist for Balanced. Use one backend, one frame at a time.
export function createFusion({load, prepare, appearance, recoverBirds, live, primary, primaryAhead,
                              detect, overlap, contained, interrupted, outline, cageView, firstLook, foreground}) {
  let pending, model;
  function preload() {
    // Share one download. Live frames continue through Balanced while it loads.
    // A failed or invalid model disables the optional path for this worker.
    pending ??= load().then(net => {model=net; return true;}).catch(() => false);
    return pending;
  }
  async function propose(data) {
    if (!model) {
      if (!data.waitForModel5) {void preload(); return null;}
      if (!await preload() || !model) return null;
    }
    if (await interrupted()) return null;
    try {return await detect(model,data.pixels,data);}
    catch {model=null; return null;}
  }

  // A high-frequency view is only a routing hint. It can include foliage or a fence.
  // A detection still needs class, size and confidence checks below.
  function detail(p) {
    let dx=0,dy=0;
    for(let y=1;y<224;y+=2) for(let x=1;x<224;x+=2) {
      const i=(y*224+x)*4+1;
      dx+=Math.min(60,Math.abs(p[i]-p[i-4]));
      dy+=Math.min(60,Math.abs(p[i]-p[i-896]));
    }
    return Math.min(dx,dy)/(112*112);
  }

  function smallEgg(b,data) {
    const w=b.w*data.width,h=b.h*data.height;
    return b.egg && b.w*b.h<=.012 && w>=4 && h>=4 && w/h>=.45 && w/h<=2.1;
  }
  function distinct(b,list) {
    return list.every(t=>overlap(b,t)<.35 && contained(b,t)<.68);
  }

  // Sparse wire scenes can skip a second specialist and the entire tile grid.
  // Retain the original path for strong evidence of a flock or a large foreground object.
  function wireResult(data,rows,first) {
    if (!rows.length) return null;
    const eggs=rows.filter(b=>smallEgg(b,data) && b.score>=.60);
    const birds=rows.filter(b=>!b.egg && b.score>=.36);
    const peers=first.filter(b=>!b.egg && b.score>=.36);
    if (birds.length>2 || peers.length>=3 || eggs.length>6 ||
        [...birds,...peers].some(b=>b.w*b.h>.14) ||
        [...first,...rows].some(b=>b.egg && b.score>=.60 && b.w*b.h>.012)) return null;
    if (!eggs.length && !birds.some(b=>b.score>=.6)) return null;
    const strong=birds.filter(b=>b.score>=.65 || (eggs.length && b.score>=.45) ||
      peers.some(t=>overlap(t,b)>.45));
    if (!strong.length && !eggs.length) return null;
    return eggs.concat(strong.filter(b=>distinct(b,eggs)));
  }
  async function evaluate(data) {
    if (!data.pixels) prepare(data);
    const [present,bird]=await appearance(data.scene);
    if (present<.2) {
      const boxes=bird>-.25 && present>-.4 ? await recoverBirds(data) : [];
      if(!boxes.length && data.foreground && data.moving && foreground && !await interrupted())
        await foreground(data);
      return {boxes,path:"scene"};
    }

    const texture=detail(data.scene);
    const wire=texture>=14;
    // For a clear bird scene with medium detail, run Model5 in the existing
    // specialist slot. A WASM helper can run the primary view in parallel.
    const switchBird=!wire && texture>=7 && present>=.90 && bird>.45;
    const job=(switchBird || wire) && model ? primaryAhead?.(data) : null;
    // Serial phone preview: run both compact models before the larger
    // specialist. Keep their results for this frame's regular verification.
    // A CPU helper already overlaps the primary and specialist jobs.
    let early, cageRows;
    const hint=data.moving && data.fastHints && firstLook && (wire || switchBird);
    if(hint && !job && present>=.35) {
      early=await primary(data);
      await firstLook(data,early,present,bird);
      if(await interrupted()) return result([],"cancelled");
    }
    // Fixed view never draws a guessed position. Let the direct wire check
    // finish before paying for a cage view that only the fallback may need.
    if(!data.confirmOnly && !job && wire && model && data.quickCrowd && data.moving && !data.waitForModel5 &&
        present>=.4 && bird>=.25 && cageView && outline) {
      early??=await primary(data);
      if(await interrupted()) return result([],"cancelled");
      if(early.some(b=>!b.egg && b.score>=.35) && !early.some(b=>b.egg && b.score>=.35)) {
        cageRows=await cageView(data);
        if(await interrupted()) return result([],"cancelled");
        const hints=early.filter(b=>!b.egg && b.score>=.35 &&
          cageRows.some(t=>!t.egg && t.score>=.4 &&
            Math.max(t.score,b.score)>=.55 && overlap(t,b)>.55));
        if(hints.length) outline(hints);
      }
    }
    const rows=wire || switchBird ? await propose(data) : null;
    let primaryRows=early ?? await job;
    if(hint && !early && primaryRows) await firstLook(data,primaryRows,present,bird);
    if (wire && rows && rows.some(b=>b.score>=.60) && !await interrupted()) {
      // The full check uses this exact image and model too. Reuse even an
      // empty result. Never reuse predictions across frames.
      primaryRows??=await primary(data);
      const direct=wireResult(data,rows,primaryRows);
      if (direct) return result(direct,"sparse");
      if(!data.confirmOnly && data.moving && outline && present>=.4 && bird>=0 && !await interrupted()) {
        const agreed=primaryRows.filter(b=>!b.egg && b.score>=.5 &&
          rows.some(t=>!t.egg && t.score>=.5 && overlap(t,b)>.5) &&
          !rows.some(t=>t.egg && t.score>=.45 && overlap(t,b)>.3));
        if(agreed.length) outline(agreed);
      }
    }
    if (await interrupted()) return result([],"cancelled");
    // Wire-specific outlines above are display-only. Keep specialist vetoes.
    const input=switchBird ? {...data,primaryRows,specialistRows:rows} :
      wire ? {...data,primaryRows,cageRows,moving:rows ? false : data.moving} : data;
    let boxes=await live(input,data.bitmap,present,bird);
    if (switchBird) return result(boxes,rows ? "bird-slot" : "fallback");
    if (wire) {
      // Isolated hardware often gets a small bird vote. Require corroboration
      // in sparse, egg-bearing views, never when the specialist is unavailable.
      if (rows?.some(b=>smallEgg(b,data) && b.score>=.45) &&
          boxes.filter(b=>!b.egg).length<=2) {
        boxes=boxes.filter(b=>b.egg || b.w*b.h>=.05 ||
          rows.some(t=>!t.egg && t.score>=.20 && overlap(t,b)>=.30));
      }
      return result(boxes,rows ? "wire-check" : "fallback");
    }

    const checkEgg=boxes.some(b=>b.egg && b.score<.60) &&
      boxes.filter(b=>b.egg && b.score>=.60).length>=2;
    if (!checkEgg) return result(boxes,"balanced");
    const extra=await propose(data);
    if (!extra) return result(boxes,"fallback");
    for (const b of extra) {
      if (b.egg && b.score>=.75) {
        const i=boxes.findIndex(t=>t.egg && t.score<.60 && overlap(t,b)>.40);
        if (i>=0 && distinct(b,boxes.filter((_,j)=>j!==i))) boxes[i]=b;
      }
    }
    return result(boxes,"check");
  }
  function result(boxes,path) {
    return {boxes:boxes.sort((a,b)=>b.score-a.score).slice(0,100),path};
  }
  return {preload,evaluate};
}
