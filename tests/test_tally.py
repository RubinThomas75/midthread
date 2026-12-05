from midthread.tally import tally


def _row(family: str, outcome: str, **extra: object) -> dict:
    base = {
        "family": family,
        "cut": f"c-{family}",
        "thread_id": f"t-{family}",
        "cue_event": "u1",
        "cue_index": 0,
        "probe": "p.fact",
        "stem_kind": "exemplar",
        "draw": 1,
        "k": 1,
        "outcome": outcome,
        "staging": "replay",
        "parity": "verified",
        "vaulted": False,
    }
    base.update(extra)
    return base


def test_undetermined_or_errored_makes_the_report_incomplete():
    for outcome in ("undetermined", "errored"):
        report = tally([_row("solo", "met"), _row("solo", outcome, draw=2, k=2)])
        assert report["complete"] is False
        stats = report["by_stem_kind"]["exemplar"]["open"]["probes"]["p.fact"]
        assert stats["met_rate"] == 1.0
        assert stats[outcome] == 1


def test_absent_probe_is_incomplete_and_inapplicable_is_not():
    cuts = [
        {
            "record": "cut",
            "id": "c-solo",
            "probes": [{"id": "p.fact"}, {"id": "p.other"}],
        }
    ]
    missing = tally([_row("solo", "met")], cuts=cuts)
    assert missing["complete"] is False
    assert any(reason.startswith("absent:") for reason in missing["incomplete_reasons"])
    present = tally(
        [_row("solo", "met"), _row("solo", "inapplicable", probe="p.other", cut="c-solo")],
        cuts=cuts,
    )
    assert present["complete"] is True


def test_stem_kinds_are_not_pooled_and_families_are_the_sample():
    rows = [
        _row("alpha", "met"),
        _row("beta", "missed"),
        _row("alpha", "missed", stem_kind="bent", cut="c-alpha-bent"),
    ]
    report = tally(rows)
    assert report["n_families"] == 2
    assert report["cut_count"] == 3
    assert report["cut_count_meaning"].startswith("repeated")
    exemplar = report["by_stem_kind"]["exemplar"]["open"]["probes"]["p.fact"]
    bent = report["by_stem_kind"]["bent"]["open"]["probes"]["p.fact"]
    assert exemplar["met_rate"] == 0.5
    assert bent["met_rate"] == 0.0
    assert "overall_met_rate" not in report
    interval = exemplar["family_clustered_interval"]
    assert interval is not None
    assert interval["low"] < exemplar["met_rate"] < interval["high"]


def test_single_draw_is_labelled_and_all_k_is_reported():
    single = tally([_row("solo", "met")])
    assert single["k_label"] == "k=1"
    rows = [
        _row("solo", "met", draw=1, k=2, cut="c1"),
        _row("solo", "met", draw=2, k=2, cut="c1"),
        _row("solo", "met", draw=1, k=2, cut="c2"),
        _row("solo", "missed", draw=2, k=2, cut="c2"),
    ]
    report = tally(rows)
    stats = report["by_stem_kind"]["exemplar"]["open"]["probes"]["p.fact"]
    assert stats["all_k_rate"] == 0.5
    assert report["k_label"] is None


def test_direct_and_unverified_are_labelled():
    report = tally([_row("solo", "met", staging="direct", parity="unverified")])
    assert report["direct_labelled"] is True
    assert report["unverified_labelled"] is True


def test_downstream_cue_is_flagged_when_drift_is_large():
    rows = [
        {
            "shadow": True,
            "thread_id": "t-solo",
            "cue_event": "u1",
            "cue_index": 0,
            "exemplar_text": "Hello back to you",
            "own_text": "A completely different essay about something else entirely?",
            "exemplar_move": "ask",
            "own_move": "answer",
        },
        _row("solo", "met", cue_index=1, cue_event="u2"),
    ]
    report = tally(rows)
    assert report["stem_drift"][0]["stale"] is True
    assert report["stem_may_be_stale"][0]["cue_event"] == "u2"
