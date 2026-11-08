// Links out of the map to the code. No DOM and no imports, so it runs anywhere.

/**
 * The code link for a sourceRef: `repo` (a `/blob/<branch>/` address) plus the path, each segment
 * percent-encoded. `path:N`, with up to nine digits, ends in `#LN`, with `?plain=1` before it for a
 * Markdown file, which GitHub would otherwise render without line anchors. A directory (a path
 * ending in `/`) uses `/tree/` instead of `/blob/`. code_url() in scripts/validate_map.py must give
 * the same links; tests/fixtures/code_urls.json holds the cases both are tested against.
 * Returns null when there is no repo, no sourceRef, or the result is not an http(s) address.
 */
export function codeUrl(repo, ref) {
  if (!repo || !ref) return null;
  const [, path, line] = /^([\s\S]+?)(?::([0-9]{1,9}))?$/.exec(ref);
  let base = repo.endsWith('/') ? repo : `${repo}/`;
  if (path.endsWith('/')) base = base.replace('/blob/', '/tree/');
  // Joined as text, not with new URL(path, base), which would resolve `.` and `..` segments.
  let url = base + path.split('/').map(encodeURIComponent).join('/');
  if (line !== undefined) {
    if (/\.(md|markdown)$/i.test(path)) url += '?plain=1';
    url += `#L${line}`;
  }
  try {
    const { protocol } = new URL(url);
    if (protocol !== 'http:' && protocol !== 'https:') return null;
  } catch {
    return null;
  }
  return url;
}
