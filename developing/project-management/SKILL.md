---
name: developing/project-management
description: LatticeCast PM integration — ticket status updates, project setup, pre-flight checks. Internal library used by developing/programming, agent/agentic-hive, and developing/onboarding.
user-invocable: false
allowed-tools: Bash, Read
version: 0.15.2
---

# LatticeCast Project Management

> `pm_tool.sh` is the PM domain layer over the bundled `lc_api.sh` HTTP
> wrapper. The PM-specific helpers
> (`pm_login`, `pm_cache_cols`, `pm_set_status`, `pm_create_ticket`,
> `pm_get_todo_tasks`, `pm_*_doc`) compose both layers for consumers:
>
> ```bash
> set -a; source <project>/.env; set +a   # exports LC_API, PM_USER, TABLE_ID, …
> source <skills>/developing/project-management/pm_tool.sh   # auto-sources bundled lc_api.sh
> pm_login; pm_get_todo_tasks
> ```


Internal skill providing PM operations. Other skills compose via `Skill(developing/project-management)`.

For a non-PM consumer that only needs LatticeCast HTTP routes, source this
skill's bundled `lc_api.sh`. Do not depend on a separate lattice-cast skill.

The project `.env` is the source of connection settings. `LC_API` is the API
base (for example `http://localhost:13491/api/v1` or a deployed `/api/v1` URL);
never hard-code a host, token, or user in a reusable workflow.

> **First-time setup?** See [setup.md](setup.md)
> **Full API reference?** See [endpoints.md](endpoints.md)

## Daily Session

Source the project `.env`, then use `pm_tool.sh`; it logs in through
`/login/password`, caches the token outside Git, resolves column UUIDs, and
keeps row updates out of LLM prompts.

```bash
set -a; source .env; set +a
source .agent-skills/developing/project-management/pm_tool.sh
pm_login
pm_cache_cols
pm_get_todo_tasks
```

The PM user must already exist. Never fabricate `Authorization: Bearer
<user_name>`; `pm_login` obtains a real access token.

## Every `pm_*` entry point calls `pm_login` itself

`pm_login` is what sets `LC_AUTH_HEADER`; the `lc_*` layer only reads it. Each
`pm_*` function calls `pm_login` on entry rather than assuming a caller did.

This matters when writing or overriding a helper: reference `LC_AUTH_HEADER`
without calling `pm_login` first and, under `set -u`, the shell dies on an
unbound variable. In a hive that surfaces as a bee which logs its first line
and vanishes, with no error attributable to PM.

## ID Resolution

The login result is a JWT whose subject is the user UUID. Other identifier
fields (URL paths, member lookup) resolve in this order:
1. **UUID** — `a712f960-8f9f-4b9d-8d12-3be3cd2d75d1`
2. **user_name** — `lattice`, `homun-lang-002` (case-insensitive, regex `^[a-z0-9][a-z0-9_-]{2,31}$`)
3. **email** — `user@example.com` (case-insensitive)

## How to Build on LatticeCast

The server holds primitives only: tables, columns, rows, blobs, indexes and
LatticeQL. Domain features (views, templates, boards) belong to the client; the
web frontend is a sample of building them.

### Column types: follow the web frontend

A column's `type` is how it is stored (`text`, `int`, `double`, `strings`,
`blob`). How it is read goes in `options`, which the server stores as sent and
never checks. **Use exactly these, so the LatticeCast web frontend opens the
table correctly**; it shows an unknown `display` as the plain storage type.

| Reading | `type` | `options` | Cell value |
|---|---|---|---|
| text | `text` | none | `"hello"` |
| url | `text` | `{"display": "url"}` | `"https://example.com"` |
| select | `text` | `{"display": "select", "choices": [{"value": "todo", "color": "#9ca3af"}]}` | `"todo"` |
| integer | `int` | none | `42` |
| decimal | `double` | none | `3.5` |
| date | `int` | `{"display": "date"}` | epoch-ms, UTC |
| datetime | `int` | `{"display": "datetime"}` | epoch-ms, UTC |
| tags | `strings` | none | `["a", "b"]` |
| checkbox | `strings` | `{"display": "checkbox"}` | `["T"]` checked, `["F"]` unchecked |
| file | `blob` | `{"kind": "text"}` (or `table`, `image`, `file`) | written through the blob route only |

### Put `display` on the column

Anyone may create or change a table with `curl`; the frontend understands it
only through the column's own `options`. Set `display` when you create the
column, not just cell values in the right shape:

```bash
lc_column_create "$TABLE_ID" '{"name":"Due","type":"int","options":{"display":"date"}}'
# change it later; options are replaced whole, so send choices etc. again
lc_table_config "$TABLE_ID" '{"columns":{"<column_id>":{"options":{"display":"datetime"}}}}'
```

The server does not check `options`: a typo such as `"dispaly"` also succeeds,
and the frontend then shows the plain storage type. Copy the names from the
table above, then read the column back (`lc_table_get`) to confirm them.

### date and datetime

Both store the same thing, an integer instant in UTC epoch-ms, never a date
string. `display` decides what the user sees and picks:

- `date`: a day only. Store the instant that day starts in the user's zone, so
  a viewer in another zone may see the neighbouring day.
- `datetime`: a day and a time, for a moment that matters to the minute.

Convert time zones only in the frontend, for display and input, using an IANA
zone name (`Asia/Taipei`) rather than a fixed `+8`.

### Indexes and views

- **Index**: LatticeCast never adds a column index automatically. The user
  decides which columns get one; do not create one without their choice. One
  column at a time: `POST`/`DELETE /tables/{table_id}/columns/{column_id}/index`,
  list with `GET /tables/{table_id}/indexes`. `text` and `int` get btree,
  `strings` GIN; `double` and `blob` cannot be indexed. Do not promise a
  speed-up: LatticeQL and the grid's row query do not use these indexes yet, and
  creating or dropping one blocks writes to the shared rows table while it runs.
- **Views**: rows of the workspace's `_config` table (see
  [endpoints.md](endpoints.md) and `pm_views.py`).
- **Query several tables at once** instead of one request per table:
  `POST /workspaces/{workspace_id}/lql` with
  `table((t)->{"status" in t.columns}) | filter((r)->{r.status == "todo"})`, or
  `table()` for every table. Rows come back whole; `table_id` tells them apart.
  Columns match by name; naming one that no table of a bare `table()` has is an
  error, so prefer the condition. Needs LatticeCast 0.96.0.
- **No hidden limits**: row lists return everything unless you pass a limit.

## Current Data Contract

Rows use **`row_id`** (BIGINT, auto-increment per table). This was
renamed from `row_number` in v0.40 — the field, JSON key, and URL
segment are all `row_id` now.

```
table identity: table_id (BIGINT identity); table_name is its display name, unique per workspace
row identity:   row_id (BIGINT, per table)
row values:     row_data[column_uuid]
```

PM templates do not contain a `Key` column. Derive the stable display key
from the row type and integer ID: `<type>-<row_id>` (for example
`story-5` or `bug-42`).

PM helpers resolve named template fields to column UUIDs. Use their `pm_*`
operations rather than hand-written curl or hard-coded column IDs.

Each ticket's detailed markdown is its default **doc blob cell**. `pm_read_doc`,
`pm_write_doc`, and `pm_append_doc` resolve that column from the PM schema and
use `/rows/{row_id}/blob/{column_id}`. New non-PM code must likewise address
its selected blob column directly; there are no `/doc` compatibility routes.

`pm_doc_column.py` is the shared resolver for PM helpers, queen, and story gate:
a column with `type=blob, options.kind=text`. The PM template has one,
`Description`; older tables named it `Doc`, which wins if present. Otherwise it
must be the sole text blob: multiple candidates fail rather than guess. Old
`kind=doc` is not supported after V63. Resolve against current schema, not an
old `_doc_col` cache. `lc_blob_upload` accepts an optional fifth MIME-type
argument; Markdown writes delegate to it with `text/markdown`.

## Ensure Running

```bash
lc_status
```

If not running → tell user to `docker compose up -d`. **Do NOT fallback to file-based tracking.**

## Setup Project (used by developing/onboarding)

See [setup.md](setup.md). Summary:

1. Login as admin → get `$ADMIN_TOKEN`
2. `POST /api/v1/admin/users` — create bot user `claude` (admin must do this; auto-create is disabled)
3. Login as `claude` → get `$TOKEN`
4. `POST /api/v1/workspaces` (creates workspace with UUID `workspace_id`)
5. Ask user for team member identifiers
6. `POST /api/v1/workspaces/{ws_uuid}/members` with `{"user_name": "<id>", "role": "member"}`
7. `lc_table_create_from_template` (creates the table with its columns, then its views)
8. Report board URL

## Workspace Membership

Only workspace owners can rename a workspace or manage members. The PM
workspace UUID belongs in `.env` as `WORKSPACE_ID`; use `lc_workspace_*`
helpers rather than treating a workspace name as its identity.

## Query and Mutate Tickets

`pm_get_todo_tasks` returns executable `task`/`bug` rows only.
`pm_require_story_parent` and `pm_require_hive_context` are fail-closed
planning/dispatch gates; do not bypass them with direct row creation.

## Update Ticket Status

**Use `pm_set_status` for an existing ticket. Never use POST to change one:**
POST creates another row. `pm_set_status` PATCHes only the Status column and
leaves every other cell, blobs included, as it was.

Statuses: `todo` → `in_progress` → `testing` → `review` → `merged` (also `debugging` loop)

```bash
pm_set_status <row_id> in_progress
```

## Default Time Rule

When creating a ticket, if `Start Date` or `Due Date` not specified, **default both to today (UTC)**, written as epoch-ms integers (`pm_create_ticket` does this). Never leave empty.

## Ticket Docs

Use `pm_read_doc`, `pm_write_doc`, and `pm_append_doc`; they handle the
default doc blob and timestamped work log. All implementation evidence,
decisions, test results, and recovery state go in the ticket doc continuously.

## Status Flow

```
todo → in_progress → testing → review → merged
                       ↓
                    debugging → testing (loop)

Auto-cascade: all children merged → parent auto-merged
```
