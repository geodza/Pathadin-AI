'use strict';
window.researchUI=(()=>{
 const $=id=>document.getElementById(id);
 function node(tag,text,cls){const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n;}
 const div=(cls,...children)=>{const n=node('div',null,cls);n.append(...children);return n;};
 const hint=t=>node('p',t,'hint'),h=t=>node('h2',t),panel=(title,...kids)=>div('panel',h(title),...kids);
 const details=(title,...kids)=>{const d=node('details');d.append(node('summary',title),...kids);return d;};
 let timeout;
 function message(text,error=false){
   const el=$('notice');clearTimeout(timeout);el.hidden=!text;el.textContent=text||'';el.className=error?'error':'';
   if(text&&!error)timeout=setTimeout(()=>el.hidden=true,7000);
   el.onclick=()=>el.hidden=true;
 }
 const safe=fn=>async(...args)=>{try{return await fn(...args);}catch(e){message(e.message||String(e),true);}};
 function button(text,fn,cls=''){const b=node('button',text,cls);b.type='button';b.onclick=safe(fn);return b;}
 function links(text,url){const a=node('a',text,'button');a.href=url;a.target='_blank';a.rel='noopener';return a;}
 function select(options,value,fn){
   const el=node('select');for(const opt of options){const [id,label]=Array.isArray(opt)?opt:[opt,opt];el.add(new Option(label,id));}
   if(value!=null)el.value=value;
   el.onchange=safe(()=>fn(el.value));return el;
 }
 function label(title,input){const n=node('label',title);n.append(input);return n;}
 function input(value,fn,opts={}){
   const i=node(opts.rows?'textarea':'input');if(opts.rows)i.rows=opts.rows;else i.type=opts.type||'text';
   i.value=value??'';if(opts.id)i.id=opts.id;if(opts.placeholder)i.placeholder=opts.placeholder;
   if(i.type==='number'){i.step=opts.step||'any';if(opts.min!=null)i.min=opts.min;if(opts.max!=null)i.max=opts.max;}
   i.oninput=()=>fn(i.type==='number'?(i.value===''?null:Number(i.value)):i.value);return i;
 }
 function check(text,value,fn){
   const i=node('input');i.type='checkbox';i.checked=!!value;i.onchange=safe(()=>fn(i.checked));
   const l=node('label',null,'check');l.append(i,document.createTextNode(text));return l;
 }
 function tabs(target,options,active,fn){
   target.replaceChildren(...options.map(value=>{const b=button(value,()=>fn(value));b.setAttribute('aria-pressed',String(value===active));return b;}));
 }
 function table(head,items){
   const t=node('table'),tr=t.createTHead().insertRow();head.forEach(v=>tr.append(node('th',v)));
   const body=t.createTBody();for(const values of items){const row=body.insertRow();for(const v of values){const td=row.insertCell();if(v instanceof Node)td.append(v);else td.textContent=v??'—';}}
   return div('table-wrap',t);
 }
 const json=(value)=>node('pre',JSON.stringify(value,null,2));
 function download(blob,name){
   const url=URL.createObjectURL(blob),el=node('a');el.href=url;el.download=name;document.body.append(el);el.click();el.remove();
   setTimeout(()=>URL.revokeObjectURL(url),12000);
 }
 return {$,node,div,hint,h,panel,details,message,safe,button,links,select,label,input,check,tabs,table,json,download};
})();

window.profileEditor=function(profile,frozen,options){
 const {$,node,div,hint,h,panel,details,message,safe,button,select,label,input,check,tabs,table,json,download}=window.researchUI;
 const p=structuredClone(profile), original=structuredClone(profile), removed=new Set(), sections=['General','Classes','Imaging','Prompts','Models & runs','Review & export'];
 const inf=p.inference,im=p.image_plan,activeLabels=()=>p.class_rules.priority;
 let tab='General',dirty=false;
 const field=(title,obj,k,opts={})=>label(title,input(obj[k],v=>obj[k]=v,opts));
 const num=(title,obj,k,min=1,max=120*1024*1024)=>field(title,obj,k,{type:'number',min,max});
 const group=(obj,key,choices)=>div('row',...choices.map(([v,name])=>check(name,obj[key].includes(v),yes=>{obj[key]=yes?[...new Set(obj[key].concat(v))]:obj[key].filter(x=>x!==v);})));
 function changed(){dirty=true;$('validation').hidden=true;}
 function general(){
   return panel('Study question',hint('The protocol defines what the models see. Select patients, files and model versions when creating a study.'),
     div('grid2',field('Protocol name',p,'name',{id:'prName'}),field('Protocol ID',p,'id',{id:'prId'})),
     div('grid3',field('Version',p,'version'),field('Organ',p,'organ',{id:'prOrgan'}),field('Stain',p,'stain')),
     div('grid3',field('Material',p,'material'),field('Task',p,'task'),field('Analysis unit',p,'unit')),
     node('h3','Metadata allowed in requests'),hint('Organ and field geometry are required. Optional values are taken from the protocol. Case metadata stays in the registry.'),
     group(p,'allowed_metadata',[['stain','Stain'],['task','Task'],['material','Material'],['unit','Unit']]),
     div('callout',node('strong','Zero-shot classification'),node('p','Use descriptive criteria only. Do not paste labelled examples, patient data or reference diagnoses into the protocol or prompts. No archive retrieval or training is performed.')));
 }
 function classes(){
   const out=panel('Diagnostic categories',hint('List higher priority categories first. The original prediction remains available after retrospective grouping.'),
    div('grid2',label('Response format',select([['closed','Closed list'],['open','Open text']],p.class_mode,v=>p.class_mode=v)),
      check('Allow indeterminate answers',p.abstention!=null,v=>{p.abstention=v?'indeterminate':null;p.class_rules.insufficient_morphology=p.abstention;render();})));
   if(p.abstention!=null)out.append(label('Abstention code',input(p.abstention,v=>p.class_rules.insufficient_morphology=p.abstention=v.trim())));
   const order=activeLabels();
   order.forEach((value,i)=>{
     let code=value;
     const change=input(code,()=>{});
     change.onchange=safe(()=>{
       const next=change.value.trim();
       if(next===code)return;
       if(!/^[A-Za-z][A-Za-z0-9_-]{0,62}$/.test(next)||Object.hasOwn(p.class_rules,next)||['constructor','prototype'].includes(next)){
         change.value=code;throw Error('Use a distinct category code beginning with a letter.');
       }
       removed.add(code);p.class_rules[next]=p.class_rules[code];delete p.class_rules[code];
       if(p.class_details[code]){p.class_details[next]=p.class_details[code];delete p.class_details[code];}
       p.diagnostic_classes[p.diagnostic_classes.indexOf(code)]=next;order[i]=next;code=next;
     });
     const metadata=k=>value=>{p.class_details[code]??={name:code,criteria:''};p.class_details[code][k]=value;};
     const up=button('↑ Priority',()=>{[order[i-1],order[i]]=[order[i],order[i-1]];render();});up.disabled=i===0;
     const del=button('Remove',()=>{removed.add(code);order.splice(i,1);p.diagnostic_classes=p.diagnostic_classes.filter(v=>v!==code);
       delete p.class_rules[code];delete p.class_details[code];render();},'danger');
     out.append(div('inset',div('between',node('strong','Priority '+(i+1)),div('row',up,del)),
       div('grid2',label('Code',change),label('Display name',input(p.class_details[code]?.name||code,metadata('name')))),
       div('grid2',label('Definition',input(p.class_rules[code],v=>p.class_rules[code]=v,{rows:3})),
         label('Descriptive criteria',input(p.class_details[code]?.criteria,metadata('criteria'),{rows:3})))));
   });
   out.append(button('＋ Add category',()=>{let n=order.length+1;while(order.includes('class_'+n))n++;const key='class_'+n;
     order.push(key);p.diagnostic_classes.push(key);p.class_rules[key]='';render();}));
   return out;
 }
 function imaging(){
   const out=panel('Field geometry',hint('Each grid covers all fields intersecting the reviewed mask. Inspect the physical dimensions and real image area in preflight.'),
     div('grid3',num('Overlap fraction',im,'overlap_fraction',0,.899),num('Map edge (px)',im,'locator_edge',64,4096),
      label('Partial fields',select([['white','White padding'],['clip','Clip to image']],im.edge_padding,v=>im.edge_padding=v))));
   const gkeys=Object.keys(im.grids);
   for(const k of gkeys){
     const g=im.grids[k],native=!!g.native_px;
     const del=button('Remove grid',()=>{delete im.grids[k];for(const [id,v] of Object.entries(im.views)){
       v.grids=v.grids.filter(x=>x!==k);if(!v.grids.length)delete im.views[id];if(['architecture','detail'].includes(k))delete v.link;
     }render();},'danger');del.disabled=gkeys.length===1;
     const card=div('inset',div('between',node('strong',k),del),
       div('grid3',label('Field units',select([['px','Native pixels'],['um','Micrometres']],native?'px':'um',v=>{
          im.grids[k]=v==='px'?{native_px:[2048,2048],resolution:'native'}:{physical_um:[2000,2000],output_mpp:[1,1]};render();})),
         num('Width ('+(native?'px':'µm')+')',native?g.native_px:g.physical_um,0),num('Height ('+(native?'px':'µm')+')',native?g.native_px:g.physical_um,1)));
     if(!native)card.append(div('grid2',num('Output X (µm/px)',g.output_mpp,0,.001,100),num('Output Y (µm/px)',g.output_mpp,1,.001,100)));
     card.append(div('row',check('Override overlap',g.overlap_fraction!=null,v=>{if(v)g.overlap_fraction=im.overlap_fraction;else delete g.overlap_fraction;render();})));
     if(g.overlap_fraction!=null)card.append(num('Grid overlap fraction',g,'overlap_fraction',0,.899));
     out.append(card);
   }
   function newKey(text,existing,suggestion,create){
     const key=input(suggestion,()=>{});
     return div('row',key,button(text,()=>{
       const v=key.value.trim();if(!/^[A-Za-z][A-Za-z0-9_-]{0,62}$/.test(v)||v in existing)throw Error('Enter a unique short name.');
       create(v);render();
     }));
   }
   out.append(newKey('Add grid',im.grids,!im.grids.architecture?'architecture':'scale_'+(gkeys.length+1),
     k=>im.grids[k]=k==='detail'?{native_px:[2048,2048],resolution:'native'}:{physical_um:[2000,2000],output_mpp:[1,1]}));
   out.append(node('h3','Views'));
   for(const [key,v] of Object.entries(im.views)){
     const del=button('Remove view',()=>{delete im.views[key];render();},'danger');del.disabled=Object.keys(im.views).length===1;
     const list=div('row',...gkeys.map(g=>check(g,v.grids.includes(g),yes=>{v.grids=yes?[...v.grids,g]:v.grids.filter(x=>x!==g);if(!yes)delete v.link;render();})));
     const opts=div('row',check('Include low-resolution map',v.locator||v.overview,b=>{v.locator=b;v.overview=false;}));
     if(v.grids.includes('detail')&&v.grids.includes('architecture'))
       opts.append(check('Link detail centres to architecture fields',!!v.link,b=>{if(b)v.link='detail_center_in_architecture';else delete v.link;}));
     out.append(div('inset',div('between',node('strong',key),del),list,opts));
   }
   out.append(newKey('Add view',im.views,'view_'+(Object.keys(im.views).length+1),k=>im.views[k]={grids:[gkeys[0]],locator:false}));
   return out;
 }
 function prompts(){
   const out=panel('Three-stage reading',hint('The literal prompts are kept separate from the JSON schemas and input data. Validate to inspect the generated schemas.'),
     div('grid2',num('Maximum decisive claims',p.pipeline,'max_final_claims',1,20),num('Reports per aggregation',inf,'aggregation_size',2,32)));
   for(const [k,name] of [['image_batch','1 · Describe image fields'],['adjacent_aggregation','2 · Integrate adjacent reports'],['final_slide','3 · Classify the submitted slide']]){
     out.append(field(name,p.prompts,k,{rows:k==='image_batch'?8:5}));
   }
   return out;
 }
 function models(){
   const out=panel('Execution limits',hint('A model is identified by its provider and exact requested ID. Presets can be changed when creating a study.'),
     div('grid3',num('Readings allowed',inf,'total_readings_for_repeatability',1,20),num('Minimum interval (hours)',inf,'min_interval_hours',24),num('Study call cap',inf,'default_max_calls')),
     div('grid3',num('Maximum output tokens',inf,'max_tokens',256),num('Fields per image request',inf,'max_batch_fields',1,100),num('Temperature if supported',inf,'temperature_if_supported',0,2)),
     div('grid3',num('Image limit (base64 bytes)',inf,'max_image_base64_bytes'),num('Batch limit (base64 bytes)',inf,'max_batch_base64_bytes'),num('Full request limit (bytes)',inf,'max_request_bytes')),
     div('grid2',num('Transport retries',inf,'transport_retries',0,2),num('Format corrections',inf,'format_repair_passes',0,1)),
     div('callout','Every independent reading uses new calls. Provider-side image processing, default generation parameters and internal caching may be unknown.'),
     node('h3','Model presets'));
   p.model_presets.forEach((m,i)=>{
     out.append(div('inset',div('grid3',field('Alias',m,'id'),label('Provider',select(['openai','anthropic','gemini'],m.provider,v=>m.provider=v)),field('Exact model ID',m,'model')),
       div('row',check('Supports temperature',m.supports_temperature,v=>m.supports_temperature=v),button('Remove',()=>{p.model_presets.splice(i,1);render();},'danger'))));
   });
   out.append(button('＋ Add preset',()=>{p.model_presets.push({id:'model_'+(p.model_presets.length+1),provider:'openai',model:''});render();}));
   return out;
 }
 function review(){
   return panel('Blinded review and export',hint('Two independent readings are required for each task. A different reviewer resolves disagreements. Missing reviews stay pending.'),
     field('Reviewer instructions',p.review,'instructions',{rows:3}),check('Require a comment for each evidence claim',p.review.require_comments,b=>p.review.require_comments=b),
     details('Core evidence rubric',table(['Question','Allowed responses'],Object.entries(p.review.rubric).map(([k,v])=>[k.replaceAll('_',' '),[].concat(v).join(' / ')]))),
     div('grid2',num('Stratified case bootstrap draws',p.analysis,'bootstrap_draws',1,20000),hint('Resample cases within source and reference class. Intervals use the 2.5th and 97.5th percentiles.')),
     node('h3','Results to display'),group(p.analysis,'metrics',['diagnosis','evidence','paired','repeatability','agreement'].map(s=>[s,s])),
     node('h3','Shareable table formats'),group(p.analysis,'exports',[['csv','CSV'],['json','JSON'],['svg','SVG']]),
     hint('The private audit archive retains all tables and evidence. The shareable archive always includes the inputs needed for recalculation.'));
 }
 const builders=[general,classes,imaging,prompts,models,review];
 function render(){
   const locked=!!frozen;
   $('protocolName').textContent=p.name;
   $('modeTitle').textContent=locked?'Frozen protocol · '+p.version:'Protocol editor · draft';
   $('snapshot').textContent=locked?'SHA-256 · '+frozen.hash:'Validate the draft, then freeze a version to start a study. Existing snapshots are preserved.';
   $('freeze').hidden=locked;$('edit').hidden=!locked;$('newStudy').hidden=!locked;
   const box=node('fieldset');box.append(builders[sections.indexOf(tab)]());box.disabled=locked;box.oninput=changed;
   box.addEventListener('change',changed);
   box.addEventListener('click',e=>{if(e.target.closest('button'))changed();});
   $('fields').replaceChildren(box);
   tabs($('editorTabs'),sections,tab,v=>{tab=v;render();});
 }
 async function validate(){
   const previous={diagnostic_classes:[...new Set([...original.diagnostic_classes,...removed])]};
   const result=await options.request('protocol',{action:'validate',protocol:p,previous});
   const box=$('validation');box.hidden=false;
   box.replaceChildren(h(result.warnings.length?'Check the prompts':'Valid protocol'),hint('SHA-256 · '+result.hash));
   for(const w of result.warnings)box.append(div('callout warn',w));
   box.append(details('Response schemas',json(result.schemas)),details('Protocol JSON Schema',json(options.schema)));
   message(result.warnings.length?result.warnings.join(' '):'Protocol checks passed.',!!result.warnings.length);
   return result;
 }
 $('validation').hidden=true;
 $('validate').onclick=safe(validate);
 $('freeze').onclick=safe(async()=>{
   const r=await validate();
   if(r.warnings.length&&!confirm('Some old labels may remain in the prompts. Freeze this exact wording?'))return;
   const obj=await options.request('protocol',{action:'freeze',protocol:r.protocol,confirm_warnings:true});
   dirty=false;await options.frozen(obj);
 });
 $('edit').onclick=()=>{const draft=structuredClone(p);const ver=draft.version.split('.');ver[2]=String(+ver[2]+1);draft.version=ver.join('.');options.open(draft,null);};
 $('duplicate').onclick=()=>{const copy=structuredClone(p);copy.name+=' · Copy';copy.id=p.id.slice(0,44)+'_'+Date.now().toString(36);copy.version='1.0.0';options.open(copy,null);};
 $('newStudy').onclick=safe(()=>options.study(frozen));
 $('downloadProtocol').onclick=safe(async()=>{const format=$('exportKind').value;
   const result=await options.request('protocol',{action:'export',protocol:p,format});
   download(new Blob([result.text],{type:'text/plain;charset=utf-8'}),p.id+'-'+p.version+'.'+format);
 });
 render();
 return {dirty:()=>dirty,profile:()=>structuredClone(p)};
};
