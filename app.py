"""Team check-in: the web pages. All the rules live in checkin/engine.py."""

import json
import os
import threading
from datetime import datetime, timedelta
from pathlib import Path

from flask import (Flask, Response, abort, flash, jsonify, redirect, render_template, request, session,
                   url_for)

from checkin import engine, selftest
from checkin.storage import Store

HERE = Path(__file__).parent
DATA = HERE / "data"
SHUFFLES = 200
EVENT_COLOURS = ("#c9401c", "#5546d6", "#0b7577", "#a3286f", "#2b63b8", "#6b5b00")


def create_app(state_file=None):
    app = Flask(__name__)
    app.secret_key = os.urandom(24)
    app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024
    path = Path(state_file or os.environ.get("CHECKIN_STATE", HERE / "saved" / "state.json"))
    lock = threading.Lock()  # one change at a time, so two clicks can't overwrite each other

    # ---------- Helpers ----------

    @app.template_filter()
    def short(moment):
        """2026-12-30 09:05:00 -> 09:05 (seconds only if there are any)."""
        if not moment:
            return "–"
        clock = moment[11:]
        return clock[:5] if clock.endswith(":00") else clock

    def page(name, store, **extra):
        shared = {"page": name, "ready": store.reference is not None}
        if shared["ready"]:
            outcome = store.outcome()
            results = outcome["results"].values()
            colours = {event_id: EVENT_COLOURS[i % len(EVENT_COLOURS)]
                       for i, event_id in enumerate(store.reference["events"])}
            shared.update(outcome, store=store,
                          colours={t["team_id"]: colours[t["event_id"]] for t in store.reference["teams"].values()},
                          waiting={r["team_id"] for r in results if "waiting for a volunteer" in r["reason"]},
                          qualified=[r for r in results if r["status"] == engine.QUALIFIED],
                          unconfirmed=[r for r in results if r["status"] != engine.QUALIFIED])
        return render_template(f"{name}.html", **shared, **extra)

    def change(action, message, go_to, **where):
        """Make one change, save it, and go to a page with a message.

        If the action returns text, that is shown instead of the message.
        """
        try:
            with lock:
                said = action(Store(path))
        except engine.DataError as error:
            flash(str(error), "error")
        else:
            flash(said if isinstance(said, str) else message, "success")
        return redirect(url_for(go_to, **where))

    def sample(name):
        return (DATA / name).read_bytes()

    def demo_reference():
        return engine.read_reference(sample("events.csv"), sample("teams.csv"), sample("participants.csv"))

    def needs_setup(store):
        if store.reference is None:
            raise engine.DataError("Load the events, teams and participants first.")

    @app.before_request
    def only_this_site():
        """Refuse changes sent from any other website."""
        origin = request.headers.get("Origin")
        if request.method == "POST" and origin and origin != request.host_url.rstrip("/"):
            abort(403)

    @app.errorhandler(413)
    def too_big(_):
        flash("Those files are too big. The limit is 20 MB.", "error")
        return redirect(url_for("upload"))

    # ---------- Pages ----------

    @app.get("/")
    def home():
        return redirect(url_for("teams" if Store(path).reference else "upload"))

    @app.get("/upload")
    def upload():
        store = Store(path)
        by = "gates" if request.args.get("by") == "gates" else "csv"
        if not store.reference:
            return page("upload", store, by=by)
        return page("upload", store, by=by, is_demo=store.reference == demo_reference(),
                    people=people(store), gates=gate_panels(store) if by == "gates" else [])

    def people(store):
        """Everyone who can scan, with their team's venue and time window."""
        found = []
        for code, team_id in sorted(store.reference["participants"].items(), key=lambda p: (p[1], p[0])):
            team = store.reference["teams"][team_id]
            found.append({"code": code, "team": team, "event": store.reference["events"][team["event_id"]],
                          "lead": code == team["lead_code"]})
        return found

    def gate_panels(store):
        """What each simulated gate shows, with a useful scan already filled in."""
        outcome = store.outcome()
        everyone = people(store)
        next_team = next((r["team_id"] for r in outcome["results"].values() if r["status"] != engine.QUALIFIED),
                         everyone[0]["team"]["team_id"])
        team = [p for p in everyone if p["team"]["team_id"] == next_team]
        times = [entry["scan"]["scan_time"] for gate in store.gates.values() for entry in gate["log"]]
        panels = []
        for gate_id, gate in store.gates.items():
            person = next((p for p in team if p["lead"] == (gate_id == "G1")), team[0])
            event = person["event"]
            clock = event["window_start"]
            if times:  # one minute after the latest simulated scan
                clock = f"{datetime.fromisoformat(max(times)) + timedelta(minutes=1)}"
            if not event["window_start"] <= clock <= event["window_end"]:
                clock = event["window_start"]
            log = [{**entry, "status": "Held at the gate" if entry["queued"] else
                    engine.scan_status(entry["scan"], store.reference, outcome["conflicts"])}
                   for entry in gate["log"]]
            panels.append({"id": gate_id, "online": gate["online"], "log": log[::-1][:6], "person": person,
                           "clock": clock, "held": sum(entry["queued"] for entry in gate["log"])})
        return panels

    @app.get("/teams")
    def teams():
        store = Store(path)
        pairs = {}
        if store.reference:
            pairs = {team_id: engine.pairs_for_team(store.reference, store.records, store.decisions, team_id)
                     for team_id in store.reference["teams"]}
        return page("teams", store, pairs=pairs, shuffles=SHUFFLES,
                    fragile={team_id: engine.scans_without_backup(found) for team_id, found in pairs.items()})

    @app.get("/results.csv")
    def download():
        store = Store(path)
        if not store.reference:
            return redirect(url_for("upload"))
        # The first character tells Excel that the file is UTF-8.
        text = "\ufeff" + engine.results_csv(store.outcome()["results"])
        return Response(text, mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=team-results.csv"})

    @app.get("/board")
    def board():
        """A full-screen board for a projector. It asks for ?rows=1 every two seconds."""
        store = Store(path)
        rows = []
        if store.reference:
            rows = sorted(store.outcome()["results"].values(),
                          key=lambda r: (r["completion_time"] is None, r["completion_time"] or "", r["team_id"]))
        return render_template("_board_rows.html" if request.args.get("rows") else "board.html", rows=rows)

    @app.route("/selftest", methods=["GET", "POST"])
    def self_test():
        checks = selftest.run(DATA) if request.method == "POST" else None
        return page("self_test", Store(path), checks=checks)

    @app.get("/conflicts")
    def conflicts():
        store = Store(path)
        cards = []
        if store.reference:
            for scan_id, versions in store.outcome()["conflicts"].items():
                options = []
                for version in versions:
                    key = engine.version_of(version)
                    options.append({**version, "choice": json.dumps([scan_id, key]),
                                    "effects": engine.preview(store.reference, store.records, store.decisions,
                                                              scan_id, key)})
                cards.append({"scan_id": scan_id, "options": options})
        return page("conflicts", store, cards=cards, volunteer=session.get("volunteer", ""))

    @app.get("/changes")
    def changes():
        return page("changes", Store(path))

    @app.get("/unconfirmed")
    def unconfirmed():
        return page("unconfirmed", Store(path))

    # ---------- Actions ----------

    @app.post("/demo/teams")
    def demo_teams():
        return change(lambda store: store.set_reference(demo_reference()),
                      "Loaded the demo teams. Now add scans.", "upload")

    @app.post("/demo/gates")
    def demo_gates():
        def action(store):
            if not store.reference:
                store.set_reference(demo_reference())
            for number in (1, 2):
                store.add_scans(engine.read_scans(sample(f"scans_gate{number}.csv")), f"gate {number} file")
        return change(action, "Loaded the demo files from both gates.", "teams")

    @app.post("/demo/late")
    def demo_late():
        def action(store):
            needs_setup(store)
            store.add_scans(engine.read_scans(sample("scans_late.csv")), "late scans file")
        return change(action, "Added the late scans. Here is what changed.", "changes")

    @app.post("/setup")
    def setup():
        def action(store):
            files = [request.files.get(name) for name in ("events", "teams", "participants")]
            if not all(files):
                raise engine.DataError("Choose all three files.")
            store.set_reference(engine.read_reference(*(f.read() for f in files)))
        return change(action, "Loaded your files. Now add the scans.", "upload")

    @app.post("/scans")
    def scan_files():
        def action(store):
            needs_setup(store)
            files = [f for f in request.files.getlist("files") if f.filename]
            if not files:
                raise engine.DataError("Choose at least one CSV file.")
            # Read every file first, so one bad file can't leave a half-finished upload.
            batches = [(f.filename, engine.read_scans(f.read(), f.filename)) for f in files]
            store.add_scans([s for _, batch in batches for s in batch], ", ".join(name for name, _ in batches))
        return change(action, "Scans added. Here is what changed.", "changes")

    def what_changed(store):
        """The latest team changes as one sentence, for the simulator."""
        changes = store.history[-1]["changes"]
        if not changes:
            return "No team changed."
        return "; ".join(f"{c['team_name']}: {c['change_type'].lower()}" for c in changes) + "."

    @app.post("/gate/scan")
    def gate_scan():
        def action(store):
            needs_setup(store)
            form = request.form
            gate_id = form.get("gate_id", "")
            scan = store.gate_scan(gate_id, form.get("participant_code", ""), form.get("venue", ""),
                                   form.get("scan_time", ""))
            if store.gates[gate_id]["online"]:
                return f"{gate_id} uploaded {scan['scan_id']} for {scan['participant_code']}. {what_changed(store)}"
            return f"{gate_id} is offline, so {scan['scan_id']} is held at the gate."
        return change(action, "", "upload", by="gates")

    @app.post("/gate/resend")
    def gate_resend():
        def action(store):
            needs_setup(store)
            gate_id, changed = request.form.get("gate_id", ""), request.form.get("changed") == "yes"
            scan = store.gate_resend(gate_id, changed)
            what = f"a changed copy of {scan['scan_id']}" if changed else f"{scan['scan_id']} again"
            if store.gates[gate_id]["online"]:
                return f"{gate_id} sent {what}. {what_changed(store)}"
            return f"{gate_id} is offline, so {what} is held at the gate."
        return change(action, "", "upload", by="gates")

    @app.post("/gate/connection")
    def gate_connection():
        def action(store):
            needs_setup(store)
            gate_id, online = request.form.get("gate_id", ""), request.form.get("online") == "yes"
            sent = store.gate_connect(gate_id, online)
            if not online:
                return f"{gate_id} is offline. New scans will be held at the gate."
            if not sent:
                return f"{gate_id} is online again. Nothing was waiting."
            return (f"{gate_id} is online again and uploaded {sent} late record{'' if sent == 1 else 's'}. "
                    f"{what_changed(store)}")
        return change(action, "", "upload", by="gates")

    @app.post("/confirm")
    def confirm():
        volunteer = request.form.get("volunteer", "").strip()
        session["volunteer"] = volunteer
        try:
            scan_id, version = json.loads(request.form.get("choice", ""))
        except (ValueError, TypeError):
            abort(400)
        return change(lambda store: store.confirm(scan_id, version, volunteer), f"Confirmed {scan_id}.", "conflicts")

    @app.post("/reopen")
    def reopen():
        scan_id = request.form.get("scan_id", "")
        return change(lambda store: store.reopen(scan_id), f"Reopened {scan_id}.", "conflicts")

    @app.post("/reset")
    def reset():
        return change(lambda store: store.reset(), "All data cleared.", "upload")

    @app.post("/shuffle")
    def shuffle():
        store = Store(path)
        if not store.records:
            abort(400)
        return jsonify(runs=engine.shuffle_check(store.reference, store.records, store.decisions, SHUFFLES))

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=int(os.environ.get("PORT", 5050)))
