"""Command line.

python -m shm report     every site's diagnosis and both gate results
python -m shm sweep      inject every fault at every site and check each is caught as the right cause
python -m shm pdf PATH   write the executive summary PDF
"""

from __future__ import annotations

import argparse
from collections import defaultdict

from . import config as C
from .brief import build_brief
from .notes import check_note, template_note
from .pdf import build_pdf
from .pipeline import analyze, build_fleet, inject
from .renewal_pack import build_renewal_pack

EXPECTED = {"sensor": "sensor", "product": "safety", "pump": "plant", "heater": "heating"}


def report() -> int:
    a = analyze(build_fleet())
    print("Business case per week:", a["case"])
    for name, g in a["gates"].items():
        print(f"\n{name}: {g['fleet']['release']} (fleet early-call bound {g['fleet']['upper']:.2%})")
        print(
            g["sites"][["site", "decided", "abstained", "early_cand", "early_raw", "early_rate_hi", "diff_week", "verdict"]]
            .round(3)
            .to_string(index=False)
        )
    for s, t in a["triage"].items():
        note = template_note(t["cause"], t["facts"])
        print(f"\n[{s}] {t['status']} | {t['cause_label']} | stake ${t['stake_week']:,.0f}/wk | delivered {t['delivered_28']:.0%}")
        print("  ", t["headline"])
        for e in t["evidence"]:
            print(f"   {'-' if e['kind'] == 'finding' else 'ok'} {e['text']}")
        print("   NEXT:", t["action"])
        print("   note passes checks:", check_note(note, t["facts"], note)["ok"])
    return 0


def sweep(starts: range = range(C.FAULT_DAYS[0], C.FAULT_DAYS[1] + 1, 5)) -> int:
    base = build_fleet()
    normal = {s: t["cause"] for s, t in analyze(base)["triage"].items()}
    lags, misses = defaultdict(list), []
    for site in C.SITES:
        for fault, cause in EXPECTED.items():
            for start in starts:
                tri = analyze(inject(base, site, fault, start))["triage"]
                t = tri[site]
                if t["cause"] != cause or any(tri[s]["cause"] != normal[s] for s in C.SITES if s != site):
                    misses.append((site, fault, start, t["cause"]))
                else:
                    lags[fault].append(t["first"][cause] - start)
    runs = len(C.SITES) * len(EXPECTED) * len(starts)
    print(f"{runs - len(misses)} of {runs} runs caught as the right cause, with no false alarms elsewhere")
    for fault, v in lags.items():
        print(f"  {C.FAULTS[fault]:<36} caught after {min(v)} to {max(v)} days")
    for m in misses:
        print("  MISS:", m)
    return 1 if misses else 0


def pdf(path: str) -> int:
    a = analyze(build_fleet())
    with open(path, "wb") as fh:
        fh.write(build_pdf(build_brief(a), a["week"]))
    print("wrote", path)
    return 0


def pack(site: str, path: str) -> int:
    fleet = build_fleet()
    with open(path, "wb") as fh:
        fh.write(build_renewal_pack(analyze(fleet), fleet, site))
    print("wrote", path)
    return 0


def intake(folder: str, save: bool) -> int:
    import json
    from pathlib import Path

    from .intake import intake_report

    r = intake_report(folder)
    if save:
        (Path(folder) / "intake_report.json").write_text(json.dumps(r, indent=1), encoding="utf-8")
    print(
        f"Read {sum(x['rows'] for x in r['sources']):,} rows from {sum(x['files'] for x in r['sources'])} files, {r['window'][0][:10]} to {r['window'][1][:10]}"
    )
    for f in r["findings"]:
        print(f"  [{f['severity']}] Site {f['site']}, {f['check']}: {f['evidence']}")
    if r["score"]:
        sc = r["score"]
        print(f"Answer key: {sc['found']} of {sc['injected']} planted data issues found, {sc['false_alarms']} false alarms")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m shm", description="Site Health Monitor, from the command line.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("report", help="every site's diagnosis and both gate results")
    sub.add_parser("sweep", help="inject every fault at every site and check each is caught")
    p = sub.add_parser("pdf", help="write the executive summary PDF")
    p.add_argument("path", nargs="?", default="exec-summary.pdf")
    k = sub.add_parser("pack", help="write a site's renewal pack")
    k.add_argument("site", choices=list(C.SITES))
    k.add_argument("path", nargs="?", default="renewal-pack.pdf")
    i = sub.add_parser("intake", help="read a pilot site's raw exports and report every data problem")
    i.add_argument("folder", nargs="?", default="data/pilot-sample")
    i.add_argument("--save", action="store_true", help="also write intake_report.json into the folder")
    args = parser.parse_args(argv)
    if args.cmd == "intake":
        return intake(args.folder, args.save)
    if args.cmd == "pack":
        return pack(args.site, args.path)
    return {"report": report, "sweep": sweep}.get(args.cmd, lambda: pdf(args.path))()
