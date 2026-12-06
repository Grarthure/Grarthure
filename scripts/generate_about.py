import sys, textwrap
sys.path.insert(0, "scripts")
from generate_cards import frame, lily, esc, CRIMSON, EMBER, INK, MUTED, EDGE, SERIF, MONO
from pathlib import Path
OUT = Path("assets"); OUT.mkdir(exist_ok=True)

# ---- title banner
s = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 120" width="760" height="120" role="img" aria-label="About">'
     f'<defs><linearGradient id="top" x1="0" x2="1"><stop offset="0" stop-color="{CRIMSON}" stop-opacity="0"/><stop offset=".5" stop-color="{CRIMSON}"/><stop offset="1" stop-color="{CRIMSON}" stop-opacity="0"/></linearGradient>'
     f'<radialGradient id="glow" cx="12%" cy="50%" r="60%"><stop offset="0" stop-color="#7a0c18" stop-opacity=".5"/><stop offset="1" stop-color="#7a0c18" stop-opacity="0"/></radialGradient>'
     f'<filter id="gl" x="-30%" y="-60%" width="160%" height="220%"><feGaussianBlur stdDeviation="6" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>'
     f'<rect x=".5" y=".5" width="759" height="119" rx="14" fill="#0b0304" stroke="{EDGE}"/><rect x=".5" y=".5" width="759" height="119" rx="14" fill="url(#glow)"/>'
     f'<rect x="30" y="1" width="700" height="2" fill="url(#top)"/><rect x="30" y="117" width="700" height="2" fill="url(#top)" opacity=".5"/>'
     f'<g filter="url(#gl)">{lily(86, 78, 1.25)}</g>'
     f'<text x="170" y="70" font-family="{SERIF}" font-size="38" font-weight="700" letter-spacing="20" fill="{CRIMSON}" filter="url(#gl)">ABOUT<animate attributeName="opacity" values="1;.78;1" dur="5s" repeatCount="indefinite"/></text>'
     f'<rect x="172" y="84" width="260" height="1.5" fill="url(#top)"/>'
     f'<text x="172" y="104" font-family="{SERIF}" font-size="11" letter-spacing="5" fill="{MUTED}">FRONTEND DEVELOPER  ·  FOUNDER OF PERSONA</text>'
     f'</svg>')
(OUT / "about-title.svg").write_text(s, encoding="utf-8")

# ---- current focus card
items = ["Developing Persona, an interest-based social platform", "Expanding my skills toward full-stack development",
         "Refining my portfolio and professional presence", "Preparing to take on my first freelance project",
         "Exploring advanced UI animation and motion design", "Improving component architecture, reusability, and code quality"]
roman = ["I", "II", "III", "IV", "V", "VI"]
d = dict(login="", preview=False)
f = frame(760, 296, "Current focus", "")
f = f.replace(f'<text x="{760-28}" y="38" text-anchor="end" font-family="{MONO}" font-size="11" fill="{MUTED}"></text>', "")
for i, t in enumerate(items):
    x = 34 + (i % 2) * 358; y = 62 + (i // 2) * 74
    lines = textwrap.wrap(t, 38)
    f += (f'<rect x="{x}" y="{y}" width="340" height="62" rx="10" fill="#120506" stroke="{EDGE}"/>'
          f'<text x="{x+22}" y="{y+39}" font-family="{SERIF}" font-size="22" fill="{CRIMSON}" text-anchor="middle" filter="url(#gl)">{roman[i]}</text>'
          f'<rect x="{x+44}" y="{y+14}" width="1" height="34" fill="{EDGE}"/>')
    for j, l in enumerate(lines):
        yy = y + (36 if len(lines) == 1 else 27 + j * 17)
        f += f'<text x="{x+58}" y="{yy}" font-family="{SERIF}" font-size="12.5" fill="{INK}">{esc(l)}</text>'
f += f'<circle cx="{34+340-16}" cy="{62+16}" r="3.5" fill="{EMBER}" filter="url(#gl)"><animate attributeName="opacity" values="1;.25;1" dur="2.4s" repeatCount="indefinite"/></circle>'
(OUT / "focus.svg").write_text(f + "</svg>", encoding="utf-8")
