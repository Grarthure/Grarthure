#!/usr/bin/env python3
"""Generates themed SVG cards (stats, languages, contribution heatmap, weekly activity,
project cards) from GitHub data and refreshes the project block in README.md.

Live:     GH_TOKEN=... python3 scripts/generate_cards.py --login YOUR_LOGIN
Preview:  python3 scripts/generate_cards.py --sample

DevCard (daily.dev reading stats, recoloured to the crimson theme):
  DEVCARD_ID=...  DAILYDEV_USERNAME=...   (or --devcard-file card.png to use a local PNG)

Projects card (time per project):
  WAKATIME_API_KEY=...  -> hours per project from WakaTime (WAKATIME_RANGE: last_7_days | last_30_days | last_6_months | last_year)
  no key                -> falls back to commits per public repository (last year)
  SHOW_PROJECTS=True    -> shows the card next to the weekly Activity card (off by default)
  SHOW_ACTIVITY=True    -> shows the weekly Activity card on its own (off by default)
"""
import argparse, base64, datetime as dt, html, json, math, os, random, re, struct, textwrap, time, urllib.request
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "generated"
CRIMSON, EMBER, WINE, INK, MUTED, CARD, EDGE = "#d3202c", "#ff5a3a", "#5a0a14", "#eadada", "#8a7476", "#0b0304", "#3a0a10"
SERIF = "Georgia, 'Times New Roman', serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
LANG_COLORS = ["#d3202c", "#ff5a3a", "#9d1220", "#ff8f5a", "#6e0c18", "#c9784f", "#4a0810", "#8a7476"]
HEAT = ["#1b0709", "#4a0810", "#8a0c18", "#d3202c", "#ff6a3d"]
esc = lambda s: html.escape(str(s), quote=True)
SHOW_PROJECTS = os.environ.get("SHOW_PROJECTS", "False").strip().lower() in ("true", "1", "yes", "on")   # off by default
DEVCARD_ID = os.environ.get("DEVCARD_ID", "").strip()          # daily.dev DevCard id (the part before .png in the card URL)
DAILY_USER = os.environ.get("DAILYDEV_USERNAME", "").strip()   # daily.dev username (link target)
SHOW_ACTIVITY = os.environ.get("SHOW_ACTIVITY", "False").strip().lower() in ("true", "1", "yes", "on")   # off by default
WAKA_RANGE = os.environ.get("WAKATIME_RANGE", "last_7_days")

# ---------------------------------------------------------------- data
GQL = """query($login:String!){user(login:$login){name followers{totalCount}
 repositories(ownerAffiliations:OWNER,privacy:PUBLIC,first:100,orderBy:{field:PUSHED_AT,direction:DESC}){totalCount nodes{name description stargazerCount forkCount pushedAt url isFork isArchived
  primaryLanguage{name color} languages(first:8,orderBy:{field:SIZE,direction:DESC}){edges{size node{name}}}}}
 pullRequests{totalCount} issues{totalCount}
 contributionsCollection{totalCommitContributions commitContributionsByRepository(maxRepositories:10){repository{name isPrivate} contributions{totalCount}} contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}}}}"""

def fetch(login, token):
    req = urllib.request.Request("https://api.github.com/graphql",
        data=json.dumps({"query": GQL, "variables": {"login": login}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json", "User-Agent": "profile-cards"})
    u = json.load(urllib.request.urlopen(req, timeout=40))["data"]["user"]
    repos = [r for r in u["repositories"]["nodes"]]
    langs = defaultdict(int)
    for r in repos:
        if r["isFork"]: continue
        for e in r["languages"]["edges"]: langs[e["node"]["name"]] += e["size"]
    cal = [(d["date"], d["contributionCount"]) for w in u["contributionsCollection"]["contributionCalendar"]["weeks"] for d in w["contributionDays"]]
    own = [r for r in repos if not r["isFork"]]
    res = dict(login=login, name=u["name"] or login, followers=u["followers"]["totalCount"],
        repo_count=u["repositories"]["totalCount"], stars=sum(r["stargazerCount"] for r in own),
        commits=u["contributionsCollection"]["totalCommitContributions"], prs=u["pullRequests"]["totalCount"], issues=u["issues"]["totalCount"],
        languages=dict(langs), calendar=cal, preview=False,
        repos=[dict(name=r["name"], description=r["description"] or "", stars=r["stargazerCount"], forks=r["forkCount"], pushed=r["pushedAt"][:10],
                    url=r["url"], lang=(r["primaryLanguage"] or {}).get("name", ""), fork=r["isFork"], archived=r["isArchived"]) for r in repos])
    res["time"] = None
    key = os.environ.get("WAKATIME_API_KEY", "").strip()
    if key:
        try: res["time"] = fetch_wakatime(key)
        except Exception as e: print("WakaTime unavailable, using GitHub commits instead:", e)
    if not res["time"]:
        res["time"] = github_time(u["contributionsCollection"]["commitContributionsByRepository"])
    return res

def fmt_secs(sec):
    h, m = int(sec // 3600), int(sec % 3600 // 60)
    return " ".join(x for x in (f"{h} hr{'s' if h != 1 else ''}" if h else "", f"{m} min{'s' if m != 1 else ''}" if m or not h else "") if x)

def parse_wakatime(js, limit=5):
    rows = [p for p in (js.get("data") or {}).get("projects") or [] if p.get("total_seconds", 0) > 0 and p.get("name")]
    items = [dict(name=p["name"], text=p.get("text") or fmt_secs(p["total_seconds"]), percent=float(p.get("percent") or 0), seconds=p["total_seconds"]) for p in rows[:limit]]
    return dict(source="WakaTime", span=WAKA_RANGE.replace("_", " "), items=items) if items else None

def fetch_wakatime(key):
    req = urllib.request.Request(f"https://wakatime.com/api/v1/users/current/stats/{WAKA_RANGE}",
        headers={"Authorization": "Basic " + base64.b64encode(key.encode()).decode(), "User-Agent": "profile-cards"})
    for _ in range(5):  # WakaTime answers 202 while it is still computing the stats
        with urllib.request.urlopen(req, timeout=40) as r: status, js = r.status, json.load(r)
        out = parse_wakatime(js) if status == 200 else None
        if out: return out
        time.sleep(6)
    return None

def github_time(cbr, limit=5):
    rows = sorted(((x["repository"]["name"], x["contributions"]["totalCount"]) for x in cbr if not x["repository"]["isPrivate"]), key=lambda t: -t[1])[:limit]
    tot = sum(c for _, c in rows) or 1
    items = [dict(name=n, text=f"{c} commit{'s' if c != 1 else ''}", percent=100 * c / tot, seconds=c) for n, c in rows if c]
    return dict(source="GitHub commits", span="last year", items=items) if items else None

def sample(login):
    """Preview data (rough numbers from the profile page) used until the first live run."""
    rnd = random.Random(4); today = dt.date.today(); cal = []
    for i in range(364, -1, -1):
        d = today - dt.timedelta(days=i); c = 0
        if i < 28 and rnd.random() < .6: c = rnd.choice([1, 2, 3, 4, 6, 9, 12])
        elif 28 <= i < 60 and rnd.random() < .12: c = rnd.choice([1, 2, 3])
        cal.append((d.isoformat(), c))
    return dict(login=login, name="Eshkhuvvatofff", followers=41, repo_count=6, stars=3, commits=82, prs=1, issues=1, preview=True,
        languages={"JavaScript": 580, "CSS": 220, "HTML": 150, "TypeScript": 50}, calendar=cal,
        time=dict(source="WakaTime", span="last 7 days", items=[dict(name="Persona", text="9 hrs 41 mins", percent=52.4, seconds=34860), dict(name="Airplane-patrol-game", text="3 hrs 12 mins", percent=17.3, seconds=11520), dict(name="portfolio", text="2 hrs 28 mins", percent=13.4, seconds=8880), dict(name="Grarthure", text="1 hr 5 mins", percent=5.9, seconds=3900), dict(name="IELTS-testy", text="38 mins", percent=3.4, seconds=2280)]),
        repos=[dict(name="Persona", description="Persona is a social platform where you can showcase your interests, favorite music, films, games, hobbies, and personality, and discover people with similar tastes.", stars=3, forks=0, pushed="2026-12-06", url=f"https://github.com/{login}/Persona", lang="JavaScript", fork=False, archived=False),
               dict(name="Airplane-patrol-game", description="A browser airplane patrol game built with JavaScript.", stars=0, forks=0, pushed="2026-12-05", url=f"https://github.com/{login}/Airplane-patrol-game", lang="JavaScript", fork=False, archived=False)])

# ---------------------------------------------------------------- svg helpers
def lily(cx, cy, s=1.0, op=1.0):
    st = ["M0 0C-6 -17 -18 -27 -34 -31", "M0 0C-2 -19 -4 -31 2 -41", "M0 0C6 -17 18 -27 34 -31", "M0 0C-12 -7 -28 -9 -42 -5", "M0 0C12 -7 28 -9 42 -5", "M0 0C-8 11 -22 17 -36 15", "M0 0C8 11 22 17 36 15"]
    dots = [(-34, -31), (2, -41), (34, -31), (-42, -5), (42, -5), (-36, 15), (36, 15)]
    p = "".join(f'<path d="{d}"/>' for d in st); c = "".join(f'<circle cx="{x}" cy="{y}" r="3"/>' for x, y in dots)
    return (f'<g transform="translate({cx} {cy}) scale({s})" opacity="{op}"><g fill="none" stroke="{CRIMSON}" stroke-width="2.4" stroke-linecap="round">{p}</g>'
            f'<g fill="{EMBER}">{c}</g><circle r="6" fill="#2a0609" stroke="{CRIMSON}" stroke-width="2.4"/></g>')

def frame(w, h, title, right=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{esc(title)}">'
        f'<defs><linearGradient id="top" x1="0" x2="1"><stop offset="0" stop-color="{CRIMSON}" stop-opacity="0"/><stop offset=".5" stop-color="{CRIMSON}"/><stop offset="1" stop-color="{CRIMSON}" stop-opacity="0"/></linearGradient>'
        f'<linearGradient id="num" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ff7a52"/><stop offset="1" stop-color="{CRIMSON}"/></linearGradient>'
        f'<radialGradient id="glow" cx="85%" cy="100%" r="70%"><stop offset="0" stop-color="#6a0a14" stop-opacity=".35"/><stop offset="1" stop-color="#6a0a14" stop-opacity="0"/></radialGradient>'
        f'<filter id="gl" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="2.5" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>'
        f'<rect x=".5" y=".5" width="{w-1}" height="{h-1}" rx="14" fill="{CARD}" stroke="{EDGE}"/><rect x=".5" y=".5" width="{w-1}" height="{h-1}" rx="14" fill="url(#glow)"/>'
        f'<rect x="30" y="1" width="{w-60}" height="2" fill="url(#top)"/>'
        f'{lily(w-52, h-34, 1.1, .07)}'
        f'<g transform="translate(34 33)"><g transform="scale(.28)"><g transform="translate(0 0)">{lily(0,0,1)[lily(0,0,1).index(">")+1:-4]}</g></g></g>'
        f'<text x="62" y="38" font-family="{SERIF}" font-size="13" letter-spacing="4" fill="{INK}">{esc(title.upper())}</text>'
        f'<text x="{w-28}" y="38" text-anchor="end" font-family="{MONO}" font-size="11" fill="{MUTED}">{esc(right)}</text>')

def stamp(d): return f'@{d["login"]} · {dt.date.today().isoformat()}' + (" · preview data" if d["preview"] else "")

def streaks(cal):
    counts = [c for _, c in cal]; longest = run = 0
    for c in counts:
        run = run + 1 if c else 0; longest = max(longest, run)
    cur = 0; i = len(counts) - 1
    if i >= 0 and counts[i] == 0: i -= 1
    while i >= 0 and counts[i]: cur += 1; i -= 1
    return cur, longest

# ---------------------------------------------------------------- cards
def card_stats(d):
    cur, longest = streaks(d["calendar"]); total = sum(c for _, c in d["calendar"])
    tiles = [("Contributions", total), ("Commits", d["commits"]), ("Pull requests", d["prs"]), ("Issues", d["issues"]),
             ("Stars earned", d["stars"]), ("Repositories", d["repo_count"]), ("Current streak", f"{cur}d"), ("Longest streak", f"{longest}d")]
    s = frame(760, 210, "GitHub record", stamp(d)); cw = 170
    for i, (lab, val) in enumerate(tiles):
        x = 34 + (i % 4) * (cw + 14); y = 62 + (i // 4) * 66
        s += (f'<rect x="{x}" y="{y}" width="{cw}" height="54" rx="9" fill="#120506" stroke="{EDGE}"/>'
              f'<text x="{x+16}" y="{y+30}" font-family="{MONO}" font-size="24" font-weight="700" fill="url(#num)">{esc(val)}</text>'
              f'<text x="{x+16}" y="{y+46}" font-family="{SERIF}" font-size="9.5" letter-spacing="2.2" fill="{MUTED}">{esc(lab.upper())}</text>')
    return s + "</svg>"

def card_languages(d):
    langs = sorted(d["languages"].items(), key=lambda kv: -kv[1]); tot = sum(v for _, v in langs) or 1
    top = langs[:7]; rest = sum(v for _, v in langs[7:])
    if rest: top.append(("Other", rest))
    s = frame(760, 70 + 24 * math.ceil(len(top) / 2) + 40, "Languages", stamp(d)); x = 34; W = 692
    s += f'<clipPath id="bar"><rect x="34" y="60" width="{W}" height="14" rx="7"/></clipPath><rect x="34" y="60" width="{W}" height="14" rx="7" fill="#150608"/><g clip-path="url(#bar)">'
    for i, (n, v) in enumerate(top):
        w = W * v / tot; s += f'<rect x="{x:.1f}" y="60" width="{w:.1f}" height="14" fill="{LANG_COLORS[i % 8]}"/>'; x += w
    s += "</g>"
    for i, (n, v) in enumerate(top):
        cx = 34 + (i % 2) * 350; cy = 106 + (i // 2) * 24
        s += (f'<circle cx="{cx+5}" cy="{cy-4}" r="5" fill="{LANG_COLORS[i % 8]}"/><text x="{cx+18}" y="{cy}" font-family="{SERIF}" font-size="13" fill="{INK}">{esc(n)}</text>'
              f'<text x="{cx+300}" y="{cy}" text-anchor="end" font-family="{MONO}" font-size="12" fill="{MUTED}">{100*v/tot:.1f}%</text>')
    return s + "</svg>"

def grid(cal):
    first = dt.date.fromisoformat(cal[0][0]); col = 0; cells = []
    for i, (ds, c) in enumerate(cal):
        day = dt.date.fromisoformat(ds); wd = (day.weekday() + 1) % 7
        if wd == 0 and i: col += 1
        cells.append((col, wd, day, c))
    return cells, col + 1

def level(c): return 0 if c == 0 else 1 if c <= 2 else 2 if c <= 5 else 3 if c <= 9 else 4

def card_heatmap(d):
    cells, ncol = grid(d["calendar"]); total = sum(c for _, c in d["calendar"]); step = 13; x0, y0 = 62, 78
    s = frame(760, 214, f"Contributions · {total} in the last year", stamp(d)); lastm = None
    for col, wd, day, c in cells:
        if wd == 0 and day.month != lastm and col < ncol - 1:
            s += f'<text x="{x0+col*step}" y="68" font-family="{SERIF}" font-size="10" letter-spacing="1" fill="{MUTED}">{day.strftime("%b").upper()}</text>'; lastm = day.month
    for i, lab in ((1, "MON"), (3, "WED"), (5, "FRI")):
        s += f'<text x="34" y="{y0+i*step+9}" font-family="{SERIF}" font-size="9" letter-spacing="1" fill="{MUTED}">{lab}</text>'
    k = 0
    for col, wd, day, c in cells:
        lv = level(c); x, y = x0 + col * step, y0 + wd * step
        anim = ""
        if lv == 4:
            anim = f'<animate attributeName="opacity" values="1;.55;1" dur="{3+(k%4)}s" begin="-{k%5}s" repeatCount="indefinite"/>'; k += 1
        s += f'<rect x="{x}" y="{y}" width="10" height="10" rx="2.5" fill="{HEAT[lv]}">{anim}<title>{c} contributions on {day.isoformat()}</title></rect>'
    ly = 190; s += f'<text x="{x0}" y="{ly+8}" font-family="{SERIF}" font-size="9.5" letter-spacing="2" fill="{MUTED}">LESS</text>'
    for i, col in enumerate(HEAT): s += f'<rect x="{x0+40+i*14}" y="{ly}" width="10" height="10" rx="2.5" fill="{col}"/>'
    s += f'<text x="{x0+40+5*14+6}" y="{ly+8}" font-family="{SERIF}" font-size="9.5" letter-spacing="2" fill="{MUTED}">MORE</text>'
    return s + "</svg>"

def smooth(pts):
    p = f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"
    for i in range(len(pts) - 1):
        p0, p1, p2, p3 = pts[max(i-1, 0)], pts[i], pts[i+1], pts[min(i+2, len(pts)-1)]
        c1 = (p1[0] + (p2[0]-p0[0]) / 6, p1[1] + (p2[1]-p0[1]) / 6); c2 = (p2[0] - (p3[0]-p1[0]) / 6, p2[1] - (p3[1]-p1[1]) / 6)
        p += f" C{c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}"
    return p

def card_activity(d, W=760, H=214):
    cells, ncol = grid(d["calendar"]); wk = defaultdict(int); wd0 = {}
    for col, wd, day, c in cells: wk[col] += c; wd0.setdefault(col, day)
    vals = [wk[i] for i in range(ncol)]; mx = max(vals) or 1; best = vals.index(max(vals))
    X0, X1, Y0, Y1 = (44 if W < 500 else 50), W - 28, 70, H - 38; pts = [(X0 + (X1 - X0) * i / max(ncol - 1, 1), Y1 - (Y1 - Y0) * v / mx) for i, v in enumerate(vals)]
    line = smooth(pts); area = line + f" L{X1},{Y1} L{X0},{Y1} Z"
    avg = sum(vals) / max(ncol, 1)
    if W < 500: title, right = "Activity", f"avg {avg:.1f}/wk" + (" · preview" if d["preview"] else "")
    else: title, right = f"Weekly activity · avg {avg:.1f} / week", stamp(d)
    s = frame(W, H, title, right)
    s += (f'<defs><linearGradient id="ar" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{CRIMSON}" stop-opacity=".55"/><stop offset="1" stop-color="{CRIMSON}" stop-opacity="0"/></linearGradient></defs>')
    for g in range(4):
        y = Y0 + (Y1 - Y0) * g / 3; s += f'<line x1="{X0}" x2="{X1}" y1="{y:.1f}" y2="{y:.1f}" stroke="#2a0a0e" stroke-dasharray="2 5"/><text x="{X0-10}" y="{y+3:.1f}" text-anchor="end" font-family="{MONO}" font-size="9" fill="{MUTED}">{round(mx*(1-g/3))}</text>'
    s += f'<path d="{area}" fill="url(#ar)"/><path d="{line}" fill="none" stroke="{EMBER}" stroke-width="2.2" stroke-linecap="round" filter="url(#gl)" pathLength="1" stroke-dasharray="1" stroke-dashoffset="0"><animate attributeName="stroke-dashoffset" from="1" to="0" dur="2.6s" fill="freeze"/></path>'
    bx, by = pts[best]; s += f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="4.5" fill="{EMBER}" filter="url(#gl)"><animate attributeName="r" values="4;6.5;4" dur="2.8s" repeatCount="indefinite"/></circle>'
    s += f'<text x="{min(bx, X1-60):.1f}" y="{max(by-12, 62):.1f}" text-anchor="middle" font-family="{MONO}" font-size="10" fill="{INK}">{vals[best]}</text>'
    last = None; k = 0
    for i in range(ncol):
        m = wd0[i].month
        if m != last and i < ncol - 2:
            k += 1
            if W >= 500 or k % 2: s += f'<text x="{pts[i][0]:.1f}" y="{H-18}" font-family="{SERIF}" font-size="9" letter-spacing="1" fill="{MUTED}">{wd0[i].strftime("%b").upper()}</text>'
            last = m
    return s + "</svg>"

def time_height(d): return max(200, 64 + 40 * len(d["time"]["items"]) + 14)

def card_time(d, W=376):
    t = d["time"]; items = t["items"]; H = time_height(d)
    span = {"last year": "1 year"}.get(t["span"], t["span"].replace("last ", ""))
    right = f"{span} · preview" if d["preview"] else f'{span} · {"commits" if "commits" in t["source"] else t["source"]}'
    s = frame(W, H, "Projects", right)
    s += f'<defs><linearGradient id="tb" x1="0" x2="1"><stop offset="0" stop-color="#8a0c18"/><stop offset="1" stop-color="{EMBER}"/></linearGradient></defs>'
    BX, BW = 34, W - 68
    for i, it in enumerate(items):
        y = 70 + i * 40; w = max(6, BW * min(it["percent"], 100) / 100); name = it["name"] if len(it["name"]) <= 20 else it["name"][:19] + "…"
        s += (f'<text x="{BX}" y="{y+4}" font-family="{SERIF}" font-size="13.5" fill="{INK}">{esc(name)}</text>'
              f'<text x="{W-34}" y="{y+4}" text-anchor="end" font-family="{MONO}" font-size="11" fill="{MUTED}">{esc(it["text"])} · {it["percent"]:.2f}%</text>'
              f'<rect x="{BX}" y="{y+12}" width="{BW}" height="8" rx="4" fill="#150608" stroke="#2a0a0e"/>'
              f'<rect x="{BX}" y="{y+12}" width="{w:.1f}" height="8" rx="4" fill="url(#tb)"><animate attributeName="width" from="0" to="{w:.1f}" dur="1.2s" begin="{i*.12:.2f}s" fill="freeze" calcMode="spline" keySplines=".2 .7 .2 1" keyTimes="0;1"/></rect>')
    return s + "</svg>"

PNG_SIG = b"\x89PNG\r\n\x1a\n"

def fetch_devcard(dc_id):
    req = urllib.request.Request(f"https://api.daily.dev/devcards/v2/{dc_id}.png?type=wide&r={int(time.time())}", headers={"User-Agent": "profile-cards"})
    with urllib.request.urlopen(req, timeout=40) as r: b = r.read()
    if b[:8] != PNG_SIG: raise ValueError("daily.dev did not return a PNG")
    return b

def card_devcard(png, W=720):
    """Wraps the official DevCard PNG in the crimson frame and recolours it to black/red (luminance -> duotone)."""
    pw, ph = struct.unpack(">II", png[16:24]); iw = W - 68; ih = round(iw * ph / pw); H = 62 + ih + 30
    uri = "data:image/png;base64," + base64.b64encode(png).decode()
    s = frame(W, H, "daily.dev", f"@{DAILY_USER or 'daily.dev'} · reading stats")
    s += ('<defs><filter id="duo" color-interpolation-filters="sRGB" x="0" y="0" width="100%" height="100%">'
          '<feColorMatrix type="matrix" values=".2126 .7152 .0722 0 0  .2126 .7152 .0722 0 0  .2126 .7152 .0722 0 0  0 0 0 1 0"/>'
          '<feComponentTransfer><feFuncR type="table" tableValues=".035 .5 .83 1"/><feFuncG type="table" tableValues=".01 .035 .13 .74"/><feFuncB type="table" tableValues=".02 .06 .17 .6"/></feComponentTransfer></filter>'
          f'<clipPath id="dc"><rect x="34" y="62" width="{iw}" height="{ih}" rx="10"/></clipPath></defs>'
          f'<g clip-path="url(#dc)"><image x="34" y="62" width="{iw}" height="{ih}" href="{uri}" preserveAspectRatio="xMidYMid slice" filter="url(#duo)"/></g>'
          f'<rect x="34.5" y="62.5" width="{iw-1}" height="{ih-1}" rx="10" fill="none" stroke="{EDGE}"/>')
    return s + "</svg>"

def card_project(r, d):
    s = frame(372, 150, r["name"], "")
    s = s.replace(f'<text x="62" y="38" font-family="{SERIF}" font-size="13" letter-spacing="4" fill="{INK}">{esc(r["name"].upper())}</text>',
                  f'<text x="62" y="38" font-family="{SERIF}" font-size="14" letter-spacing="2.5" fill="{INK}">{esc(r["name"])}</text>')
    lines = textwrap.wrap(r["description"] or "No description yet.", 46)[:3]
    if len(textwrap.wrap(r["description"] or "", 46)) > 3: lines[-1] = lines[-1][:43] + "..."
    for i, l in enumerate(lines): s += f'<text x="34" y="{66+i*18}" font-family="{SERIF}" font-size="12.5" fill="{MUTED}">{esc(l)}</text>'
    y = 130; x = 34
    if r["lang"]:
        s += f'<circle cx="{x+5}" cy="{y-4}" r="5" fill="{EMBER}"/><text x="{x+16}" y="{y}" font-family="{SERIF}" font-size="12" fill="{INK}">{esc(r["lang"])}</text>'; x += 30 + 7 * len(r["lang"])
    s += f'<text x="{x}" y="{y}" font-family="{MONO}" font-size="12" fill="{INK}">★ {r["stars"]}</text><text x="{x+46}" y="{y}" font-family="{MONO}" font-size="12" fill="{INK}">⑂ {r["forks"]}</text>'
    s += f'<text x="338" y="{y}" text-anchor="end" font-family="{MONO}" font-size="10.5" fill="{MUTED}">{esc(r["pushed"])}</text>'
    return s + "</svg>"

# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--login"); ap.add_argument("--sample", action="store_true"); ap.add_argument("--no-projects", action="store_true"); ap.add_argument("--devcard-file"); a = ap.parse_args()
    login = a.login or os.environ.get("GITHUB_REPOSITORY_OWNER") or "Grarthure"
    d = sample(login) if a.sample else fetch(login, os.environ["GH_TOKEN"])
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob("project-*.svg"): f.unlink()
    files = {"stats.svg": card_stats(d), "languages.svg": card_languages(d), "contributions.svg": card_heatmap(d)}
    show_time = bool(SHOW_PROJECTS and not a.no_projects and d.get("time") and d["time"]["items"])
    if show_time:
        files["projects-time.svg"] = card_time(d)
        files["activity.svg"] = card_activity(d, 376, time_height(d))
    else:
        if (OUT / "projects-time.svg").exists(): (OUT / "projects-time.svg").unlink()
        if SHOW_ACTIVITY: files["activity.svg"] = card_activity(d)
        elif (OUT / "activity.svg").exists(): (OUT / "activity.svg").unlink()
    png = None
    try:
        if a.devcard_file: png = Path(a.devcard_file).read_bytes()
        elif DEVCARD_ID: png = fetch_devcard(DEVCARD_ID)
    except Exception as e: print("DevCard unavailable, keeping the previous card:", e)
    if png: files["devcard.svg"] = card_devcard(png)
    picks = [r for r in d["repos"] if not r["fork"] and not r["archived"] and r["name"].lower() != login.lower()]
    picks = sorted(picks, key=lambda r: (-r["stars"], r["pushed"]), reverse=False)
    picks = sorted(picks, key=lambda r: (r["stars"], r["pushed"]), reverse=True)[:4]
    for i, r in enumerate(picks, 1): files[f"project-{i}.svg"] = card_project(r, d)
    for n, c in files.items(): (OUT / n).write_text(c, encoding="utf-8")
    cells = "".join(f'<td align="center"><a href="{esc(r["url"])}"><img src="./assets/generated/project-{i}.svg" width="372" alt="{esc(r["name"])}"/></a></td>' + ("</tr><tr>" if i % 2 == 0 and i < len(picks) else "") for i, r in enumerate(picks, 1))
    block = f'<!--PROJECTS:START-->\n<table align="center"><tr>{cells}</tr></table>\n<!--PROJECTS:END-->'
    rd = next((p for p in (ROOT / "README.md", ROOT / "Readme.md", ROOT / "readme.md") if p.exists()), None)
    if rd:
        t = rd.read_text(encoding="utf-8")
        t2 = re.sub(r"<!--PROJECTS:START-->.*?<!--PROJECTS:END-->", lambda m: block, t, flags=re.S)
        if show_time: blk = '<div align="center">\n  <img src="./assets/generated/activity.svg" alt="Weekly activity" width="376" />\n  <img src="./assets/generated/projects-time.svg" alt="Time spent on projects" width="376" />\n</div>'
        elif SHOW_ACTIVITY: blk = '<div align="center">\n  <img src="./assets/generated/activity.svg" alt="Weekly activity" width="760" />\n</div>'
        else: blk = ""
        t2 = re.sub(r"<!--ACTIVITY:START-->.*?<!--ACTIVITY:END-->", lambda m: f"<!--ACTIVITY:START-->\n{blk}\n<!--ACTIVITY:END-->", t2, flags=re.S)
        if png: t2 = re.sub(r"<!--DEVCARD:START-->.*?<!--DEVCARD:END-->", lambda m: f'<!--DEVCARD:START-->\n<div align="center">\n  <a href="https://daily.dev/{DAILY_USER}"><img src="./assets/generated/devcard.svg" alt="daily.dev DevCard" width="720" /></a>\n</div>\n<!--DEVCARD:END-->', t2, flags=re.S)
        if t2 != t: rd.write_text(t2, encoding="utf-8")
    print("wrote", ", ".join(files))

if __name__ == "__main__": main()
