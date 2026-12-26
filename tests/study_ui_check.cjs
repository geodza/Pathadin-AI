// Real reader functions in a small DOM harness; no browser, patient images or provider calls.
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert/strict');
const root=path.resolve(__dirname,'..');
for(const [html,js]of [['study.html','study.js'],['study-reader.html','study-reader.js']]){
  const markup=fs.readFileSync(path.join(root,'static',html),'utf8'),code=fs.readFileSync(path.join(root,'static',js),'utf8');
  const ids=[...markup.matchAll(/\bid="([^"]+)"/g)].map(x=>x[1]);assert.equal(ids.length,new Set(ids).size,`Duplicate IDs in ${html}`);
  for(const [,id]of code.matchAll(/\$\('([^']+)'\)/g))assert(ids.includes(id),`Missing ${id} in ${html}`);
}
class Element{
  constructor(id){this.id=id;this.value='';this.checked=false;this.disabled=false;this.hidden=false;this.textContent='';this.children=[];this.dataset={};this.style={};this.clientWidth=800;this.clientHeight=500;this.width=800;this.height=500;this.listeners={};this.classList={toggle(){}};}
  addEventListener(k,v){this.listeners[k]=v;} append(...v){this.children.push(...v);} replaceChildren(...v){this.children=v;}
  setAttribute(k,v){this[k]=v;} querySelector(){return {remove(){}};} setPointerCapture(){} getBoundingClientRect(){return {left:0,top:0};}
  click(){if(this.onclick)this.onclick();} getContext(){return {setTransform(){},clearRect(){},drawImage(){},beginPath(){},arc(){},fill(){},stroke(){}};}
}
const nodes=new Map(),html=fs.readFileSync(path.join(root,'static/study-reader.html'),'utf8');
for(const [,id]of html.matchAll(/\bid="([^"]+)"/g))nodes.set(id,new Element(id));
nodes.get('show-points').checked=true;
const buttons=['pan','negative','weak','moderate','strong','exclude','erase'].map(mode=>{const b=new Element(mode);b.dataset.mode=mode;return b;});
const doc={getElementById:id=>nodes.get(id),createElement:t=>new Element(t),querySelectorAll:()=>buttons};
const events={},saved=new Map();
const fixture={offline:true,study_id:'study',reader_id:'reader',fingerprint:'fingerprint',key:'reader-key',role:'reference',zero_plus:false,instructions:'',her2_rubric:'Field rubric',annotations:{},fields:[{id:'f1',marker:'ER',organ:'',pixels:[100,100],physical_um:[25,25]},{id:'f2',marker:'HER2',pixels:[100,100],physical_um:[25,25]}]};
const context={document:doc,window:{STUDY_PACKET:fixture,devicePixelRatio:1,confirm:()=>true,addEventListener:(k,v)=>events[k]=v},localStorage:{getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v)},Image:class{constructor(){this.width=100;this.height=100;}set src(v){queueMicrotask(()=>this.onload());}},ResizeObserver:class{observe(){}},structuredClone,Blob,URL:{createObjectURL:()=> 'blob:fixture',revokeObjectURL(){}},setTimeout,clearTimeout,console,JSON,Math,Promise};
vm.createContext(context);vm.runInContext(fs.readFileSync(path.join(root,'static/study-reader.js'),'utf8'),context);
const run=code=>vm.runInContext(code,context);
(async()=>{
  await new Promise(r=>setImmediate(r));
  assert.equal(nodes.get('reader-workspace').hidden,false);assert.match(nodes.get('counts').textContent,/0 total/);
  run("setMode('negative');canvas.onpointerdown({button:0,pointerId:1,offsetX:tx+20*scale,offsetY:ty+20*scale});canvas.onpointerup({offsetX:tx+20*scale,offsetY:ty+20*scale});");
  run("setMode('weak');canvas.onpointerdown({button:0,pointerId:1,offsetX:tx+40*scale,offsetY:ty+40*scale});canvas.onpointerup({offsetX:tx+40*scale,offsetY:ty+40*scale});");
  assert.match(nodes.get('counts').textContent,/2 total · 1 negative · 1 positive · 50.00%/);
  run("setMode('pan');canvas.onpointerdown({button:0,pointerId:1,offsetX:100,offsetY:100});canvas.onpointerup({offsetX:100,offsetY:100});");
  assert.equal(run('annotation().points.length'),2);
  run("setMode('strong');canvas.onpointerdown({button:0,pointerId:1,offsetX:100,offsetY:100});canvas.onpointermove({offsetX:130,offsetY:140});canvas.onpointerup({offsetX:130,offsetY:140});");
  assert.equal(run('annotation().points.length'),2,'Dragging in marking mode must pan, not draw cells');
  await assert.rejects(run('save(true)'),/Mark all/);
  nodes.get('all-counted').checked=true;await run('save(true)');assert.equal(run('annotation().locked'),true);assert.equal(run('mode'),'pan');assert.equal(nodes.get('lock-reading').disabled,true);
  const before=run('JSON.stringify(annotation().points)');run("setMode('negative');canvas.onpointerdown({button:0,pointerId:1,offsetX:tx+60*scale,offsetY:ty+60*scale});canvas.onpointerup({offsetX:tx+60*scale,offsetY:ty+60*scale});");assert.equal(run('JSON.stringify(annotation().points)'),before,'Locked points cannot change');
  await run('go(1)');assert.equal(nodes.get('her2-form').hidden,false);assert.equal(nodes.get('nuclear-form').hidden,true);
  await assert.rejects(run('save(true)'),/HER2 category/);
  nodes.get('her2-category').value='2+';nodes.get('membrane-pattern').value='Weak complete membranes in more than 10%';await run('save(true)');assert.equal(run('annotation().her2_category'),'2+');
  assert.equal(run('Object.keys(packet.annotations).length'),2);assert(saved.size>0);
  events.keydown({target:{tagName:'DIV'},key:'Escape'});assert.equal(run('mode'),'pan');
  let exported;
  context.URL.createObjectURL=blob=>{exported=blob;return 'blob:fixture';};
  context.setTimeout=fn=>fn();
  nodes.get('export-answers').click();
  const answers=JSON.parse(await exported.text()).annotations;
  assert.equal(answers.f1.locked,true);assert.equal(answers.f1.points.length,2);
  assert.equal(answers.f2.her2_category,'2+');

  // Hold a real save at response.json() while the reader continues annotating.
  const submissions=[];let respond;
  context.fetch=async(url,request)=>{
    if(request.method==='GET')return {ok:true,blob:async()=>new Blob()};
    const body=JSON.parse(request.body);submissions.push({url,body});
    return {ok:true,json:()=>new Promise(resolve=>{respond=()=>resolve({...body,revision:body.revision+1});})};
  };
  const posted=()=>new Promise(resolve=>setImmediate(resolve));
  const mark=x=>run("setMode('weak');canvas.onpointerdown({button:0,pointerId:1,offsetX:tx+"+x+"*scale,offsetY:ty+20*scale});canvas.onpointerup({offsetX:tx+"+x+"*scale,offsetY:ty+20*scale});");
  await run("index=0;dirty=false;initialize({...packet,offline:false,annotations:{}})");
  mark(10);
  const pending=run("save()");await posted();
  assert.equal(submissions[0].body.points.length,1);
  assert.equal(nodes.get('save-draft').disabled,true);assert.equal(nodes.get('lock-reading').disabled,true);
  await run('go(1)');await run('save()');
  assert.equal(submissions.length,1);assert.equal(run('field().id'),'f1');
  mark(30);nodes.get('reader-note').value='Newer note';nodes.get('reader-note').listeners.input();
  respond();await pending;
  assert.equal(run('annotation().points.length'),2,'A late draft response must preserve newer marks');
  assert.equal(run('annotation().note'),'Newer note');
  assert.equal(run('annotation().revision'),1);assert.equal(run('dirty'),true);
  assert.equal(JSON.parse(saved.get(run('storageKey()'))).f1.points.length,2);
  const navigating=run("go(1)");await posted();
  assert.equal(submissions[1].body.revision,1);assert.equal(submissions[1].body.points.length,2);
  mark(50);respond();await navigating;
  assert.equal(run('field().id'),'f1','Keep the current field open while newer changes are unsaved');
  assert.equal(run('dirty'),true);assert.equal(run('annotation().revision'),2);
  nodes.get('all-counted').checked=true;
  const final=run('save(true)');await posted();
  assert.equal(submissions[2].body.points.length,3);assert.equal(submissions[2].body.revision,2);
  assert.equal(nodes.get('reader-note').disabled,true);
  mark(70);assert.equal(run('annotation().points.length'),3);
  nodes.get('undo').click();assert.equal(run('annotation().points.length'),3);
  assert.equal(run('annotation().points[2].x'),50);
  respond();await final;
  assert.equal(run('annotation().locked'),true);assert.equal(run('dirty'),false);
  assert.equal(run('annotation().points.length'),3);
  await run('go(1)');assert.equal(run('field().id'),'f2');
  context.fetch=async()=>{throw Error('Network failed');};
  nodes.get('her2-category').value='2+';nodes.get('membrane-pattern').value='Field note';
  await assert.rejects(run('save(true)'),/Network failed/);
  assert.equal(run('dirty'),true);assert.equal(run('annotation().locked'),false);
  assert.equal(nodes.get('reader-note').disabled,false);assert.equal(nodes.get('save-draft').disabled,false);
  assert.equal(run('annotation().membrane_pattern'),'Field note');
  console.log('Study UI contracts passed: independent point entry, offline backup, delayed online saves, locked readings and navigation.');
})().catch(e=>{console.error(e);process.exitCode=1;});
