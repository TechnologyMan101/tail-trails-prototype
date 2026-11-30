// Run with: node tests/test_measurement_controls.js. Node built-ins only.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const app=fs.readFileSync('static/app.js','utf8');
class Element extends EventTarget {
  constructor(value=''){super();this.value=value;this.dataset={};this.attributes={};this.nodes={};this.hidden=false;this.disabled=true;}
  setAttribute(k,v){this.attributes[k]=v;}
  setCustomValidity(value){this.error=value;}
  reportValidity(){this.reported=true;}
}
const ageGroup=new Element(),age=new Element('2.5'),ageUnit=new Element('Months'),ageHelp=new Element();age.dataset.nonnegativeDecimal='1';
ageGroup.nodes={'[name="age"]':age,'[name="age_unit"]':ageUnit,'[data-age-help]':ageHelp};
const allInputs=[age];
function group(kind,metric,first,second){
  const root=new Element();root.dataset.measurement=kind;
  const fields={metric:new Element(metric),source:new Element('metric'),unit:new Element('imperial'),help:new Element(),equivalent:new Element(),clear:new Element(),metricPanel:new Element(),imperialPanel:new Element()};
  fields.metric.dataset.nonnegativeDecimal=kind==='weight'?'3':'1';
  root.nodes[`[name="${kind}"]`]=fields.metric;root.nodes[`[name="${kind}_source"]`]=fields.source;
  root.nodes['[data-measurement-unit]']=fields.unit;root.nodes['[data-measurement-help]']=fields.help;root.nodes['[data-measurement-equivalent]']=fields.equivalent;
  root.nodes['[data-measurement-clear]']=fields.clear;root.nodes['[data-metric-inputs]']=fields.metricPanel;root.nodes['[data-imperial-inputs]']=fields.imperialPanel;
  if(kind==='weight'){
    fields.pounds=new Element(first);fields.ounces=new Element(second);fields.pounds.dataset.nonnegativeDecimal='0';fields.ounces.dataset.nonnegativeDecimal='1';
    root.nodes['[name="weight_lb"]']=fields.pounds;root.nodes['[name="weight_oz"]']=fields.ounces;
    allInputs.push(fields.pounds,fields.ounces);
  }else{fields.inches=new Element(first);fields.inches.dataset.nonnegativeDecimal='1';root.nodes['[name="height_in"]']=fields.inches;allInputs.push(fields.inches);}
  allInputs.push(fields.metric);return {root,...fields};
}
const weight=group('weight','0.333','0','11.7'),height=group('height','11.1','4.4');
const document={cookie:''};
const context=vm.createContext({document,Event,window:{location:{protocol:'https:'}},
 $:(selector,root)=>root.nodes[selector],
 $$:(selector)=>selector==='[data-nonnegative-decimal]'?allInputs:selector==='[data-age-control]'?[ageGroup]:selector==='[data-measurement]'?[weight.root,height.root]:[],
});
vm.runInContext(app.slice(app.indexOf('const initializeUnsignedNumbers'),app.indexOf('const initializePhotoEditor')),context);
vm.runInContext(app.slice(app.indexOf('// Live age and measurement controls.')),context);
const fire=(el,type)=>el.dispatchEvent(new Event(type));
function units(value){weight.unit.value=value;fire(weight.unit,'change');}
function edit(el,value){el.value=value;fire(el,'input');}
assert.equal(weight.metric.disabled,false);assert.equal(weight.unit.disabled,false);
for(let i=0;i<50;i++){units('metric');units('imperial');}
assert.equal(weight.metric.value,'0.333');assert.equal(weight.source.value,'metric');assert.equal(height.metric.value,'11.1');
assert.equal(weight.pounds.value,'0');assert.equal(weight.ounces.value,'11.7');
assert.match(document.cookie,/tailtrails_units=imperial/);assert.match(document.cookie,/Secure/);
weight.pounds.value='1';fire(weight.pounds,'change');edit(weight.ounces,'0.1');units('metric');
assert.equal(weight.metric.value,'0.456');assert.equal(weight.source.value,'imperial');
for(let i=0;i<50;i++){units('imperial');units('metric');}
assert.equal(weight.pounds.value,'1');assert.equal(weight.ounces.value,'0.1');assert.equal(weight.source.value,'imperial');
units('imperial');edit(height.inches,'2.5');units('metric');
assert.equal(height.metric.value,'6.4','Browser rounding must match server decimal half-up rounding');
assert.equal(height.source.value,'imperial');units('imperial');assert.equal(height.inches.value,'2.5');
edit(weight.ounces,'16');height.unit.value='metric';fire(height.unit,'change');
assert.match(weight.ounces.error,/0 to 15.9/);assert.equal(height.unit.value,'imperial');
assert.equal(height.imperialPanel.hidden,false);edit(weight.ounces,'0.0');
fire(weight.clear,'click');assert.equal(weight.metric.value,'');assert.equal(weight.pounds.value,'');assert.equal(weight.ounces.value,'');
assert.equal(weight.equivalent.textContent,'');
ageUnit.value='Weeks';fire(ageUnit,'change');assert.equal(age.value,'');assert.match(ageHelp.textContent,/enter the age again/);
assert.equal(age.dataset.nonnegativeDecimal,'0');assert.equal(age.attributes.inputmode,'numeric');
edit(age,'3.5');assert.equal(age.value,'');edit(age,'3');assert.equal(age.value,'3');
let blocked=false;const event=new Event('beforeinput');event.data='.';event.preventDefault=()=>blocked=true;age.dispatchEvent(event);assert.equal(blocked,true);
ageUnit.value='Months';fire(ageUnit,'change');edit(age,'3.5');assert.equal(age.value,'3.5');
// Exact decimal conversion helpers preserve half cases and ounce carry.
assert.equal(vm.runInContext("measurementMath.fixed(measurementMath.fraction('6.35'),1)",context),'6.4');
assert.deepEqual(Array.from(vm.runInContext("measurementMath.weightParts(measurementMath.fraction('0.4535'))",context)),['1','0.0']);
console.log('Measurement controls passed: precise conversions, repeated unit toggles without drift, source tracking, ounce bounds, blank values and dynamic whole weeks.');
