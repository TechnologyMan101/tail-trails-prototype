// Run with: node tests/test_submission_picker.js. Node built-ins only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/app.js', 'utf8').split('// Search suggestions for filter forms.')[1].split('// Live age and measurement controls.')[0];
const settle = async () => { await new Promise(setImmediate); };
class Element {
  constructor() { this.handlers = {}; this.attributes = {}; this.children = []; this.dataset = {}; this.value = ''; this.hidden = false; this.classes = new Set(); this.classList = {toggle: (name, on) => on ? this.classes.add(name) : this.classes.delete(name)}; }
  addEventListener(name, fn) { (this.handlers[name] ||= []).push(fn); }
  fire(name, properties = {}) { const event = {target:this, preventDefault() { this.prevented = true; }, ...properties}; return Promise.all((this.handlers[name] || []).map(fn => fn(event))); }
  setAttribute(name, value) { this.attributes[name] = value; }
  removeAttribute(name) { delete this.attributes[name]; }
  append(...children) { children.forEach(c => { this.children.push(c); c.parent = this; }); }
  replaceChildren(...children) { this.children.forEach(c => c.parent = null); this.children = []; this.append(...children); }
  contains(node) { return node === this || this.children.some(c => c.contains(node)); }
  focus() { this.focused = true; }
  scrollIntoView() { this.scrolled = true; }
  click() { return this.fire('click'); }
}
function setup() {
  const picker = new Element(); picker.dataset.searchUrl = '/submissions/animals';
  const names = ['query','id','results','options','count','message','previous','next'];
  const nodes = Object.fromEntries(names.map(n => [n, new Element()]));
  picker.append(...Object.values(nodes)); nodes.options.id = 'search-picker-options'; nodes.results.hidden = true;
  const selectors = Object.fromEntries(names.map(n => [`[data-search-picker-${n}]`, nodes[n]]));
  const requests = [], timers = new Map(); let timerId = 0;
  const document = new Element(); document.createElement = () => new Element();
  const window = new Element(); window.location = {href:'http://localhost/submissions'};
  const bounds = {left:20, width:580};
  const field = {left:450, width:150};
  nodes.query.form = {clientLeft:0, get clientWidth() { return bounds.width; }, getBoundingClientRect: () => bounds};
  picker.getBoundingClientRect = () => field;
  const styles = new Map();
  nodes.results.style = {setProperty: (key, value) => styles.set(key, value)};
  vm.runInNewContext(source, {
    $: selector => selectors[selector], $$: () => [picker], document,
    window, URL, AbortController,
    setTimeout: fn => { timers.set(++timerId, fn); return timerId; }, clearTimeout: id => timers.delete(id),
    fetch: (url, options) => new Promise((resolve, reject) => { requests.push({url, signal:options.signal, resolve: data => resolve({ok:true, json:async () => data}), reject}); }),
  });
  return {picker, ...nodes, document, window, bounds, field, styles, requests, runTimers: () => { const work = [...timers.values()]; timers.clear(); work.forEach(fn => fn()); }};
}
const animal = id => ({id:String(id), name:`Animal ${id}`, animal_id:`TT-${id}`, label:`Animal ${id} · TT-${id}`});
const response = (ids, {page=1, count=ids.length, has_previous=false, has_next=false} = {}) => ({results:ids.map(animal), page,count,has_previous,has_next,start:ids.length?(page-1)*20+1:0,end:ids.length?(page-1)*20+ids.length:0});
(async () => {
  const ui = setup();
  assert.equal(ui.query.attributes.role, 'combobox'); assert.equal(ui.query.attributes['aria-controls'], ui.options.id);
  ui.query.fire('focus'); assert.equal(ui.requests.length, 1);
  assert.equal(ui.styles.get('--picker-width'), '320px');
  assert.equal(ui.styles.get('--picker-offset'), '-170px');
  ui.bounds.width = 240; ui.field.left = 40; ui.field.width = 200;
  await ui.window.fire('resize');
  assert.equal(ui.styles.get('--picker-width'), '240px');
  assert.equal(ui.styles.get('--picker-offset'), '-20px');
  ui.requests[0].resolve(response([1,2])); await settle();
  assert.equal(ui.results.hidden, false); assert.equal(ui.options.children.length, 3);
  await ui.query.fire('keydown', {key:'ArrowDown'}); await ui.query.fire('keydown', {key:'ArrowDown'});
  assert.equal(ui.query.attributes['aria-activedescendant'], 'search-picker-options-1');
  await ui.query.fire('keydown', {key:'Enter'});
  assert.equal(ui.id.value, '1'); assert.equal(ui.query.value, 'Animal 1 · TT-1'); assert.equal(ui.results.hidden, true);
  ui.query.value = 'typed name'; await ui.query.fire('input'); assert.equal(ui.id.value, '', 'Editing text must clear the previous exact animal ID');
  ui.runTimers(); assert.equal(ui.requests[1].url.searchParams.get('q'), 'typed name');
  ui.requests[1].resolve(response([4])); await settle();
  await ui.query.fire('keydown', {key:'ArrowUp'}); assert.equal(ui.query.attributes['aria-activedescendant'], 'search-picker-options-1');
  await ui.query.fire('keydown', {key:'Escape'}); assert.equal(ui.results.hidden, true);

  const paging = setup(); paging.query.fire('focus');
  paging.requests[0].resolve(response(Array.from({length:20}, (_,i)=>i+1), {count:25,has_next:true})); await settle();
  assert.equal(paging.options.children.length, 21, 'Only the current page plus All animals is rendered');
  assert.equal(paging.count.textContent, '1–20 of 25'); assert.equal(paging.previous.disabled, true);
  paging.next.click(); assert.equal(paging.requests[1].url.searchParams.get('page'), '2');
  paging.requests[1].resolve(response([21,22,23,24,25],{page:2,count:25,has_previous:true})); await settle();
  assert.equal(paging.options.children.length, 6); assert.equal(paging.next.disabled,true); assert.equal(paging.previous.disabled,false);
  assert.equal(paging.count.textContent, '21–25 of 25');
  paging.options.children[0].click(); assert.equal(paging.id.value, ''); assert.equal(paging.query.value, '');

  const race = setup(); race.query.value='old'; race.query.fire('input'); race.runTimers();
  race.query.value='new'; race.query.fire('input'); race.runTimers();
  assert.equal(race.requests[0].signal.aborted, true);
  race.requests[1].resolve(response([2])); await settle();
  race.requests[0].resolve(response([1])); await settle();
  assert.equal(race.options.children[1].children[0].textContent, 'Animal 2', 'Late responses cannot replace newer matches');
  race.query.value='none'; race.query.fire('input'); race.runTimers(); race.requests[2].resolve(response([])); await settle();
  assert.match(race.message.textContent, /No animals with submissions match your search/); assert.equal(race.options.children.length, 1);
  race.query.value='failure'; race.query.fire('input'); race.runTimers(); race.requests[3].reject(new Error('offline')); await settle();
  assert.match(race.message.textContent, /couldn’t load suggestions/); assert.equal(race.query.value,'failure'); assert.equal(race.id.value,'');

  const outside = setup(); outside.query.fire('focus');
  await outside.document.fire('pointerdown', {target:new Element()}); assert.equal(outside.results.hidden, true);
  outside.requests[0].resolve(response([1])); await settle(); assert.equal(outside.results.hidden, true);
  outside.query.fire('focus'); outside.requests[1].resolve(response([1])); await settle();
  await outside.document.fire('focusin', {target:new Element()}); assert.equal(outside.results.hidden,true);
  console.log('Submission animal picker passed: keyboard selection, clearing, paging, bounds, stale responses, errors and outside dismissal.');
})().catch(error => {console.error(error); process.exitCode=1;});
