// Run with: node tests/test_branding_ui.js (Node built-ins only).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/app.js', 'utf8');
const script = source.slice(source.indexOf('const createSelectionCropper'), source.indexOf('const photoCropForm'));

class Element extends EventTarget {
  constructor() {
    super(); Object.assign(this, {style: {}, dataset: {}, nodes: {}, lists: {}, hidden: true, disabled: false, value: '', textContent: '', files: []});
  }
  querySelector(selector) { return this.nodes[selector] || null; }
  querySelectorAll(selector) { return this.lists[selector] || []; }
  append(...children) { (this.children ||= []).push(...children); }
  replaceChildren(...children) { this.children = children; }
  focus() { this.focused = true; }
  scrollIntoView(options) { this.scrolledIntoView = options; }
}
const event = (name, values = {}) => Object.assign(new Event(name, {cancelable: true}), values);
const settle = () => new Promise(setImmediate);

function setup({cached = true, hasImage = true} = {}) {
  const form = new Element();
  form.dataset.previewUrlTemplate = '/branding-preview/ASSET_KIND';
  form.dataset.cancelUrl = '/animals';
  const names = ['branding-cancel', 'branding-session', 'branding-session-status', 'branding-countdown', 'branding-discard', 'branding-errors', 'branding-save-status', 'branding-save-message'];
  const nodes = Object.fromEntries(names.map((name) => [name, new Element()]));
  for (const [name, node] of Object.entries(nodes)) form.nodes[`[data-${name}]`] = node;
  const csrf = new Element(); csrf.value = 'csrf';
  form.nodes['[name="csrfmiddlewaretoken"]'] = csrf;
  const cropper = new Element(); cropper.dataset = {kind: 'logo', ratio: '1'};
  const stage = new Element(); stage.parentElement = {clientWidth: 600};
  const overlay = new Element(); stage.nodes['[data-crop-loading]'] = overlay;
  const image = new Element();
  Object.assign(image, {src: hasImage ? '/branding-preview/logo' : '', complete: cached, naturalWidth: cached && hasImage ? 1000 : 0, naturalHeight: cached && hasImage ? 500 : 0});
  const selection = new Element(), cropInput = new Element(), fileInput = new Element(), pendingInput = new Element();
  csrf.name = "csrfmiddlewaretoken"; fileInput.name = "logo_upload"; cropInput.name = "logo_crop"; pendingInput.name = "logo_pending_token";
  for (const control of [fileInput, cropInput, pendingInput]) form.nodes[`[name="${control.name}"]`] = control;
  for (const [selector, node] of Object.entries({
    '[data-crop-stage]': stage, '[data-crop-image]': image, '[data-crop-selection]': selection,
    '[data-crop-placeholder]': new Element(), '[data-crop-status]': new Element(),
    '[name="logo_upload"]': fileInput, '[name="logo_crop"]': cropInput, '[name="logo_pending_token"]': pendingInput,
  })) cropper.nodes[selector] = node;
  form.lists['[data-branding-cropper]'] = [cropper];
  form.lists['input,select,textarea,button'] = [csrf, fileInput, cropInput, pendingInput, nodes['branding-discard']];
  form.lists['input[type=file]'] = [fileInput];
  const requests = [], fetches = [], captures = [], navigations = [];
  const window = new EventTarget();
  Object.assign(window, {innerHeight: 900, location: {href: '/organization', assign: (url) => navigations.push(url), reload: () => navigations.push('reload')}});
  window.TailUploads={uploadFiles:async(files,options)=>{options.onProgress?.({confirmed:1,total:1});return {token:"staged-logo"};}};
  class FormData {
    constructor(target) { this.values = new Map(); if (target) { captures.push(target.querySelectorAll('input,select,textarea,button').map((control) => control.disabled)); for (const control of target.querySelectorAll('input,select,textarea,button')) if (control.name && !control.disabled) this.values.set(control.name, control.files?.[0] || control.value); } }
    append(name, value) { this.values.set(name, value); }
    set(name, value) { this.values.set(name, value); }
    delete(name) { this.values.delete(name); }
    get(name) { return this.values.get(name); }
    has(name) { return this.values.has(name); }
  }
  class XMLHttpRequest {
    constructor() { this.upload = new EventTarget(); this.headers = {}; requests.push(this); }
    open(method, url) { Object.assign(this, {method, url}); }
    setRequestHeader(name, value) { this.headers[name] = value; }
    send(data) { this.data = data; }
    abort() { this.aborted = true; this.onabort?.(); }
    complete(status, result) { this.status = status; this.responseText = JSON.stringify(result); this.onload(); }
  }
  const document = {createElement: () => new Element(), open: () => { throw new Error('Must navigate, never rewrite the document'); }};
  vm.runInNewContext(script, {
    $: (selector, root) => root ? root.querySelector(selector) : selector === '[data-branding-form]' ? form : null,
    $$: (selector, root) => root ? root.querySelectorAll(selector) : [],
    window, location: window.location, document, Event, FormData, XMLHttpRequest, AbortController,
    performance: {now: () => 0}, setTimeout() {},
    fetch: async (...args) => { fetches.push(args); return {ok: true, json: async () => ({remaining_seconds: 1800, redirect_url: '/organization?draft=sample'})}; },
    URL: {createObjectURL: () => 'blob:preview', revokeObjectURL() {}},
  });
  return {form, nodes, stage, image, overlay, selection, cropInput, fileInput, pendingInput, window, requests, fetches, captures, navigations};
}

(async () => {
  const initial = setup();
  assert.equal(initial.selection.hidden, false);
  assert.equal(parseFloat(initial.selection.style.width), parseFloat(initial.selection.style.height));
  initial.window.dispatchEvent(event('resize'));
  assert.equal(initial.fetches.length, 0, 'Initial layout and resize must not start the timer');
  assert.equal(initial.nodes['branding-session'].hidden, true);
  initial.selection.dispatchEvent(event('keydown', {key: 'ArrowRight'}));
  const editedCrop = initial.cropInput.value;
  initial.stage.parentElement.clientWidth = 0;
  initial.window.dispatchEvent(event('resize'));
  assert.equal(initial.cropInput.value, editedCrop, 'Hiding a crop must preserve its saved coordinates');
  initial.stage.parentElement.clientWidth = 600;
  initial.window.dispatchEvent(event('resize'));
  assert.equal(initial.cropInput.value, editedCrop, 'Showing the crop again must preserve its saved coordinates');
  await settle();
  assert.equal(initial.fetches.length, 1);
  assert.equal(initial.nodes['branding-countdown'].textContent, '30:00');
  assert.equal(initial.nodes['branding-session'].hidden, false);

  const loading = setup({cached: false});
  assert.equal(loading.selection.hidden, true);
  assert.equal(loading.overlay.hidden, false);
  Object.assign(loading.image, {naturalWidth: 1000, naturalHeight: 500});
  loading.image.dispatchEvent(event('load'));
  assert.equal(loading.selection.hidden, false);
  assert.equal(loading.overlay.hidden, true);
  assert.equal(loading.fetches.length, 0);
  assert.equal(setup({hasImage: false}).selection.hidden, true);
  assert.equal(setup({hasImage: false}).overlay.hidden, true);
  const missing = setup({cached: false});
  missing.image.dispatchEvent(event('error'));
  assert.equal(missing.overlay.hidden, true);

  const preview = setup(); preview.fileInput.files = [{name: 'new-logo.png'}];
  preview.fileInput.dispatchEvent(event('change'));
  assert.equal(preview.overlay.hidden, false);
  await settle();
  assert.equal(preview.requests.length, 1);
  preview.form.dispatchEvent(event('submit'));
  assert.equal(preview.requests.length, 1, 'Do not save while preview upload is running');
  preview.requests[0].upload.dispatchEvent(event('progress', {lengthComputable: true, loaded: 50, total: 100}));
  assert.equal(preview.requests[0].data.get('upload_token'), 'staged-logo');
  assert.equal(preview.requests[0].data.has('image'), false);
  preview.requests[0].complete(200, {pending_token: 'token-logo', preview_url: '/preview/logo?pending=token-logo'});
  await settle();
  preview.form.dispatchEvent(event('submit'));
  assert.equal(preview.requests.length, 1, 'Wait for preview image decoding and crop layout too');
  preview.image.onload();
  await settle();
  assert.equal(preview.overlay.hidden, true);
  preview.form.dispatchEvent(event('submit'));
  assert.equal(preview.requests.length, 2);
  assert.equal(preview.requests[1].data.has('logo_upload'), false, 'Save must not upload the image a second time');
  assert.equal(preview.requests[1].data.get('logo_pending_token'), 'token-logo');
  preview.requests[1].complete(200, {redirect_url: '/organization'});
  assert.deepEqual(preview.navigations, ['/organization']);

  const save = setup(); save.fileInput.files = [{name: 'logo.png'}]; save.pendingInput.value = 'staged-logo';
  save.form.dispatchEvent(event('submit'));
  assert.equal(save.nodes['branding-save-status'].scrolledIntoView.block, 'nearest');
  assert.deepEqual(save.captures[0], [false, false, false, false, false], 'Capture files before disabling fields');
  assert.equal(save.fileInput.disabled, true);
  save.form.dispatchEvent(event('submit'));
  assert.equal(save.requests.length, 1, 'Prevent duplicate saves');
  assert.equal(save.requests[0].data.has('logo_upload'), false);
  assert.equal(save.nodes['branding-save-status'].dataset.savePending, '');
  assert.match(save.nodes['branding-save-message'].textContent, /Applying image crops/);
  save.requests[0].complete(200, {redirect_url: '/organization'});
  assert.deepEqual(save.navigations, ['/organization']);

  const retry = setup(); retry.fileInput.files = [{name: 'keep.png'}]; retry.pendingInput.value = 'retained-logo';
  const crop = retry.cropInput.value;
  retry.form.dispatchEvent(event('submit'));
  retry.requests[0].complete(400, {errors: {name: [{message: 'Required.'}]}, field_labels: {name: 'Organization name'}});
  assert.equal(retry.nodes['branding-errors'].hidden, false);
  assert.equal(retry.nodes['branding-save-status'].dataset.savePending, undefined);
  assert.equal(retry.fileInput.disabled, false);
  assert.equal(retry.fileInput.files[0].name, 'keep.png');
  assert.equal(retry.cropInput.value, crop);
  retry.form.dispatchEvent(event('submit'));
  retry.requests[1].onerror();
  assert.equal(retry.nodes['branding-save-status'].dataset.savePending, undefined);
  assert.equal(retry.fileInput.disabled, false);
  retry.form.dispatchEvent(event('submit'));
  retry.requests[2].complete(200, {redirect_url: '/organization'});
  assert.deepEqual(retry.navigations, ['/organization']);
  const changed = setup();
  changed.fileInput.files = [{name: 'first.png'}]; changed.fileInput.dispatchEvent(event('change')); await settle();
  changed.fileInput.files = [{name: 'second.png'}]; changed.fileInput.dispatchEvent(event('change')); await settle();
  assert.equal(changed.requests[0].aborted, true);
  changed.requests[1].complete(200, {pending_token: 'second', preview_url: '/preview/second'}); await settle();
  // Change again while the preceding preview is decoding.
  changed.fileInput.files = [{name: 'third.png'}]; changed.fileInput.dispatchEvent(event('change')); await settle();
  changed.requests[2].complete(200, {pending_token: 'third', preview_url: '/preview/third'}); await settle();
  assert.equal(changed.overlay.hidden, false, 'Superseded work must not hide the current spinner');
  changed.image.onload(); await settle();
  assert.equal(changed.overlay.hidden, true);
  assert.equal(changed.pendingInput.value, 'third');
  changed.form.dispatchEvent(event('submit'));
  assert.equal(changed.requests.length, 4, 'Superseded preview decoding must not leave save blocked');
  assert.equal(changed.requests[3].data.get('logo_pending_token'), 'third');
  assert.equal(changed.requests[3].data.has('logo_upload'), false);

  const unstaged = setup(); unstaged.fileInput.files = [{name: 'not-uploaded.png'}];
  unstaged.form.dispatchEvent(event('submit'));
  assert.equal(unstaged.requests.length, 0, 'Never accidentally send an unstaged image in the save request');

  const discardImages = setup();
  for (const [name, value] of Object.entries({name:'Keep this name', primary_color:'#123456', secondary_color:'#654321'})) {
    const field = new Element(); field.value = value; discardImages.form.nodes[`[name="${name}"]`] = field;
  }
  discardImages.nodes['branding-discard'].dispatchEvent(event('click'));
  await settle();
  const discardedData = discardImages.fetches[0][1].body;
  assert.equal(discardedData.get('preserve_fields'), '1');
  assert.equal(discardedData.get('name'), 'Keep this name');
  assert.equal(discardedData.get('primary_color'), '#123456');
  assert.equal(discardedData.get('secondary_color'), '#654321');
  assert.deepEqual(discardImages.navigations, ['/organization?draft=sample']);

  const canceled = setup();
  canceled.nodes['branding-cancel'].dispatchEvent(event('click'));
  await settle();
  assert.deepEqual(canceled.navigations, ['/animals']);
  assert.equal(canceled.fetches.length, 1);
  assert.equal(canceled.fetches[0][1].body.has('preserve_fields'), false, 'General cancel discards all unsaved fields');
  console.log('Branding UI checks passed: crop readiness, silent layout, timer, save navigation, progress and retry.');
})().catch((error) => { console.error(error); process.exitCode = 1; });
