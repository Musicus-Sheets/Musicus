//! Scripts of the continuous integration that are not part of the release pipeline: their Python
//! tests, run with `cargo test` so a broken script is noticed before CI depends on it. They need
//! Python 3; without it they are skipped.

use std::path::{Path, PathBuf};
use std::process::Command;

fn repo() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).ancestors().nth(2).unwrap().to_path_buf()
}

/// `scripts/test_test_report.py`: the test report of the workflow `Tests` (a-test-report): JUnit
/// and lcov parsing, regressions against main, the mapping of `verified_by` to tests.
#[test]
fn test_report_unit_tests() {
    let script = repo().join("scripts/test_test_report.py");
    let Some(out) = ["python3", "python"].iter().find_map(|py| Command::new(py).arg(&script).output().ok()) else {
        eprintln!("no Python: test report script not tested");
        return;
    };
    assert!(out.status.success(), "{}\n{}", String::from_utf8_lossy(&out.stdout), String::from_utf8_lossy(&out.stderr));
}

/// `scripts/test_test_history.py`: the charts and the issue "Tests on main" of the workflow `Tests`
/// (a-test-history): the window of runs, the result of each run, the tests that were not always
/// green, well-formed SVG, coverage per goal.
#[test]
fn test_history_unit_tests() {
    let script = repo().join("scripts/test_test_history.py");
    let Some(out) = ["python3", "python"].iter().find_map(|py| Command::new(py).arg(&script).output().ok()) else {
        eprintln!("no Python: test history script not tested");
        return;
    };
    assert!(out.status.success(), "{}\n{}", String::from_utf8_lossy(&out.stdout), String::from_utf8_lossy(&out.stderr));
}

/// `scripts/test_e2e_tools.py`: the JUnit file of a browser test (`scripts/e2e-junit.py`) and the
/// merge gate of the workflow `Tests` (`scripts/test-gate.sh`; a-test-report, a-e2e-ci).
#[test]
fn e2e_tools_unit_tests() {
    let script = repo().join("scripts/test_e2e_tools.py");
    let Some(out) = ["python3", "python"].iter().find_map(|py| Command::new(py).arg(&script).output().ok()) else {
        eprintln!("no Python: e2e tools not tested");
        return;
    };
    assert!(out.status.success(), "{}\n{}", String::from_utf8_lossy(&out.stdout), String::from_utf8_lossy(&out.stderr));
}

/// `docs/agents/test_check.py`: the agent-docs check `docs/agents/check.py`, mainly its
/// technical-docs reminder (a-tech-docs-check): a decision changed in `decisions.md` without a
/// change of the `docs/technical` pointer gives a reminder (in CI a warning annotation), never a failure.
#[test]
fn agent_docs_check_unit_tests() {
    let script = repo().join("docs/agents/test_check.py");
    let Some(out) = ["python3", "python"].iter().find_map(|py| Command::new(py).arg(&script).output().ok()) else {
        eprintln!("no Python: agent docs check not tested");
        return;
    };
    assert!(out.status.success(), "{}\n{}", String::from_utf8_lossy(&out.stdout), String::from_utf8_lossy(&out.stderr));
}
