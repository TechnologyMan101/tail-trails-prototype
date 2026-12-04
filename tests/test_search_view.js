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

testCanceledLayoutSwitch().then(() => {
  console.log('Search layout cancellation clears the busy state without affecting a newer switch.');
}).catch(error => {
  console.error(error);
  process.exitCode = 1;
});