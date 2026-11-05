// The map's data logic: check the document, fold models and tools into chips, work out a trace.
// No DOM and no imports, so it runs anywhere.

export const KINDS = ['entry', 'cron', 'agent', 'model', 'tool', 'service', 'store', 'external'];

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

/** A short stable hash of the JSON text, for cache keys (FNV-1a, 32 bit). */
export function hash(text) {
  let h = 0x811c9dc5;
  for (let k = 0; k < text.length; k++) h = Math.imul(h ^ text.charCodeAt(k), 0x01000193);
  return (h >>> 0).toString(16).padStart(8, '0');
}
