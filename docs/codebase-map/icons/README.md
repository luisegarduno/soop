# Logos on the codebase map

One file per domain the map names, called `<domain>.svg`. The viewer only ever uses a logo as a
CSS `mask-image`, so a file's markup never enters the page and every mark is drawn in one
colour, the map's ink colour for the current theme. After adding or removing a file, run
`uv run python scripts/validate_map.py --emit-icons` to rewrite `manifest.json`, the list the
viewer reads so that it never requests a logo that is not there. This file is not built into the
docs site (`exclude_docs` in `mkdocs.yml`).

| File | Source | Version | Licence |
|---|---|---|---|
| `anthropic.com.svg` | <https://cdn.jsdelivr.net/npm/simple-icons@16.36.0/icons/anthropic.svg> | Simple Icons 16.36.0 | CC0-1.0 |
| `assemblyai.com.svg` | <https://cdn.jsdelivr.net/npm/@lobehub/icons-static-svg@1.102.0/icons/assemblyai.svg> | Lobe Icons 1.102.0 | MIT |
| `cartesia.ai.svg` | <https://www.cartesia.ai/brand/black-archie.svg> | fetched 2026-11-05 | Cartesia's own mark, as published on its brand page <https://www.cartesia.ai/brand> |
| `claude.ai.svg` | <https://cdn.jsdelivr.net/npm/simple-icons@16.36.0/icons/claude.svg> | Simple Icons 16.36.0 | CC0-1.0 |
| `deepgram.com.svg` | <https://cdn.jsdelivr.net/npm/simple-icons@16.36.0/icons/deepgram.svg> | Simple Icons 16.36.0 | CC0-1.0 |
| `ffmpeg.org.svg` | <https://cdn.jsdelivr.net/npm/simple-icons@16.36.0/icons/ffmpeg.svg> | Simple Icons 16.36.0 | CC0-1.0 |
| `livekit.io.svg` | <https://cdn.jsdelivr.net/npm/simple-icons@16.36.0/icons/livekit.svg> | Simple Icons 16.36.0 | CC0-1.0 |
| `openai.com.svg` | <https://cdn.jsdelivr.net/npm/@lobehub/icons-static-svg@1.102.0/icons/openai.svg> | Lobe Icons 1.102.0 | MIT |

The files are unmodified copies.

- **Trademarks.** The marks are their owners' trademarks. They are shown only to name the
  vendor whose product each part of soop uses, and imply no endorsement.
- **One colour.** The marks are drawn in a single colour so they read in light and dark and sit
  quietly beside the map's kind glyphs. This was decided on 2026-11-05, with Anthropic's brand
  guideline against recolouring its marks in view. The shapes themselves are unchanged.
- **No logo.** `inworld.ai` and `telnyx.com` have no file. No mark under a licence that allows
  this use was found, so their cards and chips show the kind glyph instead. A logo can be added
  later from each vendor's own brand kit.
- **Kind glyphs.** The eight glyphs (bolt, clock, spark-face, sparkles, wrench, hexagon,
  cylinder, globe) are inline in `../map.js` and were drawn for this project.
