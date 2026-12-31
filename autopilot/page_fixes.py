"""Record a real model's fixes for the public page (docs/index.html).

The page has no API key, so it replays answers. This is where they come from: every saved workflow runs
with no fixes known; when a step breaks, the model sees the step and today's page and picks the control
to use; the workflow then has to finish with the right result. Everything it was asked and answered is saved.

    GEMINI_API_KEY=... python -m autopilot.page_fixes        # writes docs/ai-fixes.json
"""
import datetime
import json
import os
import re

from playwright.sync_api import sync_playwright

from agents.openai_compat import OpenAICompatAgent

DOCS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs")
SYSTEM = ("You repair saved browser workflows. A saved step no longer fits the page because the site changed. "
          "Pick the one control on the page to use next so the step does what it did before. Reply with JSON only: "
          '{"label": "<exact label of a listed control, or null if none fits>", "done": <true if using it completes the saved step, '
          'false if another control has to be used after it>}')
SETUP = """() => { for (const k in MEANS) delete MEANS[k]; window.FOUND = {}; window.broken = null;
  heal = step => { const old = step.field || step.label, f = FOUND[old]; if (!f) { broken = step; return null; }
    return f.buttons ? { seq:[step.value], buttons:true, was:old, is:old, why:'' } : { seq:f.seq, was:old, is:f.seq.join(' > '), why:'' }; }; }"""
SEE = """() => ({ title:SITES[tab().site].title(tab().S), text:$('site').innerText,
  controls:nodes().map(n => ({ kind:n.dataset.kind, label:n.dataset.label, group:n.closest('.c-field')?.querySelector('label, .l')?.textContent,
    options:n.options ? [...n.options].map(o => o.value) : undefined })) })"""
PRESS = "label => { const n = nodes().find(n => n.dataset.label === label); SITES[tab().site].act(tab().S, n.dataset.act); renderPage(); }"


def ask(model, flow, step, page, used):
    prompt = json.dumps({"workflow": flow, "saved_step": step, "already_used": used, "page": page}, ensure_ascii=False)
    reply = model._post({"model": model.model, "temperature": 0, "messages": [
        {"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]})["choices"][0]["message"]["content"]
    return json.loads(re.search(r"\{.*\}", reply, re.S).group()), {"saved_step": step, "page": page, "already_used": used, "reply": reply}


def run(pg, i, found):
    pg.evaluate("() => localStorage.clear()")
    pg.reload()
    pg.evaluate(SETUP)
    pg.evaluate("f => Object.assign(FOUND, f)", found)
    pg.evaluate("i => { selectFlow(i); window.over = false; run().then(() => window.over = true); }", i)
    while not pg.evaluate("() => window.over"):
        if pg.locator("#approve").count():
            pg.click("#approve")
        pg.wait_for_timeout(100)
    return pg.evaluate("() => ({ ok:result.ok, head:result.head, broken })")


def main():
    model, fixes, log, results = OpenAICompatAgent("gemini"), {}, [], {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1440, "height": 900})
        pg.goto("file://" + os.path.abspath(os.path.join(DOCS, "index.html")))
        for i, flow in enumerate(pg.evaluate("() => flows.map(f => ({ name:f.name, does:f.desc }))")):
            found = {}  # what this workflow needed: each one starts from nothing, so none is helped by another
            while True:
                r = run(pg, i, found)
                step = r["broken"]
                if not step:
                    break
                old, seq = step.get("field") or step["label"], []
                assert old not in found, f"{flow['name']}: the fix for {old} did not work"
                while len(seq) < 4:
                    page = pg.evaluate(SEE)
                    a, entry = ask(model, flow, step, page, seq)
                    log.append({"workflow": flow["name"], **entry})
                    print(f"{flow['name']}: {old} -> {a}", flush=True)
                    if a["label"] is None and seq:  # nothing more to use: the step is finished, and the result check below judges it
                        break
                    pick = next(c for c in page["controls"] if c["label"] == a["label"])
                    seq.append(a["label"])
                    if a["done"] or pick["kind"] in ("input", "select", "value"):  # filling or reading one field is the whole step
                        break
                    pg.evaluate(PRESS, a["label"])
                found[old] = {"buttons": True} if step["type"] == "select" and pick["kind"] == "button" and seq == [step["value"]] else {"seq": seq}
            results[flow["name"]] = {"ok": r["ok"], "result": r["head"]}
            print(f"{flow['name']}: {'OK' if r['ok'] else 'FAILED'} - {r['head']}", flush=True)
            for k, v in found.items():
                assert fixes.setdefault(k, v) == v, f"two different answers for {k}"
        browser.close()
    json.dump({"model": model.model, "recorded": datetime.date.today().isoformat(), "fixes": fixes, "workflows": results, "calls": log},
              open(os.path.join(DOCS, "ai-fixes.json"), "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
