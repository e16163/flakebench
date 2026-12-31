"""Autopilot memory on the published page (docs/index.html): what it learns, reuses, keeps and forgets."""
import json
import os

import pytest
from playwright.sync_api import sync_playwright

PAGE = "file://" + os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "docs", "index.html"))
LEADS, DANA = 0, 1  # indexes in the page's flows list
AISHA = 6  # a second hiring workflow each test adds, so a fix learned for Dana can be reused for Aisha


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture
def pg(browser):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})  # fresh localStorage each test
    page = ctx.new_page()
    page.set_default_timeout(30000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(PAGE)
    yield page
    assert not errors, errors
    ctx.close()


def run(pg, i, approve=True):
    if i == AISHA:
        add_aisha(pg)
    pg.click(f"#nav [data-i='{i}']")
    pg.click("#run")
    while True:
        pg.wait_for_function("document.querySelector('#run') || document.querySelector('#approve')", timeout=90000)
        if pg.locator("#approve").count():
            pg.click("#approve" if approve else "#deny")
            continue
        break
    if pg.locator("#keep").count():
        pg.click("#keep")
    return pg.locator(".body ol.list li").evaluate_all("ls => ls.map(l => l.className)")


def add_aisha(pg):
    pg.evaluate("""() => { const d = flows[1], steps = [{ type:'click', kind:'link', label:'Aisha Khan', href:'/candidates/3' },
        { type:'click', kind:'button', label:'Advance to Onsite' }, { type:'fill', field:'Note', value:'Great pairing session. Onsite next.' },
        { type:'click', kind:'button', label:'Post note' }];
      if (!flows.some(f => f.name === 'Move Aisha Khan to onsite')) flows.push({ ...d, name:'Move Aisha Khan to onsite', ver:1,
        expect:'Aisha Khan: stage Onsite, comment “Great pairing session. Onsite next.”', steps, runs:[{ when:'Wed', text:'Recorded', how:'replay' }],
        versions:[{ v:1, when:'Wed', note:'Recorded', steps:clone(steps) }] });
      renderNav(); }""")


def mem(pg):
    return pg.evaluate("() => ({ renames: Object.keys(mem.renames), records: mem.records })")


def stage(pg, cand_id):
    return pg.evaluate(f"() => tabs.find(t => t.site === 'hirebase').S.cands.find(c => c.id === {cand_id}).stage")


def test_fix_learned_in_one_workflow_is_reused_by_another(pg):
    assert run(pg, DANA)[1:3] == ["ai", "ai"]
    assert {"hirebase|Advance to Onsite", "hirebase|Note"} <= set(mem(pg)["renames"])
    assert all(k.startswith("hirebase|") for k in mem(pg)["renames"] if k.endswith(("Onsite", "Note")))
    steps = run(pg, AISHA)
    assert steps[1:3] == ["mem", "mem"] and "ai" not in steps and steps[-1] == "ver"
    assert stage(pg, 3) == "Onsite"


def test_memory_survives_reload(pg):
    run(pg, DANA)
    pg.reload()
    assert "hirebase|Advance to Onsite" in mem(pg)["renames"]
    pg.click("[data-nav='custom']")
    assert "“Advance to Onsite” is now" in pg.inner_text("#site")
    assert run(pg, AISHA)[1:3] == ["mem", "mem"]


def test_forget_removes_a_fix(pg):
    run(pg, DANA)
    pg.click("[data-nav='custom']")
    pg.click("#site [data-act='forget:r:hirebase|Advance to Onsite']")
    assert "hirebase|Advance to Onsite" not in mem(pg)["renames"]
    steps = run(pg, AISHA)
    assert steps[1] == "ai" and steps[2] == "mem"


def test_stale_fix_is_dropped_not_replayed(pg):
    run(pg, DANA)
    # the site changes again: "Move stage" becomes "Change stage", which memory has never seen
    pg.evaluate("""() => { const r = SITES.hirebase.render;
        SITES.hirebase.render = function (S) { return r.call(this, S).replaceAll('Move stage', 'Change stage'); }; }""")
    steps = run(pg, AISHA)
    assert steps[1] == "fail"
    assert "hirebase|Advance to Onsite" not in mem(pg)["renames"]
    assert stage(pg, 3) == "Screen"  # nothing was changed on the record
    pg.click("[data-nav='custom']")
    assert "Forgotten" in pg.inner_text("#site")


def test_half_matching_fix_is_not_completed(pg):
    run(pg, DANA)
    # the menu still opens, but its item is now "On-site": memory must stop, not pick something else
    pg.evaluate("""() => { const r = SITES.hirebase.render;
        SITES.hirebase.render = function (S) { return r.call(this, S).replace(/data-label="Onsite"([^>]*)>Onsite/, 'data-label="On-site"$1>On-site'); }; }""")
    assert run(pg, AISHA)[1] == "fail"
    assert stage(pg, 3) == "Screen"
    assert "hirebase|Advance to Onsite" not in mem(pg)["renames"]


def test_fix_that_gives_a_wrong_result_is_forgotten(pg):
    run(pg, DANA)
    # same labels, different meaning: "Onsite" now moves the candidate to Offer
    pg.evaluate("""() => { const a = SITES.hirebase.act;
        SITES.hirebase.act = function (S, x) { return a.call(this, S, x === 'stage:Onsite' ? 'stage:Offer' : x); }; }""")
    steps = run(pg, AISHA)
    assert steps[-1] == "fail"  # the result check caught it
    assert "hirebase|Advance to Onsite" not in mem(pg)["renames"]


def test_newer_facts_replace_older_ones(pg):
    run(pg, LEADS)
    assert mem(pg)["records"]["pipeline|Ana Costa"]["fact"] == "stage Qualified"
    pg.click("[data-view='inputs']")
    pg.fill("[data-cell='0,1']", "Won")
    run(pg, LEADS)
    assert mem(pg)["records"]["pipeline|Ana Costa"]["fact"] == "stage Won"
    pg.click("[data-nav='custom']")
    text = pg.inner_text("#site")
    assert "Ana Costa · stage Won" in text and "Ana Costa · stage Qualified" not in text


def test_wrong_saved_address_is_forgotten(pg):
    run(pg, LEADS)
    pg.click("[data-nav='custom']")
    pg.click("#site [data-act='tab:improve']")
    pg.click("#site [data-act='apply:0']")  # open known leads by their address
    pg.evaluate("() => { mem.records['pipeline|Ana Costa'].act = 'open:9'; }")  # points at Mia Chen
    run(pg, LEADS)
    assert pg.locator("table.inp td.st").all_inner_texts() == ["✓", "✓", "✓"]
    assert mem(pg)["records"]["pipeline|Ana Costa"]["act"] == "open:7"  # forgot the wrong one, relearned the right one
    assert pg.evaluate("() => harness.log.some(l => l.text.startsWith('Forgot the address of Ana Costa'))")
    assert pg.evaluate("() => tabs.find(t => t.site === 'pipeline').S.db.find(l => l.id === 9).stage") == "Contacted"  # Mia untouched


def test_forget_everything(pg):
    run(pg, DANA)
    pg.click("[data-nav='settings']")
    pg.click("[data-reset]")
    pg.wait_for_load_state()
    assert mem(pg)["renames"] == []


@pytest.mark.parametrize("i", [2, 3, 4, 5])
def test_everyday_workflows_finish(pg, i):
    assert run(pg, i)[-1] == "ver"


# ---- what it keeps, and what it leaves out
GROCERY, DINNER, BRUNCH, PRICE = 2, 3, 4, 5


def test_remembers_exactly_what_it_needs(pg):
    for i in [LEADS, DANA, GROCERY, DINNER, BRUNCH, PRICE]:
        run(pg, i)
    m = mem(pg)
    # fixes that took AI to work out, and nothing matched for free by name
    assert sorted(m["renames"]) == sorted(["hirebase|Advance to Onsite", "hirebase|Note", "freshcart|Buy again",
                                           "tablefor|Guests", "tablefor|Book table", "parcel|Electronics"])
    # addresses of records it had to page through to find, plus the value it watches; no one-off results or menu links
    recs = m["records"]
    assert sorted(recs) == sorted(["pipeline|Ana Costa", "pipeline|Felix Wagner", "pipeline|Sara Ali", "parcel|Headphones"])
    assert recs["pipeline|Ana Costa"]["href"] == "/leads/7" and recs["pipeline|Ana Costa"]["fact"] == "stage Qualified"
    assert recs["parcel|Headphones"]["fact"] == "$179" and "href" not in recs["parcel|Headphones"]
    # the same, exactly, after a reload
    pg.reload()
    assert sorted(mem(pg)["renames"]) == sorted(m["renames"]) and sorted(mem(pg)["records"]) == sorted(recs)


def test_name_matches_and_first_page_records_are_not_stored(pg):
    run(pg, DANA)  # "Post note" became "Post" (matched by name); Dana is on the first page
    m = mem(pg)
    assert "hirebase|Post note" not in m["renames"]
    assert not [k for k in m["records"] if k.startswith("hirebase|")]
    assert run(pg, AISHA)[3] == "free"  # still matched for free, no memory needed


def test_dropdown_that_became_buttons_is_reused_with_the_new_value(pg):
    run(pg, DINNER)  # learns: Guests is now buttons, "Book table" is now "Reserve"
    steps = run(pg, BRUNCH)
    assert steps[1] == "mem" and steps[4] == "mem" and "ai" not in steps and steps[-1] == "ver"
    assert pg.evaluate("() => tabs.find(t => t.site === 'tablefor').S.booked.at(-1)") == ["Zazie", "Sun 11:00 AM", "4"]
    assert pg.evaluate("() => mem.renames['tablefor|Guests'].usedBy") == ["Book Sunday brunch for four"]


def test_stale_buttons_fix_is_forgotten(pg):
    run(pg, DINNER)
    # the party size buttons change again, to "2 guests" etc.: the remembered fix no longer fits
    pg.evaluate("""() => { const r = SITES.tablefor.render;
        SITES.tablefor.render = function (S) { return r.call(this, S).replace(/data-label="(\\d)"([^>]*)>\\d</g, 'data-label="$1 guests"$2>$1 guests<'); }; }""")
    steps = run(pg, BRUNCH)
    assert steps[1] == "fail"
    assert "tablefor|Guests" not in mem(pg)["renames"]
    assert pg.evaluate("() => tabs.find(t => t.site === 'tablefor').S.booked.length") == 0  # nothing was booked


def test_newer_fix_replaces_a_forgotten_one(pg):
    run(pg, DINNER)
    assert mem(pg)["renames"] and pg.evaluate("() => mem.renames['tablefor|Book table'].seq") == ["Reserve"]
    # the site renames the button again, and AI works out the new name
    pg.evaluate("""() => { MEANS['Book table'] = ['Confirm booking']; const r = SITES.tablefor.render;
        SITES.tablefor.render = function (S) { return r.call(this, S).replaceAll('Reserve', 'Confirm booking'); }; }""")
    steps = run(pg, BRUNCH)
    assert steps[4] == "ai" and steps[-1] == "ver"
    assert pg.evaluate("() => mem.renames['tablefor|Book table'].seq") == ["Confirm booking"]
    assert pg.evaluate("() => harness.log.some(l => l.text.startsWith('Forgot that “Book table” is Reserve'))")


def test_failed_run_teaches_nothing(pg):
    # a run whose result check fails must not leave new fixes behind
    pg.evaluate("""() => { const a = SITES.tablefor.act;
        SITES.tablefor.act = function (S, x) { return a.call(this, S, x.startsWith('size:') ? 'size:3' : x); }; }""")
    assert run(pg, DINNER)[-1] == "fail"
    assert [k for k in mem(pg)["renames"] if k.startswith("tablefor|")] == []


def test_fixes_on_the_page_are_the_recorded_model_answers(pg):
    with open(os.path.join(os.path.dirname(PAGE[len("file://"):]), "ai-fixes.json")) as f:
        rec = json.load(f)
    assert all(w["ok"] for w in rec["workflows"].values())
    assert pg.evaluate("() => MEANS") == {k: v["seq"] for k, v in rec["fixes"].items() if "seq" in v}
    assert [k for k, v in rec["fixes"].items() if v.get("buttons")] == ["Guests"]


def test_skipping_a_step_is_not_reported_as_stuck(pg):
    pg.evaluate("() => { selectFlow(flows.findIndex(f => f.name === 'Reorder my groceries')); window.over = false; run().then(() => window.over = true); }")
    pg.click("#deny", timeout=20000)
    pg.wait_for_function("() => window.over")
    pg.evaluate("() => openInternal('workflows')")
    assert "Needs attention" not in pg.inner_text("#site")
    pg.evaluate("() => openInternal('improve')")
    assert "0 stuck" in pg.inner_text("#site")
