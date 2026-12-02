/* Resumable, owner-scoped image transport. Confirmed bytes drive overall progress. */
(() => {
  const sleep = (ms, signal) => new Promise((resolve, reject) => {
    const timer = setTimeout(resolve, ms);
    signal?.addEventListener('abort', () => { clearTimeout(timer); reject(new DOMException('Upload paused.', 'AbortError')); }, {once: true});
  });
  const hex = async (blob) => [...new Uint8Array(await crypto.subtle.digest('SHA-256', await blob.arrayBuffer()))].map(x => x.toString(16).padStart(2, '0')).join('');
  const jsonRequest = (url, {method='GET', body=null, csrf, signal, headers={}}={}) => new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    const fail = (message, status=0) => reject(Object.assign(new Error(message), {status}));
    xhr.open(method, url); xhr.timeout=60000;
    xhr.setRequestHeader('Accept','application/json');
    if(csrf) xhr.setRequestHeader('X-CSRFToken',csrf);
    Object.entries(headers).forEach(([key,value]) => xhr.setRequestHeader(key,String(value)));
    const abort = () => xhr.abort();
    signal?.addEventListener('abort',abort,{once:true});
    const cleanup=()=>signal?.removeEventListener('abort',abort);
    xhr.onload=()=>{cleanup();let data;try{data=JSON.parse(xhr.responseText);}catch(_){return fail('The upload session may have ended. Sign in again if needed, then retry.',xhr.status || 401);}
      if(xhr.status>=200 && xhr.status<300) resolve(data); else fail(data.error || `Upload request failed (${xhr.status}).`,xhr.status);};
    xhr.onerror=()=>{cleanup();fail('Connection interrupted. Confirmed chunks are kept; retry to resume.');};
    xhr.ontimeout=()=>{cleanup();fail('The upload request timed out. Retry to resume.');};
    xhr.onabort=()=>{cleanup();reject(new DOMException('Upload paused. Save again to resume.', 'AbortError'));};
    if(signal?.aborted){reject(new DOMException('Upload paused.', 'AbortError'));return;}
    xhr.send(body);
  });
  const transient = error => !error.status || error.status>=500 && error.status!==507 || error.status===429;
  const retry = async (fn, {signal,onRetry=()=>{}}={}) => {
    for(let attempt=0;;attempt++){
      try{return await fn();}catch(error){
        if(error.name==='AbortError'|| !transient(error)||attempt>=3) throw error;
        onRetry(attempt+1);await sleep(500*2**attempt,signal);
      }
    }
  };
  let tabScope;try{tabScope=sessionStorage.getItem('tailtrails-upload-tab')||crypto.randomUUID();sessionStorage.setItem('tailtrails-upload-tab',tabScope);}catch(_){tabScope=crypto.randomUUID();}
  const readCache=key=>{try{return JSON.parse(localStorage.getItem(key)||'null');}catch(_){return null;}};
  const writeCache=(key,value)=>{try{localStorage.setItem(key,JSON.stringify(value));}catch(_){}};
  const removeCache=key=>{try{localStorage.removeItem(key);}catch(_){}};
  async function uploadFiles(files,{purpose='photos',scope=location.pathname,csrf,onProgress=()=>{},signal,discardOnAbort=false,allowConsumedToken=null}={}){
    if(!files.length) throw new Error('Choose at least one image.');
    const owner=document.body.dataset.uploadOwner || 'current';
    const signatures=[];
    for(const file of files)signatures.push([file.name,file.size,file.lastModified,await hex(new Blob([file.slice(0,65536),file.slice(Math.max(0,file.size-65536))]))]);
    const fingerprint=await hex(new Blob([JSON.stringify(signatures)]));
    const key=`tailtrails-upload:${tabScope}:${owner}:${purpose}:${scope}:${fingerprint}`;
    let cached=readCache(key), state, serverOffset=0, id=cached?.id || crypto.randomUUID();
    const notify=(extra={})=>onProgress({confirmed:state?.files.reduce((sum,file)=>sum+file.offset,0)||0,total:files.reduce((sum,file)=>sum+file.size,0),expiresAt:state?.expires_at,remainingSeconds:state?Math.max(0,(Date.parse(state.expires_at)-Date.now()-serverOffset)/1000):null,...extra});
    try{
      if(cached){
        try{state=await retry(()=>jsonRequest(`/uploads/${id}`,{csrf,signal}),{signal,onRetry:n=>notify({retry:n})});}
        catch(error){if(error.status!==410)throw error;removeCache(key);id=crypto.randomUUID();}
      }
      if(state?.state==='consumed' && state.id!==allowConsumedToken){removeCache(key);state=null;id=crypto.randomUUID();}
      if(!state){state=await retry(()=>jsonRequest('/uploads/start',{method:'POST',csrf,signal,headers:{'Content-Type':'application/json'},body:JSON.stringify({id,purpose,files:files.map(file=>({name:file.name,size:file.size,type:file.type}))})}),{signal,onRetry:n=>notify({retry:n})});}
      serverOffset=Date.parse(state.server_now)-Date.now();writeCache(key,{id,expiresAt:state.expires_at});notify();
      for(let i=0;i<files.length && state.state==='open';i++){
        const part=state.files[i], file=files[i];
        while(part.offset<part.size){
          if(signal?.aborted)throw new DOMException('Upload paused.', 'AbortError');
          const offset=part.offset, blob=file.slice(offset,Math.min(file.size,offset+state.chunk_size)), checksum=await hex(blob);
          try{
            const result=await jsonRequest(`/uploads/${id}/files/${part.id}`,{method:'POST',csrf,signal,body:blob,headers:{'Upload-Offset':offset,'Upload-Checksum':checksum,'Content-Type':'application/octet-stream'}});
            part.offset=result.offset;state.files[i].offset=result.offset;notify({file:i+1,count:files.length});
          }catch(error){
            if(error.name==='AbortError'||!transient(error))throw error;
            // Recover a confirmed offset after a response is lost, then retry this part.
            state=await retry(()=>jsonRequest(`/uploads/${id}`,{csrf,signal}),{signal,onRetry:n=>notify({retry:n})});
            const confirmed=state.files[i].offset;
            if(confirmed>part.offset){part.offset=confirmed;notify({file:i+1,count:files.length});continue;}
            await retry(()=>jsonRequest(`/uploads/${id}/files/${part.id}`,{method:'POST',csrf,signal,body:blob,headers:{'Upload-Offset':offset,'Upload-Checksum':checksum,'Content-Type':'application/octet-stream'}}).then(result=>{part.offset=result.offset;state.files[i].offset=result.offset;}),{signal,onRetry:n=>notify({retry:n})});
            notify({file:i+1,count:files.length});
          }
        }
        state.files[i].offset=part.offset;
      }
      notify({processing:true});
      state=await retry(()=>jsonRequest(`/uploads/${id}/complete`,{method:'POST',csrf,signal}),{signal,onRetry:n=>notify({retry:n})});
      notify({complete:true});return {...state,token:id};
    }catch(error){
      if(error.status===410)removeCache(key);
      if([400,409,413].includes(error.status)){removeCache(key);jsonRequest(`/uploads/${id}/discard`,{method:'POST',csrf}).catch(()=>{});}
      if(error.name==='AbortError' && discardOnAbort){removeCache(key);jsonRequest(`/uploads/${id}/discard`,{method:'POST',csrf}).catch(()=>{});}
      throw error;
    }
  }
  window.TailUploads={uploadFiles,jsonRequest,retry};
})();
