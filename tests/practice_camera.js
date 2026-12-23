async () => {
  const canvas = document.createElement('canvas');
  canvas.width=416; canvas.height=320;
  const ctx=canvas.getContext('2d');
  let mode="Separate", right=.74;
  function draw(){
    right=mode==="Overlap" ? .34 : .74 + .065*Math.sin(performance.now()/475);
    ctx.fillStyle='#d6d1b4'; ctx.fillRect(0,0,416,320);
    if(mode==="Empty") return;
    for(const x of [109,right*416]){
      ctx.fillStyle='#514438'; ctx.beginPath(); ctx.ellipse(x,162,66,80,0,0,7); ctx.fill();
      ctx.fillStyle='#ab875b'; ctx.beginPath(); ctx.arc(x+33,98,23,0,7); ctx.fill();
      ctx.fillStyle='black'; ctx.beginPath(); ctx.arc(x+42,94,4,0,7); ctx.fill();
    }
    if(mode==="Hide marker") return;
    ctx.fillStyle='white'; ctx.fillRect(65,115,88,88);
    ctx.fillStyle='black'; ctx.fillRect(76,126,66,66);
    ctx.fillStyle='white';
    // OpenCV DICT_4X4_50, marker zero, independent of the page's SVG generator.
    for(let i=0;i<16;i++) if((0xb532 >> (15-i)) & 1)
      ctx.fillRect(87+11*(i%4),137+11*Math.floor(i/4),11,11);
  }
  document.title="Practice · PoultrySense";
  document.querySelector(".brand").append(" · Practice");
  const bar=document.createElement("div");
  bar.className="notice";
  bar.textContent="Simulated tracks · Link the right bird to Fern (Q02). Close this window to discard changes. ";
  for(const label of ["Separate","Overlap","Hide marker","Empty"]){
    const button=document.createElement("button");
    button.type="button";
    button.className="link";
    button.textContent=label;
    button.onclick=()=>{mode=label; draw();};
    bar.append(button);
  }
  document.querySelector("#camera-toggle").parentElement.before(bar);
  draw(); setInterval(draw, 75);
  navigator.mediaDevices.getUserMedia = async () => canvas.captureStream(10);
  window.Worker = class {
    postMessage(data){
      const box = cx => ({x:cx-.175,y:.2,w:.35,h:.6,cx,cy:.5,egg:false,score:.95});
      const output = data.model ? {ready:true} : {boxes:mode==="Empty" ? [] : [box(.26),box(right)]};
      setTimeout(()=>this.onmessage({data:output}),5);
    }
    terminate(){}
  };
}