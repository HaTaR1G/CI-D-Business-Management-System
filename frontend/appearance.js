'use strict';
let loadButtonMode;
(()=>{
  const clock=el('appClock'),mode=el('buttonMode');
  const formats={th:new Intl.DateTimeFormat('th-TH',{dateStyle:'medium',timeStyle:'medium',hour12:false}),en:new Intl.DateTimeFormat('en-GB',{dateStyle:'medium',timeStyle:'medium',hour12:false})};
  function tick(){const time=new Date();clock.dateTime=time.toISOString();clock.textContent=formats[language].format(time)}
  // Wake on the second itself: a plain interval drifts until the display skips one.
  let timer;
  function run(){clearTimeout(timer);tick();if(!document.hidden)timer=setTimeout(run,1000-Date.now()%1000)}
  run();document.addEventListener('visibilitychange',run);
  document.addEventListener('languagechange',tick);
  const topbar=document.querySelector('.app-topbar');
  new ResizeObserver(()=>document.documentElement.style.setProperty('--header-offset',Math.ceil(topbar.getBoundingClientRect().height)+'px')).observe(topbar);
  const modes={
    icon:['เฉพาะไอคอน','Icon only','M12 3l3 6 6 1-4.5 4.5 1 6.5L12 18l-5.5 3 1-6.5L3 10l6-1z'],
    text:['เฉพาะข้อความ','Text only','M4 6h16 M12 6v13 M8 19h8'],
    both:['ไอคอนและข้อความ','Icon and text','M3 7h6v10H3z M12 8h9 M12 12h9 M12 16h6']
  };
  const paths={
    notifications:'M4 17l2-3V9a6 6 0 1 1 12 0v5l2 3H4z M10 20a2.25 2.25 0 0 0 4 0 M12 3V2',
    lookup:'M16 10a6 6 0 1 1-12 0 6 6 0 0 1 12 0M14.5 14.5 21 21',
    linkDoc:'M10 14a4 4 0 0 0 6 0l4-4a4 4 0 0 0-6-6l-2 2 M14 10a4 4 0 0 0-6 0l-4 4a4 4 0 0 0 6 6l2-2',
    cuts:'M3 5h18v6H3z M7 5v3 M12 5v3 M17 5v3 M5 17h14 M5 14v6 M19 14v6',
    health:'M3 4h18v16H3z M6 12h3l2-5 3 10 2-5h2',
    record:'M5 3h9l5 5v13H5z M14 3v5h5 M9 12h6 M9 16h4',
    customerAdd:'M3 21V6l6-3 6 3v5 M7 9h.1 M11 9h.1 M7 13h.1 M11 13h.1 M3 21h8 M17 13v8 M13 17h8',
    contactAdd:'M4 3h12v18H4z M2 7h3 M2 12h3 M2 17h3 M12 9a2 2 0 1 1-4 0 2 2 0 0 1 4 0 M7 16q3-5 6 0 M20 9v6 M17 12h6',
    company:'M3 21h18 M5 21V5h9v16 M14 10h5v11 M8 9h3 M8 13h3 M9 21v-4h2v4',
    status:'M4 7h15l-4-4 M20 17H5l4 4 M4 7v4 M20 17v-4',
    archive:'M3 4h18v5H3z M5 9v11h14V9 M10 13h4',
    restore:'M3 4h18v5H3z M5 9v11h14V9 M12 17v-5 M9 14.5l3-3 3 3',
    purge:'M3 6h18 M6 6l1 15h10l1-15 M9 6V3h6v3 M10 11l4 5 M14 11l-4 5',
    emptyBin:'M6 9l1 12h10l1-12z M3 7l17-4 M8 5l-.5-2 5-1 .5 2',
    erase:'M3 14 14 3l7 7-10 10H9z M8 9l7 7 M11 20h10',
    recovery:'M12 2l8 3v6q0 7-8 11-8-4-8-11V5z M9 11l2 2 4-5',
    diagnostics:'M2 12h5l3-8 4 16 3-8h5',
    pdf:'M5 3h9l5 5v13H5z M14 3v5h5 M12 10v8 M9 15l3 3 3-3',
    area:'M4 3h16v18H4z M8 7h8 M8 12h.2 M12 12h.2 M16 12h.2 M8 16h.2 M12 16h.2 M16 16h.2',
    flange:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M12 5h.1 M12 19h.1 M5 12h.1 M19 12h.1',
    nest:'M3 4h18v16H3z M7 8h5v8H7z M16 8h1 M16 12h1 M16 16h1',
    panel:'M3 4h18v16H3z M9 4v16 M16 9l-3 3 3 3',
    projects:'M2 6h8l2 3h10v11H2z M6 3h12v2',
    material:'M2 7l10-5 10 5-10 5z M2 12l10 5 10-5 M2 17l10 5 10-5',
    pitch:'M3 5h.2 M12 5h.2 M21 5h.2 M3 19h.2 M12 19h.2 M21 19h.2 M3 12h18 M6 9l-3 3 3 3 M18 9l3 3-3 3',
    points:'M4 3v17h17 M8 12h2v2H8z M13 6h2v2h-2z M18 13h2v2h-2z',
    centre:'M19 12a7 7 0 1 1-14 0 7 7 0 0 1 14 0 M12 2v6 M12 16v6 M2 12h6 M16 12h6',
    clipboard:'M8 5H5v16h14V5h-3 M8 3h8v5H8z M9 12h6 M9 16h4',
    exit:'M10 4H4v16h6 M9 12h12m-5-5 5 5-5 5',
    file:'M14 3H5v18h14V8z M14 3v5h5 M8 14h8m-4-4v8',
    database:'M3 6c0-5 18-5 18 0s-18 5-18 0zm0 0v12c0 5 18 5 18 0V6 M3 12c0 5 18 5 18 0',
    books:'M3 4h4v16H3z M10 4h4v16h-4z M16 5l3-1 4 15-3 1z',
    grid:'M3 4h18v16H3z M3 9h18 M9 9v11',
    eye:'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
    save:'M3 3h15l3 3v15H3z M7 3v6h9V3 M7 21v-8h10v8',
    close:'M5 5l14 14 M19 5 5 19',follow:'M4 4v8h15m-6-6 6 6-6 6',
    download:'M12 3v12m-5-5 5 5 5-5 M4 16v5h16v-5',
    upload:'M12 16V4m-5 5 5-5 5 5 M4 16v5h16v-5',
    add:'M12 4v16 M4 12h16',back:'M21 12H3m8-8-8 8 8 8',
    sheet:'M3 3h18v18H3z M3 9h18 M9 9v12m6-12v12 M3 15h18',
    print:'M6 8V3h12v5 M6 17H3V9h18v8h-3 M6 14h12v7H6z M17 11h1',
    key:'M11 9a4 4 0 1 1-8 0 4 4 0 1 1 8 0zm-1 3 9 9 3-3-2-2-2 2-2-2',
    history:'M3 10a9 9 0 1 1 2 8 M3 4v6h6 M12 7v5l4 2',
    copy:'M8 8h12v13H8z M16 5V2H3v15h2',trash:'M3 6h18 M6 6l1 15h10l1-15 M9 6V3h6v3',
    edit:'m4 16 12-12a2 2 0 0 1 4 4L8 20l-5 1z M14 6l4 4',
    check:'m5 12 4 4 10-10',pause:'M9 7v10m6-10v10 M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0z',
    play:'m10 8 6 4-6 4z M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0z',
    cancel:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0z M5 5l14 14',
    more:'M5 12h.01m6.99 0h.01m6.99 0h.01',previous:'m14 6-6 6 6 6',next:'m10 6 6 6-6 6',
    refresh:'M20 7v5h-5 M4 17v-5h5 M20 12a8 8 0 0 0-13-6 M4 12a8 8 0 0 0 13 6',
    fit:'M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5 M8 8h8v8H8z',
    fullscreen:'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6',
    axes:'M2 12h5m3 0h4m3 0h5M12 2v5m0 3v4m0 3v5',
    drill:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0z M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0z',
    dimension:'M3 5v14M21 5v14M3 12h18M7 8l-4 4 4 4m10-8 4 4-4 4',
    snap:'M4 4v10a8 8 0 0 0 16 0V4h-5v10a3 3 0 0 1-6 0V4zM4 9h5m6 0h5',
    pan:'M12 2v20M2 12h20M8 6l4-4 4 4M8 18l4 4 4-4M6 8l-4 4 4 4M18 8l4 4-4 4',
    template:'M5 3h14v18l-7-4-7 4zM9 8h6M9 12h4',
    mesh:'M3 7h18M3 17h18M7 3v18M17 3v18',
    undo:'M9 4L3 10l6 6M4 10h11a6 6 0 0 1 6 6v3',
    redo:'M15 4l6 6-6 6M20 10H9a6 6 0 0 0-6 6v3',
    cad:'M5 3h9l5 5v13H5z M14 3v5h5 M9 17l6-5 M9 17h.1 M15 12h.1',
    dwg:'M3 5h18v14H3zM6 15l4-6 3 4 2-2 3 4z',
    zoomIn:'M21 21l-5-5 M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0z M7 10h6m-3-3v6',
    zoomOut:'M21 21l-5-5 M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0z M7 10h6',
    measure:'m3 16 13-13 5 5L8 21z M8 11l2 2m2-6 2 2m2-6 2 2',
    cube:'m12 2 9 5v10l-9 5-9-5V7z m-9 5 9 5 9-5m-9 5v10',
    order:'M2 3h3l3 12h11l3-9H6 M9 20h.1 M18 20h.1 M13 8v4 M11 10h4',
    today:'M4 5h16v16H4z M8 3v4m8-4v4 M4 10h16 M10 14h4v3h-4z',
    userAdd:'M15 20H3v-2a5 5 0 0 1 5-5h2a5 5 0 0 1 5 5z M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0z M17 9h5m-2.5-2.5v5',
    roster:'M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0z M3 20v-2a5 5 0 0 1 5-5h2a5 5 0 0 1 3 1 M14 18l3 3 5-6',
    accountExport:'M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0z M3 20v-2a5 5 0 0 1 5-5h3 M18 21v-8m-3 3 3-3 3 3',
    pdfCurrent:'M11 21H5V3h9l5 5v2 M14 3v5h5 M21 16a4 4 0 1 0 .5 3 M21 12.5V16h-3.5',
    showAll:'M3 5h18l-7 8v6l-4 2v-8z M16 15l5 5 M21 15l-5 5',
    estimate:'M3 3h8l10 10-8 8L3 11z M7.5 7.5h.1',
    cost:'M2 5h20v8 M2 5v12h9 M14.5 11a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0z M15 18h7',
    payment:'M2 6h20v12H2z M14.5 12a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0z M5.5 9.5h.1 M18.5 14.5h.1',
    finance:'M3 4h18v16H3z M7 16v-3 M12 16V8 M17 16v-6',
    tracking:'M4 3h12v8 M4 3v18h7 M8 7h5 M8 11h2 M22 16a5 5 0 1 1-10 0 5 5 0 0 1 10 0 M15 16l1 1 3-3',
    saveNext:'M11 20H3V3h11l4 4v5 M7 3v5h6 M12 18h9 M18 15l3 3-3 3',
    materials:'M8 3h8v8H8z M3 13h8v8H3z M13 13h8v8h-8z',
    movements:'M8 20V4 M4 8l4-4 4 4 M16 4v16 M12 16l4 4 4-4',
    vendors:'M2 6h12v11H2z M14 10h4l4 4v3h-8 M8 18a2 2 0 1 1-4 0 M20 18a2 2 0 1 1-4 0',
    stockIn:'M3 9h10v12H3z M3 13h10 M22 6h-6 M19 3l-3 3 3 3',
    stockOut:'M3 9h10v12H3z M3 13h10 M15 6h6 M18 3l3 3-3 3'
  };
  const icons={logout:'exit',newDoc:'file',manageBackup:'database',library:'books',print:'grid',preview:'eye',storeDoc:'save',
    closeHistory:'close',closeRelated:'close',makeRelated:'follow',exportBackup:'download',restoreBackup:'upload',
    closeBackup:'close',closeArchive:'close',saveCompany:'save',add:'add',back:'back',workspaceClose:'back',
    downloadExcel:'sheet',quotePrint:'print',exportAccount:'accountExport'};
  const commands={
    Close:'close',Cancel:'back','Go back':'back',Open:'eye','Open draft':'edit','Open and edit':'edit',
    'View issued document':'record','Use in current document':'follow','Create related document':'follow',History:'history',
    Edit:'edit','Edit material':'edit','Edit / Reset':'edit',Copy:'copy','Open copy':'copy','Copy estimate':'clipboard',
    Delete:'trash','Delete customer':'trash',Remove:'trash','Remove contact':'trash','Remove photo':'trash',
    'Delete permanently':'purge','Delete selected permanently':'purge','Empty recycle bin':'emptyBin',
    Restore:'restore','Restore selected':'restore','Restore document':'restore','Clear form':'erase','Clear filters':'erase',Retry:'refresh',
    Confirm:'check',Approve:'check','Approve document':'check','Cancel document':'cancel',
    'Suspend customer':'pause','Reactivate customer':'play','Move to recycle bin':'trash',
    Save:'save','Save changes':'save','Save customer':'save','Save profile':'save','Save settings':'save','Save current draft':'save',
    'Save as another draft':'copy','Save as copy':'copy','Save project':'save','Save template':'template','Save custom material with this name':'material',
    'Add customer':'customerAdd','Add user':'userAdd','Add contact':'contactAdd','Add to estimate':'add',
    Previous:'previous',Next:'next',Print:'print',Download:'download',
    'PDF from the issued record':'record','Download host recovery bundle':'recovery','Download diagnostics':'diagnostics','Change password':'key',
    'Send to BOQ':'follow','More actions':'more','Area calculator':'area','Flange designer':'flange','Projects and templates':'projects',
    Fit:'fit','Zoom in':'zoomIn','Zoom out':'zoomOut',Grid:'mesh',Dimensions:'dimension','3D preview':'cube'
  };
  for(const [key,[,,path]] of Object.entries(modes))paths['mode-'+key]=path;
  const masks={};
  for(const [key,path] of Object.entries(paths)){
    const svg='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="'+path+'" fill="none" stroke="black" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>';
    masks[key]='url("data:image/svg+xml,'+encodeURIComponent(svg)+'")';
  }
  const summary=document.createElement('summary');
  const summaryIcon=document.createElement('i');summaryIcon.className='mode-icon';summary.append(summaryIcon);
  const menu=document.createElement('div');mode.append(summary,menu);
  let value='both',scope='',pending=Promise.resolve();
  function apply(next){
    value=Object.hasOwn(modes,next)?next:'both';
    document.body.dataset.buttonMode=value;
    const title=wording('รูปแบบปุ่ม','Button display')+' · '+wording(...modes[value]);
    summary.title=title;summary.setAttribute('aria-label',title);
    summaryIcon.style.setProperty('--mode-icon',masks['mode-'+value]);
    for(const option of menu.children){
      const selected=option.value===value;
      option.setAttribute('aria-pressed',String(selected));
      option.lastChild.hidden=!selected;
    }
  }
  loadButtonMode=user=>{
    scope='cid-button-mode:'+user.id;
    try{apply(user.buttonMode||localStorage.getItem(scope)||localStorage.getItem('cid-button-mode'))}
    catch{apply(user.buttonMode)}
  };
  for(const [key,[th,en]] of Object.entries(modes)){
    const choice=document.createElement('button');choice.type='button';choice.value=key;
    const icon=document.createElement('i');icon.className='mode-icon';icon.style.setProperty('--mode-icon',masks['mode-'+key]);
    const check=document.createElement('span');check.className='mode-check';check.textContent='✓';check.setAttribute('aria-hidden','true');
    choice.append(icon,localize(document.createElement('span'),[th,en]),check);
    choice.onclick=()=>{
      mode.open=false;summary.focus();
      if(value===key)return;
      apply(key);
      if(scope){
        try{localStorage.setItem(scope,key)}catch{}
        pending=pending.then(()=>api('preferences',{buttonMode:key})).catch(error=>toast(error.message,'error'));
      }
    };
    menu.append(choice);
  }
  mode.addEventListener('keydown',event=>{if(event.key==='Escape'&&mode.open){mode.open=false;summary.focus()}});
  document.addEventListener('pointerdown',event=>{if(!mode.contains(event.target))mode.open=false});
  document.addEventListener('languagechange',()=>apply(value));
  apply(value);
  function decorate(button){
    // These controls own their visual content, including user-provided names.
    if(button.matches('[data-view],.customer-name,#themeToggle')||button.closest('.language-switch,.button-mode'))return;
    const rowAction=button.dataset.rowAction;
    const english=button.dataset.langEn||button.querySelector(':scope > [data-lang-en]')?.dataset.langEn;
    const icon=rowAction||button.dataset.buttonIcon||icons[button.id]||commands[english];
    if(!Object.hasOwn(masks,icon)){
      if(button.dataset.symbol){
        delete button.dataset.symbol;button.style.removeProperty('--action-icon');
        button.removeAttribute('title');button.removeAttribute('aria-label');
      }
      return;
    }
    if(button.dataset.symbol!==icon){
      button.dataset.symbol=icon;button.style.setProperty('--action-icon',masks[icon]);
    }
    const label=rowAction||button.id==='notifications'?button.getAttribute('aria-label'):
      button.id==='closeArchive'?t('ปิดคลังเอกสาร'):button.textContent.trim();
    if(label&&button.title!==label)button.title=label;
    if(label&&button.getAttribute('aria-label')!==label)button.setAttribute('aria-label',label);
  }
  document.querySelectorAll('button').forEach(decorate);
  new MutationObserver(records=>{
    const changed=new Set();
    for(const record of records){
      const parent=record.target.nodeType===1?record.target:record.target.parentElement;
      const button=parent?.closest('button');
      if(button){changed.add(button);continue}
      for(const added of record.addedNodes)if(added.nodeType===1&&added.isConnected){
        if(added.matches('button'))changed.add(added);
        else for(const child of added.querySelectorAll('button'))changed.add(child);
      }
    }
    for(const button of changed)if(button.isConnected)decorate(button);
  }).observe(document.body,{subtree:true,childList:true,characterData:true,attributeFilter:['data-button-icon','data-row-action']});
  el('exportAccount').onclick=async()=>{
    const button=el('exportAccount');button.disabled=true;
    try{
      const ticket=await libraryAction('export-account',{});
      const url=URL.createObjectURL(new Blob([JSON.stringify(ticket)],{type:'application/json'}));
      const link=document.createElement('a');link.href=url;link.download='CI-D-BOQ.cidaccount';link.click();
      setTimeout(()=>URL.revokeObjectURL(url),30000);
      localize(el('backupMessage'),['นำไฟล์บัญชีไปเลือกที่หน้าเข้าสู่ระบบของเครื่องใหม่','Select this account file at first sign-in on the new PC.']);
    }catch(error){localize(el('backupMessage'),error.message)}
    finally{button.disabled=false}
  };
})();

