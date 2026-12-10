"""Bake the browser demo's data with Billkul's real decision code (no model call, no key needed at run time).

For five demo bills, every combination of billed rate, billed quantity and freight is decided by billkul.decide.decide()
exactly as the repository has it, with the item matches the models made on the original papers. Open questions are
followed to every answer. Each settled state is compared with a fair price worked out here, separately and simply.

Run from the billkul folder:  uv run python ../billkul-demo/build/bake.py
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path.cwd()
if not (REPO / "billkul" / "decide.py").exists():
    sys.exit("run this from the billkul folder")
sys.path.insert(0, str(REPO))
sys.stdout.reconfigure(encoding="utf-8")

from billkul import match as match_mod, reply, sie  # noqa: E402
from billkul.decide import decide  # noqa: E402

FFMPEG = os.environ.get("FFMPEG") or shutil.which("ffmpeg") or "ffmpeg"
SITE = Path(__file__).resolve().parent.parent / "docs"


def no_live_calls(*a, **k):
    raise RuntimeError("a live model call was attempted while baking")


sie.client = no_live_calls  # cached answers only; anything else stops the build

FREIGHT = [0, 250, 500, 1000]
CASES = {
    "case01": {"supplier": "SUP-GUPTA", "rates": range(400, 501, 5), "qtys": range(36, 47), "agreed": 420.0, "received": 38, "gst": 0.12,
               "freight": "supplier", "answer_rate": True},
    "case02": {"supplier": "SUP-GUPTA", "rates": range(400, 481, 5), "qtys": range(22, 32), "agreed": 430.0, "received": 25, "gst": 0.18,
               "freight": "ask"},
    "case03h": {"supplier": "SUP-GUPTA", "rates": range(245, 286), "qtys": range(8, 16), "agreed": None, "received": 10, "gst": 0.0,
                "freight": "ask"},
    "case04": {"supplier": "SUP-MEHTA", "rates": range(2140, 2261, 5), "qtys": range(8, 16), "agreed": 2180.0, "received": 10, "gst": 0.05,
               "freight": "supplier"},
    "case05": {"supplier": "SUP-AGRAWAL", "rates": range(1150, 1251, 5), "qtys": range(10, 18), "agreed": 1180.0, "received": 12, "gst": 0.18,
               "freight": "ask"},
}
TOLERANCE = match_mod.rules()["tolerances"]["rate_rupees"]


def recorder(store: dict):
    """The real matcher, remembering every answer; later calls for the same words reuse it."""
    def m(text: str, alt: str | None = None) -> dict:
        key = (text, alt)
        if key not in store:
            store[key] = match_mod.match(text, alt)
        return copy.deepcopy(store[key])
    return m


def edit_bill(ext: dict, rate: float, qty: float, freight: float) -> dict:
    """The supplier's bill with a new rate, quantity and freight on its first line; taxes and totals still add up."""
    e = copy.deepcopy(ext)
    inv = e["invoice"]
    ln = inv["lines"][0]
    ln["rate"], ln["qty"], ln["amount"] = float(rate), float(qty), round(rate * qty, 2)
    taxable = round(sum(x["amount"] for x in inv["lines"]), 2)
    tax = round(sum(x["amount"] * x["gst_rate"] / 100 for x in inv["lines"]), 2)
    inv.update(taxable=taxable, tax=tax, freight=float(freight), total=round(taxable + tax + freight, 2), arithmetic_ok=True)
    return e


def fair(case: str, rate: float, qty: float, freight: float, answers: dict) -> float:
    """What the deal and the delivery allow, worked out apart from Billkul's code."""
    c = CASES[case]
    agreed = c["agreed"]
    for k, v in answers.items():
        if k.startswith(("rate:", "voice_rate:", "deal_rate:")):
            agreed = float(v)
    extra = 0.0
    if case == "case05":
        extra = 0.0 if answers.get("new_item:KWALITY BESAN 500G") == "reject" else 20 * 62.0
    allowed_freight = freight if (c["freight"] == "ask" and answers.get("freight") == "accept") else 0.0
    return round(min(rate, agreed) * min(qty, c["received"]) * (1 + c["gst"]) + extra + allowed_freight, 2)


class Strings:
    def __init__(self):
        self.idx, self.items = {}, []

    def __call__(self, s: str | None) -> int:
        if s is None:
            return -1
        if s not in self.idx:
            self.idx[s] = len(self.items)
            self.items.append(s)
        return self.idx[s]


def compact(d: dict, S: Strings) -> dict:
    pv = d["payment_voucher"]
    node = {"s": d["status"], "p": pv["amount"], "w": pv["withheld"],
            "c": [[S(c["check"]), int(c["ok"]), S(c["detail"]), c["amount"]] for c in d["checks"]]}
    dn = d.get("debit_note")
    if dn:
        node["dn"] = {"t": dn["total"], "l": [{k: ln.get(k) for k in ("item", "reason", "claim_taxable", "gst_rate", "claim_total")} for ln in dn["lines"]]}
        node["en"] = S(reply.draft_english(d))
    if d.get("notes"):
        node["n"] = [S(x) for x in d["notes"]]
    return node


def solve(case: str, ext: dict, mt, S: Strings, stats: dict, point: tuple, answers: dict | None = None, depth: int = 0) -> dict:
    answers = answers or {}
    d = decide(ext, CASES[case]["supplier"], dict(answers), matcher=mt, case_id=case)
    node = compact(d, S)
    if d["questions"]:
        q = d["questions"][0]
        options, typed = list(q["options"]), False
        if not options and q["id"].startswith("voice_rate:"):
            # the owner types the agreed rate here: follow the rate in the voice note and the rate on the bill
            heard = ext["agreement"]["lines"][0]["rate"]
            options, typed = list(dict.fromkeys([f"{heard:g}", f"{point[0]:g}"])), True
        assert options and depth < 5, (case, point, q)  # every question must be followed to a settled answer
        node["q"] = {"id": S(q["id"]), "t": S(q["text"]), "o": options, "who": q["audience"], "typed": int(typed)}
        node["a"] = {o: solve(case, ext, mt, S, stats, point, {**answers, q["id"]: o}, depth + 1) for o in options}
        return node
    # settled: compare with the separately worked-out fair price
    f = fair(case, *point, answers)
    slack = TOLERANCE * min(point[1], CASES[case]["received"]) * (1 + CASES[case]["gst"]) + 0.02
    stats["settled"] += 1
    node["f"] = f
    if d["payment_voucher"]["amount"] + d["payment_voucher"]["withheld"] > f + slack:
        stats["overcharging"] += 1
    if d["payment_voucher"]["amount"] > f + slack:
        stats["overpaid"].append((case, point, answers, d["payment_voucher"]["amount"], f))
    elif d["payment_voucher"]["amount"] < f - 0.02:
        stats["overheld"].append((case, point, answers, d["payment_voucher"]["amount"], f))
    return node


def main() -> None:
    data = SITE / "data"
    media = SITE / "media"
    for p in (data, media):
        shutil.rmtree(p, ignore_errors=True)
        p.mkdir(parents=True)
    stats = {"states": 0, "settled": 0, "overcharging": 0, "overpaid": [], "overheld": []}
    index = []
    for case, cfg in CASES.items():
        src = REPO / "cases" / case
        saved = json.loads((src / "out" / "result.json").read_text(encoding="utf-8"))
        ext = saved["extracted"]
        S, store = Strings(), {}
        mt = recorder(store)
        # the untouched bill must give the saved decision
        base = decide(copy.deepcopy(ext), cfg["supplier"], saved.get("answers") or {}, matcher=mt, case_id=case)
        for k in ("status",):
            assert base[k] == saved["decision"][k], (case, k, base[k], saved["decision"][k])
        assert base["payment_voucher"] == saved["decision"]["payment_voucher"], case
        inv = ext["invoice"]
        same = edit_bill(ext, inv["lines"][0]["rate"], inv["lines"][0]["qty"], inv["freight"])["invoice"]
        assert (same["taxable"], same["tax"], same["total"]) == (inv["taxable"], inv["tax"], inv["total"]), case

        states = {}
        for r in cfg["rates"]:
            for q in cfg["qtys"]:
                for fr in FREIGHT:
                    states[f"{r}|{q}|{fr}"] = solve(case, edit_bill(ext, r, q, fr), mt, S, stats, (r, q, fr))
        stats["states"] += len(states)
        out = {"strings": S.items, "states": states}
        (data / f"{case}.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

        agr = ext["agreement"]
        reads = saved["reads"]
        audio = None
        if (src / "agreement.wav").exists():
            audio = f"media/{case}.mp3"  # smaller than the WAV for phones; the recording itself is unchanged
            subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", str(src / "agreement.wav"), "-ac", "1", "-b:a", "64k", str(SITE / audio)], check=True)
        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", str(src / "challan.jpg"), "-vf", "scale='min(1200,iw)':-2", "-q:v", "3",
                        str(media / f"{case}_challan.jpg")], check=True)
        trace = (saved.get("trace") or {}).get("calls") or []
        index.append({
            "id": case, "supplier": base["supplier"]["name"], "invoice_no": inv["invoice_no"], "date": inv["date"],
            "gstin": inv["supplier_gstin"], "credit_days": inv["credit_days"],
            "audio": audio, "challan": f"media/{case}_challan.jpg",
            "heard": reads["agreement"].get("text"), "heard_roman": reads["agreement"].get("text_roman"),
            "deal": [{k: ln.get(k) for k in ("item_text", "item_text_roman", "qty", "unit", "rate", "rate_basis", "evidence")} for ln in agr["lines"]],
            "freight_by": agr["freight_by"],
            "received": [{k: ln.get(k) for k in ("item_text", "qty", "unit", "evidence")} for ln in ext["challan"]["lines"]],
            "bill": {"lines": inv["lines"], "freight": inv["freight"], "taxable": inv["taxable"], "tax": inv["tax"], "total": inv["total"]},
            "axes": {"rate": [min(cfg["rates"]), max(cfg["rates"]), cfg["rates"].step if hasattr(cfg["rates"], "step") else 1],
                     "qty": [min(cfg["qtys"]), max(cfg["qtys"])], "freight": FREIGHT},
            "match": [{"text": t, **{k: m.get(k) for k in ("verdict", "name", "confidence", "candidates")}} for (t, _), m in store.items()],
            "reply": {k: (saved.get("reply") or {}).get(k) for k in ("text_en", "text_hi", "back_translation", "guard_en", "guard_hi", "numbers_ok", "meaning_ok")},
            "trace": [{k: c.get(k) for k in ("step", "op", "model", "ms", "credits", "cached")} for c in trace],
        })
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    code = REPO / "billkul" / "decide.py"
    meta = {"commit": commit, "decide_sha256": hashlib.sha256(code.read_bytes()).hexdigest(), "decide_lines": len(code.read_text(encoding="utf-8").splitlines()),
            "states": stats["states"], "settled": stats["settled"], "overcharging": stats["overcharging"], "overpaid": len(stats["overpaid"]), "overheld": len(stats["overheld"]),
            "tolerance": TOLERANCE, "cases": index}
    (data / "index.json").write_text(json.dumps(meta, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"states {stats['states']}, settled outcomes {stats['settled']}, of them overcharging {stats['overcharging']}, overpaid {len(stats['overpaid'])}, over-held {len(stats['overheld'])}")
    for name in ("overpaid", "overheld"):
        for x in stats[name][:8]:
            print(" ", name, x)
    for p in sorted(data.iterdir()):
        print(f"  {p.name}: {p.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
