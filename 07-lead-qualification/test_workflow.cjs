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

test('qualification preview routes the same leads as the Python engine', () => {
  const cases = require('./sample_input.json').map(row=>({json:row.payload}));
  const fn = new Function('$input', byName('Evaluate inquiries').parameters.jsCode);
  const out = fn({all:()=>cases}).map(r=>r.json);
  assert.equal(out[0].status,'QUALIFIED');
  assert.equal(out[1].status,'REJECTED_DUPLICATE');
  assert.equal(out[0].score,100);
  assert.equal(fn({all:()=>[{json:{...cases[0].json,budget:true}}]})[0].json.status,'REJECTED_INVALID');
  assert.equal(JSON.stringify(out).includes('@'),false);
});
