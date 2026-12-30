"""One-click self-test. It runs the real engine and the real simulated gates on
the demo data in a temporary folder, so it never touches the user's own data."""

import csv
import tempfile
from pathlib import Path

from . import engine
from .storage import Store

DAY = "2026-12-30 "


def run(data):
    data = Path(data)

    def read(name):
        return (data / name).read_bytes()

    reference = engine.read_reference(read("events.csv"), read("teams.csv"), read("participants.csv"))
    with tempfile.TemporaryDirectory() as folder:
        def new_store(name):
            store = Store(Path(folder) / f"{name}.json")
            store.set_reference(reference)
            return store

        return {"csv": _csv_checks(new_store("csv"), read), "gates": _gate_checks(new_store)}


# ---------- CSV files, compared with the answers written by hand ----------

def _csv_checks(store, read):
    def rows(name):
        return list(csv.DictReader(read(name).decode("utf-8").splitlines()))

    def compare(name, expected_file):
        results = store.outcome()["results"]
        wrong = []
        expected = rows(expected_file)
        for row in expected:
            result = results[row["team_id"]]
            pair = (row["lead_scan_id"], row["member_scan_id"]) if row["status"] == engine.QUALIFIED else None
            time = engine.parse_time(row["completion_time"]) if pair else None
            if engine.pair_ids(result) != pair or result["completion_time"] != time:
                wrong.append(row["team_id"])
        count = sum(r["status"] == engine.QUALIFIED for r in expected)
        actual = f"{len(expected) - len(wrong)} of {len(expected)} teams match"
        return {"name": name, "expected": f"{count} teams qualify, and all {len(expected)} teams match the answer file",
                "actual": actual + (f". Wrong: {', '.join(wrong)}" if wrong else ""), "passed": not wrong}

    checks = []
    for number in (1, 2):
        store.add_scans(engine.read_scans(read(f"scans_gate{number}.csv")), "gate")
    checks.append(compare("Load both gate files", "expected/1_first_upload.csv"))
    store.add_scans(engine.read_scans(read("scans_late.csv")), "late")
    checks.append(compare("Add the late scans file", "expected/2_after_late_upload.csv"))
    for row in rows("demo_decisions.csv"):
        row["scan_time"] = engine.parse_time(row["scan_time"])
        store.confirm(row["scan_id"], engine.version_of(row), row["volunteer"])
    checks.append(compare("Confirm the three conflicts", "expected/3_after_decisions.csv"))

    runs = engine.shuffle_check(store.reference, store.records, store.decisions, 100)
    checks.append({"name": "Shuffle all the records 100 times", "expected": "100 of 100 orders give the same result",
                   "actual": f"{sum(runs)} of {len(runs)} orders give the same result", "passed": all(runs)})
    return checks


# ---------- Simulated gates, one rule at a time ----------
# Every scenario uses team T01: lead T01-L, members T01-M1 and T01-M2, Hall A, 09:00 to 10:00.
# The simulator numbers scans in order: S001, S002, S003...

def _gate_checks(new_store):
    def scan(gate, person, time, venue="Hall A"):
        return lambda s: s.gate_scan(gate, f"T01-{person}", venue, DAY + time)

    def resend(gate, changed):
        return lambda s: s.gate_resend(gate, changed)

    def connection(gate, online):
        return lambda s: s.gate_connect(gate, online)

    def confirm(scan_id, code, time, gate):
        return lambda s: s.confirm(scan_id, (code, "Hall A", engine.parse_time(DAY + time), gate), "Self-test")

    lead, member = scan("G1", "L", "09:05"), scan("G2", "M1", "09:10")
    none = "Not qualified"
    scenarios = [
        ("Lead and member scan", "Lead at 09:05, member at 09:10", [lead, member], "Qualified at 09:10 with S001 + S002"),
        ("Member arrives first", "Member at 09:02, lead at 09:25",
         [scan("G2", "M1", "09:02"), scan("G1", "L", "09:25")], "Qualified at 09:25 with S002 + S001"),
        ("Lead scans twice", "Lead at 09:05 and 09:10, nobody else", [lead, scan("G2", "L", "09:10")], none),
        ("Two members, no lead", "Members at 09:05 and 09:10",
         [scan("G1", "M1", "09:05"), scan("G2", "M2", "09:10")], none),
        ("Wrong venue", "Member scans at Hall B", [lead, scan("G2", "M1", "09:10", "Hall B")], none),
        ("Outside the time window", "Member scans at 10:01", [lead, scan("G2", "M1", "10:01")], none),
        ("Last allowed minute", "Member scans at 10:00", [lead, scan("G2", "M1", "10:00")],
         "Qualified at 10:00 with S001 + S002"),
        ("Exact repeat", "G2 resends the same scan", [lead, member, resend("G2", False)],
         "Qualified at 09:10 with S001 + S002"),
        ("Offline gate", "Member scans while G2 is offline", [lead, connection("G2", False), member], none),
        ("Late upload", "G2 reconnects and uploads", [lead, connection("G2", False), member, connection("G2", True)],
         "Qualified at 09:10 with S001 + S002"),
        ("Conflict", "G2 resends the scan with a different time", [lead, member, resend("G2", True)], none),
        ("Conflict with a backup member", "Another member had scanned at 09:15",
         [lead, member, resend("G2", True), scan("G1", "M2", "09:15")], "Qualified at 09:15 with S001 + S003"),
        ("Volunteer confirms", "The 09:10 version is confirmed",
         [lead, member, resend("G2", True), confirm("S002", "T01-M1", "09:10", "G2")],
         "Qualified at 09:10 with S001 + S002"),
        ("Tie", "Lead at 09:06 (S001) and 09:01 (S002), member at 09:11",
         [scan("G1", "L", "09:06"), scan("G2", "L", "09:01"), scan("G1", "M1", "09:11")],
         "Qualified at 09:11 with S001 + S003"),
    ]

    checks = []
    for number, (name, steps, actions, expected) in enumerate(scenarios):
        store = new_store(f"gate-{number}")
        for action in actions:
            action(store)
        result = store.outcome()["results"]["T01"]
        pair = engine.pair_ids(result)
        actual = f"Qualified at {result['completion_time'][11:16]} with {' + '.join(pair)}" if pair else none
        checks.append({"name": name, "steps": steps, "expected": expected, "actual": actual,
                       "passed": actual == expected})
    return checks
