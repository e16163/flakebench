# Workflow autopilot: 2-minute demo

Live: https://e16163.github.io/flakebench/

Before you start, open Customize › "Forget everything it learned" so the demo starts clean.

**0:00. What it is.** The right-hand panel lists five saved workflows. Two are for work (a sales CRM, a hiring tracker) and three are personal (groceries, a dinner booking, a price watch). Each one is a task someone did once in the browser and saved. Since then, every one of those sites has changed a little: buttons were renamed and menus were moved.

**0:20. A site changed.** Press Run on "Move Dana Cole to onsite". The recorded button "Advance to Onsite" is gone. Autopilot finds it under the new "Move stage" menu, marks that step "AI fix", posts the note, and then checks that the page shows the result. Press "Keep fix". The workflow is now version 2, and the next run needs no AI.

**0:50. It remembers.** Open Memory in the sidebar. The fix is saved there in plain words, as "“Advance to Onsite” is now Move stage › Onsite". Every workflow on that site uses it from now on. Reload the page, and it's still there. Press Forget on any line to remove it.

**1:10. It doesn't trust old memory blindly.** If a remembered fix stops matching the page, or a run ends with the wrong result, autopilot forgets that fix and says so in Memory › Forgotten. It never replays a fix it can't confirm.

**1:25. It asks before anything you can't undo.** Run "Reorder my groceries". It finds "Reorder" (the old button said "Buy again"), picks the delivery window, and then stops on "Place order" until you say yes. Press Skip, and nothing is ordered.

**1:45. It gets better by itself.** Run "Update lead stages", then open Improve. Autopilot has read its own run and suggests a change to its rules: open leads it already knows by their saved address instead of paging through the list. Each suggestion says how it was tested on past runs. Apply one. If a run that used it gets stuck later, it turns itself off.

**2:00. End.** Every workflow also has History (each version, with one-click rollback), a schedule, and a switch for "Ask before it submits or posts".

## How it works

- **Replay first.** Saved steps run directly, with no model call.
- **Heal only the broken step.** A step that no longer fits the page gets one AI call with the goal and the surrounding steps. On the public demo the AI call is scripted, so it needs no API key.
- **Memory.** Every fix is stored by site and label, along with which workflow learned it and which ones used it. A fix is dropped when the label it relied on is missing, when it leads somewhere that doesn't finish, or when the result check fails.
- **Self-review.** Autopilot reads its past runs, proposes a rule change, tests it against the saved workflows, and applies it as a versioned rule that turns itself off if it fails.
- **Tests.** `tests/test_pages_memory.py` drives the published page in a real browser. It checks reuse across workflows, reloads, forgetting, stale and half-matching fixes, fixes that give a wrong result, newer facts replacing older ones, wrong saved addresses, and that every workflow finishes.
