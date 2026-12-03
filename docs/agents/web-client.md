# Web client (`crates/musicus-web`)

Dioxus 0.7.10, features `web` + `router`; compiled to wasm32 by `dx`; assets `assets/main.css` (via `asset!`), `public/vendor/pdfjs/*` (fetched, gitignored), `js/bridge.js` (wasm-bindgen snippet). Talks only to `/api` (same origin). Persists nothing (INV-10).

## Language and texts (`locale.rs`, `musicus-i18n`; d-i18n-fluent, a-intl-js)

`main` calls `locale::init()` before launching: language = first entry of `navigator.languages` whose primary subtag is
shipped (`musicus_i18n::LANGUAGES`, today `en` and `de`; German is an agent draft under review, a-i18n-german), `en-XA` = pseudo-locale, else English; `<html lang>` = the matched
preference ("en-GB"); nothing stored. Texts: every visible text, placeholder, title, ARIA label, `confirm`/`prompt` text and suggested name is
`musicus_i18n::t::<message_id>(args)` (generated, English fallback per message; R-I18N-010, lint
`scripts/check-ui-literals.py`, pseudo-locale run `e2e/pseudo.mjs`, German run `e2e/german.mjs`); user data is shown as entered. A message
with one bold argument: `ui::WithStrong {text: t::x(ui::MARK, …), strong}`. Fixed option lists carry message
functions (`viewer::COLORS` etc. as `fn() -> String`; layout kinds `kind_name`; import presets
`import::preset_name`, sources `source_text`). Error codes, notes, pattern and ink errors are rendered by `errors.rs`
from `errors.ftl` (a-error-codes). Dates/times: `locale::format_time`/`format_date` = `toLocaleString`/`toLocaleDateString` with
`locale::intl_locale()` (was `"default"`); numbers `format_number` (`Intl.NumberFormat`); `format_size` "1.5 MB" /
"12 KB" (number from `Intl`, unit from the catalogue). `ui` re-exports the three formatters.

## Sorting (a-browser-sort, R-I18N-008)

Every displayed list of names is sorted in the browser with `locale::compare` (`Intl.Collator(<UI language>,
{numeric: true, sensitivity: "base"})`, ties by code point; the interpretation of its answer is the pure `locale::order`);
the server's `ORDER BY … COLLATE NOCASE` is only a stable default and `LIMIT 1000` (library) a cap. The sorting
functions below that do more than sort (`picker::sorted`, `suggest::suggestions`, `names::sorted`, `import::cmp_pieces`,
`import::sorted_join`, `library::sorted`, `instruments::by_family`) take the comparison as a last parameter
`cmp: impl Fn(&str, &str) -> Ordering`; callers pass `locale::compare`, host unit tests a test comparator
(a-sort-parameter).

| List | Where | Order |
| --- | --- | --- |
| library pieces | `library::sorted` | title; or archive number (numbers by value), pieces without number last, then title |
| parts of a piece (library, programme view, piece editor, reader neighbours) | `names::sorted` | composed name (equal names: server order) |
| instruments page | `instruments::by_family` | families (instruments without family "Other" last), then names |
| family suggestions | `instruments.rs` `families` | collator, duplicates ignoring case dropped |
| groups | `groups.rs` | name |
| users | `users::sorted_users` | display name |
| picker options and assigned chips (members, grants, part instruments, programme pieces, review instruments) | `picker::sorted` | label, then id |
| tag / family suggestions | `suggest::suggestions` | rank (prefix, word prefix, contains), then collator |
| import review pieces (before paging), import preview | `import::cmp_pieces` | archive number (none last), then title, then id |
| import review "Instruments to confirm" choices | `import_review.rs` | instrument name |
| readers of a review part | `import::sorted_join` | group name |
| programmes | server | date (not text) |
| programme items, systems, versions, voices | server/data | position / number (not sorted) |

## Routes (`main.rs::Route`)

| Path | Component | Layout | Notes |
| --- | --- | --- | --- |
| `/login` | `pages::login::Login` | none | redirects to `/` once `Session.user` set |
| `/invite/:token` | `pages::login::Invite` | none | GET info, POST password; sets `Session.user` |
| `/about` | `pages::about::About` | none | public "About Musicus" (R-OPS-034): version from `api::version()` (`GET /api/version`) in `#about-version`, licence link (`musicus_api::LICENSE`), source link (`SOURCE_URL`); back link to `/` when logged in, else to `/login`; linked from the login card and the end of `/account` (`.about-link`) |
| `/parts/:id` | `pages::viewer::Viewer` | none (full screen) | reader without programme |
| `/programmes/:pid/parts/:id` | `pages::viewer::ProgrammeViewer` | none | reader with prev/next piece |
| `/` | `pages::library::Library` | `ui::Shell` | librarian/admin: `+ Add piece`, `Edit` per piece and part |
| `/scores/new` | `pages::score_edit::NewScore` | Shell | guided flow (L) |
| `/scores/:id/edit` | `pages::score_edit::EditScore` | Shell | edit piece (L) |
| `/parts/:id/edit` | `pages::score_edit::EditPart` | Shell | edit one part (L); link `Edit systems` next to `Open` |
| `/parts/:id/systems` | `pages::layout_edit::LayoutEditor` | Shell | system editor of the current file (L, R-READ-016; `layout.md`) |
| `/programmes`, `/programmes/:id` | `pages::programmes::{Programmes, ProgrammeView}` | Shell | ProgrammeView prefetches; L: `+ New programme`, `Edit` |
| `/programmes/new`, `/programmes/:id/edit` | `pages::programme_edit::{NewProgramme, EditProgramme}` | Shell | (L) |
| `/instruments` | `pages::instruments::Instruments` | Shell | everyone reads; L adds/edits/deletes |
| `/groups` | `pages::groups::Groups` | Shell | (L); members of a group only editable by admins |
| `/import` | `pages::import::Imports` | Shell | (L) batches + new import (a-import-page) |
| `/import/:id` | `pages::import_review::ImportReview` | Shell | (L) review, commit, undo, resume |
| `/users` | `pages::users::Users` | Shell | (A) |
| `/account` | `pages::account::Account` | Shell | |
| `/manage`, `/manage/:..segments` | redirect → `/` | — | old bookmarks of the removed Manage area |
| `/:..segments` | `NotFound` | none | |

(L) = page shown to librarians/admins only, (A) = admins only; others get `ui::NoAccess`. These are UI conveniences: the
server checks every request (d-inline-management). Static segments (`new`) win over `:id` in the router.

Navigation (`ui::Shell`): `Library`, `Programmes`, `Instruments` for all; `Groups` and `Import` for librarian/admin; `Users` for admin;
then the display name (account) and `Log out`. Links use `active_class: "active"`.

Server serves `index.html` for any non-`/api` path, so deep links work.

## Session (`main.rs`)

`Session {user: Signal<Option<CurrentUser>>, checked: Signal<bool>}` context. Role helpers (not hooks, usable anywhere in a component): `ui::current_role()`, `ui::can_manage()` (librarian/admin), `ui::is_admin()`. `App` calls `GET /api/auth/me` once (again every 3 s while the answer is a network error, 502–504 or the server starts / shuts down, so a reload during an outage does not count as logged out; `checked` stays false meanwhile). `ui::Shell` redirects to `/login` when `checked && user.is_none()`. Logout = `POST /api/auth/logout` then `user = None`. Any 401 elsewhere ⇒ `api::session_lost` ⇒ `location.href = "/login"` (a-unauthorized-reload).

## HTTP (`api.rs`)

`builder()` always adds `x-musicus-csrf: 1` (INV-12). Helpers: `get`, `send/post/put/patch` (JSON), `call` (no body, expects 2xx), `call_json`, `upload` (raw bytes + content type). Every answer is reported to `connection` (see above); `gate()` refuses `get/send/call/call_json/upload` locally while the server announced it is away (`ApiErr {status: 503, code}`); `get_page`/`put_page` are not gated (the reader's flush); `Running` guard counts requests; a successful write clears the unsaved-input flag. Errors → `ApiErr {status, code: Option<ErrorCode>, message}`; `message` comes from `errors.rs` (`api_error_text`: the client's text for the code; for `unknown` or an unparseable body the server's English `message`; status 0 = network, `network_text`). The server sends no prose (a-error-codes); import notes (`note_text`), pattern errors (`pattern_error_text`), ink errors (`ink_error_text`), staged-file problems and commit errors (`code_text`) are rendered there too. English only for now; the later catalogue replaces the arms of these matches. Ink: `get_page(set, page)` → `PageBytes::Found{bytes, revision from ETag}` | `Missing` (204); `put_page(set, page, expected_rev, bytes)` → `SaveOutcome::Saved(rev)` | `Conflict` (409). URLs: `file_url(sha)`, `thumbnail_url(sha)`.

## Server outage and updates (`connection.rs`; a-client-outage, F-OPS-008)

State machine (pure, host tests): `Conn {server, update}`, `server` ∈ `Ready`, `Starting` (announced), `ShuttingDown`
(announced), `Unreachable` (no answer, not announced). Inputs: `State(ServerState)` (event stream or polling;
`ready` with a version ≠ `musicus_api::VERSION` sets `update`), `Answered` (any Musicus answer; ends `Unreachable`
only), `Refused(phase)` (503 `server_starting`/`server_shutting_down`), `Lost` (network error, 502–504 without a
Musicus body, stream silent for 2 s; `ShuttingDown` stays, everything else ⇒ `Unreachable`). `apply` returns
`Then::Flush` on entering `ShuttingDown` (the state is already blocking: **block first, then flush**) and
`Then::Resend` on entering `Ready`. Rules: `announced()` ⇒ every server action blocked (api `gate` answers locally
with the code's text; drawing blocked, `may_draw` false); `Unreachable` ⇒ requests are tried, drawing goes on.

Sources: `bridge::open_events(EVENTS_PATH)` while logged in (closed on logout); `connection::run` (from `App`): reads
`bridge::next_server_event` (`state` JSON, `lost`, `closed` ⇒ after 3 s, once not announced, `GET /api/auth/me`;
OK ⇒ reopen, 401 ⇒ login page); polls `api::health()` + `api::version()` every 3 s while `server != Ready`
(R-OPS-046); every `api.rs` answer is reported. `CONN` (state) and `EFFECT` (counter + last `Then`) are
`GlobalSignal`s, memory only.

Banner: `ui::ConnectionBanner` (fixed at the bottom, `.conn-banner`, `role=status`): "Server is shutting down …",
"Server is starting …", "Server not reachable …", "Musicus has been updated …" + button "Reload now" (`reload()`;
pending pages go out with the `pagehide` keepalive flush).

Reload after an update (R-OPS-048, `may_reload`, checked every 1 s while `update` is set): server `Ready`, not on a
reader path (`/parts/:id`, `/programmes/:pid/parts/:id`; so never while reading or drawing, also not when turning to
the next piece of a programme — it reloads once the user goes to another page), no pending annotation page
(`bridge::has_pending`), no running request (`api::running`, includes import uploads), no unsaved input (bridge flag
set by any `input`/`change` event, cleared by a path change and by every successful write). Otherwise the banner
stays and the old client keeps working.

Unload warning: `bridge::set_unload_warning("away", conn.away())` and `("refused", …)` from the reader; `beforeunload`
warns while pending pages exist and a reason is set (R-OPS-047). Nothing is stored on the device (R-SEC-001).

## Bridge (`bridge.rs` ↔ `js/bridge.js`)

| Rust | JS export | Behaviour |
| --- | --- | --- |
| `prefetch(url) -> impl Future` (eager, a-eager-prefetch) | `prefetch` | `bytes: Map<url, Promise<Uint8Array>>`; `fetch(url, {credentials: same-origin})`; failed promise removed |
| `is_cached(url)` | `isCached` | |
| `page_count(url)` | `pageCount` | opens doc via pdf.js (`docs` Map; `getDocument({data: bytes.slice()})` because pdf.js transfers the buffer to its worker) |
| `pixel_ratio()` | `pixelRatio` | render ratio = `devicePixelRatio` × pinch zoom (`visualViewport.scale`, if > 1.01, rounded up to quarter steps) |
| `pixel_ratio_changed() -> f64` | `pixelRatioChanged` | resolves with the new ratio once it changed and settled 250 ms (`matchMedia('(resolution: …dppx)')` change, window resize, `visualViewport` resize); one shared promise |
| `render_page(url, index, canvas_id, w, h, ratio) -> Option<(css_w, css_h)>` | `renderPage` | fit box in CSS px → `deviceSize` (whole device pixels, same rule as `musicus_api::pixels::device_size`, cap `MAX_CANVAS_PIXELS`); pdf.js viewport scale = pixel width / page width pt (no transform); off-screen canvas; cancels older task for same canvas (`tasks` Map) → null if cancelled; `show` copies it 1:1 and sets CSS size = pixels / ratio, which it returns (a-device-pixels) |
| `render_crop(url, canvas_id, Crop) -> Option<(css_w, css_h)>` | `renderCrop` | system view: renders only the crop (pdf.js viewport `offsetX/Y`, scale = `Crop.size.width` / crop width in pt) into exactly `Crop.size` device pixels in a cached off-screen canvas (key url\|page\|crop\|width\|height; ≤ 24 bitmaps and ≤ 3 × `MAX_CANVAS_PIXELS` pixels, oldest evicted and freed with `width = 0` unless a canvas still wants it), copies it 1:1, CSS size = pixels / ratio; newest request per canvas wins (else null) |
| `prerender_crop(url, Crop)` | `prerenderCrop` | fills the crop cache (next view, same pixel sizes) |
| `retain_only(urls)` | `retainOnly` | drops other bytes/docs (destroys docs) and their crops |
| `set_pending(set, page, rev, bytes)` / `clear_pending` / `has_pending` | `setPending`/`clearPending`/`hasPending` | `pendingPages` Map; copies bytes (a-wasm-view-copy); on `pagehide` sends each with `fetch(PUT, keepalive, If-Match, x-musicus-csrf)` |
| `set_unload_warning(reason, on)` | `setUnloadWarning` | reasons Set; `beforeunload` prevents the unload (browser asks) while `pendingPages` is not empty and a reason is set |
| `open_events(url)` / `close_events()` / `next_server_event()` | `openEvents`/`closeEvents`/`nextServerEvent` | one `EventSource` (`withCredentials`); queue of messages: `state` data, `lost` (error while reconnecting and no state within 2 s), `closed` (browser gave up, e.g. 502/401) |
| `unsaved_input()` / `clear_unsaved_input()` | `unsavedInput`/`clearUnsavedInput` | flag set by capturing `input`/`change` listeners on `document` |
| `keep_awake(on)` | `keepAwake` | screen wake lock; `document.body.dataset.keepAwake` drives re-acquire on `visibilitychange` |
| `toggle_fullscreen()`, `copy_text()` | | |

pdf.js URLs: `/vendor/pdfjs/pdf.min.mjs` + worker `/vendor/pdfjs/pdf.worker.min.mjs` (legacy build, d-pdf-rendering); `getDocument({data, wasmUrl: '/vendor/pdfjs/wasm/'})` for JBIG2/JPEG 2000 scans (a-pdfjs-wasm).

## System layouts (`layouts.rs`)

`thread_local` `HashMap<sha256, FileLayout>` (memory only, R-SEC-001): `load(sha)` returns a cached done/failed layout or
fetches `GET /api/files/{sha}/layout` (pending is not cached); `retain_only(shas)`. `ProgrammeView` loads all layouts
of the programme after `bridge::retain_only` (R-READ-019).

## Ink drawing (`ink.rs`)

`PageBox {width, height, ox, oy, vw, vh}` (CSS px of the displayed page; crop offset and visible size; `PageBox::page(w,h)` = whole page, `PageBox::crop(w,h,x0,y0,x1,y1)`): `canvas_to_page(x,y)` adds the offset, `to_page(x,y)` (page CSS px) → u16 coords, `to_css((u16,u16))`, `len_css(units)`. `prepare(canvas_id, box, ratio)` sizes the canvas to `musicus_api::pixels::device_size(vw, vh, ratio)` (the same whole pixels as the PDF canvas under it), CSS size vw×vh, clears, sets transform (pixels/vw, pixels/vh, translate −offset), so layers are drawn in page CSS px. `draw_layer`: highlighters (alpha 0.35) first, then pens (per-segment width by pressure: `pen_width_css` = len × (0.55 + 0.9·p), p=0 ⇒ 0.5), stamps (glyph, serif), texts. `hit(box, layer, point, radius)` → ids within radius (strokes by segment distance, stamps by centre, text by bounding box). `new_id()` = random u64 from `Math.random`.

## Pages

Management happens in the normal views (d-inline-management): the same components render for every role and add
controls when `ui::can_manage()` / `ui::is_admin()`; members get exactly the member pages.

- `library.rs`: `GET /api/scores[?q=]` (150 ms debounce via `gloo_timers`), `GET /api/instruments` for names; `select.sort` "Sort by title" / "Sort by archive number" (`sorted`: collator on title, or on the number (numbers by value) with none last; signal only, not stored); `ScoreCard` shows `span.archive-number` "No. <n>" before the title; `ScoreCard` (id `score-<id>`; L: `Edit` link + warning tags "no parts yet" / "n parts without PDF") + `PartTile` (L: wrapped in `.part-cell` with an `Edit` link under the `PartLink` tile; tile = thumbnail if `has_thumbnail`); `part_route(part, programme)`. `FOCUS_SCORE: GlobalSignal<Option<i64>>` (memory only) is set by the editors before returning to `/`; `Library` takes it once on mount, highlights that card (`.score.focus`) and scrolls it into view via `document::eval`.
- `programmes.rs`: list (L: `+ New programme`); `ProgrammeView` (L: `Edit`) loads programme, `programme_urls` (unique file URLs in concert order), `bridge::retain_only(urls)`, prefetch chunks of 3, progress `loaded/total/failed` (R-PROG-003, R-PROG-004).
- `forms.rs` (shared by the editors): `ScoreDraft` (form state, `to_input` trims/empties → `None`; `tags: Vec<String>`; `archive_number`, field "Archive number") + `ScoreFields` (tags edited by `TagInput` through `draft.map_mut(|d| &d.tags, |d| &mut d.tags)`, a `WriteSignal`, so every chip change is in the draft synchronously, before a submit handler reads it); `InstrumentPicker` (assignment picker over instruments; without `onsave` it only sets the form's `selected`, with `onsave` the caller persists; no instruments ⇒ link to the Instruments page); `upload_pdf(part, FileData)` (`read_bytes()` → `api::upload`); `PartEditor` (heading = live name; custom name/voices/key + current instruments → `PUT /api/parts/{id}` via `Save part`; instrument changes are saved at once with `PUT /api/parts/{id}` carrying the `saved` (last stored) custom name/voices/key/notes, restored on error, `Saved` for 2.5 s; `notes` are kept, no longer sent as `None`; upload/replace PDF; version list from `GET /api/parts/{id}/versions` in a `<details>`, shown when >1 version or `versions_open`; delete with confirm); `PartFields` + `preview_name` (key `<select>` over `musicus_api::naming::KEYS`, first option "— (concert pitch)" = none, a stored unknown key as "Other: …"; voices `Signal<Vec<String>>` as chips (`TagInput`, label "Voices", a-part-voices); "Custom name (optional)" whose placeholder is the derived name; a-part-names); `NewPartForm` (instruments, then key/voices/custom name, live "Shown as: …"; creates the part, then uploads the chosen PDF in a `spawn`ed task so the next part can be typed meanwhile; reports `(Part, Upload)` via `onstate`; `Upload = NoFile | Running(name) | Done(FileVersion) | Failed(msg)`); `AddedParts` (rows with upload state).
- Part names (`names.rs`, a-client-part-names): the server sends components only; `names::part_name(&Part)` composes the name with `musicus_i18n::name_words()` (library tiles `.part-label`, `AddedParts`, `EditPart` header, layout editor, reader title, programme views), `names::compose` the live preview, `names::review_name` the import review; `names::sorted(&parts)` orders the parts of a piece by that name (library, piece editor, programme neighbours); `names::key_option` the key selection entries; `names::set_name` shows an unnamed annotation set as "My annotations". `AddedParts` adds the instrument names only when a custom name hides them.
- `score_edit.rs`: `NewScore` (step 1 `ScoreFields` → POST score (PUT when going back and forth); step 2 `AddedParts` + `NewPartForm`; `Finish` disabled while uploads run → `FOCUS_SCORE` + `/`; step indicator `Steps`), `EditScore` (details save, `PartEditor` per part, `NewPartForm`, delete piece with confirm "everyone's annotations are deleted"), `EditPart` (loads part + score; `PartEditor` with versions open; delete → `/scores/:id/edit`).
- `programme_edit.rs`: `ProgrammeEditor{id: Option}` behind `NewProgramme`/`EditProgramme`: title/date/notes, ordered items (↑ ↓ ×; `+ Add pieces` = `Picker` over all scores, nothing excluded so encores work, entries already present marked "already in the programme", appended in tick order), save = POST or PUT + `PUT …/items` (a `created` signal prevents a second POST on retry) → programme view; delete → `/programmes`.
- `instruments.rs`: list grouped by family (`by_family`, "Other" last); L: add form (family `SuggestInput` over the known families), `InstrumentRow` inline edit (`PUT`) and delete (409 ⇒ "cannot be deleted because parts still use it").
- `groups.rs`: `Groups` + `GroupEditor` (members only if admin; instrument grants; score grants; create/delete group only admin). Each list is a `SavedList` → `AssignList`; every change (picker closed with new entries, × pressed) is sent at once as the full list (`PUT /api/groups/{id}/members|instrument-grants|score-grants`), controls disabled while it runs, `Saving…` → `Saved` (2.5 s) or error + previous list restored; no Save button.
- `users.rs`: `Users` + `UserRow` (create → invite link shown + copy; role select, only a change sends `role`; a role of a newer release (`UserSummary.role` = `None`) is shown as text "Unknown role (newer version, cannot log in)" without a select (no role change offered); disable/enable; new invite).
- `login.rs`, `account.rs`: forms over auth endpoints.

## Mass import (`pages/import.rs`, `pages/import_review.rs`; a-import-page, a-import-hashing)

- Folder selection: `FolderPicker` = `label.button` with hidden `input[type=file][webkitdirectory][multiple]` (`bridge::pick_folder(id)`) + `.dropzone` (`bridge::drop_folder(id)` awaited in a `use_future` loop; dropped folders walked recursively in JS). File objects stay in `bridge.js` `importFiles` (memory only, R-SEC-001); Rust holds `FolderFile {index, path, size}`. `Selection::new` strips the common root folder (`import::strip_common_root`, becomes the batch name) and keeps `*.pdf`.
- New import: `detect` picks the preset (select shows matched counts per preset; a typed pattern shows as "Own pattern"); `suggest_language` over the part texts preselects German/English ("(suggested)"). Live preview recomputed on every render from `propose` + `review_piece` (instruments and aliases from the API, no pieces/groups ⇒ no existing-piece match), counts green/yellow/red/unmatched, first 12 pieces.
- `send_folder(batch, selection, progress)`: SHA-256 of every file (`bridge::hash_import_file`, 4 MiB slices in WASM) ⇒ `POST /api/import/batches/{id}/files` ⇒ for every requested file `bridge::upload_import_file` (fetch PUT with the `File` as body: streamed by the browser) to `/api/import/files/{id}/content`; 401 ⇒ `/login`; failures counted ("select the folder again"). Resume on the review page: the same picker + `send_folder`; only missing files are uploaded.
- Review: whole `ImportReview` in a signal; edits `PATCH /api/import/items` and replace the returned pieces (`merge_pieces`); the instruments of a part are coloured chips with × plus `picker::Picker` ("+ Add instrument", the instrument picker of the part editor); add/remove sends the whole list `ReviewPart::instrument_picks` ± one entry as `PartOverrides.instruments` (a-import-instruments); the voices are a `VoicesCell` = `TagInput` (separators ",&", noun "voice", labelled "Voices of <path>"), every change sends `PartOverrides.voices`, the server's list replaces the chips when it changes (`use_reactive!`), a refused change puts the stored list back (`patch` returns false), tooltip `source_hint` (a-import-voices); `patch` returns whether the server accepted; alias/instrument creation, commit, undo and resume reload everything. Colours via `--lvl` CSS variable classes `lvl-green|yellow|red|done|skip`; chips `.ichip` in `.ichips` (flex wrap). Layout: `PreviewTable` is `table-layout: fixed` with `colgroup` widths (No. 4rem, title 24 %, composer 15 %, genre 10 %, parts = rest, chips wrap; `min-width: 600px` inside `.table-scroll`); the review table `.import-parts` has min-widths per column (`td.file`/`instruments`/`key`/`voices`/`name`/`readers`) and below 1024 px every row is a grid card with the labels from `data-label`; `.import-piece` has no `overflow` so the picker panel is not clipped.

## Assignment picker (`picker.rs`, a-assign-picker)

Replaces checkbox-per-entry lists. `AssignList {options, assigned, onadd, onremove, add_label, empty, placeholder, busy, status}`: assigned entries as `.chip`s (label + muted detail, `×` button 44 px, `aria-label` `t::common_remove_entry`), sorted with `locale::compare`; `empty` text when none; then `Picker` with the unassigned entries and the `Status`. Persisting is the caller's job.

`Picker {options, label, placeholder, onapply, disabled, none_left}`: toggle button (`aria-expanded`) → transparent fixed `.picker-backdrop` (z 30) + `.picker-panel` (z 31, absolute under the button; ≤ 600 px: fixed sheet under the top bar, dimmed backdrop). Panel: search `input[role=combobox]` focused on mount (`MountedData::set_focus`), listbox (`aria-multiselectable`) of `div[role=option][tabindex=-1][aria-selected]` with a check box glyph, footer `n selected` + `Add n` / `Close`. Filter: query folded and split at whitespace, every term must occur in the entry's folded label + detail + extra text (`fold`: NFD via `js_sys::JsString::normalize`, combining marks dropped, ß→ss etc.). Ticked ids kept in tick order (also when filtered out). Closing — backdrop click/tap, Escape anywhere in the panel, `Add n`/`Close` — calls `onapply(ticked)` if any, clears query; keyboard closes return focus to the toggle. There is no cancel: unticking before closing or × afterwards undoes. Keys: search field ↓ → first option, Enter → toggles the first match (prevent_default, so the surrounding form is never submitted); option ↓/↑ move focus (↑ on the first → search field), Enter/Space toggle, a printable key appends to the query and refocuses the search. The backdrop swallows the outside click (it only closes): an editor cannot unmount mid-save and a click on Save/another group is not half-applied.

Users: group members (label display name, detail username), instrument grants and part instruments (name, family), score grants (title, composer; subtitle/arranger/archive number searched), programme pieces (title, composer; subtitle/arranger/archive number searched; options not reduced).

## Tag entry (`tag_input.rs`, a-tag-input)

`TagInput {tags: WriteSignal<Vec<String>>, labelledby, placeholder, entries = Entries::Tags (remove button `t::common_tag_remove`, `Voices`: `t::common_voice_remove`), separators = ",", maxlength}` inside `div.tag-input[role=group]` styled like an input. Children: one `span.tag.tag-chip` per tag (text `.tag-text`, `button.tag-remove` "×", `aria-label` from `entries`, 44 px hit area via `::after`) and one `input.tag-entry` at `cursor` (index among chips; `END = usize::MAX` = after the last chip, so tags loaded later keep the input at the end). Keyed list (`chip-<lowercase>`, `entry`), so moving the input is a DOM move; it is refocused with `requestAnimationFrame`.

- Same component for the voices of a part (`forms::PartFields`, a-part-voices): `entries: Entries::Voices`, `separators: ",&"` ("&" is the separator of derived names, so typing "1 & 2" gives two chips), `maxlength` 20; no suggestions. Everything below that says "comma" means any character of `separators`.
- Commit (`add`): split at commas, trim, skip empty, skip duplicates ignoring case (that chip gets `.flash` for 0.9 s), insert at the input's place. Triggers: keydown `,` (prevented), Enter (always prevented: never submits the form), Tab (not prevented), blur (so a tag typed without comma is kept when the user clicks Save/Next), and the input event when the value contains a comma (Android keyboards send `Unidentified` keydowns): text before the last comma becomes chips, the rest stays typed; if the value grew by more than one character at once (paste, keyboard suggestion) everything becomes chips.
- Caret moves: ←/→/Home/End only when the input is empty; Backspace with the caret at 0 removes the chip before, Delete with the caret at the end the chip after (caret read synchronously through `web_sys::HtmlInputElement::selection_start/end`). Clicking a chip puts the input after it; clicking free space puts it at the end. Chip removal and placement look chips up by text, because a blur just before the click may already have inserted a chip.

## Suggestions (`suggest.rs`, a-tag-suggest)

`suggestions(all, query, exclude, cmp)`: `picker::fold` (case, diacritics); rank 0 = starts with the query, 1 = a word starts with it (words split at every non-alphanumeric character), 2 = contains it; within a rank by `cmp` (callers: `locale::compare`), max 8; entries in `exclude` (ignoring case) dropped; empty query ⇒ none. `on_key(e, items, open, active)`: ↓/↑ cycle `active` (nothing active until pressed, so Enter keeps its normal meaning), Enter/Tab with an active item take it (prevented), Escape closes (prevented, propagation stopped) ⇒ `(handled, taken)`. `SuggestList`: `ul.suggest[role=listbox]`, items `li[role=option][id=<list>-<i>]`, `onmousedown` prevented (the input keeps focus, so the tag input's blur-commit does not fire), click takes. `SuggestInput {value, options, placeholder, label, required}`: input `role=combobox` + list in `.suggest-wrap`; open on input, closed on blur/take/Escape; hides a single suggestion equal to the value.

`TagInput` (prop `suggestions`): the input sits in `span.tag-entry-wrap` (positioned), the list hangs under it wherever it is among the chips; options = known tags minus chosen ones; a taken suggestion goes through `add` like typed text; comma/Enter without an active suggestion commit the typed text. `ScoreFields` loads the known tags with `GET /api/tags`.

## Reader (`pages/viewer.rs`) — most complex unit

Page view or system view (F-READ-003): the exact view algorithm, signals/memos (`settings`, `layout`, `items`,
`views`, `view_idx`, `crops`, `anchor`), rendering of one contiguous crop of the original page per page segment, ink per segment (`Target`), swipe and the reader settings
switch are described in `layout.md` § Client. Bar: `☰ Systems` toggle (`aria-pressed`), in system view a
`select.staff-size` (`aria-label "Staff size"`, S/M/L/XL); changes update `Session.user.reader` and PUT
`/api/auth/reader-settings`. Banner `.banner.info` while the layout is pending/failed. `.system-view[data-view]`.

Load: `ViewerPage` → `load(id, pid)`: `GET /api/parts/{id}`, `GET /api/scores/{score_id}`, `GET /api/parts/{id}/annotation-sets`, optional `GET /api/programmes/{pid}` → `Reader`.

Signals: `sets`, `active` (set id), `page`, `page_total`, `stage` (size from `onresize`), `page_box`, `mode` (Read/Draw), `tool`, colours/widths, `show_ink`, `status` (SaveStatus), `error`, `menu`, `version` (redraw trigger). Memo `url`: file of active set (may be an old version) else current file.

Non-signal state (d-reader-store): `store: Rc<RefCell<Store>>`, `Store.pages: HashMap<(set_id, page), PageState>`; `PageState {layer, revision, base_ids, loaded, unreadable, generation, saved_generation, saving, undo, redo}`; `live: Rc<RefCell<Live>>` (current stroke, pointer id, `pen_seen`).

Signal `ratio` (= `bridge::pixel_ratio()`, updated by a task looping on `bridge::pixel_ratio_changed()`): browser zoom, a window moved to another screen and pinch zoom re-render page and crops (a-device-pixels).

Effects: url → `page_count`; (url, stage, page, ratio) → `render_page` into `page-canvas` (box = stage − 8 px) → `page_box` (CSS size returned by the bridge = pixels / ratio); (active, page) → `load_page`; (version, page_box, show_ink, active, page, ratio) → `ink::draw_layer(…, ratio)` into `ink-canvas`. On mount: `keep_awake(true)`, prefetch next piece. On drop: flush dirty pages with `spawn_forever(save_page…)`, `keep_awake(false)`; keyboard listener removed.

`load_page(store, key)`: GET page; decode (fails, e.g. a newer ink format ⇒ `unreadable = true`, layer/undo/redo emptied, pending copy cleared, error banner "Could not load annotations: …"; `change` then refuses every edit of that page with `reader-annotations-page-locked`, so nothing overwrites the stored layer, R-OPS-041); if local objects were drawn before load finished ⇒ `merge(∅, local, server)`; set `revision`, `base_ids`, `loaded`.

`save_page(store, key)` (≤5 iterations, touches no signals): skip if clean/saving/not loaded; PUT with `revision`; Saved ⇒ `revision`, `base_ids = ids(sent layer)`, `saved_generation = generation_sent`, `sync_pending`, stop if no newer changes; Conflict ⇒ GET server, `layer = merge(base_ids, layer, server)`, `base_ids = ids(server)`, `revision = server rev`, `generation += 1`, `sync_pending`, retry.

Server away (a-client-outage): pointer-down, undo/redo refused while `!CONN.may_draw()` (ink canvas not `active`, tool bar "Drawing paused"); a stroke begun before is finished and saved; `save(key, delay)` saves at once while `ShuttingDown`; effect on `EFFECT`: `Flush` ⇒ `save(key, false)` for every dirty page, `Resend` ⇒ `load_page` (if not loaded) then save; the layer-load effect skips while announced and re-runs when not. `save_page` failing with a 4xx other than 401/408/429 sets `PageState.refused` (e.g. `invalid_ink` from a server updated meanwhile; cleared by the next successful save): banner `reader-annotations-refused`, unload warning `refused`, the layer stays in memory, never dropped. While `away` with dirty pages: banner `reader-annotations-kept`. No ink conversion exists; never remove an old ink decoder (cheap safety net for clients older than the server).

`change(key, f)`: apply f to PageState → push undo action, clear redo, `generation += 1`, `sync_pending`, bump `version`, schedule `save(key, delay=true)` (1500 ms; skipped if generation changed meanwhile). `add_object`: if no active set ⇒ POST new set (name = programme title, else none = the unnamed set shown as "My annotations"; linked programme) then add. `erase_at` removes all hit ids (one `Action::Remove`). `undo_redo` inverts `Add`/`Remove` actions.

Input on `ink-canvas` / `crop-ink-{k}` (pointer events active only in Draw mode via CSS class; each handler gets a `Target {page, bx, canvas}`): pen/highlighter collect points (page CSS px via `canvas_to_page` + pressure; mouse ⇒ pressure 0), paint segments live (a-live-ink), on up convert to page coords (dedupe consecutive equal points, cap 20 000) ⇒ `Stroke::from_points`; touch ignored after a pen was seen (R-ANN-004); eraser on down/move; stamp on down; text via `prompt`.

Navigation `turn(delta)`: flush dirty pages immediately; in the system view by view (see `layout.md`); else `page+delta < 0` ⇒ previous piece route; `≥ page_total` ⇒ next piece route; else set page. Tap zones in Read mode: x < 1/3 width ⇒ −1, > 2/3 ⇒ +1 (ignored for 400 ms after a swipe). Swipe (pointer down/up on the stage, Read mode, |dx| ≥ 60 px and > 2|dy|): left ⇒ +1, right ⇒ −1 (R-READ-009). Keys via `document::eval` listener (stored in `window.__musicusKeys`, ignores INPUT/TEXTAREA/SELECT): ArrowLeft/ArrowUp/PageUp ⇒ −1; ArrowRight/ArrowDown/PageDown/Space ⇒ +1 (R-READ-002). `neighbours(programme, part)`: previous/next item with a part that has a file, preferring shared instrument (R-READ-005).

Sets menu: radio list (shows "default" and outdated `v<n>` tags), New, Duplicate (`copy_from`), Rename, Make default, Use for this programme, Delete; banner offers `migrate` when `set.file_version != part.file.version` (R-ANN-016). `choose_set`: programme-linked set ⇒ default ⇒ first (R-ANN-009).
