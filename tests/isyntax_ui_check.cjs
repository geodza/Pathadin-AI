// Exercise the shared viewer metadata without a scanner file or a live server.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const source=name=>fs.readFileSync(path.join(__dirname,'..','static',name),'utf8');
const app=source('app.js'),index=source('index.html');
assert.match(index,/Philips iSyntax \(\.isyntax\)/);
assert.match(index,/id="isyntaxstatus"/);
function element(tag){
  return {tag,children:[],textContent:'',replaceChildren(...nodes){this.children=nodes;this.textContent='';},
    append(...nodes){this.children.push(...nodes);}};
}
const status=element('div');
const context=vm.createContext({document:{createElement:element},$:id=>{
  assert.equal(id,'isyntaxstatus');return status;
}});
vm.runInContext([
  app.slice(app.indexOf('const fmtMpp'),app.indexOf('const token')),
  app.slice(app.indexOf('function el('),app.indexOf('function addModel(')),
  app.slice(app.indexOf('function showISyntaxStatus('),app.indexOf('function activateSlide('))
].join('\n'),context);
context.showISyntaxStatus({available:true,version:'1.2.3',error:null});
assert.equal(status.hidden,false);
assert.match(status.textContent,/Philips iSyntax ready.*pyisyntax 1\.2\.3/);
const error='Missing <library>';
context.showISyntaxStatus({available:false,version:null,error});
const details=status.children[0];
assert.equal(details.tag,'details');assert.match(details.children[0].textContent,/unavailable/);
assert.equal(details.children[1].textContent,error);
context.showISyntaxStatus(undefined);
assert.equal(status.hidden,true);assert.equal(status.children.length,0);

const info={vendor:'Philips iSyntax',reader:'pyisyntax',reader_version:'1.2.3',levels:9,
  dimensions:[40000,23000],mpp:[.25,.5],mpp_source:'metadata',raster:false};
const description=context.slideGeometry(info);
for(const label of ['Philips iSyntax','pyisyntax 1.2.3','9 levels','0.25 × 0.5 µm/px','metadata']){
  assert(description.includes(label),label);
}
assert(!description.includes('OpenSlide'));
assert.match(context.slideGeometry({...info,mpp_source:'manual override'}),/manual override/);
assert.match(context.slideGeometry({...info,vendor:'aperio',reader:undefined}),/aperio.*OpenSlide/);
const raster=context.slideGeometry({raster:true,levels:1,dimensions:[40,30],mpp:[null,null],pixel_only:true});
assert.match(raster,/1 level · .*Uncalibrated pixels/);
assert.doesNotMatch(raster,/OpenSlide|pyisyntax|undefined|null/);

const controls=Object.fromEntries(['path','mppx','mppy','open','browse','message'].map(id=>[id,{
  value:'',validity:{},addEventListener(key,fn){this[key]=fn;}
}]));
const active={...info,mpp_source:'manual override'};
const priorJob={id:'preserve'};
Object.assign(context,{slideRequest:0,$:id=>controls[id],slide:active,job:priorJob,regionDraft:[],maskDirty:false,regionDirty:false,
  notice(){},api:async(url,body)=>{
    if(url==='/api/browse')return {path:'next.ISYNTAX'};
    assert.equal(url,'/api/slides');assert.equal(body.path,'next.ISYNTAX');
    assert.equal(body.manual_mpp,null);throw Error('Reader unavailable.');
  }});
vm.runInContext([
  app.slice(app.indexOf('const slidePaths='),app.indexOf('function showISyntaxStatus(')),
  app.slice(app.indexOf('function requireCleanSlide('),app.indexOf("action('browse',")),
  "slidePaths.set(slide,'old.svs');restoreSlideInputs(slide);"
].join('\n'),context);
assert.deepEqual([...context.manualSpacing('old.svs')],[.25,.5]);
assert.equal(context.manualSpacing('next.ISYNTAX'),null);
async function checkFailure(browse){
  await assert.rejects(context.openSlideFile(browse),/Reader unavailable.*previous slide remains open/);
  assert.equal(context.job,priorJob);assert.equal(context.slide,active);
  assert.equal(controls.path.value,'old.svs');assert.equal(controls.open.disabled,false);
  assert.deepEqual([...context.manualSpacing('old.svs')],[.25,.5]);
}
(async()=>{
  await checkFailure(true);
  controls.path.value='next.ISYNTAX';controls.path.input();
  assert.equal(context.manualSpacing('next.ISYNTAX'),null);
  await checkFailure(false);
  controls.path.value='pasted.iSyntax';controls.path.input();
  controls.mppx.value='0.42';controls.mppx.input();
  assert.throws(()=>context.manualSpacing('pasted.iSyntax'),/both MPP/);
  controls.mppy.value='0.46';controls.mppy.input();
  assert.deepEqual([...context.manualSpacing('pasted.iSyntax')],[.42,.46]);
  console.log('Slide reader checks passed for metadata, calibration isolation and failed opens.');
})().catch(err=>{console.error(err);process.exitCode=1;});
