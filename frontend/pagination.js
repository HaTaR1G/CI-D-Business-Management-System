'use strict';

function listControl(parent, title, options) {
  const wrapper=document.createElement('label');
  wrapper.append(localize(document.createElement('span'),title));
  const select=document.createElement('select');
  for(const [value,name] of options)select.append(localize(new Option('',value),name));
  wrapper.append(select);
  parent.append(wrapper);
  return select;
}

function pagedList({controls, footer, request, draw, search, filter, sort='desc', filters={}, initialSearch='',
                    sortFields, onLoading=()=>{}, onError=error=>showError(error)}) {
  controls.classList.add('list-controls');
  footer.classList.add('pagination');
  if(!search)search=input(controls,['ค้นหา','Search'],'','search');
  if(initialSearch)search.value=initialSearch;
  search.maxLength=200;
  const order=listControl(controls,['ลำดับ','Order'],[
    ['desc',['มากไปน้อย','Descending']],['asc',['น้อยไปมาก','Ascending']]
  ]);
  order.value=sort;
  const sortField=sortFields&&listControl(controls,['เรียงตาม','Sort by'],sortFields);
  const size=listControl(controls,['รายการต่อหน้า','Rows per page'],[10,20,50,100].map(n=>[n,String(n)]));
  size.value='20';
  const numbers=document.createElement('nav');
  numbers.setAttribute('aria-label',wording('เลขหน้า','Pages'));
  numbers.className='page-numbers';
  const status=document.createElement('small');
  status.setAttribute('role','status');
  footer.append(numbers,status);
  let current=1,sequence=0,timer,inFlight;

  function controlsFor(result) {
    numbers.replaceChildren();
    const pages=Math.max(1,Math.ceil(result.total/result.size));
    const button=(text,page,disabled=false,selected=false)=>{
      const node=action(text,()=>load(page),numbers);
      node.disabled=disabled;
      if(selected)node.setAttribute('aria-current','page');
    };
    button(['ก่อนหน้า','Previous'],current-1,current===1);
    const start=Math.max(1,Math.min(current-2,pages-4)), end=Math.min(pages,start+4);
    if(start>1){
      button('1',1);
      if(start>2)numbers.append('…');
    }
    for(let i=start;i<=end;i++)button(String(i),i,i===current,i===current);
    if(end<pages){
      if(end<pages-1)numbers.append('…');
      button(String(pages),pages);
    }
    button(['ถัดไป','Next'],current+1,current===pages);
    const count=result.total.toLocaleString();
    localize(status,[count+' รายการ',count+' records']);
  }

  async function load(page=current){
    clearTimeout(timer);
    if(!footer.isConnected)return;
    const seq=++sequence;
    inFlight?.abort();
    const controller=new AbortController();inFlight=controller;
    footer.setAttribute('aria-busy','true');
    numbers.inert=true;
    // Most replies arrive at once: keep the current rows, and say "loading" only when the wait is noticeable.
    let waiting=false;
    const announce=()=>{if(!waiting&&seq===sequence&&footer.isConnected){waiting=true;onLoading()}};
    const slow=setTimeout(announce,200);
    try{
      const params=new URLSearchParams({page,size:size.value,q:search.value.trim(),sort:order.value});
      if(filter?.value&&filter.value!=='all')params.set('filter',filter.value);
      if(sortField?.value)params.set('by',sortField.value);
      for(const [key,field] of Object.entries(filters))if(field.value.trim())params.set(key,field.value.trim());
      const signal=AbortSignal.any([controller.signal,AbortSignal.timeout(25000)]);
      const result=await request('?'+params,signal);
      if(seq!==sequence||!footer.isConnected)return;
      current=result.page;
      draw(result.items,result);
      controlsFor(result);
      return true;
    }catch(error){if(seq===sequence&&footer.isConnected){announce();onError(error)}return false}
    finally{
      clearTimeout(slow);
      if(inFlight===controller)inFlight=null;
      if(seq===sequence){footer.removeAttribute('aria-busy');numbers.inert=false}
    }
  }
  search.addEventListener('input',()=>{
    ++sequence;inFlight?.abort();clearTimeout(timer);timer=setTimeout(()=>load(1),180);
  });
  for(const field of [filter,order,size,sortField,...Object.values(filters)])field?.addEventListener('change',()=>load(1));
  footer.refreshList=load;
  footer.dataset.refreshList='';
  return load;
}
