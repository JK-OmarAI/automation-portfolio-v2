'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const flow = require('./workflow.json');
const byName = name => flow.nodes.find(n=>n.name === name);

test('disabled by default with a complete graph', () => {
  assert.equal(flow.active, false);
  for (const [name, node] of Object.entries(flow.connections)) {
    assert.ok(byName(name));
    for (const pin of node.main.flat()) assert.ok(byName(pin.node));
  }
});

function validate(payload) {
  const fn = new Function('$input','require',byName('Validate Payload & Honeypot').parameters.jsCode);
  return fn({first:()=>({json:{body:payload}})},require)[0].json;
}
test('full message identity and UTF-8 cross-runtime vector', () => {
  const fields={full_name:'ريم',email:'ops@example.test',message:'a'.repeat(60)};
  const first=validate({fields});
  assert.equal(first.payload_hash,'2ad504ea86dbd5b78a4e26f93439e5f35aebf8108610562d24a207f53bf70e55');
  assert.notEqual(first.payload_hash,validate({fields:{...fields,message:fields.message+'!'}}).payload_hash);
});
test('unknown CRM result never qualifies as a receipt', () => {
  const expr = byName('Was CRM Successful?').parameters.conditions.boolean[0].value1;
  const ok = new Function('$json','$','return (' + expr.slice(3,-2) + ')');
  const lookup = ()=>({first:()=>({json:{tracking_id:'demo'}})});
  assert.equal(ok({},lookup),false);
  assert.equal(ok({status:'success',received_lead:'wrong'},lookup),false);
  assert.equal(ok({status:'success',received_lead:'demo'},lookup),true);
});
test('an expired or unavailable lease cannot produce a positive acknowledgement', ()=>{
  const expr = byName('Respond 200 - Intake Success').parameters.options.responseCode;
  const result = new Function('$json','return (' + expr.slice(3,-2) + ')');
  assert.equal(result({error:'expired'}),503);
  assert.equal(result({status:'COMPLETED'}),200);
});

test('error bodies are structured values and never echo the request key or raw service error', () => {
  for (const code of [400, 409, 502]) {
    const node = flow.nodes.find(n => n.name.startsWith('Respond ' + code));
    const expr = node.parameters.responseBody;
    assert.ok(expr.startsWith('={{'));
    const fn = new Function('$json', '$', 'return (' + expr.slice(3, -2) + ')');
    const invalid = {submission_id:'a"b', validation_errors:['Invalid name'], message:'private text',
                     lead_data:{idempotency_key:'private key'}};
    const result = fn(invalid, () => ({first:()=>({json:{tracking_id:'demo'}})}));
    assert.equal(result.status_code, code);
    assert.doesNotMatch(JSON.stringify(result), /private|unlocked/);
  }
});

test('only an existing receipt gets a successful duplicate response', () => {
  const expr = byName('Respond 200 - Duplicate Acknowledged').parameters.options.responseCode;
  const code = new Function('$json', 'return (' + expr.slice(3,-2) + ')');
  assert.equal(code({action:'IN_PROGRESS'}), 202);
  assert.equal(code({action:'RETURN_EXISTING'}), 200);
  assert.equal(code({}), 503);
});
