# Research brief: MTGA collection export options

Approved 2026-12-19. Native run, standard preset, validation normal, select shape.

## Decision

Which source should supply owned-card counts (which cards, and how many of each) from MTG Arena to a locally run deckbuilding assistant: keep the July 2026 pick (a patched NthPhantom10 exporter whose output file the assistant imports), or switch to or add another source.

## Requirements

Agreed before any candidate research ran.

**Hard gates**

| Id | Gate |
|---|---|
| G1 | Per-card owned quantities for the whole collection, not set-completion percentages |
| G2 | Works on the current Windows client (Steam install on a custom library path) |
| G3 | Ends in a file or local endpoint the server can read; no memory-reading code in this repository (decision of 2026-06-28) |
| G4 | The server holds no account credentials or API key |

**Weighted preferences**

| Id | Preference | Weight |
|---|---|---|
| P1 | Someone else keeps it working across client updates | 3 |
| P2 | Low account risk under Wizards' terms | 3 |
| P3 | Identifies the printing: Arena id, or set and collector number | 2 |
| P4 | Low effort per refresh | 2 |
| P5 | The collection stays on the user's machine | 2 |
| P6 | Open source, so it can be read and patched | 2 |
| P7 | Works on macOS | 1 |

## Dimensions

| Id | Dimension | Questions |
|---|---|---|
| A | Where owned counts live now | Does any current `Player.log` line carry per-card owned counts? Is there an official export, Wizards API or account data request that returns the collection? What do local files hold? What do memory and network capture expose? |
| B | Open-source collectors | Which projects extract an Arena collection today? Last release and commit, open issues after recent client updates, mechanism, export format, licence. |
| C | Commercial trackers and deck sites | For each tracker: does it capture the collection, by what mechanism, and can the user get it out as a file? Which deck sites import an Arena collection, and from what? |
| D | Terms posture and breakage history | Wizards' written position on third-party tools and memory reading; any enforcement; how long each approach stayed broken after a client update. |
| L | Local probe | Key names and counts in the user's own `Player.log`; no values, names or ids recorded. |

## Freshness bars and claim classes

From the technical pack, with the select shape's additions.

| Class | Window |
|---|---|
| `version` (versions and compatibility) | 1 month |
| `pricing` | 3 months |
| `ecosystem` (maintenance signals) | 6 months |
| `landscape` and `policy` | 12 months |
| `pattern` | 24 months |

Two-source classes: version and compatibility claims; claims that an approach failed; any cell that decides between the top two finalists.

## Prior work re-checked by this run

The 2026-06-28 technical research and the 2026-07-20 spike are context for what to ask. Their claims are not evidence here; each one this run relies on is re-established from a source read this run.
