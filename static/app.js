'use strict';
const $ = id => document.getElementById(id);
const fmtMpp = v => v == null ? 'missing' : String(Number(Number(v).toPrecision(4)));
const token = document.querySelector('meta[name="pathadinai-token"]').content;
let accountIds=[];const activities=new Map();
let config, slide, job, viewer, pollTimer, currentGeo, noticeTimer;
let slideRequest=0, geoRequest=0, previewRequest=0, pollRequest=0, maskRequest=0;
let gridLayer=null;
let previewPlanHash=null,previewBatch=0,previewSource='proposed',previewOverlays=[];
let tissueMask=null, maskCanvas=null, maskDirty=false, maskMode="pan", maskUndo=null, maskLoading=false;
function notice(text) { $('message').textContent=text; $('message').hidden=false; clearTimeout(noticeTimer); noticeTimer=setTimeout(()=>$('message').hidden=true,9000); }
function apiErrorMessage(detail,fallback='The request could not be completed.'){
  if(typeof detail==='string')return detail;
  if(Array.isArray(detail)){
    const labels={marker:'Marker on this slide',markers:'Marker list',organ:'Organ',slide_id:'Slide'};
    const messages=detail.map(error=>{
      const name=error.loc?.at(-1);
      if(name==='marker'&&['missing','string_too_short'].includes(error.type))return 'Enter the marker on this slide, for example ER, PR or HER2.';
      const field=labels[name]||(typeof name==='string'?name.replaceAll('_',' '):'Input');
      return `${field}: ${error.msg||'Please check this value.'}`;
    });
    if(messages.length)return [...new Set(messages)].join('\n');
  }
  return fallback||'The request could not be completed.';
}
async function api(path, data) {
  const r=await fetch(path,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','x-pathadinai-token':token},body:JSON.stringify(data)});
  if(!r.ok){let error;try{error=await r.json();}catch{error={detail:r.statusText};}throw Error(apiErrorMessage(error.detail,r.statusText));}
  return r.json();
}
function action(id,fn){$(id).addEventListener('click',async()=>{if(activities.has(id))return;try{setActivity(id,$(id).textContent+'…');await fn();}catch(e){notice(e.message);}finally{setActivity(id,null);}});}
function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
function addModel(provider='openai',model='') {
  const box=el('div',undefined,'model-entry');
  const row=el('div',undefined,'row');const check=document.createElement('input');check.type='checkbox';check.checked=true;check.className='enabled';check.setAttribute('aria-label','Include model');
  const select=document.createElement('select');select.setAttribute('aria-label','Model provider');
  for(const p of ['openai','anthropic','gemini']){const opt=el('option',p[0].toUpperCase()+p.slice(1));opt.value=p;select.append(opt);}select.value=provider;
  const remove=el('button','×','remove-model');remove.title='Remove model';remove.onclick=()=>box.remove();row.append(check,select,remove);
  const input=document.createElement('input');input.className='model-id';if(provider==='openai')input.setAttribute('list','accountmodels');input.value=model;input.placeholder='Exact model ID';input.setAttribute('aria-label','Exact model ID');
  const status=el('div',undefined,'key-status');const update=()=>{status.textContent=config.providers[select.value]?.configured?'● API key configured':'○ API key missing · set in .env';};select.onchange=()=>{if(select.value==='openai')input.setAttribute('list','accountmodels');else input.removeAttribute('list');update();};update();box.append(row,input,status);$('models').append(box);attachModelPicker(box);
}
function selectedModels(){return [...document.querySelectorAll('.model-entry')].filter(b=>b.querySelector('.enabled').checked).map(b=>({provider:b.querySelector('select').value,model:b.querySelector('.model-id').value.trim()}));}
// Paths stay local to the picker. A registered slide can also come from a saved run without a path.
const slidePaths=new WeakMap();
let calibrationPath='';
function setSlideInputs(path,pair=[]){
  $('path').value=path;
  $('mppx').value=pair[0]??'';
  $('mppy').value=pair[1]??'';
  calibrationPath=pair.some(Boolean)?path.trim():'';
}
function restoreSlideInputs(info){
  const path=slidePaths.get(info)||'';
  setSlideInputs(path,path&&info.mpp_source==='manual override'?info.mpp:[]);
}
for(const id of ['mppx','mppy'])$(id).addEventListener('input',()=>{calibrationPath=$('path').value.trim();});
$('path').addEventListener('input',()=>{
  if(calibrationPath&&calibrationPath!==$('path').value.trim())setSlideInputs($('path').value);
});
function manualSpacing(path){
  if(calibrationPath&&calibrationPath!==path)return null;
  const axes=[$('mppx'),$('mppy')];
  if(axes.every(a=>a.value===''&&!a.validity.badInput))return null;
  const values=axes.map(a=>Number(a.value));
  if(!values.every(v=>Number.isFinite(v)&&v>=.001&&v<=100)){
    throw Error('Enter both MPP-X and MPP-Y between 0.001 and 100 µm/px, or clear both to use slide metadata.');
  }
  return values;
}
function showISyntaxStatus(reader){
  const status=$('isyntaxstatus');
  status.hidden=!reader;
  status.replaceChildren();
  if(!reader)return;
  if(reader.available){
    status.textContent='Philips iSyntax ready · pyisyntax'+(reader.version?' '+reader.version:'');
  }else if(reader.error){
    const details=el('details');
    details.append(el('summary','Philips iSyntax unavailable'),el('p',reader.error,'hint'));
    status.append(details);
  }else status.textContent='Philips iSyntax unavailable';
}
async function refreshConfig(){
  config=await api('/api/config');
  $('registryRecovery').textContent=config.registry_warning||'';
  $('registryRecovery').hidden=!config.registry_warning;
  showISyntaxStatus(config.isyntax);
  $('systemstatus').textContent=config.openslide_error?'OpenSlide unavailable. '+config.openslide_error:'OpenSlide is ready. API keys are read from .env or environment.';
  const previous=$('history').value;
  $('history').replaceChildren(new Option('Select a saved run…',''));
  for(const r of config.runs)$('history').add(new Option(`${r.organ} · ${r.status} · ${r.created_at.slice(0,16)}`,r.id));
  $('history').value=previous;
}
function slideGeometry(info){
  const reader=info.reader||(!info.raster?'OpenSlide':null);
  const spacing=info.mpp.some(Boolean)?info.mpp.map(fmtMpp).join(' × ')+' µm/px':info.pixel_only?'Uncalibrated pixels':'Calibration missing';
  return [
    info.vendor,
    reader&&[reader,info.reader_version].filter(Boolean).join(' '),
    info.levels&&info.levels+(info.levels===1?' level':' levels'),
    info.dimensions.map(n=>n.toLocaleString()).join(' × ')+' px',
    spacing+(info.mpp_source&&!info.pixel_only?' ('+info.mpp_source+')':''),
    info.objective&&'objective '+info.objective+'×'
  ].filter(Boolean).join(' · ');
}
function activateSlide(info,path){
  ++slideRequest;++previewRequest;++geoRequest;++pollRequest;gridLayer=null;
  $('previewsummary').textContent='';$('previewstatus').textContent='Preview proposed batch';
  $('previewprev').disabled=$('previewnext').disabled=true;
  $('evidencestages').replaceChildren();
  if(path)slidePaths.set(info,path);
  restoreSlideInputs(info);
  previewPlanHash=null;previewBatch=0;$('previewimages').replaceChildren();previewOverlays=[];
  if(typeof resetCoverage==='function')resetCoverage();
  slide=info;$('slidename').textContent=info.name;$('slidebadge').textContent=info.raster?'IMAGE OPEN':'WSI OPEN';
  if(info.pixel_only){$('fieldmode').value='relative';setFieldSizes();}
  $('magnification').value='native';
  $('magnification').querySelector('[value="native"]').textContent=info.mpp.every(Boolean)?`Native · ${info.mpp.map(fmtMpp).join(' × ')} µm/px`:info.pixel_only?'Native pixels · uncalibrated':'Native · calibration missing';
  for(const option of $('magnification').options)option.disabled=Boolean(info.pixel_only&&option.value!=='native');
  $('geometry').textContent=slideGeometry(info);
  tissueMask=null;maskCanvas=null;maskDirty=false;maskUndo=null;maskMode='pan';
  maskLoading=false;
  $('usemask').checked=!job||Boolean(job.settings?.mask_revision);
  updateMaskControls();
  if(viewer)viewer.destroy();$('viewer').replaceChildren();
  if(!window.OpenSeadragon){notice('Viewer library missing. Run setup.py to restore local assets.');return;}
  viewer=OpenSeadragon({id:'viewer',tileSources:`/api/slides/${info.id}/slide.dzi`,showNavigationControl:false,showNavigator:true,navigatorPosition:'BOTTOM_RIGHT',animationTime:.4,blendTime:.1,maxZoomPixelRatio:3,visibilityRatio:.6,constrainDuringPan:true,gestureSettingsMouse:{scrollToZoom:true,clickToZoom:false},gestureSettingsTouch:{scrollToZoom:true},gestureSettingsPen:{scrollToZoom:true},gestureSettingsUnknown:{scrollToZoom:true}});
  viewer.addHandler('open',drawOverlays);installMaskBrush();if(typeof installRegionTools==='function')installRegionTools();if(typeof loadRegions==='function')loadRegions().catch(e=>notice(e.message));
  loadTissueMask(info.id,job?.settings?.mask_revision).catch(e=>notice(e.message));
  const opened=viewer;
  let warned=false;
  function warnOnce(text){
    if(warned||viewer!==opened)return;
    warned=true;
    const warning=el('strong',' · '+text);
    warning.setAttribute('role','alert');$('geometry').append(warning);
  }
  viewer.addHandler('open-failed',e=>warnOnce('Viewer could not open the slide. '+e.message));
  viewer.addHandler('tile-load-failed',()=>warnOnce('Some slide tiles failed to load. Check the original file and reopen the slide before review.'));
  if(typeof initIhcForSlide==='function'&&(typeof workflowMode==='undefined'||workflowMode==='ihc'))initIhcForSlide();
  if(typeof onWorkflowSlide==='function')onWorkflowSlide(info);
}
function rectForFeature(f){const p=f.geometry.coordinates[0];const xs=p.map(v=>v[0]),ys=p.map(v=>v[1]);return [Math.min(...xs),Math.min(...ys),Math.max(...xs)-Math.min(...xs),Math.max(...ys)-Math.min(...ys)];}
function fly(rects){if(!viewer?.world.getItemCount()||!rects.length)return;const x=Math.min(...rects.map(r=>r[0])),y=Math.min(...rects.map(r=>r[1]));const x1=Math.max(...rects.map(r=>r[0]+r[2])),y1=Math.max(...rects.map(r=>r[1]+r[3]));viewer.viewport.fitBounds(viewer.world.getItemAt(0).imageToViewportRectangle(x,y,x1-x,y1-y));}
function drawOverlays(){
  if(!viewer?.world.getItemCount())return;viewer.clearOverlays();const item=viewer.world.getItemAt(0);
  const put=(rect,cls,title)=>{const node=el('div',undefined,cls);node.title=title||'';viewer.addOverlay({element:node,location:item.imageToViewportRectangle(...rect),checkResize:false});};
  // Canvas draws large grids without creating thousands of DOM overlay nodes.
  if(job?.manifest&&($('showgrid').checked||$('showrejected').checked)){
    const [w,h]=job.manifest.slide.dimensions,grid=$('showgrid').checked,rejected=$('showrejected').checked;
    const key=[job.id,job.manifest.fingerprint,grid,rejected].join('/');
    if(gridLayer?.key!==key){
      const canvas=document.createElement('canvas'),scale=2048/Math.max(w,h);
      canvas.width=Math.max(1,Math.round(w*scale));canvas.height=Math.max(1,Math.round(h*scale));
      const ctx=canvas.getContext('2d');ctx.scale(canvas.width/w,canvas.height/h);ctx.lineWidth=1/scale;
      if(grid){ctx.strokeStyle='#327958aa';for(const t of job.manifest.tiles)ctx.strokeRect(...t.rect);}
      if(rejected){ctx.fillStyle='#88888828';for(const r of job.manifest.rejected_rects)ctx.fillRect(...r);}
      canvas.style.pointerEvents='none';gridLayer={key,canvas};
    }
    viewer.addOverlay({element:gridLayer.canvas,location:item.imageToViewportRectangle(0,0,w,h),checkResize:false});
  }
  if(maskCanvas&&$('showmask').checked){maskCanvas.style.pointerEvents='none';maskCanvas.style.opacity='0.35';viewer.addOverlay({element:maskCanvas,location:item.imageToViewportRectangle(0,0,...slide.dimensions),checkResize:false});}
  if(currentGeo){const features=currentGeo.features.filter(f=>$('overlaystage').value==='all'||f.properties.source==='final');
    // Deduplicate same-tile/source geometry for a readable overlay.
    const seen=new Set();for(const f of features){const key=f.properties.tile_id+f.properties.role;if(seen.has(key))continue;seen.add(key);put(rectForFeature(f),'region-overlay '+f.properties.role,f.properties.morphology);}}
  if(typeof drawRegions==='function')drawRegions();
  if(typeof drawCoverage==='function')drawCoverage(item);
  if(typeof drawIhcOverlay==='function')drawIhcOverlay(item);
}
async function loadGeo(){
  const index=$('overlaymodel').value,jid=job?.id,owner=viewer,request=++geoRequest;
  currentGeo=null;drawOverlays();
  if(!jid||index==='')return false;
  const data=await api(`/api/runs/${jid}/geojson/${index}`);
  if(request!==geoRequest||job?.id!==jid||owner!==viewer||$('overlaymodel').value!==index)return false;
  currentGeo=data;drawOverlays();return true;
}
function renderCards(){
  if(!job.models.length)return;
  $('reads').replaceChildren();const previous=$('overlaymodel').value;$('overlaymodel').replaceChildren(new Option('No model annotations',''));
  job.models.forEach((r,index)=>{
    const card=el('article',undefined,'card');card.append(el('div',r.key,'model-label'));
    const final=r.final;card.append(el('h3',final?final.primary_dx.replaceAll('_',' '):r.status==='failed'?'Analysis failed':r.phase||r.status));
    if(final){
      card.append(el('div',`Self-reported confidence ${Math.round(final.confidence*100)}% · ${r.latency_s||0}s`,'metrics'));
      card.append(el('p',final.explanation));
      if(final.grade)card.append(el('p','Provisional architectural grade: '+final.grade));
      if(r.flags?.length)card.append(el('p','Protocol flags: '+r.flags.join(', '),'warning'));
      for(const region of final.regions){const b=el('button',region.morphology,'region-button');b.append(el('small',region.role.toUpperCase()+' · '+region.tile_ids.join(', ')));b.onclick=async()=>{try{$('overlaymodel').value=String(index);if(!await loadGeo())return;const ids=new Set(region.tile_ids);fly(job.manifest.tiles.filter(t=>ids.has(t.id)).map(t=>t.rect));}catch(e){notice(e.message);}};card.append(b);}
      if(final.differential.length)card.append(el('p','Differential: '+final.differential.join('; ')));
      for(const e of final.count_based_estimates)card.append(el('p',`ESTIMATE — NOT A COUNT: ${e.label}: ${e.estimate}. ${e.note}`,'warning'));
      for(const f of final.requested_followups)card.append(el('p',`Requested ${f.type}: ${f.ask}\nWould resolve: ${f.would_resolve}`));
      if(final.limitations.length){const list=el('ul');for(const limit of final.limitations)list.append(el('li',limit));card.append(list);}
      if(r.usage?.length){const details=el('details');details.append(el('summary','Provider-reported usage'));details.append(el('p',JSON.stringify(r.usage,null,2)));card.append(details);}
      if(r.status==='complete'){const link=el('a','Download GeoJSON ↓');link.href=`/api/runs/${job.id}/geojson/${index}`;link.download='';card.append(link);$('overlaymodel').add(new Option(r.key,String(index)));}
    }else card.append(el('p',r.error||`${r.completed_batches||0} of ${job.manifest.batches.length} batches complete. Findings are saved as requests finish.`));
    $('reads').append(card);
  });
  if([...$('overlaymodel').options].some(o=>o.value===previous))$('overlaymodel').value=previous;
}
function renderJob(){
  const active=['queued','preparing','running'].includes(job.status);$('phase').textContent=job.status==='prepared'?'Whole slide prepared':job.status==='complete'?'Analysis complete':job.status[0].toUpperCase()+job.status.slice(1);
  $('analyze').textContent=job.manifest&&job.models.length?'Resume / analyze selected models →':'Analyze with selected models →';$('loadprepared').hidden=true;$('cancel').disabled=!active;$('prepare').disabled=active||!slide;$('analyze').disabled=active||!job.manifest||job.cache_cleared;$('additionalcontext').disabled=active;
  $('exporttiles').href=`/api/runs/${job.id}/tiles.zip`;$('exporttiles').classList.toggle('disabled',!job.manifest||job.cache_cleared);
  $('export').href=`/api/runs/${job.id}/export`;$('export').classList.remove('disabled');
  if(job.manifest){const m=job.manifest;const completed=job.models.reduce((n,r)=>n+(r.completed_calls||0),0);const total=job.estimated_calls_per_model*Math.max(1,job.models.length);
    $('progressbar').style.width=(job.models.length?100*completed/total:100)+'%';$('progresslabel').textContent=job.models.length?`${completed}/${total} reports saved (image batches + synthesis)`:`${m.tiles.length.toLocaleString()} tiles`;
    const resolution=m.context_experiment?'selected-location context views (per-image scale in manifest)':m.field_settings?`architecture ${m.field_settings.output_edge||'native'} px; ${m.field_settings.detail?'sampled native center detail':'no extra detail'}`:m.slide.pixel_only?'native pixels (uncalibrated)':m.target_mpp==='native'?`native resolution (${m.analysis_mpp.map(fmtMpp).join(' × ')} µm/px)`:`${m.target_mpp} µm/px`;
    $('coverageinfo').textContent=`${m.tiles.length.toLocaleString()} retained tiles · ${m.coverage.rejected_tiles.toLocaleString()} excluded tiles · ${m.batches.length.toLocaleString()} batches/model · ${m.coverage.retained_area_mm2==null?'Physical area not summed' :m.coverage.retained_area_mm2.toFixed(2)+' mm² retained grid area' }. All retained tiles scheduled at ${resolution}.`;
    $('fingerprint').textContent='Prepared bundle · SHA-256 '+m.fingerprint;
    if(job.models.length&&job.models.every(r=>r.status==='complete'&&r.bundle_fingerprint===m.fingerprint))$('fingerprint').textContent='✓ Identical submitted image bundle · '+m.fingerprint;
    $('callestimate').textContent=job.estimated_calls_per_model.toLocaleString();
  }else{const p=job.progress;$('progresslabel').textContent=`${p.done.toLocaleString()}/${p.total.toLocaleString()} grid positions`;$('progressbar').style.width=(100*p.done/Math.max(1,p.total))+'%';if(p.tiles_per_second)$('coverageinfo').textContent=`${p.tiles_per_second} grid positions/sec · about ${Math.ceil(p.eta_s/60)} min remaining (estimate). Selected resolution is preserved; every tile touching the reviewed mask is included when mask use is enabled.`;}
  $('agreement').textContent=job.agreement||'ANALYSIS PENDING';renderCards();
  if(typeof refreshCoverage==='function'&&$('coveragepanel').open)refreshCoverage().catch(e=>notice(e.message));
  if(job.error)notice(job.error);
  updateMaskControls();
  if(!active)drawOverlays();
  setActivity('run',active?$('phase').textContent+' · '+$('progresslabel').textContent+' · '+(job.models||[]).map(m=>m.phase||'').filter(Boolean).join(' / '):null);
}
async function poll(){
  clearTimeout(pollTimer);
  if(!job)return;
  const id=job.id,owner=viewer,request=++pollRequest,manifest=job.manifest;
  const known=manifest?.fingerprint,endpoint=`/api/runs/${id}`;
  const current=()=>pollRequest===request&&owner===viewer&&job?.id===id;
  let next;
  try{
    next=await api(known?endpoint+'?known_manifest='+encodeURIComponent(known):endpoint);
    if(!current())return;
    if(next.unchanged_manifest){
      if(known&&next.id===id&&known===next.unchanged_manifest){
        next.manifest=manifest;
        delete next.unchanged_manifest;
      }else next=await api(endpoint);
    }
    if(next.id!==id||next.unchanged_manifest)throw Error('The saved run changed. Refresh its status and try again.');
  }
  catch(e){
    if(current()){
      notice(e.message);
      if(!job.status||['queued','preparing','running'].includes(job.status))pollTimer=setTimeout(poll,4000);
    }
    return;
  }
  if(!current())return;
  job=next;renderJob();
  if(['queued','preparing','running'].includes(job.status))pollTimer=setTimeout(poll,1200);
  else await refreshConfig();
}
function resetReport(){
  clearTimeout(pollTimer);++pollRequest;job=null;currentGeo=null;setActivity('run',null);
  $('history').value='';$('loadprepared').hidden=true;$('additionalcontext').disabled=false;
  $('phase').textContent='Ready to review tissue mask';
  $('progresslabel').textContent='—';$('progressbar').style.width='0%';
  $('coverageinfo').textContent='Review and save the tissue mask before preparation.';
  $('fingerprint').textContent='Bundle fingerprint appears after preparation';
  $('callestimate').textContent='—';$('agreement').textContent='AWAITING ANALYSIS';
  $('cancel').disabled=true;$('reads').replaceChildren(el('div','Prepare the slide to start a new analysis.','read-empty'));
  $('analyze').disabled=true;$('analyze').textContent='Analyze with selected models →';
  for(const id of ['export','exporttiles']){$(id).classList.add('disabled');$(id).removeAttribute('href');}
  $('overlaymodel').replaceChildren(new Option('No model annotations',''));
}
function applyFieldSettings(f){
  $('fieldmode').value=f.mode;setFieldSizes();$('fieldsize').value=f.size;
  $('fieldoutput').value=f.output_edge;$('fielddetail').checked=f.detail;
  $('fieldoverlap').value=f.overlap||0;$('secondpass').checked=Boolean(f.second_pass);
  $('secondmag').value=String(f.second_pass||10);$('batchsize').value=f.batch_size;
  updateFieldHint();
}
function requireCleanSlide(){
  if(maskDirty||regionDirty||regionDraft.length)throw Error('Save or discard the current edits before opening another slide.');
  if(typeof workflowChanging!=='undefined'&&workflowChanging)throw Error('Wait for the workspace to finish loading.');
  if(typeof workflowMode!=='undefined'&&workflowMode==='ihc'){
    requireIhcSavedMask();
    if(ihcBusy)throw Error('Wait for the IHC operation to finish.');
  }
}
async function openSlideFile(browse=false){
  requireCleanSlide();
  const request=++slideRequest;
  const controls=['browse','open','path','mppx','mppy'].map($).filter(c=>!c.disabled);
  for(const control of controls)control.disabled=true;
  try{
    let path=$('path').value.trim();
    if(browse||!path){
      notice('Select a slide or image in the file dialog.');
      path=(await api('/api/browse',{})).path;
      $('message').hidden=true;
      if(!path)return;
    }
    const manual=manualSpacing(path);
    let info;
    try{
      info=await api('/api/slides',{path,manual_mpp:manual});
    }catch(error){
      if(request!==slideRequest)return;
      if(!slide){setSlideInputs(path,manual||[]);throw error;}
      restoreSlideInputs(slide);
      throw Error(error.message+' The previous slide remains open.');
    }
    // Keep the previous viewer and report intact until the new source is registered.
    if(request!==slideRequest)return;
    requireCleanSlide();
    $('message').hidden=true;
    if(workflowMode==='he')resetReport();else{job=null;currentGeo=null;}
    activateSlide(info,path);
    $('additionalcontext').value='';
    if(workflowMode!=='he')return;
    await refreshConfig();
    $('loadprepared').hidden=!config.runs.some(r=>r.slide_id===slide?.id&&['prepared','partial','cancelled','interrupted','complete'].includes(r.status));
  }finally{for(const control of controls)control.disabled=false;}
}
action('browse',()=>openSlideFile(true));
action('open',()=>openSlideFile());
action('addmodel',()=>addModel());
action('prepare',async()=>{if(!slide)return;if($('usemask').checked&&(!tissueMask?.reviewed||maskDirty))throw Error('Review the tissue mask and click Save reviewed mask first.');if(!previewPlanHash)throw Error('Preview proposed batch first.');const owner=viewer;const result=await api('/api/prepare',{field_settings:fieldSettings(),preview_plan_hash:previewPlanHash,slide_id:slide.id,organ:$('organ').value,additional_context:$('additionalcontext').value.trim(),menu:$('menu').value,target_mpp:$('magnification').value==='native'?'native':Number($('magnification').value),batch_size:Number($('batchsize').value),filter_blank:$('blank').checked,mask_revision:$('usemask').checked?tissueMask.revision:null});if(owner!==viewer)return;resetReport();job={id:result.id};await poll();});
function requiredAttemptCap(job,models,reuse,context){
  const planned=job.estimated_calls_per_model||0;
  if(reuse||context!==(job.additional_context||''))return Math.max(1,planned);
  const selected=new Set(models.map(m=>m.provider+':'+m.model));
  const used=(job.models||[]).filter(r=>selected.has(r.key)).map(r=>r.request_attempts||0);
  return Math.max(1,planned+Math.max(0,...used));
}
action('analyze',async()=>{
  const context=$('additionalcontext').value.trim(),reuse=$('reuse').checked;
  if(job.models?.length&&context!==(job.additional_context||'')&&!confirm('The additional information changed. Start a fresh model analysis using the prepared images? New API charges apply. Previous answers remain in exported run history.'))return;
  const models=selectedModels();
  if(!models.length||models.some(m=>!m.model))throw Error('Select models and enter each exact model ID.');
  const cap=Number($('budget').value),minimum=requiredAttemptCap(job,models,reuse,context);
  if(!Number.isInteger(cap)||cap<minimum){
    $('budgethelp').textContent=`The selected models need a cap of at least ${minimum} attempts each, including previous attempts on repeats. Allow extra for retries.`;
    $('budget').scrollIntoView({block:'center'});$('budget').focus();$('budget').select();
    throw Error('Increase the attempt cap beside the Analyze button. No new preparation is needed.');
  }
  await api(`/api/runs/${job.id}/start`,{models,max_calls:cap,max_output_tokens:8000,concurrency:$('parallel').checked?Number($('concurrency').value):1,reuse_completed:reuse,additional_context:context});
  await poll();
});
action('cancel',async()=>{await api(`/api/runs/${job.id}/cancel`,{});notice('Cancellation requested. An in-flight API request may finish and incur cost.');});
action('home',()=>viewer?.viewport.goHome());action('zoomin',()=>viewer?.viewport.zoomBy(1.5));action('zoomout',()=>viewer?.viewport.zoomBy(1/1.5));
for(const id of ['showgrid','showrejected','overlaystage'])$(id).addEventListener('change',drawOverlays);
$('overlaymodel').addEventListener('change',()=>loadGeo().catch(e=>notice(e.message)));
$('history').addEventListener('change',async()=>{const id=$('history').value,request=++slideRequest;if(!id)return;try{
  requireCleanSlide();
  const next=await api(`/api/runs/${id}`);
  if(request!==slideRequest||workflowMode!=='he')return;
  const info=await api(`/api/slides/${next.slide_id}`);
  if(request!==slideRequest||workflowMode!=='he')return;
  requireCleanSlide();resetReport();job=next;$('history').value=id;activateSlide(info);$('organ').value=job.organ;$('additionalcontext').value=job.additional_context||'';$('menu').value=job.menu;$('magnification').value=String(job.settings.target_mpp);$('batchsize').value=job.settings.batch_size;if(job.settings.field_settings)applyFieldSettings(job.settings.field_settings);$('blank').checked=job.settings.filter_blank;$('budget').value=job.max_calls_per_model||500;$('parallel').checked=(job.concurrency||1)>1;$('concurrency').value=String(job.concurrency>1?job.concurrency:4);$('reuse').checked=true;if(job.models.length){$('models').replaceChildren();for(const m of job.models)addModel(m.provider,m.model);}
  renderJob();if(['queued','preparing','running'].includes(job.status))pollTimer=setTimeout(poll,1200);
}catch(e){$('history').value=job?.id||'';notice(e.message);}});
(async()=>{try{await refreshConfig();let count=0;for(const [p,info]of Object.entries(config.providers))for(const model of info.models){addModel(p,model);count++;}if(!count&&config.runs.length){const last=await api(`/api/runs/${config.runs[0].id}`);for(const m of last.models||[])if(config.providers[m.provider]){addModel(m.provider,m.model);count++;}}if(!count){addModel('openai');}}catch(e){notice(e.message);}})();
function updateMaskControls(){
  const active=job&&['queued','preparing','running'].includes(job.status);
  const ready=Boolean(tissueMask&&maskCanvas&&!maskLoading);
  const required=$('usemask').checked;
  $('prepare').disabled=!slide||active||(required&&(!ready||maskDirty||!tissueMask.reviewed));
  $('blank').disabled=required;
  for(const id of ['maskpan','maskinclude','maskexclude','masksave'])$(id).disabled=!ready||Boolean(active);
  $('maskreset').disabled=!slide||maskLoading||Boolean(active);
  $('maskundo').disabled=!ready||!maskUndo||Boolean(active);
  $('maskreset').textContent=ready?'Redetect tissue':'Detect tissue';
  $('maskstatus').textContent=maskLoading?'Loading or saving tissue mask…':!ready?(slide?'Not detected · click Detect tissue when needed':'Open a slide first'):maskDirty?'Unsaved edits — review and save':`${tissueMask.reviewed?'Reviewed':'Automatic — review needed'} · ${(100*tissueMask.selected_fraction).toFixed(1)}% of overview pixels`;
}
async function loadTissueMask(sid,revision,regenerate=false){
  const request=++maskRequest,owner=viewer;
  const current=()=>request===maskRequest&&owner===viewer&&slide?.id===sid;
  maskLoading=true;updateMaskControls();
  try{
    let metadata;
    if(regenerate){metadata=await api(`/api/slides/${sid}/mask/generate`,{});}
    else{
      const response=await fetch(`/api/slides/${sid}/mask`+(revision?`?revision=${revision}`:''));
      if(response.status===404){if(current()){tissueMask=null;maskCanvas=null;}return;}
      else{if(!response.ok)throw Error('Could not load tissue mask');metadata=await response.json();}
    }
    const im=new Image();im.src=`/api/slides/${sid}/mask.png?revision=${metadata.revision}`;await im.decode();
    if(!current())return;
    tissueMask=metadata;maskCanvas=document.createElement('canvas');maskCanvas.id='tissue-mask-overlay';
    [maskCanvas.width,maskCanvas.height]=metadata.mask_dimensions;
    maskCanvas.getContext('2d').drawImage(im,0,0);maskDirty=false;maskUndo=null;
    setMaskMode('pan');drawOverlays();
  }finally{if(current()){maskLoading=false;updateMaskControls();}}
}
function setMaskMode(mode){
  maskMode=mode;
  if(viewer)viewer.setMouseNavEnabled(mode==='pan');
  for(const [id,m]of [['maskpan','pan'],['maskinclude','include'],['maskexclude','exclude']])$(id).classList.toggle('active-tool',m===mode);
  if(viewer)viewer.canvas.style.cursor=mode==='pan'?'':'crosshair';
}
function installMaskBrush(){
  let last=null,painting=false;
  const surface=viewer.canvas;
  function position(e){
    const rect=viewer.container.getBoundingClientRect(),item=viewer.world.getItemAt(0);
    const imagePoint=item.viewportToImageCoordinates(viewer.viewport.pointFromPixel(new OpenSeadragon.Point(e.clientX-rect.left,e.clientY-rect.top)));
    const radiusPoint=item.viewportToImageCoordinates(viewer.viewport.pointFromPixel(new OpenSeadragon.Point(e.clientX-rect.left+Number($('maskradius').value),e.clientY-rect.top)));
    return {x:imagePoint.x*maskCanvas.width/slide.dimensions[0],y:imagePoint.y*maskCanvas.height/slide.dimensions[1],radius:Math.max(1,Math.abs(radiusPoint.x-imagePoint.x)*maskCanvas.width/slide.dimensions[0])};
  }
  function paint(e){
    const point=position(e),ctx=maskCanvas.getContext('2d');
    ctx.save();ctx.globalCompositeOperation=maskMode==='exclude'?'destination-out':'source-over';ctx.fillStyle='#2aab7f';ctx.strokeStyle='#2aab7f';ctx.lineCap='round';ctx.lineJoin='round';ctx.lineWidth=point.radius*2;
    if(last){ctx.beginPath();ctx.moveTo(last.x,last.y);ctx.lineTo(point.x,point.y);ctx.stroke();}
    ctx.beginPath();ctx.arc(point.x,point.y,point.radius,0,Math.PI*2);ctx.fill();ctx.restore();
    last=point;maskDirty=true;updateMaskControls();
  }
  surface.addEventListener('pointerdown',e=>{
    if(maskMode==='pan'||!maskCanvas||e.button!==0||maskLoading||job&&['queued','preparing','running'].includes(job.status))return;
    e.preventDefault();e.stopImmediatePropagation();
    if(!maskUndo){
      maskUndo=document.createElement('canvas');
      maskUndo.width=maskCanvas.width;maskUndo.height=maskCanvas.height;
    }
    const snapshot=maskUndo.getContext('2d');
    snapshot.globalCompositeOperation='copy';snapshot.drawImage(maskCanvas,0,0);
    painting=true;last=null;surface.setPointerCapture(e.pointerId);paint(e);
  },true);
  surface.addEventListener('pointermove',e=>{if(maskMode==='pan'){painting=false;last=null;return;}if(!painting)return;e.preventDefault();e.stopImmediatePropagation();paint(e);},true);
  function finish(e){if(!painting)return;painting=false;last=null;if(surface.hasPointerCapture(e.pointerId))surface.releasePointerCapture(e.pointerId);e.preventDefault();e.stopImmediatePropagation();}
  surface.addEventListener('pointerup',finish,true);surface.addEventListener('pointercancel',finish,true);
}
action('maskpan',()=>setMaskMode('pan'));
action('maskinclude',()=>{setMaskMode('include');$('showmask').checked=true;drawOverlays();});
action('maskexclude',()=>{setMaskMode('exclude');$('showmask').checked=true;drawOverlays();});
action('masksave',async()=>{
  const sid=slide.id,owner=viewer,revision=tissueMask.revision,png_base64=maskCanvas.toDataURL('image/png').split(',')[1];
  maskLoading=true;updateMaskControls();
  try{
    const metadata=await api(`/api/slides/${sid}/mask/review`,{revision,png_base64});
    if(owner!==viewer||slide?.id!==sid)return;
    await loadTissueMask(sid,metadata.revision);notice('Reviewed mask saved. Preparation will include every tile touching it.');
  }finally{if(owner===viewer&&slide?.id===sid){maskLoading=false;updateMaskControls();}}
});
action('maskreset',()=>loadTissueMask(slide.id,null,true));
action('maskundo',()=>{
  if(!maskUndo||!maskCanvas)return;
  const ctx=maskCanvas.getContext('2d');ctx.save();ctx.globalCompositeOperation='copy';ctx.drawImage(maskUndo,0,0);ctx.restore();maskUndo=null;maskDirty=true;updateMaskControls();
});
$('usemask').addEventListener('change',updateMaskControls);
$('showmask').addEventListener('change',drawOverlays);


action('fetchmodels',async()=>{const result=await api('/api/models/openai',{});accountIds=result.models;$('accountmodels').replaceChildren(...accountIds.map(id=>new Option(id,id)));document.querySelectorAll('.model-entry').forEach(attachModelPicker);$('modelnote').textContent=`Loaded ${accountIds.length} account models. Use Choose account model below, or type an ID. Availability does not confirm image support.`;});
action('loadprepared',async()=>{const saved=config.runs.find(r=>r.slide_id===slide?.id&&['prepared','partial','cancelled','interrupted','complete'].includes(r.status));if(saved){$('history').value=saved.id;$('history').dispatchEvent(new Event('change'));}});

function fieldSettings(){return {second_pass:$('secondpass').checked?Number($('secondmag').value):null,mode:$('fieldmode').value,overlap:Number($('fieldoverlap').value),size:Number($('fieldsize').value),output_edge:Number($('fieldoutput').value),detail:$('fielddetail').checked,batch_size:Number($('batchsize').value)};}
function setFieldSizes(){const mode=$('fieldmode').value;const values=mode==='relative'?[10,25,50,100]:mode==='magnification'?[5,10,20,40]:[250,500,750,1000,1500,2000];$('fieldsize').replaceChildren(...values.map(n=>new Option(n+(mode==='relative'?'%':mode==='magnification'?'× nominal':' µm'),n)));$('fieldsize').value=mode==='relative'?'50':mode==='magnification'?'10':'500';if(mode==='magnification'&&$('fieldoutput').value==='0')$('fieldoutput').value='1024';updateFieldHint();}
function updateFieldHint(){++previewRequest;$('secondmag').disabled=!$('secondpass').checked;$('previewarchitecture').disabled=!$('secondpass').checked;previewPlanHash=null;previewBatch=0;$('previewstatus').textContent='Settings changed — preview proposed batch';const mode=$('fieldmode').value;$('fieldhint').textContent=mode==='relative'?`${$('fieldsize').value}% of each fragment's width and height (not area).`:mode==='magnification'?`Nominal ${$('fieldsize').value}×, based on scanner objective (${slide?.objective||'missing'}×). Lower magnification covers more tissue at the selected output size. Preview shows actual microns and pixels. Native detail remains optional. Broader context does not guarantee diagnostic accuracy.`:`${$('fieldsize').value} µm per side; calibrated X/Y spacing. Preview starts near the middle of the largest tissue fragment.`;}
$('fieldmode').addEventListener('change',setFieldSizes);
for(const id of ['fieldsize','fieldoutput','fielddetail','fieldoverlap','batchsize','usemask','secondpass','secondmag'])$(id).addEventListener('change',updateFieldHint);
function showBatchPreview(data,saved){
 previewBatch=data.batch_index;$('previewstatus').textContent=`${saved?'Prepared images — exact saved bytes':'Proposed images'} · batch ${previewBatch+1}/${data.batch_count}`;
 if(!saved){previewPlanHash=data.payload_ok?data.plan_hash:null;$('previewsummary').textContent=`${data.passes?.length?data.passes.map(p=>p.id+': '+p.field_count+' fields').join(' + ')+' · ':''}${data.field_count} fields · ${data.batch_count} image batches · ${data.planned_calls} proposed calls/model (preparation may split larger batches). This batch: ${(data.encoded_bytes/1e6).toFixed(1)} MB encoded. ${data.payload_ok?'':'Too large: reduce fields/request or architectural image size.'}`;}
 else $('previewsummary').textContent='These are the verified PNG bytes used by this saved run. Changing proposed settings does not change this run.';
 $('previewimages').replaceChildren();
 for(const item of data.images){const figure=el('figure');const img=new Image();img.src='data:image/png;base64,'+item.png_base64;img.alt=item.id;const f=data.fields.find(f=>f.id===item.id||f.id+'-detail'===item.id);const detail=item.id.endsWith('-detail');let text=item.id+(f?.pass?' · '+f.pass+(f.nominal_magnification?' '+f.nominal_magnification+'×':''):'');if(f){const rect=detail?f.detail_rect:f.rect;text+=` · ${rect[2]} × ${rect[3]} source px`;if(!detail&&f.physical_size_um)text+=` · ${f.physical_size_um.map(n=>n.toFixed(1)).join(' × ')} µm`;}
 const caption=el('figcaption',text);img.onload=()=>caption.append(document.createTextNode(` → sent ${img.naturalWidth} × ${img.naturalHeight} px`));img.onclick=()=>{const dialog=document.createElement('dialog');const close=el('button','Close');close.onclick=()=>{dialog.close();dialog.remove();};const full=img.cloneNode();full.style='max-width:none;width:auto';dialog.append(close,full);document.body.append(dialog);dialog.showModal();};figure.append(img,caption);$('previewimages').append(figure);}
 for(const overlay of previewOverlays)viewer?.removeOverlay(overlay);previewOverlays=[];
 const source=viewer?.world.getItemAt(0);if(source)for(const f of data.fields){for(const [rect,detail] of [[f.rect,false],...(f.detail_rect?[[f.detail_rect,true]]:[])]){const box=el('div',undefined,detail?'preview-detail':'preview-field');viewer.addOverlay({element:box,location:source.imageToViewportRectangle(...rect)});previewOverlays.push(box);}}
 if(data.fields.length)fly(data.fields.map(f=>f.rect));
 $('previewprev').disabled=previewBatch===0;$('previewnext').disabled=previewBatch>=data.batch_count-1;
}
async function previewFields(index=-1,saved=false,passId='primary'){
 const request=++previewRequest,owner=viewer,jid=job?.id;
 if(saved){
   if(!job?.manifest)throw Error('Load or prepare a run first');
   const data=await api(`/api/runs/${jid}/batch/${index}`);
   if(request!==previewRequest||owner!==viewer||jid!==job?.id)return;
   previewSource='saved';showBatchPreview(data,true);return;
 }
 if(!slide)throw Error('Open an image first');if($('usemask').checked&&(!tissueMask?.reviewed||maskDirty))throw Error('Save the reviewed mask first');previewSource='proposed';$('previewstatus').textContent='Rendering exact model inputs…';
 const data=await api('/api/v2/preview',{slide_id:slide.id,field_settings:fieldSettings(),mask_revision:$('usemask').checked?tissueMask.revision:null,batch_index:index,pass_id:passId});if(request===previewRequest&&owner===viewer)showBatchPreview(data,false);
}
action('previewarchitecture',()=>previewFields(-1,false,'architecture'));$('previewarchitecture').disabled=true;action('previewfields',()=>previewFields());action('previewsaved',()=>previewFields(0,true));action('previewprev',()=>previewFields(Math.max(0,previewBatch-1),previewSource==='saved'));action('previewnext',()=>previewFields(previewBatch+1,previewSource==='saved'));

action('repairbatches',async()=>{if(!job?.manifest)throw Error('Load the saved run first');if(['queued','preparing','running'].includes(job.status))throw Error('Stop the active run first');notice('Copying prepared images and checking every batch…');const result=await api(`/api/runs/${job.id}/repair-batches`,{});await refreshConfig();$('history').value=result.id;$('history').dispatchEvent(new Event('change'));notice(`New run has ${result.batch_count} safe batches. Keep Reuse completed batches checked; unchanged requests can be reused.`);});

function setActivity(key,message){if(message)activities.set(key,message);else activities.delete(key);$('activity').hidden=!activities.size;$('activity').textContent=[...activities.values()].join(' · ');}
function attachModelPicker(box){let picker=box.querySelector('.account-picker');if(!picker){picker=document.createElement('select');picker.className='account-picker';picker.setAttribute('aria-label','Choose account model');box.querySelector('.model-id').before(picker);picker.onchange=()=>{if(picker.value)box.querySelector('.model-id').value=picker.value;};box.querySelector('select').addEventListener('change',()=>attachModelPicker(box));}picker.hidden=box.querySelector('select').value!=='openai';picker.replaceChildren(new Option(accountIds.length?'Choose account model…':'Refresh model list to choose…',''),...accountIds.map(id=>new Option(id,id)));}
action('cacheinspect',async()=>{const data=await api('/api/cache');$('cachenote').textContent=data.note;$('cachelist').replaceChildren();for(const r of data.runs){const row=el('div',undefined,'cache-row');const button=el('button',`Clear ${(r.bytes/1e6).toFixed(1)} MB`);row.append(el('p',`${r.organ} · ${r.status} · ${r.id.slice(0,8)} · ${r.files} images`),button);button.onclick=async()=>{if(!confirm(`Remove ${r.files} cached images (${(r.bytes/1e6).toFixed(1)} MB) from run ${r.id.slice(0,8)}? Reports stay available. Resuming and tile export will require a new preparation.`))return;button.disabled=true;try{await api('/api/cache/clear',{run_id:r.id,snapshot:r.snapshot});row.remove();if(job?.id===r.id){job.cache_cleared=true;renderJob();}notice('Image cache cleared; reports preserved.');}catch(e){notice(e.message);button.disabled=false;}};$('cachelist').append(row);}if(!data.runs.length)$('cachelist').textContent='No removable image caches.';});


// The profile launcher never changes legacy Open/Uterine settings or schedules an analysis.
document.addEventListener('DOMContentLoaded',()=>{
  const choice=$('heProtocolChoice'),launch=$('heProtocolOpen'),hint=$('heProtocolNote');
  const params=new URLSearchParams(location.search);
  const maskReview=params.has('he_slide');
  const sid=maskReview?params.get('he_slide'):params.get('slide');
  if(params.has('open_failed'))notice('The selected slide could not be opened. Check the file and reader status, then use the slide picker to try again.');
  let loading=false;
  function explain(){
    launch.textContent=choice.value?'Open selected profile ↗':'Open Protocols ↗';
    hint.textContent=choice.value?'Use this button for the protocol run. Controls below still apply to legacy analysis.':
      'Open and Uterine analyses run here. Research profiles run in the Protocols workspace.';
  }
  async function catalog(){
    if(loading||workflowMode!=='he')return;
    loading=true;
    try{
      const response=await fetch('/api/he/catalog',{headers:{'x-pathadinai-token':token},cache:'no-store'});
      if(!response.ok)throw Error('Profile library unavailable.');
      const {templates,frozen}=await response.json();
      const last=choice.value;
      choice.replaceChildren(new Option('Legacy • Open / Uterine',''));
      for(const p of templates)choice.add(new Option('Template · '+p.name,p.id));
      for(const item of frozen)choice.add(new Option('Frozen · '+item.protocol.name+' · '+item.protocol.version,item.hash));
      if([...choice.options].some(o=>o.value===last))choice.value=last;
      explain();
    }catch{
      hint.textContent='Profile list unavailable. Open Protocols to retry or continue with legacy settings.';
    }finally{loading=false;}
  }
  choice.onchange=explain;
  launch.onclick=()=>{
    if(workflowMode!=='he')return;
    if(maskDirty||maskLoading){notice('Finish saving the reviewed mask before opening Protocols.');return;}
    const url=new URL('/protocols',location.href);
    if(slide?.id)url.searchParams.set('slide',slide.id);
    if(choice.value)url.searchParams.set('profile',choice.value);
    window.open(url.href,'_blank','noopener');
  };
  $('hejump').addEventListener('click',()=>setTimeout(catalog,0));
  window.addEventListener('focus',catalog);
  catalog();
  if(!sid)return;
  // A local launcher or Protocols can open a registered slide by its ID.
  (async()=>{
    if(!/^[a-f0-9]{32}$/.test(sid))throw Error('Invalid registered slide ID.');
    if(workflowMode!=='he')await setWorkflow('he');
    const info=await api('/api/slides/'+sid);
    if(info.id!==sid||workflowMode!=='he'||slide||activities.has('open')||activities.has('browse'))return;
    activateSlide(info);
    if(!maskReview)return;
    const panel=document.querySelector('.mask-panel');
    panel.open=true;panel.scrollIntoView({block:'nearest'});
    notice('Review the tissue boundary and save the mask. Then return to your study in Protocols.');
  })().catch(err=>notice(err.message));
});
