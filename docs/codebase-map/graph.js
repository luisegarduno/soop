// The map's data logic: check the document, fold models and tools into chips, work out a trace,
// what a header entry lights, and the order a reader meets the drawn cards.
// No DOM and no imports, so it runs anywhere.

export class MapError extends Error {}

/**
 * Check the minimum the viewer needs (ids and edge ends; scripts/validate_map.py checks the rest),
 * then fold every model and tool that something points at into a chip on its callers.
 *
 * Returns { doc, nodes, cards, chips, hosts, edges, groups }:
 *   nodes   Map id -> node, every node in the document
 *   cards   the nodes drawn as cards, in data order
 *   chips   Map card id -> [{ id, kind, label }], models first, then tools, each in edge order;
 *           kind and label are those of the edge that put the chip there
 *   hosts   Map folded node id -> [card id]
 *   edges   card-to-card edges [{ i, from, to, kind, label }]; i is the edge's index in this list
 *   groups  Map group name -> [card id], in data order
 */
export function prepare(doc) {
  const nodes = new Map();
  for (const node of doc?.graph?.nodes ?? []) {
    if (nodes.has(node.id)) throw new MapError(`two nodes share the id "${node.id}"`);
    nodes.set(node.id, node);
  }
  if (!nodes.size) throw new MapError('the map has no nodes');
  const raw = doc.graph.edges ?? [];
  for (const edge of raw) {
    for (const end of [edge.from, edge.to]) {
      if (!nodes.has(end)) throw new MapError(`an edge names a node that does not exist: "${end}"`);
    }
  }

  const foldable = (id) => ['model', 'tool'].includes(nodes.get(id).kind);
  const targets = new Set(raw.map((edge) => edge.to));
  const folded = new Set([...nodes.keys()].filter((id) => foldable(id) && targets.has(id)));

  // The cards a folded node sits on: whatever reaches it, looking through callers that are folded
  // themselves (a model that calls a tool puts both on the card that calls the model).
  const hostsOf = (id) => {
    const hosts = [];
    const seen = new Set([id]);
    for (const queue = [id]; queue.length; ) {
      const at = queue.shift();
      for (const edge of raw) {
        if (edge.to !== at || seen.has(edge.from)) continue;
        seen.add(edge.from);
        if (folded.has(edge.from)) queue.push(edge.from);
        else hosts.push(edge.from);
      }
    }
    return hosts;
  };
  // A model or tool that no card reaches (only other models or tools point at it) stays a card.
  for (let again = true; again; ) {
    again = false;
    for (const id of folded) {
      if (!hostsOf(id).length) {
        folded.delete(id);
        again = true;
      }
    }
  }
  const sourcesOf = (id) => (folded.has(id) ? hostsOf(id) : [id]);

  const chips = new Map();
  const edges = [];
  const seen = new Set();
  const add = (from, to, edge) => {
    const key = `${from}|${to}|${edge.kind ?? ''}`;
    if (from === to || seen.has(key)) return;
    seen.add(key);
    edges.push({ i: edges.length, from, to, kind: edge.kind ?? null, label: edge.label ?? null });
  };
  for (const edge of raw) {
    if (folded.has(edge.to)) {
      for (const host of sourcesOf(edge.from)) {
        const list = chips.get(host) ?? [];
        if (!list.some((chip) => chip.id === edge.to)) {
          list.push({ id: edge.to, kind: edge.kind ?? null, label: edge.label ?? null });
        }
        chips.set(host, list);
      }
    } else if (folded.has(edge.from)) {
      // An edge out of a chip leaves from every card that holds the chip.
      for (const host of sourcesOf(edge.from)) add(host, edge.to, edge);
    } else {
      add(edge.from, edge.to, edge);
    }
  }
  // Models first, then tools. The sort is stable, so each keeps its edge order.
  const rank = (chip) => (nodes.get(chip.id).kind === 'model' ? 0 : 1);
  for (const list of chips.values()) list.sort((a, b) => rank(a) - rank(b));

  const cards = [...nodes.values()].filter((node) => !folded.has(node.id));
  const groups = new Map();
  for (const card of cards) {
    if (card.group) groups.set(card.group, [...(groups.get(card.group) ?? []), card.id]);
  }
  const hosts = new Map([...folded].map((id) => [id, hostsOf(id)]));
  return { doc, nodes, cards, chips, hosts, edges, groups };
}

/**
 * What hovering or clicking a card lights up: the card, everything upstream of it and everything
 * downstream of it, with the edges that lie on those paths. Returns { cards: Set id, edges: Set i }.
 */
export function trace(model, id) {
  const walk = (forward) => {
    const found = new Set([id]);
    for (const queue = [id]; queue.length; ) {
      const at = queue.pop();
      for (const edge of model.edges) {
        const [a, b] = forward ? [edge.from, edge.to] : [edge.to, edge.from];
        if (a === at && !found.has(b)) {
          found.add(b);
          queue.push(b);
        }
      }
    }
    return found;
  };
  const up = walk(false);
  const down = walk(true);
  const within = (set, edge) => set.has(edge.from) && set.has(edge.to);
  const edges = model.edges.filter((edge) => within(up, edge) || within(down, edge));
  return { cards: new Set([...up, ...down]), edges: new Set(edges.map((edge) => edge.i)) };
}

/**
 * What hovering a header entry ({ id, label, domain, nodes }) lights. With `nodes`, exactly those
 * nodes: a card lights itself, and a folded model or tool lights its chip and every card holding
 * it. Without it, the entry's id resolves the same way, and an id that names no node lights every
 * card and chip that shares the entry's domain. Returns { cards: Set id, chips: Set id | null },
 * or null when it lights no card.
 */
export function lights(model, entry) {
  const cards = new Set();
  const chips = new Set();
  const light = (id) => {
    if (model.hosts.has(id)) {
      chips.add(id);
      for (const host of model.hosts.get(id)) cards.add(host);
    } else if (model.nodes.has(id)) {
      cards.add(id); // every node that is not folded is a card
    }
  };
  if (Array.isArray(entry?.nodes)) {
    for (const id of entry.nodes) light(id);
  } else if (model.nodes.has(entry?.id)) {
    light(entry.id);
  } else if (entry?.domain) {
    for (const node of model.nodes.values()) if (node.domain === entry.domain) light(node.id);
  }
  return cards.size ? { cards, chips: chips.size ? chips : null } : null;
}

/**
 * The order a reader meets the drawn cards ({ id, x, y, w, h }), which is their Tab order: column
 * by column from the left, top to bottom within a column. Taken left to right by centre, a card
 * starts a new column when its centre is more than a quarter of the narrower card's width from the
 * one before it. Every card gets one column, so the order is a total one: (column, y, x).
 * Returns the ids in that order.
 */
export function readingOrder(boxes) {
  const items = boxes
    .map((box) => ({ box, cx: box.x + box.w / 2, column: 0 }))
    .sort((a, b) => a.cx - b.cx);
  items.forEach((item, k) => {
    const prev = items[k - 1];
    if (!prev) return;
    const step = item.cx - prev.cx > Math.min(item.box.w, prev.box.w) / 4 ? 1 : 0;
    item.column = prev.column + step;
  });
  items.sort((a, b) => a.column - b.column || a.box.y - b.box.y || a.cx - b.cx);
  return items.map((item) => item.box.id);
}

/** A short stable hash of the JSON text, for cache keys (FNV-1a, 32 bit). */
export function hash(text) {
  let h = 0x811c9dc5;
  for (let k = 0; k < text.length; k++) h = Math.imul(h ^ text.charCodeAt(k), 0x01000193);
  return (h >>> 0).toString(16).padStart(8, '0');
}
