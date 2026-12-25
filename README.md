# Robot Build Book Template (4-Layer NASA / Digital Thread Starter)

> **Reusable, offline, zero-SQLite Build Book template** for any physical robot or hardware project. Clone/use this template, swap in your robot's `due_outs.json`, wiring sheet, and micro-steps, and plug directly into a read-only Build Portal.

## The 4-Layer Architecture

| Layer | NASA / Commercial Name | File in This Template | Purpose |
|:--|:--|:--|:--|
| **1. Sequence Map** | Master AI&T Flow | `docs/build_book/build_book.html` + `power_gates` | Shows ordered stages, safe `DEAD` stop-points, and cumulative gates. |
| **2. Interface Spec (ICD)** | Interface Control Document | `hardware/wireviz/harness.yml` + `due_outs.json` | Single source of truth for pinouts, limits, and sim-overlay targets. |
| **3. Work Procedures (WOAs)** | Paint-by-Numbers Steps | `docs/RUNBOOK.md` + `docs/PLUG_IN_MANUAL.md` + micro-steps | One atomic physical action per screen, honest circuit states, blind checks. |
| **4. Workmanship Standards** | NASA-STD-8739 Style | Inline chips (`Prove Meter`, `Hands-Free Clip`, `GO DEAD`, `Check Cells`) | Reusable lab checks cited per step so screens stay clutter-free. |

## 14-Rule Frontline AI Supervision Runbook

1. **The script gives permission, not the AI.** Run `python3 hardware/check_build_book.py --ready-for <gate>` before every power step.
2. **The human flips every switch.** The AI never powers a supply, arms an actuator, or sends a motion command.
3. **One step per message.** State the honest circuit state first: `DEAD` (supply off & unclipped, battery out, ALL USB out, meter ~0 V) or exact live/partial state.
4. **Runbook order only.** Never walk `due_outs.json` as an ungrouped to-do list.
5. **Ask blind.** Ask for the reading with units before revealing the expected PASS/STOP range.
6. **Prove the meter** before every dead-circuit set: leads touched read near `0 Ω`, leads apart read `OL`.
7. **Log it before judging it,** honest failures included, with timezone-aware timestamp, meter, and reader.
8. **A photo never replaces a meter.** Verify file exists and matches SHA-256; zero frames or blurry = STOP.
9. **Never mix battery and bench supply.** Never plug anything in while live.
10. **Written, justified current limits.** Zero-load first, then one actuator, then full load. CC trip or voltage sag = STOP.
11. **Triple backup before flashing:** copy A, copy B, and a second-machine copy must all share the same SHA-256. Never commit raw flash dumps.
12. **Any STOP:** power off or battery out first, then USB. Write down the cause before retrying.
13. **Never** write actuator IDs blindly, use unreviewed vendor tools, or broadcast torque-on.
14. **Tired rule:** either side can call "done for today" at any time; start each session by re-reading the last log entry and re-proving dead.

## Zero-SQLite Progress & Notes ("Git eDHR")

- **One source of truth:** `docs/build_book/as_built.json` is an append-only, hash-chained birth certificate in git.
- **Auto-progress:** the HTML viewer reads `./as_built.json` read-only (`cache: "no-store"`), marks logged readings, jumps via **Resume From DEAD**, and displays any `note` field next to its step.
- **Notes:** use the **Copy Note** box in the sidebar to hand `NOTE [<step>]: <text>` to your Frontline AI to append safely to git.

## Wiring a New Robot into the Build Portal

1. Push your new repo to Forgejo with `docs/build_book/` containing `build_book.html`, `due_outs.json`, `as_built.json`, `calibrated_overlay.json`, and `figures/`.
2. Grant the read-only Build Portal host a dedicated `read_only=true` Ed25519 deploy key.
3. Add a 2-minute fast-forward sync entry + card on the portal index pointing to `docs/build_book/build_book.html` (and add an optional offline zip bundle).
4. Verify `python3 hardware/check_build_book.py --self-test && python3 hardware/check_build_book.py && pytest -v`.

## Quick Verification

```bash
python3 hardware/check_build_book.py --self-test
python3 hardware/check_build_book.py
pytest -v tests/test_build_book_template.py
python3 tools/check_secrets.py
```
