// Lays the codebase map out ahead of time, so a visitor's browser does not have to run ELK.
//
//   node scripts/layout_map.mjs          Reads docs/codebase-map/soop-map.json, lays it out in both
//                                        modes with the vendored ELK and writes
//                                        docs/codebase-map/soop-map.layout.json.
//   node scripts/layout_map.mjs --check  Writes nothing. Exits 1, saying why, when the committed
//                                        file differs from a fresh layout. CI runs this.
//
// Run it after any change to soop-map.json, layout.js, graph.js's prepare() or the vendored ELK.
// The file is { version, source, labels, compact }: CACHE_VERSION from layout.js, hash() of the
// JSON text, and each mode's geometry from compute(). The viewer draws from it only while version
// and source match; otherwise it lays the map out in the browser. Every number is rounded to 2
// decimals, so the file comes out the same on any Node. No dependencies: in Node, the vendored
// elk-worker.min.js exports a stand-in Worker that runs ELK in this process.

import { readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import { hash, prepare } from '../docs/codebase-map/graph.js';
import { CACHE_VERSION, audit, compute, startElk } from '../docs/codebase-map/layout.js';

const MAP_DIR = new URL('../docs/codebase-map/', import.meta.url);
export const MAP_PATH = fileURLToPath(new URL('soop-map.json', MAP_DIR));
export const LAYOUT_PATH = fileURLToPath(new URL('soop-map.layout.json', MAP_DIR));
const ROOT = fileURLToPath(new URL('..', import.meta.url));

const require = createRequire(import.meta.url);

/** An ELK that runs in this process, guarded as in the browser. */
export function nodeElk() {
  const ELK = require('../docs/codebase-map/vendor/elk-api.js');
  const { Worker } = require('../docs/codebase-map/vendor/elk-worker.min.js');
  return startElk(ELK, 'elk-worker.min.js', (url) => new Worker(url));
}

/** The layout file's contents for this text of soop-map.json, both modes laid out. */
export async function layOut(text) {
  const model = prepare(JSON.parse(text));
  const elk = nodeElk();
  try {
    const labels = await compute(elk, model, true);
    const compact = await compute(elk, model, false);
    return { model, file: { version: CACHE_VERSION, source: hash(text), labels, compact } };
  } finally {
    elk.terminateWorker();
  }
}

const round = (key, value) => (typeof value === 'number' ? Math.round(value * 100) / 100 : value);

/** The file's text: compact, with every number rounded to 2 decimals. */
export const serialise = (file) => `${JSON.stringify(file, round)}\n`;

/** Why the committed text is not the fresh one, or null when it is. `committed` may be null. */
export function staleness(committed, fresh) {
  if (committed === fresh) return null;
  if (committed === null) return 'it does not exist';
  let old;
  try {
    old = JSON.parse(committed);
  } catch {
    return 'it is not valid JSON';
  }
  const now = JSON.parse(fresh);
  if (old.version !== now.version) {
    return `it was laid out with other settings (version ${old.version}, now ${now.version})`;
  }
  if (old.source !== now.source) return 'soop-map.json has changed since it was laid out';
  return 'its geometry differs from a fresh layout';
}

const readOrNull = (path) => {
  try {
    return readFileSync(path, 'utf8');
  } catch {
    return null;
  }
};

async function main(args) {
  const check = args.includes('--check');
  if (args.some((arg) => arg !== '--check')) {
    console.error('usage: node scripts/layout_map.mjs [--check]');
    return 2;
  }
  const { model, file } = await layOut(readFileSync(MAP_PATH, 'utf8'));
  const fresh = serialise(file);
  const name = relative(ROOT, LAYOUT_PATH);
  for (const mode of ['labels', 'compact']) {
    const geometry = file[mode];
    const overlaps = audit(model, geometry);
    const counts = `${geometry.cards.length} cards, ${geometry.edges.length} edges`;
    console.log(`${mode}: ${counts}, ${overlaps} overlaps`);
    if (overlaps) console.warn(`warning: the ${mode} layout has ${overlaps} overlaps`);
  }
  if (!check) {
    writeFileSync(LAYOUT_PATH, fresh);
    console.log(`wrote ${name} (${Buffer.byteLength(fresh)} bytes)`);
    return 0;
  }
  const why = staleness(readOrNull(LAYOUT_PATH), fresh);
  if (why) {
    console.error(`${name} is out of date: ${why}. Run node scripts/layout_map.mjs and commit it.`);
    return 1;
  }
  console.log(`${name} is up to date`);
  return 0;
}

// Exit when done, as nothing should keep Node alive. A layout that never settled would end the run
// with code 13 (an unsettled top-level await), not with a silent 0.
if (import.meta.main) process.exit(await main(process.argv.slice(2)));
