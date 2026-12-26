// Exercise actual viewer/mask functions without opening patient files or a browser.
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert/strict');
const root=path.resolve(__dirname,'..'),app=fs.readFileSync(path.join(root,'static/app.js'),'utf8'),regions=fs.readFileSync(path.join(root,'static/workspace.js'),'utf8');
const nodes=new Map(),overlays=[];
function element(tag){return {tag,style:{},attributes:{},children:[],setAttribute(k,v){this.attributes[k]=v;},append(n){this.children.push(n);},getContext(){return {drawImage(){}}}};}
nodes.set('regionlist',{value:'r'});
const item={imageToViewportRectangle:(...a)=>a,imageToViewportCoordinates:(x,y)=>({x,y})};
const context={console,Error,Math,Boolean,Number,Promise,
  maskRequest:0,slide:{id:'s',dimensions:[100000,200000]},maskLoading:false,tissueMask:null,maskCanvas:null,maskDirty:false,maskUndo:null,
  regionOverlay:null,regionHandles:[],regionMode:'pan',regionDraft:[],regionColors:{tumour:'#dc4761'},
  regionData:{regions:[{id:'r',kind:'tumour',points:[[10,10],[20,10],[20,20],[10,20]]}]},
  $:id=>nodes.get(id),document:{createElement:element,createElementNS:(ns,tag)=>element(tag)},
  viewer:{world:{getItemCount:()=>1,getItemAt:()=>item},removeOverlay(el){const i=overlays.findIndex(o=>o.element===el);if(i>=0)overlays.splice(i,1);},addOverlay(o){overlays.push(o);}},
  OpenSeadragon:{Placement:{CENTER:'center'}},updateMaskControls(){},setMaskMode(){},drawOverlays(){},
  fetch:async()=>({status:404}),Image:function(){this.decode=async()=>{};},apiCalls:[],
};
context.selectedRegion=()=>context.regionData.regions[0];
context.api=async url=>{context.apiCalls.push(url);return {revision:'r1',mask_dimensions:[32,32]};};
vm.createContext(context);
vm.runInContext(regions.slice(regions.indexOf('function drawRegions()'),regions.indexOf('async function finishRegion')),context);
vm.runInContext('drawRegions()',context);assert.equal(context.regionHandles.length,0);
vm.runInContext("regionMode='edit';drawRegions()",context);assert.equal(context.regionHandles.length,4);
for(const h of context.regionHandles){assert(h.style.cssText.includes('width:8px;height:8px'));assert.equal(h.tag,'div');}
assert(context.regionHandles.every(h=>overlays.some(o=>o.element===h&&o.placement==='center'&&!Array.isArray(o.location))));
vm.runInContext("regionMode='pan';drawRegions()",context);assert.equal(context.regionHandles.length,0);assert.equal(overlays.length,1);
vm.runInContext(app.slice(app.indexOf('async function loadTissueMask'),app.indexOf('function setMaskMode')),context);
(async()=>{
  await vm.runInContext("loadTissueMask('s')",context);assert.equal(context.apiCalls.length,0);assert.equal(context.maskLoading,false);assert.equal(context.tissueMask,null);
  await vm.runInContext("loadTissueMask('s',null,true)",context);assert.deepEqual(context.apiCalls,['/api/slides/s/mask/generate']);assert(context.maskCanvas);
  console.log('Ergonomics checks passed: fixed-size edit-only handles; no automatic tissue generation on open; explicit detection works.');
})().catch(e=>{console.error(e);process.exitCode=1;});
