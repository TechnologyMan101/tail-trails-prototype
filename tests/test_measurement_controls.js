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
const unitToggle=new Element('imperial');
function group(kind,metric,first,second){
  const root=new Element();root.dataset.measurement=kind;
  const fields={metric:new Element(metric),source:new Element('metric'),help:new Element(),equivalent:new Element(),clear:new Element(),metricPanel:new Element(),imperialPanel:new Element()};
  fields.metric.dataset.nonnegativeDecimal=kind==='weight'?'3':'1';
  root.nodes[`[name="${kind}"]`]=fields.metric;root.nodes[`[name="${kind}_source"]`]=fields.source;
  root.nodes['[data-measurement-help]']=fields.help;root.nodes['[data-measurement-equivalent]']=fields.equivalent;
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
 $$:(selector)=>selector==='[data-nonnegative-decimal]'?allInputs:selector==='[data-age-control]'?[ageGroup]:selector==='[data-measurement]'?[weight.root,height.root]:selector==='[data-measurements-unit]'?[unitToggle]:[],
});
vm.runInContext(app.slice(app.indexOf('const initializeUnsignedNumbers'),app.indexOf('const initializePhotoEditor')),context);
vm.runInContext(app.slice(app.indexOf('// Live age and measurement controls.'),app.indexOf('const photoReviewSync')),context);
const fire=(el,type)=>el.dispatchEvent(new Event(type));
function units(value){unitToggle.value=value;fire(unitToggle,'change');}
function edit(el,value){el.value=value;fire(el,'input');}
assert.equal(weight.metric.disabled,false);assert.equal(unitToggle.disabled,false);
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
edit(weight.ounces,'16');unitToggle.value='metric';fire(unitToggle,'change');
assert.match(weight.ounces.error,/0 to 15.9/);assert.equal(unitToggle.value,'imperial');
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

// Validation responses can replace the form; fresh controls must initialize again.
const freshWeight=group('weight','1.000','2','3.3'),freshHeight=group('height','25.4','10.0'),freshToggle=new Element('metric');
context.$$=s=>s==='[data-nonnegative-decimal]'?allInputs:s==='[data-measurement]'?[freshWeight.root,freshHeight.root]:s==='[data-measurements-unit]'?[freshToggle]:[];
vm.runInContext('initializeQuantityControls()',context);
assert.equal(freshToggle.disabled,false);
freshToggle.value='imperial';fire(freshToggle,'change');assert.equal(freshWeight.pounds.value,'2');assert.equal(freshHeight.inches.value,'10.0');
vm.runInContext('initializeQuantityControls()',context);assert.equal(freshWeight.source.value,'metric');

// Profile unit changes update values and URL without a form submission/navigation.
const viewSelect=new Element('imperial'),weightValue=new Element(),heightValue=new Element();
weightValue.dataset={metric:'1.234 kg',imperial:'2 lb 11.5 oz'};heightValue.dataset={metric:'10 cm',imperial:'3.9 in'};
const navigations=[],viewDocument={cookie:''},replacements=[];
const nextLink={href:'https://example.test/animals/3?q=Milo&units=imperial'},externalLink={href:'https://other.test/?units=imperial'};
const viewWindow={location:{href:'https://example.test/animals/2?q=Milo&view=rows#basic-information',protocol:'https:',assign:()=>navigations.push('assign')},scrollY:580,history:{replaceState:(_a,_b,url)=>replacements.push(String(url))}};
vm.runInNewContext(app.slice(app.indexOf('// In-place profile measurement display.'),app.indexOf('const photoReviewSync')),{Event,URL,document:viewDocument,window:viewWindow,$$:s=>s==='[data-display-measurement-units]'?[viewSelect]:s==='[data-display-measurement]'?[weightValue,heightValue]:s==='a[href]'?[nextLink,externalLink]:[]});
viewSelect.value='metric';fire(viewSelect,'change');
assert.equal(weightValue.textContent,'1.234 kg');assert.equal(heightValue.textContent,'10 cm');assert.equal(viewWindow.scrollY,580);
assert.deepEqual(navigations,[]);assert.equal(new URL(replacements[0]).searchParams.get('q'),'Milo');assert.equal(new URL(replacements[0]).searchParams.get('units'),'metric');
assert.equal(new URL(nextLink.href).searchParams.get('units'),'metric');assert.equal(externalLink.href,'https://other.test/?units=imperial');
assert.equal(new URL(replacements[0]).hash,'#basic-information');assert.match(viewDocument.cookie,/tailtrails_units=metric/);
viewSelect.value='imperial';fire(viewSelect,'change');assert.equal(weightValue.textContent,'2 lb 11.5 oz');assert.equal(heightValue.textContent,'3.9 in');
console.log('Profile units passed: immediate value updates, no navigation, preserved scroll/search/hash and saved preference.');
