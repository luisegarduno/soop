// The codebase map viewer. It mounts on every `.soop-map[data-src]` element: it fetches the map's
// JSON, folds it (graph.js), lays it out with ELK (layout.js), and draws cards as HTML over one SVG
// of edges, all under a single pan-and-zoom transform. No framework and no build step.
//
// After every render it writes what it drew onto the mount element as data- attributes
// (data-state, data-cards, data-labels-shown, data-overlaps, ...), so a check can read them instead
// of judging pixels. The attributes the page sets are only read: data-src, data-layout, data-repo,
// data-labels (whether Labels starts on, for a reader with no stored choice) and data-mobile-focus.

import { lights, MapError, prepare, readingOrder, trace } from './graph.js';
import { audit, layout, placeTags, release } from './layout.js';
import { codeUrl } from './links.js';

const HERE = new URL('.', import.meta.url);
const SVG_NS = 'http://www.w3.org/2000/svg';
const LABELS_KEY = 'soop-map:labels';
const HASH_PREFIX = '#node=';
const REVEAL_MARGIN = 24; // px a card keeps from the stage's edge when panned into view
const PANEL_GAP = 12; // px the map keeps clear round the open panel
const PILL_GROW = 64; // px a traced pill may grow to each side to fit its kind
const PILL_GAP = 4; // px two traced pills keep between them
// px; on a narrower stage the panel is a bottom sheet, and the first view frames one group.
// map.css has the same width in a container query on the stage.
const WIDE = 768;
const SHEET_ROOM = 120; // px of stage the sheet must leave above it before the map moves up
const SIDE_ROOM = 240; // px of stage the side panel must leave beside it before the map moves left
const TAG_FONT = '600 10px'; // .sm-tag in map.css: weight and size
const TAG_BOX = { pad: 14, slack: 4, h: 16 }; // padding and border, a margin for font swaps, height
const AGENT_SPIN = 8; // s; one turn of an agent card's border (map.css)
const ZOOM_MIN = 0.25;
const ZOOM_MAX = 2.5;
const ZOOM_STEP = 1.25; // the - and + buttons
const FIT_PADDING = 32;
const DRAG_THRESHOLD = 4; // px a press must move before it pans, so a click stays a click
const CORNER = 8; // the largest corner radius on an edge
const ARROW = { length: 8, half: 3.5 };

// The node kinds, in legend order, and the name each goes by. GLYPHS has the same keys, and
// NODE_KINDS in scripts/validate_map.py lists the kinds the data may use.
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
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 'es'}`;

/** The smallest box round these boxes (at least one), as its edges { x0, y0, x1, y1 }. */
function bounds(boxes) {
  return {
    x0: Math.min(...boxes.map((b) => b.x)),
    y0: Math.min(...boxes.map((b) => b.y)),
    x1: Math.max(...boxes.map((b) => b.x + b.w)),
    y1: Math.max(...boxes.map((b) => b.y + b.h)),
  };
}

/** localStorage, where the browser allows it. Where not, a read gives null and a write is lost. */
const store = {
  get(key) {
    try {
      return localStorage.getItem(key);
    } catch {
      return null;
    }
  },
  /** A null value removes the key. */
  set(key, value) {
    try {
      if (value == null) localStorage.removeItem(key);
      else localStorage.setItem(key, value);
    } catch {}
  },
};

let measure; // a 2D canvas context, kept for measuring tag text

/** The width of a kind tag's box for this text, in the page's own font. */
function tagWidth(text, family) {
  measure ??= document.createElement('canvas').getContext('2d');
  let width = text.length * 6.5; // no canvas: a generous guess for 10 px semibold
  if (measure) {
    measure.font = `${TAG_FONT} ${family}`;
    width = measure.measureText(text).width;
  }
  return Math.ceil(width) + TAG_BOX.pad + TAG_BOX.slack;
}

/**
 * How far a traced pill may grow to each side of its box: up to PILL_GROW, less where another
 * pill, a card or a kind tag is level with it. Two pills share the gap between them, so both can
 * grow at once.
 */
function pillRoom(box, labels, cards, tags = []) {
  const room = { left: PILL_GROW, right: PILL_GROW };
  const limit = (other, share) => {
    if (other === box || other.y >= box.y + box.h || other.y + other.h <= box.y) return;
    const side = other.x + other.w / 2 < box.x + box.w / 2 ? 'left' : 'right';
    const gap = side === 'left' ? box.x - (other.x + other.w) : other.x - (box.x + box.w);
    room[side] = Math.max(0, Math.min(room[side], gap * share - PILL_GAP / 2));
  };
  for (const other of labels) limit(other, 0.5);
  for (const other of cards) limit(other, 1);
  for (const other of tags) limit(other, 1);
  return room;
}

let instances = 0; // for ids that must be unique on the page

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
    this.geometry = null; // what is drawn, or null before the first draw
    this.shown = null; // whether what is drawn has labels; this.labels is the mode asked for
    this.view = { x: 0, y: 0, k: 1 };
    this.moved = false; // the reader has panned or zoomed since the last fit
    this.framing = 'first'; // 'first' until the reader asks for the whole map ('all')
    this.token = 0; // the latest show(); an older one that finishes late draws nothing
    this.pointers = new Map();
    this.gesture = null;
    this.swallowClick = false;
    this.manifest = {};
    this.uid = `sm${++instances}`;
    // What is emphasised. Each emphasis is { key, cards: Set id, edges: Set i, chips: Set id | null }.
    this.hover = null; // from the pointer over a card, a legend kind or a header chip
    this.pinned = null; // from the selection; shown whenever nothing is hovered
    this.selection = null; // { id, host }: host is the card a selected chip sits on, else null
    this.hoverEdge = null; // the index of the edge under the pointer
    this.matches = null; // Set of card ids matching the search, or null when the box is empty
    this.matchId = null; // the match Enter last centred
    this.topLights = new Map(); // header chip element -> what hovering it lights, or null

    el.querySelector(':scope > .sm-app')?.remove();
    this.fallback = h('div', { class: 'sm-fallback', hidden: true });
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
    await this.show(); // a Labels toggle before it finishes takes over the first draw
  }

  /** Once the map is first drawn, by whichever show() drew it. */
  afterFirstDraw() {
    this.applyHash();
    window.addEventListener('hashchange', () => this.applyHash(), { signal: this.signal });
    this.layOutTheOtherMode();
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

  /** The reader's stored choice, else the page's default from data-labels. */
  initialLabels() {
    const stored = store.get(LABELS_KEY);
    if (stored === 'on' || stored === 'off') return stored === 'on';
    return ['on', 'true'].includes(this.el.dataset.labels);
  }

  /**
   * The geometry for one mode. layout() also gets the file of precomputed geometry that the
   * mount's data-layout names, if any. Each mode is laid out at most once per mount, unless it
   * fails, when the next call tries again.
   */
  geometryFor(withLabels) {
    const key = withLabels ? 'labels' : 'compact';
    const file = this.el.dataset.layout;
    const layoutUrl = file ? new URL(file, document.baseURI) : null;
    this.geometries[key] ??= layout(this.model, this.text, withLabels, layoutUrl).catch((error) => {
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

  /**
   * Lay out and draw the mode this.labels asks for. Only the latest show() draws or fails: one
   * that a newer show() replaced, or that finishes after destroy(), resolves to false and does
   * nothing. The latest resolves to true once it has drawn, and rejects when its layout fails,
   * leaving whatever was drawn before as it was.
   */
  async show() {
    const token = ++this.token;
    const withLabels = this.labels;
    const latest = () => !this.destroyed && token === this.token;
    this.labelsButton.setAttribute('aria-pressed', String(withLabels));
    this.stage.setAttribute('aria-busy', 'true');
    let geometry;
    try {
      geometry = await this.geometryFor(withLabels);
    } catch (error) {
      if (!latest()) return false; // the newer show() reports for itself
      this.stage.removeAttribute('aria-busy');
      throw error;
    }
    if (!latest()) return false;
    // Rendering replaces every card, so a focused card or chip is found again by its id.
    const focused = document.activeElement;
    const card = this.world.contains(focused) ? focused.closest('.sm-card')?.dataset.id : null;
    const chip = card && focused.closest('.sm-chip')?.dataset.id;
    const first = !this.geometry;
    this.render(geometry, withLabels);
    this.stage.removeAttribute('aria-busy');
    this.status.hidden = true;
    if (first) this.frameFirst();
    else this.fit(); // the Labels toggle: the other layout, seen whole
    if (card) this.focusTarget(card, chip)?.focus({ preventScroll: true });
    this.notice.textContent = ''; // a failed toggle's message, now out of date
    this.fallback.hidden = true;
    this.fallback.replaceChildren();
    this.el.dataset.state = 'ready';
    if (first) this.afterFirstDraw();
    return true;
  }

  /** The error screen, for a map that could not be drawn at all: the reason and the list. */
  fail(error) {
    if (this.destroyed) return;
    console.error('soop-map:', error);
    const message = error instanceof MapError ? error.message : error?.message || String(error);
    this.el.dataset.state = 'error';
    const list = this.fallbackList();
    const reason = String(message).replace(/\.$/, '');
    const text = `The map could not be drawn: ${reason}.${list ? ' The same parts as a list:' : ''}`;
    const alert = h('p', { class: 'sm-error', role: 'alert', text });
    this.fallback.replaceChildren(...[alert, list].filter(Boolean));
    this.fallback.hidden = false;
  }

  /**
   * The list the page shows without JavaScript (written by validate_map.py --emit-fallback), for
   * when the map cannot be drawn. With scripting on, the parser keeps a <noscript>'s markup as
   * text. A page that Material's instant navigation swapped in was parsed with scripting off, so
   * there the markup is already elements. Returns null when the page has no list.
   */
  fallbackList() {
    const noscript = this.el.querySelector(':scope > noscript');
    if (!noscript) return null;
    const markup = noscript.childElementCount ? noscript.innerHTML : noscript.textContent;
    const template = document.createElement('template');
    template.innerHTML = markup;
    const content = template.content;
    for (const unsafe of content.querySelectorAll('script, style, link, iframe, object, embed')) {
      unsafe.remove();
    }
    // Its opening sentence speaks to a reader with no JavaScript; the message above replaces it.
    if (content.firstElementChild?.tagName === 'P') content.firstElementChild.remove();
    if (!content.querySelector('li')) return null;
    return h('div', { class: 'sm-fallback-list' }, content);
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
            ...doc[key].map((entry, index) => {
              const kind = nodes.get(entry.id)?.kind ?? fallbackKind;
              const lit = this.chipSpotlight(entry, `top:${key}:${index}`);
              const item = h(
                'li',
                {
                  class: 'sm-hchip',
                  'data-id': entry.id,
                  'data-kind': kind,
                  'data-domain': entry.domain,
                  'data-lights': lit ? lit.cards.size : 0, // the cards hovering it lights
                },
                this.icon(entry.domain, kind, 'sm-chip-icon'),
                h('span', { class: 'sm-chip-label', text: entry.label }),
              );
              this.topLights.set(item, lit);
              return item;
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
      'aria-describedby': `${this.uid}-count`,
    });
    this.searchCount = h('span', {
      class: 'sm-search-count',
      id: `${this.uid}-count`,
      'aria-live': 'polite',
    });
    const button = (className, text, props = {}) =>
      h('button', { class: `sm-button ${className}`, type: 'button', text, ...props });
    this.labelsButton = button('sm-labels', 'Labels', { 'aria-pressed': 'false' });
    this.zoomOut = button('sm-zoom-out', '−', { 'aria-label': 'Zoom out' });
    this.zoomText = h('span', { class: 'sm-zoom', 'aria-live': 'off', text: '100%' });
    this.zoomIn = button('sm-zoom-in', '+', { 'aria-label': 'Zoom in' });
    this.fitButton = button('sm-fit', 'Fit');
    // Says why a Labels toggle left the map as it was; empty, and so not shown, otherwise.
    this.notice = h('p', { class: 'sm-notice', role: 'alert' });

    const cardKinds = new Set(cards.map((card) => card.kind));
    const chipKinds = new Set([...chips.values()].flat().map((chip) => nodes.get(chip.id).kind));
    const legend = h(
      'ul',
      { class: 'sm-legend', 'aria-label': 'Legend' },
      ...Object.keys(KIND_NAMES)
        .filter((kind) => cardKinds.has(kind))
        .map((kind) =>
          h(
            'li',
            { class: 'sm-legend-kind', 'data-kind': kind },
            this.icon(null, kind, 'sm-legend-tile'),
            h('span', { text: KIND_NAMES[kind] }),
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
    this.legend = legend;
    return h(
      'div',
      { class: 'sm-toolbar' },
      h('div', { class: 'sm-find' }, this.search, this.searchCount),
      h(
        'div',
        { class: 'sm-controls', role: 'group', 'aria-label': 'View' },
        this.labelsButton,
        this.zoomOut,
        this.zoomText,
        this.zoomIn,
        this.fitButton,
      ),
      this.notice,
      legend,
    );
  }

  stageElement() {
    const name = this.model.doc.project?.name ?? 'the project';
    this.world = h('div', { class: 'sm-world' });
    this.panel = h('aside', {
      class: 'sm-panel',
      id: `${this.uid}-panel`,
      role: 'region',
      'aria-label': 'Details',
      tabindex: '-1',
      hidden: true,
    });
    this.tooltip = h('div', { class: 'sm-tooltip', role: 'tooltip', hidden: true });
    this.status = h('p', { class: 'sm-status', text: 'Laying out the map…' });
    this.stage = h(
      'div',
      {
        class: 'sm-stage',
        tabindex: '0',
        role: 'group',
        'aria-roledescription': 'map',
        'aria-label':
          `Map of ${name}. Drag to pan, scroll to zoom. ` +
          'Arrow keys move between parts, Enter shows a part’s details, Escape clears them.',
      },
      this.world,
      this.status,
      this.tooltip,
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

    this.boxes = new Map(geometry.cards.map((box) => [box.id, box]));
    // Cards go into the page in reading order, so Tab moves through them as the map reads.
    this.order = readingOrder(geometry.cards);
    this.groupEls = new Map();
    this.cardEls = new Map();
    this.edgeEls = new Map();
    this.pillEls = new Map();
    this.tagEls = new Map();

    const groups = geometry.groups.map((box) => {
      const name = h('span', { class: 'sm-group-name', text: box.name });
      const group = h('div', { class: 'sm-group', 'data-group': box.name }, name);
      place(group, box);
      this.groupEls.set(box.name, group);
      return group;
    });
    const cards = this.order.map((id) => {
      const card = this.card(this.boxes.get(id));
      this.cardEls.set(id, card);
      return card;
    });
    const fromKind = (edge) => model.nodes.get(edge.from).kind;
    // A traced edge with no pill shows its kind in a small tag on its line. Each tag gets its place
    // now, clear of cards, pills and every other tag, so any set of traced edges reads cleanly. An
    // edge with no room on its line gets no tag; its tooltip and the panel still name its kind.
    const pilled = new Set(geometry.labels.map((box) => box.i));
    const family = getComputedStyle(this.el).fontFamily;
    const sizes = geometry.edges
      .filter(({ i }) => model.edges[i].kind && !pilled.has(i))
      .map(({ i }) => ({ i, w: tagWidth(model.edges[i].kind, family), h: TAG_BOX.h }));
    const placedTags = placeTags(geometry, sizes);
    const tagBoxes = [...placedTags.boxes.values()];
    const pills = geometry.labels.map((box) => {
      const edge = model.edges[box.i];
      const text = edge.label ?? '';
      const pill = h(
        'span',
        {
          class: 'sm-pill',
          'data-i': box.i,
          'data-from-kind': fromKind(edge),
          title: [edge.kind, text].filter(Boolean).join(' · '),
        },
        // Hidden at rest; a traced pill reads "kind · label".
        edge.kind ? h('span', { class: 'sm-pill-kind', text: `${edge.kind} · ` }) : null,
        text,
      );
      place(pill, box);
      pill.style.lineHeight = `${Math.max(0, box.h - 2)}px`;
      const room = pillRoom(box, geometry.labels, geometry.cards, tagBoxes);
      pill.style.setProperty('--sm-pill-w', `${box.w}px`);
      pill.style.setProperty('--sm-pill-l', `${num(room.left)}px`);
      pill.style.setProperty('--sm-pill-r', `${num(room.right)}px`);
      this.pillEls.set(box.i, pill);
      return pill;
    });
    const tags = [...placedTags.boxes].map(([i, box]) => {
      const edge = model.edges[i];
      const tag = h('span', {
        class: 'sm-tag',
        'data-i': i,
        'data-from-kind': fromKind(edge),
        'aria-hidden': 'true',
        text: edge.kind,
      });
      place(tag, box);
      this.tagEls.set(i, tag);
      return tag;
    });
    this.world.replaceChildren(...groups, this.wires(geometry), ...cards, ...pills, ...tags);

    this.shown = withLabels;
    const el = this.el;
    el.dataset.cards = String(cards.length);
    el.dataset.groups = String(groups.length);
    el.dataset.edges = String(geometry.edges.length);
    el.dataset.labelsShown = withLabels ? 'on' : 'off'; // data-labels is the page's input
    el.dataset.pills = String(pills.length);
    el.dataset.overlaps = String(audit(model, geometry));
    el.dataset.tags = String(tags.length);
    el.dataset.tagsHidden = String(placedTags.hidden); // edges with no room on their line for a tag
    el.dataset.canvas = `${Math.round(geometry.width)}x${Math.round(geometry.height)}`;
    this.refresh();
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
        role: 'img',
        'aria-labelledby': `${this.uid}-wires-title`,
        'aria-describedby': `${this.uid}-wires-desc`,
      },
      svg('title', { id: `${this.uid}-wires-title`, text: `Map of ${name}` }),
      svg('desc', { id: `${this.uid}-wires-desc`, text: desc }),
    );
    for (const { i, points } of geometry.edges) {
      const shapes = edgeShapes(points);
      if (!shapes) continue;
      const edge = model.edges[i];
      const g = svg(
        'g',
        {
          class: 'sm-edge',
          'data-i': i,
          'data-from': edge.from,
          'data-to': edge.to,
          'data-kind': edge.kind,
          'data-from-kind': model.nodes.get(edge.from).kind,
        },
        svg('path', { class: 'sm-line', d: shapes.line }),
        svg('path', { class: 'sm-hit', d: shapes.hit }),
        svg('path', { class: 'sm-arrow', d: shapes.arrow, transform: shapes.transform }),
      );
      this.edgeEls.set(i, g);
      root.append(g);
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
    if (node.kind === 'agent') {
      // The moving border starts at a different point of its turn on each agent card.
      const delay = -Math.random() * AGENT_SPIN;
      card.style.setProperty('--sm-spin-delay', `${delay.toFixed(2)}s`);
    }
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
    this.labelsButton.addEventListener('click', () => this.toggleLabels(), { signal });
    this.zoomOut.addEventListener('click', () => this.zoomBy(1 / ZOOM_STEP), { signal });
    this.zoomIn.addEventListener('click', () => this.zoomBy(ZOOM_STEP), { signal });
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
    // While the reader has not moved the view, a resize (a phone turned round) frames it again.
    this.resize = new ResizeObserver(() => {
      if (!this.geometry || this.moved) return;
      if (this.framing === 'first') this.frameFirst();
      else this.fit();
    });
    this.resize.observe(stage);
    this.wireInteraction();
  }

  /**
   * The Labels button and L: draw the other mode and remember the choice. When its layout fails
   * after the map was drawn, the map stays as it is, the button and the stored choice go back, and
   * the toolbar says why. With nothing drawn yet, the failure gets the error screen.
   */
  toggleLabels() {
    const before = store.get(LABELS_KEY);
    const wanted = !this.labels;
    this.labels = wanted;
    store.set(LABELS_KEY, wanted ? 'on' : 'off');
    this.notice.textContent = ''; // cleared first, so a second failure is announced again
    this.show().catch((error) => {
      if (this.destroyed) return;
      if (!this.geometry) {
        this.fail(error);
        return;
      }
      console.error('soop-map:', error);
      this.labels = this.shown;
      this.labelsButton.setAttribute('aria-pressed', String(this.shown));
      store.set(LABELS_KEY, before);
      const reason = String(error?.message || error).replace(/\.$/, '');
      this.notice.textContent = `Labels could not be turned ${wanted ? 'on' : 'off'}: ${reason}.`;
    });
  }

  zoomBy(factor) {
    this.zoomAt(this.centre(), this.view.k * factor);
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

  /** Show the whole map: Fit, F, a Labels toggle, and the first view on a wide stage. */
  fit() {
    if (!this.geometry) return;
    this.framing = 'all';
    this.frame({ x: 0, y: 0, w: this.geometry.width, h: this.geometry.height });
  }

  /**
   * The first view. On a narrow stage it frames the group the mount's data-mobile-focus names, so
   * a phone opens on cards it can read; it shows the whole map when that names no group.
   */
  frameFirst() {
    if (!this.geometry) return;
    const name = this.el.dataset.mobileFocus;
    const group = this.narrow() && name && this.geometry.groups.find((g) => g.name === name);
    if (!group) {
      this.frame({ x: 0, y: 0, w: this.geometry.width, h: this.geometry.height });
      return;
    }
    this.frame(group);
  }

  /** Centre a box (world coordinates) in the stage, as large as fits, never above 1. */
  frame(box) {
    const width = this.stage.clientWidth;
    const height = this.stage.clientHeight;
    if (!width || !height) return;
    const fits = Math.min((width - 2 * FIT_PADDING) / box.w, (height - 2 * FIT_PADDING) / box.h);
    const k = clamp(Math.min(1, fits), this.minZoom(), ZOOM_MAX);
    this.view = {
      k,
      x: (width - box.w * k) / 2 - box.x * k,
      y: (height - box.h * k) / 2 - box.y * k,
    };
    this.moved = false;
    this.apply();
  }

  /** A narrow stage: the panel is a bottom sheet. The container query in map.css agrees. */
  narrow() {
    return this.stage.clientWidth < WIDE;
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
    if (event.target.closest('.sm-panel')) return; // the panel scrolls itself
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
        this.setEdgeHover(null);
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

  // --- Trace, spotlight and search: what is emphasised ---

  wireInteraction() {
    const { stage, world, signal } = this;
    const on = (target, type, handler, options = {}) =>
      target.addEventListener(type, handler, { signal, ...options });

    on(this.app, 'keydown', (event) => this.onKey(event));
    on(stage, 'click', (event) => this.onClick(event));
    on(stage, 'pointerover', (event) => this.onHover(event));
    on(stage, 'pointermove', (event) => this.moveTooltip(event));
    on(stage, 'pointerleave', () => {
      this.setHover(null);
      this.setEdgeHover(null);
    });
    // Focus can scroll a box whose overflow is hidden; the map pans with its transform instead.
    on(stage, 'scroll', () => {
      stage.scrollTop = 0;
      stage.scrollLeft = 0;
    });
    // Tab onto a card off screen pans to it. A click focuses too, and moves the map only when the
    // panel it opens would cover the card (see onClick).
    on(world, 'focusin', (event) => {
      const card = event.target.closest('.sm-card');
      if (card && event.target.matches(':focus-visible')) {
        this.reveal([this.boxes.get(card.dataset.id)]);
      }
    });

    on(this.legend, 'pointerover', (event) => {
      const item = event.target.closest('li[data-kind]');
      if (!item) return this.setHover(null);
      const chip = item.classList.contains('sm-legend-chip');
      this.setHover(this.kindSpotlight(item.dataset.kind, chip));
    });
    on(this.legend, 'pointerleave', () => this.setHover(null));

    const tops = this.app.querySelector('.sm-tops');
    if (tops) {
      on(tops, 'pointerover', (event) => {
        const item = event.target.closest('.sm-hchip');
        this.setHover(item ? (this.topLights.get(item) ?? null) : null);
      });
      on(tops, 'pointerleave', () => this.setHover(null));
    }

    on(this.search, 'input', () => this.onSearch());
  }

  /** A card's trace: the card, everything up- and downstream of it, and the edges between. */
  traceOf(id) {
    const { cards, edges } = trace(this.model, id);
    return { key: `card:${id}`, cards, edges, chips: null };
  }

  /** Cards lit on their own, with no edge: null when there are none. */
  spotlight(key, cards, chips = null) {
    return cards.size ? { key, cards, edges: new Set(), chips } : null;
  }

  /** A legend entry: the cards of a kind, or for "Model" and "Tool" the cards holding such a chip. */
  kindSpotlight(kind, chip) {
    const { model } = this;
    if (!chip) {
      const cards = model.cards.filter((card) => card.kind === kind).map((card) => card.id);
      return this.spotlight(`kind:${kind}`, new Set(cards));
    }
    const ids = [...model.hosts.keys()].filter((id) => model.nodes.get(id).kind === kind);
    const cards = new Set(ids.flatMap((id) => model.hosts.get(id)));
    return this.spotlight(`chips:${kind}`, cards, new Set(ids));
  }

  /**
   * A header entry: the cards and chips lights() finds for it (its `nodes`, else its id, else its
   * domain), lit on their own. `key` tells it from every other entry. Null when it lights no card.
   */
  chipSpotlight(entry, key) {
    const lit = lights(this.model, entry);
    return lit && this.spotlight(key, lit.cards, lit.chips);
  }

  setHover(emphasis) {
    if ((emphasis?.key ?? null) === (this.hover?.key ?? null)) return;
    this.hover = emphasis;
    this.refresh();
  }

  onHover(event) {
    if (!this.geometry || (this.gesture && this.gesture.kind !== 'press')) return;
    const target = event.target;
    if (target.closest('.sm-panel')) {
      this.setHover(null);
      this.setEdgeHover(null);
      return;
    }
    const card = target.closest('.sm-card');
    // Over the card the selection was made on, what is pinned stays in view: for a chip that is
    // the spotlight on the cards holding it, which the card's own trace would otherwise cover.
    const { selection } = this;
    const own = card && selection && card.dataset.id === (selection.host ?? selection.id);
    this.setHover(card && !own ? this.traceOf(card.dataset.id) : null);
    const edge = card ? null : target.closest('.sm-edge');
    this.setEdgeHover(edge ? Number(edge.dataset.i) : null, event);
  }

  /** Highlight one edge and name it in a tooltip: how a label is read in compact mode. */
  setEdgeHover(i, event) {
    if (i === this.hoverEdge) return;
    this.hoverEdge = i;
    if (i == null) {
      this.tooltip.hidden = true;
    } else {
      const edge = this.model.edges[i];
      const name = (id) => this.model.nodes.get(id).label;
      this.tooltip.replaceChildren(
        h('span', {
          class: 'sm-tooltip-kind',
          text: [edge.kind, edge.label].filter(Boolean).join(' · ') || 'connection',
        }),
        h('span', { class: 'sm-tooltip-ends', text: `${name(edge.from)} → ${name(edge.to)}` }),
      );
      this.tooltip.hidden = false;
      if (event) this.moveTooltip(event);
    }
    this.refresh();
  }

  moveTooltip(event) {
    if (this.hoverEdge == null || this.tooltip.hidden) return;
    const at = this.point(event);
    const room = this.stage.clientWidth - this.tooltip.offsetWidth - 8;
    const x = at.x + 14 > room ? at.x - this.tooltip.offsetWidth - 14 : at.x + 14;
    const below = at.y + 18 + this.tooltip.offsetHeight <= this.stage.clientHeight - 8;
    const y = below ? at.y + 18 : at.y - this.tooltip.offsetHeight - 12;
    this.tooltip.style.left = `${Math.max(8, x)}px`;
    this.tooltip.style.top = `${Math.max(8, y)}px`;
  }

  /** Put the current emphasis, selection and search onto the drawn map as classes. */
  refresh() {
    if (!this.cardEls) return;
    const { model, matches, selection } = this;
    const focus = this.hover ?? this.pinned;
    let lit = 0;
    for (const [id, el] of this.cardEls) {
      const on = !focus || focus.cards.has(id);
      if (focus && on) lit++;
      el.classList.toggle('is-dim', !on);
      el.classList.toggle('is-miss', Boolean(matches) && !matches.has(id));
      el.classList.toggle('is-selected', selection?.id === id);
      el.classList.toggle('is-current', this.matchId === id);
      for (const chip of el.querySelectorAll('.sm-chip')) {
        const chipId = chip.dataset.id;
        const picked = focus?.chips?.has(chipId) ?? false;
        chip.classList.toggle('is-lit', picked);
        chip.classList.toggle('is-dim', Boolean(focus?.chips) && on && !picked);
        chip.classList.toggle('is-selected', selection?.id === chipId && selection.host === id);
      }
    }
    for (const [name, el] of this.groupEls) {
      const on = !focus || model.groups.get(name).some((id) => focus.cards.has(id));
      el.classList.toggle('is-dim', !on);
    }
    for (const [i, el] of this.edgeEls) {
      const edge = model.edges[i];
      const on = Boolean(focus?.edges.has(i));
      const miss = Boolean(matches) && !(matches.has(edge.from) && matches.has(edge.to));
      const dim = (Boolean(focus) && !on) || miss;
      el.classList.toggle('is-lit', on);
      el.classList.toggle('is-dim', dim);
      el.classList.toggle('is-hover', this.hoverEdge === i);
      const pill = this.pillEls.get(i);
      pill?.classList.toggle('is-lit', on);
      pill?.classList.toggle('is-dim', dim);
      const tag = this.tagEls.get(i);
      tag?.classList.toggle('is-lit', on);
      tag?.classList.toggle('is-dim', dim); // a traced edge the search fades takes its tag with it
    }
    const data = this.el.dataset;
    if (focus) data.lit = String(lit);
    else delete data.lit;
  }

  // --- Selection and the detail panel ---

  /**
   * Select a card (pin its trace) or a folded model or tool (pin a spotlight on the cards holding
   * it), open the panel and set the URL hash. `host` is the card a chip was picked on. `centre` is
   * 'always' (centre everything the selection lights), 'reveal' (pan only if the card it was picked
   * on is off screen or under the panel) or false. Returns false for an id the map lacks.
   */
  select(id, { host = null, centre = false } = {}) {
    const { model } = this;
    let boxes; // every card the selection lights
    let own; // the one card it was picked on
    if (this.boxes.has(id)) {
      this.selection = { id, host: null };
      this.pinned = this.traceOf(id);
      boxes = own = [this.boxes.get(id)];
    } else if (model.hosts.has(id)) {
      const hosts = model.hosts.get(id);
      this.selection = { id, host: hosts.includes(host) ? host : hosts[0] };
      this.pinned = this.spotlight(`chip:${id}`, new Set(hosts), new Set([id]));
      boxes = hosts.map((card) => this.boxes.get(card));
      own = [this.boxes.get(this.selection.host)];
    } else {
      return false;
    }
    this.hover = null; // a selection shows at once, whatever the pointer is resting on
    const panelHadFocus = this.panel.contains(document.activeElement);
    this.fillPanel();
    if (panelHadFocus) this.panel.focus({ preventScroll: true }); // its buttons were replaced
    this.writeHash(id);
    this.el.dataset.selected = id;
    this.refresh();
    if (centre === 'always') this.centreOn(boxes);
    else if (centre === 'reveal') this.reveal(own);
    return true;
  }

  clearSelection({ restoreFocus = false } = {}) {
    const was = this.selection;
    this.selection = null;
    this.pinned = null;
    this.panel.hidden = true;
    this.panel.replaceChildren();
    delete this.el.dataset.selected;
    this.writeHash(null);
    this.refresh();
    if (restoreFocus && was) {
      const target = this.focusTarget(was.host ?? was.id, was.host ? was.id : null);
      target?.focus({ preventScroll: true });
    }
  }

  /** The button for a card, or for one chip on it. */
  focusTarget(card, chip = null) {
    const el = this.cardEls?.get(card);
    if (!el) return null;
    if (!chip) return el.querySelector('.sm-card-main');
    return el.querySelector(`.sm-chip[data-id="${CSS.escape(chip)}"]`);
  }

  writeHash(id) {
    const hash = id ? HASH_PREFIX + encodeURIComponent(id) : '';
    if (location.hash === hash) return;
    if (!id && !location.hash.startsWith(HASH_PREFIX)) return; // some other anchor: leave it
    // Passing history.state back keeps what Material stores there for scroll restoration.
    history.replaceState(history.state, '', hash || location.pathname + location.search);
  }

  /** On mount and on hashchange: select and centre the node a `#node=` hash names. */
  applyHash() {
    let id = null;
    if (location.hash.startsWith(HASH_PREFIX)) {
      try {
        id = decodeURIComponent(location.hash.slice(HASH_PREFIX.length));
      } catch {} // a malformed hash selects nothing
    }
    if (id && id !== this.selection?.id) this.select(id, { centre: 'always' });
    else if (!id && this.selection) this.clearSelection();
  }

  fillPanel() {
    const { model } = this;
    const { id, host } = this.selection;
    const node = model.nodes.get(id);
    const titleId = `${this.uid}-title`;
    const kindName = KIND_NAMES[node.kind] ?? node.kind;
    const href = codeUrl(this.el.dataset.repo, node.sourceRef);

    const link = (other, meta, props = {}) => {
      const target = model.nodes.get(other);
      return h(
        'li',
        {},
        h(
          'button',
          {
            class: 'sm-panel-link',
            type: 'button',
            'data-select': other,
            'data-kind': target.kind,
            ...props,
          },
          this.icon(target.domain, target.kind, 'sm-chip-icon'),
          h(
            'span',
            { class: 'sm-panel-link-text' },
            h('span', { class: 'sm-panel-link-label', text: target.label }),
            meta ? h('span', { class: 'sm-panel-link-meta', text: meta }) : null,
          ),
        ),
      );
    };
    const meta = (edge) => [edge.kind, edge.label].filter(Boolean).join(' · ');
    const section = (title, items) =>
      items.length
        ? h(
            'section',
            { class: 'sm-panel-section' },
            h('h3', { class: 'sm-panel-heading', text: title }),
            h('ul', { class: 'sm-panel-list' }, ...items),
          )
        : null;

    let sections;
    if (!host) {
      const chips = (model.chips.get(id) ?? []).map((chip) =>
        link(chip.id, meta(chip), { 'data-host': id }),
      );
      const incoming = model.edges.filter((edge) => edge.to === id);
      const outgoing = model.edges.filter((edge) => edge.from === id);
      sections = [
        section('Uses', chips),
        section('Incoming', incoming.map((edge) => link(edge.from, meta(edge)))),
        section('Outgoing', outgoing.map((edge) => link(edge.to, meta(edge)))),
      ];
    } else {
      // A folded node: the cards that hold it, and what it does itself (end_call deletes the room).
      const users = model.hosts.get(id).map((card) => {
        const chip = model.chips.get(card).find((c) => c.id === id);
        return link(card, meta(chip));
      });
      const outgoing = (model.doc.graph.edges ?? []).filter((edge) => edge.from === id);
      sections = [
        section('Used by', users),
        section('Outgoing', outgoing.map((edge) => link(edge.to, meta(edge)))),
      ];
    }

    const parts = [
      h(
        'div',
        { class: 'sm-panel-head' },
        h(
          'span',
          { class: 'sm-panel-kind', 'data-kind': node.kind },
          this.icon(node.domain, node.kind, 'sm-panel-tile'),
          h('span', { text: host ? `${kindName}, shown as a chip` : kindName }),
        ),
        h('button', {
          class: 'sm-panel-close',
          type: 'button',
          'aria-label': 'Close details',
          title: 'Close (Esc)',
          text: '×',
        }),
      ),
      h('h2', { class: 'sm-panel-title', id: titleId, text: node.label }),
      node.sub ? h('p', { class: 'sm-panel-sub', text: node.sub }) : null,
      node.detail ? h('p', { class: 'sm-panel-detail', text: node.detail }) : null,
      href
        ? h(
            'a',
            { class: 'sm-panel-code', href, target: '_blank', rel: 'noopener' },
            h('span', { text: 'View code' }),
            h('span', { class: 'sm-panel-ref', text: node.sourceRef }),
          )
        : null,
      ...sections,
    ];
    // replaceChildren() writes a null as the text "null", so the parts a node lacks are dropped.
    this.panel.replaceChildren(...parts.filter(Boolean));
    this.panel.removeAttribute('aria-label');
    this.panel.setAttribute('aria-labelledby', titleId);
    this.panel.scrollTop = 0;
    this.panel.hidden = false;
  }

  onClick(event) {
    if (!this.geometry) return;
    const target = event.target;
    if (target.closest('.sm-panel')) {
      const pick = target.closest('[data-select]');
      if (pick) this.select(pick.dataset.select, { host: pick.dataset.host, centre: 'reveal' });
      else if (target.closest('.sm-panel-close')) this.clearSelection({ restoreFocus: true });
      return;
    }
    const chip = target.closest('.sm-chip');
    const card = target.closest('.sm-card');
    // 'reveal': the panel opens over the right of the stage, and must not hide the card it describes.
    if (chip) this.select(chip.dataset.id, { host: card.dataset.id, centre: 'reveal' });
    else if (card) this.select(card.dataset.id, { centre: 'reveal' });
    else if (this.selection) this.clearSelection(); // empty canvas; a drag never gets here
  }

  // --- Moving the view to a part ---

  /**
   * The part of the stage the map shows through. With the panel open that is the part beside it
   * on a wide stage, and the part above it when it is a bottom sheet. A panel that would leave
   * too little room is ignored.
   */
  visibleArea() {
    const area = { left: 0, top: 0, right: this.stage.clientWidth, bottom: this.stage.clientHeight };
    const panel = this.panelBox();
    if (panel?.sheet && panel.top > SHEET_ROOM) area.bottom = panel.top;
    else if (panel && !panel.sheet && panel.left > SIDE_ROOM) area.right = panel.left;
    return area;
  }

  /**
   * The open panel's box on the stage, gap included, or null when it is closed. `sheet` is true
   * on a narrow stage, where the panel spans the bottom of the stage instead of its right side.
   */
  panelBox() {
    if (this.panel.hidden) return null;
    const { offsetLeft, offsetTop, offsetWidth, offsetHeight } = this.panel;
    return {
      sheet: this.narrow(),
      left: offsetLeft - PANEL_GAP,
      top: offsetTop - PANEL_GAP,
      right: offsetLeft + offsetWidth + PANEL_GAP,
      bottom: offsetTop + offsetHeight + PANEL_GAP,
    };
  }

  /**
   * Centre these boxes (world coordinates) in the visible area, at the current zoom. With `shrink`
   * the zoom also drops, as far as the lowest zoom allows, until they fit inside that area.
   */
  centreOn(boxes, { shrink = false } = {}) {
    boxes = boxes.filter(Boolean);
    if (!boxes.length || !this.geometry) return;
    const { x0, y0, x1, y1 } = bounds(boxes);
    const area = this.visibleArea();
    let { k } = this.view;
    if (shrink) {
      const room = 2 * REVEAL_MARGIN;
      const fits = Math.min(
        (area.right - area.left - room) / (x1 - x0),
        (area.bottom - area.top - room) / (y1 - y0),
      );
      k = clamp(Math.min(k, fits), this.minZoom(), ZOOM_MAX);
    }
    this.view = {
      k,
      x: (area.left + area.right) / 2 - ((x0 + x1) / 2) * k,
      y: (area.top + area.bottom) / 2 - ((y0 + y1) / 2) * k,
    };
    this.moved = true;
    this.apply();
  }

  /**
   * Pan as little as it takes to bring these boxes wholly into view: inside the stage, and out from
   * under the panel. Nothing moves when they already are. A box under the side panel moves left;
   * a box under the bottom sheet moves up. Boxes with no room for that are centred, and under the
   * sheet the zoom drops until they fit above it.
   */
  reveal(boxes) {
    boxes = boxes.filter(Boolean);
    if (!boxes.length || !this.geometry) return;
    const { x, y, k } = this.view;
    const { x0, y0, x1, y1 } = bounds(boxes);
    const [left, top, right, bottom] = [x + x0 * k, y + y0 * k, x + x1 * k, y + y1 * k];
    const margin = REVEAL_MARGIN;
    const panel = this.panelBox();
    const sheet = panel?.sheet ? panel : null;
    // The sheet covers the bottom of the stage, so the boxes must fit above it.
    const width = this.stage.clientWidth;
    const height = sheet ? this.visibleArea().bottom : this.stage.clientHeight;
    if (right - left > width - 2 * margin || bottom - top > height - 2 * margin) {
      this.centreOn(boxes, { shrink: Boolean(sheet) });
      return;
    }
    let dx = left < margin ? margin - left : Math.min(0, width - margin - right);
    const dy = top < margin ? margin - top : Math.min(0, height - margin - bottom);
    // The side panel sits at the stage's right edge, so a box under it moves out to its left.
    const side = panel && !panel.sheet ? panel : null;
    if (side && right + dx > side.left && bottom + dy > side.top && top + dy < side.bottom) {
      dx = side.left - right;
      if (left + dx < margin) {
        this.centreOn(boxes);
        return;
      }
    }
    if (!dx && !dy) return;
    this.view = { k, x: x + dx, y: y + dy };
    this.moved = true;
    this.apply();
  }

  // --- Search ---

  onSearch() {
    const { model } = this;
    const query = this.search.value.trim().toLowerCase();
    this.matchId = null;
    if (!query) {
      this.matches = null;
      this.searchCount.textContent = '';
      delete this.el.dataset.matches;
    } else {
      const names = (card) => [
        card.label,
        ...(model.chips.get(card.id) ?? []).map((chip) => model.nodes.get(chip.id).label),
      ];
      const hits = model.cards.filter((card) =>
        names(card).some((name) => name?.toLowerCase().includes(query)),
      );
      this.matches = new Set(hits.map((card) => card.id));
      this.searchCount.textContent = hits.length ? plural(hits.length, 'match') : 'No match';
      this.el.dataset.matches = String(hits.length);
    }
    this.refresh();
  }

  /** Enter in the search box: centre the next match in reading order, starting with the first. */
  nextMatch() {
    if (!this.matches?.size) return;
    const list = this.order.filter((id) => this.matches.has(id));
    const at = list.indexOf(this.matchId);
    this.matchId = list[(at + 1) % list.length];
    this.searchCount.textContent = `${list.indexOf(this.matchId) + 1} of ${list.length}`;
    this.refresh();
    this.centreOn([this.boxes.get(this.matchId)]);
  }

  // --- Keyboard ---

  onKey(event) {
    if (event.ctrlKey || event.metaKey) return;
    // Material's shortcuts listen on window; while focus is in the map, its keys are the map's.
    event.stopPropagation();
    if (!this.geometry) return;
    const key = event.key ?? '';
    if (event.target === this.search) {
      if (key === 'Enter') {
        event.preventDefault();
        this.nextMatch();
      } else if (key === 'Escape') {
        event.preventDefault();
        this.search.value = '';
        this.onSearch();
        this.stage.focus({ preventScroll: true });
      }
      return;
    }
    if (event.altKey) return;
    let handled = true;
    if (key === '/') {
      this.search.focus();
      this.search.select();
    } else if (key === 'f' || key === 'F') {
      this.fit();
    } else if (key === 'l' || key === 'L') {
      this.toggleLabels();
    } else if (key === '+' || key === '=') {
      this.zoomBy(ZOOM_STEP);
    } else if (key === '-' || key === '_') {
      this.zoomBy(1 / ZOOM_STEP);
    } else if (key.startsWith('Arrow')) {
      handled = this.moveFocus(key.slice(5).toLowerCase());
    } else if (key === 'Escape') {
      if (this.selection) this.clearSelection({ restoreFocus: true });
      else handled = false;
    } else {
      handled = false;
    }
    if (handled) event.preventDefault();
  }

  /** Arrow keys: focus the nearest card in that direction, or the card nearest the middle. */
  moveFocus(direction) {
    const active = document.activeElement;
    const card = this.world.contains(active) ? active.closest('.sm-card') : null;
    if (!card && active !== this.stage) return false;
    const centre = (b) => [b.x + b.w / 2, b.y + b.h / 2];
    let from;
    if (card) {
      from = centre(this.boxes.get(card.dataset.id));
    } else {
      const area = this.visibleArea();
      const { x, y, k } = this.view;
      from = [((area.left + area.right) / 2 - x) / k, ((area.top + area.bottom) / 2 - y) / k];
    }
    const axis = { left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1] }[direction];
    let best = null;
    let score = Infinity;
    for (const [id, box] of this.boxes) {
      if (card && id === card.dataset.id) continue;
      const [cx, cy] = centre(box);
      const dx = cx - from[0];
      const dy = cy - from[1];
      let s;
      if (card) {
        const along = dx * axis[0] + dy * axis[1];
        const across = Math.abs(dx * axis[1] - dy * axis[0]);
        if (along <= 1) continue;
        s = along + 2 * across;
      } else {
        s = Math.hypot(dx, dy);
      }
      if (s < score) [score, best] = [s, id];
    }
    if (!best) return Boolean(card); // at the edge of the map: stay put, but keep the key
    this.focusTarget(best)?.focus({ preventScroll: true });
    this.reveal([this.boxes.get(best)]);
    return true;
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
