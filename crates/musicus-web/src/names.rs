//! Names the client composes in the UI language (a-client-part-names): part
//! names from their components (the server sends none), key names, the name
//! of the unnamed annotation set, and the order of parts.

use musicus_api::{AnnotationSet, Part, naming};
use musicus_i18n::t;
use std::cmp::Ordering;

thread_local! {
    static WORDS: naming::NameWords = musicus_i18n::name_words();
}

/// Name of a part: its custom name or the name derived from its instruments,
/// key and voices with the words of the UI language.
pub fn part_name(p: &Part) -> String {
    let names: Vec<&str> = p.instruments.iter().map(|i| i.name.as_str()).collect();
    compose(p.label.as_deref(), &names, p.transposition.as_deref(), &p.voices)
}

/// A name from components (live preview while editing, import review).
pub fn compose<S: AsRef<str>>(label: Option<&str>, instruments: &[&str], key: Option<&str>, voices: &[S]) -> String {
    WORDS.with(|w| naming::part_name(w, label, instruments, key, voices))
}

/// Name of the review part (the name it will have after the commit).
pub fn review_name(p: &musicus_api::import::review::ReviewPart) -> String {
    WORDS.with(|w| p.name(w))
}

/// Entry of a key in the key selection ("B♮ (H)").
pub fn key_option(code: &str) -> String {
    t::key_option(code).unwrap_or_else(|| code.to_owned())
}

/// The parts in display order: by composed name with `cmp`
/// (`locale::compare`: the UI language's order, numbers by value,
/// a-browser-sort); equal names keep the server's order (by id).
pub fn sorted(parts: &[Part], cmp: impl Fn(&str, &str) -> Ordering) -> Vec<&Part> {
    let mut v: Vec<(String, &Part)> = parts.iter().map(|p| (part_name(p), p)).collect();
    v.sort_by(|a, b| cmp(&a.0, &b.0));
    v.into_iter().map(|(_, p)| p).collect()
}

/// Name of an annotation set; the unnamed one is "My annotations" in the UI language.
pub fn set_name(set: &AnnotationSet) -> String {
    set.name.clone().unwrap_or_else(t::annotations_set_default_name)
}

#[cfg(test)]
mod tests {
    use super::*;
    use musicus_api::NamedRef;

    fn part(id: i64, label: Option<&str>, instruments: &[&str], key: Option<&str>, voices: &[&str]) -> Part {
        Part {
            id,
            score_id: 1,
            label: label.map(str::to_owned),
            instrument_ids: (1..=instruments.len() as i64).collect(),
            instruments: instruments
                .iter()
                .enumerate()
                .map(|(i, n)| NamedRef { id: i as i64 + 1, name: (*n).to_owned() })
                .collect(),
            voices: voices.iter().map(|v| (*v).to_owned()).collect(),
            transposition: key.map(str::to_owned),
            notes: None,
            file: None,
        }
    }

    fn ids(v: &[&Part]) -> Vec<i64> {
        v.iter().map(|p| p.id).collect()
    }

    #[test]
    fn parts_are_sorted_by_their_composed_name() {
        let parts = [
            part(1, None, &["Trumpet"], None, &["2"]),
            part(2, Some("Conductor"), &["Trumpet"], None, &[]),
            part(3, None, &["Trumpet"], None, &["10"]),
            part(4, None, &["Alto Saxophone"], None, &[]),
        ];
        // Custom name "Conductor" sorts by it, not by its instrument; the
        // comparison decides "2" vs "10" (natural: by value).
        assert_eq!(ids(&sorted(&parts, naming::natural_cmp)), [4, 2, 1, 3]);
        assert_eq!(ids(&sorted(&parts, str::cmp)), [4, 2, 3, 1]);
        assert_eq!(ids(&sorted(&parts, |a: &str, b: &str| b.cmp(a))), [1, 3, 2, 4]);
    }

    #[test]
    fn parts_with_equal_names_keep_their_order() {
        let parts = [part(7, Some("Horn"), &[], None, &[]), part(3, None, &["Horn"], None, &[])];
        assert_eq!(ids(&sorted(&parts, str::cmp)), [7, 3]);
    }
}
