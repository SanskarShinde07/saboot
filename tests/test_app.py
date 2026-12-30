"""Uses the real pages, with a temporary save file."""

import csv
import itertools
import io
import json
import re
from pathlib import Path

import pytest

from app import create_app
from checkin import engine, selftest

DATA = Path(__file__).parent.parent / "data"
PAGES = ("upload", "teams", "conflicts", "changes", "unconfirmed", "selftest", "board")


@pytest.fixture
def state(tmp_path):
    return tmp_path / "state.json"


@pytest.fixture
def web(state):
    return create_app(state).test_client()


def post(web, url, **data):
    response = web.post(url, data=data, follow_redirects=True, content_type="multipart/form-data")
    assert response.status_code == 200
    return response.get_data(as_text=True)


def numbers(web):
    html = web.get("/teams").get_data(as_text=True)
    found = dict(re.findall(r"<dt[^>]*>([^<]+)</dt><dd[^>]*>([^<]+)</dd>", html))
    return int(found["Qualified"]), int(found["Conflicts"])


def file(name):
    return io.BytesIO((DATA / name).read_bytes()), name


def test_every_page_works_before_and_after_loading(web):
    for step in (None, "/demo/gates", "/demo/late"):
        if step:
            post(web, step)
        for page in (*PAGES, "upload?by=gates"):
            assert web.get(f"/{page}").status_code == 200


def test_demo_from_start_to_finish(web, state):
    post(web, "/demo/gates")
    assert numbers(web) == (8, 1)
    assert web.post("/shuffle").json["runs"] == [True] * 200

    assert "Attendance lost" in post(web, "/demo/late")
    assert numbers(web) == (8, 3)

    s003 = json.dumps(["S003", ["T01-M1", "Hall A", "2026-12-30 09:10:00", "G2"]])
    assert "volunteer&#39;s name" in post(web, "/confirm", volunteer=" ", choice=s003)
    assert numbers(web) == (8, 3)

    post(web, "/confirm", volunteer="Volunteer 1", choice=s003)
    post(web, "/confirm", volunteer="Volunteer 1",
         choice=json.dumps(["S019", ["T08-M1", "Hall B", "2026-12-30 09:45:00", "G2"]]))
    post(web, "/confirm", volunteer="Volunteer 2",
         choice=json.dumps(["S029", ["T14-M1", "Lab 1", "2026-12-30 10:14:00", "G2"]]))
    assert numbers(web) == (10, 0)

    assert numbers(create_app(state).test_client()) == (10, 0)  # still there after a restart

    post(web, "/reopen", scan_id="S003")
    assert numbers(web) == (10, 1)


def test_uploading_your_own_files(web):
    post(web, "/setup", events=file("events.csv"), teams=file("teams.csv"), participants=file("participants.csv"))
    post(web, "/scans", files=[file("scans_late.csv"), file("scans_gate2.csv"), file("scans_gate1.csv")])
    assert numbers(web) == (8, 3)


def test_one_bad_file_adds_nothing(web):
    post(web, "/demo/gates")
    html = post(web, "/scans", files=[file("scans_late.csv"), (io.BytesIO(b"a,b\n1,2\n"), "bad.csv")])
    assert "bad.csv: missing column" in html
    assert numbers(web) == (8, 1)


def scan(web, gate, code, time, venue="Hall A"):
    return post(web, "/gate/scan", gate_id=gate, participant_code=code, venue=venue, scan_time=f"2026-12-30T{time}")


def test_simulator_from_first_scan_to_conflict(web):
    post(web, "/demo/teams")
    assert numbers(web) == (0, 0)
    assert "No team changed" in scan(web, "G1", "T01-L", "09:05")
    assert "Code Crafters: attendance gained" in scan(web, "G2", "T01-M1", "09:10")
    assert numbers(web) == (1, 0)

    assert "No team changed" in post(web, "/gate/resend", gate_id="G2", changed="no")
    assert numbers(web) == (1, 0)
    assert "Code Crafters: attendance lost" in post(web, "/gate/resend", gate_id="G2", changed="yes")
    assert numbers(web) == (0, 1)


def test_offline_gate_holds_its_scans_until_it_reconnects(web, state):
    post(web, "/demo/teams")
    post(web, "/gate/connection", gate_id="G2", online="no")
    scan(web, "G1", "T01-L", "09:05")
    assert "S002 is held at the gate" in scan(web, "G2", "T01-M1", "09:10")
    assert numbers(web) == (0, 0)
    web = create_app(state).test_client()  # held scans survive a restart
    html = post(web, "/gate/connection", gate_id="G2", online="yes")
    assert "uploaded 1 late record." in html and "attendance gained" in html
    assert numbers(web) == (1, 0)
    assert "Nothing was waiting" in post(web, "/gate/connection", gate_id="G2", online="yes")


def test_simulator_explains_scans_that_do_not_count(web):
    post(web, "/demo/teams")
    for code, time, venue, status in (("T01-L", "09:05", "Hall B", "At the wrong venue (Hall B)"),
                                      ("T01-L", "10:05", "Hall A", "After the time window"),
                                      ("X99", "09:05", "Hall A", "Not registered")):
        assert status in scan(web, "G1", code, time, venue)
    assert numbers(web) == (0, 0)


def test_simulator_never_reuses_a_scan_id(web):
    post(web, "/demo/gates")
    assert "uploaded S034" in scan(web, "G1", "T02-M1", "09:30")
    assert numbers(web) == (9, 1)


def test_simulator_refuses_bad_input(web):
    post(web, "/demo/teams")
    assert "no scan to resend" in post(web, "/gate/resend", gate_id="G1", changed="no")
    assert "no gate called G9" in scan(web, "G9", "T01-L", "09:05")
    assert "scan_time is empty" in post(web, "/gate/scan", gate_id="G1", participant_code="T01-L",
                                        venue="Hall A", scan_time="")
    assert numbers(web) == (0, 0)


def test_scan_text_is_never_run_as_html(web):
    post(web, "/demo/gates")
    header = "scan_id,participant_code,venue,scan_time\n"
    rows = "".join(f"<script>x</script>,T02-M1,Hall A,2026-12-30 {time}\n" for time in ("09:30", "09:40"))
    post(web, "/scans", files=[(io.BytesIO((header + rows).encode()), "x.csv")])
    for page in PAGES:
        assert "<script>x" not in web.get(f"/{page}").get_data(as_text=True)


def test_other_websites_cannot_change_data(web):
    post(web, "/demo/gates")
    assert web.post("/reset", headers={"Origin": "http://evil.example"}).status_code == 403
    assert numbers(web) == (8, 1)


def test_clearing_all_data(web, state):
    post(web, "/demo/gates")
    post(web, "/reset")
    assert not state.exists()


# ---------- Self-test, live board, backups and download ----------

def test_self_test_passes_and_leaves_user_data_alone(web, state):
    post(web, "/demo/gates")
    before = state.read_bytes()
    assert "18 of 18 checks passed" in post(web, "/selftest")
    assert state.read_bytes() == before


def test_self_test_notices_a_broken_rule(monkeypatch):
    # If the venue and time checks were broken, the self-test must say so.
    monkeypatch.setattr(engine, "problem_with", lambda scan, event: None)
    failed = {c["name"] for group in selftest.run(DATA).values() for c in group if not c["passed"]}
    assert {"Wrong venue", "Outside the time window", "Load both gate files"} <= failed


def test_live_board_follows_the_gates(web):
    assert "No teams loaded yet" in web.get("/board").get_data(as_text=True)
    post(web, "/demo/teams")
    scan(web, "G1", "T01-L", "09:05")
    assert 'data-state="Qualified' not in web.get("/board?rows=1").get_data(as_text=True)
    scan(web, "G2", "T01-M1", "09:10")
    assert 'data-state="Qualified 2026-12-30 09:10:00"' in web.get("/board?rows=1").get_data(as_text=True)


def test_scans_without_backup(web):
    post(web, "/demo/teams")
    scan(web, "G1", "T01-L", "09:05")
    scan(web, "G2", "T01-M1", "09:10")
    assert "S001 or S002" in web.get("/teams").get_data(as_text=True)
    scan(web, "G2", "T01-M2", "09:20")
    assert "No backup for <b>S001</b>" in web.get("/teams").get_data(as_text=True)
    scan(web, "G1", "T01-L", "09:30")
    assert "Every scan has a backup" in web.get("/teams").get_data(as_text=True)


def test_download_has_both_supporting_scans(web):
    assert web.get("/results.csv").status_code == 302
    post(web, "/demo/gates")
    rows = list(csv.DictReader(io.StringIO(web.get("/results.csv").get_data().decode("utf-8-sig"))))
    assert len(rows) == 16
    assert (rows[0]["lead_scan_id"], rows[0]["member_scan_id"]) == ("S001", "S003")
    assert rows[1]["status"] == "Unconfirmed" and rows[1]["reason"]


def test_download_cannot_carry_a_spreadsheet_formula():
    result = {"team_id": "T1", "team_name": "=1+1", "event_name": "E", "status": "Unconfirmed",
              "completion_time": None, "lead_scan": None, "member_scan": None, "reason": ""}
    assert "'=1+1" in engine.results_csv({"T1": result})


# ---------- The steps in TESTING.md ----------

def test_simulator_guide(web, state):
    def t01():
        result = json.loads(state.read_text())["results"]["T01"]
        return engine.pair_ids(result), (result["completion_time"] or "")[11:16]

    waiting, first, backup = (None, ""), (("S001", "S003"), "09:10"), (("S001", "S004"), "09:15")
    post(web, "/demo/teams")
    scan(web, "G1", "T01-L", "09:05")
    scan(web, "G2", "T01-M1", "09:08", "Hall B")
    post(web, "/gate/connection", gate_id="G2", online="no")
    scan(web, "G2", "T01-M1", "09:10")
    assert t01() == waiting
    post(web, "/gate/connection", gate_id="G2", online="yes")
    assert t01() == first
    post(web, "/gate/resend", gate_id="G2", changed="no")
    scan(web, "G1", "T01-M2", "09:15")
    assert t01() == first
    post(web, "/gate/resend", gate_id="G2", changed="yes")
    assert t01() == backup
    post(web, "/confirm", volunteer="V", choice=json.dumps(["S003", ["T01-M1", "Hall A", "2026-12-30 09:10:00", "G2"]]))
    assert t01() == first


def test_csv_guide(web):
    def load(*names):
        post(web, "/reset")
        post(web, "/setup", events=file("events.csv"), teams=file("teams.csv"), participants=file("participants.csv"))
        for name in names:
            post(web, "/scans", files=[file(name)])
            yield numbers(web)

    def download():
        return web.get("/results.csv").get_data(as_text=True)

    assert list(load("scans_gate1.csv", "scans_gate2.csv", "scans_late.csv")) == [(3, 0), (8, 1), (8, 3)]
    expected = download()
    post(web, "/scans", files=[file("scans_gate1.csv")])
    assert "missing column" in post(web, "/scans", files=[file("teams.csv")])
    assert (numbers(web), download()) == ((8, 3), expected)
    for order in itertools.permutations(("scans_gate1.csv", "scans_gate2.csv", "scans_late.csv")):
        assert (list(load(*order))[-1], download()) == ((8, 3), expected)
    for row in csv.DictReader((DATA / "demo_decisions.csv").read_text().splitlines()):
        row["scan_time"] = engine.parse_time(row["scan_time"])
        post(web, "/confirm", volunteer="V", choice=json.dumps([row["scan_id"], engine.version_of(row)]))
    assert numbers(web) == (10, 0)
    assert download() != expected


# ---------- The GitHub Pages version ----------

def test_pages_version_lists_every_file():
    root = DATA.parent
    listed = re.search(r"const FILES = `(.*?)`", (root / "index.html").read_text(), re.S)[1].split()
    needed = [root / "app.py", *(root / "checkin").glob("*.py"), *(root / "static").iterdir(),
              *(root / "templates").glob("*.html"), *DATA.rglob("*.csv")]
    assert sorted(listed) == sorted(p.relative_to(root).as_posix() for p in needed)
