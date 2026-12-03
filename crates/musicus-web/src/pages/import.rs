//! Mass import (librarians, F-LIB-004): the list of import batches and a new
//! import — select or drop a folder, choose the pattern with a live preview
//! (the same rules the server applies, `musicus_api::import`), then hash and
//! upload the files. The review of a batch is `import_review.rs`.
//! Nothing is stored on the device: the selected files live only in the
//! bridge's memory while the page is open (R-SEC-001).

use crate::{
    Route, api,
    bridge::{self, FolderFile},
    ui::{ErrorBox, Loading, NoAccess, can_manage, confirm, format_size, format_time},
};
use dioxus::prelude::*;
use gloo_net::http::Method;
use musicus_api::{
    Id, ImportBatch, ImportFileInput, Instrument, InstrumentAlias, NewImportBatch, RegisterImportFiles,
    RegisteredImportFiles,
    import::{
        Language, Level, detect, is_pdf_name,
        parts::suggest_language,
        pattern::{PRESETS, Pattern},
        review::{
            Alias, FileState, ItemState, Library, PartInput, PartOverrides, PieceOverrides, ReviewPiece, StagedFile,
            propose, review_piece,
        },
        strip_common_root,
    },
};
use musicus_i18n::t;

/// Where an upload of a folder stands.
#[derive(Clone, PartialEq, Debug)]
pub enum Progress {
    Idle,
    Hashing { done: usize, total: usize },
    Registering,
    Uploading { done: usize, total: usize, failed: usize, name: String },
    Finished { uploaded: usize, failed: usize, skipped: usize },
    Failed(String),
}

/// The PDFs of a selected folder, paths relative to it.
#[derive(Clone, PartialEq, Debug, Default)]
pub struct Selection {
    pub root: Option<String>,
    pub files: Vec<FolderFile>,
    /// Other files (not PDF), ignored.
    pub ignored: usize,
}

impl Selection {
    pub fn new(all: Vec<FolderFile>) -> Self {
        let paths: Vec<String> = all.iter().map(|f| f.path.clone()).collect();
        let (root, relative) = strip_common_root(&paths);
        let total = all.len();
        let files: Vec<FolderFile> = all
            .into_iter()
            .zip(relative)
            .filter(|(_, p)| is_pdf_name(p))
            .map(|(f, path)| FolderFile { path, ..f })
            .collect();
        Self { root, ignored: total - files.len(), files }
    }

    pub fn paths(&self) -> Vec<String> {
        self.files.iter().map(|f| f.path.clone()).collect()
    }
}

/// Hashes the selected files, registers them with the batch and uploads
/// what the server does not have yet (one file at a time, streamed).
pub async fn send_folder(batch_id: Id, selection: Selection, mut progress: Signal<Progress>) {
    let total = selection.files.len();
    let mut list = Vec::with_capacity(total);
    for (done, f) in selection.files.iter().enumerate() {
        progress.set(Progress::Hashing { done, total });
        match bridge::hash_import_file(f.index, f.size).await {
            Ok(sha256) => list.push(ImportFileInput { path: f.path.clone(), size_bytes: f.size as i64, sha256 }),
            Err(e) => return progress.set(Progress::Failed(t::import_read_failed(&f.path, e.to_string()))),
        }
    }
    progress.set(Progress::Registering);
    let registered: RegisteredImportFiles =
        match api::post(&format!("/api/import/batches/{batch_id}/files"), &RegisterImportFiles { files: list }).await {
            Ok(r) => r,
            Err(e) => return progress.set(Progress::Failed(e.message)),
        };
    let todo = registered.upload.len();
    let mut failed = 0;
    for (done, u) in registered.upload.iter().enumerate() {
        progress.set(Progress::Uploading { done, total: todo, failed, name: u.path.clone() });
        let Some(f) = selection.files.iter().find(|f| f.path == u.path) else {
            failed += 1;
            continue;
        };
        let running = api::start_running();
        let sent = bridge::upload_import_file(f.index, &format!("/api/import/files/{}/content", u.id)).await;
        drop(running);
        match sent {
            Ok((status, _)) if (200..300).contains(&status) => {}
            Ok((401, _)) => {
                let _ = web_sys::window().map(|w| w.location().set_href("/login"));
                return;
            }
            _ => failed += 1,
        }
    }
    progress.set(Progress::Finished { uploaded: todo - failed, failed, skipped: registered.files.duplicate as usize });
}

/// Progress of [`send_folder`] as text and bar.
#[component]
pub fn ProgressView(progress: Progress) -> Element {
    let (text, value) = match &progress {
        Progress::Idle => return rsx! {},
        Progress::Hashing { done, total } => (t::import_progress_hashing(*done, *total), Some((*done, *total))),
        Progress::Registering => (t::import_progress_registering(), None),
        Progress::Uploading { done, total, failed, name } => {
            (t::import_progress_uploading(*done, *total, *failed, name), Some((*done, *total)))
        }
        Progress::Finished { uploaded, failed, skipped } => {
            (t::import_progress_finished(*uploaded, *skipped, *failed), None)
        }
        Progress::Failed(e) => return rsx! { ErrorBox { message: e.clone() } },
    };
    rsx! {
        div { class: "import-progress", role: "status", "aria-live": "polite",
            match value {
                Some((done, total)) => rsx! { progress { max: "{total.max(1)}", value: "{done}" } },
                None if matches!(progress, Progress::Finished { .. }) => rsx! {},
                None => rsx! { progress {} },
            }
            span { "{text}" }
        }
    }
}

/// "Select folder…" plus a drop zone. Calls `onfiles` with every file of the
/// chosen folder (all types; [`Selection::new`] keeps the PDFs).
#[component]
pub fn FolderPicker(onfiles: EventHandler<Vec<FolderFile>>, #[props(default)] disabled: bool) -> Element {
    let ids = use_hook(|| {
        let n = crate::picker::unique_id();
        (format!("folder-input-{n}"), format!("folder-drop-{n}"))
    });
    let (input_id, zone_id) = ids.clone();
    // Waits for drops as long as the picker is shown.
    use_future(move || {
        let zone = ids.1.clone();
        async move {
            loop {
                let files = bridge::drop_folder(&zone).await;
                if !files.is_empty() {
                    onfiles.call(files);
                }
            }
        }
    });
    let input_for_change = input_id.clone();
    rsx! {
        div { class: "dropzone", id: "{zone_id}",
            label { class: if disabled { "button primary disabled" } else { "button primary" },
                {t::import_select_folder()}
                input { id: "{input_id}", r#type: "file", hidden: true, multiple: true, disabled,
                    "webkitdirectory": "true", "directory": "true",
                    onchange: move |_| {
                        let files = bridge::pick_folder(&input_for_change);
                        if !files.is_empty() {
                            onfiles.call(files);
                        }
                    } }
            }
            span { class: "muted", {t::import_drop_folder()} }
        }
    }
}

/// `/import`: batches and a new import.
#[component]
pub fn Imports() -> Element {
    if !can_manage() {
        return rsx! { NoAccess {} };
    }
    let mut reload = use_signal(|| 0u32);
    let batches = use_resource(move || {
        reload();
        api::get::<Vec<ImportBatch>>("/api/import/batches")
    });
    rsx! {
        main {
            div { class: "page-head",
                h1 { {t::import_title()} }
            }
            p { class: "muted",
                {t::import_intro()}
            }
            NewImport {}
            h2 { {t::import_earlier()} }
            match &*batches.read() {
                None => rsx! { Loading {} },
                Some(Err(e)) => rsx! { ErrorBox { message: e.message.clone() } },
                Some(Ok(list)) if list.is_empty() => rsx! { p { class: "muted", {t::import_none()} } },
                Some(Ok(list)) => rsx! {
                    ul { class: "batch-list",
                        for b in list.iter() {
                            BatchRow { key: "{b.id}", batch: b.clone(), ondelete: move |_| reload += 1 }
                        }
                    }
                },
            }
        }
    }
}

#[component]
fn BatchRow(batch: ImportBatch, ondelete: EventHandler<()>) -> Element {
    let id = batch.id;
    let mut error = use_signal(|| None::<String>);
    let delete = move |_| async move {
        if !confirm(&t::import_forget_confirm()) {
            return;
        }
        match api::call(Method::DELETE, &format!("/api/import/batches/{id}")).await {
            Ok(()) => ondelete.call(()),
            Err(e) => error.set(Some(e.message)),
        }
    };
    let f = &batch.files;
    let who = batch.created_by.clone().map(t::import_batch_by).unwrap_or_default();
    rsx! {
        li { class: "row",
            div { class: "grow",
                Link { to: Route::ImportReview { id }, strong { "{batch.name}" } }
                div { class: "muted small", {t::import_batch_line(format_time(batch.created_at), who, batch.pieces, batch.committed, f.total)} }
                if f.pending + f.failed > 0 {
                    div { class: "warn-text small", {t::import_batch_missing(f.pending + f.failed)} }
                }
                if let Some(e) = error() { div { class: "error-text small", "{e}" } }
            }
            Link { class: "button", to: Route::ImportReview { id }, {t::import_review()} }
            button { class: "link danger", onclick: delete, {t::import_forget()} }
        }
    }
}

/// Preview of a pattern on the selected files: the same proposal and colours
/// the server will compute (without the comparison with existing pieces).
pub struct Preview {
    pub pieces: Vec<ReviewPiece>,
    pub unmatched: Vec<String>,
    pub error: Option<String>,
}

pub fn preview(
    paths: &[String],
    pattern: &str,
    language: Language,
    instruments: &[Instrument],
    aliases: &[Alias],
) -> Preview {
    let pattern = match Pattern::parse(pattern) {
        Ok(p) => p,
        Err(e) => {
            return Preview { pieces: vec![], unmatched: vec![], error: Some(crate::errors::pattern_error_text(&e)) };
        }
    };
    let (proposed, unmatched) = propose(&pattern, language, paths);
    let lib = Library { instruments, aliases, scores: &[], groups: &[] };
    let none = PartOverrides::default();
    let pieces = proposed
        .iter()
        .enumerate()
        .map(|(i, p)| {
            let parts = p
                .parts
                .iter()
                .enumerate()
                .map(|(k, g)| PartInput {
                    id: k as Id,
                    guess: g,
                    overrides: &none,
                    file: StagedFile {
                        id: k as Id,
                        path: g.path.clone(),
                        size_bytes: 0,
                        sha256: String::new(),
                        state: FileState::Uploaded,
                        page_count: None,
                        has_thumbnail: false,
                        staves: None,
                        problem: None,
                    },
                    state: ItemState::Pending,
                    part_id: None,
                })
                .collect();
            review_piece(i as Id, ItemState::Pending, &p.piece, &PieceOverrides::default(), None, parts, &lib)
        })
        .collect();
    Preview { pieces, unmatched, error: None }
}

/// Counts of green, yellow and red pieces.
pub fn level_counts(pieces: &[ReviewPiece]) -> (usize, usize, usize) {
    let n = |l| pieces.iter().filter(|p| p.state == ItemState::Pending && p.level == l).count();
    (n(Level::Green), n(Level::Yellow), n(Level::Red))
}

/// The name a part will get, or its file-name text while an instrument is unknown.
pub fn part_label(part: &musicus_api::import::review::ReviewPart) -> String {
    if part.instruments.iter().any(|i| i.instrument_id.is_none()) || part.instruments.is_empty() {
        format!("“{}”", part.text)
    } else {
        crate::names::review_name(part)
    }
}

/// Order of review pieces (a-browser-sort): by archive number, pieces
/// without one after those with one, then by title, both with `cmp`
/// (`locale::compare`: the UI language's collation, numbers by value), then
/// by id.
pub fn cmp_pieces(
    a: &ReviewPiece,
    b: &ReviewPiece,
    compare: impl Fn(&str, &str) -> std::cmp::Ordering,
) -> std::cmp::Ordering {
    let text = |f: &musicus_api::import::review::Field| f.value.clone().unwrap_or_default();
    let (na, nb) = (text(&a.number), text(&b.number));
    na.is_empty()
        .cmp(&nb.is_empty())
        .then_with(|| compare(&na, &nb))
        .then_with(|| compare(&text(&a.title), &text(&b.title)))
        .then(a.id.cmp(&b.id))
}

/// Names joined with ", " in the order of `cmp` (`locale::compare`: the UI
/// language's order).
pub fn sorted_join(names: &[String], cmp: impl Fn(&str, &str) -> std::cmp::Ordering) -> String {
    let mut v = names.to_vec();
    v.sort_by(|a, b| cmp(a, b));
    v.join(", ")
}

/// Name of a structure preset in the UI language (the shared crate's English
/// name for an unknown id).
pub fn preset_name(p: &musicus_api::import::pattern::Preset) -> String {
    match p.id {
        "folder" => t::import_preset_folder(),
        "flat-number" => t::import_preset_flat_number(),
        "flat-title" => t::import_preset_flat_title(),
        _ => p.name.to_owned(),
    }
}

/// The first 12 pieces of the preview in display order.
fn preview_pieces(pieces: &[ReviewPiece]) -> Vec<ReviewPiece> {
    let mut v: Vec<&ReviewPiece> = pieces.iter().collect();
    v.sort_by(|a, b| cmp_pieces(a, b, crate::locale::compare));
    v.into_iter().take(12).cloned().collect()
}

pub fn level_class(level: Level) -> &'static str {
    match level {
        Level::Green => "lvl-green",
        Level::Yellow => "lvl-yellow",
        Level::Red => "lvl-red",
    }
}

/// A new import: folder, pattern, language, preview, start.
#[component]
fn NewImport() -> Element {
    let nav = navigator();
    let mut selection = use_signal(Selection::default);
    let mut pattern = use_signal(|| PRESETS[0].pattern.to_owned());
    let mut language = use_signal(Language::default);
    let mut suggested = use_signal(|| None::<Language>);
    let progress = use_signal(|| Progress::Idle);
    let mut error = use_signal(|| None::<String>);
    let instruments = use_resource(|| api::get::<Vec<Instrument>>("/api/instruments"));
    let aliases = use_resource(|| api::get::<Vec<InstrumentAlias>>("/api/import/aliases"));

    let choose = move |all: Vec<FolderFile>| {
        let sel = Selection::new(all);
        let paths = sel.paths();
        let fits = detect(&paths);
        if let Some(best) = fits.first().filter(|f| f.matched > 0) {
            pattern.set(best.preset.pattern.to_owned());
            let p = Pattern::parse(best.preset.pattern).expect("presets are valid");
            let texts: Vec<String> = paths.iter().filter_map(|x| p.matches(x)).map(|f| f.part).collect();
            let lang = suggest_language(texts.iter().map(String::as_str));
            suggested.set(lang);
            language.set(lang.unwrap_or_default());
        }
        error.set(None);
        selection.set(sel);
    };

    let busy = !matches!(progress(), Progress::Idle | Progress::Failed(_));
    let sel = selection();
    let fits = detect(&sel.paths());
    let instruments_list = match &*instruments.read() {
        Some(Ok(l)) => l.clone(),
        _ => vec![],
    };
    let alias_list: Vec<Alias> = match &*aliases.read() {
        Some(Ok(l)) => l.iter().map(|a| Alias { alias: a.alias.clone(), instrument_id: a.instrument_id }).collect(),
        _ => vec![],
    };
    let shown = preview(&sel.paths(), &pattern(), language(), &instruments_list, &alias_list);
    let (green, yellow, red) = level_counts(&shown.pieces);

    let start = move |_| async move {
        let sel = selection();
        let name = sel.root.clone().unwrap_or_else(t::import_title);
        let input = NewImportBatch { name, pattern: pattern(), language: language() };
        let batch: ImportBatch = match api::post("/api/import/batches", &input).await {
            Ok(b) => b,
            Err(e) => return error.set(Some(e.message)),
        };
        send_folder(batch.id, sel, progress).await;
        bridge::clear_import_files();
        if !matches!(progress(), Progress::Failed(_)) {
            nav.push(Route::ImportReview { id: batch.id });
        }
    };

    rsx! {
        section { class: "card import-new",
            h2 { {t::import_new()} }
            FolderPicker { onfiles: choose, disabled: busy }
            if !sel.files.is_empty() {
                p { class: "small",
                    strong { {t::import_pdf_files(sel.files.len())} }
                    if let Some(r) = &sel.root { {t::import_in_folder(r)} }
                    if sel.ignored > 0 { span { class: "muted", {t::import_ignored(sel.ignored)} } }
                }
                div { class: "grid",
                    label { {t::import_structure()}
                        select {
                            onchange: move |e: FormEvent| pattern.set(e.value()),
                            for f in fits.iter() {
                                option { value: "{f.preset.pattern}", selected: pattern() == f.preset.pattern,
                                    {t::import_structure_option(preset_name(f.preset), f.matched, sel.files.len())} }
                            }
                            if !PRESETS.iter().any(|p| p.pattern == pattern()) {
                                option { value: "{pattern}", selected: true, {t::import_own_pattern()} }
                            }
                        }
                    }
                    label { {t::import_naming_language()}
                        select {
                            onchange: move |e: FormEvent| language.set(Language::parse(&e.value()).unwrap_or_default()),
                            option { value: "de", selected: language() == Language::De,
                                if suggested() == Some(Language::De) { {t::import_language_de_suggested()} } else { {t::import_language_de()} } }
                            option { value: "en", selected: language() == Language::En,
                                if suggested() == Some(Language::En) { {t::import_language_en_suggested()} } else { {t::import_language_en()} } }
                        }
                    }
                    label { class: "wide", {t::import_pattern()}
                        input { class: "mono", value: "{pattern}", spellcheck: false,
                            oninput: move |e| pattern.set(e.value()) }
                        span { class: "muted small",
                            {t::import_pattern_hint("{number} {title} {composer} {arranger} {genre} {part}", "{*}")}
                        }
                    }
                }
                if let Some(e) = &shown.error {
                    div { class: "error", role: "alert", "{e}" }
                } else {
                    p { class: "import-summary",
                        {t::import_summary_pieces(shown.pieces.len())}
                        span { class: "count lvl-green", {t::import_count_ready(green)} } " · "
                        span { class: "count lvl-yellow", {t::import_count_check(yellow)} } " · "
                        span { class: "count lvl-red", {t::import_count_complete(red)} }
                        if !shown.unmatched.is_empty() {
                            " · "
                            span { class: "count lvl-red", {t::import_count_unmatched(shown.unmatched.len())} }
                        }
                    }
                    PreviewTable { pieces: preview_pieces(&shown.pieces), more: shown.pieces.len().saturating_sub(12) }
                    if !shown.unmatched.is_empty() {
                        details { class: "small",
                            summary { {t::import_unmatched_files()} }
                            ul { for p in shown.unmatched.iter().take(50) { li { class: "mono", "{p}" } } }
                        }
                    }
                }
                ProgressView { progress: progress() }
                if let Some(e) = error() { ErrorBox { message: e } }
                div { class: "actions",
                    span { class: "muted small", {t::import_size_to_check(format_size(sel.files.iter().map(|f| f.size as i64).sum()))} }
                    button { class: "primary", disabled: busy || shown.error.is_some() || shown.pieces.is_empty(), onclick: start,
                        {t::import_upload_and_review()}
                    }
                }
            }
        }
    }
}

/// A few proposed pieces with their parts, coloured.
#[component]
fn PreviewTable(pieces: Vec<ReviewPiece>, more: usize) -> Element {
    rsx! {
        // Fixed widths for number, title, composer and genre; the parts take
        // the rest and wrap onto several lines.
        div { class: "table-scroll",
        table { class: "import-preview",
            colgroup { col { class: "no" } col { class: "title" } col { class: "composer" } col { class: "genre" } col { class: "preview-parts" } }
            thead { tr { th { {t::import_col_number()} } th { {t::library_field_title()} } th { {t::library_field_composer()} } th { {t::library_field_genre()} } th { {t::import_col_parts()} } } }
            tbody {
                for p in pieces.iter() {
                    tr { key: "{p.id}", class: level_class(p.level),
                        td { class: level_class(p.number.level), {p.number.value.clone().unwrap_or_default()} }
                        td { class: level_class(p.title.level), {p.title.value.clone().unwrap_or_else(t::import_title_missing)} }
                        td { {p.composer.value.clone().unwrap_or_default()} }
                        td { {p.genre.value.clone().unwrap_or_default()} }
                        td { class: "preview-parts",
                            div { class: "ichips",
                                for (i, part) in p.parts.iter().enumerate() {
                                    span { key: "{i}", class: "ichip {level_class(part.level)}", title: "{part.text}", {part_label(part)} }
                                }
                            }
                        }
                    }
                }
            }
        }
        }
        if more > 0 { p { class: "muted small", {t::import_more_pieces(more)} } }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use musicus_api::import::review::Field;
    use musicus_api::naming::natural_cmp;

    fn field(v: Option<&str>) -> Field {
        Field { value: v.map(str::to_owned), ..Field::default() }
    }

    fn piece(id: Id, number: Option<&str>, title: &str) -> ReviewPiece {
        ReviewPiece {
            id,
            state: ItemState::Pending,
            level: Level::Green,
            number: field(number),
            title: field(Some(title)),
            composer: Field::default(),
            arranger: Field::default(),
            genre: Field::default(),
            suggestion: None,
            target: None,
            score: None,
            notes: Vec::new(),
            parts: Vec::new(),
        }
    }

    fn order(pieces: &[ReviewPiece], cmp: impl Fn(&str, &str) -> std::cmp::Ordering + Copy) -> Vec<Id> {
        let mut v: Vec<&ReviewPiece> = pieces.iter().collect();
        v.sort_by(|a, b| cmp_pieces(a, b, cmp));
        v.into_iter().map(|p| p.id).collect()
    }

    #[test]
    fn pieces_by_number_then_without_number_by_title() {
        let pieces = [
            piece(1, None, "Zebra"),
            piece(2, Some("304"), "Alpha"),
            piece(3, None, "Anthem"),
            piece(4, Some("28"), "Yankee"),
            piece(5, Some(""), "Blank number"),
        ];
        // Numbers by the comparison ("28" before "304" by value); an empty
        // number counts as none.
        assert_eq!(order(&pieces, natural_cmp), [4, 2, 3, 5, 1]);
        // The comparison really orders numbers and titles; "none last" stays.
        assert_eq!(order(&pieces, |a: &str, b: &str| b.cmp(a)), [2, 4, 1, 5, 3]);
    }

    #[test]
    fn pieces_with_equal_number_go_by_title_then_by_id() {
        let pieces = [piece(9, Some("7"), "March"), piece(8, Some("7"), "Hymn"), piece(6, Some("7"), "March")];
        assert_eq!(order(&pieces, str::cmp), [8, 6, 9]);
    }

    #[test]
    fn the_comparison_decides_ties_before_the_id() {
        // A comparison finding all text equal (like a collator for "march" / "March").
        let pieces = [piece(2, Some("1"), "march"), piece(1, Some("1"), "March")];
        assert_eq!(order(&pieces, |_: &str, _: &str| std::cmp::Ordering::Equal), [1, 2]);
    }

    #[test]
    fn names_are_joined_in_the_order_of_the_comparison() {
        let names = ["Woodwinds".to_owned(), "Brass".to_owned(), "percussion".to_owned()];
        assert_eq!(sorted_join(&names, str::cmp), "Brass, Woodwinds, percussion");
        assert_eq!(sorted_join(&names, natural_cmp), "Brass, percussion, Woodwinds");
        assert_eq!(sorted_join(&[], str::cmp), "");
    }
}
