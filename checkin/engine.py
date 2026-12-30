"""Works out which teams qualified. Nothing here reads or writes files.

The main rule: every answer is calculated from all the records each time, so
the order in which records were uploaded can never change the result.
"""

import csv
import io
import random
from collections import defaultdict
from datetime import datetime

QUALIFIED = "Qualified"
UNCONFIRMED = "Unconfirmed"

# Two records with the same scan ID are an exact repeat if all of these match.
# upload_time is left out because a resent scan naturally arrives later.
VERSION_FIELDS = ("participant_code", "venue", "scan_time", "gate_id")

TIME_FORMATS = ("%d-%m-%Y %H:%M", "%d-%m-%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S")


class DataError(ValueError):
    """The supplied data has a problem the user needs to fix."""


# ---------- Reading data ----------

def parse_time(text, where="time"):
    """Turn a date and time into one standard format, so times compare correctly."""
    text = (text or "").strip()
    parsed = None
    try:
        parsed = datetime.fromisoformat(text) if len(text) > 10 else None
    except ValueError:
        for fmt in TIME_FORMATS:
            try:
                parsed = datetime.strptime(text, fmt)
                break
            except ValueError:
                pass
    if parsed is None or parsed.tzinfo is not None:
        raise DataError(f"{where}: '{text}' is not a valid time. Use a format like 2026-12-30 09:05.")
    return parsed.strftime("%Y-%m-%d %H:%M:%S")


def read_csv(content, name, required, optional=()):
    """Read CSV text or bytes and check that every required value is present."""
    if isinstance(content, bytes):
        try:
            content = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise DataError(f"{name}: this isn't a readable CSV file. Save it as CSV (UTF-8).") from None
    reader = csv.DictReader(io.StringIO(content))
    headers = [(h or "").strip().lower().replace(" ", "_") for h in reader.fieldnames or []]
    missing = [c for c in required if c not in headers]
    if missing:
        raise DataError(f"{name}: missing column {', '.join(missing)}.")
    reader.fieldnames = headers
    rows = []
    for number, raw in enumerate(reader, start=2):
        row = {c: (raw.get(c) or "").strip() for c in (*required, *optional)}
        for column in required:
            if not row[column]:
                raise DataError(f"{name}, row {number}: {column} is empty.")
        rows.append(row)
    if not rows:
        raise DataError(f"{name}: there are no rows.")
    return rows


def clean_scan(row, where="Scan"):
    scan = {k: (row.get(k) or "").strip() for k in ("scan_id", *VERSION_FIELDS, "upload_time")}
    for column in ("scan_id", "participant_code", "venue", "scan_time"):
        if not scan[column]:
            raise DataError(f"{where}: {column} is empty.")
    scan["scan_time"] = parse_time(scan["scan_time"], f"{where}, scan_time")
    if scan["upload_time"]:
        scan["upload_time"] = parse_time(scan["upload_time"], f"{where}, upload_time")
    return scan


def read_scans(content, name="scans"):
    rows = read_csv(content, name, ("scan_id", "participant_code", "venue", "scan_time"),
                    ("gate_id", "upload_time"))
    return [clean_scan(row, f"{name}, row {i}") for i, row in enumerate(rows, start=2)]


def _index(rows, key, name):
    found = {}
    for row in rows:
        if row[key] in found:
            raise DataError(f"{name}: {key} {row[key]} appears more than once.")
        found[row[key]] = row
    return found


def read_reference(events, teams, participants):
    """Read the three setup files and check that they agree with each other."""
    events = _index(read_csv(events, "events", ("event_id", "event_name", "venue", "window_start", "window_end")),
                    "event_id", "events")
    for event in events.values():
        for column in ("window_start", "window_end"):
            event[column] = parse_time(event[column], f"events, {event['event_id']} {column}")
        if event["window_start"] > event["window_end"]:
            raise DataError(f"events: {event['event_id']} ends before it starts.")
    teams = _index(read_csv(teams, "teams", ("team_id", "team_name", "event_id", "lead_code")), "team_id", "teams")
    people = _index(read_csv(participants, "participants", ("participant_code", "team_id")),
                    "participant_code", "participants")
    people = {code: row["team_id"] for code, row in people.items()}
    for code, team_id in people.items():
        if team_id not in teams:
            raise DataError(f"participants: {code} belongs to {team_id}, which isn't in teams.")
    for team in teams.values():
        if team["event_id"] not in events:
            raise DataError(f"teams: {team['team_id']} uses event {team['event_id']}, which isn't in events.")
        if people.get(team["lead_code"]) != team["team_id"]:
            raise DataError(f"teams: lead {team['lead_code']} isn't a registered member of {team['team_id']}.")
    return {"events": events, "teams": teams, "participants": people}


# ---------- Step 1: repeats and conflicts ----------

def version_of(scan):
    return tuple(scan[field] for field in VERSION_FIELDS)


def group_versions(records):
    """scan ID -> its different versions. Exact repeats collapse into one."""
    versions = defaultdict(set)
    for record in records:
        versions[record["scan_id"]].add(version_of(record))
    return {scan_id: sorted(found) for scan_id, found in versions.items()}


def confirmed_version(versions, decision):
    """The version a volunteer confirmed, or None if they still need to decide.

    If a new version arrives after the decision, the volunteer hasn't seen it,
    so the conflict opens again.
    """
    if not decision:
        return None
    chosen = tuple(decision["version"])
    seen = {tuple(v) for v in decision["seen"]}
    return chosen if chosen in versions and set(versions) <= seen else None


def split_scans(records, decisions):
    """Return (usable scans, open conflicts)."""
    usable, conflicts = {}, {}
    for scan_id, versions in sorted(group_versions(records).items()):
        chosen = versions[0] if len(versions) == 1 else confirmed_version(versions, decisions.get(scan_id))
        if chosen:
            usable[scan_id] = {"scan_id": scan_id, **dict(zip(VERSION_FIELDS, chosen))}
        else:
            conflicts[scan_id] = [dict(zip(VERSION_FIELDS, v)) for v in versions]
    return usable, conflicts


# ---------- Step 2: checks and pairs ----------

def problem_with(scan, event):
    """Why this scan can't count for the event, or None if it is valid."""
    if scan["venue"] != event["venue"]:
        return f"at the wrong venue ({scan['venue']})"
    if scan["scan_time"] < event["window_start"]:
        return "before the time window"
    if scan["scan_time"] > event["window_end"]:
        return "after the time window"
    return None


def scan_status(scan, reference, conflicts):
    """One short phrase for what happened to an uploaded scan."""
    if scan["scan_id"] in conflicts:
        return "In conflict"
    team_id = reference["participants"].get(scan["participant_code"])
    if not team_id:
        return "Not registered"
    problem = problem_with(scan, reference["events"][reference["teams"][team_id]["event_id"]])
    return problem[0].upper() + problem[1:] if problem else "Valid"


def ranked_pairs(scans, team, event):
    """Every valid lead + member pair, best first."""
    valid = [s for s in scans if problem_with(s, event) is None]
    leads = [s for s in valid if s["participant_code"] == team["lead_code"]]
    members = [s for s in valid if s["participant_code"] != team["lead_code"]]
    pairs = [{"completion_time": max(lead["scan_time"], member["scan_time"]), "lead": lead, "member": member}
             for lead in leads for member in members]
    return sorted(pairs, key=lambda p: (p["completion_time"], p["lead"]["scan_id"], p["member"]["scan_id"]))


def _why_missing(label, scans, waiting, event):
    """Explain why a team has no valid scan from its lead or from another member."""
    if any(problem_with(s, event) is None for s in scans):
        return None
    notes = [f"{s['scan_id']} was {problem_with(s, event)}" for s in scans]
    notes += [f"{scan_id} is waiting for a volunteer" for scan_id in waiting]
    return f"{label}: {'; '.join(notes) if notes else 'no scan yet'}"


def calculate(reference, records, decisions):
    """Work out every team's status from the beginning."""
    usable, conflicts = split_scans(records, decisions)
    people = reference["participants"]

    by_team = defaultdict(list)
    for scan in usable.values():
        by_team[people.get(scan["participant_code"])].append(scan)

    results = {}
    for team_id, team in sorted(reference["teams"].items()):
        event = reference["events"][team["event_id"]]
        scans = by_team[team_id]
        pairs = ranked_pairs(scans, team, event)
        result = {"team_id": team_id, "team_name": team["team_name"], "event_name": event["event_name"],
                  "status": UNCONFIRMED, "completion_time": None, "lead_scan": None, "member_scan": None,
                  "reason": ""}
        if pairs:
            best = pairs[0]
            result.update(status=QUALIFIED, completion_time=best["completion_time"],
                          lead_scan=best["lead"], member_scan=best["member"])
        else:
            def is_lead(code):
                return code == team["lead_code"]

            def waiting(want_lead):
                return [scan_id for scan_id, versions in conflicts.items()
                        if any(people.get(v["participant_code"]) == team_id
                               and is_lead(v["participant_code"]) == want_lead for v in versions)]

            parts = [_why_missing("Lead", [s for s in scans if is_lead(s["participant_code"])],
                                  waiting(True), event),
                     _why_missing("Another member", [s for s in scans if not is_lead(s["participant_code"])],
                                  waiting(False), event)]
            result["reason"] = ". ".join(p for p in parts if p)
        results[team_id] = result

    unknown = sorted(s["scan_id"] for s in usable.values() if s["participant_code"] not in people)
    return {"results": results, "conflicts": conflicts, "unknown_scans": unknown}


# ---------- Step 3: what changed ----------

def pair_ids(result):
    if result["status"] != QUALIFIED:
        return None
    return result["lead_scan"]["scan_id"], result["member_scan"]["scan_id"]


def compare(old, new):
    """List the teams whose attendance, supporting pair or completion time changed."""
    changes = []
    for team_id, after in new.items():
        before = old.get(team_id)
        old_pair = pair_ids(before) if before else None
        new_pair = pair_ids(after)
        old_time = before["completion_time"] if before else None
        if not old_pair and not new_pair:
            continue
        if not old_pair:
            kind = "Attendance gained"
        elif not new_pair:
            kind = "Attendance lost"
        elif old_pair != new_pair:
            kind = "Pair changed"
        elif old_time != after["completion_time"]:
            kind = "Time changed"
        else:
            continue
        changes.append({"team_id": team_id, "team_name": after["team_name"], "change_type": kind,
                        "old_pair": old_pair, "new_pair": new_pair,
                        "old_time": old_time, "new_time": after["completion_time"]})
    return changes


# ---------- Stand-out features ----------

def shuffle_check(reference, records, decisions, times=200):
    """Recalculate in random upload orders. Returns True or False for each order."""
    expected = calculate(reference, records, decisions)
    return [calculate(reference, random.sample(records, len(records)), decisions) == expected
            for _ in range(times)]


def preview(reference, records, decisions, scan_id, version):
    """Which teams would change if a volunteer confirmed this version?"""
    trial = {**decisions, scan_id: {"version": version, "seen": group_versions(records)[scan_id]}}
    return compare(calculate(reference, records, decisions)["results"],
                   calculate(reference, records, trial)["results"])


def pairs_for_team(reference, records, decisions, team_id):
    """Every valid pair for one team, best first, to explain the choice."""
    team = reference["teams"][team_id]
    usable, _ = split_scans(records, decisions)
    scans = [s for s in usable.values() if reference["participants"].get(s["participant_code"]) == team_id]
    return ranked_pairs(scans, team, reference["events"][team["event_id"]])


def scans_without_backup(pairs):
    """The chosen scans a team can't lose: without them, no valid pair is left."""
    if not pairs:
        return []
    chosen = (pairs[0]["lead"]["scan_id"], pairs[0]["member"]["scan_id"])
    return [scan_id for scan_id in chosen
            if all(scan_id in (p["lead"]["scan_id"], p["member"]["scan_id"]) for p in pairs)]


def results_csv(results):
    """The team list as CSV text, with both supporting scans."""
    def safe(value):
        # Stop spreadsheet apps from running text that looks like a formula.
        value = value or ""
        return "'" + value if value[:1] in ("=", "+", "-", "@") else value

    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["team_id", "team_name", "event_name", "status", "completion_time",
                     "lead_scan_id", "lead_code", "lead_scan_time",
                     "member_scan_id", "member_code", "member_scan_time", "reason"])
    for r in results.values():
        row = [r["team_id"], r["team_name"], r["event_name"], r["status"], r["completion_time"]]
        for scan in (r["lead_scan"], r["member_scan"]):
            row += [scan["scan_id"], scan["participant_code"], scan["scan_time"]] if scan else ["", "", ""]
        writer.writerow([safe(value) for value in (*row, r["reason"])])
    return output.getvalue()
