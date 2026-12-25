from shm import config as C
from shm.handover import handover
from shm.pipeline import analyze, inject


def test_questions_come_from_what_the_monitor_saw(fleet, analysis):
    b = handover(analysis, fleet, "B")["questions"]
    assert "Nov 29" in b[0] and "0.53" in b[0] and "Dec 22" in b[2]
    assert "Mango nectar" in handover(analysis, fleet, "C")["questions"][0]
    assert "12%" in handover(analysis, fleet, "D")["questions"][0]


def test_signal_status_matches_the_diagnosis(fleet, analysis):
    abnormal = {s: [x["signal"] for x in handover(analysis, fleet, s)["signals"] if x["abnormal"]] for s in C.SITES}
    assert abnormal == {"A": [], "B": ["Residue index"], "C": ["Spectral signature"], "D": ["CIP supply flow"]}
    heater = inject(fleet, "A", "heater", 150)
    assert [x["signal"] for x in handover(analyze(heater), heater, "A")["signals"] if x["abnormal"]] == ["Caustic temperature"]
    tags = [x["tag"] for s in C.SITES for x in handover(analysis, fleet, s)["signals"] if x["tag"] != "QA swab log"]
    assert len(tags) == len(set(tags))


def test_the_first_nectar_swab_caught_the_early_calls_and_fixes_bring_swabs_forward(fleet, analysis):
    nectar = next(v for v in handover(analysis, fleet, "C")["validation"] if v["product"] == "Mango nectar")
    assert [str(d) for d in nectar["failed"]] == ["2026-10-05"] and nectar["last_ok"]
    assert all(str(v["due"]) == "2026-12-23" for v in handover(analysis, fleet, "B")["validation"])
    assert all(v["why"] == "Every 4 weeks" for v in handover(analysis, fleet, "A")["validation"])
