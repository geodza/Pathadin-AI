"use strict";
let folderQueue=null,folderTimer=null,scanRows=[];
let queueRequest=0,queueRows=new Map();
async function queueHistory(){const list=await api('/api/queues');$('queuehistory').replaceChildren(new Option('Saved queues…',''),...list.map(q=>new Option(`${q.created_at.slice(0,16)} · ${q.count} slides · ${q.status}`,q.id)));if(folderQueue)$('queuehistory').value=folderQueue.id;}
function renderQueue(){
 const rows=folderQueue?.entries||scanRows, body=$('queuerows'),currentRows=new Map();
 let i=0;
 for(const e of rows){
   // During a long run only the active entry usually changes. Retain all other
   // row nodes so lazy images, scroll position and keyboard focus survive.
   const key=folderQueue?folderQueue.id+'/'+e.id:null;
   const signature=key&&JSON.stringify(e),previous=key&&queueRows.get(key);
   if(previous&&previous.signature===signature&&body.children[i]===previous.tr){
     currentRows.set(key,previous);i++;continue;
   }
   const tr=el('tr');
   if(key)currentRows.set(key,{signature,tr});const c=el('td');const check=document.createElement('input');check.type='checkbox';check.checked=e.selected!==false;check.disabled=Boolean(folderQueue);check.onchange=()=>e.selected=check.checked;c.append(check);const name=el('td');name.append(el('div',e.path));const organ=document.createElement('input');organ.value=e.organ||'';organ.placeholder='Organ';organ.disabled=Boolean(folderQueue);organ.oninput=()=>e.organ=organ.value;name.append(organ);const mask=el('td',e.slide_id?(e.mask_reviewed?'Reviewed':'Automatic · unreviewed'):'Not generated');if(e.slide_id){const img=document.createElement('img');img.loading="lazy";img.src=`/api/queues/${folderQueue.id}/mask/${e.id}.png?revision=${e.mask_revision}`;img.alt='Tissue inclusion mask';img.width=100;mask.append(img);}const status=el('td',`${(e.status||'Selected').replaceAll('_',' ')}${e.planned_calls?' · '+e.planned_calls+' planned calls':''}${e.reports_saved!=null?' · '+e.reports_saved+' reports saved':''}`);if(e.progress&&e.status==='preparing')status.append(el('p',`${e.progress.done}/${e.progress.total} fields`));if(e.error)status.append(el('p',e.error,'warning'));const links=el('td');if(e.slide_id){const open=el('button','Open / review mask');open.onclick=async()=>{try{
     requireCleanSlide();const request=++slideRequest,qid=folderQueue.id;
     const info=await api(`/api/slides/${e.slide_id}`);
     if(request!==slideRequest||workflowMode!=='he'||folderQueue?.id!==qid)return;
     requireCleanSlide();resetReport();activateSlide(info,e.path);
     $('organ').value=e.organ;$('additionalcontext').value=folderQueue.additional_context||'';
     applyFieldSettings(folderQueue.fields);document.querySelector('.viewer-header').scrollIntoView({behavior:'smooth'});}catch(err){notice(err.message);}};links.append(open);}if(e.run_id){const report=el('button','Open run');report.onclick=async()=>{await refreshConfig();$('history').value=e.run_id;$('history').dispatchEvent(new Event('change'));};const download=el('a','Run JSON');download.href=`/api/runs/${e.run_id}/export`;links.append(report,download);}tr.append(c,name,mask,status,links);
   if(body.children[i])body.children[i].replaceWith(tr);else body.append(tr);
   i++;
 }
 while(body.children.length>i)body.lastElementChild.remove();
 queueRows=currentRows;
$('queuecontext').disabled=Boolean(folderQueue);if(folderQueue){$('queuecontext').value=folderQueue.additional_context||'';const q=folderQueue;const active=['running','preflight'].includes(q.status);$('queuestatus').textContent=`${q.status} · ${q.entries.filter(e=>e.status==='complete').length}/${q.entries.length} slides complete · ${q.attempts||0}/${q.request_cap} attempts · ${q.entries.reduce((n,e)=>n+(e.planned_calls||0),0)} planned calls (checked slides)${q.message?' · '+q.message:''}`;$('queuesettings').textContent=`Frozen settings: ${q.fields.mode} ${q.fields.size}, output ${q.fields.output_edge||'native'} px, overlap ${100*q.fields.overlap}%; second pass: ${q.fields.second_pass?q.fields.second_pass+'×':'off'}; models: ${q.models.map(m=>m.provider+':'+m.model).join(', ')}; masks: ${q.mask_mode}`;$('queueexport').href=`/api/queues/${q.id}/results.csv`;$('queueexport').classList.remove('disabled');setActivity('folder',active?$('queuestatus').textContent:null);for(const id of ['queuepreflight','queuestart','queueretry'])$(id).disabled=active;$('queuepause').disabled=!active;$('queueskip').disabled=!active;}else{$('queuestatus').textContent=`${rows.length} supported image files found. Select slides, optionally add organ context, then create a queue.`;$('queuesettings').textContent='';$('queueexport').classList.add('disabled');}}
function displayQueue(){
 renderQueue();clearTimeout(folderTimer);
 if(['running','preflight'].includes(folderQueue.status))folderTimer=setTimeout(pollFolder,2000);
}
async function pollFolder(){
 if(!folderQueue)return;
 clearTimeout(folderTimer);
 const request=++queueRequest,qid=folderQueue.id;
 try{
   const next=await api(`/api/queues/${qid}`);
   if(request!==queueRequest)return;
   folderQueue=next;displayQueue();
   if(!['running','preflight'].includes(next.status))await queueHistory();
 }catch(e){if(request===queueRequest){notice(e.message);folderTimer=setTimeout(pollFolder,5000);}}
}
action('queuebrowse',async()=>{const r=await api('/api/browse',{});if(r.path)$('queuefolder').value=r.path.replace(/[\\/][^\\/]+$/,'');});
action('queuescan',async()=>{if(folderQueue&&['running','preflight'].includes(folderQueue.status))throw Error('Pause the queue and wait for its current slide first.');const r=await api('/api/folder/scan',{folder:$('queuefolder').value,recursive:$('queuesubfolders').checked});++queueRequest;clearTimeout(folderTimer);folderQueue=null;$('queuehistory').value='';scanRows=r.paths.map(path=>({path,organ:$('queueorgan').value.trim(),selected:true}));renderQueue();});
action('queueapplyorgan',()=>{for(const e of scanRows)if(e.selected)e.organ=$('queueorgan').value.trim();renderQueue();});
action('queueselectall',()=>{scanRows.forEach(e=>e.selected=true);renderQueue();});action('queueselectnone',()=>{scanRows.forEach(e=>e.selected=false);renderQueue();});
action('queuecreate',async()=>{if(folderQueue)throw Error('Scan the folder again to create a new selection.');const entries=scanRows.filter(e=>e.selected).map(e=>({path:e.path,organ:e.organ}));if(!entries.length)throw Error('Select at least one slide. Organ is optional.');const models=selectedModels();if(!models.length||models.some(m=>!m.model))throw Error('Select models and enter their exact IDs in Compare models.');folderQueue=await api('/api/queues',{entries,additional_context:$('queuecontext').value.trim(),fields:fieldSettings(),models,menu:$('menu').value,mask_mode:$('queuemask').value,concurrency:$('parallel').checked?Number($('concurrency').value):1,request_cap:Number($('queuecap').value)});if(folderQueue.reused_queue)notice('Matching sources and settings already have a queue. Loaded that queue to avoid duplicate analysis.');displayQueue();await queueHistory();});
for(const [id,command] of [['queuepreflight','preflight'],['queuestart','start'],['queuepause','pause'],['queueskip','cancel_current'],['queueretry','retry_failed']])action(id,async()=>{if(!folderQueue)throw Error('Create or select a queue first.');await api(`/api/queues/${folderQueue.id}/control`,{action:command,request_cap:Number($('queuecap').value)});await new Promise(r=>setTimeout(r,150));await pollFolder();});
$('queuehistory').onchange=async()=>{
 const qid=$('queuehistory').value;
 if(!qid)return;
 const request=++queueRequest;
 clearTimeout(folderTimer);
 try{
   const data=await api(`/api/queues/${qid}`);
   if(request!==queueRequest)return;
   folderQueue=data;$('queuecap').value=folderQueue.request_cap;displayQueue();
 }catch(e){
   if(request!==queueRequest)return;
   $('queuehistory').value=folderQueue?.id||'';
   if(folderQueue)displayQueue();
   notice(e.message);
 }
};
queueHistory().catch(e=>notice(e.message));
