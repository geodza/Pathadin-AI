'use strict';
/* Shared in-slide plan and evidence inspector. Never resolve a free-form
   citation as a URL or allow it to choose another slide. */
(() => {
  const cleanups = new WeakMap();
  const palette = ['#006abc','#bb4473','#695dca','#008771','#b9450c','#0b6066','#6b4840','#546d21'];
  const styles = [
    '.hpp{--ink:#163c39;--edge:#d6e3df;--teal:#14584e;color:var(--ink);font:13px/1.45 "Segoe UI",sans-serif;min-width:0}',
    '.hpp *{box-sizing:border-box}.hpp button,.hpp select,.hpp input{font:inherit;min-height:31px;border:1px solid #cadbd6;border-radius:6px;color:var(--teal);background:white;padding:5px 9px;margin:0;width:auto;min-width:0}',
    '.hpp button{font-weight:600;cursor:pointer}.hpp button:hover{background:#edf5f2}.hpp button:disabled{opacity:.5;cursor:default}',
    '.hpp label{display:flex;align-items:center;font-size:12px;gap:6px;margin:0;color:var(--ink)}.hpp input[type=checkbox]{min-height:0;width:14px;height:14px;accent-color:var(--teal)}',
    '.hpp .hp-flex{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.hpp .hp-between{justify-content:space-between}',
    '.hpp .hp-kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(100px,1fr));gap:7px;margin:9px 0}',
    '.hpp .hp-kpi{padding:9px 11px;background:#edf5f2;border-radius:7px;color:#516c65;font-size:12px}',
    '.hpp .hp-kpi b{display:block;color:var(--ink);font-size:19px;line-height:1.2;font-variant-numeric:tabular-nums}',
    '.hpp .hp-note{margin:5px 0;color:#516b67;font-size:12px;overflow-wrap:anywhere}.hpp .hp-bad{color:#a24525}',
    '.hpp .hp-layout{display:grid;grid-template-columns:minmax(0,1.8fr) minmax(255px,1fr);gap:13px;align-items:start}',
    '.hpp .hp-view{height:clamp(340px,52vh,670px);background:#eff3f2;border-radius:8px;overflow:hidden;border:1px solid var(--edge);position:relative;isolation:isolate}',
    '.hpp .hp-overlay{position:absolute;inset:0;width:100%;height:100%;z-index:2;pointer-events:none}',
    '.hpp .hp-legend{display:flex;gap:12px;flex-wrap:wrap;padding:6px 0 9px}.hpp .hp-swatch{display:inline-block;width:10px;height:10px;border-radius:2px}',
    '.hpp .hp-stack{min-width:0;display:grid;gap:7px}.hpp .hp-stack .hp-flex>input{flex:1;min-width:80px}',
    '.hpp .hp-list{max-height:clamp(175px,30vh,425px);overflow:auto;scrollbar-width:thin;padding-right:2px}',
    '.hpp .hp-field{display:block;background:white;width:100%;padding:8px 9px;margin:3px 0;text-align:left;border-left:4px solid var(--mark);overflow-wrap:anywhere}',
    '.hpp .hp-field[aria-pressed=true]{background:#e5f3ed;box-shadow:inset 0 0 0 1px var(--teal)}',
    '.hpp .hp-field[aria-pressed=false]:hover{background:#f3f8f6}.hpp .hp-field small{display:block;font:11px/1.45 Consolas,monospace;font-weight:400}',
    '.hpp .hp-selected{background:white;border:1px solid var(--edge);border-radius:8px;padding:10px;overflow-wrap:anywhere}',
    '.hpp .hp-primary{color:white;background:var(--teal);padding:7px 10px}.hpp .hp-primary:hover{background:#0d493f}',
    '.hpp .hp-audit{margin:9px 0 0;padding-top:8px;border-top:1px solid var(--edge);font-size:12px;overflow-wrap:anywhere}',
    '.hpp .hp-audit summary{cursor:pointer;color:var(--teal);font-weight:600}.hpp .hp-audit code{overflow-wrap:anywhere;white-space:normal}',
    '.hpp .hp-zoom{display:flex;gap:4px;align-items:center}.hpp .hp-links{margin:7px 0;max-height:110px;overflow:auto}',
    '.hpp dialog{max-width:95vw;width:min(960px,95vw);max-height:92vh;padding:14px;border:none;border-radius:12px;color:var(--ink)}',
    '.hpp dialog::backdrop{background:#13292480}.hpp .hp-pixels{margin-top:9px;overflow:auto;max-height:73vh;text-align:center;background:#f2f6f5}',
    '.hpp .hp-pixels img{display:block;max-width:100%;height:auto;margin:auto}.hpp .hp-pixels.hp-original img{max-width:none;width:auto;height:auto}',
    '.hpp{container-type:inline-size}@container(max-width:740px){.hpp .hp-layout{grid-template-columns:minmax(0,1fr)}.hpp .hp-view{height:350px}.hpp .hp-list{max-height:220px}}',
    '@media(max-width:780px){.hpp .hp-layout{grid-template-columns:minmax(0,1fr)}.hpp .hp-view{height:345px}}'
  ].join('\n');

  function tag(parent,kind,text,cls){
    const node=document.createElement(kind);
    if(cls)node.className=cls;
    if(text!=null)node.textContent=String(text);
    parent.append(node);
    return node;
  }
  function button(parent,text,fn,cls){
    const node=tag(parent,'button',text,cls);
    node.type='button';node.onclick=fn;
    return node;
  }
  function toggle(parent,text,state,fn,color){
    const label=tag(parent,'label');
    const box=tag(label,'input');box.type='checkbox';box.checked=state;
    if(color)tag(label,'i',null,'hp-swatch').style.backgroundColor=color;
    tag(label,'span',text);box.onchange=()=>fn(box.checked);
    return box;
  }
  const flex=(parent,between=false)=>tag(parent,'div',null,'hp-flex'+(between?' hp-between':''));
  const note=(parent,text)=>tag(parent,'div',text,'hp-note');
  const number=n=>Number(n).toLocaleString('en-US');
  const size=pair=>pair?.map(n=>Number(Number(n).toPrecision(6))).join(' × ')||'—';
  const compact=(id)=>id.split('-').slice(-2).join(' / ');

  window.drawProtocolPreview=function(container,{manifest,view,slideId,imageURL,maskURL,coverage,calls,focusIds=[]}){
    cleanups.get(container)?.();
    container.replaceChildren();
    const root=tag(container,'section',null,'hpp');
    tag(root,'style',styles);
    if(!manifest?.views?.[view]?.batches?.length){
      note(root,'Prepare one calibrated slide and a reviewed mask to inspect requests.');
      return ()=>root.remove();
    }
    const plan=manifest.views[view],fields=manifest.fields,links=plan.link==='none'?{}:(manifest.links||{});
    const batches=plan.batches,ids=plan.field_ids,allowed=new Set(ids);
    const sent=new Set((coverage?.sent||[]).filter(i=>allowed.has(i)));
    const confirmed=new Set((coverage?.confirmed||[]).filter(i=>allowed.has(i)));
    const focused=new Set((focusIds||[]).filter(i=>allowed.has(i)));
    const rejected=(focusIds||[]).filter(i=>!allowed.has(i)).length;
    const batchFor=new Map(),children=new Map();
    for(const [index,b] of batches.entries()){
      for(const id of b.field_ids)batchFor.set(id,index);
    }
    for(const [source,target] of Object.entries(links)){
      if(!allowed.has(source)||!allowed.has(target))continue;
      if(!children.has(target))children.set(target,[]);
      children.get(target).push(source);
    }
    let chosen=focused.values().next().value||ids[0],index=batchFor.get(chosen),related=new Set();
    let viewer,layer,maskImage,showMask=false,disposed=false,scheduled=0,mode='plan',nextLoad=0;
    const visible=new Set(plan.grids),colors=new Map(plan.grids.map((g,i)=>[g,palette[i%palette.length]]));
    const head=flex(root,true);
    tag(head,'strong',view.replaceAll('_',' ')+' · '+size(manifest.slide.dimensions)+' px');
    tag(head,'span',size(manifest.slide.mpp)+' µm/px · '+manifest.slide.mpp_source);
    const kpis=tag(root,'div',null,'hp-kpis');
    const counts=[['Planned fields',number(ids.length)],['Image batches',number(batches.length)],
                  ['Calls / model',number(calls??plan.planned_calls)],['Sent',number(sent.size)+' / '+number(ids.length)],
                  ['Acknowledged',number(confirmed.size)+' / '+number(ids.length)]];
    for(const [label,value] of counts){
      const metric=tag(kpis,'div',null,'hp-kpi');tag(metric,'b',value);tag(metric,'span',label);
    }
    note(root,'Field acknowledgement records returned IDs. It cannot establish visual attention. Calls exclude retries.');
    if(rejected)note(root,number(rejected)+' unresolved evidence ID(s) excluded from navigation.').classList.add('hp-bad');
    const layout=tag(root,'div',null,'hp-layout'),left=tag(layout,'div',null,'hp-stack'),right=tag(layout,'div',null,'hp-stack');
    const tools=flex(left,true),zoom=tag(tools,'div',null,'hp-zoom');
    const zoomOut=button(zoom,'−',()=>viewer?.viewport.zoomBy(.65));
    const zoomIn=button(zoom,'+',()=>viewer?.viewport.zoomBy(1.55));
    zoomIn.setAttribute('aria-label','Zoom in');zoomOut.setAttribute('aria-label','Zoom out');
    button(zoom,'Fit slide',()=>viewer?.viewport.goHome());
    button(zoom,'Fit field',()=>locate(chosen));
    const filter=tag(tools,'select');filter.setAttribute('aria-label','Coverage display');
    for(const [id,title] of [['plan','All fields'],['sent','Sent'],['confirmed','Acknowledged'],
                             ['unsent','Unsent'],['missing','Unacknowledged'],['batch','This batch'],['cited','Cited fields']]){
      if(id!=='cited'||focused.size)filter.add(new Option(title,id));
    }
    filter.onchange=()=>{mode=filter.value;paint();};
    const surface=tag(left,'div',null,'hp-view');
    surface.setAttribute('aria-label','Slide grid and evidence positions');
    const legends=tag(left,'div',null,'hp-legend');
    for(const grid of plan.grids){
      toggle(legends,grid,true,v=>{if(v)visible.add(grid);else visible.delete(grid);paint();},colors.get(grid));
    }
    if(maskURL)toggle(legends,'Reviewed mask',false,v=>{showMask=v;paint();},'#2aab7f');
    note(left,'Click a rectangle to inspect its field. Amber marks the selection. Green marks linked fields. Rectangles show input extents.');
    const coverageBlock=tag(left,'div',null,'hp-audit');
    tag(coverageBlock,'strong','Mask revision · '+manifest.mask.revision);
    for(const grid of plan.grids){
      const g=manifest.grids[grid];
      const row=note(coverageBlock,[grid,number(g.selected)+' tissue fields',
        number(g.context_fields)+' extra context',number(g.skipped)+' off mask',
        number(g.mask_pixels_uncovered)+' uncovered mask pixels'].join(' · '));
      if(g.mask_pixels_uncovered)row.classList.add('hp-bad');
    }
    const heading=flex(right,true);tag(heading,'strong','Request contents');
    const prev=button(heading,'Previous',()=>change(index-1)),next=button(heading,'Next',()=>change(index+1));
    const jump=flex(right);
    const batchInput=tag(jump,'input');batchInput.type='number';batchInput.min=1;batchInput.max=batches.length;
    batchInput.setAttribute('aria-label','Batch number');
    tag(jump,'span','of '+number(batches.length));
    button(jump,'Go',()=>change(+batchInput.value-1));
    batchInput.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();change(+batchInput.value-1);}};
    const byId=flex(right);
    const lookup=tag(byId,'input');lookup.placeholder='Find an exact field ID';lookup.setAttribute('aria-label','Find a reviewed field by ID');
    const status=note(right,'');status.setAttribute('role','status');
    function find(){
      const id=lookup.value.trim();
      if(allowed.has(id)){select(id,true);lookup.value='';}
      else{status.textContent='That field was not part of this view.';status.classList.add('hp-bad');}
    }
    button(byId,'Find',find);
    lookup.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();find();}};
    const files=tag(right,'div',null,'hp-list'),selected=tag(right,'div',null,'hp-selected');
    const audit=tag(right,'details',null,'hp-audit');
    tag(audit,'summary','Request sizes and checksums');
    const details=tag(audit,'div');
    const dialog=tag(root,'dialog');
    const dialogHead=flex(dialog,true),dialogTitle=tag(dialogHead,'strong');
    const enlarge=button(dialogHead,'Actual pixels',()=>{
      const actual=pixels.classList.toggle('hp-original');enlarge.textContent=actual?'Fit image':'Actual pixels';
    });
    button(dialogHead,'Close',()=>dialog.close());
    const pixels=tag(dialog,'div',null,'hp-pixels');
    dialog.addEventListener('close',()=>{nextLoad++;pixels.replaceChildren();});
    async function open(id){
      if(!batches[index].image_ids.includes(id))return;
      const ticket=++nextLoad;
      dialogTitle.textContent=fields[id].grid+' · '+size(fields[id].output_px)+' px';
      pixels.classList.remove('hp-original');enlarge.textContent='Actual pixels';
      pixels.replaceChildren();note(pixels,'Loading exact PNG…');
      if(!dialog.open)dialog.showModal();
      try{
        const url=await imageURL(id);
        if(disposed||ticket!==nextLoad)return;
        const img=new Image();img.alt='Input image '+id;img.src=url;
        await img.decode();
        if(ticket===nextLoad)pixels.replaceChildren(img);
      }catch(e){if(ticket===nextLoad)pixels.textContent='Could not open this PNG. '+e.message;}
    }
    function relatedIds(id){
      if(links[id]&&allowed.has(links[id]))return [links[id]];
      return children.get(id)||[];
    }
    function display(){
      const b=batches[index],f=fields[chosen];
      prev.disabled=!index;next.disabled=index===batches.length-1;batchInput.value=index+1;
      status.classList.remove('hp-bad');
      status.textContent=b.field_ids.length+' fields · '+b.image_ids.length+' PNGs · '+number(b.base64_bytes)+' base64 bytes';
      const lastScroll=files.scrollTop;
      files.replaceChildren();let current;
      for(const [n,id] of b.image_ids.entries()){
        const img=fields[id],map=img.grid==='locator';
        const row=button(files,'',()=>map?open(id):select(id,true),'hp-field');
        row.style.setProperty('--mark',colors.get(img.grid)||'#77938b');
        row.setAttribute('aria-pressed',String(id===chosen));
        row.title=id;
        tag(row,'span',(n+1)+' · '+(map?'Open slide map':img.grid)+' · '+number(img.bytes)+' B');
        tag(row,'small',id);
        tag(row,'small',size(img.output_px)+' px · '+size(img.mpp)+' µm/px');
        if(!map)tag(row,'small',(sent.has(id)?'Sent':'Planned')+(confirmed.has(id)?' · acknowledged':''));
        if(id===chosen)current=row;
      }
      files.scrollTop=lastScroll;
      if(current){
        const viewBox=files.getBoundingClientRect(),box=current.getBoundingClientRect();
        if(box.top<viewBox.top||box.bottom>viewBox.bottom)files.scrollTop+=box.top-viewBox.top;
      }
      selected.replaceChildren();
      tag(selected,'strong',f.grid+' · '+size(f.valid_px)+' valid px');
      note(selected,'Level 0 · ['+f.rect.join(', ')+'] · '+size(f.physical_size_um)+' µm');
      if(f.effective_mpp)note(selected,'Valid area · '+size(f.effective_mpp)+' µm/px after rounding');
      if(f.context_only)note(selected,'Additional architectural context required by a field centre.');
      if(f.mpp.some((v,i)=>v<manifest.slide.mpp[i]))note(selected,'Output is finer than the source on at least one axis.').classList.add('hp-bad');
      button(selected,'Open exact PNG',()=>open(chosen),'hp-primary');
      if(related.size){
        note(selected,'Linked fields · '+number(related.size));
        const linksBox=tag(selected,'div',null,'hp-flex hp-links');
        for(const id of related){
          const go=button(linksBox,fields[id].grid+' '+compact(id),()=>select(id,true));
          go.title=id;
        }
      }
      details.replaceChildren();
      for(const [model,bytes] of Object.entries(b.request_bytes||{})){
        note(details,model+' · '+number(bytes)+' / '+number(b.max_request_bytes)+' request bytes');
      }
      note(details,'Batch SHA-256');tag(details,'code',b.plan_hash);
      note(details,'Encoded size · '+number(f.base64_bytes)+' base64 bytes');
      note(details,'PNG SHA-256');tag(details,'code',f.sha256);
    }
    function change(n){
      if(!Number.isInteger(n)||n<0||n>=batches.length){batchInput.value=index+1;return;}
      select(batches[n].field_ids[0],true);
    }
    function select(id,zoomTo){
      if(!allowed.has(id))return;
      chosen=id;index=batchFor.get(id);related=new Set(relatedIds(id));
      display();paint();if(zoomTo)locate(id);
    }
    function locate(id){
      if(!viewer?.world.getItemCount()||!allowed.has(id))return;
      const [x,y,w,h]=fields[id].rect;
      viewer.viewport.fitBounds(viewer.world.getItemAt(0).imageToViewportRectangle(
        x-w*.1, y-h*.1, w*1.2, h*1.2));
    }
    function enabled(id){
      if(!visible.has(fields[id].grid))return false;
      switch(mode){
        case 'sent':return sent.has(id);
        case 'confirmed':return confirmed.has(id);
        case 'unsent':return !sent.has(id);
        case 'missing':return sent.has(id)&&!confirmed.has(id);
        case 'batch':return batchFor.get(id)===index;
        case 'cited':return focused.has(id);
        default:return true;
      }
    }
    function paint(){
      if(disposed||scheduled||!layer)return;
      scheduled=requestAnimationFrame(()=>{
        scheduled=0;
        if(disposed||!viewer?.world.getItemCount())return;
        const width=viewer.container.clientWidth,height=viewer.container.clientHeight;
        if(!width||!height)return;
        const ratio=Math.min(2,window.devicePixelRatio||1);
        if(layer.width!==Math.round(width*ratio)||layer.height!==Math.round(height*ratio)){
          layer.width=Math.round(width*ratio);layer.height=Math.round(height*ratio);
        }
        const item=viewer.world.getItemAt(0), vp=viewer.viewport;
        const pixel=(x,y)=>vp.pixelFromPoint(item.imageToViewportCoordinates(x,y,true),true);
        const origin=pixel(0,0),factor=(pixel(1000,0).x-origin.x)/1000;
        const ctx=layer.getContext('2d');ctx.setTransform(ratio,0,0,ratio,0,0);
        ctx.clearRect(0,0,width,height);
        if(showMask&&maskImage?.naturalWidth){
          ctx.globalAlpha=.35;
          ctx.drawImage(maskImage,origin.x,origin.y,...manifest.slide.dimensions.map(d=>d*factor));
          ctx.globalAlpha=1;
        }
        const active=[];
        function draw(id,highlight){
          const f=fields[id], [x,y,w,h]=f.rect;
          const a=origin.x+x*factor,b=origin.y+y*factor,c=w*factor,d=h*factor;
          if(a+c<0||b+d<0||a>width||b>height)return;
          const color=id===chosen?'#c06a00':related.has(id)?'#00815a':focused.has(id)?'#9742ae':null;
          if(!highlight&&color){active.push(id);return;}
          if(color){ctx.fillStyle=color+'1e';ctx.fillRect(a,b,c,d);}
          ctx.strokeStyle=color||colors.get(f.grid);
          ctx.lineWidth=color?2.5:1;ctx.globalAlpha=color?1:.64;
          ctx.setLineDash(f.context_only?[5,4]:[]);
          ctx.strokeRect(a,b,c,d);
          if(color&&c>122&&d>36){
            const name=compact(id);
            ctx.font='11px Consolas, monospace';ctx.fillStyle=color;
            ctx.fillRect(a,b,116,18);ctx.fillStyle='white';ctx.fillText(name,a+5,b+13);
          }
          ctx.globalAlpha=1;
        }
        for(const id of ids)if(enabled(id))draw(id,false);
        for(const id of active)if(id!==chosen)draw(id,true);
        if(active.includes(chosen))draw(chosen,true);
      });
    }
    select(chosen,false);
    if(!window.OpenSeadragon||!slideId){
      note(surface,'The interactive slide requires the original registered image.');
    }else{
      viewer=window.OpenSeadragon({element:surface,tileSources:'/api/slides/'+encodeURIComponent(slideId)+'/slide.dzi',
        showNavigationControl:false,showNavigator:false,animationTime:.32,blendTime:.12,
        maxZoomPixelRatio:3,visibilityRatio:.6,constrainDuringPan:true,
        gestureSettingsMouse:{scrollToZoom:true,clickToZoom:false}});
      layer=tag(viewer.container,'canvas',null,'hp-overlay');layer.setAttribute('aria-hidden','true');
      if(maskURL){
        maskImage=new Image();maskImage.onload=paint;
        maskImage.onerror=()=>note(coverageBlock,'Reviewed mask unavailable.').classList.add('hp-bad');
        maskImage.src=maskURL;
      }
      viewer.addHandler('open',()=>{paint();if(focused.size)locate(chosen);});
      let warned=false;
      function warnOnce(text){
        if(warned||disposed)return;
        warned=true;
        const warning=note(coverageBlock,text);
        warning.classList.add('hp-bad');warning.setAttribute('role','alert');
      }
      viewer.addHandler('open-failed',()=>warnOnce('The slide source could not be opened.'));
      viewer.addHandler('tile-load-failed',()=>warnOnce('Some slide tiles failed to load. Check the original file and reopen the preview before review.'));
      viewer.addHandler('animation',paint);viewer.addHandler('animation-finish',paint);viewer.addHandler('resize',paint);
      viewer.addHandler('canvas-click',e=>{
        if(!e.quick||!viewer.world.getItemCount())return;
        const item=viewer.world.getItemAt(0);
        const point=item.viewportToImageCoordinates(viewer.viewport.pointFromPixel(e.position,true),true);
        const hits=ids.filter(id=>{
          if(!enabled(id))return false;
          const [x,y,w,h]=fields[id].rect;
          return point.x>=x&&point.x<x+w&&point.y>=y&&point.y<y+h;
        });
        hits.sort((a,b)=>fields[a].rect[2]*fields[a].rect[3]-fields[b].rect[2]*fields[b].rect[3]);
        if(hits.length)select(hits[(hits.indexOf(chosen)+1)%hits.length],false);
      });
    }
    const cleanup=()=>{
      if(disposed)return;
      disposed=true;nextLoad++;
      if(scheduled)cancelAnimationFrame(scheduled);
      if(maskImage){maskImage.onload=null;maskImage.onerror=null;}
      if(dialog.open)dialog.close();
      viewer?.destroy();root.remove();cleanups.delete(container);
    };
    cleanups.set(container,cleanup);
    return cleanup;
  };
})();
