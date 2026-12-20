'use strict';
(() => {
  const format = new Intl.NumberFormat('en-US');
  const fmt = n => Number.isFinite(n) ? format.format(n) : 'NA';
  const percent = n => Number.isFinite(n) ? (100*n).toFixed(1)+'%' : 'NA';
  const decimal = n => Number.isFinite(n) ? n.toFixed(3) : 'NA';
  const signed = n => Number.isFinite(n) ? (n>0?'+':'')+(100*n).toFixed(1) : 'NA';
  const label = name => String(name).replaceAll('_',' ').replace(/^./, c=>c.toUpperCase());
  const ci = (interval,f=percent) => interval ? f(interval[0])+' to '+f(interval[1]) : 'NA';
  const ratio = (value,n,d) => percent(value)+' ('+fmt(n)+'/'+fmt(d)+')';
  const el = (tag,text,cls) => {
    const node=document.createElement(tag);
    if (text!==undefined) node.textContent=text;
    if (cls) node.className=cls;
    return node;
  };
  const hint = text => el('p',text,'her-note');
  const colours = '#14584e';
  const states=['correct','incorrect','indeterminate','technical_failure'];
  const styles=[
    '.her{color:#193533;font:14px/1.45 "Segoe UI",system-ui,sans-serif;max-width:100%;min-width:0;overflow-wrap:anywhere}',
    '.her *{box-sizing:border-box}.her h2,.her h3,.her p{margin:0}.her h2{font-size:19px;font-weight:650;line-height:1.3}.her h3{font-size:16px;margin-bottom:8px;font-weight:650}',
    '.her section,.her details{background:white;border:1px solid #d5e1dc;border-radius:9px;padding:14px 16px;margin:12px 0;min-width:0;max-width:100%}',
    '.her details{padding:10px 12px}.her section:last-child,.her details:last-child{margin-bottom:0}',
    '.her summary{font-weight:600;cursor:pointer;color:#14584e}.her details[open] summary{margin-bottom:12px}',
    '.her header,.her .her-tools{display:flex;flex-wrap:wrap;align-items:center;gap:8px;justify-content:space-between;padding:0;background:transparent;border:0;height:auto;color:#193533}',
    '.her .her-tools{justify-content:flex-start;margin:11px 0}.her .her-note{color:#516a61;font-size:12.5px;line-height:1.5;margin:6px 0}',
    '.her .her-status{border-radius:16px;background:#e6f4ed;color:#14584e;font-weight:650;font-size:12px;padding:4px 11px}.her .her-open{background:#fff1d2;color:#85480f}',
    '.her .her-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(132px,1fr));gap:7px;margin:12px 0}',
    '.her .her-grid>div{background:#f1f6f4;padding:10px 11px;border-radius:7px}.her .her-grid b{font-size:21px;font-weight:620;display:block;font-variant-numeric:tabular-nums}',
    '.her .her-grid span{font-size:12px;color:#425f56}',
    '.her label{display:flex;align-items:center;gap:7px;font:600 13px "Segoe UI",sans-serif;color:#31594f;margin:0;min-width:0;max-width:100%}',
    '.her select{font:400 13px "Segoe UI",sans-serif;background:white;color:#193533;width:auto;min-width:100px;max-width:100%;padding:7px;border:1px solid #c1d4cc;border-radius:5px}',
    '.her .her-scroll{overflow:auto;max-width:100%;max-height:430px;scrollbar-width:thin;margin:8px 0;border-radius:6px;border:1px solid #e1ebe6}',
    '.her table{width:100%;border:0;border-collapse:separate;border-spacing:0;font:13px/1.4 "Segoe UI",sans-serif;color:#193533;margin:0;table-layout:auto}',
    '.her th,.her td{padding:8px 9px;border:0;border-bottom:1px solid #e1ebe6;text-align:right;font-size:13px;letter-spacing:normal;line-height:1.35;vertical-align:middle;white-space:nowrap;font-variant-numeric:tabular-nums;text-transform:none}',
    '.her th{font-weight:600}.her thead th{background:#eff5f2;color:#345a50;position:sticky;top:0;z-index:1}.her tbody th,.her th:first-child{text-align:left;white-space:normal;max-width:340px;overflow-wrap:anywhere}',
    '.her tbody tr:nth-child(even){background:#f8faf9}.her tbody tr:last-child>*{border-bottom:0}.her tbody tr:hover{background:#eef6f2}',
    '.her th.her-pos,.her td.her-pos{color:#14584e;background:#e7f4ed;font-weight:650}',
    '.her .her-plot{position:relative;width:100%;min-width:145px;height:20px;background:linear-gradient(to right,#f7f1eb 0 50%,#edf6f1 50%);border-radius:4px}',
    '.her .her-plot i,.her .her-plot b{position:absolute;height:2px;top:9px;background:#14584e}',
    '.her .her-plot:before{content:"";position:absolute;left:50%;height:100%;border-left:1px dashed #7e9f94}',
    '.her .her-plot b{top:6px;height:8px;width:8px;border-radius:50%;transform:translateX(-4px)}',
    '.her :is(select,summary,.her-scroll):focus-visible{outline:2px solid #25876f;outline-offset:3px}',
    '@media(max-width:680px){.her section{padding:12px}.her th,.her td{padding:7px 8px}.her .her-grid{grid-template-columns:1fr 1fr}.her th:first-child{min-width:95px}}'
  ].join('\n');

  function section(parent,title,fold=false) {
    const box=el(fold?'details':'section');
    box.append(el(fold?'summary':'h3',title));parent.append(box);return box;
  }
  function table(parent,name,columns,rows,diagonal=false) {
    if (!rows.length) { parent.append(hint('No eligible observations yet.'));return; }
    const wrap=el('div',undefined,'her-scroll'),t=el('table'),head=el('thead'),body=el('tbody'),top=el('tr');
    t.setAttribute('aria-label',name);
    wrap.tabIndex=0;
    wrap.setAttribute('role','region');wrap.setAttribute('aria-label',name+' · scroll for more columns');
    for (const header of columns) {
      const th=el('th',header);th.scope='col';top.append(th);
    }
    head.append(top);t.append(head,body);wrap.append(t);parent.append(wrap);
    rows.forEach(data=>{
      const row=el('tr');
      data.forEach((v,i)=>{
        const cell=el(i?'td':'th');
        if (!i) cell.scope='row';
        if (v instanceof Node) cell.append(v);
        else cell.textContent=v??'NA';
        if (diagonal && i && columns[i]===data[0]) cell.className='her-pos';
        row.append(cell);
      });
      body.append(row);
    });
  }
  function selector(parent,text,choices) {
    const label=el('label',text),sel=el('select');
    choices.forEach((name,i)=>sel.add(new Option(name,String(i))));
    label.append(sel);parent.append(label);
    return ()=>Number(sel.value);
  }
  function pickModel(parent,report,render) {
    const models=Object.keys(report.by_model);
    const tools=el('div',undefined,'her-tools'),target=el('div');
    parent.append(tools,target);
    const index=selector(tools,'Model',['Pooled',...models]);
    function update(){
      target.replaceChildren();
      const model=models[index()-1];
      render(target,model?report.by_model[model]:report.overall,model);
    }
    tools.onchange=update;update();
  }
  function entries(report,includeMacro=true) {
    const out=[['Pooled',report.overall],...Object.entries(report.by_model)];
    if (includeMacro&&Object.keys(report.by_model).length>1) out.push(['Equal model weights',report.equal_weight]);
    return out;
  }
  function diagnosticTable(parent,r,heading='Primary diagnostic results') {
    const data=entries(r).map(([m,s])=>s.N==null ?
      [m,percent(s.coverage),percent(s.accuracy),percent(s.correct_all),percent(s.balanced_accuracy),'—','—','—']:
      [m,ratio(s.coverage,s.C,s.N),ratio(s.accuracy,s.K,s.C),ratio(s.correct_all,s.K,s.N),
       percent(s.balanced_accuracy),fmt(s.indeterminate),fmt(s.technical_failure),fmt(s.pending)]);
    table(parent,heading,
      ['Model','Coverage','Correct / classified','Correct / planned','Balanced','Indeterminate','Failures','Pending'],data);
  }
  function evidenceTable(parent,r) {
    const data=entries(r).map(([m,s])=>s.N==null ?
      [m,percent(s.supported_all),percent(s.valid_link_all),percent(s.pending_evidence),'—','—']:
      [m,ratio(s.supported_all,s.E,s.N),ratio(s.valid_link_all,s.K_no_invalid,s.N),
       ratio(s.pending_evidence,s.unreviewed,s.C),fmt(s.invalid_references),fmt(s.missing_human_pair)]);
    table(parent,'Evidence outcomes',
      ['Model','Correct + accepted / planned','Correct + no invalid ID / planned','Pending / classified','Invalid IDs¹','Human pairs missing'],data);
    parent.append(hint('¹ Reports with an invalid reference. Automatic rejection and the two independent ratings are recorded separately.'));
  }
  function confusion(parent,s) {
    const keys=Object.keys(s.confusion);
    if (!keys.length) {parent.append(hint('No reference classes available.'));return;}
    const columns=Array.from(new Set(keys.concat(...Object.values(s.confusion).map(row=>Object.keys(row)))));
    table(parent,'Confusion matrix, rows are reference classes',
      ['Reference ↓ / Result →',...columns,'Total'],keys.map(k=>[k,...columns.map(c=>fmt(s.confusion[k][c]??0)),fmt(s.recall_details[k].total)]),true);
    if (s.reference_pending) parent.append(hint(fmt(s.reference_pending)+' observations await a disclosed reference.'));
  }
  function recall(parent,s,wilson=false) {
    const columns=['Reference class','Correct','Planned','Recall'];
    if (wilson) columns.push('Wilson 95% interval');
    const data=Object.entries(s.recall_details).map(([label,r])=>{
      const row=[label,fmt(r.correct),fmt(r.total),r.absent?'Absent':percent(r.recall)];
      if (wilson)row.push(ci(r.wilson95));
      return row;
    });
    table(parent,'Recall by reference class',columns,data);
    parent.append(hint('Recall includes abstentions and technical failures. Balanced accuracy requires every class. Absent classes contribute no zero scores.'));
  }
  function subgroups(parent,r,diag,ev) {
    const box=section(parent,'Subgroups',true),tools=el('div',undefined,'her-tools'),target=el('div');
    box.append(tools,target);
    const modelIds=Object.keys(r.by_model);
    const chooseGroup=selector(tools,'Group',['Initial agreement','Source','Material']);
    const chooseModel=selector(tools,'Model',['Pooled',...modelIds]);
    function update(){
      target.replaceChildren();
      const field=['agreement','source','material'][chooseGroup()],mid=modelIds[chooseModel()-1];
      const groups=Object.entries(r.subgroups[field]).map(([name,v])=>[name,mid?v.by_model[mid]:v.overall]).filter(([,s])=>s);
      if (diag){
        table(target,'Subgroup performance',
          ['Stratum','Cases','Coverage','Correct / classified','Correct / planned','Balanced'],
          groups.map(([g,s])=>[g,fmt(s.cases),ratio(s.coverage,s.C,s.N),ratio(s.accuracy,s.K,s.C),ratio(s.correct_all,s.K,s.N),percent(s.balanced_accuracy)]));
        const limits=Boolean(mid)&&field==='agreement';
        const headings=['Stratum','Reference','Recall'];
        if (limits)headings.push('Wilson 95% interval');
        table(target,'Subgroup recall',headings,groups.flatMap(([g,s])=>Object.entries(s.recall_details).map(([ref,v])=>{
          const row=[g,ref,v.absent?'Absent':ratio(v.recall,v.correct,v.total)];
          if(limits)row.push(ci(v.wilson95));
          return row;
        })));
        if (!limits) target.append(hint('Choose one model and Initial agreement to see Wilson intervals for recall.'));
      }
      if (ev) table(target,'Subgroup support',
        ['Stratum','Correct + accepted / planned','Correct + no invalid ID / planned','Evidence pending'],
        groups.map(([g,s])=>[g,ratio(s.supported_all,s.E,s.N),ratio(s.valid_link_all,s.K_no_invalid,s.N),fmt(s.unreviewed)]));
    }
    tools.onchange=update;update();
  }
  function plot(stat,extent) {
    const wrap=el('div',undefined,'her-plot');
    wrap.setAttribute('aria-hidden','true');
    const pos=x=>Math.min(100,Math.max(0,50+50*x/extent));
    if(stat.value==null)return 'NA';
    const colour=stat.value<0?'#994b2f':colours;
    if(stat.ci95) {
      const line=el('i');
      line.style.left=pos(stat.ci95[0])+'%';
      line.style.width=(pos(stat.ci95[1])-pos(stat.ci95[0]))+'%';line.style.background=colour;wrap.append(line);
    }
    const marker=el('b');marker.style.left=pos(stat.value)+'%';marker.style.background=colour;wrap.append(marker);
    return wrap;
  }
  function paired(parent,r) {
    const box=section(parent,'Paired views');
    if (!r.paired.length) {box.append(hint('No paired views are scheduled for these cases.'));return;}
    const tools=el('div',undefined,'her-tools'),target=el('div');
    box.append(tools,target);
    const keys=['correct_all','coverage','accuracy','balanced_accuracy'];
    const metric=selector(tools,'Change',['Correct / planned','Coverage','Correct / classified','Balanced accuracy']);
    const names=p=>(p.model_id??'Equal weights')+' · '+p.from_view+' → '+p.to_view;
    function update(){
      target.replaceChildren();
      const stats=r.paired.map(p=>p.deltas[keys[metric()]]);
      const magnitude=Math.max(.1,...stats.flatMap(s=>[s.value??0,...(s.ci95||[])]).map(Math.abs));
      const extent=Math.ceil(magnitude*10)/10;
      target.append(hint('Second view minus first view in percentage points. The centre line marks zero. The plot spans ±'+Math.round(100*extent)+' points.'));
      table(target,'Paired differences in percentage points',
        ['Model and views','Cases','Pairs','Change','95% interval','Δ · points','Pending','Excluded'],
        r.paired.map((p,i)=>[names(p),fmt(p.cases),fmt(p.pairs),signed(stats[i].value),ci(stats[i].ci95,signed),
          plot(stats[i],extent),fmt(p.pending),fmt(p.excluded_incomparable)]));
      target.append(hint('Each pair uses one case and one model. Exclusions indicate incompatible image plans or model versions. Pending outcomes are separate.'));
    }
    tools.onchange=update;update();
    const flow=section(box,'Transitions and exact diagnoses',true);
    const select=el('div',undefined,'her-tools'),detail=el('div');
    flow.append(select,detail);
    const ix=selector(select,'Pair',r.paired.map(names));
    function transitions(){
      detail.replaceChildren();
      const p=r.paired[ix()];
      table(detail,'Transitions across the selected views',['From ↓ / To →',...states.map(label)],
            states.map(s=>[label(s),...states.map(v=>fmt(p.transitions[s][v]))]),true);
      const rows=r.transitions.filter(t=>t.from_view===p.from_view&&t.to_view===p.to_view&&(p.model_id===null||p.model_id===t.model_id));
      const changed=rows.filter(t=>t.comparable&&t.resolved&&t.from_outcome==='incorrect'&&t.to_outcome==='incorrect'&&t.from_diagnosis!==t.to_diagnosis);
      detail.append(hint(fmt(changed.length)+' pairs switched between two different incorrect classes.'));
      const pageSize=50, area=el('div');
      const nav=el('div',undefined,'her-tools');
      const previous=el('button','Previous'),next=el('button','Next'),position=hint('');
      previous.type=next.type='button';
      nav.append(previous,position,next);detail.append(area,nav);
      let offset=0;
      function page(){
        area.replaceChildren();
        const subset=rows.slice(offset,offset+pageSize);
        table(area,'Exact before and after labels',['Case','Model','Reference','From','To','Inclusion'],
              subset.map(t=>[t.case_id,t.model_id,t.reference,t.from_diagnosis||t.from_status,
                 t.to_diagnosis||t.to_status,!t.comparable?'Excluded':!t.resolved?'Pending':'Matched']));
        previous.disabled=offset===0;next.disabled=offset+pageSize>=rows.length;
        nav.hidden=rows.length<=pageSize;
        position.textContent=fmt(offset+1)+'–'+fmt(offset+subset.length)+' of '+fmt(rows.length);
      }
      previous.onclick=()=>{offset-=pageSize;page();};
      next.onclick=()=>{offset+=pageSize;page();};
      page();
    }
    select.onchange=transitions;transitions();
  }
  function repeats(parent,r){
    const box=section(parent,'Repeatability');
    if (!r.repeatability.series.length){box.append(hint('No repeat readings were scheduled.'));return;}
    const groups=[['Pooled',r.repeatability.overall],...Object.entries(r.repeatability.by_model)];
    const headers=['Group','Cases','Stable / all series','Stable / complete','Stable errors','Pending','Excluded'];
    function line(name,v) {
      return [name,fmt(v.cases),ratio(v.stability_all,v.stable,v.series),ratio(v.stability_complete,v.stable,v.complete),
              fmt(v.stable_wrong),fmt(v.pending),fmt(v.excluded_incomparable)];
    }
    table(box,'Stability across repeated readings',headers,groups.map(([name,v])=>line(name,v)));
    box.append(hint('A stable series has the same valid diagnosis on every scheduled reading. A complete series has a valid diagnosis on each reading. Incomparable series are excluded from both rates.'));
    const sub=section(box,'Stability by reference class',true);
    table(sub,'Repeatability by reference class',headers,groups.flatMap(([name,s])=>
      Object.entries(s.by_class).map(([ref,v])=>line(name+' · '+ref,v))));
  }
  function agreement(parent,r){
    const box=section(parent,'Initial reviewer agreement');
    const groups=[['Reference diagnosis',r.kappa.reference],['Evidence · pooled',r.kappa.evidence],
                  ...Object.entries(r.kappa.evidence_by_model).map(([m,s])=>['Evidence · '+m,s])];
    table(box,'Unweighted Cohen’s kappa',['Task','Cases','Paired ratings','Omitted','Agreement','κ','95% interval','Valid draws'],
      groups.map(([name,s])=>[name,fmt(s.cases),fmt(s.n),fmt(s.omitted),percent(s.observed_agreement),
        decimal(s.value),ci(s.ci95,decimal),fmt(s.valid_draws)]));
    box.append(hint('Unweighted Cohen’s κ uses the two initial human ratings. Automatic failures do not supply a missing human rating. No coefficient is reported when chance agreement equals one.'));
    const cross=section(box,'Initial ratings before adjudication',true);
    table(cross,'Initially paired ratings',['Task','First','Second','Count'],
      groups.flatMap(([name,s])=>s.cross_tab.map(pair=>[name,pair.first,pair.second,fmt(pair.n)])));
  }
  window.renderResearchTables=(container,report,metrics=['diagnosis','evidence','paired','repeatability','agreement'])=>{
    if (!document.getElementById('he-report-styles')) {
      const style=el('style',styles);style.id='he-report-styles';document.head.append(style);
    }
    const root=el('div',undefined,'her');
    container.replaceChildren(root);
    if (!report?.overall) {root.append(hint('Freeze a study plan to see results.'));return;}
    const chosen=new Set(metrics);
    const diag=chosen.has('diagnosis'),ev=chosen.has('evidence'),s=report.summary;
    const bar=el('header');
    bar.append(el('h2','Research results'),el('span',report.complete?'Complete':'Provisional','her-status'+(report.complete?'':' her-open')));
    root.append(bar);
    if(s.synthetic)root.append(hint('Synthetic software test. These results have no diagnostic meaning.'));
    const grid=el('div',undefined,'her-grid');
    const cards=[['Unique cases',s.cases],['Planned results',s.planned],['Primary results',s.primary],['Pending results',s.pending]];
    if (ev)cards.push(['Evidence pending',s.unreviewed]);
    for (const [title,n] of cards) {
      const block=el('div');block.append(el('b',fmt(n)),el('span',title));grid.append(block);
    }
    root.append(grid);
    root.append(hint('Primary view · '+(report.primary_view||'NA')+'. Counts refer to planned readings. Retries do not add observations.'));
    if(!report.complete)root.append(hint('Primary results with pending references · '+fmt(s.pending_reference)+
      '. Missing initial reference pairs · '+fmt(s.missing_reference_pair)+'. Missing evidence pairs · '+
      fmt(s.missing_human_pair)+'. Resolve outstanding reviews before interpreting the final rates.'));
    root.append(hint('NA indicates an unavailable estimate or a zero denominator. Parentheses show numerator / denominator.'));
    if (diag) {
      const box=section(root,'Primary diagnosis');
      diagnosticTable(box,report);
      box.append(hint('Coverage is classified / planned. Equal weights average the model-specific rates. Pooled rates use the combined counts.'));
      const sub=section(box,'Confusion matrix and class recall',true);
      pickModel(sub,report,(pane,stats)=>{confusion(pane,stats);recall(pane,stats);});
    }
    if(ev)evidenceTable(section(root,'Support for the primary diagnosis'),report);
    if(diag||ev)subgroups(root,report,diag,ev);
    if(chosen.has('paired'))paired(root,report);
    if(chosen.has('repeatability'))repeats(root,report);
    if(chosen.has('agreement'))agreement(root,report);
    if(chosen.has('paired')||chosen.has('agreement')){
      root.append(hint('Intervals use '+fmt(report.method.draws)+' requested bootstrap draws by case within source and reference class. Percentile limits are 2.5% and 97.5%. Singleton strata cannot show within-stratum variation.'));
    }
  };
})();
