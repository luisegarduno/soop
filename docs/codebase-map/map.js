// The codebase map viewer. It mounts on every `.soop-map[data-src]` element: it fetches the map's
// JSON, folds it (graph.js), lays it out with ELK (layout.js), and draws cards as HTML over one SVG
// of edges, all under a single pan-and-zoom transform. No framework and no build step.
//
// After every render it writes what it drew onto the mount element as data- attributes
// (data-state, data-cards, data-overlaps, ...), so a check can read them instead of judging pixels.

import { KINDS, MapError, prepare } from './graph.js';
import { audit, layout, release } from './layout.js';

const HERE = new URL('.', import.meta.url);
const SVG_NS = 'http://www.w3.org/2000/svg';
const LABELS_KEY = 'soop-map:labels';
const ZOOM_MIN = 0.25;
const ZOOM_MAX = 2.5;
const ZOOM_STEP = 1.25; // the - and + buttons
const FIT_PADDING = 32;
const DRAG_THRESHOLD = 4; // px a press must move before it pans, so a click stays a click
const CORNER = 8; // the largest corner radius on an edge
const ARROW = { length: 8, half: 3.5 };

const KIND_NAMES = {
  entry: 'Entry point',
  cron: 'Scheduled job',
  agent: 'Agent',
  model: 'Model',
  tool: 'Tool',
  service: 'Service',
  store: 'Store',
  external: 'External system',
};

// One 24 x 24 stroke glyph per kind, drawn for this project.
const GLYPHS = {
  // bolt
  entry: ['M13 2.5 4.5 13.5H11l-1 8 8.5-11H12l1-8z'],
  // clock
  cron: ['M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z', 'M12 7v5l3.5 2'],
  // spark-face: a face with a spark above it
  agent: [
    'M5 10.5a3 3 0 0 1 3-3h8a3 3 0 0 1 3 3V18a3 3 0 0 1-3 3H8a3 3 0 0 1-3-3z',
    'M9.5 13v1.5',
    'M14.5 13v1.5',
    'M10 17.5c1.2.7 2.8.7 4 0',
    'M12 7.5V5',
    'M12 2.5v.5M10 4h.5M13.5 4h.5',
  ],
  // sparkles
  model: [
    'M10 3.5l1.6 4.4 4.4 1.6-4.4 1.6L10 15.5l-1.6-4.4L4 9.5l4.4-1.6z',
    'M17.5 14l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9z',
  ],
  // wrench
  tool: [
    'M15 3.5a5 5 0 0 0-4.6 6.9L3.8 17a2.2 2.2 0 0 0 3.1 3.1l6.6-6.6A5 5 0 0 0 20.4 9' +
      'l-3 3-3.3-.7-.7-3.3 3-3a5 5 0 0 0-1.4-1.5z',
  ],
  // hexagon
  service: ['M12 2.5l8.2 4.75v9.5L12 21.5l-8.2-4.75v-9.5z', 'M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z'],
  // cylinder
  store: [
    'M4.5 6c0-1.66 3.36-3 7.5-3s7.5 1.34 7.5 3-3.36 3-7.5 3-7.5-1.34-7.5-3z',
    'M4.5 6v12c0 1.66 3.36 3 7.5 3s7.5-1.34 7.5-3V6',
    'M4.5 12c0 1.66 3.36 3 7.5 3s7.5-1.34 7.5-3',
  ],
  // globe
  external: [
    'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z',
    'M3 12h18',
    'M12 3c2.4 2.5 3.6 5.5 3.6 9s-1.2 6.5-3.6 9c-2.4-2.5-3.6-5.5-3.6-9S9.6 5.5 12 3z',
  ],
};

// --- Small DOM helpers ---

/** An HTML element. `text` sets textContent; any other prop is an attribute (true means ""). */
function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  setProps(node, props);
  node.append(...children.filter((child) => child != null));
  return node;
}

/** An SVG element, with the same props as h(). */
function svg(tag, props = {}, ...children) {
  const node = document.createElementNS(SVG_NS, tag);
  setProps(node, props);
  node.append(...children.filter((child) => child != null));
  return node;
}

function setProps(node, props) {
  for (const [key, value] of Object.entries(props)) {
    if (value == null || value === false) continue;
    if (key === 'text') node.textContent = value;
    else node.setAttribute(key, value === true ? '' : String(value));
  }
}

function glyph(kind) {
  const paths = GLYPHS[kind] ?? GLYPHS.service;
  return svg(
    'svg',
    {
      class: 'sm-glyph',
      viewBox: '0 0 24 24',
      fill: 'none',
      stroke: 'currentColor',
      'stroke-width': '1.75',
      'stroke-linecap': 'round',
      'stroke-linejoin': 'round',
      'aria-hidden': 'true',
      focusable: 'false',
    },
    ...paths.map((d) => svg('path', { d })),
  );
}

/** Position an absolutely placed element from a layout box. */
function place(node, box) {
  node.style.left = `${box.x}px`;
  node.style.top = `${box.y}px`;
  node.style.width = `${box.w}px`;
  node.style.height = `${box.h}px`;
}

const num = (value) => String(Math.round(value * 10) / 10);
const clamp = (value, low, high) => Math.min(high, Math.max(low, value));

// --- Edge geometry ---

/** Drop points that repeat the one before them. */
function distinct(points) {
  return points.filter((p, k) => {
    if (k === 0) return true;
    const q = points[k - 1];
    return Math.hypot(p[0] - q[0], p[1] - q[1]) > 0.5;
  });
}

/** An orthogonal route as a path whose corners are rounded to CORNER, or half the shorter side. */
function roundedPath(points) {
  let d = `M${num(points[0][0])} ${num(points[0][1])}`;
  for (let k = 1; k < points.length - 1; k++) {
    const [p, q, r] = [points[k - 1], points[k], points[k + 1]];
    const a = Math.hypot(q[0] - p[0], q[1] - p[1]);
    const b = Math.hypot(r[0] - q[0], r[1] - q[1]);
    const radius = Math.min(CORNER, a / 2, b / 2);
    const before = [q[0] - ((q[0] - p[0]) / a) * radius, q[1] - ((q[1] - p[1]) / a) * radius];
    const after = [q[0] + ((r[0] - q[0]) / b) * radius, q[1] + ((r[1] - q[1]) / b) * radius];
    d += ` L${num(before[0])} ${num(before[1])}`;
    d += ` Q${num(q[0])} ${num(q[1])} ${num(after[0])} ${num(after[1])}`;
  }
  const last = points.at(-1);
  return `${d} L${num(last[0])} ${num(last[1])}`;
}

/** The line, its wide hit path and its arrowhead, for one routed edge. */
function edgeShapes(points) {
  const route = distinct(points);
  if (route.length < 2) return null;
  const tip = route.at(-1);
  const from = route.at(-2);
  const length = Math.hypot(tip[0] - from[0], tip[1] - from[1]);
  const angle = (Math.atan2(tip[1] - from[1], tip[0] - from[0]) * 180) / Math.PI;
  // Stop the line inside the arrowhead, so its square end does not show past the point.
  const back = Math.min(ARROW.length - 1, length / 2);
  const line = route.slice();
  line[line.length - 1] = [
    tip[0] - ((tip[0] - from[0]) / length) * back,
    tip[1] - ((tip[1] - from[1]) / length) * back,
  ];
  const arrow = `M0 0L${-ARROW.length} ${-ARROW.half}L${-ARROW.length} ${ARROW.half}Z`;
  return {
    line: roundedPath(line),
    hit: roundedPath(route),
    arrow,
    transform: `translate(${num(tip[0])} ${num(tip[1])}) rotate(${num(angle)})`,
  };
}

// --- One mounted map ---

class MapView {
  constructor(el) {
    this.el = el;
    this.abort = new AbortController();
    this.signal = this.abort.signal;
    this.destroyed = false;
    this.geometries = {}; // 'labels' | 'compact' -> promise of geometry
    this.geometry = null;
    this.view = { x: 0, y: 0, k: 1 };
    this.moved = false; // the reader has panned or zoomed since the last fit
    this.token = 0; // the latest show(); an older one that finishes late draws nothing
    this.pointers = new Map();
    this.gesture = null;
    this.swallowClick = false;
    this.manifest = {};

    el.querySelector(':scope > .sm-app')?.remove();
    this.fallback = h('div', { class: 'sm-fallback', role: 'alert', hidden: true });
    this.app = h('div', { class: 'sm-app' }, this.fallback);
    el.append(this.app);
    el.dataset.state = 'loading';
    this.start().catch((error) => this.fail(error));
  }

  destroy() {
    this.destroyed = true;
    this.abort.abort();
    this.resize?.disconnect();
    release(); // a layout still running for this page is no longer wanted
  }

  // --- Loading ---

  async start() {
    await this.stylesheet();
    const source = this.el.dataset.src;
    if (!source) throw new MapError('the mount element has no data-src');
    const url = new URL(source, document.baseURI);
    const [text, manifest] = await Promise.all([this.fetchText(url), this.fetchManifest()]);
    if (this.destroyed) return;
    let doc;
    try {
      doc = JSON.parse(text);
    } catch (error) {
      throw new MapError(`${source} is not valid JSON (${error.message})`);
    }
    this.text = text;
    this.manifest = manifest;
    this.model = prepare(doc);
    this.labels = this.initialLabels();
    this.build();
    await this.show();
    if (!this.destroyed) this.layOutTheOtherMode();
  }

  /** Wait for the stylesheet linked inside the mount, so the first fit measures a styled stage. */
  stylesheet() {
    const link = this.el.querySelector('link[rel~="stylesheet"]');
    if (!link || link.sheet) return Promise.resolve();
    return new Promise((resolve) => {
      link.addEventListener('load', resolve, { once: true, signal: this.signal });
      link.addEventListener('error', resolve, { once: true, signal: this.signal });
      setTimeout(resolve, 3000); // it may have failed before anyone listened
    });
  }

  async fetchText(url) {
    let response;
    try {
      response = await fetch(url, { signal: this.signal });
    } catch (error) {
      if (this.destroyed) throw error;
      throw new MapError(`${url.pathname} could not be fetched`);
    }
    if (!response.ok) {
      throw new MapError(`${url.pathname} could not be loaded (HTTP ${response.status})`);
    }
    return response.text();
  }

  /** Which domains have a logo. A missing or broken manifest means no logos, not an error. */
  async fetchManifest() {
    try {
      const response = await fetch(new URL('icons/manifest.json', HERE), { signal: this.signal });
      if (!response.ok) return {};
      const manifest = await response.json();
      return manifest && typeof manifest === 'object' && !Array.isArray(manifest) ? manifest : {};
    } catch {
      return {};
    }
  }

  initialLabels() {
    try {
      const stored = localStorage.getItem(LABELS_KEY);
      if (stored === 'on' || stored === 'off') return stored === 'on';
    } catch {} // no storage: fall through to the page's default
    return ['on', 'true'].includes(this.el.dataset.labels);
  }

  /** The geometry for one mode. Each mode is laid out at most once per mount. */
  geometryFor(withLabels) {
    const key = withLabels ? 'labels' : 'compact';
    this.geometries[key] ??= layout(this.model, this.text, withLabels).catch((error) => {
      delete this.geometries[key];
      throw error;
    });
    return this.geometries[key];
  }

  /** When the page is idle, lay out the other mode too, so the toggle is instant; then stop ELK. */
  layOutTheOtherMode() {
    const run = () => {
      if (this.destroyed) return;
      Promise.all([this.geometryFor(true), this.geometryFor(false)]).then(
        () => this.destroyed || release(),
        () => {}, // the toggle will try again, and report a failure then
      );
    };
    if (window.requestIdleCallback) {
      const handle = requestIdleCallback(run, { timeout: 2000 });
      this.signal.addEventListener('abort', () => cancelIdleCallback(handle));
    } else {
      const handle = setTimeout(run, 300);
      this.signal.addEventListener('abort', () => clearTimeout(handle));
    }
  }

  async show() {
    const token = ++this.token;
    const withLabels = this.labels;
    this.labelsButton.setAttribute('aria-pressed', String(withLabels));
    this.stage.setAttribute('aria-busy', 'true');
    const geometry = await this.geometryFor(withLabels);
    if (this.destroyed || token !== this.token) return;
    this.render(geometry, withLabels);
    this.stage.removeAttribute('aria-busy');
    this.status.hidden = true;
    this.fit();
    this.el.dataset.state = 'ready';
  }

  fail(error) {
    if (this.destroyed) return;
    console.error('soop-map:', error);
    const message = error instanceof MapError ? error.message : error?.message || String(error);
    this.el.dataset.state = 'error';
    const text = `The map could not be drawn: ${message}`;
    this.fallback.replaceChildren(h('p', { class: 'sm-error', text }));
    this.fallback.hidden = false;
  }

  // --- The page around the canvas ---

  build() {
    this.app.insertBefore(this.header(), this.fallback);
    this.app.insertBefore(this.toolbar(), this.fallback);
    this.app.insertBefore(this.stageElement(), this.fallback);
    this.wire();
  }

  /** A tile showing a domain's logo when the manifest has one, otherwise the kind's glyph. */
  icon(domain, kind, className) {
    const tile = h('span', { class: className, 'data-kind': kind, 'aria-hidden': 'true' });
    const file = domain && Object.hasOwn(this.manifest, domain) ? this.manifest[domain] : null;
    if (typeof file === 'string' && /^[\w.-]+\.(svg|png)$/.test(file)) {
      const logo = h('span', { class: 'sm-logo' });
      const image = `url("${new URL(`icons/${file}`, HERE).href}")`;
      logo.style.setProperty('-webkit-mask-image', image);
      logo.style.setProperty('mask-image', image);
      tile.append(logo);
    } else {
      tile.append(glyph(kind));
    }
    return tile;
  }

  header() {
    const { doc, nodes } = this.model;
    const project = doc.project ?? {};
    const title = h(
      'div',
      { class: 'sm-title' },
      h('span', { class: 'sm-name', text: project.name ?? '' }),
      project.tagline ? h('span', { class: 'sm-tagline', text: project.tagline }) : null,
      project.date
        ? h(
            'span',
            { class: 'sm-date' },
            'Mapped on ',
            h('time', { datetime: project.date, text: project.date }),
          )
        : null,
    );
    const tiles = [
      ['agents', 'Agents'],
      ['models', 'Models'],
      ['tools', 'Tools'],
      ['integrations', 'Integrations'],
    ]
      .filter(([key]) => Number.isFinite(doc.stats?.[key]))
      .map(([key, name]) =>
        h(
          'div',
          { class: 'sm-stat' },
          h('dt', { text: name }),
          h('dd', { text: String(doc.stats[key]) }),
        ),
      );
    const rows = [
      ['topModels', 'Top models', 'model'],
      ['topTools', 'Top tools', 'tool'],
      ['topIntegrations', 'Integrations', 'external'],
    ]
      .filter(([key]) => Array.isArray(doc[key]) && doc[key].length)
      .map(([key, name, fallbackKind]) =>
        h(
          'div',
          { class: 'sm-top' },
          h('span', { class: 'sm-top-name', text: name }),
          h(
            'ul',
            { class: 'sm-top-chips' },
            ...doc[key].map((entry) => {
              const kind = nodes.get(entry.id)?.kind ?? fallbackKind;
              return h(
                'li',
                { class: 'sm-hchip', 'data-id': entry.id, 'data-kind': kind },
                this.icon(entry.domain, kind, 'sm-chip-icon'),
                h('span', { class: 'sm-chip-label', text: entry.label }),
              );
            }),
          ),
        ),
      );
    return h(
      'header',
      { class: 'sm-header' },
      h(
        'div',
        { class: 'sm-head' },
        title,
        tiles.length ? h('dl', { class: 'sm-stats' }, ...tiles) : null,
      ),
      rows.length ? h('div', { class: 'sm-tops' }, ...rows) : null,
    );
  }

  toolbar() {
    const { cards, chips, nodes } = this.model;
    this.search = h('input', {
      class: 'sm-search',
      type: 'search',
      placeholder: 'Search the map',
      'aria-label': 'Search the map',
      autocomplete: 'off',
      spellcheck: 'false',
    });
    const button = (className, text, props = {}) =>
      h('button', { class: `sm-button ${className}`, type: 'button', text, ...props });
    this.labelsButton = button('sm-labels', 'Labels', { 'aria-pressed': 'false' });
    this.zoomOut = button('sm-zoom-out', '−', { 'aria-label': 'Zoom out' });
    this.zoomText = h('span', { class: 'sm-zoom', 'aria-live': 'off', text: '100%' });
    this.zoomIn = button('sm-zoom-in', '+', { 'aria-label': 'Zoom in' });
    this.fitButton = button('sm-fit', 'Fit');

    const cardKinds = new Set(cards.map((card) => card.kind));
    const chipKinds = new Set([...chips.values()].flat().map((chip) => nodes.get(chip.id).kind));
    const legend = h(
      'ul',
      { class: 'sm-legend', 'aria-label': 'Legend' },
      ...KINDS.filter((kind) => cardKinds.has(kind)).map((kind) =>
        h(
          'li',
          { class: 'sm-legend-kind', 'data-kind': kind },
          this.icon(null, kind, 'sm-legend-tile'),
          h('span', { text: KIND_NAMES[kind] ?? kind }),
        ),
      ),
      ...['model', 'tool']
        .filter((kind) => chipKinds.has(kind))
        .map((kind) =>
          h(
            'li',
            { class: 'sm-legend-chip', 'data-kind': kind },
            h(
              'span',
              { class: 'sm-legend-swatch' },
              this.icon(null, kind, 'sm-chip-icon'),
              h('span', { text: KIND_NAMES[kind] }),
            ),
          ),
        ),
    );
    return h(
      'div',
      { class: 'sm-toolbar' },
      this.search,
      h(
        'div',
        { class: 'sm-controls', role: 'group', 'aria-label': 'View' },
        this.labelsButton,
        this.zoomOut,
        this.zoomText,
        this.zoomIn,
        this.fitButton,
      ),
      legend,
    );
  }

  stageElement() {
    const name = this.model.doc.project?.name ?? 'the project';
    this.world = h('div', { class: 'sm-world' });
    this.panel = h('aside', { class: 'sm-panel', 'aria-label': 'Details', hidden: true });
    this.status = h('p', { class: 'sm-status', text: 'Laying out the map…' });
    this.stage = h(
      'div',
      {
        class: 'sm-stage',
        tabindex: '0',
        role: 'group',
        'aria-roledescription': 'map',
        'aria-label': `Map of ${name}. Drag to pan, scroll to zoom.`,
      },
      this.world,
      this.status,
      this.panel,
    );
    return this.stage;
  }

  // --- Drawing ---

  render(geometry, withLabels) {
    const { model } = this;
    this.geometry = geometry;
    this.world.style.width = `${geometry.width}px`;
    this.world.style.height = `${geometry.height}px`;

    const groups = geometry.groups.map((box) => {
      const name = h('span', { class: 'sm-group-name', text: box.name });
      const group = h('div', { class: 'sm-group', 'data-group': box.name }, name);
      place(group, box);
      return group;
    });
    const cards = geometry.cards.map((box) => this.card(box));
    const pills = geometry.labels.map((box) => {
      const edge = model.edges[box.i];
      const text = edge.label ?? '';
      const pill = h('span', { class: 'sm-pill', 'data-i': box.i, text, title: text });
      place(pill, box);
      pill.style.lineHeight = `${Math.max(0, box.h - 2)}px`;
      return pill;
    });
    this.world.replaceChildren(...groups, this.wires(geometry), ...cards, ...pills);

    const el = this.el;
    el.dataset.cards = String(cards.length);
    el.dataset.groups = String(groups.length);
    el.dataset.edges = String(geometry.edges.length);
    el.dataset.labels = withLabels ? 'on' : 'off';
    el.dataset.pills = String(pills.length);
    el.dataset.overlaps = String(audit(model, geometry));
    el.dataset.canvas = `${Math.round(geometry.width)}x${Math.round(geometry.height)}`;
  }

  wires(geometry) {
    const { model } = this;
    const name = model.doc.project?.name ?? 'the project';
    const desc =
      `${geometry.cards.length} parts in ${geometry.groups.length} groups, ` +
      `joined by ${geometry.edges.length} connections.`;
    const root = svg(
      'svg',
      {
        class: 'sm-wires',
        width: num(geometry.width),
        height: num(geometry.height),
        viewBox: `0 0 ${num(geometry.width)} ${num(geometry.height)}`,
      },
      svg('title', { text: `Map of ${name}` }),
      svg('desc', { text: desc }),
    );
    for (const { i, points } of geometry.edges) {
      const shapes = edgeShapes(points);
      if (!shapes) continue;
      const edge = model.edges[i];
      root.append(
        svg(
          'g',
          {
            class: 'sm-edge',
            'data-i': i,
            'data-from': edge.from,
            'data-to': edge.to,
            'data-kind': edge.kind,
          },
          svg('path', { class: 'sm-line', d: shapes.line }),
          svg('path', { class: 'sm-hit', d: shapes.hit }),
          svg('path', { class: 'sm-arrow', d: shapes.arrow, transform: shapes.transform }),
        ),
      );
    }
    return root;
  }

  card(box) {
    const node = this.model.nodes.get(box.id);
    const chips = this.model.chips.get(box.id) ?? [];
    const kind = (KIND_NAMES[node.kind] ?? node.kind).toLowerCase();
    const main = h(
      'button',
      {
        class: 'sm-card-main',
        type: 'button',
        'aria-label': [node.label, kind, node.sub].filter(Boolean).join(', '),
      },
      this.icon(node.domain, node.kind, 'sm-tile'),
      h(
        'span',
        { class: 'sm-text' },
        h('span', { class: 'sm-label', text: node.label }),
        node.sub ? h('span', { class: 'sm-sub', text: node.sub }) : null,
      ),
    );
    const card = h('div', { class: 'sm-card', 'data-id': node.id, 'data-kind': node.kind }, main);
    if (chips.length) {
      const items = chips.map((chip) => h('li', {}, this.chip(chip)));
      card.append(h('ul', { class: 'sm-chips' }, ...items));
    }
    place(card, box);
    return card;
  }

  chip(chip) {
    const node = this.model.nodes.get(chip.id);
    const kind = (KIND_NAMES[node.kind] ?? node.kind).toLowerCase();
    return h(
      'button',
      {
        class: 'sm-chip',
        type: 'button',
        'data-id': node.id,
        'data-kind': node.kind,
        'aria-label': `${node.label}, ${kind}`,
      },
      this.icon(node.domain, node.kind, 'sm-chip-icon'),
      h('span', { class: 'sm-chip-label', text: node.label }),
    );
  }

  // --- Pan, zoom and fit ---

  wire() {
    const { stage, signal } = this;
    this.labelsButton.addEventListener(
      'click',
      () => {
        this.labels = !this.labels;
        try {
          localStorage.setItem(LABELS_KEY, this.labels ? 'on' : 'off');
        } catch {}
        this.show().catch((error) => this.fail(error));
      },
      { signal },
    );
    const zoomBy = (factor) => () => this.zoomAt(this.centre(), this.view.k * factor);
    this.zoomOut.addEventListener('click', zoomBy(1 / ZOOM_STEP), { signal });
    this.zoomIn.addEventListener('click', zoomBy(ZOOM_STEP), { signal });
    this.fitButton.addEventListener('click', () => this.fit(), { signal });

    stage.addEventListener('wheel', (event) => this.onWheel(event), { passive: false, signal });
    stage.addEventListener('pointerdown', (event) => this.onPointerDown(event), { signal });
    stage.addEventListener('pointermove', (event) => this.onPointerMove(event), { signal });
    stage.addEventListener('pointerup', (event) => this.onPointerEnd(event), { signal });
    stage.addEventListener('pointercancel', (event) => this.onPointerEnd(event), { signal });
    // A press that turned into a drag must not also click the card it started on.
    stage.addEventListener(
      'click',
      (event) => {
        if (!this.swallowClick) return;
        this.swallowClick = false;
        event.preventDefault();
        event.stopPropagation();
      },
      { capture: true, signal },
    );
    this.resize = new ResizeObserver(() => {
      if (this.geometry && !this.moved) this.fit();
    });
    this.resize.observe(stage);
  }

  /** A pointer's position in stage coordinates. */
  point(event) {
    const rect = this.stage.getBoundingClientRect();
    return { x: event.clientX - rect.left, y: event.clientY - rect.top };
  }

  centre() {
    return { x: this.stage.clientWidth / 2, y: this.stage.clientHeight / 2 };
  }

  /** The scale at which the whole map fits, never above 1. */
  fitScale() {
    const { width, height } = this.geometry;
    const w = this.stage.clientWidth - 2 * FIT_PADDING;
    const h = this.stage.clientHeight - 2 * FIT_PADDING;
    return Math.max(0.01, Math.min(1, w / width, h / height));
  }

  /** The lowest zoom: 0.25, or lower when that is what it takes to see the whole map. */
  minZoom() {
    return Math.min(ZOOM_MIN, this.fitScale());
  }

  fit() {
    if (!this.geometry || !this.stage.clientWidth || !this.stage.clientHeight) return;
    const k = this.fitScale();
    this.view = {
      k,
      x: (this.stage.clientWidth - this.geometry.width * k) / 2,
      y: (this.stage.clientHeight - this.geometry.height * k) / 2,
    };
    this.moved = false;
    this.apply();
  }

  zoomAt(at, scale) {
    if (!this.geometry) return;
    const k = clamp(scale, this.minZoom(), ZOOM_MAX);
    const { x, y, k: old } = this.view;
    this.view = { k, x: at.x - ((at.x - x) * k) / old, y: at.y - ((at.y - y) * k) / old };
    this.moved = true;
    this.apply();
  }

  apply() {
    const { x, y, k } = this.view;
    this.world.style.transform = `translate(${num(x)}px, ${num(y)}px) scale(${k})`;
    this.zoomText.textContent = `${Math.round(k * 100)}%`;
    this.zoomOut.disabled = k <= this.minZoom() + 1e-6;
    this.zoomIn.disabled = k >= ZOOM_MAX - 1e-6;
  }

  onWheel(event) {
    if (!this.geometry) return;
    event.preventDefault(); // the map, not the page, takes the wheel
    let delta = event.deltaY;
    if (event.deltaMode === 1) delta *= 16; // lines
    else if (event.deltaMode === 2) delta *= this.stage.clientHeight; // pages
    // A trackpad pinch arrives as a wheel event with ctrlKey and small deltas, so it zooms faster.
    const factor = Math.exp(-delta * (event.ctrlKey ? 0.01 : 0.0015));
    this.zoomAt(this.point(event), this.view.k * factor);
  }

  onPointerDown(event) {
    if (!this.geometry) return;
    if (event.pointerType === 'mouse' && event.button !== 0) return;
    if (event.target.closest('.sm-panel')) return;
    this.pointers.set(event.pointerId, this.point(event));
    if (this.pointers.size === 1) {
      const start = this.point(event);
      this.gesture = { kind: 'press', id: event.pointerId, start, view: { ...this.view } };
    } else if (this.pointers.size === 2) {
      for (const id of this.pointers.keys()) this.capture(id);
      this.gesture = this.pinchStart();
    }
  }

  pinchStart() {
    const [a, b] = [...this.pointers.values()];
    return {
      kind: 'pinch',
      distance: Math.max(1, Math.hypot(a.x - b.x, a.y - b.y)),
      mid: { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 },
      view: { ...this.view },
    };
  }

  capture(id) {
    try {
      this.stage.setPointerCapture(id);
    } catch {} // the pointer is already gone
  }

  onPointerMove(event) {
    if (!this.pointers.has(event.pointerId) || !this.gesture) return;
    const at = this.point(event);
    this.pointers.set(event.pointerId, at);
    const gesture = this.gesture;
    if (gesture.kind === 'pinch') {
      const [a, b] = [...this.pointers.values()];
      const distance = Math.max(1, Math.hypot(a.x - b.x, a.y - b.y));
      const mid = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
      const k = clamp((gesture.view.k * distance) / gesture.distance, this.minZoom(), ZOOM_MAX);
      // Keep the map point that was under the fingers' first midpoint under their midpoint now.
      const wx = (gesture.mid.x - gesture.view.x) / gesture.view.k;
      const wy = (gesture.mid.y - gesture.view.y) / gesture.view.k;
      this.view = { k, x: mid.x - wx * k, y: mid.y - wy * k };
    } else {
      if (event.pointerId !== gesture.id) return;
      const dx = at.x - gesture.start.x;
      const dy = at.y - gesture.start.y;
      if (gesture.kind === 'press') {
        if (Math.hypot(dx, dy) < DRAG_THRESHOLD) return;
        gesture.kind = 'pan';
        this.capture(event.pointerId);
        this.stage.classList.add('is-panning');
      }
      this.view = { ...this.view, x: gesture.view.x + dx, y: gesture.view.y + dy };
    }
    this.moved = true;
    this.apply();
  }

  onPointerEnd(event) {
    if (!this.pointers.delete(event.pointerId)) return;
    const gesture = this.gesture;
    if (gesture && gesture.kind !== 'press') {
      this.swallowClick = true;
      setTimeout(() => {
        this.swallowClick = false;
      }, 0);
    }
    if (this.pointers.size === 1 && gesture?.kind === 'pinch') {
      // One finger lifted: carry on as a pan with the other, from where it is now.
      const [[id, at]] = this.pointers;
      this.gesture = { kind: 'pan', id, start: at, view: { ...this.view } };
    } else if (this.pointers.size === 2) {
      this.gesture = this.pinchStart();
    } else if (this.pointers.size === 0) {
      this.gesture = null;
      this.stage.classList.remove('is-panning');
    }
  }
}

// --- Mounting ---

const mounted = new Map(); // mount element -> instance

function sync() {
  for (const [el, instance] of mounted) {
    if (!el.isConnected) {
      instance.destroy(); // listeners and observers go with the page
      mounted.delete(el);
    }
  }
  for (const el of document.querySelectorAll('.soop-map[data-src]')) {
    if (!mounted.has(el)) mounted.set(el, new MapView(el));
  }
}

// Material replays the current page to a new subscriber and emits again after every page swap.
if (window.document$?.subscribe) window.document$.subscribe(sync);
else if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', sync);
else sync();
