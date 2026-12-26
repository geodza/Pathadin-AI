'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {spawn}=require('node:child_process'),{createInterface}=require('node:readline'),{createHash}=require('node:crypto');
const {JSDOM,VirtualConsole}=require('jsdom');
const py=spawn(process.env.PATHADIN_PYTHON || 'python',['-B','-u',path.join(__dirname,'client.py')],{cwd:__dirname,windowsHide:true,stdio:['pipe','pipe','inherit']});
let ticket=0,live=true;
const callbacks=new Map(),api=[],errors=[],sources=[],windows=[],previewEvents=[];
py.on('close',code=>{live=false;for(const cb of callbacks.values())cb.reject(new Error('Bridge terminated with status '+code));if(code!==0)process.exitCode=1;});
createInterface({input:py.stdout}).on('line',line=>{
 let response;
 try{response=JSON.parse(line)}catch(e){console.error(line.slice(0,200));return;}
 const cb=callbacks.get(response.id);
 if(!cb)throw Error('Unknown callback '+response.id);
 cb.resolve(response);callbacks.delete(response.id);
});
async function localFetch(url,{headers={},body,method='GET'}={}){
 assert(live);assert.match(url,/^\/(?!\/)/);
 const id=++ticket;
 const {status,body:b64,mime}=await new Promise((resolve,reject)=>{
    callbacks.set(id,{resolve,reject});
    py.stdin.write(JSON.stringify({id,url,headers,body,method})+'\n');
 });
 const content=Buffer.from(b64,'base64');
 const op=body&&JSON.parse(body).action;
 const item={url,status,op,content,mime};
 api.push(item);
 if(url==='/api/he/catalog'&&api.filter(x=>x.url===url).length===1){
   const catalog=JSON.parse(content);
   catalog.unavailable_studies=[{id:'b'.repeat(32),file:'progress.json'}];
   return Response.json(catalog);
 }
 if(![200,201].includes(status))errors.push(Error(method+' '+url+' '+content.toString().slice(0,350)));
 if(url.startsWith('/api/he/'))console.log(method,url.replace(/[0-9a-f]{24,}/g,'…'),op||'',status,content.byteLength);
 return new Response(content,{status,headers:{'content-type':mime}});
}
async function load(url){
 const html=await (await localFetch(url)).text();
 const vc=new VirtualConsole();
 vc.on('jsdomError',e=>errors.push(e));
 const dom=new JSDOM(html,{url:'http://testserver'+url,pretendToBeVisual:true,runScripts:'outside-only',virtualConsole:vc});
 const w=dom.window,d=w.document;windows.push(w);
 // Isolated JS DOM lacks navigation, scrolling, ES structuredClone and dialog rendering.
 Object.assign(w,{fetch:localFetch,scrollTo(){},structuredClone,Blob,confirm(){throw Error('Unexpected confirmation');}});
 w.Element.prototype.scrollIntoView=function(){};
 w.URL.createObjectURL=URL.createObjectURL;w.URL.revokeObjectURL=URL.revokeObjectURL;
 w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
 w.HTMLDialogElement.prototype.close=function(){this.open=false;this.dispatchEvent(new w.Event('close'));};
 w.OpenSeadragon=(opts)=>{
   const container=d.createElement('div');(opts.element??d.getElementById(opts.id)).append(container);if(opts.tileSources)sources.push(opts.tileSources);
   const handlers={};if(opts.tileSources)previewEvents.push(handlers);
   return {container,world:{getItemCount(){return 0;}},addHandler(k,v){handlers[k]=v;},destroy(){container.remove();},
      async open(src){let img=await localFetch(typeof src==='string'?src:src.url);if(img.status===200)handlers.open();else handlers['open-failed']();}};
 };
 w.addEventListener('error',e=>errors.push(e.error));
 for(const el of d.querySelectorAll('script[src]')){
   const src=el.getAttribute('src');if(src.includes('openseadragon'))continue;
   const code=await (await localFetch(src)).text();w.eval(code+'\n//# sourceURL='+src);
 }
 return w;
}
const pause=ms=>new Promise(r=>setTimeout(r,ms));
let w,d;
const q=s=>d.querySelector(s),all=s=>[...d.querySelectorAll(s)],byText=(title,parent='')=>all(parent+' button').find(b=>b.textContent===title);
function check(){
 if(errors.length)throw errors[0];
 const msg=q('#notice.error:not([hidden]), #enStatus.en-failure:not([hidden]), #enEstimate.en-failure:not([hidden]), #message.error:not([hidden])');
 if(msg)throw Error(msg.textContent);
}
async function until(cond,reason,timeout=14000){
 const deadline=Date.now()+timeout;
 while(!cond()){check();if(Date.now()>deadline)throw Error('Timeout waiting for '+reason);await pause(45);}
 check();
}
async function click(el){
 const target=typeof el==='string'?q(el):el;
 assert(target,'Missing '+el);assert(!target.closest('[hidden]'),'Hidden '+target.textContent);
 assert(!target.disabled,'Disabled '+target.textContent);
 target.click();
 await pause(10);check();
}
function context(){
 if(!d)return;
 for(const id of ['notice','enStatus','studyFlags','studyStats','deskBody']){
   const el=q('#'+id);if(el?.textContent)console.error(id,el.textContent.slice(0,500));
 }
}
function enrolTestFixture(){
 // Keep test data and the special transport entirely in this isolated harness.
 // The regular form still builds and validates the real single-slide request.
 const render=w.renderEnrol;
 w.renderEnrol=(container,options)=>{
   w.renderEnrol=render;
   assert.equal(options.catalog.test_fixture,true,'This test requires the isolated test server');
   const slide={id:'a'.repeat(32),name:'Fixture.png'};
   render(container,{...options,slideId:slide.id,catalog:{...options.catalog,slides:[slide]},
     create:async({case:entry,models,...body})=>{
       assert.equal(body.mode,'single');assert.equal(body.cohort,'pilot');
       assert.equal(entry.slide_id,slide.id);assert.equal(entry.case_id,'case1');assert.equal(entry.patient_id,'patient1');
       assert.equal(entry.source,'test');assert.equal(entry.cohort,'pilot');
       assert.equal(models.length,1);assert.equal(models[0].model,'test-only');
       await options.create({...body,mode:'synthetic',models:[]});
     }});
 };
}
async function exercise(){
 w=await load('/protocols');d=w.document;
 await until(()=>q('#prName'),'initial profile');
 assert.equal(q('#recovery').hidden,false);
 assert.match(q('#recovery').textContent,/progress\.json/);
 assert.equal(q('#prName').value,'Custom H&E');
 await click(all('#profiles button').find(b=>/Endometrium/.test(b.textContent)));
 assert.match(q('#prName').value,/Endometrium/);
 for(const label of ['General','Classes','Imaging','Prompts','Models & runs','Review & export','General']){
   await click(byText(label,'#editorTabs'));
   assert(q('#fields fieldset'));assert(q('#fields').textContent.length>20);
 }
 await click('#validate');await until(()=>!q('#validation').hidden,'validation');
 assert.match(q('#validation').textContent,/Valid protocol/);
 await click('#freeze');await until(()=>!q('#newStudy').hidden,'freeze');
 assert(q('#fields fieldset').disabled);assert.match(q('#snapshot').textContent,/[a-f0-9]{64}/);
 console.log('PASS profile and freeze');
 enrolTestFixture();
 await click('#newStudy');await until(()=>q('#enMode'),'new study');
 assert.deepEqual(all('#enMode option').map(o=>o.value),['single','registry']);
 assert.equal(q('#enMode').value,'single');assert.equal(q('#enCohort').value,'main');
 assert(!q('#enModels').hidden);assert(!q('#enSingle').hidden);assert(q('#enRegistry').hidden);
 const choose=(selector,value)=>{const el=q(selector);el.value=value;el.dispatchEvent(new w.Event('change',{bubbles:true}));};
 choose('#enMode','registry');assert(!q('#enRegistry').hidden);assert(q('#enSingle').hidden);
 assert(!q('#enQuotas').hidden);assert(q('#enLinks'));assert(q('#enRegistryFile'));
 choose('#enMode','single');choose('#enCohort','pilot');
 assert.equal(q('#enSlide').value,'a'.repeat(32));
 q('#enCase').value='case1';q('#enPatient').value='patient1';q('#enSource').value='test';
 q('#enMaterial').value='prepared material';q('#enModel1Id').value='test-only';
 await click('#enExample');await until(()=>q('#enEstimate').textContent.includes('3,729'),'offline example');
 await click('#enPreview');await until(()=>q('#enEstimate').textContent.includes('1 record with 1 model'),'current plan');
 await click('#enCreate');await until(()=>byText('Prepare','#deskBody'),'synthetic study');
 assert.match(q('#studyType').textContent,/Synthetic/);
 console.log('PASS enrolment');
 await click(byText('Prepare','#deskBody'));
 await until(()=>q('#imageViewer .hp-selected'),'individual preflight',24000);
 assert(sources.length);assert.equal((await localFetch(sources.at(-1))).status,200);
 const manifest=JSON.parse(api.find(x=>x.url.includes('/manifest/')).content);
 const viewer=q('#imageViewer'),metrics=all('.hp-kpi b').map(b=>b.textContent);
 const reportTileFailure=previewEvents.at(-1)['tile-load-failed'];
 reportTileFailure();reportTileFailure();
 assert.equal(viewer.querySelectorAll('.hp-bad[role=alert]').length,1);
 assert.match(viewer.querySelector('.hp-bad[role=alert]').textContent,/tiles failed to load/);
 assert.equal(metrics[0],String(manifest.views.combined.field_ids.length));
 const maskRequest='/api/slides/'+sources[0].split('/')[3]+'/mask.png?revision='+manifest.mask.revision;
 assert.equal((await localFetch(maskRequest)).status,200);
 const chosen=q('#imageViewer .hp-field[aria-pressed=true]').title;
 assert(manifest.fields[chosen]);assert(q('#imageViewer .hp-links button'));
 await click(byText('Open exact PNG','#imageViewer'));
 await until(()=>api.find(x=>x.url.includes('/field/')),'exact PNG');
 const image=api.find(x=>x.url.includes('/field/'));
 assert.equal(createHash('sha256').update(image.content).digest('hex'),manifest.fields[chosen].sha256);
 q('#imageViewer dialog').close();
 await click(q('#imageViewer .hp-links button'));
 assert.notEqual(q('#imageViewer .hp-field[aria-pressed=true]').title,chosen);
 console.log('PASS prepared manifest, DZI, reviewed mask, linked field, exact PNG');
 await click('#planFreeze');await until(()=>q('#startReadings'),'frozen reading plan');
 assert.equal(q('#startReadings').textContent,'Run offline exercise');
 await click('#startReadings');
 await until(()=>q('#studyFlags').textContent.includes('complete')&&q('#studyStats').textContent.includes('Final readings1 / 1'),'completed queue',26000);
 assert.match(q('#deskBody').textContent,/nonmalignantConcealedpendingok/);
 console.log('PASS completed synthetic queue');
 await click(byText('Inspect','#deskBody'));await until(()=>q('#inspection h3'),'result');
 const raw=JSON.parse(api.find(x=>x.url.includes('/result/')).content);
 assert.equal(raw.status,'classified');
 assert.equal(q('#inspection h3').textContent,raw.diagnosis);
 await click(byText('Inspect coverage and image batches','#inspection'));
 await until(()=>q('#claimViewer .hpp'),'post-run coverage');
 const coverage=all('.hp-kpi b').map(x=>x.textContent);
 assert.equal(coverage[3],coverage[0]+' / '+coverage[0]);assert.equal(coverage[4],coverage[3]);
 if(q('#inspection .claim button')){
   const ref=q('#inspection .claim button');await click(ref);
   await until(()=>q('#claimViewer .hp-field[aria-pressed=true]')?.title===ref.textContent,'claim activation');
 }
 await click(byText('Results & export','#studyTabs'));await click('#calculate');
 await until(()=>api.some(x=>x.op==='analyse'),'calculation',24000);await pause(80);check();
 assert(q('#deskBody table'),'No calculated tables');
 assert.match(q('#deskBody').textContent,/Primary diagnosis/);
 console.log('PASS results and recalculation');
 await click(byText('Blind review','#studyTabs'));
 const mainWindow=w;
 for(const task of ['reference','evidence']){
   for(const slot of [1,2,3]){
    q('#'+task+'Reader'+slot).value='offline-'+task+slot;
    const btn=q('#'+task+'Issue'+slot);
    await click(btn);
    await until(()=>btn.parentElement.querySelector('a'),'reader URL');
    const url=new URL(btn.parentElement.querySelector('a').href);
    w=await load(url.pathname);d=w.document;
    await until(()=>!q('#workspace').hidden&&!q('#submit').disabled&&q('#image-status').textContent.includes('Scroll'),'open blind task');
    const request=api.filter(x=>x.url.includes('/api/he-reader/')&&x.mime.includes('application/json')).at(-1);
    const card=JSON.parse(request.content);
    assert.equal(card.task,task);assert.equal(card.adjudication,slot===3);assert(card.synthetic);
    for(const k of ['model','model_id','original_reference','case_id','source','reference_agreement','reference','status','prior','reads','locked'])assert(!Object.hasOwn(card,k),'Leaked '+k);
    if(task==='reference'){assert(!card.diagnosis);assert(!card.evidence);}
    else {assert(card.diagnosis);assert(card.evidence.length);assert.equal(all('#claim-list .claim').length,card.evidence.length);}
    const options=all('#decision input[type=radio]');
    await click(options[slot===2?1:0]);
    for(const el of all('#claim-list select'))el.selectedIndex=1;
    for(const el of all('#claim-list textarea'))el.value='Synthetic software check';
    await click('#submit');await until(()=>q('#confirm').open,'reader signing dialog');
    await click('#lock');await until(()=>q('#message').textContent.includes('Locked review'),'review lock');
    w.close();w=mainWindow;d=w.document;
   }
   console.log('PASS independent readers, hidden fields, dispute and adjudication for '+task);
 }
 w.confirm=value=>{assert(value.startsWith('Permanently close reader links'));return true;};
 await click('#reveal');await until(()=>q('#studyFlags').textContent.includes('Reference disclosed'),'disclosure');
 await click('#calculate');await until(()=>q('#deskBody table'),'post-disclosure tables');
 console.log('PASS disclosure and recalculation');
 await click(all('#profiles button').find(el=>el.textContent.startsWith('Custom H&E')));
 const enter=(el,text)=>{el.value=text;el.dispatchEvent(new w.Event('input',{bubbles:true}));el.dispatchEvent(new w.Event('change',{bubbles:true}));};
 assert.equal(q('#prId').value,'custom_he');
 enter(q('#prOrgan'),'Skin');
 await click(byText('Classes','#editorTabs'));
 const codes=['Category_1','Category_2'];
 const boxes=all('#fields .inset');
 assert.equal(boxes.length,2);
 for(const [index,box] of boxes.entries()){
   const [code,name]=box.querySelectorAll('input');
   const [definition,criteria]=box.querySelectorAll('textarea');
   enter(code,codes[index]);enter(name,'Group '+(index+1));enter(definition,'Select group '+(index+1)+' under the configured study criteria.');
   enter(criteria,'Description for group '+(index+1)+'.');
 }
 await click(byText('Imaging','#editorTabs'));
 await click(byText('Classes','#editorTabs'));
 assert.deepEqual(all('#fields .inset').map(box=>box.querySelector('input').value),codes);
 await click('#validate');await until(()=>!q('#validation').hidden,'custom validation');
 assert.match(q('#validation').textContent,/Valid protocol/);
 await click('#freeze');await until(()=>!q('#newStudy').hidden,'custom freeze');
 const snap=JSON.parse(api.filter(x=>x.op==='freeze'&&x.url.endsWith('protocol')).at(-1).content);
 assert.deepEqual(snap.protocol.diagnostic_classes,codes);assert.deepEqual(snap.protocol.class_rules.priority,codes);
 assert.equal(snap.protocol.class_details.Category_2.name,'Group 2');
 console.log('PASS Custom H&E class code edits, metadata, priority and freeze');
}
const watchdog=setTimeout(()=>{console.error('UI test timed out');py.kill();process.exitCode=1;},100000);
exercise().then(()=>console.log('PASS all UI scenarios')).catch(e=>{console.error(e);context();process.exitCode=1;})
 .finally(()=>{for(const win of windows)win.close();py.stdin.end();clearTimeout(watchdog);});
