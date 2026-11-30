// Run with: node tests/test_common_controls.js. Uses only Node built-ins.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/app.js', 'utf8');
const common = source.slice(source.indexOf('// Delegate to the live document'), source.indexOf('const userEditor'));
class Element {
  constructor(type = '') { this.type = type; this.dataset = {}; this.handlers = {}; this.children = []; this.attributes = {}; }
  addEventListener(name, fn) { this.handlers[name] = fn; }
  setAttribute(name, value) { this.attributes[name] = value; }
  append(...items) { this.children.push(...items); }
  before(wrapper) { this.wrapper = wrapper; }
  closest() { return this.group; }
  querySelectorAll() { return this.inputs || []; }
}
const input = new Element('password'); input.labels = [{textContent: 'New password:'}];
const summary = {focus() { this.focused = true; }};
const menu = {open: true, contains: (node) => node === summary};
const handlers = {};
const document = {createElement: () => new Element(), addEventListener: (name, fn) => { handlers[name] = fn; }};
const context = vm.createContext({document,
  $: () => summary,
  $$: (selector, root) => root ? root.querySelectorAll() : selector.startsWith('.user-menu') ? [menu].filter(m => m.open) : input.type === 'password' ? [input] : [],
});
vm.runInContext(common, context);
handlers.pointerdown({target: summary}); assert.equal(menu.open, true);
handlers.pointerdown({target: {}}); assert.equal(menu.open, false);
menu.open = true; handlers.keydown({key: 'Escape'}); assert.equal(menu.open, false); assert.equal(summary.focused, true);
const button = input.wrapper.children[1];
button.handlers.click(); assert.equal(input.type, 'text'); assert.equal(button.attributes['aria-pressed'], 'true');
button.handlers.click(); assert.equal(input.type, 'password'); assert.equal(button.attributes['aria-label'], 'Show New password');
vm.runInContext('initializePasswordControls()', context); assert.equal(input.wrapper.children.length, 2);
const group = new Element();
const known = new Element('checkbox'), unknown = new Element('checkbox');
known.group = unknown.group = group; known.value = 'Friendly'; unknown.value = 'Unknown'; group.inputs = [known, unknown];
known.checked = unknown.checked = true;
handlers.change({target: known}); assert.equal(unknown.checked, false);
unknown.checked = true; handlers.change({target: unknown}); assert.equal(known.checked, false);
console.log('Common controls passed: outside dismissal, Escape, password visibility, idempotency and exclusive Unknown.');

// Exercise the real conditional-field synchronizer after changing selectors.
const conditionalSource = source.slice(source.indexOf('  const animalValue ='), source.indexOf("  $$('[data-chip-input]', photoEditor)"));
const controls = {}, rows = {}, sections = {};
const values = {held_at: 'Kennel', spay_status: 'Unknown', species: 'Dog', intake_type: 'Transfer', has_microchip: ''};
for (const name of Object.keys(values)) { controls[name] = new Element(); controls[name].value = values[name]; }
controls.has_microchip.type = 'checkbox'; controls.has_microchip.checked = false;
for (const name of ['intake_location', 'previous_owner', 'kennel_location', 'kennel_id', 'foster_phone', 'foster_email', 'foster_caregiver', 'microchip', 'litter_size', 'litter_dob', 'litter_weaning_date', 'leash_skills']) {
  const control = controls[name] ||= new Element();
  rows[name] = {hidden: false, label: {textContent: name}, classList: {toggle() {}}, inputs: [control]};
}
for (const name of ['kennel', 'foster', 'litter']) sections[name] = {hidden: true};
const conditionalContext = vm.createContext({photoEditor: {},
  $: (selector, root) => {
    if (selector === 'label') return root.label;
    const match = selector.match(/^\[(name|data-animal-field|data-animal-section)="([^"]+)"\]$/);
    if (!match) return null;
    return (match[1] === 'name' ? controls : match[1] === 'data-animal-field' ? rows : sections)[match[2]];
  },
  $$: (selector, row) => row.inputs,
});
vm.runInContext(conditionalSource, conditionalContext);
assert.equal(sections.kennel.hidden, false); assert.equal(sections.foster.hidden, true);
assert.equal(controls.kennel_id.required, true); assert.equal(controls.foster_email.disabled, true);
controls.held_at.value = 'Foster Home'; controls.held_at.handlers.change();
assert.equal(sections.kennel.hidden, true); assert.equal(sections.foster.hidden, false);
assert.equal(controls.kennel_id.disabled, true); assert.equal(controls.foster_email.required, true);
assert.equal(controls.foster_caregiver.required, false);
controls.spay_status.value = 'Nursing'; controls.spay_status.handlers.change();
assert.equal(sections.litter.hidden, false); assert.equal(controls.litter_size.required, true);
assert.equal(controls.litter_dob.required, false); assert.equal(controls.litter_weaning_date.required, false);
assert.equal(controls.litter_weaning_date.disabled, false);
controls.spay_status.value = 'Unknown'; controls.spay_status.handlers.change();
assert.equal(sections.litter.hidden, true); assert.equal(controls.litter_weaning_date.disabled, true);
console.log('Conditional sections passed: grouped visibility, placement switching, optional dates and inactive fields.');
