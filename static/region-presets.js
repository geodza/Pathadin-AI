'use strict';
let regionPresetPreferences={kind:'square1',circle20:1.10,circle40:.55},regionPresetActive=null,regionPresetPlacing=false;
const presetCircleVertices=64;

function regionPresetSpec(info,kind,preferences){
  const mpp=info?.mpp;
  if(!mpp||mpp.length!==2||!mpp.every(v=>Number.isFinite(v)&&v>0))throw Error('Physical area presets need slide calibration. Enter measured MPP under Missing calibration and reopen the slide.');
  let diameterMm,name,shape='circle';
  if(kind==='square1'){shape='square';diameterMm=1;name='1 mm² square';}
  else if(kind==='circle1'){
    // Area of the saved 64-sided polygon is exactly 1 mm². Its physical
    // outline approximates a circle; do not pretend a polygon is a true disk.
    diameterMm=2*Math.sqrt(2/(presetCircleVertices*Math.sin(2*Math.PI/presetCircleVertices)));
    name='1 mm² circle';
  }else if(kind==='circle20'||kind==='circle40'){
    diameterMm=Number(preferences[kind]);
    if(!Number.isFinite(diameterMm)||diameterMm<.01||diameterMm>50)throw Error('Enter a circle diameter between 0.01 and 50 mm.');
    name=`${kind==='circle20'?'20':'40'}× field circle · Ø${diameterMm.toFixed(3)} mm`;
  }else throw Error('Choose a region preset.');
  const width=diameterMm*1000/mpp[0],height=diameterMm*1000/mpp[1];
  const areaMm2=shape==='square'?1:presetCircleVertices/2*(diameterMm/2)**2*Math.sin(2*Math.PI/presetCircleVertices);
  return {kind,shape,name,diameterMm,areaMm2,width,height};
}

function regionPresetPoints(spec,center,dimensions){
  const [cx,cy]=center,[w,h]=dimensions;
  if(![cx,cy,w,h,spec.width,spec.height].every(Number.isFinite))throw Error('Cannot place this preset without valid slide coordinates.');
  const rx=spec.width/2,ry=spec.height/2;
  if(cx-rx<0||cy-ry<0||cx+rx>w||cy+ry>h)throw Error('The full preset must fit inside the slide. Place it farther from the edge or reduce the circle diameter.');
  if(spec.shape==='square')return [[cx-rx,cy-ry],[cx+rx,cy-ry],[cx+rx,cy+ry],[cx-rx,cy+ry]];
  return Array.from({length:presetCircleVertices},(_,i)=>{const a=2*Math.PI*i/presetCircleVertices;return [cx+rx*Math.cos(a),cy+ry*Math.sin(a)];});
}

function presetPreferenceKey(){return slide?`pathadin-region-presets:${slide.id}`:null;}
function loadRegionPresetPreferences(){
  regionPresetActive=null;
  const defaults={kind:'square1',circle20:1.10,circle40:.55};
  let saved={};try{saved=JSON.parse(localStorage.getItem(presetPreferenceKey())||'{}')||{};}catch{}
  for(const kind of ['circle20','circle40'])if(Number.isFinite(saved[kind])&&saved[kind]>=.01&&saved[kind]<=50)defaults[kind]=saved[kind];
  if(['square1','circle1','circle20','circle40'].includes(saved.kind))defaults.kind=saved.kind;
  regionPresetPreferences=defaults;$('regionpreset').value=defaults.kind;
  updateRegionPresetControls(true);
}
function saveRegionPresetPreferences(){const key=presetPreferenceKey();if(key)localStorage.setItem(key,JSON.stringify(regionPresetPreferences));}

function updateRegionPresetControls(resetDiameter=false){
  const kind=$('regionpreset').value,adjustable=['circle20','circle40'].includes(kind);
  $('regiondiameterwrap').hidden=!adjustable;
  if(resetDiameter&&adjustable)$('regiondiameter').value=regionPresetPreferences[kind];
  const busy=regionPresetPlacing||typeof workflowMode==='undefined'||workflowMode!=='ihc'||ihcBusy||ihcRun?.status==='running';
  $('regionpresetcancel').hidden=regionMode!=='preset';
  $('regionpreset').disabled=Boolean(busy);$('regiondiameter').disabled=Boolean(busy);
  try{
    const spec=regionPresetSpec(slide,kind,regionPresetPreferences);
    $('regionpresetplace').disabled=Boolean(busy);
    if(regionMode!=='preset')$('regionpresethint').textContent=`${spec.shape==='square'?'1.000 × 1.000 mm':`Ø${spec.diameterMm.toFixed(3)} mm`} · ${spec.areaMm2.toFixed(4)} mm² · ${Math.round(spec.width).toLocaleString()} × ${Math.round(spec.height).toLocaleString()} slide px. Region size only; counting resolution is unchanged.${adjustable?' Starting diameters assume FN 22 mm. Adjust the diameter for this slide; it is saved separately.':''}`;
  }catch(e){$('regionpresetplace').disabled=true;$('regionpresethint').textContent=slide?e.message:'Open a calibrated slide to place a physical area.';}
}

function cancelRegionPreset(){
  if(regionMode==='preset'){regionMode='pan';regionDraft=[];viewer?.setMouseNavEnabled(true);drawRegions();}
  regionPresetActive=null;updateRegionPresetControls();
}
function startRegionPreset(){
  if(typeof workflowMode==='undefined'||workflowMode!=='ihc')throw Error('Physical area presets are available in the IHC tab only.');
  if(!viewer?.world.getItemCount())throw Error('Wait for the slide image to open first.');
  if(regionDraft.length&&regionMode!=='preset')throw Error('Finish your polygon or click Done / pan before placing a preset.');
  if(typeof workflowMode!=='undefined'&&workflowMode==='ihc'){
    requireIhcSavedMask();if(ihcBusy||ihcRun?.status==='running')throw Error('Stop the current IHC operation before drawing a new counting area.');
    setIhcView('slide');
  }
  regionPresetActive=regionPresetSpec(slide,$('regionpreset').value,regionPresetPreferences);
  setMaskMode('pan');regionMode='preset';regionDraft=[];viewer.setMouseNavEnabled(false);
  $('regionpresethint').textContent=`Click the centre of the ${regionPresetActive.name} on the slide. Esc cancels.`;
  updateRegionPresetControls();
}
function previewRegionPreset(center){
  if(!regionPresetActive||regionPresetPlacing)return;
  try{const points=regionPresetPoints(regionPresetActive,center,slide.dimensions);regionDraft=[...points,points[0]];}
  catch{regionDraft=[];}
  drawRegions();
}
async function placeRegionPreset(center){
  if(!regionPresetActive||regionPresetPlacing)return;
  const spec=regionPresetActive,points=regionPresetPoints(spec,center,slide.dimensions);
  regionPresetPlacing=true;updateRegionPresetControls();
  try{
    $('regionname').value=spec.name;
    if(typeof workflowMode!=='undefined'&&workflowMode==='ihc')$('regionkind').value=$('ihcscoring').value==='generic'?'hotspot':'tumour';
    await finishRegion(points);regionPresetActive=null;
    if(typeof workflowMode!=='undefined'&&workflowMode==='ihc'){
      $('ihcworkflow').value='manual';updateIhcMode();await updateIhcProtocol();
    }else{$('regionpanel').open=true;notice('Preset placed. Save regions to keep it.');}
  }finally{regionPresetPlacing=false;updateRegionPresetControls();}
}
$('regionpreset').onchange=()=>{cancelRegionPreset();regionPresetPreferences.kind=$('regionpreset').value;saveRegionPresetPreferences();updateRegionPresetControls(true);};
$('regiondiameter').onchange=()=>{cancelRegionPreset();regionPresetPreferences[$('regionpreset').value]=Number($('regiondiameter').value);saveRegionPresetPreferences();updateRegionPresetControls();};
action('regionpresetplace',startRegionPreset);action('regionpresetcancel',cancelRegionPreset);
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&regionMode==='preset')cancelRegionPreset();});
loadRegionPresetPreferences();
