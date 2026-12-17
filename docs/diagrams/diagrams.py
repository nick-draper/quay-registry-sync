#!/usr/bin/env python3
"""Draws the diagram in docs/diagrams/ as a standalone SVG.

    python3 docs/diagrams/diagrams.py        (or: make diagrams)

Standard library only. The output is plain SVG with no scripts, no external
fonts and no CSS variables, and it carries its own dark background, so it
renders the same on GitHub in light and dark mode, in a browser and in a PDF.
One visual system for all diagrams: dark rounded cards on a near-black
canvas. Purple (with a soft glow) marks the main path, cyan the backup path,
blue is sync and success, pink is failure. Thin rounded connectors, pill tags.
"""
import os
from xml.sax.saxutils import escape

W = 1040
SANS = "Poppins, 'SF Pro Rounded', 'Nunito Sans', Inter, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
MONO = "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, 'DejaVu Sans Mono', monospace"

BG, PANEL, PAPER, CARD = "#0B0B10", "#111116", "#1A1A21", "#14141A"
PURPLE, CYAN, BLUE, PINK, GREY = "#A855F7", "#22B8D6", "#6C8CFF", "#FF5C7A", "#3A3A48"
LINE, LINE2 = "#24242D", "#2E2E3A"
TEXT, TEXT2, TEXT3 = "#F4F4F8", "#A3A3B2", "#6E6E7C"
CODE = "#67D8EE"
INK = "#0B0B10"     # text on a filled accent
# Tone names describe the role; "teal" is the main path and is drawn as the glowing purple card.
TONES = {
    "plain":  dict(fg=TEXT,      stroke=GREY,   fill=PAPER),
    "teal":   dict(fg="#C9A6FF", stroke=PURPLE, fill=PAPER),   # main path
    "violet": dict(fg="#67D8EE", stroke=CYAN,   fill=PAPER),   # backup path
    "green":  dict(fg="#9DB4FF", stroke=BLUE,   fill=PAPER),   # success, sync
    "red":    dict(fg="#FF8FA3", stroke=PINK,   fill=PAPER),   # failure
    "grey":   dict(fg=TEXT2,     stroke="#6E6E7C", fill=PAPER),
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


def rounded(pts, r=10):
    """An SVG path through pts with rounded corners."""
    d = [f"M{pts[0][0]:g},{pts[0][1]:g}"]
    for i in range(1, len(pts) - 1):
        (x0, y0), (x1, y1), (x2, y2) = pts[i - 1], pts[i], pts[i + 1]
        l1 = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** .5
        l2 = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** .5
        rr = min(r, l1 / 2, l2 / 2)
        if rr < 1:
            d.append(f"L{x1:g},{y1:g}")
            continue
        ax, ay = x1 - (x1 - x0) / l1 * rr, y1 - (y1 - y0) / l1 * rr
        bx, by = x1 + (x2 - x1) / l2 * rr, y1 + (y2 - y1) / l2 * rr
        d.append(f"L{ax:g},{ay:g} Q{x1:g},{y1:g} {bx:g},{by:g}")
    d.append(f"L{pts[-1][0]:g},{pts[-1][1]:g}")
    return " ".join(d)


class Doc:
    def __init__(self, name, eyebrow, title, subtitle, h):
        self.name, self.eyebrow, self.title, self.subtitle, self.h = name, eyebrow, title, subtitle, h
        self.el, self.markers = [], {}

    def add(self, s):
        self.el.append(s)

    # --- primitives ---------------------------------------------------------
    def rect(self, x, y, w, h, fill=PAPER, stroke=LINE2, rx=10, sw=1, dash=None):
        d = f' stroke-dasharray="{dash}" stroke-linecap="round"' if dash else ""
        st = f' stroke="{stroke}" stroke-width="{sw:g}"' if stroke else ""
        self.add(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{rx:g}" fill="{fill}"{st}{d}/>')

    def text(self, x, y, s, size=13, fill=TEXT, weight=400, anchor="start", mono=False, spacing=None, cls=None):
        cls = "m" if mono else "s"
        extra = f' text-anchor="{anchor}"' if anchor != "start" else ""
        if weight != 400:
            extra += f' font-weight="{min(weight, 600) if not mono else weight}"'
        if spacing:
            extra += f' letter-spacing="{spacing:g}"'
        self.add(f'<text class="{cls}" x="{x:g}" y="{y:g}" font-size="{size:g}" fill="{fill}"{extra}>{escape(s)}</text>')

    def caps(self, x, y, s, fill=None, size=9, anchor="start"):
        """A tiny spaced capital label above a title."""
        self.text(x, y, s.upper(), size - .5, fill or TEXT3, 500, anchor, spacing=1.1)

    def arrow(self, pts, tone="grey", dash=False, sw=1.6, label=None, lpos=None, lanchor="middle", both=False):
        col = TONES[tone]["stroke"] if tone != "grey" else "#8A8A99"
        mid = f"a-{tone}"
        self.markers[mid] = col
        d = ' stroke-dasharray="3 5"' if dash else ""
        ms = f' marker-start="url(#{mid})"' if both else ""
        self.add(f'<path d="{rounded(pts)}" fill="none" stroke="{col}" stroke-width="{sw:g}" '
                 f'stroke-linejoin="round" stroke-linecap="round"{d} marker-end="url(#{mid})"{ms}/>')
        length = sum(((pts[i + 1][0] - pts[i][0]) ** 2 + (pts[i + 1][1] - pts[i][1]) ** 2) ** .5 for i in range(len(pts) - 1))
        if not both and length >= 30:
            x0, y0 = pts[0]
            self.add(f'<circle cx="{x0:g}" cy="{y0:g}" r="3.4" fill="{BG}" stroke="{col}" stroke-width="1.6"/>')
        if label:
            if lpos is None:
                (x1, y1), (x2, y2) = pts[0], pts[1]
                lpos = ((x1 + x2) / 2, (y1 + y2) / 2 - 7)
            self.label(lpos[0], lpos[1], label, tone, lanchor)

    def label(self, x, y, s, tone="grey", anchor="middle", size=10):
        """A small pill tag."""
        w = tw(s, size, bold=True) + 18
        x0 = x - w / 2 if anchor == "middle" else (x - 9 if anchor == "start" else x - w + 9)
        if tone == "grey":
            fill, ink = "#2A2A36", "#D4D4DE"
        else:
            fill, ink = TONES[tone]["stroke"], INK
        hgt = size + 9
        self.add(f'<rect x="{x0:g}" y="{y - size - 2:g}" width="{w:g}" height="{hgt:g}" rx="{hgt / 2:g}" fill="{fill}"/>')
        self.text(x0 + w / 2, y + 1.5, s, size, ink, 600, "middle")

    def badge(self, cx, cy, n, tone="teal", r=11):
        """A filled circle with a number."""
        if tone == "plain":
            fill, ink = "#2A2A36", TEXT
        else:
            fill, ink = TONES[tone]["stroke"], INK
        self.add(f'<circle cx="{cx:g}" cy="{cy:g}" r="{r:g}" fill="{fill}"/>')
        self.text(cx, cy + r * .36, str(int(n)), r * 1.0, ink, 600, "middle")

    def dot(self, cx, cy, tone="teal", r=3.5):
        self.add(f'<circle cx="{cx:g}" cy="{cy:g}" r="{r:g}" fill="{TONES[tone]["stroke"] if tone != "grey" else "#8A8A99"}"/>')

    def _frame(self, x, y, w, h, tone, bar=True):
        """A dark rounded card. The main path glows purple; other tones carry a coloured bar on top."""
        rx = min(12, h / 3)
        if tone == "teal":
            self.add(f'<rect x="{x + 6:g}" y="{y + 10:g}" width="{w - 12:g}" height="{h - 6:g}" rx="{rx:g}" '
                     f'fill="{PURPLE}" opacity=".38" filter="url(#glow)"/>')
            self.add(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{rx:g}" fill="url(#hero)" '
                     f'stroke="#B77DFF" stroke-opacity=".55" stroke-width="1"/>')
            return
        if tone != "plain" and bar and h >= 44:
            self._barred(x, y, w, h, rx, TONES[tone]["stroke"], 4)
            return
        self.rect(x, y, w, h, fill=PAPER, stroke=LINE2, rx=rx, sw=1)
        if tone != "plain":
            self.rect(x, y, w, h, fill="none", stroke=TONES[tone]["stroke"], rx=rx, sw=1.3)

    def _barred(self, x, y, w, h, rx, col, t):
        """A card whose top edge is a coloured bar that follows the rounded corners."""
        self.add(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{rx:g}" fill="{col}"/>')
        self.add(f'<path d="M{x:g},{y + t:g} H{x + w:g} V{y + h - rx:g} a{rx:g},{rx:g} 0 0 1 {-rx:g},{rx:g} H{x + rx:g} '
                 f'a{rx:g},{rx:g} 0 0 1 {-rx:g},{-rx:g} Z" fill="{PAPER}"/>')

    def _icon(self, cx, cy, tone, kind="grid", hero=False):
        """A round icon: a 2x2 grid for a component, stacked rows for a registry."""
        if hero:
            fill, ink = "#FFFFFF", "#7C3AED"
        elif tone == "plain":
            fill, ink = "#2A2A36", "#B9B9C6"
        else:
            fill, ink = TONES[tone]["stroke"], INK
        self.add(f'<circle cx="{cx:g}" cy="{cy:g}" r="11" fill="{fill}"/>')
        if kind == "grid":
            for dx, dy in ((-4.6, -4.6), (.8, -4.6), (-4.6, .8), (.8, .8)):
                self.add(f'<rect x="{cx + dx:g}" y="{cy + dy:g}" width="3.8" height="3.8" rx="1" fill="{ink}"/>')
        else:
            for dy in (-5, -1.3, 2.4):
                self.add(f'<rect x="{cx - 5:g}" y="{cy + dy:g}" width="10" height="2.6" rx="1.3" fill="{ink}"/>')

    # --- components ---------------------------------------------------------
    def node(self, x, y, w, h, title, lines=(), tone="plain", mono=None, badge=None, kind=None, cube=True):
        """A card: tiny capital label, title, body lines, a mono line and a round icon."""
        t = TONES[tone]
        hero = tone == "teal"
        self._frame(x, y, w, h, tone)
        if h >= 60 and cube and w >= 150:
            self._icon(x + w - 24, y + 25, tone, "grid", hero)
        ty = y + 29
        if kind:
            self.caps(x + 16, y + 23, kind, "#D9C7FF" if hero else (t["fg"] if tone != "plain" else TEXT3))
            ty = y + 43
        self.text(x + 16, ty, title, 14, TEXT, 600)
        ty += 19
        for ln in lines:
            for part in wrap(ln, w - 30, 11.5):
                self.text(x + 16, ty, part, 11.5, "#E1D8F5" if hero else TEXT2)
                ty += 16
        if mono:
            for part in ([mono] if isinstance(mono, str) else mono):
                self.text(x + 16, ty + 2, part, 10.5, "#F1E8FF" if hero else (t["fg"] if tone != "plain" else CODE), 500, mono=True)
                ty += 15
        if badge is not None:
            self.badge(x, y, badge, tone if tone != "plain" else "teal")

    def store(self, x, y, w, h, title, lines=(), tone="plain", mono=None):
        """A registry: a card with a coloured bar, a rows icon, its name and faint content rows.
        Returns (left, right, mid_y, top, bottom) of the card, for arrows."""
        t = TONES[tone]
        col = t["stroke"] if tone != "plain" else "#4A4A5A"
        rx = 12
        self._barred(x, y, w, h, rx, col, 5)
        self.add(f'<circle cx="{x + w / 2:g}" cy="{y + 2.5:g}" r="6.5" fill="{col}" stroke="{BG}" stroke-width="2"/>')
        self._icon(x + 24, y + 32, tone if tone != "plain" else "plain", "rows")
        self.text(x + 43, y + 36.5, title, 13.5, TEXT, 600)
        ty = y + 58
        for ln in lines:
            self.text(x + 16, ty, ln, 11.5, TEXT2)
            ty += 16
        if mono:
            self.text(x + 16, ty + 1, mono, 10.5, t["fg"] if tone != "plain" else CODE, 500, mono=True)
            ty += 16
        # faint rows: the repositories it holds
        widths = (.62, .44, .54, .36)
        i = 0
        ty += 2
        while ty + 6 <= y + h - 10 and i < 4:
            self.add(f'<rect x="{x + 16:g}" y="{ty:g}" width="{(w - 32) * widths[i]:g}" height="5" rx="2.5" fill="#262630"/>')
            self.add(f'<rect x="{x + w - 16 - 22:g}" y="{ty:g}" width="22" height="5" rx="2.5" fill="#20202A"/>')
            ty += 13
            i += 1
        return (x - 4, x + w + 4, y + h / 2, y - 8, y + h)

    def group(self, x, y, w, h, title, tone="grey", tab=18):
        """A zone: a darker rounded panel with a pill label on its top edge."""
        t = TONES[tone]
        self.rect(x, y, w, h, fill=PANEL, stroke=LINE, rx=18, sw=1)
        lw = tw(title, 10.5, bold=True) + 26
        if tone == "grey":
            fill, ink = "#262630", "#D4D4DE"
        else:
            fill, ink = t["stroke"], INK
        self.add(f'<rect x="{x + tab:g}" y="{y - 11:g}" width="{lw:g}" height="22" rx="11" fill="{fill}"/>')
        self.text(x + tab + lw / 2, y + 3.8, title, 10.5, ink, 600, "middle")

    def chip(self, x, y, s, tone="grey", mono=True, size=10.5):
        t = TONES[tone]
        w = tw(s, size, mono) + 20
        self.rect(x, y, w, 21, fill=PAPER, stroke=t["stroke"], rx=10.5, sw=1.2)
        self.text(x + w / 2, y + 14.5, s, size, t["fg"], 600, "middle", mono)
        return w

    def note(self, x, y, head, body, w, tone="teal"):
        """A short header with a coloured dot over a wrapped sentence. Returns the y after it."""
        self.add(f'<line x1="{x:g}" y1="{y - 15:g}" x2="{x + w:g}" y2="{y - 15:g}" stroke="{LINE}" stroke-width="1"/>')
        self.dot(x + 4, y + .5, tone, 4)
        self.text(x + 15, y + 5, head, 12.5, TEXT, 600)
        yy = y + 24
        for ln in wrap(body, w, 11.5):
            self.text(x, yy, ln, 11.5, TEXT2)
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
            f"<style>.s{{font-family:{SANS}}}.m{{font-family:{MONO}}}</style>",
            '<linearGradient id="hero" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#7C3AED"/>'
            '<stop offset=".55" stop-color="#5B2BB5"/><stop offset="1" stop-color="#2E1F5E"/></linearGradient>',
            '<filter id="glow" x="-30%" y="-40%" width="160%" height="190%"><feGaussianBlur stdDeviation="14"/></filter>',
        ]
        for mid, col in sorted(self.markers.items()):
            o.append(f'<marker id="{mid}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" '
                     f'orient="auto-start-reverse"><path d="M1.5,1.5 L8.5,5 L1.5,8.5" fill="none" stroke="{col}" '
                     f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></marker>')
        o.append("</defs>")
        o.append(f'<rect width="{W}" height="{h}" rx="16" fill="{BG}"/>')
        # header: a cyan pill, a quiet label, the title and one line under it
        o.append(f'<rect x="40" y="28" width="72" height="22" rx="11" fill="{CYAN}"/>')
        o.append(f'<text class="s" x="76" y="43" font-size="10.5" font-weight="600" fill="{INK}" text-anchor="middle">Figure {fig:02d}</text>')
        o.append(f'<text class="s" x="124" y="43.5" font-size="12" fill="{TEXT3}">{escape(self.eyebrow)}</text>')
        o.append(f'<text class="s" x="40" y="83" font-size="23" font-weight="600" fill="{TEXT}">{escape(self.title)}</text>')
        o.append(f'<text class="s" x="40" y="106" font-size="12.5" fill="{TEXT2}">{escape(self.subtitle)}</text>')
        o.append(f'<line x1="40" y1="122" x2="{W - 40}" y2="122" stroke="{LINE}" stroke-width="1"/>')
        # mark: a tiny node graph
        mx = W - 76
        o.append(f'<path d="M{mx},{58} L{mx + 22},{44} M{mx + 22},{44} L{mx + 40},{60}" stroke="{PURPLE}" stroke-width="1.6" fill="none"/>')
        o.append(f'<circle cx="{mx + 22}" cy="44" r="7" fill="{BG}" stroke="{CYAN}" stroke-width="2.2"/>')
        o.append(f'<circle cx="{mx}" cy="58" r="4.5" fill="{PURPLE}"/><circle cx="{mx + 40}" cy="60" r="4.5" fill="{PURPLE}"/>')
        o.extend(self.el)
        o.append("</svg>")
        return "\n".join(o) + "\n"


def legend(d, y, items):
    """A row of colour keys along the bottom: (tone, text)."""
    x = 40
    for tone, s in items:
        d.dot(x + 4, y - 4, tone, 4.5)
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
        d._frame(x, y, w, h, tone)
        d.badge(x + 22, y + 24, i + 1, tone if tone != "plain" else "teal", 10)
        d.text(x + 41, y + 29, title, 14, TEXT, 700)
        ty = y + 52
        for ln in wrap(body, w - 24, 11):
            d.text(x + 14, ty, ln, 11, "#E1D8F5" if tone == "teal" else TEXT2)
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
