// Run with: node tests/test_search_view.js.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

async function testCanceledLayoutSwitch() {
  const attributes = new Map();
  const message = {hidden: true};
  const location = {href: 'https://example.test/animals?view=cards'};
  const results = {
    dataset: {view: 'cards'},
    addEventListener(name, handler) { this[name] = handler; },
    setAttribute(name, value) { attributes.set(name, value); },
    removeAttribute(name) { attributes.delete(name); },
  };
  const requests = [];
  vm.runInNewContext(fs.readFileSync('static/search_view.js', 'utf8'), {
    AbortController, URL, location,
    document: {querySelector: selector => ({
      '[data-search-results]': results,
      '[data-search-view-input]': {value: 'cards'},
      '[data-search-view-message]': message,
    })[selector]},
    window: {addEventListener() {}},
    fetch: (url, {signal}) => new Promise((resolve, reject) => {
      requests.push({url, signal});
      signal.addEventListener('abort', () => reject(new Error('Aborted')));
    }),
  });
  function click(view) {
    const link = {dataset: {searchView: view}, href: `https://example.test/animals?view=${view}`};
    results.click({target: {closest: () => link}, button: 0, preventDefault() {}});
  }
  click('rows');
  assert.equal(attributes.get('aria-busy'), 'true');
  click('cards');
  assert.equal(requests[0].signal.aborted, true);
  assert.equal(attributes.has('aria-busy'), false);
  click('rows');
  await Promise.resolve();
  assert.equal(attributes.get('aria-busy'), 'true', 'a canceled request must not clear a newer request');
  click('cards');
  await Promise.resolve();
  assert.equal(attributes.has('aria-busy'), false);
  assert.equal(message.hidden, true);
  assert.equal(results.dataset.view, 'cards');
}

async function testShorterReviewPageClampsScroll() {
  const scroller = {scrollHeight: 2400, clientHeight: 600};
  const listeners = {};
  const results = {
    dataset: {},
    addEventListener(name, handler) { listeners[name] = handler; },
    setAttribute() {}, removeAttribute() {}, dispatchEvent() {},
    contains() { return false; },
    replaceChildren() { scroller.scrollHeight = 950; },
  };
  const scrolls = [];
  const url = 'https://example.test/submissions';
  vm.runInNewContext(fs.readFileSync('static/search_view.js', 'utf8'), {
    AbortController, URL, CustomEvent, location: {href: url},
    history: {pushState() {}},
    document: {scrollingElement: scroller, querySelector: selector => ({
      '[data-search-results]': results,
      '[data-search-view-message]': {hidden: true},
    })[selector]},
    window: {scrollY: 1600, addEventListener() {}, scrollTo: position => scrolls.push(position.top)},
    fetch: async () => ({ok: true, text: async () => ''}),
    DOMParser: class {parseFromString() {return {querySelector: () => ({childNodes: []})};}},
  });
  listeners.click({button: 0, preventDefault() {}, target: {
    closest: () => ({dataset: {reviewTab: ''}, href: `${url}?kind=photos`}),
  }});
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(scrolls, [350]);
}

testCanceledLayoutSwitch().then(testShorterReviewPageClampsScroll).then(() => {
  console.log('Layout cancellation and scroll clamping passed.');
}).catch(error => {
  console.error(error);
  process.exitCode = 1;
});