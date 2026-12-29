# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.11.0] - 2026-12-29

### Added

- **See which booster sets you own the least of.** A new `report_set_coverage` tool compares
  the collection stored by `import_collection` with every released set sold in booster packs that
  belongs to a format, and ranks the sets by the share of their cards you own: least-owned first, or
  `most_owned` first. Each set carries its cards, owned and missing counts, the percentage owned
  and the same counts by rarity. `games` keeps it to one platform, such as `["arena"]`. It counts
  different cards playable in the format, not copies, and leaves out basic lands. A card you own
  counts in every set that holds it, whichever printing you have. Alchemy sets are marked with
  their `set_type`. The `magic-deckbuilding` skill uses it when you ask which packs to buy.
- **The card import keeps which cards each set's packs hold.** The database used to keep one
  printing of each card, so it could not say which other sets a card is in. Two new tables,
  `card_sets` and `set_cards`, are filled by `initialize_database` and
  `scripts/import_scryfall_data.py`. **After upgrading, run `initialize_database` with
  `update=true` once** to fill them; until then `report_set_coverage` answers `set_data_missing`
  and says so. Decks, the collection and the other tools are unaffected.

## [0.10.1] - 2026-12-25

### Fixed

- **Meaning-based searches rank close matches first and leave out non-game cards.**
  `semantic_search_cards` and `find_similar_cards` ranked cards that match a request loosely above
  ones that match it closely: Midnight Reaper, which does exactly what "draws cards when creatures
  die" asks, ranked 1,832nd for it, below a Vanguard card and a memorabilia "Card Draw". The
  semantic index now uses the larger `bge-base-en-v1.5` embedding model (768 dimensions, a ~210 MB
  download on the next build) and embeds a search query with the model's search instruction; a
  multi-faced card whose rules text lives only on its faces is embedded with that text; and
  non-game cards (tokens, emblems, memorabilia, Vanguard, planes, schemes, conspiracies, dungeons
  and the like: a card legal in no format with one of those type words) are left out, so neither
  tool returns them, and one given to `find_similar_cards` as the seed answers `not_found`.
  `search_cards` and `lookup_card_by_name` still find them. On the real card database Midnight
  Reaper now ranks 24th for that query, 5th among black three-drops and 27th for "Whenever a
  creature you control dies, draw a card". The larger model trades some broad queries for these
  gains: on the real database Divination falls from 20th to 140th for "draw cards", Serra Angel from
  26th to 37th for "a flying angel", Wrath of God from 31st to 36th for "destroy all creatures on the
  battlefield", and Sol Ring from 3,907th to 6,332nd for "cheap artifact that makes colorless mana";
  five other such queries rank their card higher. `build_search_index` reports the left-out cards
  in a new `cards_excluded` field.
- **After upgrading, run `build_search_index` once** (or
  `uv run python scripts/build_card_embeddings.py`); no `rebuild` is needed. The index's content
  hash now names the embedding model, so this plain build recreates the index and re-embeds every
  card: about 26 minutes for the 35,322 cards on the maintainer's machine (1,587 s), plus the model
  download. Until it has run, both semantic tools answer `index_unavailable` and say the index was
  built by an older embedding model; while it runs, and after a build that was cut off, they answer
  `index_unavailable` and say the build hasn't finished, and running it again picks up where it
  stopped. The other tools are unaffected. Upgrade every install that shares the card database (the
  data directory) at the same time: once the new build has run, an older version's semantic tools
  and its `build_search_index` answer `error` on that database.
- **One search index build at a time per card database.** Two builds on the same database (two
  sessions, or a session and `scripts/build_card_embeddings.py`) could overlap, and a plain build
  could then mark a `rebuild` finished while it was still filling the index, so both semantic tools
  searched a part of the cards. A build that finds another running now answers the new
  `build_in_progress` status (the script exits with an error) and changes nothing.

## [0.10.0] - 2026-12-23

### Added

- **The tools can know which cards you own.** A new `import_collection` tool reads a CSV file of the
  cards you own from a path on your machine. The file needs a `Count` column and a `Name` column in
  its header row, in any order and any letter case, and every other column is ignored, so a Moxfield
  collection export imports as it is. Rows naming the same card are added together; a row with a
  blank name, a name that matches no card or several cards, or a count that is not a whole number of
  1 or more (or too large to store) is skipped and listed (the first 50), and the other rows still
  import. Each import replaces the stored collection, except that a file whose rows are all skipped,
  or that has none, stores nothing and keeps the old one. A file that is missing, unreadable, not
  UTF-8, over 10 MB or without the two columns is rejected whole. The counts are kept by card, so a
  card database update keeps them. `lookup_card_by_name` gains `include_owned`: the found card then
  carries `owned_count` (0 if you own none) and `collection_imported_at`, and with nothing imported
  the lookup answers `collection_not_imported`. A lookup that does not ask answers exactly as
  before. A database made before this release gets its collection tables on the first import, or
  ahead of it from `uv run python scripts/migrate_add_owned_cards.py`.
- **The searches can show and keep to the cards you own.** `search_cards`, `semantic_search_cards`
  and `find_similar_cards` gain `include_owned` and `owned_only`. With `include_owned`, each result
  carries its `owned_count` (0 if you own none; on the semantic searches beside `distance`), and the
  answer carries `collection_imported_at`; `find_similar_cards` counts the seed too, but not the
  candidates of an ambiguous seed name. `owned_only` returns only cards you own, with their counts:
  on `search_cards` the totals and pages count owned cards only, and on the semantic searches it is
  one more filter on the nearest cards by meaning, so a short answer says it stopped at its cap and
  `search_cards` with `owned_only` gives the full list. `find_similar_cards` still finds owned
  alternatives to a seed you do not own. With nothing imported, either option answers
  `collection_not_imported`. A search that sets neither answers exactly as before. The skills name
  both options and now list `database_not_initialized` on the search and lookup tools.

### Changed

- **Requires pydantic 2.12 or later** (was 2.0). The lookup's new answer fields rely on a field
  option pydantic added in 2.12, so an install outside the lock file needs that version.

## [0.9.5] - 2026-12-20

### Removed

- **The `controlled_by_other_player` flag.** `read_game_state` no longer sets it on a
  battlefield entry. A permanent controlled by a player other than its owner carries `owner`
  (`you` or `opponent`) instead, and the side it is listed on is the player who controls it.

### Fixed

- **A review shows who owns and who controls a stolen card.** A permanent controlled by
  someone other than its owner carried the flag `controlled_by_other_player`, which on your
  own side read as if the opponent controlled it; a steal by an ability recorded no event; and
  a card put onto the battlefield under the other player (Tasha's -6, The Borg Queen's
  assimilate) was logged without saying whose side it went to. Such a permanent, still listed
  on its controller's battlefield, now carries `owner` (`you` or `opponent`). `recent_events`
  records each change of control of a permanent on the battlefield (`you gained control of
  Serra Angel`, and `opponent regained control of Serra Angel` when it goes back to its
  owner), after the other events of the message that changed it; an undo that takes a steal
  back leaves no line; and a card that enters the battlefield under a player other than its
  owner has its line end `under your control` or `under opponent's control`. The opponent's
  face-down permanent stays `a face-down creature`.

## [0.9.4] - 2026-12-19

### Added

- **A review sees every attack, who stayed home and every block.** `read_game_state` showed
  combat only as damage lines, so a creature that stayed home, an attack on a planeswalker
  and a declined block never reached a review. `recent_events` now lists each attack of
  either player with what it attacked (`Grizzly Bears (you) attacked opponent`, or `you`, or
  a planeswalker or battle by name) and each block (`Grizzly Bears (you) blocked Serra
  Angel`), once per combat however often Arena repeats it. For your own declarations it also
  lists what Arena offered: `stayed home (you): ...` for the attackers left unused, `no
  creature attacked (you); could attack: ...`, `could block (you): ...` (every creature
  offered, the blockers included) and `no creature blocked (you); could block: ...`, with
  creatures separated by `; ` because a card name may hold a comma. An All Attack reads like
  any other attack. The opponent's face-down creature
  reads as `a face-down creature`, and a combat detail of a shape the reader does not know
  costs only its own line. The new lines count toward `recent_events` like any other event.

- **A decklist of plain card names imports.** `import_decklist` accepted only Arena's
  `4 Card Name (SET) 123` lines, so a list of `4 Card Name` lines failed whole even though
  the set code never picks a printing. Plain lines now import under the same sections, mixed
  freely with qualified ones, through the same name resolution, summing and counts; a plain
  line reports `set_code` and `collector_number` as null. A line with a set code but no
  collector number (`4 Card Name (SET)`, or one with trailing extras such as `*F*`) stays
  `invalid` rather than being read as a card name, so a card whose name holds a one-word
  parenthetical (`Hazmat Suit (Used)`) needs the qualified form. Card lines still need a
  section header: a list with none now says so, and a blank line does not end a section,
  so a sideboard needs its own `Sideboard` header.

### Fixed

- **An art-series card no longer makes its card's name ambiguous.** Art cards (type
  `Card // Card`, such as `Clearwater Pathway // Clearwater Pathway`) are named after the
  card they show, so `Clearwater Pathway` matched both and every name-taking tool
  (`lookup_card_by_name`, the deck tools, `import_decklist`, `find_similar_cards`) answered
  `ambiguous`. A partial name now skips them; an art card is still found by its full name.

- **Multi-faced cards show their mana cost and rules text in card summaries.** The card
  summaries `load_deck`, `search_cards`, `find_similar_cards`, `semantic_search_cards` and
  an ambiguous deck edit or import line return copied the stored top-level cost and text,
  which are empty on transform and modal double-faced cards (and the text on adventure and
  split cards) because those cards keep them on their faces. Legion's Landing read as
  costless and textless, and Bonecrusher Giant as having no rules text. An empty cost or
  text is now each face's value joined with ` // ` in face order, a face with none left
  out and a value repeated on two faces shown once, so Legion's Landing shows `{W}` and both
  faces' text. A card without faces reads as before, and a value already set, such as an
  adventure's joined cost, is kept as it is.

## [0.9.3] - 2026-12-18

### Added

- **A review can read an earlier game in the log.** `read_game_state` used to return only
  the latest game, so a game played before it was out of reach. It now takes `games_back`
  (0, the default, is the latest game; 1 the one before it), and every result read from
  the log carries `games_in_log`, how many games the log holds. A game the log does not
  hold answers `status="game_not_in_log"` with that count. An earlier game reads alone,
  with its own board, events, event name and result, including an earlier game of a
  finished best-of-three whose end Arena summarized; an earlier game whose end Arena never
  logged at all reads as over, with no result. A call without `games_back` reads as before,
  except that a new game that has connected but sent no state yet no longer hides the
  game before it as "no game has been played".

### Fixed

- **A deck that uses a card's own copy limit is legal.** `validate_deck` counted every
  non-basic card against 4, or 1 in a singleton format, so nine Nazgûl in a Brawl deck came
  back as a `singleton` violation and the deck as illegal. A card whose text reads "A deck
  can have any number of cards named …" now has no copy limit, and one that reads "A deck
  can have up to nine cards named …" may have that many, in every format; a tenth Nazgûl is
  a `copy_limit` violation naming the card's own limit. A restricted card still stays at one
  copy and a banned card stays banned. Copy exceptions leave the report's `unchecked` list,
  so a Modern or Vintage deck now lists nothing unchecked, and the companion's format check
  stops listing them under "Not checked".

## [0.9.2] - 2026-12-16

### Fixed

- **An undo no longer doubles the events just before it.** Cancelling a cast makes Arena
  resend the state before it, annotations and all, and `read_game_state` recorded them
  again: a review read "Fencing Ace resolved" twice, or a +1/+1 counter twice, which threw
  off its counts. Each event is now recorded once, and an event that really happens twice,
  such as a trigger firing twice, still reads twice.

- **An ability's whole text shows in a game review.** `read_game_state` used to cut an
  ability's text at 160 characters, and the cut often hid the clause that decided the play,
  such as a legendary rider or "without paying its mana cost". The event line now carries
  the whole text. Nearly every ability runs under 280 characters, and a real 89-event
  game's review grew by 19 bytes.

## [0.9.1] - 2026-12-04

### Fixed

- **A game Arena summarized at the end reads as finished.** When the final game state is
  over Arena's 50-object or 50-annotation log limit, Arena logs a summary line instead of
  it, and the game used to read as still in progress with no result. The result now comes
  from the match room's final result when the room has completed and names this game's
  match, and a warning says the final state was never logged. A second warning counts
  the batches of the game Arena summarized, whose events are missing from the review.
- **An adventure resolves under the name of the half that was cast.** A review read "you
  cast Capsizing Wave" then "Sword Coast Serpent resolved": the card lands in exile under
  the creature's own number, and the resolve took its name from there. A card leaving
  the stack, whether it resolves, is countered or is exiled, is now named as the spell it
  was; an ordinary spell and a creature cast from exile after its adventure read as before.

## [0.9.0] - 2026-12-04

### Added

- **Every `read_game_state` result names the build that produced it.** The new
  `server_version` field rides on every status, `no_game` and `error` included, so a
  report of a review that looks wrong says which plugin version wrote it.

### Fixed

- **Arena reviews no longer lose casts and abilities.** The tracker now applies the
  game states Arena logs late as queued messages; it used to drop them whole, so a
  spell could resolve in a review with no cast, and an ability could go missing.
- **A player at 0 life reads as 0.** Arena leaves a zero life total out of the log, and
  the result used to show no life at all for a player who had just lost.
- **A cast taken back with Arena's undo leaves no event.** The events of the states an
  undo rolls back are dropped, so a cancelled cast no longer reads as cast.
- **A cleanup discard is labelled with the turn it happened in.** Arena reports the end
  of one turn and the start of the next in one message; the events before the turn
  starts used to take the new turn's number and read before "turn begins".
- **Sacrificed tokens, tokens that die, and cards returned to a hidden hand are named.**
  A card changes id when it moves, and when the new object is one this player is not
  shown, the event used to read "a card"; it now takes the name the card had before
  the move. A card that was hidden before it moved, such as a draw, stays hidden.

## [0.8.0] - 2026-11-28

### Changed

- **`read_game_state` is pitched as game review, not live coaching.** The README, the
  tool description and the deckbuilding skill now frame it as learning, rules help and
  post-game review that feeds back into deckbuilding, rather than "what should I play?".
- **`read_game_state` can reach back through the whole game.** `recent_events` now
  defaults to 50 (was 15) and accepts up to 500 (was 50), and the reader keeps every
  event of the game instead of the latest 50. A result that leaves older events out
  says how many in the new `earlier_events` field, so an agent reviewing a game knows
  when to ask for more.

### Fixed

- **Arena card text shows planeswalker loyalty costs.** `card_text` and `ability_text`
  (stack, plays on offer, events) lead each loyalty ability with its cost, with minus
  written as U+2212 as Oracle does, and a card's starting loyalty and a battle's defense
  show as `Loyalty N` / `Defense N`. A client database without the loyalty-cost column
  still answers the text, without costs.

## [0.7.0] - 2026-11-19

### Added

- **Live Arena game state.** A second MCP server, `arena-game-state`, with one read-only
  tool, `read_game_state`. It replays the MTG Arena client's log into the current state
  of the game being played (life totals, turn, your hand, both battlefields with
  counters and attachments, graveyards, exile, the stack, the plays on offer and
  recent events) and names the cards from the client's own card database, so an agent
  can be shown the board without a screenshot. Needs Arena's "Detailed Logs (Plugin
  Support)" option; answers a status rather than an error when the log, the option or
  a game is missing. Registered in the plugin and in the repo's `.mcp.json`.
  Where same-named cards are not interchangeable (one on each side, one tapped,
  only one of them targeted), a target, attachment, block or option says which
  as `Name #N`, and that card's entry carries `ref: N`.

## [0.6.0] - 2026-11-13

### Added

- **`clone_deck` tool.** Copies a saved deck's metadata and every card row, including
  quantity, board and commander flag, into an independent deck in one transaction.
  Accepts an optional name, defaulting to `<source name> (copy)`, and emits
  `deck_changed` for the new deck. Power-comparison guidance now recommends cloning
  before editing to preserve a baseline.
- **`update_deck` tool.** Renames a deck or sets/clears its strategy and tags
  without touching its cards. The edits travel as one nested `changes` object
  so a field left out is kept and `strategy`/`tags` sent as `null` are
  cleared; `name` can be replaced but not cleared, and an empty `changes` is
  `invalid` rather than a silent write. Answers `ok` with the reloaded deck,
  `not_found` or `invalid`, and emits `deck_changed` to the companion on `ok`.
- **`set_card_quantity` tool.** Sets the number of copies of a card already in
  a deck's mainboard or sideboard; `0` removes it. Absolute rather than
  additive, it never adds a card (a card not in that board is
  `card_not_found`), answers `unchanged` when the stored count already
  matches, and emits `deck_changed` on `ok`. The `exists` message from
  `add_card_to_deck` now points at it.
- **Legality reports name what they did not check.** `validate_deck` returns an
  `unchecked` list, one line per known rule it doesn't enforce for that format: deck
  size, commander eligibility and colour identity for Commander-style formats,
  rotation for rotating formats, and copy exceptions everywhere. Its message ends
  with "Not checked: …". The companion's format-check panel shows the same list
  under "Not checked". No verdict changed: 5,616 deck and format combinations
  compared identical.
- **Companion pushes name their deck.** The four `companion_show_*` tools take an
  optional `deck_id`. A view and its history entry then read "For {deck name}",
  with a "Stale" badge once that deck changes or another deck is on screen. A push
  without `deck_id` renders as before. Suggestion rows now read "Agent
  confidence: …".
- **`analyze_mana_curve` reports colour pips.** A new `colour_pips` field counts
  coloured mana symbols; a hybrid symbol counts for both of its colours. The
  `distribution` field now always carries all seven buckets.

### Changed

- **The agent and the companion report the same card statistics.** One shared
  rule now decides what is a land, which mana-value bucket a card falls in and
  how colour pips are counted. The companion's curve and colour panels draw the
  figures the server sends instead of counting them in the browser.
  - A card is a land when its front face is a land, so a `Sorcery // Land`
    double-faced card counts as a spell on the curve and in pip demand.
  - A 0-cost spell goes in the first curve bucket, and the last bucket holds 7 or
    more.
  - **Power scores move** for decks with spell-front double-faced cards, because
    those cards now count as spells in the assessment.
- **One card-name resolver.** Lookup, add, set quantity, remove, import and
  `find_similar_cards` resolve names the same way, through the NOCASE indexes.
  - Partial matches come back in name order everywhere, and past 10 matches the
    message says "more than 10".
  - `%` and `_` in user text match literally in name matching and in the
    `search_cards` type, keyword, oracle-text and games filters.
  - `find_similar_cards`' seed match went from a table scan (about 180 ms) to an
    index lookup.
- **Arena imports keep mixed printings.** `import_decklist` adds up lines for the
  same card in the same board, so `2 Island (ELD) 250` plus `2 Island (THB) 251`
  imports 4 Islands with both lines `ok`. Lines that add up past 250 copies all
  answer `invalid`, and none of that card is added. `exists` now means only that
  the card was in the deck before the import.
- **Filtered semantic searches come back full.** When a format or colour filter
  leaves a search short, it retries once against the nearest 4,096 cards. On a
  real index, Standard-filtered searches went from 149 of 160 results to 160 of
  160. A search still short at that cap says how many matched and points to
  `search_cards`.
- **Every index build prunes orphan vectors.** Vectors whose card is gone are
  removed on every build, except during the first-run import.
  `build_search_index` reports `cards_pruned`.
- **Infrastructure failures answer as a status.** Every tool answers a database or
  search-index failure (corrupt or locked database, missing sqlite-vec, offline
  first model load) with `status="error"` instead of an MCP error.
  - `compare_deck_power` still assesses side B after side A fails.
  - The semantic model loads only after the database and index checks pass.
  - `initialize_database` tells a database cause from a network one.
- **Companion recovery never leaves the deck silently stale.**
  - **Disconnected panel:** a backend that accepts the connection and drops it
    at once is retried with backoff, and the panel shows after 60 s. Before, the
    companion retried every 2 s forever and never showed the panel. The backoff
    resets only after a connection stays open 5 s.
  - **Briefly refused edits:** an agent edit whose reload was briefly refused
    reaches the screen once the backend answers healthy.
  - **Edits during a cold open:** these no longer restart the load.
  - **Format-check panel:** it keeps its last result through agent edits.
- **Card images touch the database only on a cache miss.** A cached image is served
  from disk with no database read, including while the database is missing or
  broken (`200`, where it used to be `503`). An uncached image releases its
  database session before waiting its turn to download.
- **Plugin installs skip dev dependencies.** Both plugin launch configs run
  `uv run --no-dev`, so a plugin install no longer pulls mypy, pytest, ruff or
  pre-commit.

### Removed

- **`--prune` from `scripts/build_card_embeddings.py`, and the `prune` parameter
  of `build_search_index`.** Pruning is now always on, so passing `--prune` exits
  with code 2 (unknown flag). Drop it from any script that passes it.

### Fixed

- **Import picks English printings and keeps WUBRG colour order.** The canonical
  record for a card now prefers its English printing, and colour lists are stored
  WUBRG-ordered. Reconciling identities keeps commander flags and caps merged
  quantities at 250, with a warning when copies are dropped. Run
  `initialize_database(update=true)` to repair a database imported before this
  release.
- **Snow basics and restricted cards get the right verdict.** Snow-covered basics
  and Wastes are exempt from the copy limit. In a format that restricts a card, one
  copy is legal and two or more are one `restricted_card` violation. Singleton
  formats report it as `singleton`.
- **The image cache handles bad input safely.**
  - A stored image URL with an unparseable port answers `502 image_fetch_failed`
    (the placeholder) instead of `500`.
  - The 16 MB image ceiling now applies to the bytes on the wire, so a compressed
    response can't expand past it. An upstream that compresses an image after
    being asked not to gets `502`.
  - Two overlapping writes of one image in different formats no longer delete
    each other.
- **Repo commands can't destroy or miss your database.** The import CLIs, startup
  diagnostics and the search connection all resolve the database through
  `CARDS_DATABASE_URL` when it is set, so they write and report the file the server
  reads. The `cdp_harness panels` dev command refuses the real data directory.
- **The migration scripts are safe to re-run.** Every `scripts/migrate_*.py` now
  has a test that runs it twice on a populated database. `migrate_add_deck_strategy`
  retries its index on a re-run.
- `DeckRepository.update_deck` now rolls back its session on a
  `DatabaseError` before re-raising, as the other writers do.

## [0.5.1] - 2026-09-06

### Changed

- **Companion cold-open request diet.** Opening the companion on a 99-card deck
  made about 216 requests; it now makes about 105, and only five of those are
  JSON. `GET /api/deck/{deck_id}` embeds each row's whole card, so the browser
  no longer sweeps the deck one `GET /api/cards/{card_id}` at a time (99
  requests gone); `GET /api/decks` computes its three counts as SQL aggregates
  instead of loading every card of every deck; the card route sends
  `Cache-Control: private, max-age=3600`; a warm card image is served from the
  disk cache without reading the card row first; the first frame renders nothing
  until the active-deck answer lands, so a deck view no longer paints the
  Welcome surface on the way there; and the hero art ships as a recompressed,
  content-hashed asset (146 KB, served immutable) instead of a 420 KB unhashed
  file served `no-cache`. The MCP `load_deck` / `list_decks` payloads are
  unchanged — the full-card deck shapes are additions beside the bounded ones,
  not replacements.
- **Indexed exact card lookup and single-transaction import.** `cards.name` and
  `cards.printed_name` gain `COLLATE NOCASE` indexes (created on existing
  databases automatically when the engine connects — no migration to run), and
  `lookup_card_by_name` / `add_card_to_deck` / `find_similar_cards(card_name=…)`
  / `import_decklist` resolve names through them instead of a table scan. An
  exact name is now compared literally — `%` and `_` in it were LIKE wildcards
  before — and an existing database pays a one-time ~0.4 s index build on its
  first connection after upgrading. `import_decklist` resolves every line first
  and writes the deck in one transaction (one commit, one reload) instead of one
  commit per line.
- **Search tools off the event loop.** `semantic_search_cards`,
  `find_similar_cards` and `build_search_index` run their work in a worker thread,
  and `initialize_database` offloads its aggregate and parse passes, so a second
  tool call (or the MCP ping) is answered while an index build or import runs.
- **One round trip per companion push, lazy embedder import.** The companion
  client shares one `httpx.AsyncClient` and no longer probes `/health` before each
  push — a refused connection is still `app_not_running` — and the MCP server no
  longer imports `fastembed` until a semantic tool actually runs.
- **Lint-as-tests removed.** Roughly 250 Python tests and 26 `ui/tests/` files that
  asserted on source text, docstring prose, constant literals or README/PRD
  wording are gone, along with the three docs-drift suites (only the two
  "documented port / cache layout equals the shipped constant" checks were
  kept); the UX-DR33 copy bans (no `!`, no emoji, no "something went wrong")
  now live as eslint `no-restricted-syntax` selectors over `ui/src/`.
- **`npm run test:gates`.** The two `ui/tests/` suites that shell into a real
  tool (ESLint/stylelint, a Vite dev server) run under their own vitest config
  and 180 s timeout; `npm test` keeps vitest's default timeout. CI runs both.
- **Behaviour tests for the import layer and the MCP wire.** Scryfall bulk
  download retry/ceiling arms, Spellbook malformed exports and skip accounting,
  combo-snapshot name folding, and one `call_tool` round trip for every
  registered MCP tool (with a guard that fails when a new tool lacks one).
- **One version source.** `src.__version__` now reads the installed package
  metadata instead of carrying its own literal (it had drifted to 0.1.0), and
  `ui/package.json` carries the same version as `pyproject.toml`; a unit test
  guards all three against drifting again.
- **Security policy refreshed** for the 0.5.x line: it now describes the
  companion's loopback HTTP + WebSocket surface (bearer token, single-use
  tickets, Host/Origin checks, body cap, image-proxy allow-list) and names
  stdio as the only supported MCP transport. `.env.example` and the README no
  longer advertise the `sse` / `streamable-http` transports (the env-var code
  path is unchanged).
- **Bounded tool inputs.** `add_card_to_deck` rejects a `quantity` above 250
  (the same cap `import_decklist` already applied); `create_deck` caps the
  deck name (100 chars), strategy (2000 chars), tag count (20) and tag length
  (50); `search_cards` rejects a `page_size` above 50; and the mana-value
  bounds on `search_cards`, `semantic_search_cards` and `find_similar_cards`
  reject NaN / infinity instead of passing them to SQL. Every rejection is a
  `status="invalid"` result with a message naming the field.
- **Honest tool annotations.** `initialize_database` and `build_search_index`
  now declare `destructiveHint`, so clients that gate destructive tools
  behind a confirmation can do so.
- **Repository hygiene.** A stray root-level `node_modules/` cache file is no
  longer tracked; the `build/`, `dist/`, `lib/` ignore rules are anchored to
  the repo root so a future `ui/src/lib/` cannot be silently ignored.
- **Process artifacts moved off master.** Story files, sprint status, retros
  and the deferred-work ledger (`_bmad-output/implementation-artifacts/`, 177
  files) now live on the orphan `process` branch, checked out locally as a
  worktree under `.worktrees/process/`. Planning artifacts stay on master. A
  pre-commit hook rejects commits that carry the maintainer's local machine
  path.

### Fixed

- **Foreign keys are enforced on every database connection.** The engine's
  connect hook turns on SQLite's `PRAGMA foreign_keys` for the MCP server and
  the companion alike, so deleting a deck now removes its card associations and
  an association naming a missing deck or card is rejected. The MCP engine also
  sweeps association rows orphaned by earlier deletes the first time it connects
  to an existing database — no migration to run.
- **Deck colour identity and modification time are kept current.** `color_identity`
  (derived from the cards' colour identity, so a colourless-cost card with a blue
  identity makes the deck blue) and `updated_at` are recomputed on every card
  mutation: add, bulk add, remove, quantity change, `import_decklist` and merge.
- **Incremental index builds refresh search filters in place.** A card whose
  colours or mana value changed but whose text did not used to keep stale filter
  metadata in `card_vec` forever; the build now rewrites the flags without
  re-embedding, and `build_search_index` reports the count as `cards_refreshed`.
- **The companion reconciles the deck view when its socket goes live.** The
  first HTTP snapshot and the first WebSocket open are independent requests, so
  an active-deck switch (or a deck edit) broadcast between them used to reach
  nobody and the glass kept the old deck while the pill said live. Every
  transition to live — first connect included — now runs one full deck boot
  that began after the socket could hear; a boot still in flight paints first
  and re-drives once when it settles. Priced cost: a connected cold open performs
  one extra active-deck, deck and format-check read after first paint.
- **A deck refused while the deck-list poll is already healthy recovers on its
  own.** The poll stops on a healthy answer, so a `database_unavailable` (or
  `database_not_initialized`) deck refusal that landed after it had no later
  edge and stranded the updating panel. The refusal now restarts the stopped
  poll once, and the poll's healthy answer re-drives the deck once — one probe
  per healthy episode, so an id that refuses forever costs one extra read, never
  a loop; `internal_error` never probes.

## [0.5.0] - 2026-08-25

### Added

- **The companion app** — an optional local browser view of the deck your agent
  is working on, launched with a single command:
  `uv run artificial-planeswalker companion`. It serves a read-only page at
  `http://127.0.0.1:8765` showing real card images laid out as cards rather
  than as text, and the two new tools **`companion_set_active_deck`** and
  **`companion_show_suggestions`** put a saved deck, or a list of suggested
  cards, on that page while you watch. Nothing depends on it: every agent
  workflow completes with the app closed, and both tools report
  `app_not_running` when it is not up. The browser UI ships pre-built inside
  the Python package, so **Node is required neither at install nor at
  runtime** — there is no build step between a fresh clone and a running app.
- **`companion_show_swaps`** — a third companion tool that puts proposed card
  trades on the same page: each swap renders its out-card and in-card side by
  side, with "Out · N copies" / "In · N copies" labels, the agent's rationale,
  and a confidence chip. Like the other push tool it validates nothing against
  the database, accepts an empty list as a legitimate "no trade worth
  proposing", and reports `app_not_running` when the companion is not up.
- **`companion_show_tier_list`** — a fourth companion tool that puts a tier
  list on the same page: cards ranked into named tiers, each rendered as a row
  with a large colour-ramped letter (S/A/B/C/D), the tier's name beneath it,
  an optional note, and the tier's cards as thumbnails. Tiers render in the
  order sent, a letter may repeat under different names, and empty tiers are
  skipped rather than drawn as empty shells. Like the other push tools it
  validates nothing against the database, accepts an empty list as a
  legitimate "nothing worth tiering", and reports `app_not_running` when the
  companion is not up.
- **`companion_show_groups`** — a fifth companion tool that puts titled card
  groups on the same page: each group renders its title in heading type with a
  bare count beside it, the agent's rationale paragraph beneath, and the
  group's cards as thumbnails. A tile shows a "×N" quantity badge exactly when
  the active deck runs that card — groups routinely name cards the deck does
  not run, and those tiles carry no badge. Groups render in the order sent,
  empty groups are skipped rather than drawn as empty shells, and like the
  other push tools it validates nothing against the database, accepts an empty
  list as a legitimate "no grouping worth drawing", and reports
  `app_not_running` when the companion is not up.
- **Open the companion from the agent.** A read-only **`companion_status`**
  tool reports whether the companion is running, its URL, how many browser
  tabs are connected, and the exact launch command for this install (the
  `--directory` form, so it works from a plugin install and a clone alike). A
  new **`companion` skill** drives it: status first, then the launch command
  in a background shell of the agent's own, wait for the URL line, confirm —
  so "open the companion" works without the user knowing the command. The
  MCP server never starts the companion itself.
- **`companion --open`** — a bare flag that pops the default browser on the
  companion's URL from the companion's own process once it is serving; if a
  companion is already running, it opens a tab on *that* instance and exits
  `0`. A browser that cannot be opened is a logged warning, never a failure.
- **`clients` on `GET /health`** — an optional integer beside `instance_id`:
  how many tabs hold an open WebSocket. The only read-only tab count the
  companion exposes; `companion_status` reads it.
- **Self-diagnosable startup.** The preferred port is 8765, overridable with
  `--port` (highest precedence) or `COMPANION_PORT`; a value outside
  `0..65535` from either source is ignored with a warning rather than
  refused. If the preferred port is unavailable the app falls back to a
  kernel-assigned ephemeral port instead of failing, and the printed URL is
  always the bound one. Exactly one companion runs at a time — a second launch
  prints where the first one is (or, inside another launch's startup window,
  that one is starting up) and exits `0`. A running app publishes
  `companion.json` in the data directory as the sole rendezvous for the MCP
  tools; a clean stop removes it, and an unclean exit leaves a stale one that
  the next launch reclaims.
- **A fresh install with no card database starts anyway.** The absence of
  `cards.db` is a served UI state, not a startup failure: the page comes up and
  directs you to ask your agent to run `initialize_database`. Readiness is
  re-probed per request and never cached, so a database built while the app is
  running is picked up with no restart.
- **On-disk image cache.** Every card image the companion fetches from Scryfall
  is stored under `<data dir>/image_cache/`, sharded two characters deep and
  keyed by card id + size + face, so a deck already viewed repaints without
  touching the network. Measured footprint: ~90 KB per `normal` tile, ~8.5 MB
  for a 99-card deck, ~95 MB for a ~1,000-printing library. **Nothing evicts it** —
  no TTL, no size cap — and it is safe to delete at any time, running app or
  not; the README carries copy-pasteable inspect and clear commands for
  macOS/Linux and Windows.
- **New dependencies.** Two at runtime — `fastapi>=0.139.2` and
  `uvicorn[standard]>=0.51.0` — both in the base dependency list, so the
  companion needs no extra and no dependency group. One for development only:
  `websockets>=12.0` in the `dev` group, which is **not a new package in the
  install** (it already arrived transitively via `uvicorn[standard]`) but is now
  declared explicitly, because `scripts/cdp_harness.py` is a committed tool and
  a committed tool must not lean on another package's extra.

- **Session history.** The companion keeps every push from the current session
  revisitable: nav pills beside the agent view open a history popover, and a
  push you dismissed can be reopened exactly as it arrived. History is
  per-instance and lives only as long as the companion process.
- **Connection pill.** The page's status pill now reports the browser's own
  socket state and the active deck's name, so "is this page live?" is
  answerable at a glance without opening devtools.
- **Welcome surface.** A fresh page with no active deck opens on a first-
  impression panel instead of an empty shell, saying what the companion is
  and how to put a deck on it.
- **Tier list usability.** Tier thumbnails render at a real card size in
  horizontally scrolling strips (they previously collapsed to unusable
  slivers), and hovering, focusing or pinning any tile shows that card —
  art, name, cost, type line — in a preview panel inside the view, where the
  main card-detail panel is covered by the overlay.

### Changed

- **Node is a development and CI dependency only**, floored at `>=20.19.0`, and
  is needed solely to *change* the companion's UI. The built bundle is
  committed to the repository and mirrored into the plugin tree, so installs
  and releases never compile it.
- **TypeScript is pinned `>=5.9 <6.1` rather than left as an open floor.** Two
  measured reasons, and both are needed. Unconstrained, an open floor resolves
  to TypeScript 7, which `typescript-eslint@8` refuses outright — it publishes a
  peer range of `>=4.8.4 <6.1.0` — and the ESLint gate dies with it. In this
  project npm never gets that far: with `typescript-eslint` present it
  back-solves, and the same open floor lands on **6.0.3, not 7**. So the pin's
  larger job is the second one — the constraint is declared here and owned,
  rather than emerging from a transitive peer that a future bump could relax
  silently.
- **Scryfall attribution now names card imagery** alongside card data, in both
  `README.md` and `NOTICE`. The app's footer has always said "Card data and
  imagery courtesy of Scryfall" and the companion does cache images; the
  documentation had not caught up. `NOTICE` ships in the distribution
  (`license-files`), so this is a licensing-relevant correction rather than a
  wording preference.

### Deprecated

- **`view_deck` is deprecated**, superseded by the companion app — use
  `companion_set_active_deck` to put a deck on the companion's live browser
  view instead of rendering a one-shot HTML file. The tool keeps working
  unchanged: its parameters, result shape, status tokens and rendered HTML are
  exactly as before, so every workflow that calls it still completes.
- **The `src/viewer` package is frozen.** No new capability lands there — no new
  module and no new public function; new deck-view work belongs in the companion
  app, and the companion never reuses the old renderer's HTML template.
- **Removal is deferred to the next minor release, once the companion app is
  proven.** `view_deck`, `src/viewer` and `scripts/view_deck.py` will be removed
  together at that point; until then nothing that depends on them breaks.

### Security

- **The companion opens a listening socket** — the first time anything in this
  project has. The envelope, stated plainly: it binds **loopback IPv4 only**
  (`127.0.0.1` is a constant in the code, not a setting, so no configuration
  exposes it to the network), it speaks plain HTTP, and its agent-only endpoints
  are gated by a token minted per process and written to `companion.json` in the
  data directory. That file is created `0600` on macOS and Linux; Windows has no
  equivalent, so there any account on the machine can read it. The MCP server
  itself is unchanged and still opens nothing.

### Upgrade notes

- **Nothing to migrate.** No schema change, no data-directory move, and no
  configuration to add: the companion is optional, off unless you start it, and
  every existing workflow completes with it closed. `view_deck` keeps working
  exactly as before.
- **Known limitation — a failed first import can wedge the database file.** The
  importer creates the schema before it downloads, so an import that fails
  partway leaves a `cards.db` with tables and no cards. That is displayed
  correctly (the page goes on saying the database is not set up), but a running
  companion will have opened the file, and from then on it cannot be deleted or
  replaced until the app stops. **Stop the companion first (Ctrl-C), then delete
  it or re-run the import.** Only wholesale replacement is blocked — a second
  process writing *into* the file is fine — and the recovery is in the README.

## [0.4.0] - 2026-07-18

### Added

- **Deck power assessment (experimental)** — the new **`assess_deck_power`** tool
  scores a saved deck 0–100 for its format with a seven-dimension vector (speed,
  consistency, resilience, interaction, mana efficiency, card advantage, combo
  potential), a descriptive tier label, and — for Commander — a WotC Bracket
  floor plus cEDH candidacy. Every score carries its evidence: Game Changer
  names, detected combos (in the deck, or one piece away), structural gaps,
  a `data_vintage` block dating the combo data, and a confidence level that
  names any degraded inputs (missing combo snapshot, unidentified commander,
  unknown Game Changer data) instead of silently guessing. Output is
  deterministic — the same deck against the same data serializes
  byte-identically. Supported formats: `commander` and `standard`.
  *Experimental:* scoring calibration is still being tuned; expect the numbers
  (not the shape of the output) to shift in upcoming releases.
- **`compare_deck_power`** — server-side diff of two assessments ("did my edit
  make the deck stronger, and what changed?"): per-dimension deltas, score
  endpoints and tiers, the Commander bracket pair, and sorted added/removed
  lists for Game Changers, combos (including included ↔ almost-included bucket
  flips), and structural gaps. Delta direction is always candidate − baseline.
- **Local Commander Spellbook combo snapshot.** Combo detection reads a local
  import of the [Commander Spellbook](https://commanderspellbook.com) bulk
  export (~26 MB download, ~100k variants) stored in the same SQLite file —
  fully offline once imported, refreshed on demand with
  `uv run python scripts/import_spellbook_combos.py` (atomic replace; a failed
  run keeps the previous snapshot). Without it, assessment still runs at
  reduced confidence (`combo_data_unavailable`) rather than erroring.
- **Commander identity on deck cards.** `add_card_to_deck` accepts a
  `commander` flag (two flagged rows = partners), used by format resolution
  and commander-gated combo matching; a sole legendary creature in a
  commander deck is inferred when nothing is flagged.
- **`game_changer` card field**, imported from Scryfall's curated Game
  Changers list and surfaced in assessment evidence.

### Upgrade notes

- **Existing databases need two additive columns** (`cards.game_changer`,
  `deck_cards.commander`) that new installs get automatically. Easiest path:
  delete the central data directory and re-run `initialize_database` +
  `build_search_index`. To keep saved decks instead, run the two idempotent
  migrations from a clone —
  `uv run python scripts/migrate_add_game_changer.py` and
  `uv run python scripts/migrate_add_deck_card_commander.py` — then refresh
  card data (`initialize_database` with `update=true`) to backfill
  `game_changer` values.
- Combo detection is empty until the snapshot import above has been run once.

## [0.3.0] - 2026-07-11

### Added

- **OpenAI Codex CLI plugin support.** One committed `plugin/` tree now serves
  both Claude Code and Codex: `build_plugin.py` emits `.codex-plugin/plugin.json`
  + `codex-mcp.json` alongside the Claude manifests, a repo-scoped marketplace
  enables `codex plugin marketplace add`, and the README gains an OpenAI Codex
  connect block. Live-smoked on the Codex app (Windows): skills + all 16 MCP
  tools working.
- **Bulk Arena deck-import tool.** Import a full MTG Arena decklist blob in one
  call — per-line resolution with an ok / ambiguous / not-found report — instead
  of dozens of individual `add_card_to_deck` calls. Recognizes the Companion
  section (mapped to the sideboard) and skips Arena's optional About/Name
  metadata block without degrading a valid import to `partial`.

### Changed

- **Reminder text is stripped from oracle text before embedding.** Parenthetical
  reminder text (Menace, Convoke, ...) was embedded verbatim into `card_vec`,
  polluting semantic recall (menace cards surfaced for "unblockable", convoke for
  "ramp"). A canonical `strip_reminder_text()` now cleans oracle text before both
  the embedded text and its change-detection hash, so a normal incremental
  `build_card_embeddings.py` re-embeds exactly the affected cards (no `--rebuild`).
  Query embeddings and the raw `cards.oracle_text` column are untouched.
- **Card import dedupes to one row per oracle identity with `games` unioned
  across all printings**, fixing Arena false-positives in `validate_deck` and
  games-filtered search/semantic tools silently dropping Arena staples. In
  addition, `validate_deck` now enforces a 1-copy singleton limit (basics exempt)
  for brawl / standardbrawl / commander / gladiator and friends, with
  case-insensitive format keys.

### Fixed

- **`validate_deck` no longer flags an entire legal deck as illegal on an
  unrecognized or capital-cased format.** Format keys are lowercased, and an
  unknown format now emits a single `unknown_format` violation instead of failing
  every card's legality check (Pre-Phase-2 Gate G-SD2a).
- **`detect_synergies` no longer invents phantom tribes from double-faced cards.**
  The `//` separator and non-creature back faces (e.g. "Sorcery", "Instant") are
  no longer treated as creature types; both-creature-face DFCs merge their tribes
  with cross-face de-duplication (Pre-Phase-2 Gate G-SD2b).
- **The bulk-import CLI defaults to the shared central database**
  (`src.paths.database_path()`) instead of a stale repo-local `data/cards.db`, so
  a refresh and the MCP server no longer silently read different files.
- **A process kill mid-import no longer leaves a partial database mistaken for
  complete.** The card importer commits per batch, so a hard kill between batches
  could leave a truncated `cards` table that the "≥1 row" idempotency check
  reported as `already_initialized` — permanently. A first-run import now writes a
  durable in-progress marker (`import_state`) that is cleared only after the import
  finishes, so a partial database reads as not-initialized and `initialize_database`
  re-imports it. Complete databases (including pre-existing ones with no marker) and
  `update=true` refreshes are unaffected.
- **Concurrent writers wait instead of failing instantly with "database is
  locked".** Both the async engine (`connect_args={"timeout": 5}`) and the sync
  sqlite-vec connection factory (`PRAGMA busy_timeout=5000`) now set a 5-second
  busy timeout, so a bulk import and an index build (or any two writers) no longer
  collide immediately under WAL.
- **Reversible / multi-face cards are no longer dropped on import.** Cards that
  carry their `oracle_id` only on `card_faces[0]` (reversible layouts) were grouped
  correctly in pass 1 but then rejected by the transformer's top-level-`oracle_id`
  requirement, so they never reached the database. Oracle-identity resolution is now
  shared between the aggregator and the transformer (`resolve_oracle_id`), so such a
  card imports as one row (with its cross-printing `games` union).
- **A failed `games` reconciliation no longer errors out a completed import.** The
  card import commits before the reconcile pass, so a transient reconcile failure
  (lock/disk) used to leave `initialize_database` reporting `error` over a fully
  populated database — and a plain retry then short-circuited as
  `already_initialized` with games left stale. Reconcile failures are now logged and
  swallowed; the affected pre-existing rows refresh on the next `update=true` run.

## [0.2.0] - 2026-07-06

The first public release.

### Added

- **Claude Code plugin distribution** via the repo's built-in marketplace: the
  committed `plugin/` tree (assembled by `scripts/build_plugin.py`) ships the MCP
  server *and* the four deckbuilding skills as one two-command install
  (`/plugin marketplace add Sathias23/Artificial-Planeswalker`, then
  `/plugin install artificial-planeswalker@artificial-planeswalker`). CI rebuilds
  the tree and fails on drift.
- `initialize_database` accepts `update=true` to pull newly released cards into
  an existing database.
- `CODE_OF_CONDUCT.md` (Contributor Covenant 2.1); CI and license badges.

### Changed

- **Retired the `.mcpb` (Claude Desktop) bundle** — the MCPB format cannot carry
  skills, so the Claude Code plugin is the sole packaged distribution. Claude
  Desktop is still supported via a manual `claude_desktop_config.json` entry
  (see README). `manifest.json` and `.mcpbignore` are gone; plugin metadata now
  derives from `pyproject.toml`.
- `setup.py` runs its database-initialization step inside the uv-managed
  environment (`uv run`), fixing an ImportError on machines where the project
  dependencies aren't importable from the system interpreter.
- Declared `pydantic` (imported throughout) instead of the unused
  `pydantic-settings`; pyproject now carries license, keywords, URLs, and
  classifiers metadata.

### Security

- Bulk-data downloads land in a fresh private per-run temp directory instead of
  a fixed, world-shared `/tmp` path.
- Downloads enforce a byte ceiling derived from the size Scryfall advertises
  (disk-exhaustion guard), and the metadata-supplied `download_uri` must be
  https on a Scryfall host.

### Fixed

- Installed plugin now ships `LICENSE` and `NOTICE`; its bundled README no
  longer has dead relative links.
- README no longer claims `setup.py` builds the semantic index, documents the
  actual oracle-cards count (~30k), and carries Scryfall's requested
  non-endorsement notice (also in `NOTICE`, alongside hero-image provenance).

## [0.1.0] - 2026-06-28

Initial public release.

### Added

- Stateless MCP server exposing Magic: The Gathering deckbuilding tools over a
  local Scryfall card database: card lookup and keyword search, deck management,
  and mana-curve / synergy / format-legality analysis.
- Local semantic card search (`semantic_search_cards`, `find_similar_cards`)
  backed by `sqlite-vec` + `fastembed` (`bge-small-en-v1.5`) — no API key and no
  network at query time. Build the index with
  `uv run python scripts/build_card_embeddings.py`.
- Four companion skills layered on the tools: `magic-deckbuilding` (the
  orchestrator), `synergy-discovery`, `mana-curve-analysis`, and
  `format-legality`.
- Card database and embedding cache stored in a central, OS-appropriate data
  directory (`%LOCALAPPDATA%\artificial-planeswalker\` on Windows,
  `~/Library/Application Support/artificial-planeswalker/` on macOS,
  `~/.local/share/artificial-planeswalker/` on Linux), shared across clones and
  MCP clients. Override with `PLANESWALKER_DATA_DIR` or `CARDS_DATABASE_URL`.

### Upgrade notes

- Earlier development builds stored data under the project-relative `./data/`. As
  of 0.1.0 the default is the central OS data directory above. To reuse existing
  data, move the `data/` contents into the new directory, or set
  `PLANESWALKER_DATA_DIR` to its **absolute** path (a relative value resolves
  against the server's working directory, which an MCP client may not set to the
  repo root) — or point `CARDS_DATABASE_URL` at the old file. New installs need no
  action: `setup.py` imports the card database into the central directory
  automatically (the semantic index is built separately, see Added).

[Unreleased]: https://github.com/Sathias23/Artificial-Planeswalker/compare/v0.11.0...HEAD
[0.11.0]: https://github.com/Sathias23/Artificial-Planeswalker/releases/tag/v0.11.0
[0.10.1]: https://github.com/Sathias23/Artificial-Planeswalker/releases/tag/v0.10.1
[0.10.0]: https://github.com/Sathias23/Artificial-Planeswalker/releases/tag/v0.10.0
[0.9.5]: https://github.com/Sathias23/Artificial-Planeswalker/releases/tag/v0.9.5
[0.9.4]: https://github.com/Sathias23/Artificial-Planeswalker/releases/tag/v0.9.4
[0.9.3]: https://github.com/Sathias23/Artificial-Planeswalker/releases/tag/v0.9.3
[0.9.2]: https://github.com/Sathias23/Artificial-Planeswalker/releases/tag/v0.9.2
[0.9.1]: https://github.com/Sathias23/Artificial-Planeswalker/releases/tag/v0.9.1
[0.9.0]: https://github.com/Sathias23/Artificial-Planeswalker/releases/tag/v0.9.0
[0.8.0]: https://github.com/Sathias23/Artificial-Planeswalker/releases/tag/v0.8.0
[0.7.0]: https://github.com/Sathias23/Artificial-Planeswalker/releases/tag/v0.7.0
[0.6.0]: https://github.com/Sathias23/Artificial-Planeswalker/releases/tag/v0.6.0
[0.5.1]: https://github.com/Sathias23/Artificial-Planeswalker/releases/tag/v0.5.1
[0.5.0]: https://github.com/Sathias23/Artificial-Planeswalker/releases/tag/v0.5.0
[0.4.0]: https://github.com/Sathias23/Artificial-Planeswalker/releases/tag/v0.4.0
[0.3.0]: https://github.com/Sathias23/Artificial-Planeswalker/releases/tag/v0.3.0
[0.2.0]: https://github.com/Sathias23/Artificial-Planeswalker/releases/tag/v0.2.0
[0.1.0]: https://github.com/Sathias23/Artificial-Planeswalker/releases/tag/v0.1.0
