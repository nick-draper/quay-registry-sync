#!/usr/bin/env python3
"""Draws the diagram in docs/diagrams/ as a standalone SVG.

    python3 docs/diagrams/diagrams.py        (or: make diagrams)

Standard library only. The output is plain SVG with no scripts, no external
fonts and no CSS variables, so it renders the same on GitHub in light and dark
mode, in a browser and in a PDF. One visual system for all diagrams:
isometric line art on white. Outlines only, in teal (the main path), purple
(the backup path) and blue (sync and success), with coral for failure.
Condensed headers, serif sub-headers, dotted leader lines.
"""
import os
from xml.sax.saxutils import escape

W = 1040
SANS = "Inter, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
COND = "Oswald, 'Avenir Next Condensed', 'Roboto Condensed', 'Arial Narrow', 'Helvetica Neue', Arial, sans-serif"
SERIF = "'Playfair Display', 'Iowan Old Style', 'Palatino Linotype', Palatino, Georgia, 'Times New Roman', serif"
MONO = "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, 'DejaVu Sans Mono', monospace"

PAPER, CARD = "#FFFFFF", "#FFFFFF"
TEAL, PURPLE, BLUE, GREY, CORAL = "#2FB5A3", "#4B3A8F", "#4C86C6", "#B4BECA", "#E2573A"
LINE, LINE2 = "#DCE2E8", "#B4BECA"
TEXT, TEXT2, TEXT3 = "#1E1B2E", "#5D6474", "#98A1AE"
CODE = "#4C6E9E"
# Tone names describe the role, the colours are the three line colours plus one warm accent for failure.
TONES = {
    "plain":  dict(fg=TEXT,      stroke=GREY,   fill=PAPER),
    "teal":   dict(fg="#1E8F80", stroke=TEAL,   fill=PAPER),   # main path
    "violet": dict(fg=PURPLE,    stroke=PURPLE, fill=PAPER),   # backup path
    "green":  dict(fg="#356FAE", stroke=BLUE,   fill=PAPER),   # success, sync
    "red":    dict(fg="#C5432A", stroke=CORAL,  fill=PAPER),   # failure
    "grey":   dict(fg=TEXT2,     stroke="#8E99A8", fill=PAPER),
}
FIG = {}


def tw(s, size=13, mono=False, bold=False):
    """Estimated text width in px. Errs on the wide side."""
    if mono:
        return len(s) * size * 0.61
    w = 0.0
    for ch in s:
        if ch in "iljI.,:;'|!":
            w += 0.29
        elif ch in "ftr()[]{}/\\-":
            w += 0.37
        elif ch in "mwMW@":
            w += 0.88
        elif ch.isupper():
            w += 0.69
        elif ch.isdigit():
            w += 0.58
        elif ch == " ":
            w += 0.30
        else:
            w += 0.56
    return w * size * (1.07 if bold else 1.0)


def wrap(s, maxw, size=13, mono=False):
    lines, cur = [], ""
    for word in s.split(" "):
        trial = word if not cur else cur + " " + word
        if tw(trial, size, mono) <= maxw or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def iso_cube(cx, cy, a, hgt, col, sw=2.0, fill=PAPER):
    """An outlined isometric box. (cx, cy) is the centre of its top face, a its half width."""
    b = a / 2
    top = f"M{cx:g},{cy - b:g} L{cx + a:g},{cy:g} L{cx:g},{cy + b:g} L{cx - a:g},{cy:g} Z"
    body = (f"M{cx - a:g},{cy:g} L{cx:g},{cy + b:g} L{cx + a:g},{cy:g} L{cx + a:g},{cy + hgt:g} "
            f"L{cx:g},{cy + b + hgt:g} L{cx - a:g},{cy + hgt:g} Z")
    mid = f"M{cx:g},{cy + b:g} V{cy + b + hgt:g}"
    return (f'<g fill="{fill}" stroke="{col}" stroke-width="{sw:g}" stroke-linejoin="round" stroke-linecap="round">'
            f'<path d="{body}"/><path d="{top}"/><path d="{mid}" fill="none"/></g>')


def iso_slabs(cx, cy, a, cols, t=5, gap=9, sw=2.0):
    """A stack of outlined isometric plates, drawn bottom first. (cx, cy) is the centre of the top plate."""
    out = []
    n = len(cols)
    for i, col in enumerate(cols):          # cols[0] is the bottom plate
        y = cy + (n - 1 - i) * gap
        out.append(iso_cube(cx, y, a, t, col, sw))
    return "".join(out)


class Doc:
    def __init__(self, name, eyebrow, title, subtitle, h):
        self.name, self.eyebrow, self.title, self.subtitle, self.h = name, eyebrow, title, subtitle, h
        self.el, self.markers = [], {}

    def add(self, s):
        self.el.append(s)

    # --- primitives ---------------------------------------------------------
    def rect(self, x, y, w, h, fill=PAPER, stroke=LINE2, rx=4, sw=1.4, dash=None):
        d = f' stroke-dasharray="{dash}" stroke-linecap="round"' if dash else ""
        st = f' stroke="{stroke}" stroke-width="{sw:g}"' if stroke else ""
        self.add(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{rx:g}" fill="{fill}"{st}{d}/>')

    def text(self, x, y, s, size=13, fill=TEXT, weight=400, anchor="start", mono=False, spacing=None, cls=None):
        cls = cls or ("m" if mono else "s")
        extra = f' text-anchor="{anchor}"' if anchor != "start" else ""
        if weight != 400:
            extra += f' font-weight="{weight}"'
        if spacing:
            extra += f' letter-spacing="{spacing:g}"'
        self.add(f'<text class="{cls}" x="{x:g}" y="{y:g}" font-size="{size:g}" fill="{fill}"{extra}>{escape(s)}</text>')

    def caps(self, x, y, s, fill=None, size=10, anchor="start"):
        """A serif sub-header, as a quiet label above a title."""
        self.text(x, y, s, size + 2, fill or TONES["green"]["fg"], 400, anchor, cls="f")

    def arrow(self, pts, tone="grey", dash=False, sw=1.9, label=None, lpos=None, lanchor="middle", both=False):
        col = TONES[tone]["stroke"]
        mid = f"a-{tone}"
        self.markers[mid] = col
        d = ' stroke-dasharray="0.1 5"' if dash else ""
        p = " ".join(f"{x:g},{y:g}" for x, y in pts)
        ms = f' marker-start="url(#{mid})"' if both else ""
        self.add(f'<polyline points="{p}" fill="none" stroke="{col}" stroke-width="{sw + (.5 if dash else 0):g}" '
                 f'stroke-linejoin="round" stroke-linecap="round"{d} marker-end="url(#{mid})"{ms}/>')
        if label:
            if lpos is None:
                (x1, y1), (x2, y2) = pts[0], pts[1]
                lpos = ((x1 + x2) / 2, (y1 + y2) / 2 - 7)
            self.label(lpos[0], lpos[1], label, tone, lanchor)

    def label(self, x, y, s, tone="grey", anchor="middle", size=10.5):
        """A small filled tag with a pointer, like a data label."""
        w = tw(s, size, bold=True) + 14
        x0 = x - w / 2 if anchor == "middle" else (x - 7 if anchor == "start" else x - w + 7)
        col = TONES[tone]["stroke"] if tone != "grey" else "#7C8796"
        hgt = size + 7
        self.add(f'<path d="M{x0:g},{y - size - 1:g} h{w:g} v{hgt:g} h{-(w / 2 - 4):g} l-4,4 l-4,-4 h{-(w / 2 - 4):g} Z" fill="{col}"/>')
        self.text(x0 + w / 2, y + .5, s, size, "#FFFFFF", 700, "middle", cls="c", spacing=.4)

    def badge(self, cx, cy, n, tone="teal", r=11):
        """An outlined circle with a two-digit number."""
        col = TONES[tone]["stroke"] if tone != "plain" else GREY
        r = r + 2
        self.add(f'<circle cx="{cx:g}" cy="{cy:g}" r="{r:g}" fill="{PAPER}" stroke="{col}" stroke-width="2"/>')
        self.text(cx, cy + r * .36, f"{int(n):02d}", r * .98, TONES[tone]["fg"] if tone != "plain" else TEXT2, 700, "middle", cls="c")

    def dot(self, cx, cy, tone="teal", r=3.5):
        self.add(f'<rect x="{cx - r:g}" y="{cy - r:g}" width="{2 * r:g}" height="{2 * r:g}" fill="{PAPER}" '
                 f'stroke="{TONES[tone]["stroke"]}" stroke-width="2"/>')

    def _frame(self, x, y, w, h, tone):
        """Toned shapes get a solid double outline, plain ones a dotted one."""
        t = TONES[tone]
        if tone == "plain":
            self.rect(x, y, w, h, fill=PAPER, stroke=GREY, rx=4, sw=1.5, dash="0.1 4.5")
        else:
            self.rect(x, y, w, h, fill=PAPER, stroke=t["stroke"], rx=6, sw=2)
            self.rect(x + 4, y + 4, w - 8, h - 8, fill="none", stroke=t["stroke"], rx=3, sw=.8)

    # --- components ---------------------------------------------------------
    def node(self, x, y, w, h, title, lines=(), tone="plain", mono=None, badge=None, kind=None, cube=True):
        """A framed block: serif sub-header, condensed header, body lines, a mono line and a small cube on its corner."""
        t = TONES[tone]
        self._frame(x, y, w, h, tone)
        if h >= 60 and cube:
            col = t["stroke"] if tone != "plain" else GREY
            self.add(iso_cube(x + w - 20, y - 3, 13, 13, col, 1.8))
        ty = y + 28
        if kind:
            self.caps(x + 16, y + 22, kind.capitalize() if kind.isupper() or kind.islower() else kind,
                      t["fg"] if tone != "plain" else TEXT3, 9.5)
            ty = y + 43
        self.text(x + 16, ty, title, 14.5, TEXT, 700, cls="c", spacing=.3)
        ty += 19
        for ln in lines:
            for part in wrap(ln, w - 30, 11.5):
                self.text(x + 16, ty, part, 11.5, TEXT2)
                ty += 16
        if mono:
            for part in ([mono] if isinstance(mono, str) else mono):
                self.text(x + 16, ty + 2, part, 10.5, t["fg"] if tone != "plain" else CODE, 500, mono=True)
                ty += 15
        if badge is not None:
            self.badge(x, y, badge, tone if tone != "plain" else "teal")

    def store(self, x, y, w, h, title, lines=(), tone="plain", mono=None):
        """A registry: a stack of isometric plates over its name, sized to fit the box.
        Returns (left, right, mid_y, top, bottom) of the stack, for arrows."""
        t = TONES[tone]
        text_h = 18 + 15 * len(lines) + (15 if mono else 0)
        a = max(24, min(w / 2 - 8, 56, h - text_h - 36))
        gap = max(5, round(a / 7))
        cols = [GREY, BLUE, TEAL, PURPLE] if tone != "plain" else [LINE, GREY, GREY, "#8E99A8"]
        if tone == "teal":
            cols = [GREY, BLUE, PURPLE, TEAL]
        elif tone == "green":
            cols = [GREY, PURPLE, TEAL, BLUE]
        elif tone == "red":
            cols = [GREY, GREY, GREY, CORAL]
        cx = x + w / 2
        self.add(iso_slabs(cx, y + a / 2 + 2, a, cols, t=4, gap=gap))
        bottom = y + 2 + a + 3 * gap + 4
        ty = bottom + 20
        self.text(cx, ty, title, 14, TEXT, 700, "middle", cls="c", spacing=.3)
        ty += 16
        for ln in lines:
            self.text(cx, ty, ln, 11.5, TEXT3 if tone == "plain" else t["fg"], 400, "middle", cls="f")
            ty += 15
        if mono:
            self.text(cx, ty + 1, mono, 10.5, t["fg"] if tone != "plain" else CODE, 500, "middle", mono=True)
        return (cx - a - 4, cx + a + 4, y + 2 + a / 2 + 1.5 * gap, y, bottom)

    def group(self, x, y, w, h, title, tone="grey", tab=18):
        """A zone: a fine dotted outline with a double-outlined header tab."""
        t = TONES[tone]
        col = t["stroke"]
        self.rect(x, y, w, h, fill="none", stroke=col, rx=6, sw=1.4, dash="0.1 5")
        lw = tw(title.upper(), 11, bold=True) + len(title) * 1.2 + 30
        self.rect(x + tab, y - 13, lw, 26, fill=PAPER, stroke=col, rx=6, sw=2)
        self.rect(x + tab + 3.5, y - 9.5, lw - 7, 19, fill="none", stroke=col, rx=3.5, sw=.8)
        self.text(x + tab + lw / 2, y + 4.2, title.upper(), 11, t["fg"], 700, "middle", cls="c", spacing=1.2)

    def chip(self, x, y, s, tone="grey", mono=True, size=10.5):
        t = TONES[tone]
        w = tw(s, size, mono) + 18
        self.rect(x, y, w, 21, fill=PAPER, stroke=t["stroke"], rx=4, sw=1.8)
        self.text(x + w / 2, y + 14.5, s, size, t["fg"], 600, "middle", mono)
        return w

    def note(self, x, y, head, body, w, tone="teal"):
        """A condensed header over a wrapped sentence, under a dotted rule. Returns the y after it."""
        col = TONES[tone]["stroke"]
        self.add(f'<line x1="{x:g}" y1="{y - 15:g}" x2="{x + w:g}" y2="{y - 15:g}" stroke="{col}" stroke-width="1.6" '
                 f'stroke-dasharray="0.1 4.5" stroke-linecap="round"/>')
        self.text(x, y + 5, head.upper(), 12.5, TEXT, 700, cls="c", spacing=.8)
        yy = y + 23
        for ln in wrap(body, w, 12):
            self.text(x, yy, ln, 12, TEXT2)
            yy += 17
        return yy

    # --- output -------------------------------------------------------------
    def render(self):
        h = self.h
        fig = FIG.setdefault(self.name, len(FIG) + 1)
        o = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {h}" width="{W}" height="{h}" role="img" '
            f'aria-labelledby="t d">',
            f'<title id="t">{escape(self.title)}</title>',
            f'<desc id="d">{escape(self.subtitle)}</desc>',
            "<defs>",
            f"<style>.s{{font-family:{SANS}}}.m{{font-family:{MONO}}}.c{{font-family:{COND}}}.f{{font-family:{SERIF}}}</style>",
        ]
        for mid, col in sorted(self.markers.items()):
            o.append(f'<marker id="{mid}" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" '
                     f'orient="auto-start-reverse"><path d="M1,1 L9,5 L1,9 z" fill="{col}"/></marker>')
        o.append("</defs>")
        o.append(f'<rect width="{W}" height="{h}" fill="{PAPER}"/>')
        o.append(f'<rect x=".75" y=".75" width="{W - 1.5}" height="{h - 1.5}" rx="6" fill="none" stroke="{LINE}" stroke-width="1.5"/>')
        # header: a double-outlined figure tab, a condensed header and a serif sub-header
        o.append(f'<rect x="40" y="26" width="76" height="26" rx="6" fill="{PAPER}" stroke="{TEAL}" stroke-width="2"/>')
        o.append(f'<rect x="43.5" y="29.5" width="69" height="19" rx="3.5" fill="none" stroke="{TEAL}" stroke-width=".8"/>')
        o.append(f'<text class="c" x="78" y="43.4" font-size="11.5" font-weight="700" letter-spacing="1.4" fill="#1E8F80" '
                 f'text-anchor="middle">FIGURE {fig:02d}</text>')
        o.append(f'<text class="f" x="128" y="44" font-size="13" fill="#356FAE">{escape(self.eyebrow)}</text>')
        o.append(f'<text class="c" x="40" y="84" font-size="25" font-weight="700" letter-spacing=".6" fill="{TEXT}">'
                 f'{escape(self.title.upper())}</text>')
        o.append(f'<text class="s" x="40" y="105" font-size="12.5" fill="{TEXT2}">{escape(self.subtitle)}</text>')
        o.append(f'<line x1="40" y1="120" x2="{W - 40}" y2="120" stroke="{BLUE}" stroke-width="1.4" '
                 f'stroke-dasharray="0.1 4" stroke-linecap="round"/>')
        # mark: three small cubes in the three line colours
        mx = W - 62
        o.append(iso_cube(mx + 13, 62, 12, 12, BLUE, 1.8))
        o.append(iso_cube(mx - 13, 62, 12, 12, PURPLE, 1.8))
        o.append(iso_cube(mx, 43, 12, 12, TEAL, 1.8))
        o.extend(self.el)
        o.append("</svg>")
        return "\n".join(o) + "\n"


def legend(d, y, items):
    """A row of colour keys along the bottom: (tone, text)."""
    x = 40
    for tone, s in items:
        d.dot(x + 4, y - 4, tone, 4)
        d.text(x + 15, y, s, 11, TEXT2)
        x += 15 + tw(s, 11) + 26


def steps(d, y, items, x0=40, x1=W - 40, h=96, gap=22, tone_of=None):
    """A chain of numbered step cards joined by arrows. items: (title, body)."""
    n = len(items)
    w = (x1 - x0 - gap * (n - 1)) / n
    for i, (title, body) in enumerate(items):
        x = x0 + i * (w + gap)
        tone = tone_of(i) if tone_of else "plain"
        t = TONES[tone]
        d.rect(x, y, w, h, fill=t["fill"], stroke=t["stroke"], sw=1.6 if tone != "plain" else 1.2)
        d.badge(x + 20, y + 22, i + 1, tone if tone != "plain" else "teal", 10)
        d.text(x + 37, y + 26.5, title, 13, TEXT, 600)
        ty = y + 48
        for ln in wrap(body, w - 24, 11):
            d.text(x + 14, ty, ln, 11, TEXT2)
            ty += 15
        if i < n - 1:
            d.arrow([(x + w + 3, y + h / 2), (x + w + gap - 3, y + h / 2)], "grey")


# =============================================================================
# The diagrams
# =============================================================================

def sync():
    d = Doc("sync", "Registry sync", "Keep the backup registry holding the same images",
            "One way, adds only. Digests are preserved, so a node can pull the same image from either registry.", 440)
    a = d.store(40, 176, 200, 140, "Main registry", ["the source"], "teal", "the authority")
    d.node(380, 170, 280, 160, "quay-registry-sync", ["Compares both registries, then copies", "what the backup is missing with",
                                                            "skopeo copy --all --preserve-digests."], tone="green", kind="CronJob, weekly and by hand")
    b = d.store(800, 176, 200, 140, "Backup registry", ["the destination"], "violet", "never deleted from")
    d.node(380, 356, 280, 56, "Organisation list", kind=None, mono="--orgs, or a quay-virtual-repos config")
    d.arrow([(a[1], a[2]), (378, a[2])], "teal", label="reads", lpos=(290, a[2] - 8))
    d.arrow([(660, b[2]), (b[0], b[2])], "green", label="adds missing tags", lpos=(748, b[2] - 8), sw=1.8)
    d.arrow([(520, 356), (520, 332)], "grey")
    codes = [("0", "in sync", "green"), ("1", "run failed", "red"), ("2", "compare found differences", "violet"),
             ("3", "differences remain: flagged, never replaced", "red")]
    for i, (code, s, tone) in enumerate(codes):
        cx = 40 if i % 2 == 0 else 700
        cy = 350 + (i // 2) * 32
        w = d.chip(cx, cy, "exit " + code, tone)
        d.text(cx + w + 8, cy + 14.5, s, 11, TEXT2)
    return d


ALL = [sync]

if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    for fn in ALL:
        doc = fn()
        path = os.path.join(here, doc.name + ".svg")
        with open(path, "w", encoding="utf-8") as f:
            f.write(doc.render())
        print("wrote", os.path.relpath(path))
