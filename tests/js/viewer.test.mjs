// The codebase map viewer's DOM-free logic: graph.js (folding, trace, header lights, reading
// order) and links.js (code links). map.js mounts itself on import, so it is not loaded here.
// Run with `node --test tests/js/`.

import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import {
  lights,
  MapError,
  prepare,
  readingOrder,
  trace,
} from '../../docs/codebase-map/graph.js';
import { codeUrl } from '../../docs/codebase-map/links.js';

const readJson = (path) => JSON.parse(readFileSync(new URL(path, import.meta.url), 'utf8'));

// The shipped map is read at test time and is still changing, so no test counts its parts.
const SHIPPED = readJson('../../docs/codebase-map/soop-map.json');
const CODE_URLS = readJson('../fixtures/code_urls.json');

/**
 * A small map document. `nodes` maps id -> kind, or id -> { kind, ... } for more fields; each
 * edge is [from, to, kind?, label?].
 */
function makeDoc(nodes, edges = []) {
  return {
    graph: {
      nodes: Object.entries(nodes).map(([id, spec]) => ({
        id,
        label: id.toUpperCase(),
        ...(typeof spec === 'string' ? { kind: spec } : spec),
      })),
      edges: edges.map(([from, to, kind, label]) => ({
        from,
        to,
        ...(kind ? { kind } : {}),
        ...(label ? { label } : {}),
      })),
    },
  };
}

const ids = (list) => list.map((item) => item.id);
const sorted = (set) => [...set].sort();
const ends = (edges) => edges.map((edge) => `${edge.from}>${edge.to}:${edge.kind}`);

/** Every order of a list, for checking that a result does not depend on the input order. */
function permutations(list) {
  if (list.length <= 1) return [list];
  return list.flatMap((item, k) =>
    permutations([...list.slice(0, k), ...list.slice(k + 1)]).map((rest) => [item, ...rest]),
  );
}

// --- prepare() ---

test('prepare folds the models and tools a card reaches into chips on that card', () => {
  const model = prepare(
    makeDoc(
      {
        a: { kind: 'service', group: 'G' },
        b: 'agent',
        m: { kind: 'model', group: 'G' },
        t: 'tool',
        s: 'store',
      },
      [
        ['a', 't', 'calls', 'runs'],
        ['a', 'm', 'calls', 'replies'],
        ['b', 'm', 'calls'],
      ],
    ),
  );
  assert.deepEqual(ids(model.cards), ['a', 'b', 's']);
  // Models first, then tools; each chip keeps the kind and label of the edge that put it there.
  assert.deepEqual(model.chips.get('a'), [
    { id: 'm', kind: 'calls', label: 'replies' },
    { id: 't', kind: 'calls', label: 'runs' },
  ]);
  assert.deepEqual(model.chips.get('b'), [{ id: 'm', kind: 'calls', label: null }]);
  assert.deepEqual(model.hosts.get('m'), ['a', 'b']);
  assert.deepEqual(model.hosts.get('t'), ['a']);
  assert.deepEqual(model.edges, []);
  // A group lists only the cards in it, not the chips.
  assert.deepEqual([...model.groups], [['G', ['a']]]);
});

test('prepare puts a model reached through another model on the card that calls the first', () => {
  const model = prepare(
    makeDoc({ a: 'service', m: 'model', t: 'tool' }, [
      ['a', 'm', 'calls'],
      ['m', 't', 'calls'],
    ]),
  );
  assert.deepEqual(ids(model.cards), ['a']);
  assert.deepEqual(ids(model.chips.get('a')), ['m', 't']);
  assert.deepEqual(model.hosts.get('t'), ['a']);
});

test('prepare keeps a model or tool that no card reaches as a card', () => {
  // Nothing points at "lone"; "m1" and "m2" point only at each other. The first of the two to be
  // looked at stays a card, and the other becomes a chip on it.
  const model = prepare(
    makeDoc({ x: 'service', lone: 'tool', m1: 'model', m2: 'model' }, [
      ['m1', 'm2', 'calls'],
      ['m2', 'm1', 'calls'],
    ]),
  );
  assert.deepEqual(ids(model.cards), ['x', 'lone', 'm1']);
  assert.equal(model.hosts.has('lone'), false);
  assert.equal(model.hosts.has('m1'), false);
  assert.deepEqual(model.hosts.get('m2'), ['m1']);
  assert.deepEqual(ids(model.chips.get('m1')), ['m2']);
  assert.deepEqual(model.edges, []); // m2 -> m1 now leaves m1 for m1, and a card has no self-edge
});

test('prepare sends an edge out of a chip from every card that holds the chip', () => {
  const model = prepare(
    makeDoc({ a: 'service', b: 'service', m: 'model', s: 'store' }, [
      ['a', 'm', 'calls'],
      ['b', 'm', 'calls'],
      ['m', 's', 'writes', 'notes'],
    ]),
  );
  assert.deepEqual(ends(model.edges), ['a>s:writes', 'b>s:writes']);
  assert.deepEqual(
    model.edges.map((edge) => [edge.i, edge.label]),
    [
      [0, 'notes'],
      [1, 'notes'],
    ],
  );
});

test('prepare drops the duplicates that folding makes, but keeps a different kind', () => {
  const model = prepare(
    makeDoc({ a: 'service', m: 'model', s: 'store' }, [
      ['a', 'm', 'calls'],
      ['a', 'm', 'calls'], // the same chip twice
      ['m', 's', 'writes'], // becomes a -> s writes
      ['a', 's', 'writes'], // the same edge, drawn directly
      ['a', 's', 'reads'], // a different kind: kept
      ['m', 'a', 'triggers'], // back to its own host: no self-edge
    ]),
  );
  assert.deepEqual(ids(model.chips.get('a')), ['m']);
  assert.deepEqual(ends(model.edges), ['a>s:writes', 'a>s:reads']);
  assert.deepEqual(
    model.edges.map((edge) => edge.i),
    [0, 1],
  );
});

test('prepare rejects a map it cannot draw', () => {
  assert.throws(() => prepare({}), MapError);
  assert.throws(() => prepare(makeDoc({})), /no nodes/);
  assert.throws(() => prepare(makeDoc({ a: 'service' }, [['a', 'ghost']])), /"ghost"/);
  const twice = makeDoc({ a: 'service' });
  twice.graph.nodes.push({ id: 'a', kind: 'store' });
  assert.throws(() => prepare(twice), /share the id "a"/);
});

// --- trace() ---

test('trace lights everything upstream and downstream, and only the edges on those paths', () => {
  const model = prepare(
    makeDoc(
      { f: 'entry', a: 'service', b: 'service', c: 'store', d: 'service', e: 'store' },
      [
        ['f', 'a'], // 0, upstream
        ['a', 'b'], // 1, upstream
        ['d', 'b'], // 2, upstream
        ['b', 'c'], // 3, downstream
        ['b', 'e'], // 4, downstream
        ['d', 'c'], // 5, from upstream to downstream, not through b
        ['c', 'e'], // 6, downstream of b on both ends
      ],
    ),
  );
  const lit = trace(model, 'b');
  assert.deepEqual(sorted(lit.cards), ['a', 'b', 'c', 'd', 'e', 'f']);
  assert.deepEqual(sorted(lit.edges), [0, 1, 2, 3, 4, 6]);

  const leaf = trace(model, 'e');
  assert.deepEqual(sorted(leaf.cards), ['a', 'b', 'c', 'd', 'e', 'f']);
  assert.deepEqual(sorted(leaf.edges), [0, 1, 2, 3, 4, 5, 6]); // all of it lies upstream of e

  const start = trace(model, 'f');
  assert.deepEqual(sorted(start.cards), ['a', 'b', 'c', 'e', 'f']);
  assert.deepEqual(sorted(start.edges), [0, 1, 3, 4, 6]); // d is no part of what f starts
});

// --- lights() ---

test('lights resolves a header entry by nodes, else by id, else by domain', () => {
  const model = prepare(
    makeDoc(
      {
        svc: 'service',
        bot: 'agent',
        ext: { kind: 'external', domain: 'x.com' },
        m: { kind: 'model', domain: 'x.com' },
        m2: { kind: 'model', domain: 'y.com' },
      },
      [
        ['svc', 'm', 'calls'],
        ['bot', 'm', 'calls'],
        ['bot', 'm2', 'calls'],
        ['svc', 'ext', 'calls'],
      ],
    ),
  );
  const check = (entry, cards, chips) => {
    const lit = lights(model, entry);
    assert.deepEqual(sorted(lit.cards), cards, JSON.stringify(entry));
    assert.deepEqual(lit.chips && sorted(lit.chips), chips, JSON.stringify(entry));
  };
  // An id that is a card lights that card alone, whatever its domain shares.
  check({ id: 'ext', domain: 'y.com' }, ['ext'], null);
  // An id that is a chip lights the chip and every card holding it.
  check({ id: 'm', domain: 'x.com' }, ['bot', 'svc'], ['m']);
  // An id that names no node lights every card and chip of its domain.
  check({ id: 'x-company', domain: 'x.com' }, ['bot', 'ext', 'svc'], ['m']);
  assert.equal(lights(model, { id: 'x-company', domain: 'z.com' }), null);
  assert.equal(lights(model, { id: 'x-company' }), null);
  // nodes wins over the id and the domain, and lights exactly those nodes.
  check({ id: 'svc', domain: 'x.com', nodes: ['m2'] }, ['bot'], ['m2']);
  check({ id: 'x-company', domain: 'x.com', nodes: ['ext', 'm2'] }, ['bot', 'ext'], ['m2']);
  assert.equal(lights(model, { id: 'svc', nodes: ['ghost'] }), null);
});

test('every header entry in the shipped map lights at least one card', () => {
  const model = prepare(SHIPPED);
  const entries = ['topModels', 'topTools', 'topIntegrations'].flatMap((key) =>
    (SHIPPED[key] ?? []).map((entry) => ({ key, entry })),
  );
  assert.ok(entries.length, 'the shipped map has header entries');
  const dark = entries.filter(({ entry }) => !lights(model, entry));
  assert.deepEqual(
    dark.map(({ key, entry }) => `${key}: ${entry.id}`),
    [],
    'these header entries light nothing',
  );
});

// --- readingOrder() ---

const box = (id, x, y, w = 100, h = 50) => ({ id, x, y, w, h });

test('readingOrder reads column by column from the left, top to bottom', () => {
  const boxes = [box('c', 200, 0), box('b', 0, 100), box('d', 204, 100), box('a', 6, 0)];
  for (const order of permutations(boxes)) {
    assert.deepEqual(readingOrder(order), ['a', 'b', 'c', 'd']);
  }
});

test('readingOrder gives one total order when a column chains past its threshold', () => {
  // Centres 50, 70 and 90 with a threshold of 25: A-B and B-C are within it, A-C is not. A
  // pairwise rule puts A before C by x, C before B and B before A by y, a cycle. Bucketed, all
  // three share a column and read top to bottom, from any starting order.
  const boxes = [box('A', 0, 200), box('B', 20, 100), box('C', 40, 0)];
  for (const order of permutations(boxes)) {
    assert.deepEqual(readingOrder(order), ['C', 'B', 'A']);
  }
});

test('readingOrder starts a column at a gap wider than a quarter of the narrower card', () => {
  // The step from B to C is 26, just over 100 / 4, so C starts a column though it is highest.
  const boxes = [box('A', 0, 100), box('B', 20, 200), box('C', 46, 0), box('D', 66, 50)];
  assert.deepEqual(readingOrder(boxes), ['A', 'B', 'C', 'D']);
  // With a narrower card, the narrower width sets the threshold: 40 / 4 = 10 < 12.
  assert.deepEqual(readingOrder([box('wide', 0, 100), box('thin', 42, 0, 40)]), ['wide', 'thin']);
  assert.deepEqual(readingOrder([]), []);
});

// --- codeUrl() ---

test('codeUrl gives each fixture url, as validate_map.py must', () => {
  assert.ok(CODE_URLS.cases.length);
  for (const { repo, ref, url } of CODE_URLS.cases) {
    assert.equal(codeUrl(repo, ref), url, ref);
  }
});

test('codeUrl joins the path as text and refuses what is not an http(s) link', () => {
  const repo = 'https://github.com/luisegarduno/soop/blob/main/';
  assert.equal(codeUrl(repo, 'docs/../x.py'), `${repo}docs/../x.py`);
  assert.equal(codeUrl('', 'src/soop/cli.py'), null);
  assert.equal(codeUrl(undefined, 'src/soop/cli.py'), null);
  assert.equal(codeUrl(repo, ''), null);
  assert.equal(codeUrl(repo, undefined), null);
  assert.equal(codeUrl('javascript:alert(1)//', 'x.py'), null);
  assert.equal(codeUrl('not a url', 'x.py'), null);
});

// --- The shipped map ---

test('the shipped map folds into cards and chips that agree with each other', () => {
  const model = prepare(SHIPPED);
  const cardIds = new Set(ids(model.cards));
  assert.ok(cardIds.size, 'the map has cards');
  for (const id of model.nodes.keys()) {
    assert.notEqual(cardIds.has(id), model.hosts.has(id), `${id} is a card or a chip, not both`);
  }
  for (const [id, hosts] of model.hosts) {
    assert.ok(hosts.length, `${id} sits on a card`);
    for (const host of hosts) {
      assert.ok(cardIds.has(host), `${id} sits on the card ${host}`);
      assert.ok(ids(model.chips.get(host)).includes(id), `${host} shows ${id}`);
    }
  }
  for (const [host, chips] of model.chips) {
    for (const chip of chips) assert.ok(model.hosts.get(chip.id).includes(host));
  }
  const seen = new Set();
  model.edges.forEach((edge, k) => {
    assert.equal(edge.i, k);
    assert.ok(cardIds.has(edge.from) && cardIds.has(edge.to), `${edge.from} -> ${edge.to}`);
    assert.notEqual(edge.from, edge.to);
    const key = `${edge.from}|${edge.to}|${edge.kind}`;
    assert.ok(!seen.has(key), `one edge ${key}`);
    seen.add(key);
  });
  for (const [name, members] of model.groups) {
    for (const id of members) assert.equal(model.nodes.get(id).group, name);
  }
  for (const id of cardIds) {
    const lit = trace(model, id);
    assert.ok(lit.cards.has(id));
    for (const i of lit.edges) {
      const edge = model.edges[i];
      assert.ok(lit.cards.has(edge.from) && lit.cards.has(edge.to), `trace of ${id}, edge ${i}`);
    }
  }
});
