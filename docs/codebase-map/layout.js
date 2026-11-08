// Layout: turns the folded model into two rounds of ELK graphs and ELK's answer into absolute
// geometry. Everything down to startElk() has no DOM, so scripts/layout_map.mjs runs it in Node to
// write soop-map.layout.json, both modes laid out ahead of time. The browser-only part at the
// bottom reads that file, and runs ELK in a Web Worker only when the file does not match the map.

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

// The version soop-map.layout.json must carry to be used. It ends in a fingerprint of every size
// and ELK option above, so a file laid out with other settings is never drawn. Raise FORMAT when
// compute() changes the geometry in some other way, or changes its shape.
const FORMAT = 2;
const SETTINGS = JSON.stringify([SIZES, GROUP, ROOT, DIRECTION_PRIORITY]);
export const CACHE_VERSION = `${FORMAT}-${hash(SETTINGS)}`;

/**
 * Lay the model out. `elk` is an ELK instance; `withLabels` reserves a box for every edge label.
 * Returns { width, height, cards: [{ id, x, y, w, h }], groups: [{ name, x, y, w, h }],
 *           edges: [{ i, points: [[x, y], ...] }], labels: [{ i, x, y, w, h }] }, all absolute.
 */
export async function compute(elk, model, withLabels) {
  // ELK sees only ids made here: n0, n1... for the cards and g0, g1... for the groups. It takes two
  // shapes with one id without a word and then routes edges to the wrong one, so a card's own id,
  // which could be anything, never reaches it.
  const ids = {
    card: new Map(model.cards.map((card, k) => [card.id, `n${k}`])),
    group: new Map([...model.groups.keys()].map((name, k) => [name, `g${k}`])),
  };
  const elkId = (id) => ids.card.get(id);
  const groupOf = (id) => model.nodes.get(id).group ?? null;
  const box = (id) => ({
    id: elkId(id),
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
  for (const [name, members] of model.groups) {
    const own = model.edges.filter((e) => groupOf(e.from) === name && groupOf(e.to) === name);
    const edges = own.map((e) => ({
      id: `e${e.i}`,
      sources: [elkId(e.from)],
      targets: [elkId(e.to)],
      ...label(e),
    }));
    // A chain edge between neighbours with no edge of their own keeps the group one stack.
    members.slice(0, -1).forEach((a, k) => {
      const b = members[k + 1];
      const joined = own.some((e) => (e.from === a && e.to === b) || (e.from === b && e.to === a));
      const chain = { id: `chain:${elkId(a)}`, sources: [elkId(a)], targets: [elkId(b)] };
      if (!joined) edges.push(chain);
    });
    const graph = { id: ids.group.get(name), layoutOptions: GROUP, children: members.map(box) };
    inner.set(name, await elk.layout({ ...graph, edges }));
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
      const id = ids.group.get(card.group);
      boxes.set(card.group, { id, width, height, layoutOptions, ports: [] });
      children.push(boxes.get(card.group));
    }
  }
  const end = (id, side) => {
    const name = groupOf(id);
    if (!name) return elkId(id);
    const group = inner.get(name);
    const child = group.children.find((c) => c.id === elkId(id));
    const ports = boxes.get(name).ports;
    const port = `p:${elkId(id)}:${side}`;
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
  return flatten(model, ids, inner, root);
}

/** ELK's nested answer as absolute geometry. `ids` maps each card id and group name to ELK's id. */
function flatten(model, ids, inner, root) {
  const cardOf = new Map([...ids.card].map(([id, elkId]) => [elkId, id]));
  const groupOf = new Map([...ids.group].map(([name, elkId]) => [elkId, name]));
  const at = new Map(); // card id -> absolute box
  const groups = [];
  const edges = [];
  const labels = [];
  const place = (node, dx, dy) => {
    const id = cardOf.get(node.id);
    at.set(id, { id, x: node.x + dx, y: node.y + dy, w: node.width, h: node.height });
  };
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
    const name = groupOf.get(node.id);
    if (name === undefined) {
      place(node, 0, 0);
      continue;
    }
    const group = inner.get(name);
    groups.push({ name, x: node.x, y: node.y, w: node.width, h: node.height });
    for (const c of group.children) place(c, node.x, node.y);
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

/** Whether a geometry was laid out for this model: the same cards in the same order, every edge. */
function fits(model, geometry) {
  return (
    geometry?.cards?.length === model.cards.length &&
    geometry.cards.every((box, k) => box?.id === model.cards[k].id) &&
    geometry.edges?.length === model.edges.length &&
    Array.isArray(geometry.groups) &&
    Array.isArray(geometry.labels)
  );
}

const overlaps = (a, b, gap = 0) =>
  a.x < b.x + b.w + gap && b.x < a.x + a.w + gap && a.y < b.y + b.h + gap && b.y < a.y + a.h + gap;

/** How many things overlap that should not, plus edges ELK left unrouted. 0 is the only good answer. */
export function audit(model, geometry) {
  const hit = (a, b) => overlaps(a, b, -1); // boxes that share up to 1 px only touch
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

// A layout with no answer after this long gives the worker up for stuck. It is a last resort, as
// a worker that fails to load reports an error at once; generous, as the first layout also waits
// for the 1.6 MB worker to download.
const ELK_TIMEOUT = 60_000; // ms

/**
 * Start ELK on the worker `makeWorker(url)` creates, guarded. elk-api.js never listens for its
 * worker's errors, so a worker that fails to load would leave every layout pending for ever. Here
 * the worker's `error` event, a layout with no answer in `timeout` ms, or terminateWorker() rejects
 * every layout in flight and every one after it, with an Error that reads on its own.
 *
 * Returns what compute() and release() use of ELK, { layout(graph), terminateWorker() }, plus
 * `failed`, a promise that rejects with the first failure.
 */
export function startElk(ELK, workerUrl, makeWorker, timeout = ELK_TIMEOUT) {
  let elk;
  let stopped = false;
  let reject;
  const failed = new Promise((_, no) => (reject = no));
  failed.catch(() => {}); // a failure with no layout waiting on it is not an unhandled rejection
  const timers = new Set();
  const stop = (error) => {
    if (stopped) return;
    stopped = true;
    for (const timer of timers) clearTimeout(timer);
    reject(error);
    try {
      elk?.terminateWorker();
    } catch {} // the stand-in worker Node uses has no terminate()
  };

  elk = new ELK({
    workerUrl,
    workerFactory: (url) => {
      const worker = makeWorker(url);
      // A worker script that 404s, is blocked or does not parse fires `error` and never answers.
      worker.addEventListener?.('error', (event) => {
        const why = event?.message ? `failed (${event.message})` : 'could not be loaded';
        stop(new Error(`the layout engine ${why}`));
      });
      return worker;
    },
  });

  return {
    failed,
    layout(graph) {
      if (stopped) return failed;
      const timer = setTimeout(() => {
        stop(new Error(`the layout engine gave no answer in ${timeout / 1000} s`));
      }, timeout);
      timers.add(timer);
      const done = () => {
        clearTimeout(timer);
        timers.delete(timer);
      };
      const answer = elk.layout(graph).then(
        (result) => {
          done();
          return result;
        },
        (error) => {
          done();
          const why = error?.message ?? String(error);
          throw new Error(`the layout engine failed (${why})`, { cause: error });
        },
      );
      return Promise.race([answer, failed]);
    },
    terminateWorker() {
      stop(new Error('the layout engine was stopped'));
    },
  };
}

// --- Browser only ---

const HERE = new URL('.', import.meta.url);
const files = new Map(); // URL of a precomputed layout -> a promise of its contents, or of null
let pending; // a promise for the guarded ELK while its worker is alive

/** The precomputed layout at `url`, fetched once. A file that cannot be fetched or read is null. */
function precomputed(url) {
  const key = String(url);
  if (!files.has(key)) {
    const file = fetch(key).then((response) => (response.ok ? response.json() : null));
    files.set(key, file.catch(() => null));
  }
  return files.get(key);
}

/** window.ELK, loading elk-api.js unless an earlier attempt did. It is UMD: it sets window.ELK. */
function elkApi() {
  if (window.ELK) return Promise.resolve(window.ELK);
  return new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = new URL('vendor/elk-api.js', HERE).href;
    script.onload = () => {
      script.remove();
      if (window.ELK) resolve(window.ELK);
      else reject(new Error('the layout engine could not be loaded'));
    };
    script.onerror = () => {
      script.remove();
      reject(new Error('the layout engine could not be loaded'));
    };
    document.head.append(script);
  });
}

function loadElk() {
  if (pending) return pending;
  const attempt = elkApi().then((ELK) => {
    const workerUrl = new URL('vendor/elk-worker.min.js', HERE).href;
    try {
      return startElk(ELK, workerUrl, (url) => new Worker(url));
    } catch (error) {
      throw new Error(`the layout engine could not be started (${error?.message ?? error})`);
    }
  });
  pending = attempt;
  // After a failure, at the start or later in the worker's life, the next layout starts afresh.
  const forget = () => {
    if (pending === attempt) pending = undefined;
  };
  attempt.then((elk) => elk.failed).catch(forget);
  return attempt;
}

/**
 * The geometry for one mode. It comes from the precomputed file at `layoutUrl` when that file was
 * laid out from this very text of soop-map.json, with these settings; otherwise, or when there is
 * no such file, ELK lays the map out in this tab. Rejects, with an Error that reads on its own,
 * only when ELK fails.
 */
export async function layout(model, text, withLabels, layoutUrl = null) {
  if (layoutUrl) {
    const file = await precomputed(layoutUrl);
    const geometry = file?.[withLabels ? 'labels' : 'compact'];
    const current = file?.version === CACHE_VERSION && file.source === hash(text);
    if (current && fits(model, geometry)) return geometry;
  }
  return compute(await loadElk(), model, withLabels);
}

/** Stop ELK's worker, if one was started. A layout still waiting on it rejects. */
export function release() {
  pending?.then((elk) => elk.terminateWorker()).catch(() => {});
  pending = undefined;
}
