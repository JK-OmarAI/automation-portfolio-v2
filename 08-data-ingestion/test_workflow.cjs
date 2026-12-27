'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const flow = require('./workflow_export.json');
const byName = name => flow.nodes.find(n=>n.name === name);

test('disabled by default with a complete graph', () => {
  assert.equal(flow.active, false);
  for (const [name, node] of Object.entries(flow.connections)) {
    assert.ok(byName(name));
    for (const pin of node.main.flat()) assert.ok(byName(pin.node));
  }
});

test('all pages are checked before releasing currency totals', () => {
  const pages = Object.values(require('./sample_api_response.json')).map(json=>({json}));
  const fn = new Function('$input', byName('Reconcile pages').parameters.jsCode);
  assert.deepEqual(fn({all:()=>pages})[0].json,{accepted:5,USD:'2993.75'});
  assert.throws(()=>fn({all:()=>[pages[0]]}));
  const duplicate = structuredClone(pages);
  duplicate[1].json.items.push(duplicate[0].json.items[0]);
  assert.equal(fn({all:()=>duplicate})[0].json.accepted,5);
  duplicate[0].json.items[0].amount='NaN';
  assert.throws(()=>fn({all:()=>duplicate}));
});
