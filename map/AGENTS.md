# ChronoCoder-1 — system map

A walkable map of this repo: which nouns exist, how they move, and what a change hits. The code is the source of truth; the cards cite it.

## Where things live

| Folder | What it holds |
|---|---|
| `objects/api/` | routes, handlers, the session store |
| `objects/auth/` | JWT verification, the sign-in client |
| `objects/feedback/` | the WebSocket stream, the mentor catalog, analysis |
| `processes/` | the movements that repeat |
| `effects/` | which cards to open before a change |
| `_meta/schema.md` | the labels every card carries |
| `_templates/` | blank card starters |
| `_tools/index.py` | rebuilds every `_index.md` from frontmatter |

## Route by what you need

| If | Go to |
|---|---|
| where does X live | the cluster's `_index.md` |
| what does a change hit | [effects/CONTEXT.md](effects/CONTEXT.md) |
| what is the shape of a card | [_meta/schema.md](_meta/schema.md) |
| add a card | copy from `_templates/`, then run `python3 -I _tools/index.py objects/<cluster>` |

## The one rule

A card cites code. If the code and a card disagree, the code wins — fix the card the same day.
