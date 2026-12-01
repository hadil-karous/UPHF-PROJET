/* Offline script/interaction smoke check; not a rendered browser screenshot. */
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const filename = process.argv[2] || 'datasets/exfmd_cp_v1/reports/explorer.html';
const content = fs.readFileSync(filename, 'utf8');
const scripts = [...content.matchAll(/<script>([\s\S]*?)<\/script>/g)];
assert.equal(scripts.length, 1, 'Explorer must be self-contained');

class Element {
  constructor(name) { this.name = name; this.children = []; this.attributes = {}; this.value = '0'; }
  setAttribute(key, value) { this.attributes[key] = String(value); }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  get lastChild() { return this.children.at(-1); }
}
const elements = Object.fromEntries(['frame', 'graph', 'timeline', 'detail', 'label', 'summary', 'prev', 'next']
  .map(id => ['#' + id, new Element(id)]));
const context = vm.createContext({ document: {
  querySelector: selector => {
    assert.ok(elements[selector], `Unexpected selector ${selector}`);
    return elements[selector];
  },
  createElementNS: (namespace, name) => new Element(name)
}});
vm.runInContext(scripts[0][1], context, { timeout: 5000 });
const graphCount = vm.runInContext('graphs.length', context);
assert.ok(graphCount > 1, 'Pilot must have successive recorded graphs');
assert.ok(elements['#label'].textContent.startsWith('1/'));
elements['#next'].onclick();
assert.ok(elements['#label'].textContent.startsWith('2/'));
const detail = JSON.parse(elements['#detail'].textContent);
assert.equal(detail.observation_ids.length, detail.edge_attr.length);
assert.ok(detail.observation_ids.length > 0);
assert.equal(elements['#graph'].children.filter(e => e.name === 'line').length, detail.observation_ids.length);
elements['#frame'].value = elements['#frame'].max;
elements['#frame'].oninput();
assert.ok(elements['#label'].textContent.startsWith(graphCount + '/'));
elements['#prev'].onclick();
assert.ok(elements['#label'].textContent.startsWith((graphCount - 1) + '/'));
assert.equal(elements['#timeline'].children.length, 2);
console.log(JSON.stringify({ passed: true, graphs: graphCount, checked: ['initial frame', 'next', 'slider', 'previous', 'edge counts', 'timeline'] }));
