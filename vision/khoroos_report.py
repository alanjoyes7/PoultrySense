"""Build an offline, self-contained test viewer for the private shed frames."""

import base64
import json

from vision.khoroos_compare import MODELS, OUT, samples

TEMPLATE = """<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1">
<title>PoultrySense | Shed comparison</title><style>
*{box-sizing:border-box}body{margin:0;background:#f7f4ea;color:#173c30;font:16px/1.55 system-ui,sans-serif}
main{max-width:1240px;margin:auto;padding:42px 24px}h1{font-size:clamp(32px,5vw,56px);line-height:1.06;letter-spacing:-.04em;margin:10px 0}
h2{margin:32px 0 10px;letter-spacing:-.025em}summary,button,select{cursor:pointer}small{letter-spacing:.12em;text-transform:uppercase;font-weight:700}
p{max-width:76ch;color:#465e52}nav,article{display:flex;gap:12px;flex-wrap:wrap;align-items:center}
button,select{padding:10px 14px;border-radius:9px;background:#fffdf7;border:1px solid #a8bdb1;font:inherit;color:inherit}
button{background:#184733;color:white}figure{flex:1 1 280px;margin:0}figcaption{font-size:15px;font-weight:600;margin:8px 0}
svg{display:block;width:100%;border-radius:12px}section{overflow:auto}
table{width:100%;border-collapse:collapse;text-align:right;white-space:nowrap;background:#fffdf7;font-variant-numeric:tabular-nums}
th,td{border-bottom:1px solid #dde3d9;padding:11px 12px}th:first-child,td:first-child{text-align:left}th{background:#e3eadd}
:focus-visible{outline:3px solid #749857}a{color:#184733}</style>
<main><small>PoultrySense &nbsp; / &nbsp; Private camera study</small>
<h1>Which birds did we find?</h1>
<p>Compare the same shed frame across detectors. Green boxes are bird predictions. Gold boxes are egg predictions from model4. Turn on the dashed white reference boxes to check what each detector missed.</p>
<nav><button id=prev aria-label="Previous frame">←</button><select id=frame aria-label="Choose frame"></select><button id=next aria-label="Next frame">→</button>
<label><input type=checkbox id=truth> Reference boxes</label>
<label><input type=checkbox id=tuned> Validation thresholds</label></nav>
<article id=grid></article>
<h2>Birds in held-out shed footage</h2><section id=shed></section>
<h2>Birds across all test images</h2><section id=all></section>
<p id=background></p>
<h2>Eggs from model4</h2><section id=egg></section>
<p>Each prediction must overlap one unused reference box by at least 50% IoU. F1 balances precision and recall. Reference labels are approximate and adjacent frames are correlated. This test covers one bird clip and one egg clip from your shed. A box count measures what was visible in that frame. Laying events require separate evidence.</p>
<details><summary>How to read the results</summary><p>Extra boxes include duplicates and boxes in the wrong place. False boxes on empty or human images are a subset of extras. Khoroos D-FINE predicts chickens only. The comparison uses the actual model4 Chrome worker and Khoroos FP32 ONNX detectors. Validation thresholds are chosen before scoring the test set. model4 always uses the dashboard thresholds.</p>
<p>Khoroos 0.6.0. <a href="https://pypi.org/project/khoroos/0.6.0/">Software</a> and <a href="https://huggingface.co/amirivojdan/khoroos_detector_dfine_l">model licences</a> restrict reuse to noncommercial work.</p></details></main>
<script>
const data=PAYLOAD;
const $=s=>document.getElementById(s), names=['model4','dfine_n','dfine_l'], titles=['model4','Khoroos Nano','Khoroos Large'];
let index=0;
const pct=n=>(100*n).toFixed(1)+'%';
function table(rows){
 return '<table><thead><tr>'+['Detector','Found','Extra','Missed','Precision','Recall','F1'].map(x=>'<th>'+x+'</th>').join('')+'</tr></thead><tbody>'+rows.map(([name,r])=>'<tr>'+[name,r.matched,r.extra,r.missed,pct(r.precision),pct(r.recall),pct(r.f1)].map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
}
data.frames.forEach((f,i)=>$('frame').add(new Option((f.egg?'Egg':'Bird')+' clip · frame '+f.num,i)));
function draw(){
 const f=data.frames[index], test=data.summary.test, t=$('tuned').checked;
 $('frame').value=index;
 const threshold=n=>n==='model4'||t?data.summary.thresholds[n]:.65;
 const result=n=>test[n+(n==='model4'||t?'':'_default')];
 const rect=(b,color,dashed=false)=>'<rect x="'+b.x*100+'" y="'+b.y*100+'" width="'+b.w*100+'" height="'+b.h*100+'" fill="none" stroke="'+color+'" stroke-width="2" vector-effect="non-scaling-stroke" '+(dashed?'stroke-dasharray="5 3"':'')+'/>';
 $('grid').innerHTML=names.map((n,i)=>{
   const boxes=f.boxes[n].filter(b=>b.score>=(b.egg ? .6 : threshold(n)));
   const birds=boxes.filter(b=>!b.egg).length;
   return '<figure><figcaption>'+titles[i]+' · '+birds+' birds'+(i?'':' · '+(boxes.length-birds)+' eggs')+'</figcaption><svg role="img" aria-label="'+titles[i]+' detections" viewBox="0 0 100 '+f.ratio*100+'"><g transform="scale(1 '+f.ratio+')"><image href="data:image/jpeg;base64,'+f.img+'" width="100" height="100" preserveAspectRatio="none"/>'+boxes.map(b=>rect(b,b.egg?'#ffcc43':'#71fa89')).join('')+($('truth').checked?f.truth.map(([c,x,y,w,h])=>rect({x:x-w/2,y:y-h/2,w,h},'white',true)).join(''):'')+'</g></svg></figure>'
 }).join('');
 for(const k of ['shed','all'])$(k).innerHTML=table(names.map((n,i)=>[titles[i]+' @ '+threshold(n).toFixed(2),result(n)[k]]));
 $('background').textContent='False bird boxes on '+test.negatives+' negative images — '+names.map((n,i)=>titles[i]+' '+result(n).false_boxes).join(', ')+'.';
 $('egg').innerHTML=table([['Shed @ 0.60',test.eggs.shed],['All images @ 0.60',test.eggs.all]]);
}
$('prev').onclick=()=>{index=(index+data.frames.length-1)%data.frames.length;draw()};
$('next').onclick=()=>{index=(index+1)%data.frames.length;draw()};
$('frame').onchange=e=>{index=+e.target.value;draw()};
$('truth').onchange=$('tuned').onchange=draw;draw();
</script></html>"""


def build():
    from io import BytesIO

    from PIL import Image

    labels, read = samples("test")
    frames = []
    predictions = {
        m: json.loads(
            (OUT / f"{'chrome' if m == 'model4' else m}-test.json").read_text()
        )["boxes"]
        for m in MODELS
    }
    for name, (source, truth) in labels.items():
        if source != "shed":
            continue
        raw = read(name)
        with Image.open(BytesIO(raw)) as image:
            ratio = image.height / image.width
        frames.append(
            {
                "num": int(name.split("_")[-1].split(".")[0]),
                "egg": any(c == 1 for c, *_ in truth),
                "img": base64.b64encode(raw).decode(),
                "ratio": ratio,
                "truth": truth,
                "boxes": {m: predictions[m][name] for m in MODELS},
            }
        )
    frames.sort(key=lambda f: (f["egg"], f["num"]))
    payload = json.dumps(
        {
            "frames": frames,
            "summary": json.loads((OUT / "comparison.json").read_text()),
        },
        allow_nan=False,
    )
    (OUT / "comparison.html").write_text(
        TEMPLATE.replace("PAYLOAD", payload.replace("<", r"\u003c")), encoding="utf8"
    )


if __name__ == "__main__":
    build()
