"""Saves everything in one JSON file, so a restart loses nothing."""

import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path

from . import engine


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def empty(reference=None):
    return {"reference": reference, "records": [], "decisions": {}, "results": {}, "history": [],
            "gates": {"G1": {"online": True, "log": []}, "G2": {"online": True, "log": []}}}


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.data = empty()
        if self.path.exists():
            self.data.update(json.loads(self.path.read_text(encoding="utf-8")))

    # ---------- Reading ----------

    @property
    def reference(self):
        return self.data["reference"]

    @property
    def records(self):
        return self.data["records"]

    @property
    def decisions(self):
        return self.data["decisions"]

    @property
    def history(self):
        return self.data["history"]

    @property
    def gates(self):
        return self.data["gates"]

    def outcome(self):
        return engine.calculate(self.reference, self.records, self.decisions)

    # ---------- Changing (each one recalculates and saves) ----------

    def set_reference(self, reference):
        """Load new events, teams and participants. This starts a new session."""
        self.data = empty(reference)
        self._recalculate("Loaded events, teams and participants")

    def add_scans(self, scans, label):
        # Every record is kept, even repeats. The engine decides what counts.
        self.records.extend(scans)
        self._recalculate(f"Added {len(scans)} record{'' if len(scans) == 1 else 's'}: {label}")

    def confirm(self, scan_id, version, volunteer):
        volunteer = volunteer.strip()
        versions = engine.group_versions(self.records).get(scan_id, [])
        if not volunteer:
            raise engine.DataError("Enter the volunteer's name.")
        if tuple(version) not in versions:
            raise engine.DataError(f"{scan_id} has no such version.")
        self.decisions[scan_id] = {"version": list(version), "seen": [list(v) for v in versions],
                                   "volunteer": volunteer, "decided_at": now()}
        self._recalculate(f"{volunteer} confirmed {scan_id}")

    def reopen(self, scan_id):
        if self.decisions.pop(scan_id, None):
            self._recalculate(f"Reopened {scan_id}")

    # ---------- Gate simulator ----------
    # Each gate keeps a log of what it sent. An offline gate holds its records
    # ("queued") and uploads them all when it reconnects, like a real device.

    def gate_scan(self, gate_id, code, venue, scan_time):
        scan = engine.clean_scan({"scan_id": self._next_scan_id(), "participant_code": code, "venue": venue,
                                  "scan_time": scan_time, "gate_id": gate_id}, "New scan")
        self._send(gate_id, scan, "Scan")
        return scan

    def gate_resend(self, gate_id, changed):
        """Send the gate's last scan again, exactly or with a different time."""
        scans = [entry["scan"] for entry in self._gate(gate_id)["log"] if entry["kind"] == "Scan"]
        if not scans:
            raise engine.DataError("This gate has no scan to resend yet.")
        scan = dict(scans[-1])
        if changed:
            later = datetime.fromisoformat(scan["scan_time"]) + timedelta(minutes=10)
            scan["scan_time"] = later.strftime("%Y-%m-%d %H:%M:%S")
        self._send(gate_id, scan, "Changed copy" if changed else "Exact repeat")
        return scan

    def gate_connect(self, gate_id, online):
        """Go offline, or reconnect and upload everything that was held back."""
        gate = self._gate(gate_id)
        gate["online"] = online
        held = [entry for entry in gate["log"] if entry["queued"]] if online else []
        for entry in held:
            entry["queued"] = False
        if held:
            self.add_scans([{**entry["scan"], "upload_time": now()} for entry in held], f"{gate_id} reconnected")
        else:
            self._save()
        return len(held)

    def _gate(self, gate_id):
        if gate_id not in self.gates:
            raise engine.DataError(f"There is no gate called {gate_id}.")
        return self.gates[gate_id]

    def _send(self, gate_id, scan, kind):
        gate = self._gate(gate_id)
        gate["log"].append({"scan": scan, "kind": kind, "queued": not gate["online"]})
        if gate["online"]:
            self.add_scans([{**scan, "upload_time": now()}], f"{gate_id}, {kind.lower()} {scan['scan_id']}")
        else:
            self._save()

    def _next_scan_id(self):
        used = [r["scan_id"] for r in self.records]
        used += [entry["scan"]["scan_id"] for gate in self.gates.values() for entry in gate["log"]]
        numbers = [int(m[1]) for m in (re.fullmatch(r"S(\d+)", scan_id) for scan_id in used) if m]
        return f"S{max(numbers, default=0) + 1:03}"

    # ---------- Clearing and saving ----------

    def reset(self):
        self.path.unlink(missing_ok=True)
        self.__init__(self.path)

    def _recalculate(self, action):
        old = self.data["results"]
        new = self.outcome()["results"]
        self.data["results"] = new
        self.history.append({
            "at": now(), "action": action, "changes": engine.compare(old, new),
            "qualified": sum(r["status"] == engine.QUALIFIED for r in new.values()),
        })
        self._save()

    def _save(self):
        # Write to a temporary file first, so a crash can't leave a half-written save.
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, self.path)
