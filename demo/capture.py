"""Capture demo frames from the LOCAL running app (API :8000, frontend :5173), one per storyboard step.
Writes demo/work/frames/*.png and demo/work/manifest.json (narration text per frame).
Run:  python -X utf8 demo/capture.py   (API and frontend must be running; GIQ_DEMO_PASSWORD from .env)
"""
import asyncio, json, os, sys, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from cdp import Chrome  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CLEAN = bool(os.environ.get("CLEAN"))
WORK = ROOT / "demo" / "work"; FR = WORK / ("frames_clean" if CLEAN else "frames"); FR.mkdir(parents=True, exist_ok=True)
BASE = "http://localhost:5173"
PW = next(l.split("=", 1)[1].strip() for l in open(ROOT / ".env", encoding="utf-8") if l.startswith("GIQ_DEMO_PASSWORD"))
COL = {"Overview": "#171717", "Officer": "#0f766e", "Supervisor": "#3b6ea8", "Analyst": "#b7791f", "Administrator": "#b4452e"}
M = []  # manifest

OVERLAY = r"""
window.__ov = (role, color, title, boxes) => {
  document.querySelectorAll('#__cap,.__box').forEach(e => e.remove());
  const bar = document.createElement('div'); bar.id = '__cap';
  bar.style.cssText = 'position:fixed;left:0;right:0;bottom:0;height:84px;background:#0f0f10;color:#fff;display:flex;align-items:center;gap:20px;padding:0 40px;z-index:99999;font:500 26px Inter,Segoe UI,sans-serif;border-top:1px solid rgba(255,255,255,.12)';
  bar.innerHTML = '<span style="background:'+color+';color:#fff;border-radius:8px;padding:6px 16px;font-size:20px">'+role+'</span><span>'+title+'</span><span style="margin-left:auto;font-size:18px;color:#a1a1a6">GrievanceIQ · validation data, not hidden-test scores</span>';
  document.body.appendChild(bar);
  (boxes||[]).forEach((b, i) => {
    let el = null; try { el = eval(b); } catch (e) {}
    if (!el) return; const r = el.getBoundingClientRect(); if (r.width < 4) return;
    const d = document.createElement('div'); d.className = '__box';
    d.style.cssText = 'position:fixed;left:'+(r.left-6)+'px;top:'+(r.top-6)+'px;width:'+(r.width+12)+'px;height:'+(r.height+12)+'px;border:3px solid #e5484d;border-radius:12px;z-index:99998;pointer-events:none';
    d.innerHTML = '<span style="position:absolute;top:-14px;left:12px;background:#e5484d;color:#fff;font:600 16px Inter,sans-serif;border-radius:10px;padding:1px 9px">'+(i+1)+'</span>';
    document.body.appendChild(d);
  });
};
"""

CARD_CSS = """<style>*{box-sizing:border-box}body{margin:0;width:1920px;height:1080px;background:#fafafa;color:#171717;font-family:Inter,'Segoe UI',sans-serif;display:flex;flex-direction:column;justify-content:center;padding:0 140px}
h1{font-size:92px;font-weight:500;margin:0 0 24px;line-height:1.05}h2{font-size:64px;font-weight:500;margin:0 0 36px;line-height:1.1}p{font-size:34px;line-height:1.45;color:#525252;margin:0 0 16px;max-width:1500px}
.k{font-size:22px;color:#737373;margin-bottom:28px}.accent{color:#0f766e}.row{display:flex;gap:28px;margin-top:24px}.c{flex:1;background:#fff;border:1px solid rgba(23,23,23,.1);border-radius:18px;padding:30px}
.c b{display:block;font-size:34px;font-weight:500;margin-bottom:10px}.c span{font-size:26px;color:#525252;line-height:1.4}.pill{display:inline-block;color:#fff;border-radius:10px;padding:2px 14px;font-size:24px;margin-bottom:12px}
table{border-collapse:collapse;width:100%;font-size:27px}td,th{text-align:left;padding:16px 18px;border-bottom:1px solid rgba(23,23,23,.1);vertical-align:top}th{color:#737373;font-weight:500;font-size:22px}</style>"""


async def main():
    ch = Chrome(str(WORK / "profile")); await ch.start()
    n = [0]

    async def card(name, body, narr, short=True):
        n[0] += 1; p = FR / f"{n[0]:02d}_{name}.png"
        await ch.html(f"<html><head>{CARD_CSS}</head><body>{body}</body></html>", str(p))
        M.append(dict(png=str(p), role="Overview", title=name, narration=narr, short=short))

    async def frame(name, role, title, narr, boxes=(), short=False):
        n[0] += 1; p = FR / f"{n[0]:02d}_{name}.png"
        if not CLEAN:
            await ch.ev(OVERLAY); await ch.ev(f"window.__ov({json.dumps(role)},{json.dumps(COL[role])},{json.dumps(title)},{json.dumps(list(boxes))})")
        await asyncio.sleep(0.3); await ch.shot(str(p))
        M.append(dict(png=str(p), role=role, title=title, narration=narr, short=short))

    def token(user):
        req = urllib.request.Request("http://localhost:8000/api/auth/login", data=json.dumps({"username": user, "password": PW}).encode(), headers={"Content-Type": "application/json"})
        return json.load(urllib.request.urlopen(req))["token"]

    async def login_as(user, path="/"):
        await ch.goto(BASE + "/", 1.0)
        await ch.ev(f"sessionStorage.setItem('giq_token', {json.dumps(token(user))})")
        await ch.goto(BASE + path, 3.0)

    async def nav(path, wait=3.0):
        await ch.goto(BASE + path, wait)

    async def set_select(i, idx, scope="main"):
        await ch.ev("""(async()=>{const d=Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value');const s=[...document.querySelectorAll('%s select')].slice(%d)[%d];
          d.set.call(s,s.options[%d].value);s.dispatchEvent(new Event('change',{bubbles:true}));await new Promise(r=>setTimeout(r,600));})()""" % (scope, 1 if scope == "main" else 0, i, idx))

    async def click_text(txt, tag="button"):
        return await ch.ev("""(()=>{const e=[...document.querySelectorAll('%s')].find(x=>x.innerText.trim()===%s);if(e){e.click();return true}return false})()""" % (tag, json.dumps(txt)))

    CARD = "[...document.querySelectorAll('h3')].find(e=>e.innerText.includes(%s))?.closest('.card')"

    # ---------------- overview cards ----------------
    await card("title", """<div class="k">Odisha Energy Innovation Hackathon 2027 · Problem 6 · Team Xlerate</div><h1>Grievance<span class="accent">IQ</span></h1>
      <p>AI decision support for electricity complaint desks. It recommends. People decide.</p>""",
         "GrievanceIQ. An AI decision-support system for electricity complaint desks, built by Team Xlerate for Problem 6 of the Odisha Energy Innovation Hackathon 2027.")
    await card("problem", """<div class="k">The problem</div><h2>Complaints arrive fast and are sorted by hand</h2>
      <div class="row"><div class="c"><b>Urgent ones wait</b><span>A fallen live wire is queued like a billing query.</span></div>
      <div class="c"><b>Wrong office</b><span>Complaints are routed by hand, so some reach the wrong desk first.</span></div>
      <div class="c"><b>Late warning</b><span>Nobody knows early which complaints will miss the response-time deadline.</span></div>
      <div class="c"><b>One outage, hundreds of tickets</b><span>Repeats and local outages are hard to see.</span></div></div>""",
         "Every day a distribution company receives thousands of complaints through call centres, apps and the web. Most are sorted by hand. So urgent safety cases wait, some complaints reach the wrong office, nobody knows early which ones will miss their deadline, and one local outage turns into hundreds of tickets.")
    await card("how", """<div class="k">How it works</div><h2>Intake details in, recommendations out</h2>
      <div class="row"><div class="c"><b>In</b><span>Channel, time, circle, division, sub-division, section, rural or urban, consumer category. Masked data only. No complaint text.</span></div>
      <div class="c"><b>Predicted</b><span>Complaint type and sub-type · resolving office · resolution time with an 80% range · deadline-breach risk · safety flag · duplicates · suspected outage clusters</span></div>
      <div class="c"><b>Humans decide</b><span>Every output is a recommendation with plain reasons. Officers confirm or correct. Supervisors approve. Everything is audited.</span></div></div>""",
         "GrievanceIQ reads only the intake details: the channel, the time, the location and the consumer category. From these it recommends what each complaint is about, which office should resolve it, how long it will take, and whether it will miss its response-time deadline. It also flags safety cases, repeat complaints, and suspected local outages. Every output is a recommendation with plain reasons. People decide.")
    await card("roles", """<div class="k">Who uses it</div><h2>Four roles, one audit trail</h2><table>
      <tr><th>Role</th><th>What they do</th></tr>
      <tr><td><span class="pill" style="background:#0f766e">Officer</span></td><td>Requests predictions, logs complaints, accepts or corrects recommendations</td></tr>
      <tr><td><span class="pill" style="background:#3b6ea8">Supervisor</span></td><td>Approves or rejects corrections, watches safety and office workload</td></tr>
      <tr><td><span class="pill" style="background:#b7791f">Analyst</span></td><td>Read-only: dashboards, model quality, cost calculator</td></tr>
      <tr><td><span class="pill" style="background:#b4452e">Administrator</span></td><td>Everything above, plus the audit log</td></tr></table>""",
         "Four roles use the system. Officers work the complaints: they request predictions, log complaints, and accept or correct the recommendations. Supervisors review and approve those corrections, and watch safety and office workload. Analysts have read-only access to the dashboards, the model results and the cost calculator. Administrators see everything, plus the audit log. Every action is recorded, and nobody can approve their own correction.")

    # ---------------- login screen ----------------
    await ch.goto(BASE + "/", 1.5); await ch.ev("sessionStorage.clear()"); await ch.goto(BASE + "/", 2.0)
    await frame("login", "Overview", "Sign in: hashed passwords, revocable sessions, lockout after 5 failures",
                "Sign-in uses hashed passwords, sessions that can be revoked, and a lockout after five failed attempts. Let's walk through each role, starting with the officer.", short=True)

    # ---------------- OFFICER ----------------
    await login_as("officer", "/")
    await asyncio.sleep(1.5)
    await frame("o_command", "Officer", "Command centre: the day at a glance",
                "The Command centre replays the validation months on a simulated clock, because the outcomes are known there. It shows complaints open right now, how many carry a high risk of missing their deadline, how many are safety flagged, how many are overdue, the median resolution time, and the share of complaints the AI could handle at high confidence.",
                boxes=["document.querySelector('main .grid')"], short=True)
    await nav("/workspace", 2.5)
    await frame("o_form", "Officer", "Prediction workspace: enter only what is known at intake",
                "The Prediction workspace is the officer's main tool. Enter only what is known when the complaint arrives: the channel, the time, the circle, division, sub-division and section, rural or urban, and the tariff category.",
                boxes=[CARD % "'Complaint intake'" if False else "document.querySelector('main .card')"], short=True)
    for i, idx in [(0, 1), (1, 3), (2, 1), (3, 1), (4, 1), (5, 1), (6, 3)]:
        await set_select(i, idx)
    await ch.ev("[...document.querySelectorAll('button')].find(x=>x.innerText==='Predict').click()"); await asyncio.sleep(4.0)
    await ch.ev("window.scrollTo(0,0)")
    await frame("o_result", "Officer", "Recommendation: type, office, time, deadline, risk, priority",
                "Press Predict. The system recommends the complaint type with its confidence, the sub-type, the office that should resolve it, and the expected resolution time with an eighty percent range. It shows the official deadline, the probability of missing it, and a priority from P1 to P4. The confidence tier says whether the case can be handled quickly or needs a person to confirm.",
                boxes=["[...document.querySelectorAll('main .card')].find(e=>e.innerText.includes('Complaint type') && e.innerText.includes('Recommended office'))"], short=True)
    await ch.ev("(()=>{const e=[...document.querySelectorAll('h3')].find(x=>x.innerText.includes('Dynamic risk'));if(e)e.scrollIntoView({block:'start'})})()"); await asyncio.sleep(0.8)
    await frame("o_risk", "Officer", "Dynamic risk, duplicate check, outage check",
                "The risk curve shows how the chance of missing the deadline grows if the complaint stays open. The duplicate check links repeats from the same section within a few hours, without deleting anything. The outage check looks for a burst of similar complaints in one sub-division and calls it a suspected cluster, never a verified outage.",
                boxes=[CARD % "'Dynamic risk'", CARD % "'Duplicate check'", CARD % "'Outage cluster'"])
    await ch.ev("(()=>{const e=[...document.querySelectorAll('h3')].find(x=>x.innerText.includes('Explanation'));if(e)e.scrollIntoView({block:'start'})})()"); await asyncio.sleep(0.8)
    await frame("o_explain", "Officer", "Plain reasons and a human-approval panel",
                "Every prediction comes with plain-language reasons from the model's strongest factors, and an approval panel that says why an officer must confirm. The reasons are associations learned from history, not proven causes.",
                boxes=[CARD % "'Explanation'", CARD % "'Human approval'"], short=True)
    await ch.ev("window.scrollTo(0,0)")
    await ch.ev("[...document.querySelectorAll('button')].find(x=>x.innerText.includes('Predict & log')).click()"); await asyncio.sleep(2.5)
    await nav("/complaints", 2.5)
    await set_select(0, 2, "header")  # scope: live
    await asyncio.sleep(3.0)
    await frame("o_list", "Officer", "Complaint intelligence: search, filter, sort",
                "Predict and log saves the complaint to the live queue. It appears here in Complaint intelligence, a list you can search and filter by type, priority and confidence tier, and sort by risk.",
                boxes=["document.querySelector('main .card .grid')"])
    await ch.ev("(()=>{const r=[...document.querySelectorAll('tr.row')].pop();if(r)r.click()})()"); await asyncio.sleep(3.0)
    await ch.ev("(()=>{const e=[...document.querySelectorAll('h3')].find(x=>x.innerText.includes('Officer action'));if(e)e.scrollIntoView({block:'center'})})()"); await asyncio.sleep(0.5)
    # choose "correct type" and a type
    await ch.ev("""(async()=>{const d=Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value');const w=ms=>new Promise(r=>setTimeout(r,ms));
      const s=[...document.querySelectorAll('.fixed select')].find(x=>[...x.options].some(o=>o.value==='correct_type'));d.set.call(s,'correct_type');s.dispatchEvent(new Event('change',{bubbles:true}));await w(500);
      const t=[...document.querySelectorAll('.fixed select')].find(x=>[...x.options].some(o=>o.text.startsWith('choose type')));d.set.call(t,'Supply Issues');t.dispatchEvent(new Event('change',{bubbles:true}));await w(400);
      const i=document.querySelector('.fixed input[placeholder^="Note"]');if(i){const di=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value');di.set.call(i,'Caller described low voltage, not a supply cut');i.dispatchEvent(new Event('input',{bubbles:true}))}})()""")
    await asyncio.sleep(0.6)
    await ch.ev("[...document.querySelectorAll('.fixed button')].find(x=>x.innerText.includes('Submit for supervisor approval')).click()"); await asyncio.sleep(1.8)
    await ch.ev("(()=>{const d=document.querySelector('.fixed > div');if(d){d.style.paddingBottom='140px';d.scrollTop=d.scrollHeight}})()"); await asyncio.sleep(0.5)
    await frame("o_action", "Officer", "Open a complaint, then correct it: it goes to a supervisor",
                "Open any complaint for the full picture, including the reasons and the model's strongest factors. Then use Officer action to accept the recommendation or correct it. Here the officer corrects the type and adds a note. Nothing changes automatically. The correction is audited and waits for a supervisor's approval.",
                boxes=[CARD % "'Officer action'"], short=True)

    # ---------------- SUPERVISOR ----------------
    await login_as("supervisor", "/safety")
    await asyncio.sleep(1.0)
    await frame("s_safety", "Supervisor", "Safety and urgency: priority human review",
                "Supervisors watch the Safety and urgency centre. Complaints of the safety type, such as fire, accident or hospital electricity issues, are flagged for priority human review. On validation, the safety flag catches about eighty-two percent of emergency complaints while flagging about eight percent of all complaints for review. Low confidence never hides a flag.",
                boxes=["document.querySelector('main .grid')"], short=True)
    await nav("/offices", 3.0)
    await frame("s_offices", "Supervisor", "Office performance: workload, pending, overdue",
                "Office performance shows workload and delay by division or section: how many complaints are assigned, how many are pending and how many are overdue, so supervisors can rebalance staff before deadlines are missed.",
                boxes=["document.querySelector('main .card')"])
    await nav("/review", 2.5)
    await frame("s_review1", "Supervisor", "Review: the officer's correction waits for approval",
                "In Review and audit, the officer's correction waits for approval. It is stored next to what the AI originally recommended, so the supervisor can see exactly what changed and why.",
                boxes=[CARD % "'Officer feedback'"], short=True)
    await ch.ev("(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.innerText==='Approve');if(b)b.click()})()"); await asyncio.sleep(2.0)
    await set_select(0, 1)  # status filter -> Approved
    await asyncio.sleep(2.0)
    await frame("s_review2", "Supervisor", "Four-eyes approval: only approved corrections are used for retraining",
                "A supervisor approves or rejects. The four-eyes rule means nobody can approve their own entry. Only approved corrections are exported for retraining, so the system improves under human control.",
                boxes=[CARD % "'Officer feedback'"], short=True)

    # ---------------- ANALYST ----------------
    await login_as("analyst", "/complaints")
    await set_select(0, 2, "header"); await asyncio.sleep(3.0)
    await ch.ev("(()=>{const r=document.querySelector('tr.row');if(r)r.click()})()"); await asyncio.sleep(3.0)
    await ch.ev("(()=>{const d=document.querySelector('.fixed > div');if(d){d.style.paddingBottom='140px';d.scrollTop=d.scrollHeight}})()"); await asyncio.sleep(0.6)
    await frame("a_readonly", "Analyst", "Read-only: explanations, but no officer actions",
                "Analysts have read-only access. They can explore complaints and open the full explanation, but there is no action panel, and they cannot request or log predictions.",
                boxes=["[...document.querySelectorAll('.fixed .text-xs')].pop()"])
    await nav("/geo", 3.0)
    await frame("a_geo", "Analyst", "Geographic intelligence: coded areas, not map pins",
                "Geographic intelligence shows complaint volume, breach risk and safety flags by area. The data has no coordinates, so areas appear as coded tiles. Pick the level and the measure, and click a tile for its detail.",
                boxes=["document.querySelector('main .card')"])
    await nav("/models", 3.5)
    await frame("a_models", "Analyst", "Model lab: honest validation results",
                "The Model lab is deliberately honest. Every number is a validation result, not a hidden-test score. Type macro-F1 is zero point four seven, against zero point three for the simple baseline. Routing is ninety-eight point six percent accurate, because the office follows from the type. Deadline breaches are caught eighty-one percent of the time, with about half the flags false alarms. Safe automation covers about twenty-three percent of complaints at about ninety-five percent accuracy, just under the target.",
                boxes=["document.querySelector('main .grid')"], short=True)
    await ch.ev("(()=>{const e=[...document.querySelectorAll('h3')].find(x=>x.innerText.includes('Sub-type quality'));if(e)e.scrollIntoView({block:'start'})})()"); await asyncio.sleep(0.8)
    await frame("a_subtype", "Analyst", "Sub-type quality: where the model is weak",
                "It also shows sub-type quality class by class, so analysts can see where the model is weak. The three voltage sub-types are close to guesswork from intake details alone, so officers should confirm them.",
                boxes=[CARD % "'Sub-type quality'"])
    await nav("/impact", 3.0)
    await ch.ev("(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.innerText.includes('Calculate'));if(b)b.click()})()"); await asyncio.sleep(2.5)
    await frame("a_impact", "Analyst", "Impact: measured results kept apart from assumptions",
                "The Impact page keeps measured results apart from assumptions. The cost calculator turns your own inputs into annual savings, return on investment, payback, and cost per thousand complaints. None of those inputs is a measured result, and the page says so.",
                boxes=["document.querySelector('main .card')"], short=True)

    # ---------------- ADMIN ----------------
    await login_as("admin", "/review")
    await ch.ev("(()=>{const e=[...document.querySelectorAll('h3')].find(x=>x.innerText.includes('Audit log'));if(e)e.scrollIntoView({block:'start'})})()"); await asyncio.sleep(1.0)
    await frame("d_audit", "Administrator", "Audit log: every login, prediction, correction and review",
                "Administrators see everything the others see, plus the audit log: every login, failed login, prediction, correction and review, with the user, role, time and address. The system uses masked data only, never tries to identify consumers, and can run entirely on the utility's own servers.",
                boxes=[CARD % "'Audit log'"], short=True)

    await card("limits", """<div class="k">What we measured, and what we did not</div><h2>Results are validation, not hidden-test</h2>
      <div class="row"><div class="c"><b>0.47 vs 0.30</b><span>Type macro-F1 against the simple baseline</span></div><div class="c"><b>98.6%</b><span>Routing accuracy (office follows from type)</span></div>
      <div class="c"><b>82%</b><span>Emergency recall at about 8% review load</span></div><div class="c"><b>81%</b><span>Deadline breaches flagged in advance</span></div>
      <div class="c"><b>23%</b><span>Complaints automated at about 95% accuracy</span></div></div>
      <p style="margin-top:36px;font-size:28px">Limits: voltage sub-types are near guesswork from intake details. Hidden-test accuracy is unknown. Time and duplicate savings need a pilot.</p>""",
         "To be clear about what we measured: these are validation results, not hidden-test scores. Type macro-F1 is zero point four seven against zero point three for the baseline. Routing is ninety-eight point six percent. The safety flag catches eighty-two percent of emergency complaints at about eight percent review load. Eighty-one percent of deadline breaches are flagged in advance, and about twenty-three percent of complaints can be automated at about ninety-five percent accuracy. The voltage sub-types are close to guesswork, hidden-test accuracy is unknown, and time savings need a pilot.")
    await card("outro", """<div class="k">Team Xlerate · Problem 6</div><h1>Grievance<span class="accent">IQ</span></h1>
      <p>Faster routing. Safety cases seen first. Fewer surprises. Humans always in control.</p><p style="font-size:26px">Masked data only · runs on the utility's own servers · every action audited</p>""",
         "GrievanceIQ: faster routing, safety cases seen first, fewer surprises, and humans always in control. Thank you.")

    json.dump(M, open(WORK / ("manifest_clean.json" if CLEAN else "manifest.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print("frames:", len(M))
    ch.stop()


if __name__ == "__main__":
    asyncio.run(main())
