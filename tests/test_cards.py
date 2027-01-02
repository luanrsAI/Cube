import shutil
import subprocess
import unittest
from pathlib import Path


# Exercise the dashboard's actual refresh/render path with an already mounted layout.
RENDER = """
globalThis.localStorage = {lang: process.argv[1]}
globalThis.setInterval = () => {}
const cards = {}
const rows = {}
if (process.argv[2] === "demo") localStorage.demo = "1"
globalThis.document = {
  documentElement: {}, body: {dataset: {page: process.argv[2] === 'widget' ? 'widget' : 'index'}, classList: {toggle() {}}},
  querySelector: key => key === '#rows' ? rows : ['#cards','#widget'].includes(key) ? cards : {children: [{}]},
  querySelectorAll: () => []
}
Date.now = () => Date.UTC(2026, 0, 1)
const after = hours => new Date(Date.now() + hours * 3600000).toISOString()
const cores = {}
for (const [i, role] of ['hub','executor','advisor','scout'].entries()) {
  cores[role] = {
    '5h_pct': 100, weekly_pct: 5, status: 'tight', weekly_reset_at: after(48+i),
    '5h_reset_at': role === 'advisor' ? null : after(1),
    active_sessions: role === 'advisor' ? null : 2, bridge: {}, cache: {}, weekly_calls: 3
  }
}
if (process.argv[2] === 'one') cores.hub.active_sessions = 1
if (process.argv[2] === 'missing') delete cores.hub.weekly_reset_at
Object.assign(cores.scout,{'5h_pct':null,weekly_limit:100,desktop_bot:{
  weekly_pct:64,weekly_reset_at:after(72),
  bridge:{status:'online',used_1h:3,hourly_limit:60,used_24h:18,daily_limit:400}
}})
if (process.argv[2] === 'ready') {
  cores.scout.window_state='ready'
  cores.scout.desktop_bot.weekly_window_state='ready'
  cores.executor.window_state='ready'
  cores.hub.weekly_window_state='ready'
  Object.assign(cores.advisor,{'5h_pct':null,window_state:'ready',weekly_window_state:'ready'})
}
Object.assign(cores.hub,{source:'live',updated_at:after(-.25)})
Object.assign(cores.executor,{source:'calibrated',updated_at:after(-.251)})
Object.assign(cores.advisor,{source:'estimated',updated_at:after(0)})
const title='Review "A&B" ' + 'x'.repeat(100)
const task={title:title.slice(0,90),brief:'# Single-Axis Task Brief\\n## 1. Request and scope\\n**Goal:** '+title,
            role:'executor',id:'1',status:'verified',at:after(0)}
globalThis.fetch = async () => ({ok: true, json: async () => ({
  cores, gate_types: [], gate_budget: {remaining: 3, used: 1}, links: [], decisions: [], tasks: [task]
})})
await import('./web/app.js')
await new Promise(resolve => setImmediate(resolve))
console.log(process.argv[2] === 'rows' ? rows.innerHTML : cards.innerHTML)
"""


@unittest.skipUnless(shutil.which("node"), "Dashboard rendering requires Node.js")
class QuotaCards(unittest.TestCase):
    def render(self, lang, mode="live"):
        html = subprocess.check_output(
            ["node", "--input-type=module", "-e", RENDER, lang, mode],
            cwd=Path(__file__).resolve().parents[1], encoding="utf-8", timeout=10,
        )
        if mode in ("widget", "rows"):
            return html
        cards = html.split("</section>")[:-1]
        self.assertEqual(len(cards), 4)
        return cards

    def test_weekly_reset_on_each_card(self):
        for lang, week, badge, gates in [("en", "Week", "Tight", "Gates"), ("zh", "周", "紧张", "关口余")]:
            cards = self.render(lang)
            for i, role in enumerate(("hub", "executor", "advisor", "scout")):
                with self.subTest(lang=lang, role=role):
                    card = cards[i]
                    self.assertIn(f'data-act="role-{role}"', card)
                    self.assertIn(f'data-act="cal-{role}"', card)
                    self.assertIn(f'data-act="ready-{role}"', card)
                    primary, rest = card.split('class="row weekly"')
                    weekly, footer = rest.split('class="meta"', 1)
                    if role == "scout":
                        self.assertIn(f'>{week}</span><b>5.0%</b>', primary)
                        self.assertIn("</svg>2d 3h</span>", primary)
                        self.assertIn('width:5%', primary)
                        self.assertNotIn("5h", card)
                        self.assertEqual(card.count('class="countdown"'), 2)
                        self.assertIn("Calls 3/100" if lang == "en" else "调用 3/100", weekly)
                        self.assertIn("Scout API", primary)
                        self.assertIn("Grok Bot <strong>64%", weekly)
                        self.assertRegex(weekly, r"</svg>\d+/\d+ \d\d:\d\d</span>")
                        for value in ("Bridge", "1h 3/60", "24h 18/400"):
                            self.assertIn(value, footer)
                        self.assertIn(f'<small class="end">{badge}</small>', weekly)
                        continue
                    self.assertIn(f'>{week} 5.0%<span class="countdown"><svg', weekly)
                    self.assertIn(f'</svg>2d {i}h</span><small class="end">{badge}</small>', weekly)
                    self.assertNotIn("countdown", footer)
                    self.assertNotIn("↻", footer)
                    self.assertNotIn(f"2d {i}h", footer)
                    self.assertNotIn("1h 0m", footer)
                    if role == "advisor":
                        self.assertNotIn("countdown", primary)
                        self.assertIn(f">{gates} 3/4</span>", footer)
                    else:
                        self.assertIn('>5h</span><b>100%</b><span class="countdown"><svg', primary)
                        self.assertIn("</svg>1h 0m</span>", primary)
                        self.assertIn("2 sessions" if lang == "en" else "2 \u4f1a\u8bdd", footer)

    def test_ready_suppresses_only_the_affected_window(self):
        for lang, ready in (("zh", "已重置 · 待激活"), ("en", "Reset · Ready")):
            hub, executor, advisor, scout = self.render(lang, "ready")
            self.assertEqual(advisor.count(ready), 1)
            self.assertNotIn("2d 2h", advisor)
            self.assertEqual(scout.count(ready), 2)
            self.assertNotIn('class="countdown"', scout)
            self.assertNotIn("ready-grok-bot", scout)
            self.assertIn(ready, hub)
            self.assertIn("1h 0m", hub)
            self.assertNotIn("2d 0h", hub)
            self.assertIn(ready, executor)
            self.assertIn("2d 1h", executor)
            self.assertNotIn("1h 0m", executor)

    def test_full_escaped_tooltip(self):
        title = 'Review &quot;A&amp;B&quot; ' + 'x' * 100
        self.assertIn(f'title="{title} · Verified"', self.render("en", "rows"))

    def test_freshness(self):
        hub, executor, advisor, scout = self.render("en")
        self.assertIn("Live · Cache age 15 min", hub)
        self.assertNotIn("data-warning", hub)
        self.assertIn("Calibrated · Cache age 15 min · Stale", executor)
        self.assertIn("Estimated", advisor)
        self.assertIn("Fallback · Cache age unknown", scout)
        for card in (executor, advisor, scout):
            self.assertIn("data-warning", card)

    def test_sessions(self):
        hub, executor, *_ = self.render("en", "one")
        self.assertIn(">1 session</span>", hub)
        self.assertIn(">2 sessions</span>", executor)

    def test_demo_and_widget(self):
        scout = self.render("en", "demo")[-1]
        self.assertIn(">Week</span><b>81%</b>", scout)
        self.assertIn("width:81%", scout)
        widget = self.render("en", "widget").split("Scout")[-1]
        self.assertIn(">Week</span> 5.0%", widget)
        for view in (widget, scout):
            self.assertNotIn("5h", view)
            self.assertNotIn("1h<", view)

    def test_missing_weekly_reset(self):
        hub = self.render("en", "missing")[0]
        self.assertIn('Week 5.0%<small class="end">Tight</small>', hub)
        self.assertEqual(hub.count('class="countdown"'), 1)
        self.assertIn(">2 sessions</span>", hub)
