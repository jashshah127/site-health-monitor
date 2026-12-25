import json

from shm import config as C
from ui.scene import build_scene, scene_html


def test_scene_numbers_match_the_rest_of_the_app(fleet, analysis):
    p = build_scene(analysis, fleet, "B")
    json.dumps(p)  # the browser gets exactly this
    assert set(p["sites"]) == set(C.SITES)
    for s, x in p["sites"].items():
        t = analysis["triage"][s]
        assert x["stakeWeek"] == round(t["stake_week"]) and x["status"] == t["status"] and x["headline"] == t["headline"]
        assert [ph["phase"] for ph in x["cycle"]["phases"]] == list(C.PHASES)
        assert len(x["series"]["dates"]) == len(x["series"]["zero"]) > 0
    assert p["strip"]["stake"] == round(sum(t["stake_week"] for t in analysis["triage"].values()))


def test_site_b_cycle_is_the_one_the_site_page_opens_on(fleet, analysis):
    cyc = build_scene(analysis, fleet, "B")["sites"]["B"]["cycle"]
    wash = next(ph for ph in cyc["phases"] if ph["phase"] == "caustic_wash")
    assert cyc["date"] == "Dec 20" and cyc["today"] == "v1 rule"
    assert (round(wash["clean"], 1), wash["today"], wash["v21"]) == (15.3, 21.0, 16.5)


def test_page_html_is_complete(fleet, analysis):
    html = scene_html(build_scene(analysis, fleet, "C"))
    assert "__PAYLOAD__" not in html and "__FONT_TEXT__" not in html and "__FONT_NARROW__" not in html
    assert '"focus":"C"' in html and "</script" not in html.split('id="data"')[1].split("</script>")[0]
