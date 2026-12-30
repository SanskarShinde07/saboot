# How to test

Start each test from **Upload → Clear all data**.

## 1. Self-test (1 minute)

**Self-test → Run all checks.** You should see **18 of 18 checks passed**. It doesn't use or change your own data.

## 2. CSV files

Use the files in the `data` folder.

| Step | Do this | You should see |
|---|---|---|
| 1 | Load `events.csv`, `teams.csv` and `participants.csv` | 16 teams, 48 participants, 3 events |
| 2 | Add `scans_gate1.csv` | 3 qualified |
| 3 | Add `scans_gate2.csv` | 8 qualified, 1 conflict |
| 4 | Add `scans_late.csv` | 8 qualified, 3 conflicts |
| 5 | Confirm S003 at 09:10, S019 at 09:45 and S029 for T14-M1 | 10 qualified, no conflicts |

**Order test:** clear the data and add the three scan files in a different order. After the third file you must again see 8 qualified and 3 conflicts, and **Teams → Download results** must give the same file.

**Repeat test:** add `scans_gate1.csv` again. Records goes up by 19, but the teams, times and pairs must not change.

**Bad file test:** add `teams.csv` as a scan file. You should see a clear error, and nothing should change.

To compare every team, open the files in `data/expected`.

## 3. Gate simulator

Click **Use the demo teams**, then **Gate simulator**. Set the venue and time shown for each scan.

| Step | Do this | Team T01 should be |
|---|---|---|
| 1 | G1 scans `T01-L`, Hall A, 09:05 | Waiting |
| 2 | G2 scans `T01-M1`, **Hall B**, 09:08 | Waiting: wrong venue |
| 3 | G2 goes offline, then scans `T01-M1`, Hall A, 09:10 | Waiting: held at the gate |
| 4 | G2 reconnects and uploads | Qualified at 09:10 with S001 + S003 |
| 5 | G2 sends an exact repeat | No change |
| 6 | G1 scans `T01-M2`, Hall A, 09:15 | No change, but S003 now has a backup |
| 7 | G2 resends with a different time | Conflict: still qualified, but at 09:15 with S001 + S004 |
| 8 | Conflicts → confirm S003 at 09:10 | Back to 09:10 with S001 + S003 |

Keep the **live board** open in a second window to watch each change.

## 4. Automated tests

```bash
.venv/bin/python -m pytest
```

## Making your own CSV

Copy a file from `data` and change it. Use a text editor or Google Sheets if you can: Excel may change the date format when it saves. The app also accepts `30-12-2026 09:05` and `30/12/2026 09:05` (day first).
