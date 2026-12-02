const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('static/app.js','utf8');
const start=source.indexOf('  const coverChoices ='), end=source.indexOf('  const photoInput =',start), events=source.indexOf('  coverChoices.forEach'), eventsEnd=source.indexOf("  photoEditor.addEventListener('submit'",events);
class Choice extends EventTarget{constructor(value){super();this.value=String(value);this.checked=false;this.message='';}setCustomValidity(value){this.message=value;}}
const cover=Array.from({length:6},(_,i)=>new Choice(i)),pub=cover.map(c=>new Choice(c.value)),remove=cover.map(c=>new Choice(c.value)),count={};
cover[0].checked=pub[0].checked=true;
const lists={'[name="primary_photo"]':cover,'[name="publish_photo"]':pub,'[name="remove_photo"]':remove};
const $=selector=>selector==='[data-public-selection-count]'?count:lists[selector.replace(/\[value="\d+"\]/,'')]?.find(c=>c.value===selector.match(/value="(\d+)"/)?.[1]);
vm.runInNewContext(source.slice(start,end)+source.slice(events,eventsEnd),{photoEditor:{},$, $$:selector=>lists[selector]||[],updateSelectionMessage(){}});
pub[0].checked=false;pub[0].dispatchEvent(new Event('change'));assert.equal(cover[0].checked,false);assert.match(count.textContent,/0 of 5/);
cover[1].checked=true;cover[1].dispatchEvent(new Event('change'));assert.equal(pub[1].checked,true);
pub.forEach(c=>c.checked=true);pub[5].dispatchEvent(new Event('change'));assert.match(pub[0].message,/no more than five/);
pub[5].checked=false;pub[5].dispatchEvent(new Event('change'));assert.ok(pub.every(c=>!c.message));assert.match(count.textContent,/5 of 5/);
remove[1].checked=true;remove[1].dispatchEvent(new Event('change'));assert.equal(pub[1].checked,false);assert.equal(cover[1].checked,false);
console.log('Public gallery controls passed: zero publication, cover selection, five-photo limit, deletion consistency and live count.');
