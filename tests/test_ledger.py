from shm import config as C
from shm.monitor import ledger
from shm.pipeline import analyze, inject


def test_ledger_ties_out_to_the_headline(fleet, analysis):
    L = ledger(fleet.dec, C.COSTS, C.AS_OF_DAY - 27, C.AS_OF_DAY)
    last28 = analysis["day"][analysis["day"]["day"] > C.AS_OF_DAY - 28]
    assert round(last28["usd"].sum()) == 25379
    assert abs(L["total_usd"].sum() - last28["usd"].sum()) < 0.01
    assert (abs(L["direct_usd"] + L["capacity_usd"] - L["total_usd"]) < 1e-6).all()


def test_unsafe_calls_never_count_as_savings(fleet):
    faulted = inject(fleet, "A", "product", 150)
    day = analyze(faulted)["day"]
    a = day[(day["site"] == "A") & (day["day"] > C.AS_OF_DAY - 28)]
    L = ledger(faulted.dec, C.COSTS, C.AS_OF_DAY - 27, C.AS_OF_DAY).set_index("site")
    assert a["early"].sum() > 0
    assert abs(L.loc["A", "total_usd"] - a["usd"].sum()) < 0.01
