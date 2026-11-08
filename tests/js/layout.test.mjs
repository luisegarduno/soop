// Tests for layout.js and scripts/layout_map.mjs. Run every JS test with
// node --test 'tests/js/*.test.mjs'. They run the vendored ELK in this process, as the script does.
// layout() is browser code, so its tests stand small stubs in for the parts of a browser it uses.

import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { before, beforeEach, describe, test } from 'node:test';
import { fileURLToPath } from 'node:url';

import { hash, prepare } from '../../docs/codebase-map/graph.js';
import {
  CACHE_VERSION,
  SIZES,
  audit,
  cardHeight,
  compute,
  layout,
  placeTags,
  release,
  startElk,
} from '../../docs/codebase-map/layout.js';
import { MAP_PATH, layOut, nodeElk, serialise, staleness } from '../../scripts/layout_map.mjs';

const require = createRequire(import.meta.url);
const ELK = require('../../docs/codebase-map/vendor/elk-api.js');
const NodeWorker = require('../../docs/codebase-map/vendor/elk-worker.min.js').Worker;
const SCRIPT = fileURLToPath(new URL('../../scripts/layout_map.mjs', import.meta.url));

const overlap = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
// Whether a point lies on a box or inside it, give or take a pixel.
const touches = ([x, y], box) =>
  x >= box.x - 1 && x <= box.x + box.w + 1 && y >= box.y - 1 && y <= box.y + box.h + 1;
// The bounding box of each straight run of a route.
const segments = (points) =>
  points.slice(1).map((q, k) => {
    const p = points[k];
    const [x, y] = [Math.min(p[0], q[0]), Math.min(p[1], q[1])];
    return { x, y, w: Math.abs(p[0] - q[0]) || 0.01, h: Math.abs(p[1] - q[1]) || 0.01 };
  });

/** Every card, group and edge of the model is in the geometry, in place, and nothing overlaps. */
function checkGeometry(model, geometry, withLabels) {
  assert.equal(audit(model, geometry), 0, 'audit() found overlaps or unrouted edges');
  assert.deepEqual(
    geometry.cards.map((box) => box.id),
    model.cards.map((card) => card.id),
  );
  for (const box of geometry.cards) {
    assert.equal(box.w, SIZES.cardW, box.id);
    assert.equal(box.h, cardHeight((model.chips.get(box.id) ?? []).length), box.id);
    assert.ok([box.x, box.y].every(Number.isFinite), box.id);
  }
  assert.deepEqual(geometry.groups.map((g) => g.name).sort(), [...model.groups.keys()].sort());
  const cards = new Map(geometry.cards.map((box) => [box.id, box]));
  assert.deepEqual(
    geometry.edges.map((edge) => edge.i).sort((a, b) => a - b),
    model.edges.map((edge) => edge.i),
  );
  for (const { i, points } of geometry.edges) {
    const { from, to } = model.edges[i];
    assert.ok(points.length >= 2, `edge ${from} -> ${to} has no route`);
    assert.ok(touches(points[0], cards.get(from)), `edge ${from} -> ${to} leaves from elsewhere`);
    assert.ok(touches(points.at(-1), cards.get(to)), `edge ${from} -> ${to} ends elsewhere`);
  }
  const labelled = model.edges.filter((edge) => withLabels && edge.label).map((edge) => edge.i);
  assert.deepEqual(geometry.labels.map((box) => box.i).sort((a, b) => a - b), labelled);
}

/** placeTags() as map.js calls it, about the size map.js measures, checked for overlaps. */
function checkTags(model, geometry) {
  const pilled = new Set(geometry.labels.map((box) => box.i));
  const sizes = geometry.edges
    .filter(({ i }) => model.edges[i].kind && !pilled.has(i))
    .map(({ i }) => ({ i, w: model.edges[i].kind.length * 6 + 18, h: 16 }));
  const { boxes, hidden } = placeTags(geometry, sizes);
  assert.equal(boxes.size + hidden, sizes.length);
  assert.ok(boxes.size > 0, 'no tag was placed');
  const routes = new Map(geometry.edges.map((edge) => [edge.i, edge.points]));
  const tags = [...boxes];
  tags.forEach(([i, tag], k) => {
    for (const card of geometry.cards) assert.ok(!overlap(tag, card), `tag ${i} is on ${card.id}`);
    for (const pill of geometry.labels) assert.ok(!overlap(tag, pill), `tag ${i} is on a pill`);
    for (const [j, other] of tags.slice(k + 1)) assert.ok(!overlap(tag, other), `tags ${i}, ${j}`);
    const onLine = segments(routes.get(i)).some((run) => overlap(tag, run));
    assert.ok(onLine, `tag ${i} is off its own line`);
  });
}

describe('the shipped map', () => {
  let model;
  let file;
  let rounded;
  before(async () => {
    ({ model, file } = await layOut(readFileSync(MAP_PATH, 'utf8')));
    rounded = JSON.parse(serialise(file));
  });

  for (const mode of ['labels', 'compact']) {
    const withLabels = mode === 'labels';
    test(`compute() places every card and routes every edge cleanly (${mode})`, () => {
      checkGeometry(model, file[mode], withLabels);
    });
    test(`the geometry rounded for soop-map.layout.json is as clean (${mode})`, () => {
      checkGeometry(model, rounded[mode], withLabels);
    });
    test(`placeTags() keeps tags off cards, pills and each other (${mode})`, () => {
      checkTags(model, rounded[mode]);
    });
  }
});

test('the committed soop-map.layout.json is current (layout_map.mjs --check)', () => {
  const run = spawnSync(process.execPath, [SCRIPT, '--check'], { encoding: 'utf8', timeout: 60e3 });
  assert.equal(run.error, undefined, 'the script did not exit within 60 s');
  assert.equal(run.status, 0, run.stderr);
});

test('serialise() rounds every number to 2 decimals and writes one line', () => {
  const text = serialise({ version: '2-x', w: 7, x: 1.23456, points: [[2.5, -0.001]] });
  assert.equal(text, '{"version":"2-x","w":7,"x":1.23,"points":[[2.5,0]]}\n');
});

test('staleness() says why a committed file is out of date', () => {
  const file = { version: 'v', source: 's', labels: { width: 1 }, compact: {} };
  const fresh = serialise(file);
  assert.equal(staleness(fresh, fresh), null);
  assert.match(staleness(null, fresh), /does not exist/);
  assert.match(staleness('{', fresh), /not valid JSON/);
  assert.match(staleness(serialise({ ...file, version: 'u' }), fresh), /other settings/);
  assert.match(staleness(serialise({ ...file, source: 't' }), fresh), /soop-map\.json has changed/);
  assert.match(staleness(serialise({ ...file, compact: { width: 2 } }), fresh), /geometry differs/);
});

// A small map with ids that ELK used to see: an ungrouped card named like the old id of a group's
// box, one named like the old id of a port, and one named like a card's new ELK id.
const SMALL = {
  graph: {
    nodes: [
      { id: 'a', kind: 'agent', group: 'Live' },
      { id: 'b', kind: 'service', group: 'Live' },
      { id: 'g:Live', kind: 'entry' },
      { id: 'p:a:in', kind: 'store' },
      { id: 'n0', kind: 'external' },
      { id: 'm', kind: 'model' },
    ],
    edges: [
      { from: 'g:Live', to: 'a', kind: 'triggers', label: 'starts' },
      { from: 'a', to: 'b', kind: 'calls' },
      { from: 'b', to: 'p:a:in', kind: 'writes', label: 'saves the call' },
      { from: 'a', to: 'n0', kind: 'calls' },
      { from: 'a', to: 'm', kind: 'calls' },
    ],
  },
};
const smallText = JSON.stringify(SMALL);
const small = prepare(SMALL);

test('compute() is not fooled by card ids that look like its own', async () => {
  const elk = nodeElk();
  for (const withLabels of [true, false]) {
    const geometry = await compute(elk, small, withLabels);
    checkGeometry(small, geometry, withLabels);
    assert.deepEqual(
      geometry.groups.map((g) => g.name),
      ['Live'],
    );
  }
  elk.terminateWorker();
});

// A worker that never answers. Dispatch an `error` event on it to make it fail.
class SilentWorker extends EventTarget {
  postMessage() {}
  terminate() {
    this.terminated = true;
  }
}

describe('startElk()', { timeout: 5000 }, () => {
  test('a worker that fails rejects every layout, in flight and after', async () => {
    const worker = new SilentWorker();
    const elk = startElk(ELK, 'worker.js', () => worker);
    const inFlight = elk.layout({ id: 'root' });
    worker.dispatchEvent(new Event('error'));
    const message = 'the layout engine could not be loaded';
    await assert.rejects(inFlight, { message });
    await assert.rejects(elk.layout({ id: 'root' }), { message });
    await assert.rejects(elk.failed, { message });
    assert.ok(worker.terminated);
  });

  test("an error event's message is kept", async () => {
    const worker = new SilentWorker();
    const elk = startElk(ELK, 'worker.js', () => worker);
    const inFlight = elk.layout({ id: 'root' });
    worker.dispatchEvent(Object.assign(new Event('error'), { message: 'SyntaxError: oops' }));
    await assert.rejects(inFlight, { message: 'the layout engine failed (SyntaxError: oops)' });
  });

  test('a worker that never answers is given up after the timeout', async () => {
    const elk = startElk(ELK, 'worker.js', () => new SilentWorker(), 20);
    await assert.rejects(elk.layout({ id: 'root' }), {
      message: 'the layout engine gave no answer in 0.02 s',
    });
  });

  test('terminateWorker() rejects a layout in flight', async () => {
    const elk = startElk(ELK, 'worker.js', () => new SilentWorker());
    const inFlight = elk.layout({ id: 'root' });
    elk.terminateWorker();
    await assert.rejects(inFlight, { message: 'the layout engine was stopped' });
  });

  test("ELK's own error reads on its own", async () => {
    const elk = nodeElk();
    const edges = [{ id: 'e', sources: ['x'], targets: ['y'] }];
    const graph = { id: 'root', children: [], edges };
    await assert.rejects(elk.layout(graph), {
      message: /^the layout engine failed \(.*Referenced shape does not exist: x\)$/,
    });
    elk.terminateWorker();
  });
});

// What layout() uses of a browser, and no more: window.ELK, a document that loads elk-api.js (or
// fails to), Worker and fetch. `browser` says how each behaves; `served` maps URLs to responses.
const browser = { script: 'loads', Worker: NodeWorker, fetched: [], served: new Map() };
globalThis.window = {};
globalThis.document = {
  createElement: () => ({ remove() {} }),
  head: {
    append(script) {
      setTimeout(() => {
        if (browser.script !== 'loads') return script.onerror();
        window.ELK = ELK;
        script.onload();
      });
    },
  },
};
globalThis.Worker = function Worker(url) {
  return new browser.Worker(url);
};
globalThis.fetch = async (url) => {
  browser.fetched.push(String(url));
  const response = browser.served.get(String(url));
  if (response instanceof Error) throw response;
  return response ?? new Response('not found', { status: 404 });
};

describe('layout()', { timeout: 20e3 }, () => {
  let elk;
  let precomputed; // a file for SMALL, each geometry marked so a test can tell it from ELK's
  before(async () => {
    elk = nodeElk();
    const mark = async (withLabels) => {
      return { ...(await compute(elk, small, withLabels)), from: 'file' };
    };
    const [labels, compact] = [await mark(true), await mark(false)];
    precomputed = { version: CACHE_VERSION, source: hash(smallText), labels, compact };
    elk.terminateWorker();
  });
  beforeEach(() => {
    release();
    delete window.ELK;
    Object.assign(browser, { script: 'loads', Worker: NodeWorker, fetched: [] });
  });
  let n = 0;
  const serve = (body, status = 200) => {
    const url = `https://example.test/${++n}/soop-map.layout.json`;
    browser.served.set(url, body instanceof Error ? body : new Response(body, { status }));
    return new URL(url);
  };

  test('draws from the precomputed file when its version and source match', async () => {
    const url = serve(JSON.stringify(precomputed));
    assert.deepEqual(await layout(small, smallText, true, url), precomputed.labels);
    assert.deepEqual(await layout(small, smallText, false, url), precomputed.compact);
    assert.deepEqual(browser.fetched, [url.href], 'the file is fetched once');
    assert.equal(window.ELK, undefined, 'ELK was loaded');
  });

  // Each makes the text of a file that must not be drawn from, out of the good one.
  const stale = {
    'another version': (file) => JSON.stringify({ ...file, version: 'other' }),
    'another source': (file) => JSON.stringify({ ...file, source: hash(`${smallText} `) }),
    'other cards': (file) => {
      const cards = file.labels.cards.slice(1);
      return JSON.stringify({ ...file, labels: { ...file.labels, cards } });
    },
    'no such mode': (file) => JSON.stringify({ ...file, labels: undefined }),
    'a file that is not JSON': () => '{"version":',
  };
  for (const [name, text] of Object.entries(stale)) {
    test(`lays out with ELK instead, given ${name}`, async () => {
      const geometry = await layout(small, smallText, true, serve(text(precomputed)));
      assert.equal(geometry.from, undefined, 'it drew from the file');
      checkGeometry(small, geometry, true);
    });
  }

  test('lays out with ELK instead when the file is missing or cannot be fetched', async () => {
    for (const url of [serve('gone', 404), serve(new TypeError('Failed to fetch'))]) {
      const geometry = await layout(small, smallText, false, url);
      assert.equal(geometry.from, undefined);
      checkGeometry(small, geometry, false);
    }
  });

  test('with no layout URL it lays out with ELK and fetches nothing', async () => {
    checkGeometry(small, await layout(small, smallText, false), false);
    assert.deepEqual(browser.fetched, []);
  });

  test('a worker that fails to load rejects, and the next layout starts afresh', async () => {
    browser.Worker = class extends SilentWorker {
      constructor() {
        super();
        setTimeout(() => this.dispatchEvent(new Event('error')));
      }
    };
    await assert.rejects(layout(small, smallText, false), {
      message: 'the layout engine could not be loaded',
    });
    browser.Worker = NodeWorker;
    checkGeometry(small, await layout(small, smallText, false), false);
  });

  test('a Worker constructor that throws rejects, and the next layout starts afresh', async () => {
    browser.Worker = class {
      constructor() {
        throw new Error('blocked by the content security policy');
      }
    };
    await assert.rejects(layout(small, smallText, true), {
      message: 'the layout engine could not be started (blocked by the content security policy)',
    });
    browser.Worker = NodeWorker;
    checkGeometry(small, await layout(small, smallText, true), true);
  });

  test('elk-api.js failing to load rejects, and the next layout starts afresh', async () => {
    browser.script = 'fails';
    await assert.rejects(layout(small, smallText, true), {
      message: 'the layout engine could not be loaded',
    });
    browser.script = 'loads';
    checkGeometry(small, await layout(small, smallText, true), true);
  });

  test('release() stops a layout in flight instead of leaving it pending', async () => {
    browser.Worker = SilentWorker;
    const inFlight = layout(small, smallText, true);
    release();
    await assert.rejects(inFlight, { message: 'the layout engine was stopped' });
  });
});
