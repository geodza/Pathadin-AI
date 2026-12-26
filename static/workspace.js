'use strict';
let regionData={revision:null,regions:[]},regionMode='pan',regionDraft=[],regionDirty=false,regionOverlay=null,contextExperiment=null,contextPoll=null;
let regionHandles=[],regionRequest=0,regionEdit=0,regionSaving=false,contextRequest=0;
const selectedRegion=()=>regionData.regions.find(r=>r.id===$('regionlist').value);
const regionColors={normal:'#24956c',tumour:'#dc4761',hotspot:'#ed9a25',artifact:'#8a7b8d',tissue:'#387dcc',exclusion:'#333333'};
function dirtyRegions(){++regionEdit;regionDirty=true;$('regionmeasure').textContent='Measurements pending — save edits to recalculate.';$('regionstatus').textContent='Unsaved edits — Save regions to measure or compare';}
async function loadRegions(){
 if(!slide)return;
 if(regionSaving)throw Error('Wait until your regions have finished saving.');
 const sid=slide.id,owner=viewer,request=++regionRequest,edit=regionEdit;
 const data=await api(`/api/slides/${sid}/regions`);
 if(slide?.id!==sid||owner!==viewer||request!==regionRequest)return;
 if(regionEdit!==edit||regionDraft.length)throw Error('Your edits were kept. Reload saved regions to discard them.');
 if(workflowMode==='ihc')setIhcRegions(data);
 regionData=data;regionDirty=false;regionDraft=[];regionMode='pan';updateRegionList();displayMeasurements();drawRegions();
 $('referencedx').value=data.reference_diagnosis||'';$('referencenote').value=data.reference_note||'';$('regionexport').href=`/api/slides/${sid}/regions.geojson`;$('regionexport').classList.remove('disabled');
 resetContext();if(workflowMode==='he')await contextHistory();
}
function updateRegionList(id){const old=id||$('regionlist').value;$('regionlist').replaceChildren(...regionData.regions.map(r=>new Option(`${r.name} · ${r.kind}`,r.id)));if(regionData.regions.some(r=>r.id===old))$('regionlist').value=old;const r=selectedRegion();if(r){$('regionname').value=r.name;$('regionkind').value=r.kind;}}
function displayMeasurements(){const m=regionData.measurements;if(!m){$('regionmeasure').textContent='Save regions to calculate measurements.';return;}const area=(px,mm)=>mm==null?`${px.toFixed(1)} px² (uncalibrated)`:`${mm.toFixed(4)} mm²`;const selected=m.individual_areas?.find(a=>a.id===$('regionlist').value);$('regionmeasure').textContent=(selected?`Selected polygon (gross): ${area(selected.area_px2,selected.area_mm2)}. `:'')+`Tumour union minus exclusions: ${area(m.tumour_area_px2,m.tumour_area_mm2)}. Tissue denominator: ${area(m.tissue_area_px2,m.tissue_area_mm2)}. Tumour area within tissue: ${m.tumour_area_percent==null?'Define a tissue boundary to calculate percentage':m.tumour_area_percent.toFixed(2)+'%'}. Area percentage is not tumour-cell percentage.`;$('regionstatus').textContent='Saved · overlaps counted once';}
function drawRegions(){
 if(!viewer?.world.getItemCount())return;if(regionOverlay)viewer.removeOverlay(regionOverlay);for(const dot of regionHandles)viewer.removeOverlay(dot);regionHandles=[];const ns='http://www.w3.org/2000/svg';const svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox',`0 0 ${slide.dimensions.join(' ')}`);svg.setAttribute('width','100%');svg.setAttribute('height','100%');svg.style.pointerEvents='none';
 for(const r of [...regionData.regions,...(regionDraft.length?[{id:'draft',points:regionDraft,kind:'hotspot'}]:[])]){const p=document.createElementNS(ns,r.id==='draft'?'polyline':'polygon');p.setAttribute('points',r.points.map(p=>p.join(',')).join(' '));p.setAttribute('fill',r.id==='draft'?'none':regionColors[r.kind]+'22');p.setAttribute('stroke',regionColors[r.kind]);p.setAttribute('stroke-width',r.id===$('regionlist').value?'3':'2');p.setAttribute('vector-effect','non-scaling-stroke');svg.append(p);}
 regionOverlay=svg;viewer.addOverlay({element:svg,location:viewer.world.getItemAt(0).imageToViewportRectangle(0,0,...slide.dimensions),checkResize:false});
 const selected=selectedRegion();if(selected&&regionMode==='edit')for(const pt of selected.points){const dot=document.createElement('div');dot.className='region-handle';dot.style.cssText='width:8px;height:8px;border:1.5px solid #285a45;background:white;border-radius:50%;pointer-events:none';viewer.addOverlay({element:dot,location:viewer.world.getItemAt(0).imageToViewportCoordinates(...pt),placement:OpenSeadragon.Placement.CENTER,checkResize:false});regionHandles.push(dot);}
}
async function finishRegion(points){if(!slide)throw Error('Open an image first');if(points.length<3)throw Error('At least three points are required');if(regionData.regions.length>=40)throw Error('This workspace already has 40 regions. Remove an unused region first.');if(regionData.regions.reduce((n,r)=>n+r.points.length,0)+points.length>1024)throw Error('This workspace has too many polygon vertices. Remove an unused region first.');const r={id:crypto.randomUUID(),name:$('regionname').value.trim()||'Region',kind:$('regionkind').value,points};regionData.regions.push(r);regionDraft=[];regionMode='pan';viewer.setMouseNavEnabled(true);updateRegionList(r.id);dirtyRegions();drawRegions();if(typeof useIhcArea==='function')await useIhcArea(r);}
function restoreSlideNavigation(){
 regionMode='pan';regionDraft=[];
 if(typeof regionPresetActive!=='undefined')regionPresetActive=null;
 setMaskMode('pan');viewer?.setMouseNavEnabled(true);drawRegions();
 if(typeof updateRegionPresetControls==='function')updateRegionPresetControls();
}
function requireRegionDrawingAllowed(){
 if(typeof workflowMode!=='undefined'&&workflowMode==='ihc'&&(ihcBusy||ihcRun?.status==='running'))throw Error('Stop the current IHC operation before changing its counting area.');
}
function resetContext(){
 ++contextRequest;contextExperiment=null;clearTimeout(contextPoll);setActivity('context',null);
 $('contextresults').replaceChildren();$('contextimages').replaceChildren();
 $('contexthistory').replaceChildren();$('contextstatus').textContent='';
 $('contextrun').disabled=$('contextcancel').disabled=true;
}
function installRegionTools(){
 ++regionRequest;regionDirty=false;
 regionData={revision:null,regions:[]};regionDraft=[];regionOverlay=null;regionHandles=[];regionMode='pan';let dragging=-1;
 $('regionlist').replaceChildren();$('referencedx').value=$('referencenote').value='';
 $('regionexport').classList.add('disabled');$('regionexport').removeAttribute('href');
 $('regionmeasure').textContent='';$('regionstatus').textContent='Loading saved regions…';
 resetContext();
 const pos=e=>{const b=viewer.container.getBoundingClientRect();const p=viewer.world.getItemAt(0).viewportToImageCoordinates(viewer.viewport.pointFromPixel(new OpenSeadragon.Point(e.clientX-b.left,e.clientY-b.top)));return [Math.max(0,Math.min(slide.dimensions[0],p.x)),Math.max(0,Math.min(slide.dimensions[1],p.y))];};
 const surface=viewer.canvas;
 surface.addEventListener('pointerdown',e=>{if(regionMode==='pan'||!viewer.world.getItemCount()||e.button!==0)return;e.preventDefault();e.stopImmediatePropagation();const p=pos(e);if(regionMode==='preset'){placeRegionPreset(p).catch(err=>notice(err.message));}else if(regionMode==='draw'){regionDraft.push(p);drawRegions();}else{const r=selectedRegion();if(!r)return;const b=viewer.container.getBoundingClientRect();dragging=r.points.findIndex(pt=>{const pixel=viewer.viewport.pixelFromPoint(viewer.world.getItemAt(0).imageToViewportCoordinates(...pt));return Math.hypot(pixel.x-(e.clientX-b.left),pixel.y-(e.clientY-b.top))<15;});if(dragging>=0)surface.setPointerCapture(e.pointerId);}},true);
 surface.addEventListener('pointermove',e=>{if(regionMode==='pan'){dragging=-1;return;}if(regionMode==='preset'){previewRegionPreset(pos(e));return;}if(dragging<0)return;e.preventDefault();e.stopImmediatePropagation();selectedRegion().points[dragging]=pos(e);dirtyRegions();drawRegions();},true);
 const stop=e=>{if(dragging>=0){dragging=-1;if(surface.hasPointerCapture(e.pointerId))surface.releasePointerCapture(e.pointerId);}};surface.addEventListener('pointerup',stop,true);surface.addEventListener('pointercancel',stop,true);
}
action('regiondraw',()=>{if(!slide)throw Error('Open an image first');requireRegionDrawingAllowed();setMaskMode('pan');regionMode='draw';regionDraft=[];viewer.setMouseNavEnabled(false);$('regionstatus').textContent='Click polygon vertices on the image, then Finish polygon. Esc or Pan / zoom stops drawing.';});
action('regionfinish',()=>finishRegion(regionDraft));action('regionundo',()=>{regionDraft.pop();drawRegions();});
action('regionpan',restoreSlideNavigation);
action('ihcviewerpan',restoreSlideNavigation);
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&regionMode!=='pan')restoreSlideNavigation();});
action('regionedit',()=>{if(!selectedRegion())throw Error('Select a region');requireRegionDrawingAllowed();setMaskMode('pan');regionMode='edit';viewer.setMouseNavEnabled(false);$('regionstatus').textContent='Drag a polygon corner to edit; Save regions when finished';drawRegions();});
action('regionviewport',()=>{if(!viewer?.world.getItemCount())throw Error('Open an image first');requireRegionDrawingAllowed();const r=viewer.world.getItemAt(0).viewportToImageRectangle(viewer.viewport.getBounds(true));const x=Math.max(0,r.x),y=Math.max(0,r.y),right=Math.min(slide.dimensions[0],r.x+r.width),bottom=Math.min(slide.dimensions[1],r.y+r.height);return finishRegion([[x,y],[right,y],[right,bottom],[x,bottom]]);});
action('regiondelete',()=>{regionData.regions=regionData.regions.filter(r=>r.id!==$('regionlist').value);updateRegionList();dirtyRegions();drawRegions();});
action('regionreload',()=>loadRegions());
async function saveRegions(){
 if(!slide)throw Error('Open an image first');
 if(regionSaving)throw Error('Wait until your regions have finished saving.');
 const owner=viewer,edit=regionEdit;
 regionSaving=true;++regionRequest;
 try{
   const data=await api(`/api/slides/${slide.id}/regions`,{revision:regionData.revision,regions:regionData.regions,reference_diagnosis:$('referencedx').value,reference_note:$('referencenote').value});
   if(owner!==viewer)throw Error('The previous slide was saved.');
   if(edit!==regionEdit){
     regionData.revision=data.revision;
     throw Error('New edits remain unsaved. Save regions again to include them.');
   }
   regionData=data;regionDirty=false;displayMeasurements();drawRegions();
   if(workflowMode==='ihc')setIhcRegions(data);
 }finally{regionSaving=false;}
}
action('regionsave',async()=>{await saveRegions();restoreSlideNavigation();});
$('regionlist').onchange=()=>{updateRegionList();if(!regionDirty)displayMeasurements();drawRegions();const r=selectedRegion();if(r){const xs=r.points.map(p=>p[0]),ys=r.points.map(p=>p[1]);fly([[Math.min(...xs),Math.min(...ys),Math.max(...xs)-Math.min(...xs),Math.max(...ys)-Math.min(...ys)]]);}};
for(const id of ['regionname','regionkind'])$(id).addEventListener('change',()=>{const r=selectedRegion();if(r){r.name=$('regionname').value.trim()||'Region';r.kind=$('regionkind').value;dirtyRegions();updateRegionList(r.id);drawRegions();}});
for(const id of ['referencedx','referencenote'])$(id).addEventListener('input',dirtyRegions);
async function contextHistory(){if(!slide)return;const owner=viewer;const rows=await api(`/api/context?sid=${slide.id}`);if(owner!==viewer)return;$('contexthistory').replaceChildren(new Option('Select comparison…',''),...rows.map(r=>new Option(`${r.organ} · ${r.runs.length} conditions · ${r.id.slice(0,8)}`,r.id)));if(contextExperiment)$('contexthistory').value=contextExperiment.id;}
async function showContextImages(){
 const owner=viewer,experiment=contextExperiment;
 $('contextimages').replaceChildren();$('contextrun').disabled=true;
 for(const r of experiment.runs){const data=await api(`/api/runs/${r.run_id}/batch/0`);
 if(owner!==viewer||experiment!==contextExperiment)return false;
 for(const im of data.images){const f=data.fields.find(f=>f.id===im.id);const fig=el('figure');const image=new Image();image.src='data:image/png;base64,'+im.png_base64;image.alt=r.condition+' '+f.view;const caption=el('figcaption',`${r.condition} · ${f.view} · ${f.rect[2]} × ${f.rect[3]} source px → ${f.content_pixels.join(' × ')} sent px`);image.onclick=()=>{const dialog=document.createElement('dialog'),close=el('button','Close'),full=image.cloneNode();full.style='max-width:none;width:auto';close.onclick=()=>dialog.remove();dialog.append(close,full);document.body.append(dialog);dialog.showModal();};fig.append(image,caption);$('contextimages').append(fig);}}
 $('contextrun').disabled=false;return true;
}
action('contextpreview',async()=>{if(!slide||!selectedRegion())throw Error('Save and select a region first');if(regionDirty)throw Error('Save region edits before previewing');const conditions=[...document.querySelectorAll('[name=contextcondition]:checked')].map(e=>e.value);if(!conditions.length)throw Error('Select at least one condition');const owner=viewer,request=++contextRequest;const next=await api('/api/context/preview',{slide_id:slide.id,region_id:selectedRegion().id,organ:$('organ').value,additional_context:$('additionalcontext').value.trim(),conditions});if(owner!==viewer||request!==contextRequest)return;contextExperiment=next;if(!await showContextImages())return;$('contextstatus').textContent=`Preview frozen: ${conditions.length} conditions × 2 planned calls per selected model. Reference diagnosis and region labels are excluded from inputs. Changes require a new preview.`;await contextHistory();});
async function pollContext(){if(!contextExperiment)return;clearTimeout(contextPoll);const activeContext=contextExperiment,owner=viewer;try{const current=await api(`/api/context/${activeContext.id}`);if(owner!==viewer||activeContext!==contextExperiment)return;$('contextresults').replaceChildren();let active=false;const labels=[];for(const r of current.runs){if(['running','queued','preparing'].includes(r.status))active=true;const card=el('div',undefined,'context-result');card.append(el('strong',`${r.condition} · ${r.status}`));for(const m of r.models){card.append(el('p',`${m.model} · ${m.phase||m.status} · ${m.request_attempts} attempts${m.latency_s!=null?' · '+m.latency_s.toFixed(1)+' request-seconds':''}`));if(m.final){labels.push(m.final.primary_dx);card.append(el('h3',m.final.primary_dx),el('p',m.final.explanation));const evidence=el('details');evidence.append(el('summary','Evidence and limitations'),el('pre',JSON.stringify(m.final,null,2)));card.append(evidence);}if(m.usage?.length){const usage=el('details');usage.append(el('summary','Provider-reported token usage'),el('pre',JSON.stringify(m.usage,null,2)));card.append(usage);}if(m.error)card.append(el('p',m.error));}const link=el('a','Export condition run JSON');link.href=`/api/runs/${r.run_id}/export`;card.append(link);$('contextresults').append(card);}$('contextrun').disabled=active;$('contextcancel').disabled=!active;$('contextstatus').textContent=active?'Comparison running; each condition uses the frozen preview images.':labels.length>1?`Comparison stopped/completed. ${new Set(labels).size} distinct diagnostic labels across finished results. String differences do not establish clinical disagreement.`:'Comparison ready or awaiting completion.';setActivity('context',active?'Context comparison running':null);if(active)contextPoll=setTimeout(pollContext,1500);}catch(e){if(owner===viewer&&activeContext===contextExperiment){notice(e.message);contextPoll=setTimeout(pollContext,5000);}}}
action('contextrun',async()=>{if(!contextExperiment)throw Error('Preview first');if($('additionalcontext').value.trim()!==(contextExperiment.additional_context||''))throw Error('Additional information changed. Prepare a new comparison preview first.');const models=selectedModels();if(!models.length||models.some(m=>!m.model))throw Error('Choose exact model IDs in Compare models');await api(`/api/context/${contextExperiment.id}/start`,{models,concurrency:$('parallel').checked?Number($('concurrency').value):1,max_calls:Number($('contextbudget').value)});await pollContext();});
action('contextcancel',async()=>{await api(`/api/context/${contextExperiment.id}/cancel`,{});await pollContext();});
$('contexthistory').onchange=async()=>{try{clearTimeout(contextPoll);const owner=viewer,request=++contextRequest;
 const id=$('contexthistory').value;
 if(!id){resetContext();await contextHistory();return;}
 const next=await api(`/api/context/${id}`);
 if(owner!==viewer||request!==contextRequest)return;
 contextExperiment=next;$('additionalcontext').value=contextExperiment.additional_context||'';
 if(await showContextImages())await pollContext();}catch(e){notice(e.message);}};
action('loadevidence',async()=>{if(!job)throw Error('Select a saved analysis run first');const id=job.id,owner=viewer;const data=await api(`/api/runs/${id}/evidence`);if(owner!==viewer||job?.id!==id)return;$('evidencestages').replaceChildren();for(const m of data.models)for(const s of m.stages){const details=el('details');details.append(el('summary',`${m.model} · ${s.id}`),el('pre',JSON.stringify(s,null,2)));if(s.id.startsWith('batch-')){const button=el('button','View exact batch images');button.onclick=()=>previewFields(Number(s.id.split('-')[1]),true).catch(e=>notice(e.message));details.append(button);}$('evidencestages').append(details);}});
