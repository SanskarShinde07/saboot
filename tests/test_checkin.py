import csv
import json
import random
from pathlib import Path

import pytest

from checkin import engine
from checkin.storage import Store

DATA = Path(__file__).parent.parent / "data"


def load(name):
    return (DATA / name).read_bytes()


def scans(*names):
    return [s for name in names for s in engine.read_scans(load(name), name)]


@pytest.fixture
def reference():
    return engine.read_reference(load("events.csv"), load("teams.csv"), load("participants.csv"))


@pytest.fixture
def store(tmp_path, reference):
    store = Store(tmp_path / "state.json")
    store.set_reference(reference)
    return store


def scan(scan_id, code, time, venue="Hall A", gate="G1"):
    return engine.clean_scan({"scan_id": scan_id, "participant_code": code, "venue": venue,
                              "scan_time": f"2026-12-30 {time}", "gate_id": gate})


def apply_demo_decisions(store):
    for row in csv.DictReader(open(DATA / "demo_decisions.csv", encoding="utf-8")):
        row["scan_time"] = engine.parse_time(row["scan_time"])
        store.confirm(row["scan_id"], engine.version_of(row), row["volunteer"])


def assert_matches(results, name):
    for row in csv.DictReader(open(DATA / "expected" / name, encoding="utf-8")):
        result = results[row["team_id"]]
        assert result["status"] == row["status"], row["team_id"]
        if row["status"] == engine.QUALIFIED:
            assert result["completion_time"] == engine.parse_time(row["completion_time"]), row["team_id"]
            assert engine.pair_ids(result) == (row["lead_scan_id"], row["member_scan_id"]), row["team_id"]
        else:
            assert result["reason"], row["team_id"]


def kinds(changes):
    return {c["team_id"]: c["change_type"] for c in changes}


# ---------- The whole demo, against the hand-written answers ----------

def test_full_demo(store):
    store.add_scans(scans("scans_gate1.csv", "scans_gate2.csv"), "gates")
    assert_matches(store.outcome()["results"], "1_first_upload.csv")

    store.add_scans(scans("scans_late.csv"), "late")
    assert_matches(store.outcome()["results"], "2_after_late_upload.csv")
    assert kinds(store.history[-1]["changes"]) == {
        "T01": "Pair changed", "T09": "Attendance gained", "T10": "Pair changed", "T14": "Attendance lost"}

    apply_demo_decisions(store)
    assert_matches(store.outcome()["results"], "3_after_decisions.csv")
    assert store.outcome()["conflicts"] == {}


def test_any_upload_order_gives_the_same_answer(reference):
    records = scans("scans_gate1.csv", "scans_gate2.csv", "scans_late.csv")
    assert engine.shuffle_check(reference, records, {}, times=300) == [True] * 300


def test_uploading_one_record_at_a_time_gives_the_same_answer(tmp_path, reference):
    records = scans("scans_gate1.csv", "scans_gate2.csv", "scans_late.csv")
    expected = engine.calculate(reference, records, {})
    random.shuffle(records)
    store = Store(tmp_path / "one.json")
    store.set_reference(reference)
    for record in records:
        store.add_scans([record], "one")
    assert store.outcome() == expected


# ---------- Single rules ----------

def pair(reference, records, team="T01", decisions=None):
    result = engine.calculate(reference, records, decisions or {})["results"][team]
    return engine.pair_ids(result), result["completion_time"]


def test_tie_uses_lead_scan_id_not_earliest_lead(reference):
    records = [scan("S9", "T01-L", "09:00"), scan("S2", "T01-L", "09:05"), scan("S5", "T01-M1", "09:10")]
    assert pair(reference, records) == (("S2", "S5"), "2026-12-30 09:10:00")


def test_same_person_twice_is_not_a_pair(reference):
    assert pair(reference, [scan("S1", "T01-L", "09:00"), scan("S2", "T01-L", "09:05")])[0] is None


def test_two_members_without_the_lead_do_not_qualify(reference):
    assert pair(reference, [scan("S1", "T01-M1", "09:00"), scan("S2", "T01-M2", "09:05")])[0] is None


def test_member_of_another_team_does_not_count(reference):
    assert pair(reference, [scan("S1", "T01-L", "09:00"), scan("S2", "T02-M1", "09:05")])[0] is None


@pytest.mark.parametrize("time, counts", [("08:59", False), ("09:00", True), ("10:00", True), ("10:01", False)])
def test_window_includes_both_ends(reference, time, counts):
    records = [scan("S1", "T01-L", "09:30"), scan("S2", "T01-M1", time)]
    assert (pair(reference, records)[0] is not None) == counts


def test_repeat_ignores_upload_time():
    first, second = scan("S1", "T01-L", "09:00"), scan("S1", "T01-L", "09:00")
    second["upload_time"] = "2026-12-30 11:00:00"
    assert engine.split_scans([first, second], {})[1] == {}


# ---------- Conflicts and decisions ----------

def test_new_version_after_a_decision_reopens_the_conflict(store):
    a, b = scan("S1", "T01-L", "09:00"), scan("S1", "T01-L", "09:20")
    store.add_scans([a, b], "x")
    store.confirm("S1", engine.version_of(a), "V1")
    assert store.outcome()["conflicts"] == {}
    store.add_scans([dict(b)], "repeat of a version already seen")
    assert store.outcome()["conflicts"] == {}
    store.add_scans([scan("S1", "T01-L", "09:40")], "new version")
    assert len(store.outcome()["conflicts"]["S1"]) == 3


def test_reopening_removes_the_decision(store):
    store.add_scans(scans("scans_gate1.csv", "scans_gate2.csv", "scans_late.csv"), "all")
    before = store.outcome()
    apply_demo_decisions(store)
    for scan_id in ("S003", "S019", "S029"):
        store.reopen(scan_id)
    assert store.outcome() == before


def test_same_pair_with_a_corrected_time_is_reported(store):
    a, b = scan("S2", "T01-M1", "09:10"), scan("S2", "T01-M1", "09:20")
    store.add_scans([scan("S1", "T01-L", "09:00"), a, b], "x")
    store.confirm("S2", engine.version_of(a), "V1")
    store.confirm("S2", engine.version_of(b), "V1")
    assert kinds(store.history[-1]["changes"]) == {"T01": "Time changed"}


def test_confirm_needs_a_name_and_a_real_version(store):
    a = scan("S1", "T01-L", "09:00")
    store.add_scans([a, scan("S1", "T01-L", "09:20")], "x")
    with pytest.raises(engine.DataError):
        store.confirm("S1", engine.version_of(a), "  ")
    with pytest.raises(engine.DataError):
        store.confirm("S1", ("T01-L", "Hall A", "wrong", "G1"), "V1")


def test_everything_survives_a_restart(store):
    store.add_scans(scans("scans_gate1.csv", "scans_gate2.csv", "scans_late.csv"), "all")
    apply_demo_decisions(store)
    again = Store(store.path)
    assert again.outcome() == store.outcome()
    assert again.history == json.loads(json.dumps(store.history))
    saved = again.data["results"]["T01"]
    assert (saved["lead_scan"]["scan_id"], saved["member_scan"]["scan_id"]) == ("S001", "S003")


# ---------- Stand-out features ----------

def test_preview_matches_what_really_happens(store):
    store.add_scans(scans("scans_gate1.csv", "scans_gate2.csv", "scans_late.csv"), "all")
    for scan_id, versions in store.outcome()["conflicts"].items():
        for version in map(engine.version_of, versions):
            expected = engine.preview(store.reference, store.records, store.decisions, scan_id, version)
            store.confirm(scan_id, version, "V1")
            assert store.history[-1]["changes"] == expected
            store.reopen(scan_id)


def test_order_and_repeats_do_not_change_the_result(reference):
    records = scans("scans_gate1.csv", "scans_gate2.csv")
    result = lambda r: engine.calculate(reference, r, {})["results"]
    assert result(records) == result(list(reversed(records))) == result(records + records)
    assert result(records) != result(records + scans("scans_late.csv"))


# ---------- Bad data ----------

@pytest.mark.parametrize("content, message", [
    ("scan_id,venue\nS1,Hall A\n", "missing column"),
    ("scan_id,participant_code,venue,scan_time\nS1,,Hall A,2026-12-30 09:00\n", "row 2: participant_code is empty"),
    ("scan_id,participant_code,venue,scan_time\nS1,P1,Hall A,9 o'clock\n", "not a valid time"),
    ("scan_id,participant_code,venue,scan_time\n", "no rows"),
    ("", "missing column"),
])
def test_bad_scan_files_are_explained(content, message):
    with pytest.raises(engine.DataError, match=message):
        engine.read_scans(content)


def test_other_date_format_and_header_style_are_accepted():
    row = engine.read_scans("Scan ID,Participant Code,Venue,Scan Time\nS1,P1,Hall A,30-12-2026 09:05\n")[0]
    assert row["scan_time"] == "2026-12-30 09:05:00" and row["gate_id"] == ""


def test_lead_must_belong_to_the_team():
    people = load("participants.csv").replace(b"T01-L,T01", b"T01-L,T02")
    with pytest.raises(engine.DataError, match="T01-L"):
        engine.read_reference(load("events.csv"), load("teams.csv"), people)
