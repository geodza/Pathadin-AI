'use strict';
(()=>{
 const {$,node,div,hint,h,panel,details,message,safe,button,links,select,label,input,check,tabs,table,json,download}=researchUI;
 const token=document.querySelector('meta[name=pathadinai-token]').content;
 const args=new URLSearchParams(location.search);
 const slideId=args.get('slide');
 const fmt=n=>n==null?'—':Number(n).toLocaleString();
 const pill=(v,w=false)=>node('span',v,'pill'+(w?' warn':''));
 const nice=v=>v?.replaceAll('_',' ')||'—';
 const keys=['Cases & preview','Blind review','Reading queue','Results & export'];
 let catalog,editor,snapshot,study,section=keys[0],watcher,cleanup,objectURLs=[],page=0,query='',mode='editor',fetchSerial=0;
 let navigation=0,previewSerial=0,resultSerial=0;
 const ask=async(path,data,binary=false)=>{
   const opts={headers:{'x-pathadinai-token':token},cache:'no-store'};
   if(data!==undefined){opts.method='POST';opts.headers['Content-Type']='application/json';opts.body=JSON.stringify(data);}
   const r=await fetch('/api/he/'+path,opts);
   if(!r.ok){let detail;try{detail=(await r.json()).detail;}catch{detail='Local request failed ('+r.status+').';}
    throw Error(typeof detail==='string'?detail:JSON.stringify(detail));}
   return binary?r.blob():r.json();
 };
 const key=(extra='')=>'studies/'+study.id+extra;
 const act=(action,body={})=>ask(key('/actions'),{action,...body});
 const pending=()=>editor?.dirty()&&mode==='editor';
 function closePreview(){
   ++previewSerial;
   if(cleanup){cleanup();cleanup=null;}
   for(const url of objectURLs)URL.revokeObjectURL(url);
   objectURLs=[];
 }
 function clean(){
   closePreview();clearTimeout(watcher);++fetchSerial;++resultSerial;
 }
 function switchMode(next){
   ++navigation;clean();mode=next;message('');
   for(const id of ['desk','editor','setup'])$(id).hidden=id!==next;
   window.scrollTo(0,0);
 }
 function item(title,info,go,active){
   const b=button(title,go,'lib-item'+(active?' active':''));b.append(node('small',info));return b;
 }
 function guard(){return !pending()||confirm('Leave this draft without saving? Export or freeze it first to keep the changes.');}
 function library(){
   const p=$('profiles');p.replaceChildren();
   for(const template of catalog.templates)p.append(item(template.name,'Template · '+template.version,()=>{if(guard())openProfile(template);},
     mode==='editor'&&!snapshot&&editor?.profile().id===template.id));
   for(const frozen of catalog.frozen)p.append(item(frozen.protocol.name,'Frozen · '+frozen.protocol.version+' · '+frozen.hash.slice(0,7),
     ()=>{if(guard())openProfile(frozen.protocol,frozen);},mode!=='desk'&&snapshot?.hash===frozen.hash));
   $('studies').replaceChildren(...catalog.studies.map(d=>item(d.name,(d.synthetic?'Synthetic · ':nice(d.cohort)+' · ')+new Date(d.created_at).toLocaleDateString(),
    ()=>{if(guard())return openStudy(d.id);},mode==='desk'&&study?.id===d.id)));
   if(!catalog.studies.length&&!catalog.unavailable_studies?.length)$('studies').append(hint('Freeze a protocol to create the first study.'));
 }
 async function refresh(){
   catalog=await ask('catalog');library();
   const warnings=[];
   if(catalog.registry_warning)warnings.push(catalog.registry_warning);
   for(const {id,file} of catalog.unavailable_studies||[]){
     warnings.push('Study '+(id||'with invalid folder name')+' is unavailable. Check '+file+' in he-research and restore it from a backup before resuming.');
   }
   $('recovery').replaceChildren(...warnings.map(text=>node('div',text)));
   $('recovery').hidden=!warnings.length;
   const picker=$('enSlide');
   if(mode==='setup'&&picker){
     const id=picker.value;
     picker.replaceChildren(new Option('Choose a slide…',''),...(catalog.slides||[]).map(s=>new Option(s.name,s.id)));
     if([...picker.options].some(o=>o.value===id))picker.value=id;
   }
 }
 function openProfile(p,frozen=null){
   switchMode('editor');snapshot=frozen;
   editor=profileEditor(p,frozen,{
     request:ask,schema:catalog.protocol_schema,open:openProfile,
     frozen:async f=>{await refresh();openProfile(f.protocol,f);message('Version '+f.protocol.version+' is frozen. Create a study when ready.');},
     study:enrol
   });library();
 }
 async function enrol(frozen){
   await refresh();switchMode('setup');snapshot=frozen;library();
   $('setupName').textContent='New study · '+frozen.protocol.name;
   renderEnrol($('enrol'),{profile:frozen,catalog,slideId,previewDesign:body=>ask('design',body),
     create:async body=>{
       const result=await ask('studies',body);await refresh();await openStudy(result.id);
       message('Study created locally. Preflight prepares images without sending them.');
     }});
 }
 $('create').onclick=safe(()=>{if(!guard())return;const p=structuredClone(catalog.templates[1]);p.id='profile_'+Date.now().toString(36);p.name='New H&E protocol';openProfile(p);});
 $('import').onclick=()=>{if(guard())$('importFile').click();};
 $('importFile').onchange=safe(async e=>{
   const f=e.target.files[0];if(!f)return;e.target.value='';
   const parsed=await ask('protocol',{action:'import',text:await f.text()});openProfile(parsed.protocol);
   message('Imported as an editable draft. '+parsed.warnings.join(' '),!!parsed.warnings.length);
 });
 $('cancelSetup').onclick=()=>openProfile(snapshot.protocol,snapshot);
 $('refreshAll').onclick=safe(refresh);
 $('studyRefresh').onclick=safe(()=>reload());
 $('showProfile').onclick=()=>openProfile(study.snapshot.protocol,study.snapshot);
 async function openStudy(sid){
   const request=++navigation;
   const next=await ask('studies/'+sid);
   if(request!==navigation)return;
   study=next;
   switchMode('desk');section=keys[0];page=0;query='';library();desk();
 }
 async function reload(tab=section){
   const sid=study.id,n=++fetchSerial;
   const next=await ask('studies/'+sid);
   if(n!==fetchSerial||mode!=='desk'||sid!==study.id)return;
   if(section!==tab)page=0;
   study=next;section=tab;desk();
 }
 function summary(){
   const total=study.records.length,done=study.records.filter(r=>['classified','technical_failure','indeterminate'].includes(r.status)).length;
   const metric=(title,val)=>div('stat',node('span',title),node('strong',val));
   $('studyName').textContent=study.name;
   $('studyType').textContent=study.synthetic?'Synthetic · offline software exercise':nice(study.cohort)+' study · H&E';
   $('studyFlags').replaceChildren(pill(study.queue,!!study.error),document.createTextNode('  '+[study.snapshot.protocol.name,
     'v'+study.snapshot.protocol.version,study.snapshot.hash.slice(0,10),study.revealed?'Reference disclosed':'Reference concealed'].join(' · ')));
   $('studyStats').replaceChildren(metric('Reviewed masks',study.cases.filter(c=>c.mask?.reviewed).length+' / '+study.cases.length),
     metric('Locked references',study.cases.filter(c=>c.reference_locked).length+' / '+study.cases.length),
     metric('Final readings',total?fmt(done)+' / '+fmt(total):'Plan open'),
     metric(study.synthetic?'Offline calls':'Calls used / cap',fmt(study.usage?.calls||0)+' / '+fmt(study.call_cap)));
 }
 function desk(){
   clean();summary();const body=$('deskBody');body.replaceChildren();
   tabs($('studyTabs'),keys,section,v=>{section=v;page=0;desk();});
   if(study.synthetic)body.append(div('callout warn','Synthetic software check. No real slides or provider calls. The test response uses the first category. Exclude these records from research results.'));
   if(study.error)body.append(div('callout error',study.error));
   [caseTab,reviewTab,queueTab,reportTab][keys.indexOf(section)](body);
   if(study.active){
     const keyId=study.id,gen=fetchSerial;
     const poll=async()=>{
       if(mode!=='desk'||gen!==fetchSerial)return;
       try{
         const next=await ask('studies/'+keyId);
         if(gen!==fetchSerial)return;
         study=next;summary();
         if(section===keys[2]&&!$('inspection')?.hasChildNodes()&&(!study.active||document.activeElement!==$('queueFilter'))){desk();return;}
         if(!study.active&&section===keys[0]&&!$('imageViewer')?.hasChildNodes()){desk();return;}
       }catch(e){message(e.message,true);}
       if(study.active)watcher=setTimeout(poll,study.queue==='waiting'?15000:2100);
     };
     watcher=setTimeout(poll,study.queue==='waiting'?15000:2000);
   }
 }
 function control(title,fn,primary=false,disabled=false,id){
   const b=button(title,async()=>{b.disabled=true;try{await fn();}finally{b.disabled=disabled;}},primary?'primary':'secondary');
   b.disabled=disabled;if(id)b.id=id;return b;
 }
 const actReload=(op,params={},tab=section)=>async()=>{await act(op,params);await reload(tab);};
 function freezeButton(){return control('Freeze plan',async()=>{
   const p=await act('freeze');await reload(keys[2]);message('Plan frozen · '+fmt(p.counts.total)+' final readings. No provider requests sent.');
 },true,study.active||!!study.counts,'planFreeze');}
 const openMask=c=>links(c.mask?.reviewed?'Edit mask':'Review mask ↗','/?he_slide='+encodeURIComponent(c.slide_id));
 function pager(items,columns,row,limit=35){
   const root=div('pager');let index=page;
   function show(){
     const count=Math.max(1,Math.ceil(items.length/limit));page=index=Math.min(count-1,index);
     const part=items.slice(index*limit,(index+1)*limit);
     root.replaceChildren(table(columns,part.map(row)));
     if(count>1)root.append(div('row',control('Previous',()=>{index--;show();},false,index===0),
       hint((index+1)+' / '+count+' · '+fmt(items.length)+' records'),control('Next',()=>{index++;show();},false,index===count-1)));
   }
   show();return root;
 }
 async function preview(c,selector,view,revision,coverage,focusIds){
   const container=$(selector);if(!container)return;
   closePreview();
   const sid=study.id,generation=previewSerial;
   const rev=revision||c.prepared?.revision;
   const tail=rev?'?revision='+encodeURIComponent(rev):'';
   const cid=encodeURIComponent(c.case_id);
   container.replaceChildren(hint('Opening saved field manifest…'));
   const manifest=await ask(key('/manifest/'+cid)+tail);
   if(generation!==previewSerial||study.id!==sid)return;
   const choices=Object.keys(manifest.views);if(!choices.includes(view))view=choices[0];
   const bar=div('between',h('Field preview · '+c.case_id),
     div('row',label('View',select(choices.map(k=>[k,nice(k)]),view,v=>preview(c,selector,v,rev,null,[]))),
       button('Close',()=>{closePreview();container.replaceChildren();if(study.active)reload();})));
   const canvas=div('protocol-preview');container.replaceChildren(bar,canvas);
   const getURL=async fid=>{
     const file=await ask('studies/'+sid+'/field/'+cid+'/'+encodeURIComponent(fid)+tail,undefined,true);
     if(generation!==previewSerial)return null;
     const url=URL.createObjectURL(file);objectURLs.push(url);return url;
   };
   cleanup=drawProtocolPreview(canvas,{manifest,view,slideId:c.slide_id,imageURL:getURL,
     maskURL:'/api/slides/'+c.slide_id+'/mask.png?revision='+manifest.mask.revision,
     coverage,calls:manifest.views[view].planned_calls,focusIds:focusIds||[]});
   container.scrollIntoView({block:'start'});
 }
 function caseTab(body){
   const head=panel('Index slides',hint('Save the reviewed tissue mask in the slide viewer, then refresh this page. Preflight renders exact PNGs and computes a shared request plan.'),
     div('row',control('Preflight all locally',actReload('prepare'),true,study.active||study.revealed,'prepareAll'),
      control('Refresh masks',()=>reload()),study.active?control('Pause',actReload('pause')):freezeButton(),
      hint(study.excluded?study.excluded+' excluded or outside this cohort':'')));
   const stage=div('panel empty-hide');stage.id='imageViewer';
   const rows=pager(study.cases,['Case','Source / material','X × Y (µm/px)','Tissue mask','Reference','Preflight',''],c=>{
     const cell=div('');const old=c.prepared?.mask_revision&&c.mask?.revision!==c.prepared.mask_revision;
     if(c.prepared)cell.append(pill(c.prepared.history.length+' revision(s)'),hint(Object.entries(c.prepared.views).map(([v,n])=>nice(v)+' · '+fmt(n.fields)+' fields').join(' / ')));
     if(old)cell.append(div('callout warn','Mask changed. Prepare a new revision to use it.'));
     if(c.preparation_error)cell.append(div('callout error',c.preparation_error));
     const act1=control(c.prepared?'New revision':'Prepare',async()=>{
       await act('preview',{case_id:c.case_id,new_revision:!!c.prepared});await reload();
       const record=study.cases.find(x=>x.case_id===c.case_id);await preview(record,'imageViewer',study.design.primary_view);
     },!c.prepared,study.active||study.revealed||!c.mask?.reviewed);
     const actions=div('row',act1);
     if(c.prepared)actions.prepend(button('Inspect',()=>preview(c,'imageViewer',study.design.primary_view)));
     return [c.case_id,div('',c.source,hint(c.material)),div('',c.mpp.join(' × '),hint(c.calibration)),
       div('',pill(c.mask?.reviewed?'Reviewed':'Pending',!c.mask?.reviewed),openMask(c)),
       c.reference|| (c.reference_locked?'Locked':c.dispute?'Adjudication':c.initial_readings+' of 2'),cell,actions];
   });
   head.append(rows);body.append(head,stage,details('Study settings',json({models:study.models,sampling:study.design})));
 }
 function reviewTab(body){
   const eligible=study.records.filter(r=>r.primary&&r.status==='classified');
   const p=panel('Independent review',hint('Issue one private link per task and reader. Each link works on this computer and lists only outstanding assignments. Opening a replacement link invalidates the previous one.'),
     div('callout','Use separate, supervised sessions. These links provide workflow blinding on a trusted research workstation. Do not share coordinator access with readers.'),
     hint('Reference decisions · '+study.cases.filter(c=>c.dispute).length+' disputes. Evidence · '+eligible.length+' classified primary reports, '+eligible.filter(r=>r.review_count>=2).length+' with two initial ratings, '+eligible.filter(r=>r.dispute).length+' disputes.'));
   for(const task of ['reference','evidence']){
     const box=div('inset',node('h3',task==='reference'?'Reference diagnosis':'Evidence for the diagnosis'));
     for(const slot of [1,2,3]){
       const who=study.assigned[task+slot],name=input(who||'',()=>{},{id:task+'Reader'+slot,placeholder:'Reader code'});
       name.disabled=!!who;
       const link=div('row');
       const issue=control(who?'Replace link':'Issue link',async()=>{
         if(study.assigned[task+slot]&&!confirm('Invalidate the previous link for this reader?'))return;
         const {url}=await act('reader',{task,slot,reader:name.value.trim()});
         name.disabled=true;study.assigned[task+slot]=name.value;issue.textContent='Replace link';
         const address=new URL(url,location.href).href;
         link.replaceChildren(links('Open private review ↗',address),button('Copy link',async()=>{
           try{await navigator.clipboard.writeText(address);message('Private link copied.');}
           catch{const text=input(address,()=>{});text.readOnly=true;link.append(text);text.select();}
         }));
       },false,study.revealed,task+'Issue'+slot);
       box.append(div('row',label(slot===3?'Adjudicator':'Reader '+slot,name),issue,link));
     }
     p.append(box);
   }
   body.append(p,panel('Disclosure',hint('Reveal only after reference review, every planned reading and all primary evidence reviews are complete. This closes all reader links and enables reference agreement and final analysis.'),
     control(study.revealed?'Reference disclosed':'Reveal reference',async()=>{
       if(confirm('Permanently close reader links and disclose the locked reference?'))await actReload('unblind',{},keys[3])();
     },true,study.revealed||study.active,'reveal')));
 }
 function authorize(){
   const dlg=$('sendDialog'),c=$('sendCheck'),ok=$('sendConfirm');
   c.checked=false;ok.disabled=true;c.onchange=()=>ok.disabled=!c.checked;
   $('sendSummary').textContent=study.models.map(m=>m.provider+' / '+m.model).join(', ')+' · up to '+fmt(study.usage.cap)+' calls in total. '+fmt(study.usage.missing_plans)+' readings without a prepared image plan.';
   return new Promise(resolve=>{dlg.onclose=()=>resolve(dlg.returnValue==='confirm'&&c.checked);dlg.returnValue='cancel';dlg.showModal();});
 }
 async function inspect(row){
   const request=++resultSerial,host=$('inspection');if(!host)return;
   closePreview();host.replaceChildren(hint('Opening saved reading…'));
   const result=await ask(key('/result/'+row.run_id));
   if(request!==resultSerial||host!==$('inspection'))return;
   const c=study.cases.find(c=>c.case_id===row.case_id);
   const claimViewer=div('panel empty-hide');claimViewer.id='claimViewer';
   const card=panel(row.case_id+' · '+row.model_id+' · '+nice(row.view),
      div('between',pill(result.status),button('Close',()=>{host.replaceChildren();desk();})),
      node('h3',result.diagnosis||'No diagnostic label'),node('p',result.explanation||result.reason||''),
      hint('Uncertainty · '+(result.uncertainty||'—')));
   const focus=ids=>preview(c,'claimViewer',row.view,row.revision,result.coverage,ids);
   for(const e of result.evidence||[]){
     const entry=div('claim'+(e.violations?.length?' fail':''),node('strong',e.claim));
     const buttons=div('row');for(const id of e.field_ids){
       if(e.valid_field_ids?.includes(id))buttons.append(button(id,()=>focus([id])));
       else buttons.append(pill(id+' · invalid reference',true));
     }
     entry.append(buttons);if(e.violations?.length)entry.append(json(e.violations));card.append(entry);
   }
   if(result.coverage?.planned)card.append(button('Inspect coverage and image batches',()=>focus([])));
   card.append(details('Execution and evidence audit',json({stage:result.stage,reason:result.reason,
     errors:result.evidence_errors,version:result.resolved_model,attempts:result.attempts})),
     details('Report tree',json(result.reports||{})));
   host.replaceChildren(card,claimViewer);host.scrollIntoView({block:'start'});
 }
 function queueTab(body){
   const plan=study.counts,usage=study.usage;
   const p=panel('Reading plan',hint('A final reading may require many calls. Image batches, adjacent aggregation and final classification are counted separately from independent observations.'));
   if(!plan){
     p.append(hint('Main studies require locked independent reference diagnoses. Stratified quotas require their selected strata to be populated.'),freezeButton(),details('Planned selection',json(study.design)));
     body.append(p);return;
   }
   p.append(div('stats',...Object.entries(plan).map(([k,v])=>div('stat',node('span',nice(k)),node('strong',fmt(v))))),
    hint('Overlap · '+fmt(study.overlap)+' cases. Planned calls before retries · '+fmt(usage.planned_calls)+' across prepared readings. Missing plans · '+fmt(usage.missing_plans)+'.'),
    hint('Call cap · '+fmt(usage.cap)+' · Forecast cost '+fmt(usage.forecast_cost)+' · Estimated used '+fmt(usage.estimated_cost)+' · Cost cap '+fmt(usage.cost_cap)+'. No billed amount is inferred.'),
    hint('Consecutive readings of one case by one model wait at least '+study.snapshot.protocol.inference.min_interval_hours+' hours. Keep the application running or explicitly resume after restart.'));
   if(usage.missing_plans)p.append(div('callout warn','Preflight all selected cases. A recorded preparation failure becomes a technical outcome if you proceed. Investigate it before starting.'));
   if(usage.planned_calls>usage.cap)p.append(div('callout warn','The current plan exceeds the call cap. The queue will stop at the limit.'));
   const models=study.models.map(m=>m.id+' · '+m.provider+' / '+m.model).join('     ');
   p.append(hint(study.synthetic?'Offline test transport':models),
    div('row',control(study.synthetic?'Run offline exercise':'Start / resume study',async()=>{
      if(!study.synthetic&&!(await authorize()))return;
      await actReload('run',{confirmed:true,permission:study.synthetic?'':'SEND APPROVED IMAGES'})();
    },true,study.active||study.revealed||study.queue==='complete','startReadings'),
      control('Pause',actReload('pause'),false,!study.active,'pauseQueue'),control('Refresh',()=>reload())));
   const inspectBox=div('');inspectBox.id='inspection';
   const tableBox=panel('Planned observations');
   const display=div('');
   const filter=input(query,v=>{query=v;page=0;render(v);},{id:'queueFilter',placeholder:'Find case, model, view or status'});
   function render(text){
     const list=study.records.filter(r=>[r.case_id,r.model_id,r.view,r.status,r.diagnosis].join(' ').toLowerCase().includes(text.toLowerCase()));
     display.replaceChildren(pager(list,['Case / model','Mode','Diagnosis','Reference agreement','Evidence status','Technical status','Run'],r=>{
       const more=div('',r.technical_status);
       if(r.reason)more.append(hint(r.reason));
       if(r.due)more.append(hint('Due '+new Date(r.due).toLocaleString()));
       if(!r.comparable)more.append(pill('Deviation · unpaired',true));
       return [div('',r.case_id,hint(r.model_id)),div('',nice(r.view),hint('Reading '+r.repeat_index)),r.diagnosis||nice(r.status),
          study.revealed?r.reference_agreement:'Concealed',r.evidence_status||'—',more,r.current?'Running':r.revision||r.status==='technical_failure'?button('Inspect',()=>inspect(r)):'Pending'];
     }));
   }
   render(query);tableBox.append(filter,display);
   body.append(p,inspectBox,tableBox);
 }
 function reportTab(body){
   if(!study.counts){body.append(panel('Analysis',hint('First freeze the reading plan.'),freezeButton()));return;}
   const out=div(''),summary=panel('Recalculate from saved readings',hint('No provider calls. Missing outcomes and incomplete reviews remain visible. Exact-label analysis is the default.'));
   const mode=select([['','Original labels'],...study.mappings.map(m=>[m.version,'Retrospective · '+m.version])],'',()=>out.replaceChildren());
   const analyse=control('Calculate tables',async()=>{
     const r=await act('analyse',{mapping:mode.value});renderResearchTables(out,r,study.snapshot.protocol.analysis.metrics);
   },true,false,'calculate');
   summary.append(div('row',mode,analyse));
   if(!study.revealed)summary.append(div('callout warn','Reference agreement remains concealed. Use Blind review to complete the remaining tasks and disclose the reference.'));
   const mapping=div('');let entries=[];
   function addPair(){
     const a=input('',()=>{},{placeholder:'Original label'}),b=input('',()=>{},{placeholder:'Recoded label'});
     const fields=div('row',a,b);const pair={a,b};entries.push(pair);
     fields.append(button('Remove',()=>{fields.remove();entries=entries.filter(x=>x!==pair);}));mapping.append(fields);
   }
   addPair();const version=input('',()=>{},{placeholder:'Mapping version'});
   summary.append(details('Retrospective label grouping',hint('The same table is applied to reference and predicted labels. Raw values and mappings remain in the audit record.'),
     version,mapping,div('row',button('Add mapping',addPair),control('Save version',async()=>{
       if(entries.length!==new Set(entries.map(x=>x.a.value)).size)throw Error('Use one row per original label.');
       await actReload('recode',{version:version.value,table:Object.fromEntries(entries.map(x=>[x.a.value.trim(),x.b.value.trim()]))})();
     })),json(study.mappings)));
   const exp=async privateExport=>{
     if(privateExport&&!confirm('This internal archive includes image fields, registry keys, raw responses and reviewer notes. Keep it in restricted storage. Continue?'))return;
     const file=await ask(key('/export'),{private:privateExport,confirmed:privateExport,mapping:mode.value},true);
     download(file,'Pathadin-'+(study.synthetic?'synthetic-':'')+(privateExport?'private-audit':'deidentified')+'.zip');
   };
   summary.append(div('row',control('De-identified tables ↓',()=>exp(false),false,study.active,'publicDownload'),
     control('Private audit archive ↓',()=>exp(true),false,study.active,'privateDownload')),
     hint('Pause the queue before export. The private archive contains exact PNG fields and raw logs. Review any small subgroups before sharing de-identified tables.'));
   body.append(summary,out);
 }
 window.addEventListener('beforeunload',event=>{if(pending()){event.preventDefault();event.returnValue='';}});
 safe(async()=>{
   await refresh();const chosen=args.get('profile'),f=catalog.frozen.find(v=>v.hash===chosen);
   if(args.get('study'))await openStudy(args.get('study'));
   else openProfile(f?.protocol||catalog.templates.find(t=>t.id===chosen)||catalog.templates.find(t=>t.id==='custom_he')||catalog.templates[0],f);
 })();
})();
