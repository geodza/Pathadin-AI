// Lightweight UI contract check. No browser, provider calls or patient files.
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert/strict');
const root=path.resolve(__dirname,'..'),html=fs.readFileSync(path.join(root,'static/index.html'),'utf8');
const code=fs.readFileSync(path.join(root,'static/ihc.js'),'utf8');
const nodes=new Map();
class Element{
  constructor(tag,id){this.tag=tag;this.id=id;this.children=[];this.listeners={};this.style={};this.hidden=false;this.disabled=false;this.checked=false;this.textContent='';this._value='';this.classList={toggle(){}};}
  get options(){return this.children;}
  get value(){return this._value;}
  set value(v){const value=String(v);this._value=this.tag==='select'&&!this.options.some(o=>o.value===value)?'':value;}
  append(...items){this.children.push(...items);}
  replaceChildren(...items){this.children=items;if(this.tag==='select')this.value=items[0]?.value||'';}
  addEventListener(type,fn){this.listeners[type]=fn;}
  setAttribute(key,value){this[key]=String(value);}
  removeAttribute(key){delete this[key];}
  focus(){this.focused=true;}
  scrollIntoView(){this.scrolled=true;}
}
for(const match of html.matchAll(/<([a-z][a-z0-9]*)\b([^>]*\bid="([^"]+)"[^>]*)>/g)){
  const [,tag,attrs,id]=match;assert(!nodes.has(id),`Duplicate ID ${id}`);
  const e=new Element(tag,id);e.value=/\bvalue="([^"]*)"/.exec(attrs)?.[1]||'';e.checked=/\bchecked\b/.test(attrs);nodes.set(id,e);
  if(tag==='select'){
    const tail=html.slice(match.index+match[0].length).split('</select>')[0];
    const options=[...tail.matchAll(/<option([^>]*)>([^<]*)/g)];
    for(const [,a,t]of options){const o=new Element('option','');o.textContent=t;o.value=/value="([^"]*)"/.exec(a)?.[1]??t;e.children.push(o);}
    const selected=options.findIndex(x=>/\bselected\b/.test(x[1]));e.value=e.options[Math.max(selected,0)]?.value||'';
  }
}
for(const [,id] of code.matchAll(/\$\('([^']+)'\)/g))assert(nodes.has(id),`Missing IHC control ${id}`);
let apiCalls=[],previewBodies=[],delayNextPanel=null;
const context={console,Promise,Map,Set,Error,Number,Boolean,String,Array,Math,clearTimeout,setTimeout,
  $:id=>{assert(nodes.has(id),`Unknown ID ${id}`);return nodes.get(id);},
  el:(tag,text)=>{const e=new Element(tag,'');e.textContent=text;return e;},
  Option:function(text,value){const e=new Element('option','');e.textContent=text;e.value=value;return e;},
  localStorage:{getItem:()=>null,setItem(){}},slide:null,regionDirty:false,maskDirty:false,
  notice:message=>{throw Error(message);},action:(id,fn)=>{nodes.get(id).handler=fn;},
  setActivity(){},drawOverlays(){},fly(){},Image:function(){},document:{createElement:tag=>new Element(tag,'')},
  api:async(url,body)=>{
    apiCalls.push(url);
    if(url==='/api/ihc/markers'){
      const seen=new Set(),names=body.markers.split(/[,;，\n]/).map(s=>s.trim()).filter(s=>s&&!seen.has(s.toLowerCase())&&seen.add(s.toLowerCase()));
      if(delayNextPanel){const pending=delayNextPanel;delayNextPanel=null;await pending;}
      return {markers:names.map(name=>({name,suggested_profile:name.toUpperCase()==='HER2'?'membrane':['ER','PR'].includes(name.toUpperCase())?'nuclear':null,suggested_scoring:name.toUpperCase()==='HER2'?'her2_breast':'generic'}))};
    }
    if(url==='/api/ihc/presets')return {};
    if(url==='/api/ihc/runs')return [];
    if(url==='/api/ihc/protocol')return {rule:'generic',label:'All cells in the selected area',source:null,note:'Organ is optional context'};
    if(url==='/api/ihc/preview'){previewBodies.push(body);throw Error('PREVIEW_CAPTURED');}
    if(/\/api\/ihc\/runs\/[^/]+\/areas\?/.test(url))return {total:1,offset:0,items:[{index:0,negative:12,positive:4,counted:16}]};
    if(/^\/api\/slides\/[^/]+\/regions$/.test(url))return {regions:[]};
    throw Error('Unexpected API call: '+url);
  }
};
vm.createContext(context);vm.runInContext(code,context);
(async()=>{
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(nodes.get('ihcmarker').value,'');
  assert.equal(nodes.get('ihcquickmarker').value,'');
  assert.equal(nodes.get('ihcmarkers').value,'');
  assert.equal(nodes.get('ihcscoring').value,'generic');
  assert.equal(nodes.get('ihcstart').disabled,true);
  const s=vm.runInContext('ihcSettings()',context);assert.equal(s.resolution,'native');assert.equal(s.field_size,1000);
  nodes.get('ihcmarkers').value='ER, PR, HER2';await vm.runInContext("ihcApplyPanel('')",context);
  assert.equal(nodes.get('ihcmarkers').value,'ER, PR, HER2');
  assert.equal(nodes.get('ihcquickmarker').value,'','Loading an existing panel must not assign a marker');
  nodes.get('ihcmarker').value='HER2';vm.runInContext('ihcProfileForMarker()',context);
  assert.equal(nodes.get('ihcprofile').value,'membrane');assert.equal(nodes.get('ihcringsettings').hidden,false);
  assert.equal(nodes.get('ihcscoring').value,'her2_breast');assert.equal(nodes.get('ihcbreastconfirm').checked,false);
  nodes.get('ihcmarkers').value='ER, CD3';await vm.runInContext('ihcApplyPanel()',context);
  nodes.get('ihcmarker').value='CD3';vm.runInContext('ihcProfileForMarker()',context);
  assert.equal(nodes.get('ihccustomwrap').hidden,false);assert.equal(nodes.get('ihccustom').checked,false);
  assert.equal(nodes.get('ihcscoring').value,'generic');
  nodes.get('ihcprofile').value='cytoplasmic';
  assert.equal(vm.runInContext('ihcSettings().profile',context),'cytoplasmic');
  vm.runInContext("slide={mpp:[.5,.5]};ihcPresets={cd3:{marker:'CD3',morphology_units:'physical',settings:{...ihcSettings(),profile:'membrane'}}};ihcProfileForMarker()",context);
  assert.equal(nodes.get('ihcprofile').value,'membrane');assert.equal(nodes.get('ihccustom').checked,true);
  vm.runInContext("ihcRun={status:'previewed',settings:{profile:'nuclear'}};ihcDirty=false;ihcControls()",context);
  assert.equal(nodes.get('ihcstart').disabled,false);
  vm.runInContext('ihcSettingsChanged()',context);assert.equal(nodes.get('ihcstart').disabled,true);
  vm.runInContext('ihcCell={id:1};ihcControls()',context);assert.equal(nodes.get('ihcsavemask').disabled,false);
  vm.runInContext("ihcRun.status='running';ihcControls()",context);
  assert.equal(nodes.get('ihcsize').disabled,true);assert.equal(nodes.get('ihccancel').disabled,false);
  assert.equal(nodes.get('ihcsavemask').disabled,true);
  vm.runInContext("ihcDrafts=[{mode:'paint',points:[[1,1]],radius_px:4}]",context);
  await assert.rejects(nodes.get('ihcstart').handler,/Save or discard/);
  await assert.rejects(nodes.get('ihcpreview').handler,/Save or discard/);
  assert(apiCalls.every(x=>x.startsWith('/api/ihc/')));
  Object.assign(context,{viewer:null,job:null,currentGeo:null,pollTimer:null,contextPoll:null,regionDraft:[],regionData:{regions:[]},tissueMask:null,maskCanvas:null,maskLoading:false,
    requestAnimationFrame:fn=>fn(),updateMaskControls(){},activateSlide(info){context.slide=info;},poll:async()=>{}});
  context.document.body={dataset:{},classList:{toggle(){}}};
  context.regionMode='pan';context.setMaskMode=mode=>{context.maskMode=mode;};context.drawRegions=()=>{};
  const workspace=fs.readFileSync(path.join(root,'static/workspace.js'),'utf8');
  vm.runInContext(workspace.slice(workspace.indexOf('function restoreSlideNavigation()'),workspace.indexOf('function requireRegionDrawingAllowed()')),context);
  vm.runInContext("ihcDrafts=[];ihcRun=null;ihcField=null;ihcDirty=false;slide={id:'he-slide',mpp:[.5,.5]};job={id:'he-run'}",context);
  nodes.get('path').value='he.svs';nodes.get('organ').value='Uterus';
  const app=fs.readFileSync(path.join(root,'static/app.js'),'utf8');
  vm.runInContext(app.slice(app.indexOf('const slidePaths='),app.indexOf('function showISyntaxStatus(')),context);
  vm.runInContext("setSlideInputs('he.svs',[0.25,0.3])",context);
  vm.runInContext(fs.readFileSync(path.join(root,'static/workflow.js'),'utf8'),context);
  await vm.runInContext("setWorkflow('ihc')",context);
  assert.equal(context.document.body.dataset.workflow,'ihc');assert.equal(context.slide,null);
  assert.equal(nodes.get('mppx').value,'');assert.equal(nodes.get('mppy').value,'');
  context.slide={id:'ihc-slide',mpp:[.5,.5]};nodes.get('path').value='ihc.svs';nodes.get('organ').value='Breast';
  vm.runInContext("setSlideInputs('ihc.svs',[0.5,0.6])",context);
  await vm.runInContext("setWorkflow('he')",context);
  assert.equal(nodes.get('mppx').value,'0.25');assert.equal(nodes.get('mppy').value,'0.3');
  assert.equal(context.slide.id,'he-slide');assert.equal(context.job.id,'he-run');assert.equal(nodes.get('organ').value,'Uterus');
  await vm.runInContext("setWorkflow('ihc')",context);
  assert.equal(nodes.get('mppx').value,'0.5');assert.equal(nodes.get('mppy').value,'0.6');
  assert.equal(context.slide.id,'ihc-slide');assert.equal(nodes.get('organ').value,'Breast');assert.equal(nodes.get('path').value,'ihc.svs');
  // A real HTML select becomes empty when assigned an absent option. The API
  // deduplicates names without regard to case, so typing "er" beside "ER"
  // must not silently clear the submitted marker.
  nodes.get('ihcmarkers').value='ER, PR, HER2';await vm.runInContext('ihcApplyPanel()',context);
  nodes.get('ihcquickmarker').value='er';await vm.runInContext('syncIhcMarker()',context);
  assert(nodes.get('ihcmarker').value,'A typed lower-case marker must remain selected');
  assert.equal(nodes.get('ihcquickmarker').value,nodes.get('ihcmarker').value);
  // Exercise the actual Preview handler, including requests made before the
  // input loses focus, custom names, and the hidden library selector.
  nodes.get('ihcworkflow').value='automatic';nodes.get('ihcscope').value='whole';
  nodes.get('organ').value='';
  context.regionMode='draw';context.regionDraft=[];
  nodes.get('ihcquickmarker').value='ER';await assert.rejects(nodes.get('ihcpreview').handler,/PREVIEW_CAPTURED/);
  assert.equal(previewBodies.at(-1).settings.organ,'');assert.equal(context.regionMode,'pan');
  context.regionDraft=[[10,20],[20,20]];const beforeDraft=previewBodies.length;
  await assert.rejects(nodes.get('ihcpreview').handler,/Finish your polygon/);assert.equal(previewBodies.length,beforeDraft);
  context.regionDraft=[];
  for(const typed of ['er',' pr ','her2','Ki-67','CD8','Маркёр α']){
    nodes.get('ihcquickmarker').value=typed;
    await assert.rejects(nodes.get('ihcpreview').handler,/PREVIEW_CAPTURED/);
    const body=previewBodies.at(-1);
    assert.equal(body.marker,typed.trim());
    assert.equal(body.marker,nodes.get('ihcmarker').value);
    assert.equal(body.marker,nodes.get('ihcquickmarker').value);
    assert(body.markers.split(', ').includes(body.marker));
    assert.equal(nodes.get('ihcquickmarker').disabled,false);
  }
  nodes.get('ihcmarkers').value='CD3, CD20';await vm.runInContext('ihcApplyPanel()',context);
  assert.equal(nodes.get('ihcquickmarker').value,'CD3');
  assert.equal(nodes.get('ihcmarker').value,'CD3');
  // An unnamed slide still uses the selected measurement compartment, even
  // after a marker-specific rule had been active in the previous preview.
  for(const [typed,profile] of [['','membrane'],['   ','cytoplasmic']]){
    nodes.get('ihcscoring').value='her2_breast';nodes.get('ihcbreastconfirm').checked=true;
    nodes.get('ihcprofile').value=profile;nodes.get('organ').value='Breast';
    nodes.get('ihcquickmarker').value=typed;nodes.get('ihcquickmarker').listeners.input();
    assert.equal(nodes.get('ihcbreastwrap').hidden,true);
    await assert.rejects(nodes.get('ihcpreview').handler,/PREVIEW_CAPTURED/);
    const body=previewBodies.at(-1);
    assert.equal(body.marker,'');assert.equal(body.markers,'');
    assert.equal(body.settings.scoring,'generic');assert.equal(body.settings.profile,profile);
    assert.equal(body.settings.protocol_context_confirmed,false);assert.equal(body.custom_profile_confirmed,true);
    assert.equal(nodes.get('ihcquickmarker').value,'');assert.equal(nodes.get('ihcmarker').value,'');
    assert.equal(nodes.get('ihcmarkers').value,'CD3, CD20','Keep named markers separate from unnamed previews');
  }
  for(const typed of ['ER, PR', 'ER，PR', 'ER\nPR']){
    nodes.get('ihcquickmarker').value=typed;const before=apiCalls.length;
    await assert.rejects(nodes.get('ihcpreview').handler,/Enter (the|one) marker/);
    assert.equal(apiCalls.length,before,'Invalid names must never reach the API');
    assert.equal(nodes.get('ihcmarkererror').hidden,false);
    assert.equal(nodes.get('ihcquickmarker').focused,true);
  }
  // An earlier, slower library response must not replace a newer choice.
  let releasePanel;delayNextPanel=new Promise(resolve=>{releasePanel=resolve;});
  nodes.get('ihcquickmarker').value='cd3';const slow=vm.runInContext('syncIhcMarker()',context);
  nodes.get('ihcquickmarker').value='Ki-67';await vm.runInContext('syncIhcMarker()',context);
  releasePanel();assert.equal(await slow,null);
  assert.equal(nodes.get('ihcquickmarker').value,'Ki-67');assert.equal(nodes.get('ihcmarker').value,'Ki-67');
  assert.equal(nodes.get('ihcmarkererror').hidden,true);
  nodes.get('ihcquickmarker').value='CD68';
  await vm.runInContext("setWorkflow('he')",context);await vm.runInContext("setWorkflow('ihc')",context);
  assert.equal(nodes.get('ihcquickmarker').value,'CD68','Tab switching must preserve a name typed before library synchronization');
  await assert.rejects(nodes.get('ihcpreview').handler,/PREVIEW_CAPTURED/);assert.equal(previewBodies.at(-1).marker,'CD68');
  nodes.get('ihcworkflow').value='manual';nodes.get('ihcscope').value='region';nodes.get('ihcquickmarker').value='p53';
  await assert.rejects(nodes.get('ihcpreview').handler,/PREVIEW_CAPTURED/);
  assert.equal(previewBodies.at(-1).marker,'p53');assert.equal(previewBodies.at(-1).settings.workflow_mode,'manual');
  vm.runInContext(app.slice(app.indexOf('function apiErrorMessage('),app.indexOf('async function api(')),context);
  const message=vm.runInContext("apiErrorMessage([{type:'string_too_short',loc:['body','marker'],msg:'String should have at least 1 character',input:'',ctx:{min_length:1}}])",context);
  assert.match(message,/Enter the marker on this slide/);assert(!message.includes('string_too_short'));
  assert.equal(vm.runInContext("apiErrorMessage([{loc:['body','settings','field_size'],msg:'Must be positive',input:'private input'}])",context),'field size: Must be positive');
  nodes.get('ihclayer').value='negative';vm.runInContext('ihcLayerHint()',context);
  assert.match(nodes.get('ihclayerhint').textContent,/Only counted negative nuclei/);
  nodes.get('ihclayer').value='stain';vm.runInContext('ihcLayerHint()',context);
  assert.match(nodes.get('ihclayerhint').textContent,/negative nuclei are hidden/);
  vm.runInContext("ihcRun={id:'test-run',status:'previewed',marker:'ER',settings:{...ihcSettings(),profile:'nuclear'},completed:[0],plan:{preview_index:0,fields:[{index:0}],geometry:{core_size:[384,256],effective_mpp:[.5,.5]}},summary:{class_counts:[12,0,0,4],positive_cells:4,counted_cells:16,pooled_positive_percent:25,excluded_cells:0},denominator:'Selected nuclei',review:{}};ihcDirty=false;renderIhc()",context);
  assert(nodes.get('ihcsummary').children.some(e=>e.textContent?.startsWith('12 negative + 4 positive = 16 counted nuclei')));
  vm.runInContext("ihcRun.needs_recount=true;ihcRun.recount_note='Create a new preview to recount negative nuclei.';renderIhc()",context);
  assert.equal(nodes.get('ihcstart').disabled,true);assert.equal(nodes.get('ihcstale').hidden,false);
  // Actual Locate handler must unhide the slide before fitting the selected
  // field, while preserving the separate review panel.
  let fitted=null,svgOverlay=null;
  context.fly=rects=>{fitted=rects;};
  let navigationEnabled=false;
  context.viewer={world:{getItemCount:()=>1,getItemAt:()=>({imageToViewportRectangle:(...r)=>r})},viewport:{applyConstraints(){}},addOverlay:o=>{svgOverlay=o;},setMouseNavEnabled:enabled=>{navigationEnabled=enabled;}};
  context.document.createElementNS=(ns,tag)=>new Element(tag,'');
  vm.runInContext("slide={id:'ihc-slide',mpp:[.5,.5],dimensions:[1000,1200]};ihcRun.slide_id='ihc-slide';ihcRun.plan.fields=[{index:0,core:[100,200,100,50]}];ihcField={index:0,field:{core:[100,200,100,50]}}",context);
  vm.runInContext(fs.readFileSync(path.join(root,'static/ihc-navigation.js'),'utf8'),context);
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(nodes.get('ihcarealist').children.length,1);
  context.regionMode='draw';context.regionDraft=[[10,20],[20,20]];
  nodes.get('slideview').hidden=true;await nodes.get('ihcfly').handler();
  assert.equal(context.regionMode,'pan');assert.equal(context.regionDraft.length,0);assert.equal(navigationEnabled,true);
  assert.equal(nodes.get('slideview').hidden,false);assert.equal(nodes.get('ihcreviewpanel').hidden,false);assert(nodes.get('slideview').scrolled);
  assert.equal(JSON.stringify(fitted),JSON.stringify([[85,185,130,80]]));
  vm.runInContext('drawIhcFieldBoundaries(viewer.world.getItemAt(0))',context);
  assert.equal(svgOverlay.element.children.length,1);assert.equal(svgOverlay.element.children[0].stroke,'#d17a00');
  vm.runInContext("ihcDrafts=[{mode:'paint'}]",context);await assert.rejects(()=>vm.runInContext('inspectSavedIhcArea(0)',context),/Save or discard/);
  vm.runInContext("ihcDrafts=[];slide.id='another-slide'",context);await assert.rejects(nodes.get('ihcfly').handler,/matching IHC slide/);
  vm.runInContext("ihcRun.needs_recount=false;ihcRun.needs_full_area_preview=true;ihcRun.full_area_note='Archived limited sample. Create a new preview.';ihcControls()",context);
  assert.equal(nodes.get('ihcstart').disabled,true);assert.match(nodes.get('ihcstale').textContent,/Archived limited sample/);
  // A slow image response from another run must never repaint the active field.
  let releaseLayer;
  context.Image=function(){releaseLayer=()=>this.onload();};
  const pendingLayer=nodes.get('ihclayer').onchange();
  vm.runInContext("clearIhcField();ihcRun.id='next-run';ihcOverlay={id:'new'}",context);
  releaseLayer();await pendingLayer;
  assert.equal(vm.runInContext('ihcOverlay.id',context),'new');
  assert.equal(vm.runInContext('ihcCell',context),null);
  assert.equal(nodes.get('ihccanvaswrap').hidden,true);
  // Overlapping inspection and correction used to replace one another's selection.
  let unlock;
  context.hold=new Promise(resolve=>unlock=resolve);
  const pendingWrite=vm.runInContext('withIhcAction(()=>hold)',context);
  await assert.rejects(vm.runInContext('withIhcAction(async()=>{})',context),/Wait for/);
  unlock();await pendingWrite;assert.equal(vm.runInContext('ihcBusy',context),false);
  console.log('IHC UI contracts passed: controls, markers, independent tabs, negative counts, archived runs, persistent slide review, analyzed-area cards, Locate and unsaved-mask guards.');
})().catch(e=>{console.error(e);process.exitCode=1;});
