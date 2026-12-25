#!/usr/bin/env python3
"""Generic (<200 LOC) Build Book due-out, hash-chain log, cumulative gate & HTML parity checker."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import pathlib
import re
import sys
import tempfile

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
BARE_PASS = {"pass", "ok", "good", "yes", "done", "checked"}


def _sha256(path: pathlib.Path) -> str: return hashlib.sha256(path.read_bytes()).hexdigest()
def _entry_hash(entry: dict) -> str: return hashlib.sha256(json.dumps(entry, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def gate_codes(due_doc: dict, gate: str) -> list[str]:
    names = [g["gate"] for g in due_doc.get("power_gates", [])]
    return [c for g in due_doc["power_gates"][: names.index(gate) + 1] for c in g["adds"]] if gate in names else []


def _when(entry: dict) -> dt.datetime | None:
    try: t = dt.datetime.fromisoformat(str(entry.get("timestamp", "")))
    except ValueError: return None
    return t if t.tzinfo else None


def _check_sim_target(spec: dict, root: pathlib.Path) -> list[str]:
    if spec.get("kind") != "SIM": return []
    tgt, code = spec.get("target"), spec["code"]
    if not isinstance(tgt, dict) or not all(tgt.get(k) for k in ("file", "field", "unit", "definition")): return [f"BAD_SIM_TARGET {code}"]
    fp = root / tgt["file"]
    if not fp.is_file() or fp.suffix != ".json": return [f"BAD_SIM_FILE {code}: {tgt['file']}"]
    cur = json.loads(fp.read_text(encoding="utf-8"))
    for part in tgt["field"].split("."):
        if not isinstance(cur, dict) or part not in cur: return [f"BAD_SIM_FIELD {code}: {tgt['file']}:{tgt['field']}"]
        cur = cur[part]
    return []


def validate_due_outs(due_doc: dict, root: pathlib.Path) -> list[str]:
    errs, seen = [], set()
    if (ov := due_doc.get("overlay_path", "")) and not (root / ov).is_file(): errs.append(f"MISSING_OVERLAY: {ov}")
    for row in due_doc.get("due_outs", []):
        code = row.get("code", "")
        if not code or code in seen: errs.append(f"DUP_OR_EMPTY_CODE {code}")
        seen.add(code)
        if row.get("kind") not in ("GATE", "SIM"): errs.append(f"BAD_KIND {code}: {row.get('kind')}")
        errs.extend(_check_sim_target(row, root))
    return errs


def validate_html_parity(html_path: pathlib.Path, due_doc: dict, root: pathlib.Path) -> list[str]:
    text, errs = html_path.read_text(encoding="utf-8"), []
    if re.findall(r"https?://\S+", text): errs.append("HTML_EXTERNAL_URL: offline Build Book must have 0 external URLs")
    if not (m := re.search(r'<script id="build-book-meta" type="application/json">(.*?)</script>', text, re.DOTALL)): return errs + ["HTML_MISSING_META"]
    meta = json.loads(m.group(1))
    for key, pkey in (("manual_sha256", "manual_path"), ("wireviz_sha256", "wireviz_path"), ("runbook_sha256", "runbook_path")):
        rel = due_doc.get(pkey, "")
        if not rel or not (root / rel).is_file() or meta.get(key) != _sha256(root / rel): errs.append(f"HTML_HASH_DRIFT {key}")
    if not (dm := re.search(r'<script id="build-book-due-outs" type="application/json">(.*?)</script>', text, re.DOTALL)): errs.append("HTML_MISSING_DUE_OUTS")
    elif json.loads(dm.group(1)) != due_doc.get("due_outs"): errs.append("HTML_DUE_OUTS_DRIFT")
    return errs


def _check_values(entry: dict, spec: dict, idx: int, code: str) -> list[str]:
    vals, lim, errs = entry.get("values"), spec.get("limit", {}), []
    if not isinstance(vals, list) or len(vals) != spec["count"]: return [f"SHORT_COUNT #{idx} {code}: expected {spec['count']}"]
    for v in vals:
        if isinstance(v, str) and v.strip().lower() in BARE_PASS: return [f"BARE_PASS_NO_NUMBER #{idx} {code}: '{v}' rejected"]
        if lim.get("only_ol"):
            if v != "OL": errs.append(f"EXPECTED_OL #{idx} {code}: got {v!r}")
            continue
        if lim.get("allow_ol") and v == "OL": continue
        if ("min" in lim or "max" in lim) and (not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or ("min" in lim and v < lim["min"]) or ("max" in lim and v > lim["max"])):
            errs.append(f"OUT_OF_LIMIT #{idx} {code}: {v!r} outside [{lim.get('min')}, {lim.get('max')}]")
        if "allowed" in lim and v not in lim["allowed"]: errs.append(f"OUT_OF_LIMIT #{idx} {code}: {v!r} not in {lim['allowed']}")
        if lim.get("sha256_hex") and (not isinstance(v, str) or not HEX64_RE.match(v)): errs.append(f"BAD_SHA256 #{idx} {code}: {v!r}")
    if lim.get("match_all") and len(set(vals)) != 1: errs.append(f"MISMATCHED_BACKUPS #{idx} {code}: backups differ")
    return errs


def validate_as_built(
    due_doc: dict, log_doc: dict, *, allow_pretend: bool = False, prev_doc: dict | None = None, verify_files: bool = False, root: pathlib.Path = REPO_ROOT
) -> list[str]:
    errs: list[str] = []
    if log_doc.get("pretend") is True and not allow_pretend: errs.append("PRETEND_IN_REAL_LOG: pretend=true forbidden in real as_built.json")
    uid, by_code = log_doc.get("unit_id"), {r["code"]: r for r in due_doc.get("due_outs", [])}
    prev_e, cur_e = (prev_doc.get("entries", []) if prev_doc else []), log_doc.get("entries", [])
    if prev_e and cur_e[: len(prev_e)] != prev_e: errs.append("HISTORY_TAMPERED: prior append-only entries modified or deleted")
    prev_hash, latest, photo_owners, sample_hits = "GENESIS", {}, {}, 0
    for idx, entry in enumerate(cur_e):
        code = entry.get("code", "")
        if entry.get("prev_sha256") != prev_hash: errs.append(f"BROKEN_HASH_CHAIN #{idx} {code}")
        prev_hash = _entry_hash(entry)
        if entry.get("pretend") is True and not allow_pretend: errs.append(f"PRETEND_ENTRY #{idx} {code}")
        if code not in by_code: errs.append(f"UNKNOWN_CODE #{idx}: {code}"); continue
        spec, latest[code] = by_code[code], (idx, entry)
        if entry.get("unit") != spec["unit"]: errs.append(f"MISSING_OR_BAD_UNIT #{idx} {code}")
        if spec["kind"] == "SIM" and entry.get("definition") != spec["target"]["definition"]: errs.append(f"UNIT_OR_DEF_MISMATCH #{idx} {code}")
        if entry.get("unit_id") != uid: errs.append(f"MISMATCHED_UNIT_ID #{idx} {code}")
        sample_hits += entry.get("values") == due_doc.get("sample_values", {}).get(code)
        psh = entry.get("photo_sha256")
        if spec.get("cam_check") or psh is not None:
            psh_s = str(psh or "")
            if not HEX64_RE.match(psh_s) or psh_s == "0" * 64 or entry.get("photo_fresh") is not True or int(entry.get("photo_frames", 0)) < 1:
                errs.append(f"STALE_OR_MISSING_PHOTO #{idx} {code}")
            elif not allow_pretend and photo_owners.setdefault(psh_s, idx) != idx:
                errs.append(f"REUSED_PHOTO #{idx} {code}")
            if verify_files:
                pf = entry.get("photo_file", "")
                fp = root / pf if pf else None
                if not pf or not fp or not fp.is_file() or _sha256(fp) != psh_s: errs.append(f"BAD_PHOTO_FILE #{idx} {code}")
    if not allow_pretend and cur_e and sample_hits >= 5 and 2 * sample_hits >= len(cur_e):
        errs.append(f"COPIED_SAMPLE_LOG: {sample_hits} entries match sample_values")
    for code, (idx, entry) in latest.items():
        if str(entry.get("status", "")).strip().upper() == "FAIL": errs.append(f"LATEST_FAIL #{idx} {code}")
        errs.extend(_check_values(entry, by_code[code], idx, code))
    return errs


def check_ready_for(due_doc: dict, log_doc: dict, gate: str, *, root: pathlib.Path = REPO_ROOT) -> list[str]:
    if not (codes := gate_codes(due_doc, gate)): return [f"UNKNOWN_GATE: {gate}"]
    errs, now, last = validate_as_built(due_doc, log_doc, verify_files=True, root=root), dt.datetime.now(dt.UTC), None
    latest = {e.get("code"): e for e in log_doc.get("entries", [])}
    errs += [f"MISSING_PREREQ {gate}: {code}" for code in codes if code not in latest]
    for idx, e in enumerate(log_doc.get("entries", [])):
        if not all(str(e.get(k, "")).strip() for k in ("timestamp", "meter", "reader")): errs.append(f"MISSING_META #{idx} {e.get('code')}")
        elif (t := _when(e)) is None or t > now or (last and t < last): errs.append(f"BAD_TIME #{idx} {e.get('code')}")
        else: last = t
    return errs


def make_pretend_log(due_doc: dict) -> dict:
    entries, prev_h = [], "GENESIS"
    for idx, r in enumerate(due_doc["due_outs"]):
        e = {"code": r["code"], "unit": r["unit"], "unit_id": "PRETEND-001", "values": due_doc["sample_values"][r["code"]], "pretend": True, "prev_sha256": prev_h}
        if r["kind"] == "SIM": e["definition"] = r["target"]["definition"]
        if r.get("cam_check"): e.update({"photo_sha256": f"{idx + 1:064x}", "photo_fresh": True, "photo_frames": 1})
        prev_h = _entry_hash(e); entries.append(e)
    return {"schema": "build_book.as_built.v1", "robot_id": due_doc["robot_id"], "stage": due_doc["stage"], "unit_id": "PRETEND-001", "pretend": True, "entries": entries}


def main() -> int:
    ap = argparse.ArgumentParser()
    for fl, df in (("--due-outs", "due_outs.json"), ("--as-built", "as_built.json"), ("--html", "build_book.html")):
        ap.add_argument(fl, type=pathlib.Path, default=REPO_ROOT / "docs/build_book" / df)
    ap.add_argument("--prev-log", type=pathlib.Path); ap.add_argument("--ready-for", type=str)
    ap.add_argument("--verify-files", action="store_true"); ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    due = json.loads(args.due_outs.read_text(encoding="utf-8"))
    if args.self_test:
        assert not validate_due_outs(due, REPO_ROOT)
        with tempfile.NamedTemporaryFile("w", suffix="_PRETEND.json") as tf:
            json.dump(make_pretend_log(due), tf); tf.flush()
            assert not validate_as_built(due, json.loads(pathlib.Path(tf.name).read_text()), allow_pretend=True)
        print(f"SELF_TEST_PASS: {len(due['due_outs'])} due-outs OK"); return 0
    log = json.loads(args.as_built.read_text(encoding="utf-8"))
    prev = json.loads(args.prev_log.read_text(encoding="utf-8")) if args.prev_log else None
    errs = validate_due_outs(due, REPO_ROOT) + (check_ready_for(due, log, args.ready_for) if args.ready_for else validate_as_built(due, log, prev_doc=prev, verify_files=args.verify_files))
    if not args.ready_for:
        open_fail = [e for e in errs if e.startswith(("LATEST_FAIL", "OUT_OF_LIMIT", "EXPECTED_OL"))]
        if open_fail: print("OPEN FAILURES (no power step will unlock):", *open_fail, sep="\n  ")
        errs = [e for e in errs if e not in open_fail] + (validate_html_parity(args.html, due, REPO_ROOT) if args.html.is_file() else [])
    if errs: print("\n".join(errs), file=sys.stderr); return 1
    print(f"READY_FOR_OK: {args.ready_for}" if args.ready_for else f"BUILD_BOOK_OK: {len(due['due_outs'])} due-outs, {len(log['entries'])} logged entries"); return 0


if __name__ == "__main__":
    sys.exit(main())
