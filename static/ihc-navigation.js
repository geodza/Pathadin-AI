'use strict';
let ihcAreasPage=0,ihcAreasRun=null,ihcAreasKey=null,ihcAreasRequest=0;
const ihcAreaButtons=new Map();

async function locateIhcField(){
  if(!ihcField||!ihcRun||ihcRun.slide_id!==slide?.id)throw Error('Open the matching IHC slide and select a saved field first.');
  if(!viewer?.world.getItemCount())throw Error('The slide viewer is still loading. Try Locate on slide again when the image appears.');
  const sid=slide.id,rid=ihcRun.id,index=ihcField.index;
  setIhcView('cells'); // Keep both the slide and its cell review visible.
  $('slideview').scrollIntoView({block:'nearest',behavior:'smooth'});
  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
  if(slide?.id!==sid||ihcRun?.id!==rid||ihcField?.index!==index)return;
  const [x,y,w,h]=ihcField.field.core,pad=.15*Math.max(w,h);
  const left=Math.max(0,x-pad),top=Math.max(0,y-pad);
  fly([[left,top,Math.min(slide.dimensions[0],x+w+pad)-left,Math.min(slide.dimensions[1],y+h+pad)-top]]);
  drawOverlays();
}

function markIhcAreaSelection(){
  for(const [index,button]of ihcAreaButtons)button.setAttribute('aria-pressed',String(ihcField?.index===index));
}

async function inspectSavedIhcArea(index){
  requireIhcSavedMask();
  if(ihcBusy)return;
  if(!ihcRun?.completed.includes(index))throw Error('This field has not finished counting yet.');
  const alreadySelected=ihcFieldRunId===ihcRun.id&&ihcField?.index===index;
  ihcBusy=true;ihcControls();
  try{await showIhcField(index);if(alreadySelected)await locateIhcField();}
  finally{ihcBusy=false;ihcControls();}
}

async function renderIhcAreas(force=false){
  if(!ihcRun||ihcRun.slide_id!==slide?.id){
    ++ihcAreasRequest;ihcAreasRun=null;ihcAreasKey=null;ihcAreasPage=0;ihcAreaButtons.clear();
    $('ihcarealist').replaceChildren();$('ihcareastatus').textContent='Preview a counting area to see its saved fields here.';
    $('ihcareaprev').disabled=true;$('ihcareanext').disabled=true;return;
  }
  const rid=ihcRun.id;
  if(ihcAreasRun!==rid){ihcAreasRun=rid;ihcAreasPage=0;}
  ihcAreasPage=Math.min(ihcAreasPage,Math.max(0,Math.ceil(ihcRun.completed.length/8)-1));
  const key=`${rid}:${ihcRun.revision}:${ihcRun.completed.length}:${ihcAreasPage}`;
  if(!force&&key===ihcAreasKey){markIhcAreaSelection();return;}
  const request=++ihcAreasRequest;ihcAreasKey=key;
  try{
    const page=await api(`/api/ihc/runs/${rid}/areas?page=${ihcAreasPage}&limit=8`);
    if(request!==ihcAreasRequest||ihcRun?.id!==rid||slide?.id!==ihcRun.slide_id)return;
    ihcAreaButtons.clear();$('ihcarealist').replaceChildren();
    for(const area of page.items){
      const button=el('button',undefined,'ihc-area-card');button.type='button';
      const thumb=el('img');thumb.src=`/api/ihc/runs/${rid}/fields/${area.index}/thumbnail.jpg`;thumb.alt=`Field ${area.index+1}`;thumb.loading='lazy';
      const caption=el('span');caption.append(el('strong',`Field ${area.index+1}`),el('small',`${area.negative} negative · ${area.positive} positive`));
      button.append(thumb,caption);button.title='Review masks and locate this field on the slide';
      button.onclick=()=>inspectSavedIhcArea(area.index).catch(e=>notice(e.message));
      $('ihcarealist').append(button);ihcAreaButtons.set(area.index,button);
    }
    $('ihcareastatus').textContent=page.total?`${page.offset+1}–${page.offset+page.items.length} of ${page.total} saved fields · click to locate and review`:'No fields saved yet.';
    $('ihcareaprev').disabled=ihcAreasPage===0;$('ihcareanext').disabled=page.offset+page.items.length>=page.total;
    markIhcAreaSelection();
    drawOverlays();
  }catch(e){if(request===ihcAreasRequest){ihcAreasKey=null;$('ihcareastatus').textContent=`Could not load saved fields: ${e.message}`;}}
}

function drawIhcFieldBoundaries(item){
  if(!ihcRun||ihcRun.slide_id!==slide?.id)return;
  const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');
  svg.setAttribute('viewBox',`0 0 ${slide.dimensions.join(' ')}`);svg.style.pointerEvents='none';
  const done=new Set(ihcRun.completed),selected=ihcField?.index;
  for(const f of ihcRun.plan.fields){
    if(f.index!==selected&&(!done.has(f.index)||!$('ihcareabounds').checked))continue;
    const rect=document.createElementNS(ns,'rect');
    for(const [name,value]of Object.entries({x:f.core[0],y:f.core[1],width:f.core[2],height:f.core[3],fill:'none',stroke:f.index===selected?'#d17a00':'#208b80','stroke-width':f.index===selected?3:1.5,'vector-effect':'non-scaling-stroke'}))rect.setAttribute(name,value);
    svg.append(rect);
  }
  viewer.addOverlay({element:svg,location:item.imageToViewportRectangle(0,0,...slide.dimensions),checkResize:false});
}
$('ihcareaprev').onclick=()=>{if(ihcAreasPage>0){ihcAreasPage--;renderIhcAreas(true);}};
$('ihcareanext').onclick=()=>{ihcAreasPage++;renderIhcAreas(true);};
$('ihcareabounds').onchange=drawOverlays;
renderIhcAreas();
