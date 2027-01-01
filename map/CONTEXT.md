# ChronoCoder-1 — system map

A record library of the nouns in this repo, three clusters of cards, and a change-impact index. The code is the source of truth; a card cites it. This map never becomes a second spec.

## Where things live

| Folder | What it holds |
|---|---|
| `objects/api/` | routes, handlers, the session store |
| `objects/auth/` | JWT verification, the sign-in client, tokens |
| `objects/feedback/` | the WebSocket stream, the mentor catalog, analysis |
| `processes/` | movements that repeat: a request in, an effect out |
| `effects/CONTEXT.md` | which cards to open before a change |
| `_meta/schema.md` | the labels every card carries |
| `_templates/` | blank card starters |
| `_tools/index.py` | rebuilds every `_index.md` from frontmatter |

## How to read it

Open the cluster index, pick the card, read `Connector to` and `If you change this`. Both point at code with a line number.

Every card carries `universe`: `live` (wired, cite it), `leftover` (present, not the main path), `ghost` (named, not wired).

## Status is whatever exists

A card is `status: live` when it cites a file that exists. A `status: stub` card is a placeholder for a noun that is named but has no card yet.
