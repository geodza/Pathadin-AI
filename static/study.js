'use strict';
const $=id=>document.getElementById(id),token=document.querySelector('meta[name=pathadinai-token]').content;
let study=null,timer=null,previewURL=null,previewSeq=0,studySeq=0,regionsSeq=0,busy=false;
const el=(tag,text)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;return e;};
function message(text,error=false){$('message').textContent=text;$('message').classList.toggle('error',error);}
async function api(path,body,blob=false){const r=await fetch(path,{method:body===undefined?'GET':'POST',headers:{'content-type':'application/json','x-pathadinai-token':token},body:body===undefined?undefined:JSON.stringify(body)});if(!r.ok){let e;try{e=await r.json();}catch{e={detail:r.statusText};}throw Error(typeof e.detail==='string'?e.detail:JSON.stringify(e.detail));}return blob?r.blob():r.json();}
async function action(fn,label){if(busy)return;busy=true;const text=label||'Working…';message(text);try{await fn();if($('message').textContent===text)message('Ready.');}catch(e){message(e.message,true);}finally{busy=false;}}
function bind(id,fn,label){$(id).onclick=()=>action(fn,label);}
async function download(path,name){const blob=await api(path,undefined,true),url=URL.createObjectURL(blob),a=el('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1500);}
async function loadList(){const rows=await api('/api/studies');$('studies').replaceChildren(new Option('Select a study…',''),...rows.map(s=>new Option(`${s.name} · ${s.role} · ${s.fields} fields`,s.id)));if(study)$('studies').value=study.id;}
function clearPreview(){
 ++previewSeq;
 if(previewURL)URL.revokeObjectURL(previewURL);
 previewURL=null;$('field-preview').removeAttribute('src');$('field-preview').dataset.fid='';
 $('field-status').textContent=$('field-info').textContent='';$('exclude').disabled=true;
}
async function loadStudy(id){
 clearTimeout(timer);
 const seq=++studySeq,next=await api('/api/studies/'+id);
 if(seq!==studySeq)return;
 if(study?.id!==id){
   clearPreview();$('comparison').replaceChildren();$('eligible-confirmed').checked=false;
   $('attempts').value=Math.max(1,Math.ceil(next.calls.filter(c=>c.status==='pending').length*1.2));
 }
 study=next;render();
 if(study.run_status==='running')timer=setTimeout(()=>loadStudy(id).catch(e=>message(e.message,true)),2000);
}
async function refresh(){await loadList();if(study)await loadStudy(study.id);}
function path(suffix=''){if(!study)throw Error('Create or select a study first');return '/api/studies/'+study.id+suffix;}
function settings(){return {name:$('name').value,dataset_role:$('dataset-role').value,seed:Number($('seed').value),units:$('units').value,width:Number($('width').value),height:Number($('height').value),output_edge:Number($('edge').value),patient_marker_cap:Number($('quota').value),eligibility:$('eligibility').value,exclusions:$('exclusions').value,primary_endpoint:$('endpoint').value,instructions:$('instructions').value,ethics_note:$('ethics').value,her2_zero_plus:$('zero-plus').checked};}
function modelRow(value={provider:'openai',model:''}){const row=el('div');row.className='row';const provider=el('select');for(const p of ['openai','anthropic','gemini'])provider.add(new Option(p,p));provider.value=value.provider;provider.setAttribute('aria-label','Provider');const name=el('input');name.className='model-name';name.placeholder='Exact image-capable model ID';name.value=value.model;name.setAttribute('list','model-list');name.setAttribute('aria-label','Exact model ID');const inp=el('input'),out=el('input');for(const [e,title,v]of [[inp,'Input USD / 1M tokens',value.input_price],[out,'Output USD / 1M tokens',value.output_price]]){e.type='number';e.min='0';e.step='any';e.placeholder=title;e.title=title;e.className='price';e.value=v??'';e.setAttribute('aria-label',title);}const del=el('button','Remove');del.onclick=()=>{row.remove();plan();};row.append(provider,name,inp,out,del);$('models').append(row);row.addEventListener('input',plan);}
function choices(){return [...$('models').children].map(r=>{const [p,n,i,o]=r.querySelectorAll('select,input');return {provider:p.value,model:n.value.trim(),input_price:i.value===''?null:Number(i.value),output_price:o.value===''?null:Number(o.value)};});}
function plan(){const n=study?.fields.filter(f=>!f.excluded).length||0;$('plan-count').textContent=`${n} fields × ${$('models').children.length} models × ${$('repeats').value} repeats = ${n*$('models').children.length*Number($('repeats').value)} planned responses, plus transport retries. Prices are optional user-supplied estimates.`;}
async function slides(){const c=await api('/api/config'),old=$('slides').value;$('slides').replaceChildren(new Option('Select an opened slide…',''),...c.slides.map(s=>new Option(s.name,s.id)));$('slides').value=old;await regions();}
async function regions(){const id=$('slides').value,seq=++regionsSeq;$('regions').replaceChildren();$('eligible-confirmed').checked=false;
 if(!id)return;const r=await api('/api/slides/'+id+'/regions');
 if(seq!==regionsSeq||id!==$('slides').value)return;
 for(const region of r.regions.filter(r=>['tumour','tissue','hotspot'].includes(r.kind))){const l=el('label'),c=el('input');c.type='checkbox';c.value=region.id;l.append(c,document.createTextNode(' '+region.name));$('regions').append(l);}if(!$('regions').children.length)$('regions').textContent='No eligible saved polygons. Draw and save regions in the IHC workspace, then refresh.';}
async function preview(){
 clearPreview();const seq=previewSeq,f=study?.fields.find(f=>f.id===$('fields').value);
 if(!f)return;
 $('field-preview').dataset.fid=f.id;
 const blob=await api(path('/fields/'+f.id+'.png'),undefined,true);
 if(seq!==previewSeq||$('fields').value!==f.id)return;
 previewURL=URL.createObjectURL(blob);$('field-preview').src=previewURL;$('field-info').textContent=`${f.pixels.join(' × ')} px · ${f.physical_um?f.physical_um.map(v=>v.toFixed(1)).join(' × ')+' µm':'Uncalibrated pixels'} · ${f.marker}`;$('field-status').textContent=f.excluded?'Excluded: '+f.exclusion_reason:'Retained';$('exclude').disabled=study.frozen||f.excluded;}
function render(){const s=study;$('study-body').hidden=!s;$('progress').hidden=!s;if(!s)return;$('create-panel').open=false;const done=s.calls.filter(c=>!['pending','running'].includes(c.status)).length;$('progress-title').textContent=`${s.settings.name} · ${s.settings.dataset_role} · ${s.frozen?'Frozen dataset':'Dataset draft'}`;$('progress-bar').max=Math.max(1,s.calls.length);$('progress-bar').value=done;$('progress-note').textContent=`${s.fields.filter(f=>!f.excluded).length} retained fields · ${done}/${s.calls.length} responses saved · ${s.run_status} · Reference ${s.reference_locked?'locked':'pending'}`;
  $('saved-settings').replaceChildren(el('p',`${s.settings.width} × ${s.settings.height} ${s.settings.units} · ${s.settings.output_edge||'Native'} output edge · Seed ${s.settings.seed} · Maximum ${s.settings.patient_marker_cap} fields / patient / marker`),el('p','Eligibility: '+s.settings.eligibility),el('p','Exclusions: '+s.settings.exclusions),el('p','Primary endpoints: '+s.settings.primary_endpoint),el('p','Assessment instructions: '+(s.settings.instructions||'None')));
  const errors={};for(const c of s.calls)if(c.error_kind)errors[c.error_kind]=(errors[c.error_kind]||0)+1;$('run-errors').textContent=Object.entries(errors).map(([k,n])=>`${n} ${k.replaceAll('_',' ')}`).join(' · ');
  const old=$('fields').value;$('fields').replaceChildren(...s.fields.map((f,i)=>new Option(`${i+1}. ${f.marker} · ${f.patient_id}${f.excluded?' · excluded':''}`,f.id)));if(s.fields.some(f=>f.id===old))$('fields').value=old;
  for(const id of ['sample','freeze'])$(id).disabled=s.frozen;for(const id of ['add-reader','lock-reference'])$(id).disabled=!s.frozen||s.reference_locked;
  $('start').disabled=!s.frozen||s.run_status==='running'||!s.calls.some(c=>c.status==='pending');$('pause').disabled=s.run_status!=='running';$('compare').disabled=$('export').disabled=!s.reference_locked;
  if(s.frozen){$('frozen-info').hidden=false;$('frozen-info').textContent=`Dataset SHA-256: ${s.fingerprint}\n${s.experiment.models.map(m=>m.provider+':'+m.model).join('\n')}\n${s.experiment.repeats} independent repeat(s). ${s.experiment.max_output_tokens} output tokens maximum.`;$('models').replaceChildren();s.experiment.models.forEach(modelRow);$('repeats').value=s.experiment.repeats;$('output-tokens').value=s.experiment.max_output_tokens;}
  else $('frozen-info').hidden=true;
  for(const e of $('models').querySelectorAll('input,select,button'))e.disabled=s.frozen;for(const id of ['add-model','refresh-models','repeats','output-tokens','freeze-confirmed'])$(id).disabled=s.frozen;
  $('readers').replaceChildren();for(const r of s.readers){const line=el('p',`${r.label} · ${r.role} · ${r.locked}/${s.fields.filter(f=>!f.excluded).length} locked `),b=el('button','Download reader ZIP');b.disabled=r.role==='adjudicator'&&!s.references_complete;b.onclick=()=>action(()=>download(path('/readers/'+r.id+'/package'),`Pathadin-${r.label.replace(/[^a-zA-Z0-9-]/g,'_')}.zip`),'Building blinded reader package…');line.append(b);$('readers').append(line);}
  $('reference-state').textContent=s.reference_locked?'Reference locked. Model comparisons are now available.':s.references_complete?'Independent readings complete. Resolve disagreements with an adjudicator, then lock the reference.':'Waiting for at least two complete independent readings.';
  plan();if($('field-preview').dataset.fid!==$('fields').value){$('field-preview').dataset.fid=$('fields').value;preview().catch(e=>message(e.message,true));}}
bind('create',async()=>{study=await api('/api/studies',settings());await refresh();await slides();message('Study created. Add eligible fields.');});
bind('new-study',async()=>{++studySeq;study=null;clearTimeout(timer);clearPreview();$('comparison').replaceChildren();$('eligible-confirmed').checked=false;$('study-body').hidden=true;$('progress').hidden=true;$('create-panel').open=true;$('studies').value='';message('Define a new study. Existing studies stay saved.');});
bind('refresh',async()=>{await refresh();message('Study refreshed.');});$('studies').onchange=()=>{
 if(busy||!$('studies').value){$('studies').value=study?.id||'';return;}
 action(async()=>{try{await loadStudy($('studies').value);await slides();message('Study loaded.');}
 finally{$('studies').value=study?.id||'';}});
};
bind('refresh-slides',slides);$('slides').onchange=()=>regions().catch(e=>message(e.message,true));$('fields').onchange=()=>preview().catch(e=>message(e.message,true));$('repeats').onchange=plan;
bind('sample',async()=>{study=await api(path('/sample'),{slide_id:$('slides').value,patient_id:$('patient').value,case_id:$('case').value,marker:$('marker').value,organ:$('organ').value,stratum:$('stratum').value,count:Number($('sample-count').value),region_ids:[...$('regions').querySelectorAll('input:checked')].map(e=>e.value),eligibility_confirmed:$('eligible-confirmed').checked});await refresh();message('Fields saved. Review the exact exported images before freezing.');},'Sampling eligible fields and saving exact images…');
bind('exclude',async()=>{study=await api(path('/fields/'+$('fields').value+'/exclude'),{reason:$('exclude-reason').value,replace:$('replace-field').checked});$('exclude-reason').value='';clearPreview();await refresh();message('Exclusion recorded. Replacement, if requested, follows the original random sequence.');});
bind('add-model',async()=>modelRow());bind('refresh-models',async()=>{const r=await api('/api/models/openai',{});$('model-list').replaceChildren(...r.models.map(id=>new Option(id,id)));$('model-note').textContent='Account IDs loaded. Confirm image input and structured-output support for the model you select.';});
bind('freeze',async()=>{study=await api(path('/freeze'),{models:choices(),repeats:Number($('repeats').value),max_output_tokens:Number($('output-tokens').value),confirmed:$('freeze-confirmed').checked});$('attempts').value=Math.ceil(study.calls.length*1.2);await refresh();$('readers-panel').open=true;message('Dataset and protocol frozen. Add the independent readers.');});
bind('add-reader',async()=>{await api(path('/readers'),{label:$('reader-name').value,role:$('reader-role').value});$('reader-name').value='';await refresh();message('Reader added. Download their individual package.');});
$('import-reader').onchange=()=>action(async()=>{const f=$('import-reader').files[0];if(!f)return;await api(path('/import'),{packet:JSON.parse(await f.text())});$('import-reader').value='';await refresh();message('Locked readings imported. Unlocked drafts remain in the reader backup.');});
bind('lock-reference',async()=>{await api(path('/lock-reference'),{});await refresh();message('Expert reference locked. Model answers can now be revealed.');});
bind('start',async()=>{await api(path('/start'),{max_attempts:Number($('attempts').value),concurrency:Number($('concurrency').value)});await refresh();message('Model requests started. You can continue independent reading.');});bind('pause',async()=>{await api(path('/pause'),{});message('Pause requested. Active responses will be saved.');});
bind('compare',async()=>{const c=await api(path('/comparison'));$('comparison').replaceChildren();const table=el('table'),head=el('tr');for(const title of ['Model / measurement / repeat','Valid / planned','Main result','95% patient-cluster CI','Failures / abstentions'])head.append(el('th',title));table.append(head);for(const r of c.summary){const tr=el('tr'),val=r.marker==='HER2'?r.exact_agreement:r.mae_pp,ci=r.marker==='HER2'?r.agreement_ci95:r.mae_ci95;for(const v of [`${r.model} · ${r.marker} · ${r.repeat}`,`${r.valid_pairs}/${r.planned}`,val==null?'—':(r.marker==='HER2'?(val*100).toFixed(1)+'% agreement':val.toFixed(2)+' pp MAE'),ci?ci.map(v=>(r.marker==='HER2'?v*100:v).toFixed(2)).join(' to '):'Insufficient patients',`${r.failed} / ${r.model_unassessable}`])tr.append(el('td',v));table.append(tr);}$('comparison').append(table,el('p',c.method));const d=el('details');d.append(el('summary','Detailed statistics, paired comparisons and repeatability'),el('pre',JSON.stringify({...c,rows:undefined},null,2)));$('comparison').append(d);message('Comparison loaded. Missing or invalid outputs remain visible in the denominators.');});
bind('export',()=>download(path('/export'),'Pathadin-study.zip'),'Building complete study export…');
modelRow();loadList().then(slides).catch(e=>message(e.message,true));
