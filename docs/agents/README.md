# docs/agents — technical documentation for coding agents

Optimised for agents, not for humans: dense, exhaustive, link-heavy. Describes the code **as it is now**.
Human-oriented docs: `docs/technical` (Typst, submodule). Requirements: `docs/requirements` (submodule).

## Files (read in this order for a first overview)

| File | Content | Read when |
| --- | --- | --- |
| `overview.md` | System, components, data flow, global invariants INV-* | always first |
| `background.md` | Brief, assumptions, architectures considered and rejected, PostgreSQL evaluation, all measurements, risks, open questions | before design decisions or proposing new infrastructure |
| `code-map.md` | Every source file → purpose, key symbols, requirements, decisions | before touching any file |
| `decisions.md` | Design decisions `d-*` with reasons, requirements served, change rules | before changing structure or behaviour |
| `server.md` | Server modules, request pipeline, full endpoint table | server work |
| `data-model.md` | SQLite schema, constraints, migration rules | schema or query work |
| `layout.md` | System detection (server), reading sequence + view planner (api), system view (client): exact algorithm with all constants, regression numbers | system view / detection work |
| `api-and-ink.md` | `musicus-api` crate: DTOs, status codes, binary ink format, merge | API or annotation work |
| `web-client.md` | Dioxus client: routes, session, bridge.js, reader internals | client work |
| `workflows.md` | Build/test commands, environment pitfalls, recipes, definition of done | before committing |
| `glossary.md` | UI terms English ↔ German (agreed/proposed), key names per language | before writing or translating UI messages |
| `status.md` | Implemented vs. missing, test gaps, known debt | planning new work |
| `check.py` | Consistency checker for this folder (tests: `test_check.py`) | run before every commit |

## Technical docs (`docs/technical/chapters/`): topic → chapter

Update them in the same change (`/AGENTS.md`). Search by concept with this map, then grep for identifiers.

| Topic | Chapter (`<label>`) |
| --- | --- |
| Purpose, audience, other documents, shaping requirements R1–R7, **repository layout table** (top-level paths, `e2e/`, `.devcontainer/`, `scripts/…`) | `01-introduction.typ` |
| Components at run time, how they interact, compile-time dependencies | `02-system-overview.typ` (`<overview>`) |
| `musicus-api`: errors, DTOs, `naming`, `import` proposals, ink format (coordinates, encoding, merge) | `03-api-crate.typ` (`<api>`, `<api-import>`) |
| Server units: config/start, state, db pools, blobs, cache, auth, access, router/middleware, **handler modules = endpoint areas**, error mapping, processors, layout | `04-server.typ` (`<server>`) |
| Data model: entities and relations, tables by area, notable schema choices | `05-data-model.typ` (`<data>`) |
| Web client: sub units, start-up/navigation, `api`, JS bridge, ink, pages (library, reader, inline management, mass import, assignment picker, tag entry) | `06-web-client.typ` (`<client>`) |
| Interaction flows: invite, login, burst download, programme prefetch, upload, archive import, saving annotations, access changes | `07-flows.typ` (`<flows>`, `<flow-…>`) |
| Build, data folder, run-time layout, listening address, container image, operation | `08-deployment.typ` (`<deployment>`) |
| Tests per level (unit, integration, e2e runs), test commands, **CI workflow, test report, coverage, merge gate, history of `main`**, prototypes | `09-quality.typ` (`<quality>`, `<quality-ci>`) |
| Architecture decisions `d-*` (and some `a-*`) for humans | `10-decisions.typ` (`<decisions>`, `<d-…>`) |
| Domain glossary (part, score, grant, set, revision, …; not UI translations) | `11-glossary.typ` (`<glossary>`) |
| System view: detection on the server, reading sequence, views, reader, librarian corrections, limits | `12-system-view.typ` (`<system-view>`) |
| i18n: principles, units (`musicus-i18n`, `locale`, `naming`, `part_index`), phases, languages | `13-i18n.typ` (`<i18n>`) |
| Updates/downgrades: versions, downgrade window, database updates and previews, fallbacks, version marker, update runner, start-up, open clients, backup/restore, **CI checks (db-check)**, release pipeline, platforms, roadmap | `14-updates.typ` (`<updates>`, `<updates-…>`) |

## Reference syntax used everywhere

- Requirement IDs: `G-001` (goal, L1), `F-ACL-001` (feature, L2), `R-ACL-001` (requirement, L3).
  File: `docs/requirements/{goals|features}/<ID>.md` or `docs/requirements/requirements/<area>/<ID>.md`
  (`<area>` = middle part lowercased, e.g. `R-ACL-001` → `requirements/acl/R-ACL-001.md`).
  Machine-readable with statements and all links incl. reverse links: `docs/requirements/requirements.json`.
- Decision IDs: `d-<name>` (same labels as the decision records in `docs/technical/chapters/10-decisions.typ`,
  plus agent-level decisions `a-<name>` that exist only here). Defined in `decisions.md` as `### d-<name>`.
- Invariants: `INV-<n>` defined in `overview.md`.
- Code: repository-relative paths; symbols as `path::symbol`.

## Maintenance protocol (mandatory, see /AGENTS.md)

Same commit as the code change:

1. Update every statement here that the change makes false. Search for the changed symbol/path:
   `grep -rn "<symbol or path>" docs/agents`.
2. New/removed/renamed source file → update `code-map.md` (checked by `check.py`).
3. New endpoint/status code → `server.md` endpoint table and `api-and-ink.md`.
4. Schema change → `data-model.md` + new preview update `crates/musicus-server/migrations/preview/NNNN-<topic>.sql` (a-preview-migrations).
5. New non-obvious choice → `decisions.md` entry (`a-<name>`; or `d-<name>` if also added to the Typst
   decision records) listing requirement IDs it serves and what breaks if changed.
6. Feature done / gap closed / new gap → `status.md`; requirement status in `docs/requirements`.
7. Architecture/pattern, tests/CI, schema, API, deployment/updates, i18n or decision changed → `docs/technical`
   chapters per the map above (submodule branch of the same name, own pull request, then the pointer).
8. Run `python3 docs/agents/check.py` (and `--since <base>` before pushing).

`check.py` verifies: every source file listed in the code map; every listed path exists; every
requirement ID mentioned exists and is not deprecated; every `d-`/`a-` decision referenced is defined;
every `d-` label exists in the technical docs; with `--since REF` (or `--staged`): code changed ⇒ `docs/agents/` changed
(escape hatch `AGENT_DOCS_UNCHANGED`), and a decision section in `decisions.md` added, changed or removed ⇒
a reminder to check `docs/technical` if its pointer did not change (never an error; a-tech-docs-check). Tests: `test_check.py`.
