'use strict';
// Local setup only. Processing and external authorisation are separate coordinator actions.
(() => {
  const arms=['primary','comparison','repeatability'];
  const strata=[['reference','Reference class'],['source','Source'],['material','Material'],['scanner','Scanner'],['stratum','Registry stratum']];
  const viewsLabel={combined:'Combined',detail_only:'Detail only',architecture_only:'Architecture only'};
  const number=n=>Number(n).toLocaleString('en-US');
  const label=v=>Object.hasOwn(viewsLabel,v)?viewsLabel[v]:v.replaceAll('_',' ');
  const key=/^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$/;
  function node(parent,kind,text,id,cls){
    const e=document.createElement(kind);
    if(text!=null)e.textContent=String(text);
    if(id)e.id=id;if(cls)e.className=cls;
    parent.append(e);return e;
  }
  const note=(p,t)=>node(p,'p',t,null,'hint');
  const panel=(p,title,id)=>{const box=node(p,'section',null,id,'panel');node(box,'h3',title);return box;};
  const flex=p=>node(p,'div',null,null,'en-flex');
  const grid=p=>node(p,'div',null,null,'en-grid');
  function button(p,t,id,click,cls='secondary'){
    const e=node(p,'button',t,id,cls);e.type='button';e.onclick=click;return e;
  }
  function details(p,t){
    const el=node(p,'details');node(el,'summary',t);return el;
  }
  function input(p,title,id,value='',type='text'){
    const wrap=node(p,'label',title);
    const el=node(wrap,'input',null,id);
    el.type=type;el.value=String(value??'');el.autocomplete='off';return el;
  }
  function numeric(p,title,id,value,min=0,max=10000000,decimal=false){
    const el=input(p,title,id,value,'number');
    el.min=min;el.max=max;el.step=decimal?'any':1;return el;
  }
  function box(p,t,id,checked=false){
    const wrap=node(p,'label',null,null,'en-check'),el=node(wrap,'input',null,id);
    el.type='checkbox';el.checked=checked;node(wrap,'span',t);return el;
  }
  function select(p,title,id,options,value){
    const wrap=node(p,'label',title),el=node(wrap,'select',null,id);
    for(const [k,v] of options)el.add(new Option(v,k));
    if(options.some(([k])=>k===value))el.value=value;
    return el;
  }
  function required(el,what){
    if(!el.value.trim())throw Error('Enter '+what+'.');
    return el.value.trim();
  }
  function n(el,what){
    if(!el.value.trim()||!el.checkValidity()||!Number.isFinite(+el.value)||
        (el.step!=='any'&&!Number.isSafeInteger(+el.value)))throw Error('Check '+what+' ('+el.min+'–'+el.max+').');
    return +el.value;
  }
  function template(p,label,basename,header){
    button(p,label,null,()=>{
      const file=new Blob(['\uFEFF',header.join(','),'\r\n'],{type:'text/csv;charset=utf-8'});
      const url=URL.createObjectURL(file),a=node(p,'a');
      a.href=url;a.download='pathadin-'+basename+'.csv';a.click();a.remove();
      setTimeout(()=>URL.revokeObjectURL(url),2000);
    });
  }
  async function fileText(el,title,optional=false){
    const file=el.files?.[0];
    if(!file){if(optional)return '';throw Error('Choose the '+title+' CSV.');}
    if(file.size>12000000)throw Error('Choose a '+title+' file under 12 MB.');
    const text=(await file.text()).replace(/^\uFEFF/,'');
    if(!text.trim()||text.includes('\u0000'))throw Error('Use a nonempty UTF-8 '+title+' CSV.');
    return text;
  }
  // The backend verifies the full registry. This local reader is for fixed lists
  // and count estimates, including quoted commas and line breaks.
  function csvRows(text){
    const rows=[];let row=[],value='',quoted=false;
    for(let i=0;i<text.length;i++){
      const c=text[i];
      if(c==='"'){
        if(quoted&&text[i+1]==='"'){value+='"';i++;}else quoted=!quoted;
      }else if(!quoted&&(c===','||c==='\n'||c==='\r')){
        row.push(value.trim());value='';
        if(c!==','){if(row.some(Boolean))rows.push(row);row=[];if(c==='\r'&&text[i+1]==='\n')i++;}
      }else value+=c;
    }
    if(quoted)throw Error('An opening quote in the CSV is missing its closing quote.');
    row.push(value.trim());if(row.some(Boolean))rows.push(row);
    const headers=rows.shift()||[];
    if(!headers.length||headers.some(h=>!h)||new Set(headers).size!==headers.length)throw Error('Check for blank or duplicate CSV headers.');
    return rows.map((r,i)=>{
      if(r.length!==headers.length)throw Error('Check CSV row '+(i+2)+'.');
      return Object.fromEntries(headers.map((h,col)=>[h,r[col]]));
    });
  }
  function fixedList(text){
    if(!text)return {};
    const rows=csvRows(text),groups={};
    if(!rows.length)throw Error('A fixed list must include at least one case.');
    for(const {arm,case_id:id} of rows){
      if(!arms.includes(arm)||!id||!key.test(id))throw Error('Use the columns arm and case_id. Check the arm names and pseudonymous IDs.');
      const list=groups[arm]??=[];
      if(list.includes(id))throw Error('Duplicate case in the '+arm+' fixed list.');
      list.push(id);
    }
    return groups;
  }
  window.renderEnrol=function(container,{profile,catalog,slideId,create,previewDesign}){
    container.replaceChildren();
    const root=node(container,'div',null,null,'enrol');
    node(root,'style',[
      '.enrol [hidden]{display:none!important}.enrol{min-width:0}.enrol .en-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(185px,100%),1fr));gap:10px 14px;align-items:end;margin:10px 0}',
      '.enrol .en-grid>label{margin:0;min-width:0;display:grid;gap:4px}.enrol :is(input:not([type=checkbox]),select){width:100%;min-width:0;max-width:100%;box-sizing:border-box}',
      '.enrol .en-flex{display:flex;align-items:center;gap:8px 14px;flex-wrap:wrap;margin:9px 0}.enrol .en-check{display:inline-flex!important;align-items:center;gap:7px;cursor:pointer;margin:0}',
      '.enrol .en-check input{width:15px;height:15px;margin:0;accent-color:#14584e}.enrol .en-item{border-top:1px solid #dae5e0;padding:9px 0;margin-top:8px}',
      '.enrol .en-note{margin-top:12px;padding:12px;background:#edf5f2;color:#14584e;border-radius:7px;overflow-wrap:anywhere}',
      '.enrol .en-failure{color:#993d21;background:#fff2e9}.enrol .en-caption{font-size:12px;font-weight:600;letter-spacing:.03em;color:#3b625b}',
      '.enrol .en-wide{overflow:auto}.enrol .en-wide th,.enrol .en-wide td{padding:7px;vertical-align:middle}',
      '.enrol .en-wide input{min-width:76px!important}.enrol .en-wide td:first-child input{min-width:138px!important}',
      '.enrol details{margin:11px 0}.enrol summary{cursor:pointer}.enrol .en-flex button{width:auto;margin:0}.enrol h3{margin-top:0}',
      '.enrol .en-wide table{width:100%}.enrol .en-wide td label{margin:3px 0;display:block}.enrol input[type=file]{font-size:12px}',
    ].join('\n'));
    const p=profile.protocol,vnames=Object.keys(p.image_plan.views);
    const best=vnames.includes('combined')?'combined':vnames[0];
    const maxReads=p.inference.total_readings_for_repeatability;
    const availableSlides=catalog.slides||[];
    const intro=panel(root,'Study and material');
    note(intro,'Frozen profile · '+p.name+' · '+p.version+' · '+profile.hash.slice(0,12));
    const a=grid(intro);
    const mode=select(a,'Study source','enMode',[
      ['single','One registered slide'],['registry','CSV registry']
    ],'single');
    const cohort=select(a,'Cohort','enCohort',[['main','Main study'],['pilot','Pilot']],'main');
    const name=input(a,'Study name','enName');name.maxLength=140;
    const message=note(intro,'');
    const single=node(intro,'div',null,'enSingle');
    const s=grid(single);
    const slide=select(s,'Registered slide','enSlide',[['','Choose a slide…'],...availableSlides.map(s=>[s.id,s.name])],slideId);
    const cid=input(s,'Case ID','enCase'),pid=input(s,'Patient ID','enPatient');
    const source=input(s,'Source','enSource'),material=input(s,'Material','enMaterial',p.material);
    const scanner=input(s,'Scanner','enScanner'),calibration=input(s,'Calibration source','enCalibration');
    calibration.placeholder='Required for manual spacing';
    const reason=input(s,'Selection reason','enReason'),other=input(s,'Stratum (optional)','enStratum');
    const jump=node(single,'a','Open the H&E slide viewer ↗');jump.href='/';jump.target='_blank';jump.rel='noopener';
    note(single,'Use pseudonymous identifiers. After registering a slide in the viewer, reopen this form to refresh the list.');
    const registry=node(intro,'div',null,'enRegistry');
    const files=grid(registry);
    const roster=input(files,'Case registry CSV','enRegistryFile','','file');
    const links=input(files,'File links CSV (when using file_key)','enLinks','','file');
    roster.accept=links.accept='.csv,text/csv';
    const dl=flex(registry);
    template(dl,'Registry template ↓','registry',catalog.columns);
    template(dl,'File links template ↓','links',['file_key','path']);
    const headers=details(registry,'How to prepare the CSV files');
    note(headers,'Use UTF-8 with comma separators and a header. Required columns are case_id, patient_id, source and material. Use one patient and one slide per case.');
    note(headers,'Fill either slide_id from a registered slide or file_key from a separate file_key,path table. Use absolute local paths only in that second private file. Keep both CSV files local.');
    note(headers,'A blank cohort means main. Use pilot for pilots and excluded with exclusion_reason for exclusions. Record any manual mpp_x and mpp_y together with calibration_source. The optional protocol_id must match this frozen profile.');
    note(headers,'Registry columns · '+catalog.columns.join(', '));

    const modelBox=panel(root,'Models and limits','enModels');
    note(modelBox,'Enter exact model identifiers or choose IDs already configured locally. Check version, image limits and supported parameters with your provider. No keys belong in this form.');
    const modelRows=node(modelBox,'div');
    let serial=0;
    const modelControls=new Map();
    function addModel(m={}){
      if(modelControls.size>=16){statusText('The maximum is 16 model selections.',true);return;}
      const id=++serial,base='enModel'+id;
      const row=node(modelRows,'div',null,base,'en-item');
      const main=grid(row);
      const alias=input(main,'Model alias',base+'Alias',m.id||'M'+id);
      const provider=select(main,'Provider',base+'Provider',[['openai','OpenAI'],['anthropic','Anthropic'],['gemini','Google Gemini']],m.provider);
      const model=input(main,'Model ID and version',base+'Id',m.model||'');model.placeholder='Exact provider ID';
      const suggestions=node(row,'datalist',null,base+'Suggestions');model.setAttribute('list',suggestions.id);
      const summary=flex(row),availability=note(summary,'');
      button(summary,'Remove model',null,()=>{modelControls.delete(row);row.remove();clearEstimate();});
      const advanced=details(row,'Transport limits, temperature, seed and estimate');
      const g=grid(advanced);
      const maxImages=numeric(g,'Images per request',base+'Images',m.max_images??12,1,1000);
      const maxRequest=numeric(g,'Total request bytes',base+'Bytes',m.max_request_bytes??20000000,256,125829120);
      const price=numeric(g,'Estimate per call (optional)',base+'Price',m.estimate_per_call,0,100000000,true);
      const flag=flex(advanced);
      const temp=box(flag,'Supports temperature '+p.inference.temperature_if_supported,base+'Temp',!!m.supports_temperature);
      const seeded=box(flag,'Supports seed',base+'Seeded',!!m.supports_seed);
      const seed=numeric(grid(advanced),'Generation seed (optional)',base+'Seed',m.seed,0,2147483647);
      function update(){
        const entry=catalog.providers?.[provider.value]||{};
        suggestions.replaceChildren(...(entry.models||[]).map(v=>new Option(v,v)));
        availability.textContent=entry.configured?'Provider key configured locally.':'A key is required only for an authorised external run.';
        seeded.parentElement.hidden=provider.value!=='gemini';
        seed.parentElement.hidden=provider.value!=='gemini'||!seeded.checked;
      }
      provider.onchange=()=>{model.value='';temp.checked=seeded.checked=false;seed.value='';update();};
      seeded.onchange=update;update();
      modelControls.set(row,()=>{
        const item={id:required(alias,'a model alias'),provider:provider.value,model:required(model,'the provider model ID'),
          max_images:n(maxImages,'images per request'),max_request_bytes:n(maxRequest,'request bytes'),
          supports_temperature:temp.checked,supports_seed:provider.value==='gemini'&&seeded.checked};
        if(item.supports_seed&&seed.value!=='')item.seed=n(seed,'generation seed');
        if(price.value!=='')item.estimate_per_call=n(price,'cost estimate');
        return item;
      });
    }
    const add=flex(modelBox);
    button(add,'Add model','enAddModel',()=>{addModel();clearEstimate();});
    const costBox=grid(modelBox);
    const cap=numeric(costBox,'Maximum calls, including retries','enCap',p.inference.default_max_calls||1000,1);
    const cost=numeric(costBox,'Estimated cost cap (optional)','enCost','',0,999999999,true);
    note(modelBox,'Use one currency throughout. A cost cap requires a positive estimate for each model. Check provider billing separately.');

    const designBox=panel(root,'Views and readings');
    const dg=grid(designBox);
    const primary=select(dg,'Primary view','enPrimary',vnames.map(v=>[v,label(v)]),best);
    const readings=numeric(dg,'Readings including the first','enReadings',1,1,maxReads);
    const seed=numeric(dg,'Sampling seed','enSeed',catalog.design.seed,0,Number.MAX_SAFE_INTEGER);
    const compareTitle=node(designBox,'div','Paired comparison views',null,'en-caption');
    const checks=flex(designBox);
    const comparisons=new Map(vnames.map((v,i)=>[v,box(checks,label(v),'enCompare'+i)]));
    compareTitle.hidden=checks.hidden=vnames.length<2;
    note(designBox,'The primary result also counts as reading one. Additional readings use the primary view. The minimum interval per case and model is '+p.inference.min_interval_hours+' hours. The provider may still cache or change a model.');
    const quotas=node(designBox,'div',null,'enQuotas');
    const bar=flex(quotas);
    button(bar,'Add quota row','enAddQuota',()=>{addQuota();clearEstimate();});
    button(bar,'Use all eligible cases','enResetQuotas',()=>{qRows.replaceChildren();fixedFile.value='';clearEstimate();});
    const preset=button(bar,'Load 703-case design','enUseExample',()=>loadExample());
    const canApply=['combined','detail_only','architecture_only'].every(v=>vnames.includes(v))
      && Object.keys(catalog.design.quotas.primary).every(c=>p.diagnostic_classes.includes(c)) && maxReads>=3;
    preset.hidden=!canApply;
    note(quotas,'Leave an entire column blank to include all eligible cases in that arm. Once a column contains a number, omitted strata receive zero. Comparison and repeatability are independent subsets of the primary cohort.');
    node(quotas,'div','Sampling strata, in column order',null,'en-caption');
    const sg=flex(quotas);
    const stratInputs=new Map(strata.map(([k,t],i)=>[k,box(sg,t,'enStratum'+i,k==='reference')]));
    const datalist=node(quotas,'datalist',null,'enLabels');
    for(const code of p.diagnostic_classes)datalist.append(new Option(code,code));
    const table=node(node(quotas,'div',null,null,'en-wide'),'table');
    const header=node(node(table,'thead'),'tr');
    const columns=['Stratum','Primary','Comparison','Repeatability',''].map(k=>node(header,'th',k));
    const qRows=node(table,'tbody',null,'enQuotaBody');
    function checkedValues(values){return [...values].filter(([,el])=>el.checked).map(([v])=>v);}
    function updateDesign(){
      for(const [k,c] of comparisons){
        c.parentElement.hidden=k===primary.value;
        if(k===primary.value)c.checked=false;
      }
      const enabled=[true,checkedValues(comparisons).length>0,+readings.value>1];
      for(const [i,t] of columns.slice(1,4).entries())t.hidden=!enabled[i];
      for(const row of qRows.children){
        for(const [i,t] of [...row.children].slice(1,4).entries())t.hidden=!enabled[i];
        for(const [k,check] of stratInputs)row.querySelector('[data-stratum="'+k+'"]').parentElement.hidden=!check.checked;
        row.querySelector('small').hidden=checkedValues(stratInputs).length>0;
      }
      table.hidden=!qRows.children.length;
    }
    function addQuota(values={},amounts={}){
      const row=node(qRows,'tr'),keyBox=node(row,'td');
      node(keyBox,'small','All cases');
      for(const [k,title] of strata){
        const field=input(keyBox,title,null,values[k]||'');
        field.dataset.stratum=k;
        if(k==='reference')field.setAttribute('list','enLabels');
      }
      for(const arm of arms){
        const cell=node(row,'td'),field=numeric(cell,'',null,amounts[arm],0,10000);
        field.setAttribute('aria-label',arm+' quota');field.dataset.arm=arm;
      }
      button(node(row,'td'),'Remove',null,()=>{row.remove();updateDesign();clearEstimate();});
      updateDesign();
    }
    primary.onchange=updateDesign;readings.oninput=updateDesign;
    for(const c of [...comparisons.values(),...stratInputs.values()])c.onchange=updateDesign;
    const fixedWrap=details(quotas,'Import fixed case lists');
    const fixedFile=input(fixedWrap,'Fixed assignments CSV','enFixed','','file');fixedFile.accept='.csv,text/csv';
    template(flex(fixedWrap),'Fixed list template ↓','fixed',['arm','case_id']);
    note(fixedWrap,'One row per assignment. Set arm to primary, comparison or repeatability. Keep your original case order. Do not repeat a case within the same arm. Any entered quotas must match the imported selections.');
    function loadExample(){
      const example=catalog.design;
      primary.value=example.primary_view;readings.value=example.readings;seed.value=example.seed;
      for(const [k,c] of comparisons)c.checked=example.comparison_views.includes(k);
      for(const [k,c] of stratInputs)c.checked=example.strata.includes(k);
      qRows.replaceChildren();fixedFile.value='';
      for(const code of Object.keys(example.quotas.primary)){
        addQuota({reference:code},Object.fromEntries(arms.map(arm=>[arm,example.quotas[arm][code]])));
      }
      updateDesign();clearEstimate();
    }

    const estimate=panel(root,'Offline design check');
    const ec=flex(estimate);
    const modelCount=numeric(ec,'Models in example','enCount',3,1,16);
    const exampleBtn=button(ec,'Check 703-case example','enExample',()=>calculate(true));
    const previewBtn=button(ec,'Check current plan','enPreview',()=>calculate(false));
    const result=node(estimate,'div',null,'enEstimate','en-note');result.hidden=true;
    note(estimate,'The current plan counts one model per row. The example uses its own model count. These checks count final records. Request totals depend on the prepared PNG batches, aggregation and retries.');
    const footer=panel(root,'Create locally');
    note(footer,'Creation saves a local study with the selected profile, models and design. No images are sent. Review the study and its masks before explicitly authorising any external run.');
    const status=node(footer,'div',null,'enStatus','en-note');status.hidden=true;status.setAttribute('role','status');
    const submit=button(flex(footer),'Create local study','enCreate',()=>submitStudy(),'primary');
    function statusText(text,error=false){
      status.hidden=!text;status.textContent=text;status.classList.toggle('en-failure',error);
    }
    function clearEstimate(){result.hidden=true;}
    let generated='';
    function updateMode(){
      single.hidden=mode.value!=='single';
      registry.hidden=quotas.hidden=mode.value!=='registry';
      if(!name.value||name.value===generated){
        generated=(p.name+' · '+(cohort.value==='main'?'Main study':'Pilot')).slice(0,140);
        name.value=generated;
      }
      message.textContent=cohort.value==='main'?'Lock independent reference diagnoses before freezing the main plan.':'Keep pilot patients separate from the main cohort.';
      statusText('');clearEstimate();updateDesign();
    }
    mode.onchange=cohort.onchange=updateMode;
    root.addEventListener('input',clearEstimate);
    async function readDesign(){
      const comparison_views=checkedValues(comparisons);
      const design={primary_view:primary.value,comparison_views,readings:n(readings,'reading count'),
        seed:n(seed,'sampling seed'),strata:['reference'],quotas:{},fixed:{}};
      if(mode.value!=='registry')return design;
      design.strata=checkedValues(stratInputs);
      const seen=new Set();
      for(const row of qRows.children){
        const parts=design.strata.map(k=>required(row.querySelector('[data-stratum="'+k+'"]'),'each sampling stratum'));
        if(parts.some(v=>v.includes('|')))throw Error('Stratum values cannot contain |.');
        const group=parts.length?parts.join('|'):'all';
        if(seen.has(group))throw Error('Merge duplicate quota rows for '+group+'.');
        seen.add(group);
        for(const arm of arms){
          const el=row.querySelector('[data-arm="'+arm+'"]');
          if(el.closest('td').hidden||el.value==='')continue;
          design.quotas[arm]??=Object.create(null);
          design.quotas[arm][group]=n(el,arm+' quota');
        }
      }
      design.fixed=fixedList(await fileText(fixedFile,'fixed list',true));
      if((!comparison_views.length&&design.fixed.comparison)||(design.readings===1&&design.fixed.repeatability)){
        throw Error('A fixed list refers to a disabled arm. Check the comparison views and reading count.');
      }
      return design;
    }
    async function estimateCounts(design,count){
      if(design.quotas.primary&&!Object.keys(design.fixed).length){
        return previewDesign({design,model_count:count});
      }
      let pool=1;
      if(mode.value==='registry'){
        const rows=csvRows(await fileText(roster,'case registry'));
        pool=rows.filter(c=>(c.cohort||'main')===cohort.value&&!c.exclusion_reason).length;
        if(!pool)throw Error('No eligible rows in the selected cohort.');
      }
      const total=(arm,available)=>{
        const ids=design.fixed[arm],target=design.quotas[arm];
        const planned=ids?ids.length:target?Object.values(target).reduce((a,b)=>a+b,0):available;
        if(planned>available)throw Error('The '+arm+' sample exceeds its eligible pool.');
        return planned;
      };
      const main=total('primary',pool);
      const compare=total('comparison',main),repeat=total('repeatability',main);
      const counts={primary:main*count,comparison:compare*count*design.comparison_views.length,
         repeatability:repeat*count*(design.readings-1)};
      counts.total=Object.values(counts).reduce((a,b)=>a+b,0);
      return {counts};
    }
    async function calculate(example){
      if(previewBtn.disabled)return;
      previewBtn.disabled=exampleBtn.disabled=true;
      result.hidden=false;result.classList.remove('en-failure');result.textContent='Checking locally…';
      try{
        const count=example?n(modelCount,'model count'):modelControls.size;
        if(!count)throw Error('Add at least one model to the study.');
        const outcome=example?await previewDesign({design:catalog.design,model_count:count}):
          await estimateCounts(await readDesign(),count);
        const c=outcome.counts;
        result.replaceChildren();
        node(result,'strong',(example?'Example':'Estimate')+' · '+number(c.total)+(c.total===1?' record with ':' records with ')+number(count)+(count===1?' model':' models'));
        note(result,[number(c.primary)+' primary',number(c.comparison)+' additional paired',number(c.repeatability)+' repeat readings'].join(' · '));
        note(result,'No provider calls. The frozen registry determines actual overlap and eligibility.');
      }catch(e){result.classList.add('en-failure');result.textContent=e.message;}
      finally{previewBtn.disabled=exampleBtn.disabled=false;}
    }
    async function submitStudy(){
      if(submit.disabled)return;
      submit.disabled=true;
      statusText('Checking study settings…');
      try{
        const body={name:required(name,'a study name'),profile_hash:profile.hash,mode:mode.value,cohort:cohort.value,
          design:await readDesign(),models:[...modelControls.values()].map(read=>read()),
          max_calls:n(cap,'call cap')};
        if(!body.models.length)throw Error('Add at least one model to the study.');
        if(cost.value!==''){
          body.cost_cap=n(cost,'cost cap');
          if(!body.cost_cap||body.models.some(m=>!m.estimate_per_call))throw Error('A cost cap requires a positive estimate per model.');
        }
        if(body.mode==='single'){
          body.case={slide_id:required(slide,'a registered slide'),case_id:required(cid,'a case ID'),patient_id:required(pid,'a patient ID'),
            source:required(source,'a source'),material:required(material,'material'),scanner:scanner.value.trim(),
            calibration_source:calibration.value.trim(),selection_reason:reason.value.trim(),stratum:other.value.trim(),cohort:cohort.value};
        }
        if(body.mode==='registry'){
          body.registry=await fileText(roster,'case registry');body.links=await fileText(links,'file links',true);
        }
        statusText('Creating local study…');
        await create(body);
        statusText('Study created.');
      }catch(e){statusText(e.message,true);submit.disabled=false;}
    }
    if(p.model_presets?.length)for(const model of p.model_presets)addModel(model);
    else addModel();
    updateMode();
  };
})();
