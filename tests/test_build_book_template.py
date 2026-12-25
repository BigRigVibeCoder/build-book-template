"""Starter regression tests for the reusable Robot Build Book template."""
from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import itertools
import json
import pathlib
import re
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
CHECKER = REPO_ROOT / "hardware" / "check_build_book.py"
DUE = json.loads((REPO_ROOT / "docs/build_book/due_outs.json").read_text(encoding="utf-8"))
HTML = REPO_ROOT / "docs/build_book/build_book.html"

_spec = importlib.util.spec_from_file_location("check_build_book", CHECKER)
cb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cb)


def _chain(rows: list[dict]) -> dict:
    prev = "GENESIS"
    out = []
    for raw in rows:
        e = dict(raw)
        e["prev_sha256"] = prev
        prev = cb._entry_hash(e)
        out.append(e)
    return {"unit_id": "UNIT-001", "pretend": False, "entries": out}


def test_checker_under_200_lines_and_offline_html() -> None:
    assert len(CHECKER.read_text(encoding="utf-8").splitlines()) < 200
    text = HTML.read_text(encoding="utf-8")
    assert not re.findall(r"https?://\S+", text)
    assert "wavego" not in text.lower() and "sentinel" not in text.lower()


def test_no_committed_pyc_files() -> None:
    pyc = list(REPO_ROOT.rglob("*.pyc"))
    # Ignore local caches inside pytest/python runs only when gitignored — verify git tracks zero .pyc files.
    tracked = subprocess.run(["git", "-C", str(REPO_ROOT), "ls-files", "*.pyc"], capture_output=True, text=True, check=False)
    assert tracked.stdout.strip() == "", f"Tracked .pyc files found: {tracked.stdout}"
    _ = pyc


def test_live_template_passes_checker() -> None:
    rc = subprocess.run([sys.executable, str(CHECKER), "--self-test"], capture_output=True, text=True, check=False)
    assert rc.returncode == 0, rc.stderr
    rc2 = subprocess.run([sys.executable, str(CHECKER)], capture_output=True, text=True, check=False)
    assert rc2.returncode == 0, rc2.stderr


def test_weight_alone_cannot_unlock_first_power(tmp_path: pathlib.Path) -> None:
    img = tmp_path / "p.jpg"
    img.write_bytes(b"scale-frame")
    h = hashlib.sha256(img.read_bytes()).hexdigest()
    t0 = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=10)
    r_weight = {
        "code": "S1-T0-R1", "unit": "g", "unit_id": "UNIT-001", "values": [940.0],
        "definition": DUE["due_outs"][0]["target"]["definition"],
        "photo_file": "p.jpg", "photo_sha256": h, "photo_fresh": True, "photo_frames": 1,
        "timestamp": t0.isoformat(), "meter": "scale", "reader": "Tech",
    }
    r_short = {
        "code": "S1-T0-R3", "unit": "ohm", "unit_id": "UNIT-001", "values": ["OL"],
        "timestamp": (t0 + dt.timedelta(minutes=1)).isoformat(), "meter": "DMM", "reader": "Tech",
    }
    r_pol = {
        "code": "S1-T0-R2", "unit": "V", "unit_id": "UNIT-001", "values": [5.02],
        "timestamp": (t0 + dt.timedelta(minutes=2)).isoformat(), "meter": "DMM", "reader": "Tech",
    }
    # Weight alone MUST be refused.
    errs_w = cb.check_ready_for(DUE, _chain([r_weight]), "stage1_power", root=tmp_path)
    assert any("S1-T0-R3" in e for e in errs_w) and any("S1-T0-R2" in e for e in errs_w)
    # Missing polarity OR missing short check MUST be refused.
    assert any("S1-T0-R2" in e for e in cb.check_ready_for(DUE, _chain([r_weight, r_short]), "stage1_power", root=tmp_path))
    assert any("S1-T0-R3" in e for e in cb.check_ready_for(DUE, _chain([r_weight, r_pol]), "stage1_power", root=tmp_path))
    # All three together unlock stage1_power, but still block stage1_next.
    assert cb.check_ready_for(DUE, _chain([r_weight, r_short, r_pol]), "stage1_power", root=tmp_path) == []
    assert any("MISSING_PREREQ" in e for e in cb.check_ready_for(DUE, _chain([r_weight, r_short, r_pol]), "stage1_next", root=tmp_path))
    # Honest fail-then-fix on S1-T1-R1.
    r_fail = {
        "code": "S1-T1-R1", "unit": "V", "unit_id": "UNIT-001", "values": [5.8], "status": "FAIL",
        "timestamp": (t0 + dt.timedelta(minutes=3)).isoformat(), "meter": "DMM", "reader": "Tech",
    }
    assert any("OUT_OF_LIMIT" in e for e in cb.check_ready_for(DUE, _chain([r_weight, r_short, r_pol, r_fail]), "stage1_next", root=tmp_path))
    r_pass = {
        "code": "S1-T1-R1", "unit": "V", "unit_id": "UNIT-001", "values": [5.01], "status": "PASS",
        "timestamp": (t0 + dt.timedelta(minutes=4)).isoformat(), "meter": "DMM", "reader": "Tech",
    }
    assert cb.check_ready_for(DUE, _chain([r_weight, r_short, r_pol, r_fail, r_pass]), "stage1_next", root=tmp_path) == []


def _screens() -> list[dict]:
    body = HTML.read_text(encoding="utf-8").split("const STEPS = [", 1)[1].split("];", 1)[0]
    out = []
    for ln in filter(None, (x.strip() for x in body.splitlines())):
        s = {k: (m.group(1) if (m := re.search(rf'{k}:"([^"]*)"', ln)) else "") for k in ("id", "mustBe", "after", "gate", "action")}
        out.append(s | {"codes": re.findall(r'"([^"]+)"', re.search(r"codes:\[(.*?)\]", ln).group(1))})
    return out


def test_screens_chain_gate_and_cover_every_reading() -> None:
    """Page and runbook must agree: states chain, every reading shown once, gates after their readings."""
    sc = _screens()
    assert [c for s in sc for c in s["codes"]] == [r["code"] for r in DUE["due_outs"]]
    assert sc[0]["mustBe"] == sc[-1]["after"] == "DEAD"
    for a, b in itertools.pairwise(sc):
        assert a["after"] == b["mustBe"], f"{a['id']} ends {a['after']} but {b['id']} needs {b['mustBe']}"
    seen: list[str] = []
    for s in sc:
        if s["mustBe"] == "DEAD" and s["after"] != "DEAD":
            assert s["gate"], f"{s['id']} powers up with no gate"
            assert set(cb.gate_codes(DUE, s["gate"])) <= set(seen), f"{s['id']} gate runs before its readings"
            assert re.search(r"supply OFF.*clip.*power ON", s["action"]), f"{s['id']} must clip with supply OFF, then power ON"
        if s["mustBe"] != "DEAD" and s["after"] == "DEAD":
            assert "GO DEAD" in s["action"], f"{s['id']} must say GO DEAD"
        seen += s["codes"]


def test_page_never_shows_a_bad_reading_green_or_skips_a_gate() -> None:
    text = HTML.read_text(encoding="utf-8")
    assert 'logged[e.code] = bad(e) ? "FAIL" : "PASS";' in text and "x < L.min || x > L.max" in text
    assert 'while (fi > 0 && (STEPS[fi].mustBe !== "DEAD" || !STEPS[fi - 1].codes.length)) fi--;' in text
