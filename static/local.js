'use strict';
// Local inference uses the same OpenSeadragon image frame as the region and mask editors.
window.localModels = (() => {
  const ui = key => $('lm' + key);
  const apiRoot = '/api/local/';
  const byId = id => apiRoot + 'jobs/' + id;
  const isHere = () => workflowMode === 'local';
  const names = {preview:'Preview', whole:'Entire slide', tissue:'Tissue', region:'Polygon'};
  const colours = ['#1672ca','#d53554','#008b71','#e6830c','#8945bd','#007d95','#725031'];
  const colour = i => colours[i] || 'hsl('+(i*137.5%360)+' 70% 41%)';
  const fmt = n => Number(n).toLocaleString();
  const sum = l => l.reduce((a,b)=>a+b,0);
  const loaded = () => Boolean(viewer?.world.getItemCount());
  let library=[], run=null, point=null, layer=null, points=null, bins=null, pollId, viewId;
  let generation=0, seq=0, refreshing=false, submitting=false, density=false, drawn=[], hidden=new Set();
  let requestedRun=null,historyLoading=false,heatCache=null;
  const chosen = () => library.find(m=>m.id===ui('Model').value);
  const busy = () => ['running','pausing'].includes(run?.status);
  const fail = err => {
    ui('Error').hidden=!err;
    ui('Error').textContent=err?.message || err || '';
    if (err) notice(ui('Error').textContent);
  };
  const safe = fn => async (...args) => {try{await fn(...args);}catch(e){fail(e);}};
  const on = (id,fn) => {ui(id).onclick=safe(fn);};
  function populateRegions(){
    const prev=ui('Region').value;
    const items=regionData.regions.filter(r=>!['artifact','exclusion'].includes(r.kind));
    ui('Region').replaceChildren(...items.map(r=>new Option(r.name,r.id)));
    if(!items.length)ui('Region').add(new Option('No saved polygons',''));
    if(items.some(r=>r.id===prev))ui('Region').value=prev;
  }
  function controls(){
    const scope=ui('Scope').value, m=chosen();
    const calibrated=slide?.mpp?.every(n=>Number.isFinite(n)&&n>0);
    const warning=slide&&!calibrated?'Enter both measured µm/px values and reopen the image.':
      m&&slide&&Math.max(...slide.mpp)>m.mpp*1.01?'Source is coarser than this model. Tiles will be upsampled.':'';
    ui('ScopeHint').textContent=warning || {
      preview:'Pan to a target. Run one field at the centre of the viewer.',
      whole:'Includes blank glass. Large slides may take a long time. Saved exclusions apply.',
      region:'Only detections inside the selected polygon are included.',
      tissue:'Detect tissue, check the boundary and save the reviewed mask first.'
    }[scope];
    ui('ScopeHint').classList.toggle('lm-caution',!!warning);
    ui('RegionBox').hidden=scope!=='region';
    ui('Mask').hidden=scope!=='tissue';
    ui('Spec').textContent=m?[m.stain,m.edge+' px',m.mpp+' µm/px',m.labels.length+' classes'].join(' · '):'Import SoftCTM or a compatible ONNX detector.';
    ui('Install').hidden=!!m||refreshing;
    ui('Start').disabled=!!(submitting||busy()||refreshing||historyLoading||!m||!loaded()||!calibrated||!ui('Device').value);
    ui('Start').textContent=submitting?'Planning tiles…':busy()?'Running…':scope==='preview'?'Run preview':'Run analysis';
    ui('Pause').hidden=!run||run.status==='complete';
    ui('Pause').disabled=submitting||run?.status==='pausing';
    ui('Pause').textContent=busy()?(run.status==='pausing'?'Pausing…':'Pause after this tile'):'Resume run';
    for (const id of ['Fit','Draw','Pan','Polygon','Mask'])ui(id).disabled=!loaded();
    for (const id of ['Device','Model','Scope'])ui(id).disabled=busy()||submitting||refreshing;
    ui('History').disabled=historyLoading||busy()||submitting||!ui('History').options.length||(!run&&ui('History').options.length===1);
    ui('Locate').hidden=!run;
    ui('Clear').hidden=!run||busy()||submitting;
    ui('UseHE').hidden=!workflowSessions.he?.slide||workflowSessions.he.slide.id===slide?.id;
    for (const id of ['Recent','UseHE','Manage'])ui(id).disabled=busy()||submitting;
    if(isHere())for(const id of ['open','browse'])$(id).disabled=busy()||submitting;
    ui('Finish').hidden=ui('Undo').hidden=regionMode!=='draw';
    ui('Polygon').hidden=regionMode==='draw';
    ui('Pan').setAttribute('aria-pressed',String(regionMode==='pan'&&maskMode==='pan'));
    updateHint();
    paint();
  }
  function updateHint(){
    ui('ViewMessage').textContent=regionMode==='draw'?'Click vertices · Esc cancels':!loaded()?'':!ui('Visible').checked?'Overlay hidden':bins?
      (density?'Density · darker means more detections':'Density · zoom in to review'):points?fmt(drawn.length)+' visible · click to review':
      ui('Scope').value==='preview'?'Dashed outline marks preview field':'';
  }
  function specLine(m){return [m.name,m.version,m.stain,m.mpp+' µm/px',m.id.slice(0,8)].join(' · ');}
  async function loadLibrary(id){
    if(refreshing)return;
    refreshing=true;controls();
    const old=id||ui('Model').value,device=ui('Device').value;
    try{
      const data=await api(apiRoot+'models');
      library=data.models.sort((a,b)=>Number(b.format==='softctm')-Number(a.format==='softctm'));
      ui('Model').replaceChildren(...library.map(m=>new Option(m.name+(m.format==='softctm'?'':' · '+m.version+' / '+m.id.slice(0,5)),m.id)));
      if(!library.length)ui('Model').add(new Option('No models installed',''));
      if(library.some(m=>m.id===old))ui('Model').value=old;
      ui('Device').replaceChildren(...data.devices.map(d=>new Option(d.name,d.id)));
      if(data.devices.some(d=>d.id===device))ui('Device').value=device;
      else if(data.devices.some(d=>d.id==='cuda'))ui('Device').value='cuda';
      if(!data.devices.length)ui('Device').add(new Option('ONNX Runtime unavailable',''));
      ui('Library').replaceChildren();
      for (const m of library){
        const row=el('div',undefined,'lm-entry'), info=el('div');
        info.append(el('strong',m.name),el('p',specLine(m),'lm-note'));
        const details=el('details');details.append(el('summary','Model details'),el('pre',JSON.stringify(m,null,2)));
        info.append(details);
        const use=el('button','Select','secondary');use.disabled=busy()||submitting;
        use.onclick=()=>{ui('Model').value=m.id;ui('Modal').close();controls();};
        row.append(info,use);ui('Library').append(row);
      }
    }finally{refreshing=false;controls();}
  }
  function formatChanged(){
    const soft=ui('Format').value==='softctm';
    ui('Soft').hidden=!soft;ui('TissueFile').required=soft;
    ui('Custom').disabled=ui('Custom').hidden=soft;
    ui('FileLabel').textContent=soft?'cell_detection_20x.onnx':'ONNX detector';
    ui('Shape').textContent=ui('Format').value==='xyxy'?'Rows of x₁, y₁, x₂, y₂, score and zero-based class. Use pixel coordinates.':
      'Raw YOLO output, four box channels plus one score per class, without objectness. Use pixel coordinates.';
  }
  function manage(){
    ui('ImportStatus').textContent='';
    if(!ui('File').files.length)ui('Format').value=library.some(m=>m.format==='softctm')?'yolo':'softctm';
    formatChanged();ui('Modal').showModal();
  }
  on('Manage',manage);on('Install',manage);on('Close',()=>ui('Modal').close());
  function canReplace(){
    if(maskDirty||regionDirty||regionDraft.length)throw Error('Save or discard current edits before switching slides.');
    if(busy()||submitting)throw Error('Pause the current run first.');
  }
  on('UseHE',()=>{
    canReplace();const s=workflowSessions.he;
    if(!s?.slide)return;
    activateSlide(s.slide);
    if(s.bounds)viewer.addOnceHandler('open',()=>viewer.viewport.fitBounds(s.bounds,true));
  });
  on('RecentClose',()=>ui('RecentModal').close());
  on('Recent',async()=>{
    canReplace();const dlg=ui('RecentModal'),list=ui('RecentList'),note=ui('RecentNote');
    list.replaceChildren();note.textContent='Reading saved runs…';dlg.showModal();
    try{
      const {runs}=await api(apiRoot+'recent');
      note.textContent=runs.length?'The source slide must still be in its original location.':'No saved local runs yet.';
      for(const row of runs){
        const entry=el('div',undefined,'lm-entry'),info=el('div'),load=el('button','Open','secondary');
        info.append(el('strong',row.name),el('p',[row.model,names[row.scope],row.status,new Date(row.created_at).toLocaleString()].join(' · '),'lm-note'));
        load.onclick=async()=>{
          try{
            load.disabled=true;const source=await api(byId(row.id)+'/slide');
            if(!dlg.open)return;
            requestedRun=row.id;$('path').value='';activateSlide(source);dlg.close();
          }catch(err){note.textContent=err.message;note.scrollIntoView({block:'nearest'});}
          finally{load.disabled=false;}
        };
        entry.append(info,load);list.append(entry);
      }
    }catch(err){note.textContent=err.message;}
  });
  ui('Format').onchange=formatChanged;
  ui('Form').onsubmit=async e=>{
    e.preventDefault();
    const form=new FormData(),kind=ui('Format').value;
    const triple=id=>ui(id).value.split(',').map(v=>v.trim()?Number(v):null);
    const recipe=kind==='softctm'?{format:kind}:{
      format:kind,name:ui('Name').value,version:ui('Version').value,stain:ui('Stain').value,edge:+ui('Edge').value,
      mpp:+ui('MPP').value,labels:ui('Names').value.split(',').map(v=>v.trim()),scale:+ui('Scale').value,mean:triple('Mean'),std:triple('Std')
    };
    form.append('recipe',JSON.stringify(recipe));form.append('model',ui('File').files[0]);
    if(kind==='softctm')form.append('tissue',ui('TissueFile').files[0]);
    const status=ui('ImportStatus');
    status.textContent='Checking the model and running a test tile…';ui('Submit').disabled=true;
    try{
      const r=await fetch(apiRoot+'models',{method:'POST',headers:{'x-pathadinai-token':token},body:form});
      const result=await r.json();if(!r.ok)throw Error(apiErrorMessage(result.detail));
      await loadLibrary(result.id);ui('Form').reset();ui('Modal').close();notice(result.name+' is ready.');
    }catch(err){status.textContent=err.message;}finally{ui('Submit').disabled=false;}
  };
  function renderLabels(){
    ui('Labels').replaceChildren();
    const labels=run?.labels||chosen()?.labels||[];
    labels.forEach((name,i)=>{
      const row=el('label',undefined,'lm-class'),check=el('input'),key=el('span'),count=el('strong',run?fmt(run.counts[i]):'—');
      check.type='checkbox';check.checked=!hidden.has(i);
      check.onchange=()=>{if(check.checked)hidden.delete(i);else hidden.add(i);heatCache=null;select(null);};
      key.style.background=colour(i);row.append(check,key,el('span',name),count);ui('Labels').append(row);
    });
  }
  function render(){
    ui('Metrics').hidden=ui('RunState').hidden=!run;
    ui('ResultName').textContent=!run?'Run a preview to inspect detections and make corrections.':
      [run.model_name,names[run.scope],run.device.toUpperCase(),run.status,run.upsampled?'upsampled':''].filter(Boolean).join(' · ');
    ui('Exclusions').textContent=run?fmt(run.excluded)+' excluded · '+(run.status==='complete'?'all processed tiles':'partial results'):'';
    if(run){
      const total=sum(run.counts);
      ui('Count').textContent=fmt(total);
      ui('CountLabel').textContent=total===1?'detection':'detections';
      ui('Bar').replaceChildren(...run.counts.map((n,i)=>{
        const mark=el('span');mark.style.width=(100*n/(total||1))+'%';mark.style.background=colour(i);return mark;
      }));
      ui('Status').textContent=run.status+' · '+fmt(run.done)+' / '+fmt(run.total)+' tiles';
      ui('Progress').max=Math.max(1,run.total);ui('Progress').value=run.done;
      let opt=[...ui('History').options].find(o=>o.value===run.id);
      if(!opt){opt=new Option('',run.id);ui('History').add(opt,0);}
      opt.textContent=names[run.scope]+' · '+run.model_name+' · '+new Date(run.created_at).toLocaleString()+' · '+run.status;
      ui('History').value=run.id;
    }
    for(const [id,ext]of [['CSV','csv'],['Geo','geojson']]){
      const a=ui(id);a.classList.toggle('disabled',!run?.done);
      if(run?.done)a.href=byId(run.id)+'/export.'+ext;else a.removeAttribute('href');
    }
    renderLabels();controls();
  }
  function select(p){
    point=p;ui('Edit').hidden=!p;
    if(p){
      ui('PointTitle').textContent='Detection '+p.id;
      ui('PointInfo').textContent='Original · '+run.labels[p.original]+' · score '+p.score.toFixed(3)+(p.excluded?' · excluded':'');
      ui('Class').replaceChildren(...run.labels.map((name,i)=>new Option(name,i)));ui('Class').value=p.label;
      ui('Drop').textContent=p.excluded?'Include':'Exclude';
      ui('Restore').disabled=p.label===p.original&&!p.excluded;
    }
    paint();
  }
  async function review(action){
    if(!point||!run)return;
    const p=point,id=run.id;
    const body={id:p.id,revision:p.revision,label:action==='reset'?p.original:action==='save'?+ui('Class').value:p.label,
      excluded:action==='reset'?false:action==='toggle'?!p.excluded:p.excluded};
    const result=await api(byId(id)+'/review',body);
    if(run?.id!==id)return;
    if(body.excluded)ui('ShowExcluded').checked=true;
    if(result.revision>=run.revision)run=result;
    if(point===p)select(null);
    render();await requestView();
  }
  on('Save',()=>review('save'));on('Drop',()=>review('toggle'));on('Restore',()=>review('reset'));on('Deselect',()=>select(null));
  function rect(){
    const b=viewer.world.getItemAt(0).viewportToImageRectangle(viewer.viewport.getBounds(true));
    const x=Math.max(0,b.x),y=Math.max(0,b.y);
    return {x,y,w:Math.min(slide.dimensions[0],b.x+b.width)-x,h:Math.min(slide.dimensions[1],b.y+b.height)-y};
  }
  function paint(){
    if(!layer||!isHere()||!loaded())return;
    const width=viewer.container.clientWidth,height=viewer.container.clientHeight,scale=Math.min(2,window.devicePixelRatio||1);
    if(!width||!height)return;
    const ctx=layer.getContext('2d');
    if(layer.width!==Math.round(width*scale)||layer.height!==Math.round(height*scale)){
      layer.width=Math.round(width*scale);layer.height=Math.round(height*scale);
    }
    ctx.setTransform(scale,0,0,scale,0,0);ctx.clearRect(0,0,width,height);drawn=[];
    const item=viewer.world.getItemAt(0);
    const origin=viewer.viewport.pixelFromPoint(item.imageToViewportCoordinates(0,0,true),true);
    const z=viewer.viewport.pixelFromPoint(item.imageToViewportCoordinates(1000,0,true),true).x/1000-origin.x/1000;
    const xx=x=>origin.x+z*x,yy=y=>origin.y+z*y;
    function frame(r,colour){
      ctx.strokeStyle=colour;ctx.lineWidth=1.5;ctx.setLineDash([6,5]);
      ctx.strokeRect(xx(r[0]),yy(r[1]),r[2]*z,r[3]*z);ctx.setLineDash([]);
    }
    if(!run&&ui('Scope').value==='preview'&&chosen()&&slide.mpp.every(Boolean)&&regionMode==='pan'){
      const m=chosen(),r=rect(),w=Math.min(slide.dimensions[0],Math.round(m.edge*m.mpp/slide.mpp[0])),h=Math.min(slide.dimensions[1],Math.round(m.edge*m.mpp/slide.mpp[1]));
      frame([Math.max(0,Math.min(slide.dimensions[0]-w,r.x+r.w/2-w/2)),Math.max(0,Math.min(slide.dimensions[1]-h,r.y+r.h/2-h/2)),w,h],'#155b4d');
    }
    if(!run||!ui('Visible').checked){updateHint();return;}
    if(run.scope==='preview')frame(run.bounds,'#375f56');
    const opacity=+ui('Alpha').value/100;
    if(bins){
      // Panning changes geometry only. Recalculate density once per response
      // or class filter, instead of allocating arrays on every animation frame.
      if(heatCache?.bins!==bins){
        let max=1;
        const heat=bins.map(b=>{
          let n=0,peak=0,dominant=0;
          for(let i=0;i<b.counts.length;i++){
            if(hidden.has(i))continue;
            const count=b.counts[i];
            n+=count;
            if(count>peak){peak=count;dominant=i;}
          }
          max=Math.max(max,n);
          return {x:b.x,y:b.y,w:b.w,h:b.h,n,dominant};
        });
        heatCache={bins,heat,max};
      }
      const {heat,max}=heatCache;
      for(const b of heat){
        if(!b.n)continue;
        ctx.globalAlpha=opacity*(.12+.8*Math.sqrt(b.n/max));
        ctx.fillStyle=colour(b.dominant);ctx.fillRect(xx(b.x),yy(b.y),b.w*z+.2,b.h*z+.2);
      }
    }
    ctx.globalAlpha=opacity;
    for(const p of points||[]){
      if(hidden.has(p.label))continue;
      const x=xx(p.x),y=yy(p.y);
      if(x<-10||y<-10||x>width+10||y>height+10)continue;
      drawn.push({x,y,p});
      const c=p.excluded?'#4c5453':colour(p.label);
      const radius=Math.min(6,Math.max(2.4,4*z));
      ctx.lineWidth=1.5;
      if(p.w>0&&p.h>0&&p.w*z>8&&p.h*z>8){
        ctx.strokeStyle=c;ctx.strokeRect(x-p.w*z/2,y-p.h*z/2,p.w*z,p.h*z);
      }
      ctx.fillStyle=c;ctx.strokeStyle='#ffffff';ctx.beginPath();ctx.arc(x,y,radius,0,Math.PI*2);ctx.fill();ctx.stroke();
      if(p.excluded){ctx.strokeStyle='#263a37';ctx.beginPath();ctx.moveTo(x-5,y-5);ctx.lineTo(x+5,y+5);ctx.stroke();}
      if(p.id===point?.id){ctx.strokeStyle='#082d29';ctx.lineWidth=2;ctx.beginPath();ctx.arc(x,y,10,0,2*Math.PI);ctx.stroke();}
    }
    ctx.globalAlpha=1;updateHint();
  }
  async function requestView(){
    const turn=++seq;
    if(!isHere()||!run||!loaded()||!ui('Visible').checked){paint();return;}
    const r=rect();if(r.w<=0||r.h<=0)return;
    const query=new URLSearchParams({...r,threshold:ui('Score').value,density,excluded:ui('ShowExcluded').checked});
    const result=await api(byId(run.id)+'/points?'+query);
    if(turn!==seq)return;
    heatCache=null;points=result.density?null:result.points;bins=result.density?result.bins:null;
    paint();
  }
  function scheduleView(){
    ++seq;clearTimeout(viewId);viewId=setTimeout(safe(requestView),100);
  }
  function switchMode(heat){
    density=heat;ui('Dots').setAttribute('aria-pressed',String(!heat));ui('Heat').setAttribute('aria-pressed',String(heat));
    select(null);scheduleView();
  }
  on('Dots',()=>switchMode(false));on('Heat',()=>switchMode(true));
  ui('Alpha').oninput=()=>{ui('AlphaVal').textContent=ui('Alpha').value+'%';paint();};
  ui('Score').oninput=()=>{ui('ScoreVal').textContent=(+ui('Score').value).toFixed(2);select(null);scheduleView();};
  ui('ShowExcluded').onchange=ui('Visible').onchange=()=>{select(null);scheduleView();};
  function show(next){
    const changed=run?.id!==next?.id;
    if(changed){++seq;hidden.clear();heatCache=points=bins=null;select(null);fail(null);}
    if(!changed&&run&&next.revision<run.revision){if(busy())schedulePoll(run.id);return;}
    run=next;render();clearTimeout(pollId);
    if(!run)return;
    if(run.error)fail(run.error);
    scheduleView();
    if(busy())schedulePoll(run.id);
  }
  function schedulePoll(id,ms=950){
    clearTimeout(pollId);
    pollId=setTimeout(async()=>{
      try{
        const result=await api(byId(id));
        if(isHere()&&run?.id===id){fail(null);show(result);}
      }catch(err){
        if(isHere()&&run?.id===id&&busy()){
          ui('Error').hidden=false;ui('Error').textContent='Connection interrupted. Checking again…';
          schedulePoll(id,3200);
        }
      }
    },ms);
  }
  async function start(){
    if(!loaded()||!chosen()||submitting||refreshing||historyLoading||busy())return;
    if(regionDraft.length||regionDirty||maskDirty)throw Error('Finish the polygon and save your region or mask edits first.');
    const scope=ui('Scope').value, r=rect(),gen=generation;
    if(scope==='region'&&!ui('Region').value)throw Error('Draw or choose a saved polygon.');
    if(scope==='tissue'&&!tissueMask?.reviewed)throw Error('Open Review tissue mask and save a checked boundary.');
    restoreSlideNavigation();fail(null);submitting=true;controls();
    try{
      const result=await api(apiRoot+'jobs',{slide_id:slide.id,model_id:chosen().id,device:ui('Device').value,scope,
        center:[r.x+r.w/2,r.y+r.h/2],region_id:scope==='region'?ui('Region').value:null,
        region_revision:regionData.revision||null,mask_revision:scope==='tissue'?tissueMask.revision:null});
      if(gen!==generation)return;
      if(ui('History').options[0]?.value==='')ui('History').replaceChildren();
      ui('Visible').checked=true;ui('ShowExcluded').checked=false;show(result);
      if(scope==='preview'||scope==='region')fly([result.bounds]);
    }finally{submitting=false;controls();}
  }
  on('Start',start);
  on('Pause',async()=>{
    if(!run||submitting)return;
    const id=run.id;submitting=true;controls();fail(null);
    try{const r=await api(byId(id)+(busy()?'/pause':'/resume'),{});if(run?.id===id)show(r);}
    finally{submitting=false;controls();}
  });
  async function history(id,gen){
    let jobs;
    try{({jobs}=await api(apiRoot+'jobs?slide_id='+id));}
    catch(error){
      if(gen!==generation)return;
      historyLoading=false;requestedRun=null;controls();throw error;
    }
    if(gen!==generation)return;
    historyLoading=false;
    ui('History').replaceChildren(...jobs.map(r=>new Option(names[r.scope]+' · '+r.model_name+' · '+new Date(r.created_at).toLocaleString()+' · '+r.status,r.id)));
    if(!jobs.length)ui('History').add(new Option('No runs yet',''));
    const target=jobs.find(r=>r.id===requestedRun);requestedRun=null;
    show(jobs.find(r=>['running','pausing'].includes(r.status))||target||jobs[0]||null);
    if(target&&run?.id===target.id){
      if(loaded())fly([target.bounds]);else viewer.addOnceHandler('open',()=>fly([target.bounds]));
    }
  }
  ui('History').onchange=safe(async()=>{
    const id=ui('History').value,gen=generation;
    if(!id)return;
    const result=await api(byId(id));
    if(gen===generation&&ui('History').value===id){show(result);fly([result.bounds]);}
  });
  ui('Scope').onchange=()=>{populateRegions();controls();};
  ui('Model').onchange=()=>{controls();if(!run){hidden.clear();renderLabels();}};
  ui('Region').onchange=()=>{$('regionlist').value=ui('Region').value;$('regionlist').dispatchEvent(new Event('change'));};
  on('Mask',()=>{const panel=document.querySelector('.mask-panel');panel.open=true;panel.scrollIntoView({block:'nearest'});});
  on('Locate',()=>{if(run)fly([run.bounds]);});
  on('Clear',()=>{
    if(busy())return;
    if(![...ui('History').options].some(o=>!o.value))ui('History').add(new Option('Choose a saved run…',''),0);
    ui('History').value='';show(null);ui('Scope').value='preview';ui('Visible').checked=true;controls();
  });
  on('Fit',()=>viewer?.viewport.goHome());
  on('Pan',()=>{restoreSlideNavigation();controls();});
  function draw(){
    if(!loaded())return;
    if(regionDirty||regionDraft.length)throw Error('Finish or save your current polygon first.');
    ui('Scope').value='region';$('regionkind').value='tissue';$('regionname').value='Model area '+(regionData.regions.length+1);
    $('regiondraw').click();controls();ui('Tools').scrollIntoView({block:'nearest'});
  }
  on('Draw',draw);on('Polygon',draw);
  on('Undo',()=>{$('regionundo').click();controls();});
  on('Finish',async()=>{
    await finishRegion(regionDraft);const id=selectedRegion().id;await saveRegions();restoreSlideNavigation();
    populateRegions();ui('Region').value=id;controls();notice('Polygon saved. Run analysis when ready.');
  });
  document.addEventListener('keydown',e=>{if(isHere()&&e.key==='Escape'){select(null);controls();}});
  new MutationObserver(()=>{if(isHere())populateRegions();}).observe($('regionlist'),{childList:true});
  function leave(){
    ++generation;++seq;clearTimeout(viewId);clearTimeout(pollId);
    if(layer)layer.remove();layer=null;run=point=heatCache=bins=points=null;drawn=[];hidden.clear();historyLoading=false;
    document.body.classList.remove('lm-open');
    for(const id of ['open','browse'])$(id).disabled=false;
  }
  function attach(info){
    leave();fail(null);
    document.body.classList.add('lm-open');
    const gen=generation,v=viewer;
    historyLoading=true;ui('History').replaceChildren(new Option('Loading saved runs…',''));
    layer=el('canvas',undefined,'lm-layer');layer.setAttribute('aria-hidden','true');v.container.append(layer);
    v.addHandler('open',()=>{if(gen===generation){controls();scheduleView();}});
    v.addHandler('animation',paint);v.addHandler('animation-finish',scheduleView);
    v.addHandler('resize',()=>{paint();scheduleView();});
    v.addHandler('canvas-click',e=>{
      if(!e.quick||!run||regionMode!=='pan'||maskMode!=='pan'||bins)return;
      const t=e.position;let nearest=null,dist=11;
      for(const d of drawn){const r=Math.hypot(d.x-t.x,d.y-t.y);if(r<dist){dist=r;nearest=d.p;}}
      select(nearest);
      if(nearest)ui('Edit').scrollIntoView({block:'nearest'});
    });
    render();safe(history)(info.id,gen);
  }
  async function enter(){
    if(!slide){
      leave();const gen=generation;
      const fragment=await fetch('/static/local-empty.html').then(r=>r.text());
      if(gen!==generation){if(isHere())await loadLibrary();return;}
      $('viewer').innerHTML=fragment;$('slidename').textContent='Slide viewer';
      $('geometry').textContent='No slide open';
      ui('History').replaceChildren(new Option('No runs yet',''));
      render();
    }
    await loadLibrary();render();
  }
  ui('Jump').onclick=safe(()=>setWorkflow('local'));
  return {enter:safe(enter),leave,attach};
})();
if(new URLSearchParams(location.search).get('workspace')==='local')$('lmJump').click();
