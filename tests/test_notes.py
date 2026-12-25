from shm.notes import check_note, check_numbers, template_note
from shm.pipeline import analyze, inject


def test_every_template_passes_all_three_checks(fleet, analysis):
    scenarios = [analysis] + [analyze(inject(fleet, "A", f, 150)) for f in ("product", "heater")]
    for a in scenarios:
        for t in a["triage"].values():
            note = template_note(t["cause"], t["facts"])
            assert check_note(note, t["facts"], note)["ok"], t["cause"]


def test_checks_reject_invented_dropped_and_absolute_claims(analysis):
    t = analysis["triage"]["B"]
    ref = template_note(t["cause"], t["facts"])
    assert check_numbers("Savings fell 23% last week.", t["facts"])[1] == ["23"]
    assert check_note(ref.replace("0.53", "0.6"), t["facts"], ref)["unknown"] == ["0.6"]
    assert "0.53" in check_note(ref.replace("0.53", "a bit"), t["facts"], ref)["missing"]
    res = check_note(ref + " Cleaning is guaranteed safe.", t["facts"], ref)
    assert res["absolutes"] == ["guaranteed"] and not res["ok"]
