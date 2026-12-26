// Load the bundled viewer scripts together using an in-memory DOM and local responses.
'use strict';
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path'),assert=require('node:assert/strict');
const {JSDOM}=require('jsdom');
const read=f=>fs.readFileSync(path.resolve(__dirname,'../../static',f),'utf8');
const dom=new JSDOM(read('index.html'),{runScripts:'outside-only',pretendToBeVisual:true,url:'http://localhost/'});
const w=dom.window,d=w.document,$=id=>d.getElementById(id);
const errors=[],requests=[],wait=ms=>new Promise(r=>setTimeout(r,ms));
const run=s=>vm.runInContext(s,dom.getInternalVMContext());
w.addEventListener('error',e=>errors.push(e.message));
w.HTMLElement.prototype.scrollIntoView=()=>{};
w.HTMLCanvasElement.prototype.getContext=()=>new Proxy({},{get:()=>()=>{}});
w.fetch=async (url,options={})=>{
  requests.push(url);
  let result,status=200;
  if(url==='/api/config')result={providers:{},runs:[],isyntax:{available:true,version:'1.0'},registry_warning:'Restore slides.json'};
  else if(url==='/api/he/catalog')result={templates:[],frozen:[]};
  else if(url==='/api/ihc/markers')result={markers:[{name:'ER',suggested_profile:'nuclear'}]};
  else if(url==='/api/ihc/protocol')result={label:'ER',rule:'generic'};
  else if(url==='/api/ihc/presets')result={};
  else if(['/api/queues','/api/ihc/runs'].includes(url)||url.startsWith('/api/context?'))result=[];
  else if(url==='/api/slides'){
    const name=JSON.parse(options.body).path;
    result={name,id:name[0],vendor:'Philips iSyntax',reader:'pyisyntax',reader_version:'1.0',mpp:[.25,.25],dimensions:[1000,1000],levels:3};
  }else if(url.endsWith('/regions'))result={revision:1,regions:[{id:'r',kind:'tissue',name:url[12],points:[[5,10],[9,9],[5,4]]}]};
  else if(url.endsWith('/mask'))status=404;
  else if(url.startsWith('/api/local/jobs?'))result={jobs:[]};
  else if(url==='/api/local/models')result={devices:[{id:'cpu',name:'CPU'}],models:[{id:'test',name:'Test',mpp:.25,edge:128,labels:['cell']}]};
  else{errors.push('Unexpected request '+url);throw Error(url);}
  return {ok:status===200,status,json:async()=>result};
};
w.OpenSeadragon=()=>{
  const canvas=d.createElement('div'),container=d.createElement('div');
  container.append(canvas);$('viewer').append(container);
  const item={imageToViewportRectangle:(...v)=>v,viewportToImageRectangle:r=>r};
  return {container,canvas,world:{getItemCount:()=>1,getItemAt:()=>item},viewport:{applyConstraints(){},getBounds:()=>({x:0,y:0,width:500,height:500}),fitBounds(){}},
    clearOverlays(){},addOverlay(){},removeOverlay(){},addHandler(){},addOnceHandler(){},setMouseNavEnabled(){},destroy(){container.remove();}};
};
for(const script of d.querySelectorAll('script[src]')){
  const name=script.getAttribute('src').split('?')[0].split('/').pop();
  if(!name.includes('openseadragon'))vm.runInContext(read(name),dom.getInternalVMContext(),{filename:name});
}
(async()=>{
  await wait(60);
  assert.equal($('registryRecovery').hidden,false);
  assert.equal($('registryRecovery').textContent,'Restore slides.json');
  $('path').value='a.isyntax';
  await run('openSlideFile()');await wait(25);
  assert.equal(run('slide.id'),'a');assert.equal($('regionlist').options.length,1);
  assert.match($('geometry').textContent,/Philips iSyntax/);
  await run("setWorkflow('local')");await wait(25);
  assert.equal(run('slide.id'),'a');
  assert.equal($('lmStart').disabled,false);
  await run("setWorkflow('ihc')");await wait(25);
  assert.equal(run('slide'),null);
  $('path').value='b.isyntax';await run('openSlideFile()');await wait(25);
  assert.equal(run('slide.id'),'b');
  assert.equal(requests.filter(v=>v==='/api/slides/b/regions').length,1);
  assert.equal($('ihcregion').options.length,2);
  run("ihcDrafts=[{mode:'paint'}]");
  await assert.rejects(run('openSlideFile()'),/Save or discard/);
  run('ihcDrafts=[]');
  await run("setWorkflow('he')");await wait(25);
  assert.equal(run('slide.id'),'a');assert.equal($('path').value,'a.isyntax');
  assert.deepEqual(errors,[]);
  console.log('Passed H&E, local detector and IHC viewer transitions, request deduplication and edit guards.');
})().catch(err=>{console.error(err);process.exitCode=1;}).finally(()=>w.close());
