//! The UI language and everything that depends on it besides the messages
//! (a-intl-js): chosen once at start from `navigator.languages` (first shipped
//! language, else English; no setting, nothing stored: R-I18N-001,
//! R-I18N-002, R-SEC-001), `<html lang>`, and dates, times and numbers via the
//! browser's `Intl` in that language (R-I18N-005). The only module that knows
//! where the language comes from (a desktop app would replace it).

use std::cell::RefCell;
use wasm_bindgen::{JsCast, JsValue};

thread_local! {
    /// BCP 47 tag for `Intl`: the browser preference that matched ("en-GB").
    static INTL: RefCell<String> = RefCell::new("en".to_owned());
}

/// Chooses the language; call once before the first render.
pub fn init() {
    let window = web_sys::window();
    let prefs: Vec<String> = window
        .as_ref()
        .map(|w| w.navigator().languages().iter().filter_map(|v| v.as_string()).collect())
        .unwrap_or_default();
    let (language, tag) = musicus_i18n::negotiate(&prefs);
    musicus_i18n::set_language(language);
    let intl = if language == musicus_i18n::PSEUDO { "en".to_owned() } else { tag.clone() };
    INTL.with(|i| *i.borrow_mut() = intl);
    if let Some(html) = window.and_then(|w| w.document()).and_then(|d| d.document_element()) {
        let _ = html.set_attribute("lang", &tag);
    }
}

/// The tag `Intl` formats with.
pub fn intl_locale() -> String {
    INTL.with(|i| i.borrow().clone())
}

/// Unix seconds as a local date and time.
pub fn format_time(secs: i64) -> String {
    let date = js_sys::Date::new(&JsValue::from_f64(secs as f64 * 1000.0));
    String::from(date.to_locale_string(&intl_locale(), &JsValue::UNDEFINED))
}

/// `2026-12-24` as a localised date.
pub fn format_date(iso: &str) -> String {
    let date = js_sys::Date::new(&JsValue::from_str(&format!("{iso}T12:00:00")));
    if date.get_time().is_nan() {
        return iso.to_owned();
    }
    String::from(date.to_locale_date_string(&intl_locale(), &JsValue::UNDEFINED))
}

/// A number with exactly `min`..=`max` fraction digits in the UI language.
pub fn format_number(n: f64, min: u32, max: u32) -> String {
    let opts = js_sys::Object::new();
    let _ = js_sys::Reflect::set(&opts, &"minimumFractionDigits".into(), &min.into());
    let _ = js_sys::Reflect::set(&opts, &"maximumFractionDigits".into(), &max.into());
    let locales = js_sys::Array::of1(&intl_locale().into());
    let f = js_sys::Intl::NumberFormat::new(&locales, &opts).format();
    f.unchecked_ref::<js_sys::Function>()
        .call1(&JsValue::NULL, &JsValue::from_f64(n))
        .ok()
        .and_then(|v| v.as_string())
        .unwrap_or_else(|| n.to_string())
}

/// File size: "1.5 MB" from 1 MB on, else whole kilobytes rounded up ("12 KB").
pub fn format_size(bytes: i64) -> String {
    use musicus_i18n::t;
    if bytes >= 1_000_000 {
        t::common_size_mb(format_number(bytes as f64 / 1e6, 1, 1))
    } else {
        t::common_size_kb(format_number(((bytes + 999) / 1000) as f64, 0, 0))
    }
}

thread_local! {
    /// `Intl.Collator(<UI language>, {numeric: true, sensitivity: "base"}).compare`, made once.
    static COLLATOR: js_sys::Function = {
        let opts = js_sys::Object::new();
        let _ = js_sys::Reflect::set(&opts, &"numeric".into(), &JsValue::TRUE);
        let _ = js_sys::Reflect::set(&opts, &"sensitivity".into(), &"base".into());
        let locales = js_sys::Array::of1(&intl_locale().into());
        js_sys::Intl::Collator::new(&locales, &opts).compare()
    };
}

/// Order of displayed names in the UI language (a-browser-sort, R-I18N-008):
/// case and accents ignored at first ("Ölberg" between "Oboe" and "Posaune"),
/// numbers by value ("Trumpet 2" before "Trumpet 10"). Ties are broken by code
/// point so the order is total.
/// Only asks the browser; the interpretation is [`order`] (tested on the host,
/// the collator itself only in the browser: e2e/german.mjs, a-sort-parameter).
pub fn compare(a: &str, b: &str) -> std::cmp::Ordering {
    let c = COLLATOR.with(|f| f.call2(&JsValue::NULL, &a.into(), &b.into()).ok().and_then(|v| v.as_f64()));
    order(c, a, b)
}

/// The order from the collator's answer `collated` for `a` vs `b`: negative ⇒
/// `Less`, positive ⇒ `Greater`, zero (or NaN, which the collator never
/// returns) ⇒ tie broken by code point; `None` (the call failed or did not
/// return a number) ⇒ `naming::natural_cmp` (no tie-break: names that differ
/// only in case are `Equal` there, so a stable sort keeps their order).
pub fn order(collated: Option<f64>, a: &str, b: &str) -> std::cmp::Ordering {
    match collated {
        Some(x) if x < 0.0 => std::cmp::Ordering::Less,
        Some(x) if x > 0.0 => std::cmp::Ordering::Greater,
        Some(_) => a.cmp(b),
        None => musicus_api::naming::natural_cmp(a, b),
    }
}

/// Sorts by a text key with [`compare`] (stable).
pub fn sort_by_text<T>(items: &mut [T], key: impl Fn(&T) -> &str) {
    items.sort_by(|a, b| compare(key(a), key(b)));
}

#[cfg(test)]
mod tests {
    use super::order;
    use std::cmp::Ordering::{Equal, Greater, Less};

    #[test]
    fn the_sign_of_the_collator_decides() {
        // The strings would order the other way by code point: the collator wins.
        assert_eq!(order(Some(-1.0), "b", "a"), Less);
        assert_eq!(order(Some(-0.5), "b", "a"), Less);
        assert_eq!(order(Some(1.0), "a", "b"), Greater);
        assert_eq!(order(Some(f64::INFINITY), "a", "b"), Greater);
        assert_eq!(order(Some(f64::NEG_INFINITY), "b", "a"), Less);
    }

    #[test]
    fn a_collator_tie_is_broken_by_code_point() {
        // "Oboe" and "oboe" are equal for a base-sensitivity collator.
        assert_eq!(order(Some(0.0), "Oboe", "oboe"), Less);
        assert_eq!(order(Some(0.0), "oboe", "Oboe"), Greater);
        assert_eq!(order(Some(-0.0), "Öl", "Ol"), Greater);
        assert_eq!(order(Some(0.0), "same", "same"), Equal);
    }

    #[test]
    fn nan_counts_as_a_tie() {
        // Not a value Intl.Collator returns; documented, not relied upon.
        assert_eq!(order(Some(f64::NAN), "b", "a"), Greater);
        assert_eq!(order(Some(f64::NAN), "a", "b"), Less);
    }

    #[test]
    fn without_a_collator_the_order_is_natural() {
        // Case-insensitive, numbers by value (code point order would say otherwise).
        assert_eq!(order(None, "Trumpet 2", "Trumpet 10"), Less);
        assert_eq!(order(None, "b", "C"), Less);
        assert_eq!(order(None, "C", "b"), Greater);
        // No code point tie-break in this branch.
        assert_eq!(order(None, "Oboe", "oboe"), Equal);
    }
}
