// Physical areas and per-slide preferences, without a browser or patient data.
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert/strict');
const code=fs.readFileSync(path.join(__dirname,'../static/region-presets.js'),'utf8');
const nodes=new Map(),saved=new Map(),actions={};
for(const id of ['regionpreset','regiondiameter','regiondiameterwrap','regionpresetcancel','regionpresetplace','regionpresethint','regionname','regionkind','regionpanel','ihcworkflow','ihcscoring'])nodes.set(id,{value:id==='regionpreset'?'square1':'',hidden:false,disabled:false});
let placed=null;
const context={console,Math,Number,Array,JSON,Error,String,
  workflowMode:'ihc',ihcBusy:false,ihcRun:null,requireIhcSavedMask(){},setIhcView(){},updateIhcMode(){},async updateIhcProtocol(){},
  slide:{id:'A',mpp:[.25,.25],dimensions:[40000,60000]},regionMode:'pan',regionDraft:[],
  $:id=>nodes.get(id),localStorage:{getItem:key=>saved.get(key)||null,setItem:(k,v)=>saved.set(k,v)},
  document:{addEventListener(){}},action:(id,fn)=>actions[id]=fn,notice(){},drawRegions(){},setMaskMode(){},
  viewer:{world:{getItemCount:()=>1},setMouseNavEnabled(){}},
  finishRegion:async points=>{placed=points;context.regionMode='pan';context.regionDraft=[];}
};
vm.createContext(context);vm.runInContext(code,context);
const run=text=>vm.runInContext(text,context);
const area=(points,mpp)=>Math.abs(points.reduce((sum,p,i)=>{const q=points[(i+1)%points.length];return sum+p[0]*q[1]-q[0]*p[1];},0))/2*mpp[0]*mpp[1]/1e6;
const spec=(kind,mpp=[.25,.25])=>{context.info={mpp};context.kind=kind;return run('regionPresetSpec(info,kind,{circle20:1.10,circle40:.55})');};
const points=(s,center=[10000,10000])=>{context.spec=s;context.center=center;return run('regionPresetPoints(spec,center,[40000,60000])');};
for(const mpp of [[.25,.25],[.5,.5],[.25,.5]]){
  const square=spec('square1',mpp);assert.equal(square.width,1000/mpp[0]);assert.equal(square.height,1000/mpp[1]);assert(Math.abs(area(points(square),mpp)-1)<1e-9);
  const circle=spec('circle1',mpp);assert.equal(points(circle).length,64);assert(Math.abs(area(points(circle),mpp)-1)<1e-9);
}
const circle=spec('circle20',[.25,.5]);assert.equal(circle.width,4400);assert.equal(circle.height,2200);
for(const p of points(circle))assert(Math.abs(Math.hypot((p[0]-10000)*.25,(p[1]-10000)*.5)-550)<1e-8);
assert.equal(spec('circle40').diameterMm,.55);
assert.throws(()=>spec('square1',[null,null]),/calibration/);
assert.throws(()=>spec('square1',[.25,0]),/calibration/);
assert.throws(()=>points(spec('square1'),[10,10]),/full preset must fit/);
nodes.get('regionpreset').value='circle40';nodes.get('regionpreset').onchange();
nodes.get('regiondiameter').value='.8';nodes.get('regiondiameter').onchange();
context.slide={id:'B',mpp:[.5,.5],dimensions:[40000,60000]};run('loadRegionPresetPreferences()');
nodes.get('regionpreset').value='circle40';nodes.get('regionpreset').onchange();assert.equal(Number(nodes.get('regiondiameter').value),.55);
context.slide={id:'A',mpp:[.25,.25],dimensions:[40000,60000]};run('loadRegionPresetPreferences()');assert.equal(Number(nodes.get('regiondiameter').value),.8);
(async()=>{
  const html=fs.readFileSync(path.join(__dirname,'../static/index.html'),'utf8');
  assert.match(html, /class="region-presets ihc-only"/);
  context.workflowMode='he';run('updateRegionPresetControls()');
  assert.equal(nodes.get('regionpresetplace').disabled,true);
  assert.throws(()=>actions.regionpresetplace(), /IHC tab only/);
  context.workflowMode='ihc';run('updateRegionPresetControls()');
  nodes.get('regionpreset').value='square1';nodes.get('regionpreset').onchange();actions.regionpresetplace();
  assert.equal(context.regionMode,'preset');run('previewRegionPreset([10000,10000])');assert.equal(context.regionDraft.length,5);
  await run('placeRegionPreset([10000,10000])');assert.equal(placed.length,4);assert(Math.abs(area(placed,[.25,.25])-1)<1e-9);
  actions.regionpresetplace();actions.regionpresetcancel();assert.equal(context.regionMode,'pan');assert.equal(context.regionDraft.length,0);
  nodes.get('ihcworkflow').value='automatic';nodes.get('ihcscoring').value='generic';
  actions.regionpresetplace();actions.regionpresetcancel();assert.equal(nodes.get('ihcworkflow').value,'automatic','Cancelling a preset must not change the counting plan');
  actions.regionpresetplace();await run('placeRegionPreset([10000,10000])');
  assert.equal(nodes.get('ihcworkflow').value,'manual','A chosen area must count that area rather than select another automatic hotspot');
  context.slide={id:'uncalibrated',mpp:[null,null]};run('loadRegionPresetPreferences()');assert.equal(nodes.get('regionpresetplace').disabled,true);
  console.log('Region presets passed: 1 mm² polygons, anisotropic calibration, 20×/40× diameters, boundary rejection, per-slide preferences, placement and cancellation.');
})().catch(e=>{console.error(e);process.exitCode=1;});
