const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('static/app.js', 'utf8');
const script = source.slice(source.indexOf('const systemRefreshForm'), source.indexOf('// Search suggestions for filter forms.'));
class Target {
  listeners = new Map();
  addEventListener(name, callback) { this.listeners.set(name, callback); }
  emit(name, data) { this.listeners.get(name)?.({data}); }
}
const streams = [];
class EventSource extends Target {
  static CLOSED = 2;
  constructor(url) { super(); this.url = url; streams.push(this); }
  close() { this.readyState = EventSource.CLOSED; }
}
const document = new Target();
const window = new Target();
window.location = {href: 'http://localhost/system'};
window.history = {replaceState() {}};
const select = new Target(); select.value = '5';
const status = {hidden: true, textContent: ''};
const snapshot = {innerHTML: '<p>Initial snapshot</p>'};
const elements = {
  '[data-system-refresh-form]': {dataset: {systemStreamUrl: '/system/stream'}},
  '[data-system-refresh]': select,
  '[data-system-refresh-status]': status,
  '[data-system-snapshot]': snapshot,
};
vm.runInNewContext(script, {$: key => elements[key], EventSource, document, window, history: window.history, URL});
assert.equal(status.hidden, false);
streams[0].emit('snapshot', '{broken');
assert.equal(snapshot.innerHTML, '<p>Initial snapshot</p>');
assert.match(status.textContent, /last available snapshot/);
streams[0].emit('error');
assert.match(status.textContent, /trying to reconnect/);
select.value = '2'; select.emit('change');
assert.equal(streams[0].readyState, EventSource.CLOSED);
assert.equal(streams[1].url.searchParams.get('refresh'), '2');
streams[0].emit('snapshot', JSON.stringify({html: '<p>Stale</p>'}));
assert.equal(snapshot.innerHTML, '<p>Initial snapshot</p>');
streams[1].emit('snapshot', JSON.stringify({html: '<p>Updated</p>'}));
assert.equal(snapshot.innerHTML, '<p>Updated</p>');
streams[1].close(); streams[1].emit('error');
assert.match(status.textContent, /Reload the page/);
assert.equal(snapshot.innerHTML, '<p>Updated</p>');
console.log('System refresh passed: invalid snapshots, stale events, reconnect and closed-stream feedback.');