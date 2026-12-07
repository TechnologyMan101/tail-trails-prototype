const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Element extends EventTarget{constructor(){super();this.dataset={};this.hidden=false;this.disabled=false;this.textContent='';}removeAttribute(name){delete this[name];}focus(){this.focused=true;}}
const dialog=new Element(),image=new Element(),missing=new Element(),position=new Element(),caption=new Element(),prev=new Element(),next=new Element(),close=new Element(),stage=new Element();
const nodes={'[data-viewer-image]':image,'[data-viewer-unavailable]':missing,'[data-viewer-position]':position,'[data-viewer-caption]':caption,'[data-viewer-previous]':prev,'[data-viewer-next]':next,'[data-viewer-close]':close,'[data-viewer-stage]':stage};
dialog.querySelector=s=>nodes[s];dialog.showModal=()=>{dialog.open=true;};dialog.close=()=>{dialog.open=false;dialog.dispatchEvent(new Event('close'));};
const button=new Element();button.dataset={photoViewerUrl:'/photos/view?kind=contribution&object=1',photoId:'12'};button.closest=()=>button;
const document=new EventTarget();document.querySelector=()=>dialog;let locked=false;document.documentElement={classList:{add:()=>locked=true,remove:()=>locked=false}};
const items=[{id:11,caption:'first',src:'/first.jpg'},{id:12,caption:'removed',src:''},{id:13,caption:'third',src:'/third.jpg'}];let requests=[];
vm.runInNewContext(fs.readFileSync('static/photo_viewer.js','utf8'),{document,URL,location:{href:'https://example.test/contributions/1'},AbortController,fetch:async url=>{requests.push(url.href);const p=url.searchParams;const rawIndex = Number(p.get('index'));
  const index = p.has('photo')
    ? items.findIndex(x => x.id === Number(p.get('photo')))
    : ((rawIndex % items.length) + items.length) % items.length;
  if (index < 0) return {ok:false,json:async()=>({error:'Image no longer available.',total:items.length})};
  return {ok:true,json:async()=>({...items[index],index,total:items.length})};}});
const settle=()=>new Promise(setImmediate);
(async()=>{
 const click=new Event('click',{cancelable:true});Object.defineProperty(click,'target',{value:button});document.dispatchEvent(click);await settle();
 assert.ok(dialog.open&&locked);assert.equal(position.textContent,'2 / 3');assert.equal(missing.textContent,'Image no longer available');
 next.dispatchEvent(new Event('click'));await settle();image.onload();assert.equal(position.textContent,'3 / 3');assert.equal(image.hidden,false);assert.equal(missing.hidden,true);
 image.onerror();assert.equal(image.hidden,true);assert.equal(missing.textContent,'Image no longer available');
 dialog.dispatchEvent(Object.assign(new Event('keydown',{cancelable:true}),{key:'ArrowRight'}));await settle();image.onload();assert.equal(position.textContent,'1 / 3');assert.equal(image.hidden,false);
 stage.dispatchEvent(Object.assign(new Event('pointerdown'),{clientX:200,clientY:10}));stage.dispatchEvent(Object.assign(new Event('pointerup'),{clientX:90,clientY:15}));await settle();assert.equal(position.textContent,'2 / 3');
 close.dispatchEvent(new Event('click'));assert.ok(!locked&&!dialog.open&&button.focused);assert.ok(!('src' in image));
 items.splice(1);
 const reopen=new Event('click',{cancelable:true});Object.defineProperty(reopen,'target',{value:button});
 document.dispatchEvent(reopen);await settle();
 assert.equal(position.textContent,'Image removed · 1 remaining');
 assert.equal(prev.disabled,false);assert.equal(next.disabled,false);
 prev.dispatchEvent(new Event('click'));await settle();image.onload();
 assert.equal(new URL(requests.at(-1)).searchParams.get('index'),'-1');
 assert.equal(position.textContent,'1 / 1');assert.equal(image.src,'/first.jpg');
 assert.equal(prev.disabled,true);assert.equal(next.disabled,true);
 console.log('Photo viewer passed: full-group index, unavailable slots, failed image recovery, wrapping arrows, swipe, scroll lock and focus restoration.');
})().catch(e=>{console.error(e);process.exitCode=1;});
