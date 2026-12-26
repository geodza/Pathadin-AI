// Offline regressions for shared viewer state and long-running slide requests.
'use strict';
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const read=f=>fs.readFileSync(path.join(__dirname,'..','static',f),'utf8');
const app=read('app.js'),queue=read('queue.js'),workspace=read('workspace.js');
function section(code,start,end){
  const first=code.indexOf(start),last=code.indexOf(end,first+1);
  assert(first>=0&&last>first,start);
  return code.slice(first,last);
}
class Element{
  constructor(text){this.children=[];this.style={};this.textContent=text;this.value='';this.classList={add(){},remove(){}};}
  append(...items){this.children.push(...items);for(const item of items)item.parent=this;}
  replaceWith(item){const i=this.parent.children.indexOf(this);this.parent.children[i]=item;item.parent=this.parent;}
  replaceChildren(...items){this.children=[];this.append(...items);}
  remove(){this.parent.children.splice(this.parent.children.indexOf(this),1);}
  get lastElementChild(){return this.children.at(-1);}
  addEventListener(name,fn){this[name]=fn;}
  getContext(){return {scale(){},strokeRect(){},fillRect(){}};}
}
const nodes=new Map();
const $=id=>{if(!nodes.has(id))nodes.set(id,new Element());return nodes.get(id);};
const requests=[],timers=[],renders=[],overlays=[],previews=[],activities=new Map();
const viewer={world:{getItemCount:()=>1,getItemAt:()=>({imageToViewportRectangle:(...v)=>v})},
  clearOverlays(){overlays.length=0;},addOverlay(o){overlays.push(o);}};
const s=vm.createContext({
  $,Element,viewer,gridLayer:null,maskCanvas:null,currentGeo:null,previewRequest:0,geoRequest:0,
  slide:{id:'s'},job:null,pollTimer:null,pollRequest:0,activities,regionRequest:0,regionEdit:0,regionSaving:false,
  regionData:{revision:1,regions:[{name:'first'}]},regionDirty:true,workflowMode:'he',
  el:(_,text)=>new Element(text),document:{createElement:()=>new Element()},
  api:url=>new Promise(resolve=>requests.push({url,resolve})),renderJob(){renders.push(s.job);},
  refreshConfig:async()=>{},notice:msg=>{throw Error(msg);},
  setTimeout:(fn,delay)=>timers.push(delay),clearTimeout(){},
  setActivity(key,msg){if(msg)activities.set(key,msg);else activities.delete(key);},
  showBatchPreview:batch=>previews.push(batch),fieldSettings:()=>({}),
  displayMeasurements(){},drawRegions(){}
});
vm.runInContext([
  section(app,'function action(','function el('),
  section(app,'function requiredAttemptCap(',"action('analyze'"),
  section(app,'async function poll()','function resetReport()'),
  section(app,'function drawOverlays(','function renderCards()'),
  section(app,'async function previewFields(',"action('previewarchitecture'"),
  section(queue,'let folderQueue=',"action('queuebrowse'"),
  section(workspace,'async function saveRegions()', "action('regionsave'")
].join('\n'),s);
const take=url=>{
  const req=requests.shift();assert.equal(req?.url,url);return req.resolve;
};
(async()=>{
  const repeat={estimated_calls_per_model:16,models:[{key:'openai:chosen',request_attempts:16},{key:'openai:other',request_attempts:70}]};
  const selected=[{provider:'openai',model:'chosen'}];
  assert.equal(s.requiredAttemptCap(repeat,selected,false,''),32);
  assert.equal(s.requiredAttemptCap(repeat,selected,true,''),16);
  assert.equal(s.requiredAttemptCap(repeat,selected,false,'new context'),16);
  const manifest={fingerprint:'abc',slide:{dimensions:[1000,200000]},tiles:[{rect:[0,0,50,50]}]};
  s.job={id:'a',manifest,status:'running'};
  let response=s.poll();
  take('/api/runs/a?known_manifest=abc')({id:'a',status:'running',unchanged_manifest:'abc'});
  await response;
  assert.equal(s.job.manifest,manifest,'Unchanged runs reuse the local manifest');
  assert(!('unchanged_manifest' in s.job));
  assert.deepEqual(timers,[1200]);
  const earlier=s.poll(),resolveOld=take('/api/runs/a?known_manifest=abc');
  s.job={id:'b'};
  response=s.poll();take('/api/runs/b')({id:'b',manifest:{fingerprint:'new'},status:'complete'});
  await response;
  resolveOld({id:'a',status:'complete',unchanged_manifest:'abc'});
  await earlier;
  assert.equal(s.job.id,'b');assert.equal(s.job.manifest.fingerprint,'new');assert.equal(renders.length,2);
  response=s.poll();
  take('/api/runs/b?known_manifest=new')({id:'b',manifest,status:'complete'});
  await response;
  assert.equal(s.job.manifest,manifest,'A replaced full manifest takes precedence');
  response=s.poll();
  take('/api/runs/b?known_manifest=abc')({id:'b',unchanged_manifest:'other'});
  await new Promise(resolve=>setImmediate(resolve));
  take('/api/runs/b')({id:'b',manifest,status:'complete'});await response;
  assert.equal(s.job.manifest,manifest);

  $('showgrid').checked=true;s.drawOverlays();
  const first=overlays[0].element;
  assert.equal(first.width,10);assert.equal(first.height,2048);
  s.drawOverlays();assert.equal(overlays[0].element,first,'Unchanged grids reuse their canvas');
  $('showrejected').checked=true;manifest.rejected_rects=[];
  s.drawOverlays();assert.notEqual(overlays[0].element,first);

  $('overlaymodel').value='0';
  const geo=s.loadGeo(),respondGeo=take('/api/runs/b/geojson/0');
  $('overlaymodel').value='';await s.loadGeo();respondGeo({features:[]});await geo;
  assert.equal(s.currentGeo,null,'A late model overlay must stay hidden');
  const batch=s.previewFields(0,true);
  s.viewer={};take('/api/runs/b/batch/0')({batch_index:0});await batch;
  assert.equal(previews.length,0,'Late fields must never appear on a new slide');
  s.viewer=viewer;
  const save=s.saveRegions();
  s.regionEdit++;s.regionData.regions[0].name='edited';
  take('/api/slides/s/regions')({revision:2,regions:[{name:'first'}]});
  await assert.rejects(save,/New edits remain unsaved/);
  assert.equal(s.regionData.revision,2);assert.equal(s.regionData.regions[0].name,'edited');assert(s.regionDirty);

  let clicks=0,release;
  s.action('submit',async()=>{clicks++;await new Promise(r=>release=r);});
  const one=$('submit').click();await $('submit').click();
  assert.equal(clicks,1);release();await one;assert(!activities.has('submit'));
  s.q={id:'q',entries:[{id:'one',path:'a'},{id:'two',path:'b'}],status:'running',models:[],fields:{}};
  vm.runInContext('folderQueue=q;renderQueue()',s);
  const oldRows=[...$('queuerows').children];
  s.q.entries[1].status='complete';s.renderQueue();
  assert.equal($('queuerows').children[0],oldRows[0]);assert.notEqual($('queuerows').children[1],oldRows[1]);
  vm.runInContext('folderQueue=null;renderQueue()',s);assert.equal($('queuerows').children.length,0);
  assert.equal(requests.length,0);
  console.log('Viewer state, conditional polling, stale requests, duplicate actions, queue and overlay reuse passed.');
})().catch(err=>{console.error(err);process.exitCode=1;});
