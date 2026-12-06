// Node built-ins: confirmed progress, lost acknowledgements, retries and pause/resume.
const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm'), {webcrypto,randomUUID}=require('node:crypto');
const transfers=new Map(), cache=new Map();let lostAck=true, failChunks=0, requests=0, chunkCalls=0, htmlError=0, conflict=false;
const copy=x=>JSON.parse(JSON.stringify(x));
class XHR {
  constructor(){this.headers={};}
  open(method,url){this.method=method;this.url=url;}
  setRequestHeader(key,value){this.headers[key]=value;}
  abort(){this.aborted=true;this.onabort?.();}
  send(body){requests++;queueMicrotask(async()=>{if(this.aborted)return;let response,status=200;
    const match=this.url.match(/^\/uploads\/([^/]+)(?:\/(.*))?$/);
    if(this.url==='/uploads/start'){
      const data=JSON.parse(body),existing=transfers.get(data.id);
      response=existing||{id:data.id,state:'open',expires_at:new Date(Date.now()+1800000).toISOString(),server_now:new Date().toISOString(),chunk_size:7,files:data.files.map(f=>({id:randomUUID(),name:f.name,size:f.size,offset:0,bytes:[]})),result:{}};transfers.set(data.id,response);
    }else{
      const state=transfers.get(match?.[1]), action=match?.[2]||'';
      if(!state){response={error:'Expired'};status=410;}
      else if(action.startsWith('files/')){
        chunkCalls++;
        if(htmlError){this.status=htmlError;htmlError=0;this.responseText='<html>Proxy error</html>';return this.onload();}
        if(conflict){conflict=false;this.status=409;this.responseText=JSON.stringify({error:'Chunk offset conflicts'});return this.onload();}
        if(failChunks){failChunks--;return this.onerror();}
        const part=state.files.find(p=>p.id===action.slice(6)),offset=Number(this.headers['Upload-Offset']),bytes=[...new Uint8Array(await body.arrayBuffer())];
        if(offset===part.offset){part.bytes.push(...bytes);part.offset+=bytes.length;}
        else assert.deepEqual(part.bytes.slice(offset,offset+bytes.length),bytes);
        response={offset:part.offset};
        if(lostAck){lostAck=false;return this.onerror();}
      }else if(action==='complete'){if(state.state==='open')state.state='ready';response=state;}
      else if(action==='discard'){transfers.delete(state.id);response={discarded:true};}
      else response=state;
    }
    this.status=status;this.responseText=JSON.stringify(copy(response));this.onload();
  });}
}
const source = fs.readFileSync('static/uploads.js','utf8');
function openForm(owner = '42') {
  const window = {}, document = {body: {dataset: {uploadOwner: owner}}};
  vm.runInNewContext(source,{window,document,location:{pathname:'/animals/1/edit'},XMLHttpRequest:XHR,crypto:{subtle:webcrypto.subtle,randomUUID},Blob,DOMException,Uint8Array,Date,localStorage:{getItem:k=>cache.get(k),setItem:(k,v)=>cache.set(k,v),removeItem:k=>cache.delete(k)},setTimeout:(fn)=>setTimeout(fn,0),clearTimeout});
  return window;
}
const window = openForm();
const file=(name,value)=>Object.assign(new Blob([value]),{name,lastModified:100});
(async()=>{
  const files=[file('one.png','12345678901234567890'),file('two.png','abcdefghijklmno')], progress=[];
  const result=await window.TailUploads.uploadFiles(files,{csrf:'csrf',onProgress:p=>progress.push(p.confirmed)});
  const saved=transfers.get(result.id);
  assert.equal(saved.files.reduce((n,f)=>n+f.offset,0),35);
  assert.equal(Buffer.from(saved.files[0].bytes).toString(),'12345678901234567890');
  assert.equal(Buffer.from(saved.files[1].bytes).toString(),'abcdefghijklmno');
  assert.ok(progress.every((n,i)=>i===0||n>=progress[i-1]),'Overall confirmed progress never resets per file');
  const before=chunkCalls;await window.TailUploads.uploadFiles(files,{csrf:'csrf'});assert.equal(chunkCalls,before,'Ready bytes are not re-uploaded');
  saved.state='consumed';saved.result={redirect_url:'/photo-batches/old'};
  const replay=await window.TailUploads.uploadFiles(files,{csrf:'csrf',allowConsumedToken:saved.id});assert.equal(replay.id,saved.id);
  const newIntent=await window.TailUploads.uploadFiles(files,{csrf:'csrf'});assert.notEqual(newIntent.id,saved.id,'An intentional identical re-upload creates a new batch instead of replaying a completed submission');
  const controller=new AbortController(),paused=[file('pause.png','XXXXXXXXXXXXXXXXXXXX')];
  await assert.rejects(window.TailUploads.uploadFiles(paused,{csrf:'csrf',signal:controller.signal,onProgress:p=>{if(p.confirmed>=7)controller.abort();}}),e=>e.name==='AbortError');
  const partial=[...transfers.values()].find(t=>t.files[0].name==='pause.png');assert.equal(partial.files[0].offset,7);
  const resumed=await window.TailUploads.uploadFiles(paused,{csrf:'csrf'});assert.equal(resumed.id,partial.id);assert.equal(transfers.get(resumed.id).files[0].bytes.length,20);
  const secondBrowserTab = openForm();
  const reopened = [file('pause.png','XXXXXXXXXXXXXXXXXXXX')];
  assert.equal((await secondBrowserTab.TailUploads.checkResume(reopened)).confirmed,20);
  assert.equal(await openForm('99').TailUploads.checkResume(reopened),null);
  const reversed = [file('two.png','abcdefghijklmno'), file('one.png','12345678901234567890')];
  assert.equal((await secondBrowserTab.TailUploads.checkResume(reversed)).confirmed,35);
  assert.equal((await secondBrowserTab.TailUploads.uploadFiles(reversed)).id,newIntent.id);
  const newlySelected = [file('resume.png','ABCDEFGHIJKLMNOPQRST')], stop = new AbortController();
  await assert.rejects(window.TailUploads.uploadFiles(newlySelected,{signal:stop.signal,onProgress:p=>{if(p.confirmed===7)stop.abort();}}),e=>e.name==='AbortError');
  const match = await secondBrowserTab.TailUploads.checkResume(newlySelected);
  assert.equal(match.confirmed,7);
  const prior = [...transfers.values()].find(t=>t.files[0].name==='resume.png');
  conflict=true;
  await assert.rejects(secondBrowserTab.TailUploads.uploadFiles(newlySelected),/Chunk offset conflicts/);
  assert.equal((await secondBrowserTab.TailUploads.checkResume(newlySelected)).confirmed,7);
  htmlError=502;
  assert.equal((await secondBrowserTab.TailUploads.uploadFiles(newlySelected)).id,prior.id);
  failChunks=5;const retryFiles=[file('retry.png','123456789')];
  await assert.rejects(window.TailUploads.uploadFiles(retryFiles,{csrf:'csrf'}),/The connection was interrupted\./);
  const count=transfers.size;await window.TailUploads.uploadFiles(retryFiles,{csrf:'csrf'});assert.equal(transfers.size,count,'A later retry resumes the same session');
  const expireFiles=[file('expire.png','data')];const expired=await window.TailUploads.uploadFiles(expireFiles,{csrf:'csrf'});transfers.delete(expired.id);
  const fresh=await window.TailUploads.uploadFiles(expireFiles,{csrf:'csrf'});assert.notEqual(fresh.id,expired.id);
  console.log('Chunk transport passed: lost acknowledgements, checksums, overall confirmed progress, ready reuse, pause/resume, bounded retries and expired-session restart.');
})().catch(error=>{console.error(error);process.exitCode=1;});
