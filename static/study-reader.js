'use strict';
const $=id=>document.getElementById(id),canvas=$('reader-canvas'),ctx=canvas.getContext('2d');
const COLORS={negative:'#00a9de',weak:'#d4b900',moderate:'#f37b00',strong:'#cf164c',exclude:'#373936'};
let packet=null,index=0,mode='pan',image=null,scale=1,tx=0,ty=0,down=null,dirty=false,undo=[],objectURL=null,imageRequest=0,loading=false;
const cleanKeys=['revision','locked','status','points','her2_category','membrane_pattern','note','complete_count'];
const clean=a=>Object.fromEntries(cleanKeys.filter(k=>a[k]!==undefined).map(k=>[k,a[k]]));
const empty=()=>({revision:0,locked:false,status:'assessed',points:[],her2_category:null,membrane_pattern:'',note:'',complete_count:false});
const field=()=>packet.fields[index];
const annotation=()=>packet.annotations[field().id]??(packet.annotations[field().id]=empty());
let saving=null;
const canEdit=()=>saving!=='lock'&&!annotation().locked&&!packet.reference_locked;
const storageKey=()=>`pathadin-study:${packet.study_id}:${packet.reader_id}:${packet.fingerprint}`;
function say(t,error=false){$('reader-message').textContent=t;$('reader-message').classList.toggle('error',error);}
function node(tag,text){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;return e;}
async function remote(suffix='',body){const r=await fetch('/api/study-reader/'+packet.study_id+suffix,{method:body===undefined?'GET':'POST',headers:{'content-type':'application/json','x-study-key':packet.key},body:body===undefined?undefined:JSON.stringify(body)});if(!r.ok){const e=await r.json();throw Error(typeof e.detail==='string'?e.detail:JSON.stringify(e.detail));}return r;}
function backup(){if(!packet)return;try{localStorage.setItem(storageKey(),JSON.stringify(packet.annotations));}catch{say('Browser storage unavailable. Use Export answers frequently.',true);}}
function collect(){if(!packet||!canEdit())return;Object.assign(annotation(),{status:$('assessability').value,her2_category:field().marker==='HER2'?($('her2-category').value||null):null,membrane_pattern:$('membrane-pattern').value,note:$('reader-note').value,complete_count:$('all-counted').checked});dirty=true;backup();}
function controls(){const a=annotation(),her2=field().marker==='HER2';$('marker-title').textContent=field().marker+ (field().organ?' · '+field().organ:'');$('field-title').textContent=`Field ${index+1} / ${packet.fields.length}`;$('nuclear-form').hidden=her2;$('her2-form').hidden=!her2;
  $('assessability').value=a.status;$('her2-category').value=a.her2_category||'';$('membrane-pattern').value=a.membrane_pattern;$('reader-note').value=a.note;$('all-counted').checked=a.complete_count;
  for(const id of ['assessability','her2-category','membrane-pattern','reader-note','all-counted','undo'])$(id).disabled=!canEdit();
  for(const id of ['save-draft','lock-reading'])$(id).disabled=Boolean(saving)||!canEdit();
  for(const b of document.querySelectorAll('[data-mode]'))b.disabled=b.dataset.mode!=='pan'&&!canEdit();
  $('reading-state').textContent=a.locked?'Locked · cannot be edited':'Draft · not submitted';$('scale-label').textContent=`${field().pixels.join(' × ')} px${field().physical_um?' · '+field().physical_um.map(v=>v.toFixed(1)).join(' × ')+' µm':''}`;
  const n=a.points.filter(p=>p.label!=='exclude'),pos=n.filter(p=>p.label!=='negative').length;$('counts').textContent=her2?'Expert membrane assessment':`${n.length} total · ${n.length-pos} negative · ${pos} positive${n.length?' · '+(100*pos/n.length).toFixed(2)+'%':''}`;
  $('assigned-fields').replaceChildren();packet.fields.forEach((f,i)=>{const b=node('button',`${i+1}. ${f.marker}${packet.annotations[f.id]?.locked?' ✓':''}`);b.disabled=Boolean(saving);b.onclick=()=>go(i);$('assigned-fields').append(b);});
  $('previous').disabled=Boolean(saving)||index===0;$('next').disabled=Boolean(saving)||index===packet.fields.length-1;
}
function fit(){if(!image)return;scale=Math.min(canvas.clientWidth/image.width,canvas.clientHeight/image.height)*.96;tx=(canvas.clientWidth-image.width*scale)/2;ty=(canvas.clientHeight-image.height*scale)/2;draw();}
function draw(){const ratio=window.devicePixelRatio||1,w=canvas.clientWidth,h=canvas.clientHeight;if(canvas.width!==Math.round(w*ratio)||canvas.height!==Math.round(h*ratio)){canvas.width=Math.round(w*ratio);canvas.height=Math.round(h*ratio);}ctx.setTransform(ratio,0,0,ratio,0,0);ctx.clearRect(0,0,w,h);if(!image)return;ctx.drawImage(image,tx,ty,image.width*scale,image.height*scale);if($('show-points').checked)for(const p of annotation().points){const x=tx+p.x*scale,y=ty+p.y*scale;if(x<0||y<0||x>w||y>h)continue;ctx.beginPath();ctx.arc(x,y,3.5,0,2*Math.PI);ctx.fillStyle=COLORS[p.label];ctx.fill();ctx.lineWidth=1;ctx.strokeStyle='white';ctx.stroke();}}
function zoom(factor,x=canvas.clientWidth/2,y=canvas.clientHeight/2){if(!image)return;const next=Math.max(.02,Math.min(30,scale*factor)),r=next/scale;tx=x-(x-tx)*r;ty=y-(y-ty)*r;scale=next;draw();}
function setMode(m){mode=m;for(const b of document.querySelectorAll('[data-mode]'))b.setAttribute('aria-pressed',String(b.dataset.mode===m));canvas.style.cursor=m==='pan'?'grab':'crosshair';}
function validate(a){if(a.status==='unable_to_assess'){if(!a.note.trim())throw Error('Explain why this field cannot be assessed');a.her2_category=null;return;}if(field().marker==='HER2'){if(!a.her2_category||!a.membrane_pattern.trim())throw Error('Choose a HER2 category and describe the membrane pattern');}else if(!a.complete_count||!a.points.some(p=>p.label!=='exclude'))throw Error('Mark all positive and negative target nuclei, then confirm the complete count');if(packet.role==='adjudicator'&&!a.note.trim())throw Error('Record the adjudication rationale');}
async function save(lock=false){
  if(saving||!canEdit())return;
  collect();
  const a=annotation(),fid=field().id;
  if(lock){validate(a);if(!window.confirm('Lock this reading? It cannot be changed after submission.'))return;}
  const submitted={...clean(a),locked:lock};
  if(packet.offline){
    packet.annotations[fid]=submitted;
    say(lock?'Reading locked locally. Export answers and return the JSON to your coordinator.':'Draft saved in this browser. Export answers for a durable backup.');
  }else{
    // The points array is mutable. Snapshot its contents before yielding to the reader.
    const snapshot=lock?null:JSON.stringify(submitted);
    saving=lock?'lock':'draft';controls();if(lock)adjudication();
    try{
      const r=await remote('/fields/'+fid,submitted),stored=await r.json();
      const current=packet.annotations[fid];
      if(!lock&&JSON.stringify(clean(current))!==snapshot){
        // Acknowledge the stored version without replacing subsequent edits.
        current.revision=stored.revision;dirty=true;
        say('Earlier draft saved. Save the newer changes before leaving this field.');
        backup();return;
      }
      packet.annotations[fid]=stored;
      say(lock?'Reading locked and saved.':'Draft saved.');
    }finally{
      saving=null;controls();if(lock)adjudication();
    }
  }
  backup();dirty=false;setMode('pan');if(packet.offline){controls();if(lock)adjudication();}draw();
}
function adjudication(){const panel=$('adjudication');panel.hidden=packet.role!=='adjudicator';$('independent-readings').replaceChildren();if(panel.hidden)return;let n=0;for(const readings of Object.values(packet.independent_readings||{})){const a=readings[field().id],box=node('div');box.append(node('strong','Reader '+(++n)),node('pre',JSON.stringify(a.summary,null,2)),node('p',a.membrane_pattern||''),node('p',a.note||''));const b=node('button','Use this reading as a starting point');b.disabled=!canEdit();b.onclick=()=>{if(!canEdit())return;const revision=annotation().revision;packet.annotations[field().id]={...structuredClone(clean(a)),revision,locked:false,note:'',complete_count:false};dirty=true;backup();controls();draw();say('Review all points / category, confirm the count and document the adjudication rationale.');};box.append(b);$('independent-readings').append(box);}}
async function show(){const seq=++imageRequest;image=null;setMode('pan');undo=[];controls();adjudication();draw();say('Loading the exact study image…');const img=new Image();if(objectURL){URL.revokeObjectURL(objectURL);objectURL=null;}let url;
  if(packet.offline)url='images/'+field().id+'.png';else{const r=await remote('/fields/'+field().id+'.png');const b=await r.blob();if(seq!==imageRequest)return;url=objectURL=URL.createObjectURL(b);}
  await new Promise((resolve,reject)=>{img.onload=resolve;img.onerror=()=>reject(Error('Unable to load field image. Extract the entire reader ZIP, including its images folder.'));img.src=url;});if(seq!==imageRequest)return;image=img;fit();say(annotation().locked?'Locked reading. You can still inspect the image.':'Ready. Inspect and mark the field independently.');}
async function go(i){if(loading||saving)return;loading=true;try{if(dirty&&!annotation().locked)await save();if(dirty)return;index=Math.max(0,Math.min(packet.fields.length-1,i));dirty=false;await show();}catch(e){say(e.message,true);}finally{loading=false;}}
async function initialize(p){packet=p;packet.annotations??={};if(packet.offline){try{const cached=JSON.parse(localStorage.getItem(storageKey())||'null');if(cached)for(const f of packet.fields){if(!packet.annotations[f.id]?.locked&&cached[f.id])packet.annotations[f.id]=cached[f.id];}}catch{}}
  $('reader-login').hidden=true;$('reader-workspace').hidden=false;$('reader-badge').textContent=packet.role==='adjudicator'?'Adjudication · models hidden':'Independent reading · answers hidden';$('reader-instructions').textContent=packet.instructions||'No additional instructions.';$('rubric').textContent=packet.her2_rubric;
  if(!packet.zero_plus)$('her2-category').querySelector('option[value="0+"]')?.remove();await show();}
for(const b of document.querySelectorAll('[data-mode]'))b.onclick=()=>setMode(b.dataset.mode);
canvas.addEventListener('wheel',e=>{e.preventDefault();const r=canvas.getBoundingClientRect();zoom(Math.exp(-e.deltaY*.0015),e.clientX-r.left,e.clientY-r.top);},{passive:false});
canvas.onpointerdown=e=>{if(e.button!==0)return;canvas.setPointerCapture(e.pointerId);down={x:e.offsetX,y:e.offsetY,tx,ty,moved:false};};
canvas.onpointermove=e=>{if(!down)return;const dx=e.offsetX-down.x,dy=e.offsetY-down.y;if(Math.hypot(dx,dy)>4)down.moved=true;if(down.moved){tx=down.tx+dx;ty=down.ty+dy;draw();}};
canvas.onpointerup=e=>{if(!down)return;const moved=down.moved;down=null;if(moved||mode==='pan'||!image||!canEdit())return;const x=(e.offsetX-tx)/scale,y=(e.offsetY-ty)/scale;if(x<0||y<0||x>=image.width||y>=image.height)return;const a=annotation();undo.push(structuredClone(a.points));if(undo.length>50)undo.shift();let near=-1,best=7/scale;for(let i=0;i<a.points.length;i++){const d=Math.hypot(a.points[i].x-x,a.points[i].y-y);if(d<best){best=d;near=i;}}
  if(mode==='erase'){if(near>=0)a.points.splice(near,1);}else if(near>=0)a.points[near].label=mode;else a.points.push({x:Number(x.toFixed(4)),y:Number(y.toFixed(4)),label:mode});a.complete_count=false;dirty=true;backup();controls();draw();};
canvas.onpointercancel=()=>{down=null;};$('undo').onclick=()=>{if(undo.length&&canEdit()){annotation().points=undo.pop();annotation().complete_count=false;dirty=true;backup();controls();draw();}};
$('fit').onclick=fit;$('zoom-in').onclick=()=>zoom(1.4);$('zoom-out').onclick=()=>zoom(1/1.4);$('show-points').onchange=draw;$('previous').onclick=()=>go(index-1);$('next').onclick=()=>go(index+1);
for(const id of ['assessability','her2-category','membrane-pattern','reader-note','all-counted'])$(id).addEventListener('input',collect);
$('save-draft').onclick=()=>save().catch(e=>say(e.message,true));$('lock-reading').onclick=()=>save(true).catch(e=>say(e.message,true));
$('export-answers').onclick=()=>{if(!packet)return;collect();const answer={study_id:packet.study_id,fingerprint:packet.fingerprint,reader_id:packet.reader_id,key:packet.key,annotations:Object.fromEntries(Object.entries(packet.annotations).map(([f,a])=>[f,clean(a)]))};const u=URL.createObjectURL(new Blob([JSON.stringify(answer,null,2)],{type:'application/json'})),a=node('a');a.href=u;a.download='Pathadin-answers-'+packet.reader_id.slice(0,8)+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(u),2000);say('Answers exported. Return the JSON to your coordinator; keep a backup.');};
$('restore-answers').onchange=async()=>{try{const f=$('restore-answers').files[0];if(!f)return;const r=JSON.parse(await f.text());if(r.fingerprint!==packet.fingerprint||r.reader_id!==packet.reader_id)throw Error('Backup belongs to a different study or reader');if(!packet.offline)throw Error('For online reading, ask the coordinator to import the backup');for(const [fid,a]of Object.entries(r.annotations)){if(!packet.fields.some(f=>f.id===fid))throw Error('Unknown field in backup');if(!packet.annotations[fid]?.locked)packet.annotations[fid]=clean(a);}backup();dirty=false;await show();}catch(e){say(e.message,true);}};
window.addEventListener('keydown',e=>{if(['INPUT','TEXTAREA','SELECT'].includes(e.target.tagName))return;if(e.key==='Escape')setMode('pan');const m={'0':'negative','1':'weak','2':'moderate','3':'strong','x':'exclude','m':'pan'}[e.key.toLowerCase()];if(m&&packet&&canEdit())setMode(m);});
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue='';}});new ResizeObserver(()=>draw()).observe($('canvas-wrap'));
$('login').onclick=async()=>{try{packet={study_id:$('login-study').value,key:$('login-key').value};const r=await remote();await initialize({...await r.json(),key:packet.key,offline:false});}catch(e){say(e.message,true);}};
if(window.STUDY_PACKET)initialize(window.STUDY_PACKET).catch(e=>say(e.message,true));else{$('reader-login').hidden=false;say('Enter your assigned study ID and reader access key, or open the offline reader package.');}
