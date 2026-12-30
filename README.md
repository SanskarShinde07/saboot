# Team check-in

Shows which Codeathon teams have qualified, when, and the two scans that prove it. The answer is the same whatever order the gate records arrive in.

Built for **Codeathon 2026, Theme 3 (Digital Trust), Problem Statement 2: "When can two gate records confirm one team?"**

## Run it

You need Python 3 (tested on 3.12). The first install needs internet; after that the app works offline.

**Mac or Linux**

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

**Windows**

```bat
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python app.py
```

Then open http://localhost:5050 in a browser. Press Ctrl+C in the terminal to stop the app.

## Run it on GitHub Pages

GitHub Pages can only serve files, so `index.html` runs the same Python app inside the visitor's browser with [Pyodide](https://pyodide.org). `sw.js` passes each page request to it. There is only one set of rules: `checkin/engine.py`.

- In the repository's **Settings → Pages**, choose **Deploy from a branch**, then the branch and **/ (root)**.
- Starting needs internet and downloads about 6 MB. Later starts are faster.
- Each visitor has their own data, saved in their browser. Two laptops don't share scans.
- Keep the first tab open while you use the live board, because the app runs in that tab.
- If you add a file that the app needs, add it to `FILES` in `index.html`. A test checks this.

## Built with

Python and Flask, HTML, Tailwind CSS and a little JavaScript. The finished CSS is in `static/app.css`, so you don't need Node.js to run the app.

To change the design, edit the files in `templates/` or `styles/`, then rebuild the CSS:

```bash
npm install
npm run css
```

## Input

**1. Who is registered** (loaded once, as three CSV files)

| File | Columns |
|---|---|
| Events | `event_id`, `event_name`, `venue`, `window_start`, `window_end` |
| Teams | `team_id`, `team_name`, `event_id`, `lead_code` |
| Participants | `participant_code`, `team_id` |

**2. Scans** (added in either of two ways, or both)

- **CSV files:** `scan_id`, `participant_code`, `venue`, `scan_time`, and optionally `gate_id` and `upload_time`.
- **Gate simulator:** act as gate G1 or G2 and scan people one by one. A gate can go offline and upload late, resend an exact repeat, or send the same scan ID with a different time to cause a conflict.

## The rule

A team qualifies when its lead **and** a different registered member both scan at the event's venue, inside its time window. Either can arrive first.

## How it works

1. **Keep** every record that arrives.
2. **Clean:** an exact repeat counts once. If one scan ID has different details, no version counts until a volunteer confirms one.
3. **Check** the person, venue and time of each scan.
4. **Pair** the lead with every other member. The later scan is the completion time.
5. **Choose** the earliest completion time, then the smaller lead scan ID, then the smaller member scan ID.
6. **Save** the two supporting scans and show what changed.

Every change recalculates all teams from the beginning. That's why upload order can't affect the answer.

## Stand-out features

| Feature | What it does |
|---|---|
| **Shuffle proof** | Recalculates in 200 random orders and checks that every result matches |
| **What-if preview** | Shows a volunteer which teams each choice would change, before they confirm |
| **Why this pair?** | Ranks a team's valid pairs and explains why the first one won |
| **Weak-point check** | Shows which scan has no backup, so the team would lose attendance without it |
| **Live board** | A full-screen board for a projector that updates every two seconds |
| **Self-test** | Runs 18 checks with one click and shows expected and actual answers |
| **Download results** | A CSV of every team with both supporting scans |

## Demo

**With CSV files**

| Step | Do this | Result |
|---|---|---|
| 1 | Upload → **Use the demo teams**, then **Load both gates** | 8 teams qualify |
| 2 | Teams → **Shuffle the records** | The same result in all 200 orders |
| 3 | Upload → **Add the late scans** | Still 8, but T09 is gained and T14 is lost |
| 4 | Conflicts → confirm S003 at 09:10, S019 at 09:45 and S029 for T14-M1 | 10 teams qualify |
| 5 | Changes and Unconfirmed | What moved, and why the other 6 teams are missing |

**With the gate simulator** (clear all data and use the demo teams first)

| Step | Do this | Result |
|---|---|---|
| 1 | G2 → **Go offline** | New scans will be held at the gate |
| 2 | G1 → scan `T01-L`, then G2 → scan `T01-M1` | T01 is still waiting |
| 3 | G2 → **Reconnect and upload** | T01 qualifies from the late record |
| 4 | G2 → **Exact repeat** | Nothing changes |
| 5 | G2 → **With a different time** | A conflict opens and T01 loses attendance |
| 6 | Conflicts → confirm a version | T01 qualifies again |

## Files

| Path | What it holds |
|---|---|
| `app.py` | The web server and its pages |
| `templates/`, `styles/`, `static/` | HTML, Tailwind source, finished CSS and JavaScript |
| `checkin/engine.py` | All the rules |
| `checkin/storage.py` | Saving to `saved/state.json` |
| `data/` | Fictional test data and expected answers ([guide](data/README.md)) |
| `checkin/selftest.py` | The checks behind the Self-test page |
| `TESTING.md` | [How to test](TESTING.md) with CSV files and the simulator |
| `tests/` | Automated tests: `.venv/bin/python -m pytest` |

## Assumptions

- The time window has a fixed start and end, and both ends count.
- Two records are an exact repeat if everything except `upload_time` matches.
- Scan IDs are compared as text, so `S10` comes before `S9`.
- If a new version arrives after a volunteer has decided, the conflict opens again.

## Limits

- There is no login. The volunteer's name is a note, not proof of identity.
- It's made for one laptop at a time. Two people changing data at once could overwrite each other.
- Files must be CSV.
