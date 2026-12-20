'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const api = '/api' + location.pathname.replace(/\/+$/, '') + '/tasks';
  const assignment = code => api + '/' + encodeURIComponent(code);
  const el = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  const names = {
    reference_resolves: 'Does the field reference resolve?',
    finding_visible: 'Is the claimed finding visible?',
    relevant_to_diagnosis: 'Is it relevant to the diagnosis?',
    major_unsupported_assertion: 'Major unsupported assertion',
    reason_for_uncertainty: 'Comment or reason for uncertainty'
  };
  const pretty = value => String(value).replaceAll('_', ' ').replace(/^./, c => c.toUpperCase());
  let card = null, viewer = null, focused = -1, signed = null;
  let fields = [], busy = false, dirty = false, opened = false;

  async function request(url, data) {
    const opts = {cache:'no-store', credentials:'omit', referrerPolicy:'no-referrer'};
    if (data) Object.assign(opts, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)});
    const response = await fetch(url, opts);
    if (!response.ok) {
      // API errors can include internal paths or routing details. Do not echo these to a reader.
      if (response.status === 403 || response.status === 404) throw Error('This assignment is unavailable. Check your link with the coordinator.');
      if (data) throw Error('The review could not be confirmed. Check the entries and your connection, then refresh to check whether the assignment is still open.');
      throw Error('Cannot open this task. The coordinator may have replaced or closed the link.');
    }
    return response.json();
  }

  function notify(message, error=false) {
    $('message').textContent = message;
    $('message').hidden = !message;
    $('message').classList.toggle('error', error);
    if (error) $('message').focus();
  }
  function blank(title, note='') {
    $('workspace').hidden = true;
    $('blank').hidden = false;
    $('blank-title').textContent = title;
    $('blank-note').textContent = note;
  }
  function controls() {
    $('code').disabled = busy || !$('code').options.length;
    $('refresh').disabled = busy;
    $('submit').disabled = busy || !card || (card.task === 'reference' && !opened);
    $('lock').disabled = busy;
    for (const id of ['plus','minus','fit','pixels']) $(id).disabled = !opened;
  }
  function destroy() {
    if (viewer) viewer.destroy();
    viewer = null;
    opened = false;
    $('image').replaceChildren();
    $('image').hidden = true;
    $('missing').hidden = true;
    $('image-status').textContent = '';
    controls();
  }
  function missing(text) {
    destroy();
    $('missing').hidden = false;
    $('missing').textContent = text;
  }
  function showImage(source, label) {
    destroy();
    $('image').hidden = false;
    $('image-status').textContent = 'Opening ' + label + '…';
    if (!window.OpenSeadragon) {
      missing('The local image viewer is unavailable. Ask the coordinator to check the installation.');
      return;
    }
    const v = OpenSeadragon({
      id:'image', showNavigationControl:false, showNavigator:false,
      animationTime:.35, blendTime:.1, maxZoomPixelRatio:4, visibilityRatio:.6,
      constrainDuringPan:true, gestureSettingsMouse:{scrollToZoom:true,clickToZoom:false}
    });
    viewer = v;
    v.addHandler('open', () => {
      if (v !== viewer) return;
      opened = true;
      $('image-status').textContent = label + ' · Scroll to zoom, drag to pan';
      controls();
    });
    v.addHandler('open-failed', () => {
      if (v !== viewer) return;
      missing('Image unavailable. Check the connection and reload the assignment.');
    });
    v.addHandler('tile-load-failed', () => {
      if (v !== viewer) return;
      $('image-status').textContent = 'Some image tiles could not be loaded. Check the connection before submitting.';
    });
    v.open(source);
  }
  $('plus').onclick = () => { if (opened) viewer.viewport.zoomBy(1.5).applyConstraints(); };
  $('minus').onclick = () => { if (opened) viewer.viewport.zoomBy(1/1.5).applyConstraints(); };
  $('fit').onclick = () => { if (opened) viewer.viewport.goHome(); };
  $('pixels').onclick = () => {
    if (opened) viewer.viewport.zoomTo(viewer.world.getItemAt(0).imageToViewportZoom(1)).applyConstraints();
  };

  function focusClaim(index, scroll=false) {
    const evidence = card.evidence[index];
    focused = index;
    for (let i=0;i<fields.length;i++) {
      fields[i].section.classList.toggle('active', i===index);
      fields[i].inspect.setAttribute('aria-pressed', String(i===index));
    }
    $('view-title').textContent = 'Claim ' + (index+1) + ' of ' + card.evidence.length;
    const list = $('fieldset');
    list.hidden = false;
    list.replaceChildren();
    const seen = new Set();
    let first = null;
    for (const id of evidence.field_ids) {
      if (seen.has(id)) continue;
      seen.add(id);
      const allowed = typeof id==='string' && id.length>0 && !['.','..'].includes(id) && evidence.valid_field_ids.includes(id);
      const item = el('button', allowed ? id : String(id) + ' · unresolved');
      item.disabled = !allowed;
      item.type = 'button';
      item.setAttribute('aria-pressed','false');
      if (allowed) {
        if (!first) first = item;
        item.onclick = () => {
          for (const b of list.children) b.setAttribute('aria-pressed',String(item===b));
          const url = assignment(card.code) + '/images/' + encodeURIComponent(id) + '.png';
          showImage({type:'image', url, buildPyramid:false},'Field ' + id);
        };
      }
      list.append(item);
    }
    if (first) first.onclick();
    else missing('No cited field can be opened for this claim. Record the missing reference and assessability below.');
    if (scroll && window.innerWidth<=900) $('view-title').scrollIntoView({block:'start'});
  }

  function claimForm(claim, index) {
    const section = el('fieldset', undefined, 'claim');
    section.append(el('legend','Claim ' + (index+1)));
    const inspect = el('button','Inspect fields (' + claim.field_ids.length + ')');
    inspect.type = 'button';
    inspect.onclick = () => focusClaim(index, true);
    section.append(inspect, el('p',claim.claim));
    const missingIds = claim.field_ids.filter(v => !claim.valid_field_ids.includes(v));
    if (missingIds.length) section.append(el('p','Unresolved citations · ' + missingIds.join(', '),'caution'));
    if (!claim.field_ids.length) section.append(el('p','No field IDs supplied.','caution'));
    const controls = new Map();
    for (const [key,options] of Object.entries(card.rubric)) {
      const label = el('label',names[key] || pretty(key),'stack');
      let input;
      if (options==='free_text') {
        input = el('textarea');
        input.maxLength=2000;
        input.rows=2;
        input.required=Boolean(card.require_comments);
        if (!input.required) label.append(' (optional)');
      } else {
        input = el('select');
        input.add(new Option('Choose…',''));
        for (const value of options) input.add(new Option(pretty(value),value));
        input.required=true;
      }
      input.addEventListener('focus', () => { if (index!==focused) focusClaim(index); });
      label.append(input);
      controls.set(key,input);
      section.append(label);
    }
    $('claim-list').append(section);
    return {section,controls,inspect};
  }

  function radio(group, value, title, detail='', disabled=false) {
    const input=el('input');
    input.type='radio';input.name='rating';input.value=value;
    input.disabled=disabled;input.required=!disabled;
    const label=el('label'), desc=el('span',title);
    if (detail) desc.append(el('small',detail));
    label.append(input,desc);group.append(label);
  }

  function render(next) {
    card=next; signed=null; fields=[]; focused=-1;
    $('blank').hidden=true;$('workspace').hidden=false;
    $('claim-list').replaceChildren();$('claim-list').hidden=true;
    $('fieldset').replaceChildren();$('fieldset').hidden=true;
    $('comment').value='';
    $('instructions').textContent=card.instructions || '';
    $('synthetic').hidden=!card.synthetic;
    const info=$('information'),decision=$('decision');
    info.replaceChildren();decision.replaceChildren();
    const set=el('fieldset'), choices=el('div',undefined,'choices');
    decision.append(set);
    const adjudicating=card.adjudication;
    if (card.task==='reference') {
      $('view-title').textContent='Index slide';
      $('task-title').textContent=adjudicating?'Adjudicate diagnosis':'Reference diagnosis';
      info.append(el('p',[card.organ,card.stain,card.code].filter(Boolean).join(' · '),'note'));
      const priority=card.rules?.priority || [];
      if (priority.length>1) info.append(el('p','Priority for coexisting findings · ' + priority.join(' → '),'note'));
      set.append(el('legend','Diagnosis for this slide'));
      if (card.class_mode==='open') {
        const input=el('input');input.name='rating';input.maxLength=240;input.required=true;
        input.setAttribute('aria-label','Reference diagnosis');
        const options=el('datalist');options.id='terms';
        for(const code of card.classes) options.append(new Option(code,code));
        input.setAttribute('list','terms');
        set.append(input,options);
      } else {
        choices.classList.add('vertical');
        for (const code of card.classes) {
          const meta=card.details?.[code];
          const title=meta?.name && meta.name!==code ? meta.name+' · '+code : code;
          const detail=[card.rules?.[code],meta?.criteria].filter(Boolean).join(' ');
          radio(choices,code,title,detail);
        }
        set.append(choices);
      }
      showImage(assignment(card.code)+'/slide.dzi', 'Index slide · '+card.code);
    } else {
      $('task-title').textContent=adjudicating?'Adjudicate evidence':'Evidence assessment';
      const report=el('div',undefined,'subtle');
      report.append(el('h3',card.diagnosis),el('p',card.explanation || 'No explanation supplied.'));
      if (card.uncertainty) report.append(el('p','Uncertainty · '+card.uncertainty,'note'));
      info.append(report);
      $('claim-list').hidden=false;
      if (card.evidence.length) {
        $('claim-list').append(el('h3','Assess each claim'));
        fields=card.evidence.map(claimForm);
        focusClaim(0);
      } else {
        $('view-title').textContent='Cited images';
        $('claim-list').append(el('p','The report has no supporting claims. A pass cannot be recorded.','caution'));
        missing('The report cites no reviewable fields.');
      }
      set.append(el('legend','Overall evidence assessment'),choices);
      radio(choices,'pass','Pass','',!card.evidence.length);
      radio(choices,'fail','Fail');
    }
    dirty=false;
    controls();
    window.scrollTo(0,0);
  }

  function role(info) {
    const task=info.task==='reference'?'Reference':'Evidence';
    return task+(info.adjudication?' · adjudication':' · independent reading');
  }
  function mayLeave() {
    return !dirty || window.confirm('Discard the unsaved review for this assignment?');
  }
  async function load(refresh) {
    if (busy) return;
    const next=$('code').value;
    if (!mayLeave()) {
      if (card) $('code').value=card.code;
      return;
    }
    busy=true;dirty=false;
    destroy();card=null;fields=[];signed=null;
    notify('');
    blank('Loading assignments…');
    try {
      if (refresh) {
        const info=await request(api);
        $('role').textContent=role(info);
        $('synthetic').hidden=!info.synthetic;
        $('code').replaceChildren(...info.codes.map(c=>new Option(c,c)));
        if (info.codes.includes(next)) $('code').value=next;
        $('remaining').textContent=info.codes.length+' pending';
      }
      const code=$('code').value;
      if (!code) {
        blank('No pending assignments','Refresh the list when new material is ready.');
      } else {
        const nextCard=await request(assignment(code));
        if (nextCard.code!==code) throw Error('The assignment changed. Refresh the list.');
        render(nextCard);
      }
    } catch (e) {
      blank('Unable to load this assignment','Refresh the list or contact the study coordinator.');
      notify(e.message,true);
    } finally {busy=false;controls();}
  }
  $('refresh').onclick=()=>load(true);
  $('code').onchange=()=>load(false);
  $('form').addEventListener('input',()=>{ dirty=true; });
  window.addEventListener('beforeunload',event=>{
    if (dirty) {event.preventDefault();event.returnValue='';}
  });
  $('form').onsubmit=event=>{
    event.preventDefault();
    if (busy || !card || $('submit').disabled) return;
    const rating=String(new FormData($('form')).get('rating')||'').trim();
    if (!rating) {notify('Select a diagnosis or rating.',true);return;}
    const claims=fields.map(({controls})=>Object.fromEntries(
      Array.from(controls,([key,input])=>[key,input.value.trim()])));
    if (fields.some(({controls})=>Array.from(controls.values()).some(c=>c.required && !c.value.trim()))) {
      notify('Complete the required fields for every claim.',true);
      return;
    }
    signed={rating,claims,comment:$('comment').value.trim()};
    $('confirm-label').textContent=card.code+' · '+rating;
    $('confirm').showModal();
  };
  $('back').onclick=()=>{signed=null;$('confirm').close();};
  $('lock').onclick=async()=>{
    if (!signed || busy || !card) return;
    busy=true;controls();
    try {
      const result=await request(assignment(card.code),signed);
      if (!result.submitted) throw Error('Could not confirm the submission. Check the assignment list.');
    } catch (err) {
      $('confirm').close();busy=false;signed=null;controls();
      notify(err.message,true);return;
    }
    const submitted=card.code;
    $('confirm').close();dirty=false;busy=false;
    await load(true);
    if (!$('message').classList.contains('error')) notify('Locked review for '+submitted+'.');
  };
  load(true);
})();
