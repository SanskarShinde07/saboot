# Test dataset

All teams, people and scans are fictional. There are 3 events, 16 teams and 48 participants.

## Input files

| File | What it holds |
|---|---|
| `events.csv` | Venue and time window for each event |
| `teams.csv` | Each team's event and lead |
| `participants.csv` | Which team each person belongs to |
| `scans_gate1.csv` | Scans from gate 1 |
| `scans_gate2.csv` | Scans from gate 2, uploaded late and out of order |
| `scans_late.csv` | Records that arrive after the first result, for the demo |
| `demo_decisions.csv` | The version a volunteer confirms for each conflict |

## Expected answers

| Step | Load | Compare with | Qualified |
|---|---|---|---|
| 1 | Gate 1 and gate 2 | `expected/1_first_upload.csv` | 8 |
| 2 | Add `scans_late.csv` | `expected/2_after_late_upload.csv` | 8 |
| 3 | Apply `demo_decisions.csv` | `expected/3_after_decisions.csv` | 10 |

Step 2 has the same total as step 1, but different teams: T09 is gained and T14 is lost.

## What each team tests

| Team | Case |
|---|---|
| T01 | Exact repeat, wrong-venue scan, then a conflict that changes the pair |
| T02 | Lead scans twice, but no other member scans |
| T03 | Members scan, but the lead doesn't |
| T04 | Member arrives before the lead |
| T05 | Same completion time, decided by lead scan ID |
| T06 | Member scans only at the wrong venue |
| T07 | Member scans after the window closes |
| T08 | Conflict in the first upload |
| T09 | Qualifies only after a late upload |
| T10 | Late upload gives an earlier completion time |
| T11 | Scans exactly at the window start and end |
| T12 | Nobody scans |
| T13 | Same completion time, decided by member scan ID |
| T14, T15 | One scan ID names people from two different teams |
| T16 | Normal team, with an exact repeat uploaded late |

Scan `S033` has the code `X99`, which isn't registered, so it must be ignored.

## Assumptions to confirm with the organisers

- The time window is a fixed start and end, and both ends count.
- Two scans are an exact repeat if everything except `upload_time` matches.
- Scan IDs are compared as text. Ours all have three digits, so number order gives the same answer.
