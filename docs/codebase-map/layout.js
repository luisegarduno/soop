// Layout: turns the folded model into two rounds of ELK graphs and ELK's answer into absolute
// geometry. Everything down to placeTags() has no DOM. The browser-only part at the bottom loads ELK
// in a Web Worker and caches each mode's geometry for the tab.

import { hash } from './graph.js';

// Sizes the layout and the stylesheet must agree on. map.js sets each card's width and height
// from the geometry, so the stylesheet cannot drift from these.
export const SIZES = {
  cardW: 220,
  cardH: 58, // icon tile, label and sub, no chips
  chipsTop: 10, // gap between the sub line and the first chip
  chipRow: 16,
  chipGap: 8,
  labelH: 22,
  labelChar: 6, // edge label box: about 6 px per character at 11 px...
  labelPad: 14, // ...plus the pill's padding
};

export const cardHeight = (chips) =>
  SIZES.cardH + (chips ? SIZES.chipsTop + chips * SIZES.chipRow + (chips - 1) * SIZES.chipGap : 0);

const SPACING = {
  'elk.spacing.edgeNode': '16',
  'elk.spacing.edgeEdge': '12',
  'elk.layered.spacing.edgeNodeBetweenLayers': '20',
  'elk.layered.spacing.edgeEdgeBetweenLayers': '12',
};

// Pass 1, one run per group: its cards stacked top to bottom in data order.
const GROUP = {
  'elk.algorithm': 'layered',
  'elk.direction': 'DOWN',
  'elk.edgeRouting': 'ORTHOGONAL',
  'elk.padding': '[top=46,left=16,bottom=16,right=16]', // 46 leaves room for the group's name
  'elk.spacing.nodeNode': '20',
  'elk.layered.spacing.nodeNodeBetweenLayers': '28',
  'elk.layered.cycleBreaking.strategy': 'MODEL_ORDER',
  'elk.layered.considerModelOrder.strategy': 'NODES_AND_EDGES',
  ...SPACING,
};

// Pass 2, one run: the whole map left to right, each group a fixed box.
const ROOT = {
  'elk.algorithm': 'layered',
  'elk.direction': 'RIGHT',
  'elk.edgeRouting': 'ORTHOGONAL',
  'elk.layered.nodePlacement.strategy': 'NETWORK_SIMPLEX',
  'elk.layered.considerModelOrder.strategy': 'NODES_AND_EDGES',
  'elk.spacing.nodeNode': '16',
  'elk.layered.spacing.nodeNodeBetweenLayers': '40',
  ...SPACING,
};

// When the graph has cycles ELK must point some edges backwards. A trigger starts something, so it
// is the last kind to be turned round; reads and writes are the first.
const DIRECTION_PRIORITY = { triggers: '10', calls: '2' };

/**
 * Lay the model out. `elk` is an ELK instance; `withLabels` reserves a box for every edge label.
 * Returns { width, height, cards: [{ id, x, y, w, h }], groups: [{ name, x, y, w, h }],
 *           edges: [{ i, points: [[x, y], ...] }], labels: [{ i, x, y, w, h }] }, all absolute.
 */
export async function compute(elk, model, withLabels) {
  const groupOf = (id) => model.nodes.get(id).group ?? null;
  const box = (id) => ({
    id,
    width: SIZES.cardW,
    height: cardHeight((model.chips.get(id) ?? []).length),
  });
  // `inline` puts the label on its edge. ELK reads it from the label, not from the graph.
  const label = (edge) => {
    if (!withLabels || !edge.label) return {};
    const width = edge.label.length * SIZES.labelChar + SIZES.labelPad;
    const layoutOptions = { 'elk.edgeLabels.inline': 'true' };
    const id = `l${edge.i}`;
    return { labels: [{ id, text: edge.label, width, height: SIZES.labelH, layoutOptions }] };
  };

  // Pass 1.
  const inner = new Map();
  for (const [name, ids] of model.groups) {
    const own = model.edges.filter((e) => groupOf(e.from) === name && groupOf(e.to) === name);
    const edges = own.map((e) => ({ id: `e${e.i}`, sources: [e.from], targets: [e.to], ...label(e) }));
    // A chain edge between neighbours with no edge of their own keeps the group one stack.
    ids.slice(0, -1).forEach((a, k) => {
      const b = ids[k + 1];
      const joined = own.some((e) => (e.from === a && e.to === b) || (e.from === b && e.to === a));
      if (!joined) edges.push({ id: `chain:${a}`, sources: [a], targets: [b] });
    });
    const graph = { id: `g:${name}`, layoutOptions: GROUP, children: ids.map(box), edges };
    inner.set(name, await elk.layout(graph));
  }

  // Pass 2. A group is a box of the size pass 1 gave it, with a port level with each child that
  // has an edge crossing the group's border: incoming on the left, outgoing on the right.
  const boxes = new Map();
  const children = [];
  for (const card of model.cards) {
    if (!card.group) {
      children.push(box(card.id));
    } else if (!boxes.has(card.group)) {
      const { width, height } = inner.get(card.group);
      const layoutOptions = { 'elk.portConstraints': 'FIXED_POS' };
      boxes.set(card.group, { id: `g:${card.group}`, width, height, layoutOptions, ports: [] });
      children.push(boxes.get(card.group));
    }
  }
  const end = (id, side) => {
    const name = groupOf(id);
    if (!name) return id;
    const group = inner.get(name);
    const child = group.children.find((c) => c.id === id);
    const ports = boxes.get(name).ports;
    const port = `p:${id}:${side}`;
    if (!ports.some((p) => p.id === port)) {
      ports.push({
        id: port,
        width: 0,
        height: 0,
        x: side === 'in' ? 0 : group.width,
        y: child.y + child.height / 2,
        layoutOptions: {
          'elk.port.side': side === 'in' ? 'WEST' : 'EAST',
          'elk.port.borderOffset': '0',
        },
      });
    }
    return port;
  };
  const crossing = model.edges.filter((e) => !groupOf(e.from) || groupOf(e.from) !== groupOf(e.to));
  const edges = crossing.map((e) => ({
    id: `e${e.i}`,
    sources: [end(e.from, 'out')],
    targets: [end(e.to, 'in')],
    ...label(e),
    layoutOptions: { 'elk.layered.priority.direction': DIRECTION_PRIORITY[e.kind] ?? '0' },
  }));
  const root = await elk.layout({ id: 'root', layoutOptions: ROOT, children, edges });
  return flatten(model, inner, root);
}

function flatten(model, inner, root) {
  const at = new Map(); // card id -> absolute box
  const groups = [];
  const edges = [];
  const labels = [];
  const route = (edge, dx, dy) => {
    const section = edge.sections?.[0];
    if (!section) return []; // ELK did not route it; audit() counts that
    const points = [section.startPoint, ...(section.bendPoints ?? []), section.endPoint];
    return points.map((p) => [p.x + dx, p.y + dy]);
  };
  const keep = (edge, dx, dy, points) => {
    const i = Number(edge.id.slice(1));
    edges.push({ i, points });
    for (const l of edge.labels ?? []) {
      labels.push({ i, x: l.x + dx, y: l.y + dy, w: l.width, h: l.height });
    }
  };

  for (const node of root.children) {
    if (!node.id.startsWith('g:')) {
      at.set(node.id, { id: node.id, x: node.x, y: node.y, w: node.width, h: node.height });
      continue;
    }
    const name = node.id.slice(2);
    const group = inner.get(name);
    groups.push({ name, x: node.x, y: node.y, w: node.width, h: node.height });
    for (const c of group.children) {
      at.set(c.id, { id: c.id, x: node.x + c.x, y: node.y + c.y, w: c.width, h: c.height });
    }
    for (const edge of group.edges) {
      if (!edge.id.startsWith('chain:')) keep(edge, node.x, node.y, route(edge, node.x, node.y));
    }
  }
  for (const edge of root.edges) {
    const { from, to } = model.edges[Number(edge.id.slice(1))];
    const points = route(edge, 0, 0);
    if (points.length) {
      // ELK routed to the group's border; carry the line on to the card itself.
      const a = at.get(from);
      const b = at.get(to);
      if (model.nodes.get(from).group) points.unshift([a.x + a.w, points[0][1]]);
      if (model.nodes.get(to).group) points.push([b.x, points.at(-1)[1]]);
    }
    keep(edge, 0, 0, points);
  }
  const cards = model.cards.map((card) => at.get(card.id));
  return { width: root.width, height: root.height, cards, groups, edges, labels };
}

/** How many things overlap that should not, plus edges ELK left unrouted. 0 is the only good answer. */
export function audit(model, geometry) {
  const hit = (a, b) =>
    a.x < b.x + b.w - 1 && b.x < a.x + a.w - 1 && a.y < b.y + b.h - 1 && b.y < a.y + a.h - 1;
  const { cards, labels, edges } = geometry;
  let count = edges.filter((edge) => edge.points.length < 2).length;
  cards.forEach((a, k) => {
    for (const b of cards.slice(k + 1)) if (hit(a, b)) count++;
  });
  labels.forEach((a, k) => {
    for (const card of cards) if (hit(a, card)) count++;
    for (const b of labels.slice(k + 1)) if (hit(a, b)) count++;
  });
  for (const edge of edges) {
    const { from, to } = model.edges[edge.i];
    for (let k = 0; k + 1 < edge.points.length; k++) {
      const [p, q] = [edge.points[k], edge.points[k + 1]];
      const segment = {
        x: Math.min(p[0], q[0]),
        y: Math.min(p[1], q[1]),
        w: Math.abs(p[0] - q[0]) + 1,
        h: Math.abs(p[1] - q[1]) + 1,
      };
      for (const card of cards) {
        if (card.id !== from && card.id !== to && hit(segment, card)) count++;
      }
    }
  }
  return count;
}

const TAG_GAP = 3; // px a kind tag keeps from a card, a pill and another tag
const TAG_END = 6; // px a tag keeps from the ends of its run, so it leaves the arrowhead clear
const TAG_STEP = 6; // px between the places a tag tries
const TAG_ASIDE = 48; // px a tag may shift sideways from a run when no place centred on it is free
const TAG_ASIDE_SLIDE = 24; // px a tag that has shifted sideways may still slide along the run
const TAG_ON_LINE = 1; // px inside a shifted tag's box that its own line must still run

const overlaps = (a, b, gap = 0) =>
  a.x < b.x + b.w + gap && b.x < a.x + a.w + gap && a.y < b.y + b.h + gap && b.y < a.y + a.h + gap;

/** Whether a route runs through a box, at least `inset` px inside it. Its runs are orthogonal. */
function runsThrough(points, box, inset) {
  const [x0, x1] = [box.x + inset, box.x + box.w - inset];
  const [y0, y1] = [box.y + inset, box.y + box.h - inset];
  for (let k = 0; k + 1 < points.length; k++) {
    const [p, q] = [points[k], points[k + 1]];
    const acrossX = Math.min(p[0], q[0]) <= x1 && Math.max(p[0], q[0]) >= x0;
    if (acrossX && Math.min(p[1], q[1]) <= y1 && Math.max(p[1], q[1]) >= y0) return true;
  }
  return false;
}

/**
 * A route's straight runs as { p, q, length }, longest first. ELK routes edges orthogonally, so a
 * run is horizontal or vertical. Points that carry on in the same direction are merged, so a line
 * that crosses a group's border is one run, not two.
 */
function straightRuns(points) {
  const runs = [];
  for (let k = 0; k + 1 < points.length; k++) {
    const [p, q] = [points[k], points[k + 1]];
    const length = Math.hypot(q[0] - p[0], q[1] - p[1]);
    if (length <= 0.5) continue;
    const dir = [Math.sign(Math.round(q[0] - p[0])), Math.sign(Math.round(q[1] - p[1]))];
    const last = runs.at(-1);
    if (last && last.dir[0] === dir[0] && last.dir[1] === dir[1]) {
      last.q = q;
      last.length = Math.hypot(q[0] - last.p[0], q[1] - last.p[1]);
    } else {
      runs.push({ p, q, length, dir });
    }
  }
  return runs.sort((a, b) => b.length - a.length); // stable: equal lengths keep route order
}

/**
 * Where each edge's kind tag sits, so that no tag overlaps a card, a pill or another tag.
 * `sizes` is [{ i, w, h }], one per edge that has a tag. A tag always sits on its own edge: first
 * at the middle of the longest run, then slid along it, then on the next longest run, and so on.
 * Where no such place is free it may shift sideways, as little as it can, but only to a place its
 * own line still runs through. An edge with no room for that gets no tag (a short edge between two
 * cards, narrower than the tag): a tag beside its line reads as the name of a neighbouring edge.
 * Tags with the fewest free places are placed first.
 *
 * Returns { boxes: Map i -> { x, y, w, h }, hidden }. `hidden` counts the edges left without a
 * tag.
 */
export function placeTags(geometry, sizes) {
  const routes = new Map(geometry.edges.map((edge) => [edge.i, edge.points]));
  const fixed = [...geometry.cards, ...geometry.labels];
  const isFree = (box) => !fixed.some((other) => overlaps(box, other, TAG_GAP));

  const options = sizes.map(({ i, w, h }) => {
    const route = routes.get(i) ?? [];
    const on = []; // places centred on the line
    const aside = []; // places shifted sideways, with how far
    for (const { p, q, length, dir } of straightRuns(route)) {
      const reach = dir[0] ? w / 2 : h / 2; // how far the tag reaches along the run
      const room = Math.max(0, length / 2 - reach - TAG_END);
      const slides = [0];
      for (let d = TAG_STEP; d <= room; d += TAG_STEP) slides.push(d, -d);
      const at = (slide, step) => {
        const t = 0.5 + slide / length;
        const cx = p[0] + (q[0] - p[0]) * t - dir[1] * step;
        const cy = p[1] + (q[1] - p[1]) * t + dir[0] * step;
        return { x: cx - w / 2, y: cy - h / 2, w, h };
      };
      for (const slide of slides) on.push(at(slide, 0));
      for (let step = TAG_STEP; step <= TAG_ASIDE; step += TAG_STEP) {
        for (const slide of slides.filter((d) => Math.abs(d) <= TAG_ASIDE_SLIDE)) {
          aside.push({ step, box: at(slide, step) }, { step, box: at(slide, -step) });
        }
      }
    }
    aside.sort((a, b) => a.step - b.step); // stable: nearer the line first, then the longer run
    const onFree = on.filter(isFree);
    const asideFree = aside
      .map((place) => place.box)
      .filter((box) => runsThrough(route, box, TAG_ON_LINE) && isFree(box));
    return { i, onFree, free: [...onFree, ...asideFree] };
  });

  const boxes = new Map();
  const placed = [];
  let hidden = 0;
  options.sort(
    (a, b) => a.onFree.length - b.onFree.length || a.free.length - b.free.length || a.i - b.i,
  );
  for (const { i, free } of options) {
    const box = free.find((b) => !placed.some((other) => overlaps(b, other, TAG_GAP)));
    if (!box) {
      hidden++; // no room on its own line; the edge's tooltip and the panel still name its kind
      continue;
    }
    boxes.set(i, box);
    placed.push(box);
  }
  return { boxes, hidden };
}

// --- Browser only ---

const HERE = new URL('.', import.meta.url);
const CACHE_VERSION = 1; // raise it whenever SIZES or an ELK option changes
let pending; // a promise for the ELK instance while its worker is alive

function loadElk() {
  pending ??= new Promise((resolve, reject) => {
    const script = document.createElement('script'); // elk-api.js is UMD: it sets window.ELK
    script.src = new URL('vendor/elk-api.js', HERE).href;
    script.onload = () => {
      script.remove();
      const workerUrl = new URL('vendor/elk-worker.min.js', HERE).href;
      resolve(new window.ELK({ workerUrl }));
    };
    script.onerror = () => {
      script.remove();
      pending = undefined;
      reject(new Error('the layout engine could not be loaded'));
    };
    document.head.append(script);
  });
  return pending;
}

/** The geometry for one mode, from this tab's cache when the JSON has not changed. */
export async function layout(model, text, withLabels) {
  const key = `soop-map:layout:${CACHE_VERSION}:${hash(text)}:${withLabels ? 'labels' : 'compact'}`;
  try {
    const cached = JSON.parse(sessionStorage.getItem(key));
    if (cached?.cards?.length === model.cards.length) return cached;
  } catch {} // no storage, or a damaged entry: lay out again
  const geometry = await compute(await loadElk(), model, withLabels);
  try {
    sessionStorage.setItem(key, JSON.stringify(geometry));
  } catch {}
  return geometry;
}

/** Stop the worker once both layouts are cached. */
export function release() {
  pending?.then((elk) => elk.terminateWorker()).catch(() => {});
  pending = undefined;
}
