/* Shared upload-photo viewer; fetches one authorized item, across list pages. */
(() => {
  function initialize(dialog){
    if(dialog.dataset.initialized)return dialog._viewer;
    dialog.dataset.initialized='true';
    const find=selector=>dialog.querySelector(selector), image=find('[data-viewer-image]'), missing=find('[data-viewer-unavailable]'), position=find('[data-viewer-position]'), caption=find('[data-viewer-caption]'), previous=find('[data-viewer-previous]'), next=find('[data-viewer-next]');
    let base, index=-1, total=0, opener, request, generation=0, start;
    const unavailable=text=>{image.hidden=true;missing.hidden=false;missing.textContent=text;};
    const controls=()=>{previous.disabled=next.disabled=total<2;position.textContent=index>=0&&total?`${index+1} / ${total}`:total?`Image removed · ${total} remaining`:'Image unavailable';};
    const load=async(target)=>{
      request?.abort();request=new AbortController();const ticket=++generation;
      unavailable('Loading photo…');const url=new URL(base,location.href);url.searchParams.delete('photo');url.searchParams.delete('index');
      Object.entries(target).forEach(([key,value])=>url.searchParams.set(key,String(value)));
      try{
        const response=await fetch(url,{signal:request.signal,cache:'no-store',headers:{Accept:'application/json'}});
        const data=await response.json();if(ticket!==generation||!dialog.open)return;
        if(!response.ok){if(typeof data.total==='number'){total=data.total;index=-1;}controls();unavailable(data.error||'Photo could not be loaded. Close and try again.');return;}
        index=data.index;total=data.total;caption.textContent=data.caption;controls();
        if(!data.src){unavailable('Image no longer available');return;}
        image.onload=()=>{if(ticket!==generation)return;missing.hidden=true;image.hidden=false;};
        image.onerror=()=>{if(ticket===generation)unavailable('Image no longer available');};
        image.alt=data.caption;image.src=data.src;
      }catch(error){if(error.name!=='AbortError'&&ticket===generation){controls();unavailable('We couldn’t load the photo. Close the viewer and try again. If your session expired, sign in first.');}}
    };
    const step=direction=>{if(total>1)load({index:index<0?(direction>0?0:total-1):(index+direction+total)%total});};
    previous.addEventListener('click',()=>step(-1));next.addEventListener('click',()=>step(1));
    find('[data-viewer-close]').addEventListener('click',()=>dialog.close());
    dialog.addEventListener('click',event=>{if(event.target===dialog)dialog.close();});
    dialog.addEventListener('keydown',event=>{if(event.key==='ArrowLeft'||event.key==='ArrowRight'){event.preventDefault();step(event.key==='ArrowLeft'?-1:1);}});
    const stage=find('[data-viewer-stage]');stage.addEventListener('pointerdown',event=>{start={x:event.clientX,y:event.clientY};});
    stage.addEventListener('pointerup',event=>{if(!start)return;const x=event.clientX-start.x,y=event.clientY-start.y;start=null;if(Math.abs(x)>50&&Math.abs(x)>Math.abs(y))step(x<0?1:-1);});
    dialog.addEventListener('close',()=>{generation++;request?.abort();image.onload=image.onerror=null;image.removeAttribute('src');document.documentElement.classList.remove('lightbox-open');opener?.focus();});
    dialog._viewer={open(button){base=button.dataset.photoViewerUrl;opener=button;total=0;index=-1;caption.textContent='Photo';controls();if(!dialog.open)dialog.showModal();document.documentElement.classList.add('lightbox-open');load({photo:button.dataset.photoId});}};
    return dialog._viewer;
  }
  document.addEventListener('click',event=>{const button=event.target.closest('[data-photo-open]');if(!button)return;const dialog=document.querySelector('[data-upload-photo-viewer]');if(!dialog)return;event.preventDefault();initialize(dialog).open(button);});
})();
