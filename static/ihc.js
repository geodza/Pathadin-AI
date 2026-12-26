'use strict';
let ihcRun=null, ihcField=null, ihcImage=null, ihcOverlay=null, ihcCell=null, ihcTimer=null, ihcDirty=false;
let ihcMarkerInfo=[],ihcPanelRequest=0;
let ihcBusy=false;
let ihcPresets={},ihcDrafts=[],ihcActiveStroke=null,ihcUnitMode=null;
let ihcFieldRequest=0,ihcFieldRunId=null,ihcLayerRequest=0,ihcHistoryRequest=0;
async function withIhcAction(fn){
  if(ihcBusy)throw Error('Wait for the current IHC operation to finish.');
  ihcBusy=true;ihcControls();
  try{return await fn();}
  finally{ihcBusy=false;ihcControls();}
}
function ihcCurrentUnits(){return !slide?null:slide.mpp?.every(Boolean)?'physical':'pixels';}
const ihcSettingIds=['ihcmarker','ihcprofile','ihccustom','ihcscope','ihcregion','ihcresolution','ihcmpp','ihcmag','ihcunit','ihcsize','ihcmin','ihcmax','ihcdistance','ihcsignal','ihcthresholdmode','ihcweak','ihcmoderate','ihcstrong','ihcringinner','ihcringouter','ihcscoring','ihcbreastconfirm','ihccompleteness','ihcsector'];
const ihcNumber=(v,d=2)=>v==null?'—':Number(v).toLocaleString(undefined,{maximumFractionDigits:d});

function ihcSettings(){return {
  workflow_mode:$('ihcworkflow').value,organ:$('organ').value.trim(),protocol_context_confirmed:$('ihcbreastconfirm').checked,
  profile:$('ihcprofile').value,scope:$('ihcscope').value,region_id:$('ihcregion').value||null,
  resolution:$('ihcresolution').value,target_mpp:Number($('ihcmpp').value),magnification:Number($('ihcmag').value),
  field_unit:$('ihcunit').value,field_size:Number($('ihcsize').value),min_area:Number($('ihcmin').value),max_area:Number($('ihcmax').value),
  seed_distance:Number($('ihcdistance').value),signal_floor:Number($('ihcsignal').value),threshold_mode:$('ihcthresholdmode').value,
  dab_thresholds:['ihcweak','ihcmoderate','ihcstrong'].map(id=>Number($(id).value)),
  ring_inner:Number($('ihcringinner').value),ring_outer:Number($('ihcringouter').value),
  scoring:$('ihcscoring').value,her2_context_confirmed:$('ihcbreastconfirm').checked,
  completeness:Number($('ihccompleteness').value),sector_positive_fraction:Number($('ihcsector').value)
};}
function ihcSettingsChanged(){ihcDirty=true;ihcControls();}
function clearIhcMarkerError(){
  $('ihcquickmarker').removeAttribute('aria-invalid');$('ihcmarkererror').hidden=true;
}
function readIhcMarker(){
  const input=$('ihcquickmarker'),name=input.value.trim();
  const message=/[,;，\r\n]/.test(name)?'Enter one marker for this slide. Add multiple markers under Advanced settings → Marker list.':
    [...name].length>80?'The marker name must be at most 80 characters.':null;
  if(message){input.setAttribute('aria-invalid','true');$('ihcmarkererror').textContent=message;$('ihcmarkererror').hidden=false;input.focus();throw Error(message);}
  clearIhcMarkerError();return name;
}
function requireIhcSavedMask(){if(ihcDrafts.length||ihcActiveStroke)throw Error('Save or discard the mask edits first');}
function ihcControls(){
  const running=ihcRun?.status==='running';
  $('ihcstart').disabled=!ihcRun||ihcDirty||running||ihcBusy||ihcRun.status==='complete'||Boolean(ihcRun.needs_recount||ihcRun.needs_full_area_preview);
  $('ihccancel').disabled=!running;
  $('ihcpreview').disabled=!slide||running||ihcBusy;
  $('ihccorrect').disabled=!ihcCell||running||ihcBusy;
  $('ihcsavereview').disabled=!ihcRun||running||ihcBusy;
  $('ihcinspect').disabled=!ihcRun||running||ihcBusy;
  $('ihcfly').disabled=!ihcField||ihcBusy;
  $('ihcmppwrap').hidden=$('ihcresolution').value!=='mpp';
  $('ihcmagwrap').hidden=$('ihcresolution').value!=='magnification';
  $('ihcregionwrap').hidden=$('ihcscope').value!=='region';
  $('ihcringsettings').hidden=$('ihcprofile').value==='nuclear';
  $('ihcscorewrap').hidden=!(ihcRun?.settings.scoring?.startsWith('her2_breast')||ihcRun?.settings.profile==='her2');
  $('ihcbreastwrap').hidden=$('ihcscoring').value==='generic';
  $('ihccompletewrap').hidden=ihcRun?.settings.profile!=='membrane';
  const marker=ihcMarkerInfo.find(m=>m.name===$('ihcmarker').value);
  $('ihccustomwrap').hidden=Boolean(marker?.suggested_profile===$('ihcprofile').value);
  $('ihcexport').classList.toggle('disabled',!ihcRun||running);
  $('ihcstale').hidden=!ihcRun||(!ihcDirty&&!ihcRun.needs_recount&&!ihcRun.needs_full_area_preview);
  $('ihcstale').textContent=ihcRun?.needs_full_area_preview?ihcRun.full_area_note:ihcRun?.needs_recount?'Create a new preview to recount negative and positive nuclei with the updated detection. The saved result is kept.':'Settings changed. Preview a new plan before counting. Saved results keep their original settings.';
  for(const id of [...ihcSettingIds,'ihcmarkers','ihcapply'])$(id).disabled=Boolean(running||ihcBusy);
  const unnamed=!$('ihcquickmarker').value.trim();
  $('ihcscoring').disabled=Boolean(running||ihcBusy||unnamed||$('ihcworkflow').value==='automatic');
  for(const id of ['ihcquickmarker','ihcauto','ihcmanual','ihcdrawarea'])$(id).disabled=Boolean(running||ihcBusy);
  $('ihchistory').disabled=ihcBusy;
  $('ihclayer').disabled=ihcBusy;
  for(const id of ['ihcmaskmode','ihcbrush','ihcsavemask','ihcresetmask','ihcdiscardmask'])$(id).disabled=!ihcCell||running||ihcBusy;
  if(ihcRun?.needs_recount)for(const id of ['ihcmaskmode','ihcbrush','ihcsavemask','ihcresetmask'])$(id).disabled=true;
  for(const id of ['ihcsavepreset','ihcloadpreset'])$(id).disabled=!slide||unnamed||running||ihcBusy;
  $('ihcreviewnote').disabled=running;
  $('ihcmasknote').textContent=ihcDrafts.length?`${ihcDrafts.length} unsaved strokes. Save to remeasure staining and update the pooled result.`:'Brush edits affect stain-positive pixels of the selected object inside its frozen measurement compartment. Display the compartment layer to inspect the editable area.';
  const units=slide?.mpp?.every(Boolean)?'µm² for area; µm for distances':'analysis px² for area; analysis pixels for distances';
  $('ihcunits').textContent=`Morphology settings: ${units}. DAB cutoffs are stain-concentration units, not calibrated clinical intensity.`;
  if(typeof updateRegionPresetControls==='function')updateRegionPresetControls();
}
async function ihcApplyPanel(preferredMarker=null){
  const request=++ihcPanelRequest,old=preferredMarker??$('ihcmarker').value;
  // Put an explicitly typed name first: server-side case-insensitive
  // deduplication then retains this exact spelling, including Unicode names.
  const panel=preferredMarker?`${preferredMarker}, ${$('ihcmarkers').value}`:$('ihcmarkers').value;
  const data=panel.trim()?await api('/api/ihc/markers',{markers:panel}):{markers:[]};
  if(request!==ihcPanelRequest)return null;
  ihcMarkerInfo=data.markers;
  $('ihcmarker').replaceChildren(new Option('Generic measurements',''),...data.markers.map(m=>new Option(m.name,m.name)));
  // Loading an existing panel should never assign its first marker to a new session.
  const selected=preferredMarker===''?'':(data.markers.find(m=>m.name.toLowerCase()===old.toLowerCase())||data.markers[0])?.name||'';
  $('ihcmarker').value=selected;$('ihcquickmarker').value=selected;
  $('ihcmarkers').value=data.markers.map(m=>m.name).join(', ');clearIhcMarkerError();
  localStorage.setItem('pathadin-ihc-markers',$('ihcmarkers').value);
  ihcProfileForMarker();ihcSettingsChanged();
  return selected;
}
function ihcProfileForMarker(){
  const m=ihcMarkerInfo.find(m=>m.name===$('ihcmarker').value);
  const preset=Object.values(ihcPresets).find(p=>p.marker.toLowerCase()===$('ihcmarker').value.toLowerCase());
  if(preset&&ihcCurrentUnits()&&preset.morphology_units===ihcCurrentUnits()){applyIhcSettings(preset.settings);$('ihccustom').checked=true;}
  else{$('ihcprofile').value=m?.suggested_profile||'nuclear';$('ihcscoring').value=m?.suggested_scoring||'generic';$('ihccustom').checked=false;}
  $('ihcbreastconfirm').checked=false;
  ihcControls();
}
function applyIhcSettings(s,restoreWorkflow=false){
  const map={ihcprofile:s.profile==='her2'?'membrane':s.profile,ihcscope:s.scope,ihcresolution:s.resolution,ihcmpp:s.target_mpp,ihcmag:s.magnification,ihcunit:s.field_unit,ihcsize:s.field_size,ihcmin:s.min_area,ihcmax:s.max_area,ihcdistance:s.seed_distance,ihcsignal:s.signal_floor,ihcthresholdmode:s.threshold_mode,ihcweak:s.dab_thresholds[0],ihcmoderate:s.dab_thresholds[1],ihcstrong:s.dab_thresholds[2],ihcringinner:s.ring_inner,ihcringouter:s.ring_outer,ihcscoring:s.scoring||'generic',ihccompleteness:s.completeness??.85,ihcsector:s.sector_positive_fraction??.1};
  for(const [id,v] of Object.entries(map))$(id).value=v;
  $('ihcbreastconfirm').checked=Boolean(s.protocol_context_confirmed||s.her2_context_confirmed);
  if(restoreWorkflow){$('ihcworkflow').value=s.workflow_mode||'manual';$('organ').value=s.organ||'';if(typeof updateIhcMode==='function')updateIhcMode(false);}
}
async function ihcRefreshRegions(){
  if(!slide)return;
  const source=slide;const data=await api(`/api/slides/${source.id}/regions`);if(slide!==source)return;
  setIhcRegions(data);
}
function setIhcRegions(data){
  const previous=$('ihcregion').value;
  $('ihcregion').replaceChildren(new Option('Choose a saved region',''),...data.regions.filter(r=>!['artifact','exclusion'].includes(r.kind)).map(r=>new Option(`${r.name} · ${r.kind}`,r.id)));
  if(data.regions.some(r=>r.id===previous))$('ihcregion').value=previous;
}
async function ihcHistory(){
  const request=++ihcHistoryRequest,data=await api('/api/ihc/runs');
  if(request!==ihcHistoryRequest)return;
  const previous=$('ihchistory').value;
  $('ihchistory').replaceChildren(new Option('Saved IHC results…',''),...data.map(r=>new Option(`${r.marker||'Generic IHC'} · ${r.slide.name} · ${r.status} · ${r.created_at.slice(0,16)}`,r.id)));
  if(ihcRun)$('ihchistory').value=ihcRun.id;else $('ihchistory').value=previous;
}
function clearIhcField(){
  ++ihcFieldRequest;++ihcLayerRequest;ihcFieldRunId=null;
  ihcField=ihcImage=ihcOverlay=ihcCell=null;
  ihcDrafts=[];ihcActiveStroke=null;$('ihcmaskmode').value='inspect';
  $('ihccanvaswrap').hidden=true;$('ihcfields').replaceChildren();
  $('ihcfieldinfo').textContent=$('ihccellnote').textContent='';
}
function initIhcForSlide(){
  clearIhcField();clearTimeout(ihcTimer);ihcRun=null;ihcDirty=false;
  $('ihcbreastconfirm').checked=false;
  const units=ihcCurrentUnits();if(ihcUnitMode&&ihcUnitMode!==units){for(const [id,v] of Object.entries({ihcmin:12,ihcmax:350,ihcdistance:3,ihcringinner:1,ihcringouter:4}))$(id).value=v;}ihcUnitMode=units;
  $('ihcsource').textContent=slide?`Current stained image: ${slide.name}`:'Open one stained image first';
  if(slide?.pixel_only)$('ihcunit').value='px';
  ihcProfileForMarker();
  $('ihcstatus').textContent='Select the staining location and counting area. Preview segmentation before counting the whole area.';
  $('ihcsummary').replaceChildren();
  $('ihcprogress').style.width='0%';$('ihcgeometry').textContent='';
  $('ihcreviewnote').value='';$('ihcscore').value='';$('ihcexport').removeAttribute('href');
  $('ihchistory').value='';setIhcRegions({regions:[]});
  ihcControls();if(slide)ihcHistory().catch(e=>notice(e.message));
  if(typeof renderIhcAreas==='function')renderIhcAreas();
}
function renderIhc(){
  if(!ihcRun){ihcControls();return;}
  const r=ihcRun,s=r.summary,total=r.plan.fields.length,n=r.completed.length;
  $('ihcstatus').textContent=`${r.marker||'Generic IHC'} · ${r.status} · ${r.hotspot?`${ihcNumber(s.counted_cells,0)} / 1,000 hotspot cells · ${n} fields saved`:`${n}/${total} fields saved · ${ihcNumber(s.counted_cells,0)} counted nuclei`}${r.error?' · '+r.error:''}`;
  if(r.status==='running')setActivity('ihc-running',`IHC ${r.marker||'Generic IHC'}: ${n}/${total} fields saved · ${ihcNumber(s.counted_cells,0)} nuclei. Open IHC for masks and results.`);
  $('ihcprogress').style.width=`${r.hotspot?Math.min(100,s.counted_cells/10):100*n/Math.max(1,total)}%`;
  const g=r.plan.geometry;
  $('ihcgeometry').textContent=`Counting resolution: ${g.effective_mpp?g.effective_mpp.map(v=>ihcNumber(v,4)).join(' × ')+' µm/px':'native pixels; uncalibrated'}. Core: ${g.core_size.join(' × ')} source px.${g.subdivided?' Large fields are subdivided at the same resolution.':''} Context halo surrounds each core; only nuclei centred inside its core and ROI contribute.`;
  const summary=$('ihcsummary');summary.replaceChildren();
  summary.append(el('strong',r.hotspot?(r.status==='complete'?'Hotspot result · spatial sample':'Hotspot preview · counting not complete'):r.status==='complete'?'Pooled result for the selected area':'Partial result — processed fields only'));
  if(r.needs_recount)summary.append(el('p',r.recount_note,'recount-note'));
  if(r.needs_full_area_preview)summary.append(el('p',r.full_area_note,'recount-note'));
  const line=r.settings.profile!=='her2'?`${ihcNumber(s.class_counts[0],0)} negative + ${ihcNumber(s.positive_cells,0)} positive = ${ihcNumber(s.counted_cells,0)} counted nuclei · ${ihcNumber(s.pooled_positive_percent)}% positive${r.settings.scoring?.startsWith('her2_breast')?'':` · mean positive intensity ${ihcNumber(s.mean_intensity_positive)} / 3 · descriptive H-score ${ihcNumber(s.h_score)} / 300`}`:`${ihcNumber(s.counted_cells,0)} nuclei · archived v4.1 ring patterns. Create a new preview for the current measurement algorithm.`;
  summary.append(el('p',line));
  const detail=el('details');detail.append(el('summary','Counts, original result & method'));summary.append(detail);
  detail.append(el('p',`${s.excluded_cells} manually excluded. ${r.denominator}`,'hint'));
  if(r.hotspot)detail.append(el('p',`Closest nuclei to the proposed hotspot, including negative cells. ${r.status==='complete'&&s.counted_cells<1000?'Fewer than 1,000 suitable cells were counted; no count was invented. ':''}This is not a whole-slide average. Grey objects lie outside the sample or were excluded.`,'hint'));
  if(s.stained_area_percent!=null)detail.append(el('p',`Stain-positive area: ${ihcNumber(s.stained_area_percent)}% of measured compartment pixels. Intensity classes 0/1/2/3: ${s.class_counts.join(' / ')}.`,'hint'));
  if(r.her2_estimates){
    summary.append(el('p',`HER2 estimate: ${r.her2_estimates.after_corrections.value??'pending review / not assessable'}`));
    for(const [name,c] of Object.entries(r.her2_estimates))detail.append(el('p',`${name==='automatic'?'Original automatic HER2 estimate':'HER2 estimate after corrections'}: ${c.value??'not assessable'} (${c.coverage} coverage). ${c.reason}`));
    detail.append(el('p','Research estimates from unvalidated candidate masks and stain cutoffs. Check controls, tumour-cell identity and membrane localization before sign-out.','hint'));
  }
  if(r.protocol_estimates){summary.append(el('p',`Interpretation: ${r.protocol_estimates.after_corrections.value??'pending population / control review'}`));for(const [name,c]of Object.entries(r.protocol_estimates))detail.append(el('p',`${name==='automatic'?'Original automatic interpretation':'After corrections'}: ${c.value??'pending population / control review'} (${c.coverage}). ${c.reason}`));}
  if(r.settings.scoring?.startsWith('her2_breast')||r.settings.profile==='her2')detail.append(el('p',`Pathologist HER2 score: ${r.review.her2_score||'not assigned'}${r.review_stale?' · STALE: measurements changed; review again':''}. 2+ requires ISH assessment.`,'hint'));
  const old=$('ihcfields').value;
  const completed=new Set(r.completed);
  const displayFields=r.hotspot?r.plan.fields.filter(f=>completed.has(f.index)):r.plan.fields;
  if([...$('ihcfields').options].map(o=>o.value).join(',')!==displayFields.map(f=>f.index).join(',')){$('ihcfields').replaceChildren(...displayFields.map(f=>new Option(`Field ${f.index+1}`,f.index)));}
  for(const o of $('ihcfields').options){
    const text=`Field ${Number(o.value)+1}${completed.has(Number(o.value))?' · saved':''}`;
    if(o.textContent!==text)o.textContent=text;
  }
  $('ihcfields').value=old!==''&&displayFields.some(f=>f.index===Number(old))?old:r.plan.preview_index;
  $('ihcexport').href=`/api/ihc/runs/${r.id}/export`;
  $('ihcscore').value=r.review.her2_score||'';$('ihcreviewnote').value=r.review.note||'';
  if(!ihcDirty)$('ihcbreastconfirm').checked=Boolean(r.population_review?.confirmed??(r.settings.protocol_context_confirmed||r.settings.her2_context_confirmed));
  ihcControls();
  if(typeof renderIhcAreas==='function')renderIhcAreas();
}
async function pollIhc(){
  clearTimeout(ihcTimer);if(!ihcRun)return;
  const rid=ihcRun.id,previous=ihcRun;
  const data=await api(`/api/ihc/runs/${rid}`);
  if(ihcRun!==previous||workflowMode!=='ihc'||data.slide_id!==slide?.id)return;
  ihcRun=data;renderIhc();
  if(data.status==='running')ihcTimer=setTimeout(()=>pollIhc().catch(e=>notice(e.message)),1500);
  else {setActivity('ihc-running',null);await ihcHistory();}
}
function loadIhcImage(url){return new Promise((resolve,reject)=>{const im=new Image();im.onload=()=>resolve(im);im.onerror=()=>reject(Error('Could not load the IHC field image'));im.src=url;});}
async function showIhcField(index){
  const rid=ihcRun.id,revision=ihcRun.revision,request=++ihcFieldRequest;
  ++ihcLayerRequest;
  const data=await api(`/api/ihc/runs/${rid}/fields/${index}`);
  if(ihcRun?.id!==rid||request!==ihcFieldRequest)return;
  const base=`/api/ihc/runs/${rid}/fields/${index}`;
  const images=await Promise.all([loadIhcImage(base+'/image.png'),loadIhcImage(base+`/overlay.png?revision=${revision}&layer=${$('ihclayer').value}`)]);
  if(ihcRun?.id!==rid||request!==ihcFieldRequest)return;
  const moved=ihcFieldRunId!==rid||ihcField?.index!==index;
  ihcFieldRunId=rid;
  ihcField=data;[ihcImage,ihcOverlay]=images;ihcCell=null;ihcDrafts=[];ihcActiveStroke=null;$('ihcmaskmode').value='inspect';
  $('ihcfields').value=index;$('ihccanvaswrap').hidden=false;
  const thresholds=data.detection?.thresholds;
  const detection=thresholds?`Detection thresholds: H ${ihcNumber(thresholds.hematoxylin,4)}${thresholds.nuclear_dab==null?'':`; nuclear DAB ${ihcNumber(thresholds.nuclear_dab,4)}`} (separate channels).`:`Archived detection threshold ${ihcNumber(data.threshold_used,4)}.`;
  $('ihcfieldinfo').textContent=`Field ${index+1}: ${data.field.pixels.join(' × ')} analysis px, including halo. ${data.summary.class_counts[0]} negative + ${data.summary.positive_cells} positive = ${data.summary.counted_cells} counted nuclei. ${detection} Rejected by size: ${data.rejected.size}. Truncated at read edge: ${data.rejected.read_edge}.`;
  $('ihccellnote').textContent='Click a coloured nucleus to inspect or correct it. Missing or merged nuclei require threshold changes and a new preview.';
  drawIhcCanvas();drawOverlays();ihcControls();
  if(typeof setIhcView==='function'&&workflowMode==='ihc')setIhcView('cells');
  if(typeof markIhcAreaSelection==='function')markIhcAreaSelection();
  if(moved&&typeof locateIhcField==='function')await locateIhcField();
}
function drawIhcCanvas(){
  if(!ihcImage||!ihcField)return;
  const canvas=$('ihccanvas');
  if(canvas.width!==ihcImage.width)canvas.width=ihcImage.width;
  if(canvas.height!==ihcImage.height)canvas.height=ihcImage.height;
  const ctx=canvas.getContext('2d');ctx.clearRect(0,0,canvas.width,canvas.height);ctx.drawImage(ihcImage,0,0);
  const zoom=$('ihczoom').value;canvas.style.width=zoom==='fit'?'100%':`${canvas.width*Number(zoom)}px`;canvas.style.maxWidth=zoom==='fit'?'100%':'none';
  if($('ihcmasks').checked)ctx.drawImage(ihcOverlay,0,0);
  const f=ihcField.field,[x,y,w,h]=f.rect;const sx=canvas.width/w,sy=canvas.height/h;
  ctx.lineWidth=3;ctx.strokeStyle='#20a790';ctx.setLineDash([9,5]);ctx.strokeRect((f.core[0]-x)*sx,(f.core[1]-y)*sy,f.core[2]*sx,f.core[3]*sy);ctx.setLineDash([]);
  if(ihcCell){ctx.beginPath();ihcCell.points.forEach(([a,b],i)=>{if(i)ctx.lineTo((a-x)*sx,(b-y)*sy);else ctx.moveTo((a-x)*sx,(b-y)*sy);});ctx.closePath();ctx.strokeStyle='#101820';ctx.lineWidth=3;ctx.stroke();}
  drawIhcDrafts(ctx,f);
}
function drawIhcOverlay(item){
  if(typeof workflowMode!=='undefined'&&workflowMode!=='ihc')return;
  if(typeof drawIhcFieldBoundaries==='function')drawIhcFieldBoundaries(item);
  if(ihcRun?.hotspot&&ihcRun.slide_id===slide?.id){
    const h=ihcRun.hotspot,[cx,cy]=h.center,units=ihcRun.plan.geometry.mpp||[1,1];
    const enough=ihcRun.sample?.selected_cells>=1000,radius=Math.sqrt(ihcRun.sample?.radius_squared||0);
    const w=enough?2*radius/units[0]:h.window_pixels[0]*slide.dimensions[0]/h.overview_pixels[0];
    const hh=enough?2*radius/units[1]:h.window_pixels[1]*slide.dimensions[1]/h.overview_pixels[1];
    const outline=el('div',undefined,'ihc-hotspot');outline.title=enough?'Spatial hotspot sample boundary':'Proposed hotspot search window';outline.style.borderRadius=enough?'50%':'0';
    viewer.addOverlay({element:outline,location:item.imageToViewportRectangle(cx-w/2,cy-hh/2,w,hh),checkResize:false});
  }
  if(!ihcField||!ihcRun||ihcRun.slide_id!==slide?.id||!$('ihcslideoverlay').checked)return;
  const canvas=document.createElement('canvas');canvas.width=ihcOverlay.width;canvas.height=ihcOverlay.height;canvas.getContext('2d').drawImage(ihcOverlay,0,0);canvas.style.pointerEvents='none';
  viewer.addOverlay({element:canvas,location:item.imageToViewportRectangle(...ihcField.field.rect),checkResize:false});
}
function ihcPointInside(point,points){let inside=false;for(let i=0,j=points.length-1;i<points.length;j=i++){const [a,b]=points[i],[c,d]=points[j];if((b>point[1])!==(d>point[1])&&point[0]<(c-a)*(point[1]-b)/(d-b)+a)inside=!inside;}return inside;}
$('ihccanvas').addEventListener('click',e=>{
  if(ihcBusy||$('ihcmaskmode').value!=='inspect')return;
  if(ihcDrafts.length){notice('Save or discard brush edits before selecting another cell.');return;}
  if(!ihcField)return;const box=e.currentTarget.getBoundingClientRect(),r=ihcField.field.rect;
  const p=[r[0]+(e.clientX-box.left)/box.width*r[2],r[1]+(e.clientY-box.top)/box.height*r[3]];
  ihcCell=ihcField.cells.find(c=>ihcPointInside(p,c.points));
  if(!ihcCell){$('ihccellnote').textContent='No detected nucleus here. Adjust segmentation thresholds and preview a new run for missed cells.';ihcControls();drawIhcCanvas();return;}
  $('ihcclass').value=ihcCell.intensity;$('ihcexclude').checked=ihcCell.excluded;$('ihccorrectionnote').value=ihcCell.review_note||'';
  $('ihccomplete').value=ihcCell.membrane_complete==null?'unknown':String(ihcCell.membrane_complete);
  $('ihccellnote').textContent=`Cell ${ihcCell.id}${ihcCell.sampled_out?' · outside hotspot sample (not counted)':''} · area ${ihcNumber(ihcCell.area)} ${ihcField.area_unit} · mean DAB ${ihcNumber(ihcCell.mean_dab_od,4)}${ihcCell.ring_completeness==null?'':` · ring completeness ${ihcNumber(ihcCell.ring_completeness*100)}%`} · automatic class ${ihcCell.automatic_intensity}`;
  drawIhcCanvas();ihcControls();
});
for(const id of ihcSettingIds)if(id!=='ihcbreastconfirm')$(id).addEventListener('change',ihcSettingsChanged);
$('ihcbreastconfirm').addEventListener('change',async()=>{if(!ihcRun||ihcDirty){ihcSettingsChanged();return;}try{await withIhcAction(async()=>{ihcRun=await api(`/api/ihc/runs/${ihcRun.id}/population-review`,{revision:ihcRun.revision,confirmed:$('ihcbreastconfirm').checked});renderIhc();});}catch(e){renderIhc();notice(e.message);}});
$('ihcmarkers').addEventListener('input',()=>{++ihcPanelRequest;ihcSettingsChanged();});
$('ihcmarker').addEventListener('change',ihcProfileForMarker);
$('ihcmasks').onchange=drawIhcCanvas;$('ihcslideoverlay').onchange=drawOverlays;
$('ihczoom').onchange=drawIhcCanvas;
$('ihcscoring').addEventListener('change',()=>{if($('ihcscoring').value.startsWith('her2_breast'))$('ihcprofile').value='membrane';else if(['er_breast_2020','pr_breast_2020'].includes($('ihcscoring').value))$('ihcprofile').value='nuclear';ihcControls();});
$('ihcprofile').addEventListener('change',()=>{if($('ihcprofile').value!=='membrane')$('ihcscoring').value='generic';$('ihccustom').checked=false;ihcControls();});
action('ihcapply',ihcApplyPanel);action('ihcrefreshregions',ihcRefreshRegions);
action('ihcpreview',async()=>{
  requireIhcSavedMask();
  if(typeof regionDraft!=='undefined'&&regionDraft.length)throw Error('Finish your polygon, or click Pan / zoom to cancel the unfinished outline before previewing.');
  if(typeof restoreSlideNavigation==='function')restoreSlideNavigation();
  if(!slide)throw Error('Open an IHC-stained image first');
  readIhcMarker();
  if(typeof regionDirty!=='undefined'&&regionDirty)throw Error('Save your edited regions before creating the IHC plan');
  if($('ihcscope').value==='tissue'&&maskDirty)throw Error('Save the reviewed tissue mask first');
  const sid=slide.id;
  ihcBusy=true;ihcControls();
  try{
    const marker=typeof prepareIhcWorkflow==='function'?await prepareIhcWorkflow():readIhcMarker();
    if(marker===null)throw Error('The marker changed while loading. Preview the selected marker again.');
    const body={slide_id:sid,markers:marker?$('ihcmarkers').value:'',marker,custom_profile_confirmed:$('ihccustom').checked,settings:ihcSettings()};
    const data=await api('/api/ihc/preview',body);
    if(slide?.id!==sid){await ihcHistory();return;}
    clearIhcField();ihcRun=data;ihcDirty=false;renderIhc();drawOverlays();
    await showIhcField(data.plan.preview_index);await ihcHistory();
  }finally{ihcBusy=false;ihcControls();}
});
action('ihcstart',()=>withIhcAction(async()=>{requireIhcSavedMask();if(typeof regionDraft!=='undefined'&&regionDraft.length)throw Error('Finish or cancel the unfinished polygon before starting the saved counting plan.');if(typeof restoreSlideNavigation==='function')restoreSlideNavigation();ihcRun=await api(`/api/ihc/runs/${ihcRun.id}/start`,{});setActivity('ihc-running','IHC counting locally. Progress and pooled results are in the IHC panel.');renderIhc();await pollIhc();}));
action('ihccancel',async()=>{await api(`/api/ihc/runs/${ihcRun.id}/cancel`,{});notice('Stopping after the current field; saved fields are retained.');});
action('ihcinspect',()=>withIhcAction(async()=>{requireIhcSavedMask();const i=Number($('ihcfields').value);ihcRun=await api(`/api/ihc/runs/${ihcRun.id}/fields/${i}/preview`,{});renderIhc();await showIhcField(i);}));
action('ihcfly',async()=>{if(typeof locateIhcField==='function')await locateIhcField();else if(ihcField){$('slideview').hidden=false;fly([ihcField.field.core]);}});
action('ihccorrect',()=>withIhcAction(async()=>{requireIhcSavedMask();const i=ihcField.index;const body={revision:ihcRun.revision,cell_id:ihcCell.id,intensity:Number($('ihcclass').value),excluded:$('ihcexclude').checked,note:$('ihccorrectionnote').value};if(ihcRun.settings.profile==='membrane')body.membrane_complete=$('ihccomplete').value==='unknown'?null:$('ihccomplete').value==='true';ihcRun=await api(`/api/ihc/runs/${ihcRun.id}/fields/${i}/correct`,body);renderIhc();await showIhcField(i);}));
action('ihcsavereview',()=>withIhcAction(async()=>{if(ihcDrafts.length)throw Error('Save or discard mask edits before signing a review');ihcRun=await api(`/api/ihc/runs/${ihcRun.id}/review`,{revision:ihcRun.revision,her2_score:ihcRun.settings.scoring?.startsWith('her2_breast')||ihcRun.settings.profile==='her2'?$('ihcscore').value||null:null,note:$('ihcreviewnote').value});renderIhc();}));
$('ihchistory').addEventListener('change',async()=>{
  if(!$('ihchistory').value)return;
  try{
    requireCleanSlide();
    const request=++slideRequest;
    const saved=await api(`/api/ihc/runs/${$('ihchistory').value}`);
    if(request!==slideRequest||workflowMode!=='ihc')return;
    const info=slide?.id===saved.slide_id?null:await api(`/api/slides/${saved.slide_id}`);
    if(request!==slideRequest||workflowMode!=='ihc')return;
    requireCleanSlide();
    await withIhcAction(async()=>{
    if(info)activateSlide(info);else clearIhcField();
    $('ihchistory').value=saved.id;
    ihcRun=saved;ihcDirty=false;clearTimeout(ihcTimer);
    drawOverlays();
    if(saved.marker){
      $('ihcmarkers').value=saved.panel.map(m=>m.name).join(', ');await ihcApplyPanel();
    }
    $('ihcmarker').value=saved.marker;
    const s=saved.settings;
    applyIhcSettings(s,true);$('ihcquickmarker').value=$('ihcmarker').value;
    if(!saved.marker)await updateIhcProtocol();
    await ihcRefreshRegions();$('ihcregion').value=s.region_id||'';ihcDirty=false;renderIhc();
    if(saved.completed.length)await showIhcField(saved.completed.includes(saved.plan.preview_index)?saved.plan.preview_index:saved.completed[0]);
    if(saved.status==='running')await pollIhc();
    });
  }catch(e){$('ihchistory').value=ihcRun?.id||'';notice(e.message);}
});
$('ihcmarkers').value=localStorage.getItem('pathadin-ihc-markers')||'';
const ihcInitialMarkerRequest=ihcPanelRequest;
api('/api/ihc/presets').then(p=>{ihcPresets=p;if(ihcPanelRequest===ihcInitialMarkerRequest)return ihcApplyPanel('');}).catch(e=>notice(e.message));ihcHistory().catch(e=>notice(e.message));ihcControls();

action('ihcsavepreset',async()=>{if(!slide)throw Error('Open a slide first');const name=typeof syncIhcMarker==='function'?await syncIhcMarker():readIhcMarker();if(!name)throw Error('The marker changed while loading. Try again.');await api('/api/ihc/presets',{marker:name,settings:ihcSettings(),morphology_units:ihcCurrentUnits()});ihcPresets=await api('/api/ihc/presets');notice(`Saved settings for ${name}. Counting-area selection and HER2 context must be confirmed on each slide.`);});
action('ihcloadpreset',async()=>{const name=typeof syncIhcMarker==='function'?await syncIhcMarker():readIhcMarker();if(!name)throw Error('The marker changed while loading. Try again.');ihcPresets=await api('/api/ihc/presets');const preset=Object.values(ihcPresets).find(p=>p.marker.toLowerCase()===name.toLowerCase());if(!preset)throw Error('No saved settings for this marker yet');if(!slide||preset.morphology_units!==ihcCurrentUnits())throw Error('The preset uses different or unspecified morphology units. Calibrate the image or configure and save a matching preset.');applyIhcSettings(preset.settings);$('ihccustom').checked=true;ihcSettingsChanged();});

function drawIhcDrafts(ctx,field){
  const [x,y,w,h]=field.rect,[pw,ph]=field.pixels;
  for(const s of [...ihcDrafts,...(ihcActiveStroke?[ihcActiveStroke]:[])]){
    ctx.strokeStyle=s.mode==='paint'?'#00a080bb':'#f20075bb';ctx.fillStyle=ctx.strokeStyle;ctx.lineWidth=s.radius_px*2;ctx.lineCap='round';ctx.lineJoin='round';ctx.beginPath();
    s.points.forEach(([a,b],i)=>{const u=(a-x)*pw/w,v=(b-y)*ph/h;if(i)ctx.lineTo(u,v);else ctx.moveTo(u,v);});ctx.stroke();
    if(s.points.length===1){const [a,b]=s.points[0];ctx.beginPath();ctx.arc((a-x)*pw/w,(b-y)*ph/h,s.radius_px,0,Math.PI*2);ctx.fill();}
  }
}
function ihcPointer(e){const b=$('ihccanvas').getBoundingClientRect(),[x,y,w,h]=ihcField.field.rect;return [x+Math.max(0,Math.min(.999999,(e.clientX-b.left)/b.width))*w,y+Math.max(0,Math.min(.999999,(e.clientY-b.top)/b.height))*h];}
$('ihccanvas').addEventListener('pointerdown',e=>{
  if($('ihcmaskmode').value==='inspect'||ihcRun?.status==='running'||ihcBusy)return;
  if(!ihcCell){notice('Click a nucleus in Inspect mode first.');return;}
  e.preventDefault();e.currentTarget.setPointerCapture(e.pointerId);
  ihcActiveStroke={mode:$('ihcmaskmode').value,radius_px:Number($('ihcbrush').value),points:[ihcPointer(e)]};drawIhcCanvas();
});
$('ihccanvas').addEventListener('pointermove',e=>{
  if(!ihcActiveStroke)return;const p=ihcPointer(e),last=ihcActiveStroke.points.at(-1),[,,w,h]=ihcField.field.rect,[pw,ph]=ihcField.field.pixels;
  if(Math.hypot((p[0]-last[0])*pw/w,(p[1]-last[1])*ph/h)<1)return;
  if(ihcActiveStroke.points.length<1000)ihcActiveStroke.points.push(p);drawIhcCanvas();
});
function finishIhcStroke(){if(ihcActiveStroke){ihcDrafts.push(ihcActiveStroke);ihcActiveStroke=null;drawIhcCanvas();ihcControls();}}
$('ihccanvas').addEventListener('pointerup',finishIhcStroke);$('ihccanvas').addEventListener('pointercancel',finishIhcStroke);
$('ihcmaskmode').onchange=()=>{$('ihccanvas').style.touchAction=$('ihcmaskmode').value==='inspect'?'auto':'none';};
function ihcLayerHint(){
  const mode=$('ihclayer').value;
  $('ihclayerhint').textContent=mode==='stain'?'Positive stain pixels only: negative nuclei are hidden in this view. Display layers do not change the counts.':mode==='negative'?'Only counted negative nuclei are shown in blue. Positive, excluded and out-of-sample objects are hidden. Counts are unchanged.':'Blue contours mark negative nuclei. Yellow, orange and red mark positive intensity classes; grey marks excluded / out-of-sample objects. Check that visible nuclei have a contour.';
}
$('ihclayer').onchange=async()=>{
  ihcLayerHint();if(!ihcField)return;
  const request=++ihcLayerRequest,field=ihcField,rid=ihcRun.id;
  try{
    const overlay=await loadIhcImage(`/api/ihc/runs/${rid}/fields/${field.index}/overlay.png?revision=${ihcRun.revision}&layer=${$('ihclayer').value}`);
    if(request!==ihcLayerRequest||ihcField!==field||ihcRun?.id!==rid)return;
    ihcOverlay=overlay;drawIhcCanvas();drawOverlays();
  }catch(e){if(request===ihcLayerRequest)notice(e.message);}
};
ihcLayerHint();
action('ihcdiscardmask',()=>{ihcDrafts=[];ihcActiveStroke=null;drawIhcCanvas();ihcControls();});
async function saveIhcMask(reset){
  if(!ihcCell)throw Error('Select a nucleus first');
  if(!reset&&!ihcDrafts.length)throw Error('Paint or erase stain pixels first');
  const i=ihcField.index;ihcBusy=true;ihcControls();
  try{ihcRun=await api(`/api/ihc/runs/${ihcRun.id}/fields/${i}/mask-edit`,{revision:ihcRun.revision,cell_id:ihcCell.id,strokes:reset?[]:ihcDrafts,reset,note:$('ihccorrectionnote').value});renderIhc();await showIhcField(i);}
  finally{ihcBusy=false;ihcControls();}
}
action('ihcsavemask',()=>saveIhcMask(false));action('ihcresetmask',()=>saveIhcMask(true));
