'use strict';
let coverageData=null,coverageSequence=0,inspectionSequence=0,coverageOverlay=null;
const coverageViewers=new WeakSet();
const coverageColors={complete:'#25865b',failed:'#c43d3d',running:'#d99a16',pending:'#7a8189'};
function resetCoverage(){coverageSequence++;coverageData=null;coverageOverlay=null;$('coveragemodel').replaceChildren();$('coveragebatch').replaceChildren();$('coverageevidence').replaceChildren();$('scalecomparison').replaceChildren();$('coveragenote').textContent='Prepare or load a run to inspect coverage.';}
function visibleCoverageBatches(){return coverageData?.batches.filter(b=>b.pass_id===$('coveragepass').value)||[];}
async function refreshCoverage(){
 if(!job?.manifest){resetCoverage();return;}
 const jid=job.id,seq=++coverageSequence;const index=Number($('coveragemodel').value||0);
 const data=await api(`/api/runs/${jid}/coverage?model=${index}`);
 if(seq!==coverageSequence||job?.id!==jid)return;
 coverageData=data;
 $('coveragemodel').replaceChildren(...(data.models.length?data.models:['Not analyzed yet']).map((m,i)=>new Option(m,i)));$('coveragemodel').value=String(index);
 const pass=$('coveragepass').value;$('coveragepass').replaceChildren(...data.passes.map(p=>new Option(p.id==='architecture'?`Architecture ${job.manifest.field_settings?.second_pass||''}×`:'Primary',p.id)));
 if(data.passes.some(p=>p.id===pass))$('coveragepass').value=pass;
 $('coveragenote').textContent=data.note+' '+data.comparison;
 $('scalecomparison').replaceChildren();
 for(const p of data.passes){const card=el('section',undefined,'context-result');card.append(el('h3',p.id==='architecture'?'Architecture pass':'Primary pass'),el('p',`${p.complete}/${p.fields} fields completed · ${p.failed} failed · ${p.running} in progress · ${p.pending} pending`));
 const labels=Object.entries(p.labels);card.append(el('p',labels.length?'Saved batch labels (not a whole-slide vote):':'No saved batch findings yet.'));
 for(const [label,count] of labels)card.append(el('p',`${label.replaceAll('_',' ')} — ${count} batches`));const inspect=el('button','Inspect '+p.id+' findings');inspect.onclick=()=>{$('coveragepass').value=p.id;updateCoverageChoices();drawOverlays();inspectCoverageBatch().catch(e=>notice(e.message));};card.append(inspect);$('scalecomparison').append(card);}
 if(data.final){const combined=el('section',undefined,'context-result');combined.append(el('h3','Combined report'),el('strong',data.final.primary_dx.replaceAll('_',' ')),el('p',data.final.explanation));$('scalecomparison').append(combined);}
 updateCoverageChoices();drawOverlays();
}
function updateCoverageChoices(){const old=$('coveragebatch').value;$('coveragebatch').replaceChildren(...visibleCoverageBatches().map(b=>new Option(`Batch ${b.index+1} · ${b.status}${b.diagnosis?' · '+b.diagnosis:''}`,b.index)));if([...$('coveragebatch').options].some(o=>o.value===old))$('coveragebatch').value=old;}
function drawCoverage(item){
 if(!$('coverageenabled').checked||!coverageData||coverageData.run_id!==job?.id)return;
 const pass=$('coveragepass').value;
 if(coverageOverlay?.data!==coverageData||coverageOverlay.pass!==pass){
 const batches=visibleCoverageBatches(),byid=new Map(job.manifest.tiles.map(t=>[t.id,t]));
 const [w,h]=job.manifest.slide.dimensions,scale=2048/Math.max(w,h),canvas=document.createElement('canvas');canvas.width=Math.max(1,Math.round(w*scale));canvas.height=Math.max(1,Math.round(h*scale));const ctx=canvas.getContext('2d');ctx.scale(canvas.width/w,canvas.height/h);ctx.lineWidth=2/scale;
 for(const b of batches){ctx.fillStyle=coverageColors[b.status]+'55';ctx.strokeStyle=coverageColors[b.status];for(const id of b.tile_ids){const t=byid.get(id);if(t){ctx.fillRect(...t.rect);ctx.strokeRect(...t.rect);}}}
 canvas.style.pointerEvents='none';coverageOverlay={data:coverageData,pass,canvas,byid};
 }
 viewer.addOverlay({element:coverageOverlay.canvas,location:item.imageToViewportRectangle(0,0,...job.manifest.slide.dimensions),checkResize:false});
 if(!coverageViewers.has(viewer)){coverageViewers.add(viewer);viewer.addHandler('canvas-click',e=>{
   if(!e.quick||!$('coverageenabled').checked||maskMode!=='pan'||(typeof regionMode!=='undefined'&&regionMode!=='pan')||!coverageData||coverageData.run_id!==job?.id)return;
   const source=viewer.world.getItemAt(0),point=source.viewportToImageCoordinates(viewer.viewport.pointFromPixel(e.position));
   if(coverageOverlay?.data!==coverageData)return;
   const candidates=coverageOverlay.byid;
   const b=visibleCoverageBatches().find(b=>b.tile_ids.some(id=>{const [x,y,w,h]=candidates.get(id).rect;return point.x>=x&&point.y>=y&&point.x<x+w&&point.y<y+h;}));
   if(b){e.preventDefaultAction=true;$('coveragebatch').value=String(b.index);inspectCoverageBatch().catch(err=>notice(err.message));}
 });}
}
async function inspectCoverageBatch(){
 if(!coverageData||coverageData.run_id!==job?.id||!$('coveragebatch').value)return;
 const jid=job.id,index=Number($('coveragebatch').value),model=Number($('coveragemodel').value||0),seq=coverageSequence;
 const ticket=++inspectionSequence,pass=$('coveragepass').value;
 const current=()=>job?.id===jid&&ticket===inspectionSequence&&seq===coverageSequence&&$('coveragebatch').value===String(index)&&$('coveragepass').value===pass;
 const data=await api(`/api/runs/${jid}/coverage/${index}?model=${model}`);
 if(!current())return;
 const container=$('coverageevidence');container.replaceChildren(el('h3',`Batch ${index+1} — saved evidence`));
 if(data.read){container.append(el('strong',data.read.primary_dx.replaceAll('_',' ')),el('p',data.read.explanation));for(const region of data.read.regions||[])container.append(el('p',`${region.tile_ids.join(', ')}: ${region.morphology}`));for(const limit of data.read.limitations||[])container.append(el('p',limit));}
 else container.append(el('p',data.error||'No validated response saved for this batch.'));
 const ids=new Set(data.tile_ids);fly(job.manifest.tiles.filter(t=>ids.has(t.id)).map(t=>t.rect));
 if(coverageData.cache_cleared){container.append(el('p','Image cache was cleared. Saved text remains available.'));return;}
 const images=await api(`/api/runs/${jid}/batch/${index}`);
 if(!current())return;
 const gallery=el('div',undefined,'preview-images');for(const image of images.images){const figure=el('figure'),img=new Image();img.src='data:image/png;base64,'+image.png_base64;img.alt=image.id;figure.append(img,el('figcaption',image.id+' · exact submitted image'));gallery.append(figure);}container.append(gallery);
}
$('coveragepanel').addEventListener('toggle',()=>{if($('coveragepanel').open)refreshCoverage().catch(e=>notice(e.message));});
action('coveragerefresh',refreshCoverage);action('coverageinspect',inspectCoverageBatch);
$('coveragemodel').onchange=()=>{coverageData=null;$('coverageevidence').replaceChildren();refreshCoverage().catch(e=>notice(e.message));};
$('coveragepass').onchange=()=>{$('coverageevidence').replaceChildren();updateCoverageChoices();drawOverlays();};
$('coverageenabled').onchange=()=>{if($('coverageenabled').checked)refreshCoverage().catch(e=>notice(e.message));else drawOverlays();};
