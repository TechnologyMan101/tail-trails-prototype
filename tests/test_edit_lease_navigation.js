const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const script = fs.readFileSync('static/edit_lease.js', 'utf8');
const flush = () => new Promise(setImmediate);

function setup({branding = false, beaconAccepted = true} = {}) {
  const listeners = {};
  const events = {};
  const requests = [];
  const beacons = [];
  const destinations = [];
  const here = new URL(branding ? 'https://example.test/organization' : 'https://example.test/animals/1/edit');
  here.assign = url => destinations.push(url);
  const form = {
    elements: {edit_lease_token: {value: ''}, csrfmiddlewaretoken: {value: 'csrf'}},
    dataset: {editLeaseUrl: '/edit-lease/animal/1', editLeaseRevision: 'revision'},
    hasAttribute: name => branding && name === 'data-branding-form',
    querySelectorAll: () => [],
    addEventListener: (type, handler) => { events[type] = handler; },
  };
  const notice = {querySelector: () => ({addEventListener() {}})};
  const document = {
    querySelector: selector => selector.startsWith('form') ? form : selector.startsWith('base') ? null : notice,
    addEventListener: (type, handler) => { listeners[type] = handler; },
  };
  const window = {location: here, addEventListener: (type, handler) => { events[type] = handler; }};
  vm.runInNewContext(script, {
    window, document, URL, URLSearchParams, AbortSignal,
    performance: {now: () => 0}, crypto: {randomUUID: () => 'lease-token'},
    navigator: {sendBeacon: (url, body) => { beacons.push(body.get('action')); return beaconAccepted; }},
    fetch: (_url, {body, keepalive}) => new Promise(resolve => requests.push({
      action: body.get('action'), token: body.get('token'), keepalive,
      finish: () => resolve({ok: true, json: async () => ({lease_seconds: 120})}),
    })),
    setInterval() {}, clearInterval() {}, setTimeout, clearTimeout, queueMicrotask,
  });
  const click = (href, options = {}) => {
    const element = {
      href: new URL(href, here).href, target: options.target,
      hasAttribute: name => name === 'download' && options.download,
      getAttribute: () => href,
    };
    const event = {target: {closest: () => element}, preventDefault() { this.defaultPrevented = true; }, ...options};
    listeners.click(event);
    return event;
  };
  return {requests, beacons, destinations, events, click};
}

(async () => {
  for (const branding of [false, true]) {
    const editor = setup({branding});
    editor.requests[0].finish(); await flush();
    for (const [href, options] of [
      ['#details', {}], ['/uploads/original', {download: true}],
      ['/users', {ctrlKey: true}], ['/users', {target: '_blank'}],
      ['https://other.test/', {}], ['/users', {defaultPrevented: true}],
    ]) {
      assert.equal(Boolean(editor.click(href, options).defaultPrevented), Boolean(options.defaultPrevented));
    }
    assert.equal(editor.requests.length, 1);
    assert.equal(editor.click('/users').defaultPrevented, true);
    assert.deepEqual(editor.destinations, []);
    assert.equal(editor.requests[1].action, 'release');
    assert.equal(editor.requests[1].token, 'lease-token');
    editor.requests[1].finish(); await flush();
    assert.deepEqual(editor.destinations, ['https://example.test/users']);
  }
  const pending = setup();
  pending.click('/hours');
  assert.equal(pending.requests.length, 1);
  pending.requests[0].finish(); await flush();
  assert.deepEqual(pending.requests.map(request => request.action), ['acquire', 'release']);
  pending.requests.slice(1).forEach(request => request.finish()); await flush();
  assert.deepEqual(pending.destinations, ['https://example.test/hours']);

  const unload = setup({beaconAccepted: false});
  unload.requests[0].finish(); await flush();
  unload.events.pagehide();
  assert.deepEqual(unload.beacons, ['release']);
  assert.equal(unload.requests[1].keepalive, true);
  assert.equal(unload.requests[1].action, 'release');

  const save = setup();
  save.requests[0].finish(); await flush();
  save.events.submit({defaultPrevented: false}); await flush();
  save.events.pagehide();
  assert.deepEqual(save.beacons, [], 'Native validation can carry the active token forward');
  console.log('Edit lease navigation passed: sidebar exits, pending claims, downloads, new tabs, unload fallback and native saves.');
})().catch(error => { console.error(error); process.exitCode = 1; });