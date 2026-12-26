'use strict';
let workflowMode='he',workflowChanging=false,ihcProtocolRequest=0;
const workflowSessions={he:null,ihc:null,local:null};
function setIhcView(view){
  if(typeof restoreSlideNavigation==='function')restoreSlideNavigation();
  const cells=workflowMode==='ihc'&&view==='cells'&&Boolean(ihcField);
  $('slideview').hidden=false;$('ihcreviewpanel').hidden=!cells;
  $('viewslide').setAttribute('aria-pressed',String(!cells));$('viewcells').setAttribute('aria-pressed',String(cells));
  $('viewcells').disabled=!ihcField;
  document.body.classList.toggle('cell-review',cells);
  if(viewer)requestAnimationFrame(()=>viewer?.viewport.applyConstraints());
}
function workflowSnapshot(){
  return {slide,job,currentGeo,path:$('path').value,organ:$('organ').value,context:$('additionalcontext').value,
    manualSpacing:[$('mppx').value,$('mppy').value],
    bounds:viewer?.world.getItemCount()?viewer.viewport.getBounds(true):null,
    ihc:workflowMode==='ihc'?{run:ihcRun,field:ihcField,image:ihcImage,overlay:ihcOverlay,settings:ihcSettings(),marker:$('ihcmarker').value,quickMarker:$('ihcquickmarker').value,markers:$('ihcmarkers').value,dirty:ihcDirty}:null};
}
async function setWorkflow(mode){
  if(workflowChanging||mode===workflowMode)return;
  if(ihcBusy||(typeof activities!=='undefined'&&['open','browse','ihcpreview','ihcstart','regionsave','maskreset','ihcsavemask'].some(id=>activities.has(id))))throw Error('Wait for the current action to finish before switching tabs. Background counting can continue in another tab.');
  if(regionDirty||regionDraft.length||maskDirty)throw Error('Save your area / tissue edits before switching tabs.');
  requireIhcSavedMask();
  workflowChanging=true;
  try{
    if(typeof slideRequest!=='undefined')++slideRequest;
    workflowSessions[workflowMode]=workflowSnapshot();++ihcPanelRequest;++ihcProtocolRequest;clearTimeout(pollTimer);clearTimeout(ihcTimer);clearTimeout(contextPoll);
    const previousMode=workflowMode;
    if(previousMode==='local')window.localModels?.leave();
    workflowMode=mode;document.body.dataset.workflow=mode;
    if($('lmJump'))$('lmJump').setAttribute('aria-pressed',String(mode==='local'));
    $('hejump').setAttribute('aria-pressed',String(mode==='he'));$('ihcjump').setAttribute('aria-pressed',String(mode==='ihc'));
    $('workflowheading').textContent=mode==='he'?'H&E slide':mode==='local'?'Slide source':'IHC slide';
    let saved=workflowSessions[mode];
    if(mode==='local'&&!saved?.slide&&previousMode==='he'&&slide){
      saved={...workflowSessions.he,job:null,currentGeo:null,context:''};
    }
    job=saved?.job||null;currentGeo=saved?.currentGeo||null;
    $('organ').value=saved?.organ||'';$('additionalcontext').value=saved?.context||'';
    if(saved?.slide){
      activateSlide(saved.slide);
      setSlideInputs(saved.path,saved.manualSpacing);
      if(saved.bounds&&viewer)viewer.addOnceHandler('open',()=>viewer.viewport.fitBounds(saved.bounds,true));
      if(mode==='he'&&job)await poll();
      if(mode==='ihc'&&saved.ihc){
        const i=saved.ihc;$('ihcmarkers').value=i.markers;await ihcApplyPanel();$('ihcmarker').value=i.marker;$('ihcquickmarker').value=i.quickMarker??i.marker;
        applyIhcSettings(i.settings,true);await ihcRefreshRegions();$('ihcregion').value=i.settings.region_id||'';
        ihcRun=i.run;ihcField=i.field;ihcFieldRunId=ihcField?ihcRun?.id:null;ihcImage=i.image;ihcOverlay=i.overlay;ihcDirty=i.dirty;ihcCell=null;
        if(ihcRun){ihcRun=await api(`/api/ihc/runs/${ihcRun.id}`);renderIhc();if(ihcRun.status==='running')ihcTimer=setTimeout(()=>pollIhc().catch(e=>notice(e.message)),1500);else setActivity('ihc-running',null);}
        if(ihcField){$('ihccanvaswrap').hidden=false;drawIhcCanvas();}
      }
    }else{
      setSlideInputs(saved?.path||'',saved?.manualSpacing);
      if(viewer)viewer.destroy();viewer=null;slide=null;tissueMask=null;maskCanvas=null;maskLoading=false;
      regionData={revision:null,regions:[]};regionDirty=false;regionDraft=[];
      const emptyText=mode==='local'?'Open a slide or image to run a local model.':`Open a ${mode==='he'?'H&E':'stained IHC'} slide to begin.`;
      $('viewer').replaceChildren(el('div',emptyText,'workspace-empty'));
      $('slidename').textContent=mode==='he'?'H&E slide':mode==='local'?'Slide source':'IHC slide';$('geometry').textContent='No slide open';$('slidebadge').textContent='NO SLIDE';
      if(mode==='ihc')initIhcForSlide();updateMaskControls();
    }
    setIhcView(mode==='ihc'&&ihcField?'cells':'slide');if(mode==='ihc')await updateIhcProtocol();
    if(typeof loadRegionPresetPreferences==='function')loadRegionPresetPreferences();
  if(mode==='local')window.localModels?.enter();
  }finally{workflowChanging=false;}
}
function onWorkflowSlide(info){
  setIhcView('slide');
  if(typeof loadRegionPresetPreferences==='function')loadRegionPresetPreferences();
  if(workflowMode==='local')window.localModels?.attach(info);
  if(workflowMode==='ihc'){job=null;currentGeo=null;updateIhcProtocol().catch(e=>notice(e.message));}
}
function updateIhcMode(dirty=true){
  const automatic=$('ihcworkflow').value==='automatic';
  $('ihcauto').setAttribute('aria-pressed',String(automatic));$('ihcmanual').setAttribute('aria-pressed',String(!automatic));
  $('ihcmodehelp').textContent=automatic?'Suggest a scoring rule from the available context. Count every detected cell in the chosen area, including negatives; no 1,000-cell limit.':'Draw or select an area on this IHC slide, then count all detected cells in it, including negatives.';
  $('ihcpreview').textContent='1. Preview selected area';
  if(dirty)ihcSettingsChanged();else ihcControls();
}
async function updateIhcProtocol(){
  const request=++ihcProtocolRequest,marker=$('ihcquickmarker').value.trim();
  if(!marker){
    // Keep the user's compartment and area when clearing a previously named marker.
    $('ihcmarker').value='';$('ihcscoring').value='generic';$('ihcbreastconfirm').checked=false;
    $('ihcprotocoltitle').textContent='Generic measurements';
    $('ihcprotocolnote').textContent='Measure DAB staining in the selected compartment. Enter a marker only if you want to label the result or use a marker preset.';
    $('ihcprotocolsource').hidden=true;$('ihcprotocolsource').href='#';
    ihcControls();return;
  }
  const p=await api('/api/ihc/protocol',{marker,organ:$('organ').value.trim()});
  if(request!==ihcProtocolRequest)return;
  $('ihcprotocoltitle').textContent=$('ihcworkflow').value==='automatic'?p.label:'Manual · selected area';
  $('ihcprotocolnote').textContent=$('ihcworkflow').value==='automatic'?p.note:'All detected cells in the selected area are counted. You control the area and settings.';
  $('ihcprotocolsource').hidden=!p.source;$('ihcprotocolsource').href=p.source||'#';
  if($('ihcworkflow').value==='automatic'){
    $('ihcscoring').value=p.rule;
    if(p.rule.startsWith('her2_'))$('ihcprofile').value='membrane';
    else if(p.rule!=='generic')$('ihcprofile').value='nuclear';
  }
  ihcControls();
}
async function syncIhcMarker(){
  let marker=readIhcMarker();
  if(marker&&marker!==$('ihcmarker').value){
    marker=await ihcApplyPanel(marker);if(!marker)return null;
  }
  $('ihcquickmarker').value=marker;
  $('ihccustom').checked=true; // The visible compartment is explicitly chosen with Preview.
  await updateIhcProtocol();
  return marker;
}
async function prepareIhcWorkflow(){
  const marker=await syncIhcMarker();
  if($('ihcworkflow').value==='manual'&&$('ihcscope').value==='whole')throw Error('Draw a counting area, or choose a saved area for Manual mode.');
  return marker;
}
async function useIhcArea(region){
  if(workflowMode!=='ihc')return;
  await saveRegions();
  $('ihcscope').value='region';$('ihcregion').value=region.id;ihcSettingsChanged();
  $('regionpanel').open=false;
  notice('Counting area saved. Preview it from the left panel.');
}
$('hejump').onclick=()=>setWorkflow('he').catch(e=>notice(e.message));
$('ihcjump').onclick=()=>setWorkflow('ihc').catch(e=>notice(e.message));
$('viewslide').onclick=()=>setIhcView('slide');$('viewcells').onclick=()=>setIhcView('cells');
for(const [id,mode]of [['ihcauto','automatic'],['ihcmanual','manual']])$(id).onclick=()=>{
  $('ihcworkflow').value=mode;updateIhcMode();
  if(mode==='manual'){$('ihcscope').value='region';ihcControls();}
  updateIhcProtocol().catch(e=>notice(e.message));
};
$('ihcquickmarker').addEventListener('change',()=>syncIhcMarker().catch(e=>notice(e.message)));
$('ihcquickmarker').addEventListener('input',()=>{++ihcPanelRequest;++ihcProtocolRequest;clearIhcMarkerError();if(!$('ihcquickmarker').value.trim())updateIhcProtocol();ihcSettingsChanged();});
$('organ').addEventListener('change',()=>{if(workflowMode==='ihc'){ihcSettingsChanged();$('ihcbreastconfirm').checked=false;updateIhcProtocol().catch(e=>notice(e.message));}});
$('ihcmarker').addEventListener('change',()=>{$('ihcquickmarker').value=$('ihcmarker').value;updateIhcProtocol().catch(e=>notice(e.message));});
$('ihcdrawarea').onclick=()=>{setIhcView('slide');$('regionpanel').open=true;$('regionkind').value=$('ihcscoring').value==='generic'?'hotspot':'tumour';$('regionname').value='IHC counting area';$('regiondraw').click();$('slideview').scrollIntoView({block:'start',behavior:'smooth'});};
updateIhcMode(false);
