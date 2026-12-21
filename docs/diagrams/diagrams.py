#!/usr/bin/env python3
"""Draws every diagram in docs/diagrams/ as a standalone SVG.

    python3 docs/diagrams/diagrams.py        (or: make diagrams)

Standard library only. The output is plain SVG with no scripts, no external
fonts and no CSS variables, and it carries its own dark background, so it
renders the same on GitHub in light and dark mode, in a browser and in a PDF.

One visual system for all diagrams: glass cards on a near-black canvas. Every
surface is a soft gradient with a light top edge. Purple, with a glow, marks
the main path; cyan is the backup path, blue is sync and success, pink is
failure. Thin rounded connectors carry pill tags.

Diagrams are written on a 1040-wide grid and scaled by SX and SY when drawn,
so there is air around every card. The script checks its own layout: it
prints a warning when a tag or a card overlaps a card, when a connector runs
through a card, and when text does not fit its card.
"""
import os
import sys
from xml.sax.saxutils import escape

W = 1040                      # width of the layout grid
SX, SY, FS = 1.16, 1.26, 1.1  # horizontal and vertical spread, font scale
SANS = "Poppins, 'SF Pro Rounded', 'Nunito Sans', Inter, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
MONO = "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, 'DejaVu Sans Mono', monospace"

BG, PANEL, PAPER, CARD = "#09090E", "#101016", "#1A1A22", "#14141A"
PURPLE, CYAN, BLUE, PINK, GREY = "#B197FC", "#5CCFE6", "#86A3FF", "#FF7A9C", "#4A4A5A"
LINE, LINE2 = "#22222C", "#30303C"
TEXT, TEXT2, TEXT3 = "#F5F5FA", "#A9A9B8", "#737383"
CODE = "#8EE3F2"
INK = "#0B0B12"     # text on a filled accent
# Tone names describe the role; "teal" is the main path and is drawn as the glowing purple card.
TONES = {
    "plain":  dict(fg=TEXT,      stroke=GREY,   fill=PAPER),
    "teal":   dict(fg="#CDBBFF", stroke=PURPLE, fill=PAPER),   # main path
    "violet": dict(fg="#8EE3F2", stroke=CYAN,   fill=PAPER),   # backup path
    "green":  dict(fg="#B4C6FF", stroke=BLUE,   fill=PAPER),   # success, sync
    "red":    dict(fg="#FFA3B8", stroke=PINK,   fill=PAPER),   # failure
    "grey":   dict(fg=TEXT2,     stroke="#8A8A99", fill=PAPER),
}
# light and deep ends of each accent gradient
GRADS = {
    "teal":   ("#CBB8FF", "#8E6CF0"),
    "violet": ("#9BE8F5", "#3FB5D3"),
    "green":  ("#B4C6FF", "#6C8CFF"),
    "red":    ("#FFB1C3", "#F0527A"),
    "grey":   ("#3A3A47", "#272731"),
    "plain":  ("#565666", "#3A3A47"),
}
FIG = {}


def tw(s, size=13, mono=False, bold=False):
    """Estimated text width in px as drawn. Errs on the wide side."""
    size *= FS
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


def rounded(pts, r=12):
    """An SVG path through pts with rounded corners."""
    d = [f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"]
    for i in range(1, len(pts) - 1):
        (x0, y0), (x1, y1), (x2, y2) = pts[i - 1], pts[i], pts[i + 1]
        l1 = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** .5
        l2 = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** .5
        rr = min(r, l1 / 2, l2 / 2)
        if rr < 1:
            d.append(f"L{x1:.1f},{y1:.1f}")
            continue
        ax, ay = x1 - (x1 - x0) / l1 * rr, y1 - (y1 - y0) / l1 * rr
        bx, by = x1 + (x2 - x1) / l2 * rr, y1 + (y2 - y1) / l2 * rr
        d.append(f"L{ax:.1f},{ay:.1f} Q{x1:.1f},{y1:.1f} {bx:.1f},{by:.1f}")
    d.append(f"L{pts[-1][0]:.1f},{pts[-1][1]:.1f}")
    return " ".join(d)


def _hit(a, b, pad=0):
    return a[0] < b[2] + pad and b[0] < a[2] + pad and a[1] < b[3] + pad and b[1] < a[3] + pad


def _seg_hits(p, q, box):
    """True if the straight segment p-q (horizontal or vertical) crosses the inside of box."""
    x0, y0, x1, y1 = box[0] + 3, box[1] + 3, box[2] - 3, box[3] - 3
    ax, bx = sorted((p[0], q[0]))
    ay, by = sorted((p[1], q[1]))
    return ax < x1 and bx > x0 and ay < y1 and by > y0


class Doc:
    def __init__(self, name, eyebrow, title, subtitle, h):
        self.name, self.eyebrow, self.title, self.subtitle, self.h = name, eyebrow, title, subtitle, h
        self.el, self.markers = [], {}
        self.cards, self.tags, self.wires, self.warnings = [], [], [], []

    # grid to pixels
    @staticmethod
    def X(v):
        return v * SX

    @staticmethod
    def Y(v):
        return v * SY

    def add(self, s):
        self.el.append(s)

    # --- raw primitives (pixels) -----------------------------------------------
    def _rect(self, x, y, w, h, fill=PAPER, stroke=LINE2, rx=10, sw=1, extra=""):
        st = f' stroke="{stroke}" stroke-width="{sw:g}"' if stroke else ""
        self.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx:g}" fill="{fill}"{st}{extra}/>')

    def _text(self, x, y, s, size=13, fill=TEXT, weight=400, anchor="start", mono=False, spacing=None):
        cls = "m" if mono else "s"
        extra = f' text-anchor="{anchor}"' if anchor != "start" else ""
        if weight != 400:
            extra += f' font-weight="{min(weight, 600) if not mono else weight}"'
        if spacing:
            extra += f' letter-spacing="{spacing:g}"'
        self.add(f'<text class="{cls}" x="{x:.1f}" y="{y:.1f}" font-size="{size * FS:.2f}" fill="{fill}"{extra}>{escape(s)}</text>')

    def _tag(self, cx, cy, s, tone="grey", size=10):
        """A pill tag centred on (cx, cy)."""
        w, h = tw(s, size, bold=True) + 22, 22
        x0 = cx - w / 2
        ink = "#DADAE4" if tone == "grey" else INK
        edge = ' stroke="#FFFFFF" stroke-opacity=".10" stroke-width="1"' if tone == "grey" else ""
        self.add(f'<rect x="{x0:.1f}" y="{cy - h / 2:.1f}" width="{w:.1f}" height="{h}" rx="{h / 2}" fill="url(#g-{tone})"{edge}/>')
        self._text(cx, cy + size * FS * .36, s, size, ink, 600, "middle")
        self.tags.append((s, (x0, cy - h / 2, x0 + w, cy + h / 2)))

    def _card(self, x, y, w, h, tone, name=None):
        """A glass card. The main path glows purple; other tones are tinted with their colour."""
        rx = min(14, h / 3)
        geo = f'x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx:g}"'
        if tone == "teal":
            self.add(f'<rect x="{x + 8:.1f}" y="{y + 12:.1f}" width="{w - 16:.1f}" height="{h - 6:.1f}" rx="{rx:g}" '
                     f'fill="#8E6CF0" opacity=".45" filter="url(#glow)"/>')
            self.add(f'<rect {geo} fill="url(#hero)"/>')
            self.add(f'<rect {geo} fill="url(#sheen)" stroke="url(#edge)" stroke-width="1.2"/>')
        else:
            if tone != "plain":
                self.add(f'<rect x="{x + 10:.1f}" y="{y + 14:.1f}" width="{w - 20:.1f}" height="{h - 10:.1f}" rx="{rx:g}" '
                         f'fill="{TONES[tone]["stroke"]}" opacity=".16" filter="url(#glow)"/>')
            self.add(f'<rect {geo} fill="url(#glass)"/>')
            if tone != "plain":
                self.add(f'<rect {geo} fill="url(#t-{tone})" stroke="url(#e-{tone})" stroke-width="1.2"/>')
            else:
                self.add(f'<rect {geo} fill="url(#sheen2)" stroke="url(#edge2)" stroke-width="1"/>')
        if name is not None:
            self.cards.append((name, (x, y, x + w, y + h)))

    def _icon(self, cx, cy, tone, kind="grid", hero=False):
        """A round icon: a 2x2 grid for a component, stacked rows for a registry."""
        if hero:
            fill, ink = "#FFFFFF", "#7C55E8"
        elif tone == "plain":
            fill, ink = "url(#g-grey)", "#C3C3D0"
        else:
            fill, ink = f"url(#g-{tone})", INK
        self.add(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="12" fill="{fill}"/>')
        if kind == "grid":
            for dx, dy in ((-5, -5), (.9, -5), (-5, .9), (.9, .9)):
                self.add(f'<rect x="{cx + dx:.1f}" y="{cy + dy:.1f}" width="4.1" height="4.1" rx="1.1" fill="{ink}"/>')
        else:
            for dy in (-5.4, -1.4, 2.6):
                self.add(f'<rect x="{cx - 5.5:.1f}" y="{cy + dy:.1f}" width="11" height="2.8" rx="1.4" fill="{ink}"/>')

    def _fits(self, name, bottom, limit, widest, room):
        if bottom > limit + .5:
            self.warnings.append(f"text runs {bottom - limit:.0f}px below the card '{name}'")
        if widest > room + .5:
            self.warnings.append(f"text is {widest - room:.0f}px too wide for the card '{name}'")

    # --- public, on the layout grid --------------------------------------------
    def rect(self, x, y, w, h, fill=PAPER, stroke=LINE2, rx=10, sw=1, dash=None):
        self._rect(self.X(x), self.Y(y), w * SX, h * SY, fill, stroke, rx, sw)

    def text(self, x, y, s, size=13, fill=TEXT, weight=400, anchor="start", mono=False, spacing=None, cls=None):
        self._text(self.X(x), self.Y(y), s, size, fill, weight, anchor, mono, spacing)

    def caps(self, x, y, s, fill=None, size=9, anchor="start"):
        """A tiny spaced capital label."""
        self._text(self.X(x), self.Y(y), s.upper(), size - .5, fill or TEXT3, 500, anchor, spacing=1.1)

    def badge(self, cx, cy, n, tone="teal", r=11):
        """A filled circle with a number."""
        cx, cy = self.X(cx), self.Y(cy)
        t = tone if tone != "plain" else "grey"
        self.add(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:g}" fill="url(#g-{t})"/>')
        self._text(cx, cy + r * .36, str(int(n)), r / FS, TEXT if tone == "plain" else INK, 600, "middle")

    def dot(self, cx, cy, tone="teal", r=3.5):
        self.add(f'<circle cx="{self.X(cx):.1f}" cy="{self.Y(cy):.1f}" r="{r:g}" fill="url(#g-{tone})"/>')

    def _frame(self, x, y, w, h, tone, name=None):
        self._card(self.X(x), self.Y(y), w * SX, h * SY, tone, name or f"card at {x:g},{y:g}")

    def titled(self, x, y, w, h, title, tone="plain", size=13.5):
        """A card that holds one centred title."""
        x, y, w, h = self.X(x), self.Y(y), w * SX, h * SY
        self._card(x, y, w, h, tone, title)
        self._text(x + w / 2, y + h / 2 + size * FS * .36, title, size, TEXT, 600, "middle")
        self._fits(title, 0, 1, tw(title, size, bold=True), w - 24)

    def arrow(self, pts, tone="grey", dash=False, sw=1.6, label=None, lpos=None, lanchor="middle", both=False):
        """A connector with rounded corners. Its tag is placed on the longest clear stretch of the line."""
        pts = [(self.X(x), self.Y(y)) for x, y in pts]
        col = TONES[tone]["stroke"]
        mid = f"a-{tone}"
        self.markers[mid] = col
        d = ' stroke-dasharray="3 6"' if dash else ""
        ms = f' marker-start="url(#{mid})"' if both else ""
        self.add(f'<path d="{rounded(pts)}" fill="none" stroke="{col}" stroke-width="{sw:g}" '
                 f'stroke-linejoin="round" stroke-linecap="round"{d} marker-end="url(#{mid})"{ms}/>')
        segs = [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
        length = sum(((q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2) ** .5 for p, q in segs)
        if not both and length >= 34:
            x0, y0 = pts[0]
            self.add(f'<circle cx="{x0:.1f}" cy="{y0:.1f}" r="3.6" fill="{BG}" stroke="{col}" stroke-width="1.6"/>')
        self.wires.append((label or "connector", pts))
        if label:
            self._place_tag(label, tone, segs)

    def _place_tag(self, label, tone, segs):
        lw, lh = tw(label, 10, bold=True) + 22, 22
        cands = []
        for i, (p, q) in enumerate(segs):
            ln = abs(q[0] - p[0]) + abs(q[1] - p[1])
            head = 20 if i == len(segs) - 1 else 0          # keep clear of the arrow head
            tail = 12 if i == 0 else 0                      # and of the start ring
            horiz = abs(q[1] - p[1]) < 1
            need = (lw if horiz else lh) + head + tail + 16
            # centre of the free part of the segment
            f0, f1 = tail / max(ln, 1), 1 - head / max(ln, 1)
            t = (f0 + f1) / 2
            cx, cy = p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t
            cands.append((ln >= need, ln, cx, cy))
        cands.sort(key=lambda c: (not c[0], -c[1]))
        best = None
        for fits, ln, cx, cy in cands:
            box = (cx - lw / 2, cy - lh / 2, cx + lw / 2, cy + lh / 2)
            clear = not any(_hit(box, c[1], 4) for c in self.cards) and not any(_hit(box, t[1], 4) for t in self.tags)
            if fits and clear:
                best = (cx, cy)
                break
        if best is None:
            fits, ln, cx, cy = cands[0]
            best = (cx, cy)
            if not fits:
                self.warnings.append(f"tag '{label}' is longer than the line it sits on")
        self._tag(best[0], best[1], label, tone)

    def label(self, x, y, s, tone="grey", anchor="middle", size=10):
        self._tag(self.X(x), self.Y(y), s, tone, size)

    # --- components ---------------------------------------------------------
    def node(self, x, y, w, h, title, lines=(), tone="plain", mono=None, badge=None, kind=None, cube=True):
        """A card: tiny capital label, title, body lines, a mono line and a round icon."""
        gx, gy = x, y
        x, y, w, h = self.X(x), self.Y(y), w * SX, h * SY
        t = TONES[tone]
        hero = tone == "teal"
        self._card(x, y, w, h, tone, title)
        pad = 20
        icon = h >= 76 and cube and w >= 176
        if icon:
            self._icon(x + w - 30, y + 30, tone, "grid", hero)
        widest = 0
        if not kind and not lines and not mono:
            self._text(x + pad, y + h / 2 + 14 * FS * .36, title, 14, TEXT, 600)
            self._fits(title, 0, 1, tw(title, 14, bold=True), w - 2 * pad)
            return
        ty = y + 36
        if kind:
            self.caps(gx + pad / SX, (y + 33) / SY, kind, "#DCCBFF" if hero else (t["fg"] if tone != "plain" else TEXT3))
            widest = max(widest, tw(kind.upper(), 8.5) * 1.22 + (30 if icon else 0))
            ty = y + 58
        self._text(x + pad, ty, title, 14, TEXT, 600)
        widest = max(widest, tw(title, 14, bold=True) + (30 if icon and not kind else 0))
        ty += 22
        for ln in lines:
            for part in wrap(ln, w - 2 * pad, 11.5):
                self._text(x + pad, ty, part, 11.5, "#E6DEF8" if hero else TEXT2)
                widest = max(widest, tw(part, 11.5))
                ty += 18
        if mono:
            ty += 2
            for part in ([mono] if isinstance(mono, str) else mono):
                self._text(x + pad, ty, part, 10.5, "#F3ECFF" if hero else (t["fg"] if tone != "plain" else CODE), 500, mono=True)
                widest = max(widest, tw(part, 10.5, mono=True))
                ty += 17
        self._fits(title, ty - 18 + 4, y + h - 12, widest, w - 2 * pad)
        if badge is not None:
            self.badge(gx, gy, badge, tone if tone != "plain" else "teal")

    def store(self, x, y, w, h, title, lines=(), tone="plain", mono=None):
        """A registry: a glass card with a coloured bar, a rows icon, its name and faint content rows.
        Returns (left, right, mid_y, top, bottom) on the layout grid, for arrows."""
        x, y, w, h = self.X(x), self.Y(y), w * SX, h * SY
        t = TONES[tone]
        rx, bar, pad = 14, 6, 20
        geo = f'x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}"'
        body = (f'M{x:.1f},{y + bar:.1f} H{x + w:.1f} V{y + h - rx:.1f} a{rx},{rx} 0 0 1 {-rx},{rx} H{x + rx:.1f} '
                f'a{rx},{rx} 0 0 1 {-rx},{-rx} Z')
        if tone != "plain":
            self.add(f'<rect x="{x + 10:.1f}" y="{y + 14:.1f}" width="{w - 20:.1f}" height="{h - 10:.1f}" rx="{rx}" '
                     f'fill="{t["stroke"]}" opacity=".16" filter="url(#glow)"/>')
        self.add(f'<rect {geo} fill="url(#b-{tone})"/>')
        self.add(f'<path d="{body}" fill="url(#glass)"/>')
        self.add(f'<path d="{body}" fill="url(#{"t-" + tone if tone != "plain" else "sheen2"})"/>')
        self.add(f'<rect {geo} fill="none" stroke="url(#edge2)" stroke-width="1"/>')
        self.add(f'<circle cx="{x + w / 2:.1f}" cy="{y + bar / 2:.1f}" r="7" fill="url(#g-{tone})" stroke="{BG}" stroke-width="2.2"/>')
        self.cards.append((title, (x, y - 7, x + w, y + h)))
        self._icon(x + pad + 12, y + 40, tone, "rows")
        self._text(x + pad + 34, y + 45, title, 13.5, TEXT, 600)
        widest = tw(title, 13.5, bold=True) + 34
        ty = y + 72
        for ln in lines:
            self._text(x + pad, ty, ln, 11.5, TEXT2)
            widest = max(widest, tw(ln, 11.5))
            ty += 18
        if mono:
            self._text(x + pad, ty + 1, mono, 10.5, t["fg"] if tone != "plain" else CODE, 500, mono=True)
            widest = max(widest, tw(mono, 10.5, mono=True))
            ty += 18
        self._fits(title, ty - 18 + 4, y + h - 12, widest, w - 2 * pad)
        widths = (.62, .44, .54, .36)
        i = 0
        ty += 2
        while ty + 6 <= y + h - 16 and i < 4:        # faint rows: the repositories it holds
            self.add(f'<rect x="{x + pad:.1f}" y="{ty:.1f}" width="{(w - 2 * pad) * widths[i]:.1f}" height="5" rx="2.5" fill="#FFFFFF" opacity=".07"/>')
            self.add(f'<rect x="{x + w - pad - 24:.1f}" y="{ty:.1f}" width="24" height="5" rx="2.5" fill="#FFFFFF" opacity=".045"/>')
            ty += 14
            i += 1
        return ((x - 6) / SX, (x + w + 6) / SX, (y + h / 2) / SY, (y - 12) / SY, (y + h + 4) / SY)

    def group(self, x, y, w, h, title, tone="grey", tab=18):
        """A zone: a darker glass panel with a pill label on its top edge."""
        x, y, w, h = self.X(x), self.Y(y), w * SX, h * SY
        self.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="22" fill="url(#panel)" '
                 f'stroke="url(#edge2)" stroke-width="1"/>')
        lw = tw(title, 10.5, bold=True) + 28
        ink = "#DADAE4" if tone == "grey" else INK
        edge = ' stroke="#FFFFFF" stroke-opacity=".10" stroke-width="1"' if tone == "grey" else ""
        tx = x + tab * SX
        self.add(f'<rect x="{tx:.1f}" y="{y - 12:.1f}" width="{lw:.1f}" height="24" rx="12" fill="url(#g-{tone})"{edge}/>')
        self._text(tx + lw / 2, y + 10.5 * FS * .36, title, 10.5, ink, 600, "middle")
        self.tags.append((title, (tx, y - 12, tx + lw, y + 12)))

    def chip(self, x, y, s, tone="grey", mono=True, size=10.5, text=None):
        """A small outlined pill, with an optional description beside it. Returns its width on the grid."""
        x, y = self.X(x), self.Y(y)
        t = TONES[tone]
        w, h = tw(s, size, mono) + 24, 24
        self.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h}" rx="{h / 2}" fill="url(#t-{tone})" '
                 f'stroke="url(#e-{tone})" stroke-width="1.2"/>')
        self._text(x + w / 2, y + h / 2 + size * FS * .36, s, size, t["fg"], 600, "middle", mono)
        if text:
            self._text(x + w + 12, y + h / 2 + 11 * FS * .36, text, 11, TEXT2)
        return w / SX

    def note(self, x, y, head, body, w, tone="teal"):
        """A short header with a coloured dot over a wrapped sentence."""
        x, y, w = self.X(x), self.Y(y), w * SX
        self.add(f'<line x1="{x:.1f}" y1="{y - 18:.1f}" x2="{x + w:.1f}" y2="{y - 18:.1f}" stroke="{LINE}" stroke-width="1"/>')
        self.add(f'<circle cx="{x + 5:.1f}" cy="{y + 1:.1f}" r="4.5" fill="url(#g-{tone})"/>')
        self._text(x + 18, y + 12.5 * FS * .36 + 1, head, 12.5, TEXT, 600)
        yy = y + 27
        for ln in wrap(body, w, 11.5):
            self._text(x, yy, ln, 11.5, TEXT2)
            yy += 19

    # --- checks -------------------------------------------------------------
    def check(self):
        out = list(self.warnings)
        for i, (a, ba) in enumerate(self.cards):
            for b, bb in self.cards[i + 1:]:
                if _hit(ba, bb, -1):
                    out.append(f"cards overlap: '{a}' and '{b}'")
        for s, bt in self.tags:
            for c, bc in self.cards:
                if _hit(bt, bc, 2):
                    out.append(f"tag '{s}' overlaps the card '{c}'")
        for i, (a, ba) in enumerate(self.tags):
            for b, bb in self.tags[i + 1:]:
                if _hit(ba, bb, 2):
                    out.append(f"tags overlap: '{a}' and '{b}'")
        for name, pts in self.wires:
            ends = (pts[0], pts[-1])
            for c, bc in self.cards:
                grown = (bc[0] - 8, bc[1] - 8, bc[2] + 8, bc[3] + 8)
                if any(grown[0] <= ex <= grown[2] and grown[1] <= ey <= grown[3] for ex, ey in ends):
                    continue
                if any(_seg_hits(pts[k], pts[k + 1], bc) for k in range(len(pts) - 1)):
                    out.append(f"connector '{name}' runs through the card '{c}'")
            for s, bt in self.tags:
                if s == name:
                    continue
                if any(_seg_hits(pts[k], pts[k + 1], bt) for k in range(len(pts) - 1)):
                    out.append(f"connector '{name}' runs through the tag '{s}'")
        return out

    # --- output -------------------------------------------------------------
    def render(self):
        w, h = round(W * SX), round(self.h * SY)
        m = 40 * SX
        fig = FIG.setdefault(self.name, len(FIG) + 1)
        o = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" '
            f'aria-labelledby="t d">',
            f'<title id="t">{escape(self.title)}</title>',
            f'<desc id="d">{escape(self.subtitle)}</desc>',
            "<defs>",
            f"<style>.s{{font-family:{SANS}}}.m{{font-family:{MONO}}}</style>",
            # surfaces
            '<linearGradient id="glass" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#272732"/>'
            '<stop offset=".5" stop-color="#1B1B24"/><stop offset="1" stop-color="#14141B"/></linearGradient>',
            '<linearGradient id="panel" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#17171F"/>'
            '<stop offset="1" stop-color="#0D0D13"/></linearGradient>',
            '<linearGradient id="hero" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#9B74F5"/>'
            '<stop offset=".5" stop-color="#6C44D8"/><stop offset="1" stop-color="#33215F"/></linearGradient>',
            '<linearGradient id="sheen" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFFFFF" stop-opacity=".20"/>'
            '<stop offset=".55" stop-color="#FFFFFF" stop-opacity="0"/></linearGradient>',
            '<linearGradient id="sheen2" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFFFFF" stop-opacity=".055"/>'
            '<stop offset=".6" stop-color="#FFFFFF" stop-opacity="0"/></linearGradient>',
            '<linearGradient id="edge" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FFFFFF" stop-opacity=".55"/>'
            '<stop offset=".5" stop-color="#FFFFFF" stop-opacity=".10"/><stop offset="1" stop-color="#FFFFFF" stop-opacity=".02"/></linearGradient>',
            '<linearGradient id="edge2" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FFFFFF" stop-opacity=".20"/>'
            '<stop offset=".5" stop-color="#FFFFFF" stop-opacity=".06"/><stop offset="1" stop-color="#FFFFFF" stop-opacity=".02"/></linearGradient>',
            '<radialGradient id="bgA" cx=".08" cy="0" r=".75"><stop offset="0" stop-color="#7C55E8" stop-opacity=".26"/>'
            '<stop offset="1" stop-color="#7C55E8" stop-opacity="0"/></radialGradient>',
            '<radialGradient id="bgB" cx="1" cy="1" r=".7"><stop offset="0" stop-color="#3FB5D3" stop-opacity=".13"/>'
            '<stop offset="1" stop-color="#3FB5D3" stop-opacity="0"/></radialGradient>',
            '<filter id="glow" x="-40%" y="-50%" width="180%" height="220%"><feGaussianBlur stdDeviation="16"/></filter>',
        ]
        for tone, (a, b) in GRADS.items():
            o.append(f'<linearGradient id="g-{tone}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{a}"/>'
                     f'<stop offset="1" stop-color="{b}"/></linearGradient>')
            o.append(f'<linearGradient id="b-{tone}" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{b}"/>'
                     f'<stop offset=".5" stop-color="{a}"/><stop offset="1" stop-color="{b}" stop-opacity=".55"/></linearGradient>')
            o.append(f'<linearGradient id="t-{tone}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{b}" stop-opacity=".30"/>'
                     f'<stop offset=".6" stop-color="{b}" stop-opacity=".07"/><stop offset="1" stop-color="{b}" stop-opacity=".02"/></linearGradient>')
            o.append(f'<linearGradient id="e-{tone}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{a}" stop-opacity=".85"/>'
                     f'<stop offset=".55" stop-color="{b}" stop-opacity=".30"/><stop offset="1" stop-color="{b}" stop-opacity=".08"/></linearGradient>')
        for mid, col in sorted(self.markers.items()):
            o.append(f'<marker id="{mid}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" '
                     f'orient="auto-start-reverse"><path d="M1.5,1.5 L8.5,5 L1.5,8.5" fill="none" stroke="{col}" '
                     f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></marker>')
        o.append("</defs>")
        o.append(f'<rect width="{w}" height="{h}" rx="18" fill="{BG}"/>')
        o.append(f'<rect width="{w}" height="{h}" rx="18" fill="url(#bgA)"/>')
        o.append(f'<rect width="{w}" height="{h}" rx="18" fill="url(#bgB)"/>')
        # header: a gradient pill, a quiet label, the title and one line under it
        o.append(f'<rect x="{m:.1f}" y="34" width="80" height="24" rx="12" fill="url(#g-violet)"/>')
        o.append(f'<text class="s" x="{m + 40:.1f}" y="50.3" font-size="11.5" font-weight="600" fill="{INK}" text-anchor="middle">Figure {fig:02d}</text>')
        o.append(f'<text class="s" x="{m + 94:.1f}" y="50.6" font-size="13" fill="{TEXT3}">{escape(self.eyebrow)}</text>')
        o.append(f'<text class="s" x="{m:.1f}" y="98" font-size="27" font-weight="600" fill="{TEXT}">{escape(self.title)}</text>')
        o.append(f'<text class="s" x="{m:.1f}" y="126" font-size="14" fill="{TEXT2}">{escape(self.subtitle)}</text>')
        o.append(f'<line x1="{m:.1f}" y1="{122 * SY:.1f}" x2="{w - m:.1f}" y2="{122 * SY:.1f}" stroke="#FFFFFF" stroke-opacity=".08" stroke-width="1"/>')
        # mark: a tiny node graph
        mx = w - m - 44
        o.append(f'<path d="M{mx:.1f},68 L{mx + 22:.1f},50 L{mx + 44:.1f},70" stroke="url(#g-teal)" stroke-width="1.8" fill="none" stroke-linejoin="round"/>')
        o.append(f'<circle cx="{mx + 22:.1f}" cy="50" r="8" fill="{BG}" stroke="url(#g-violet)" stroke-width="2.4"/>')
        o.append(f'<circle cx="{mx:.1f}" cy="68" r="5" fill="url(#g-teal)"/><circle cx="{mx + 44:.1f}" cy="70" r="5" fill="url(#g-teal)"/>')
        o.extend(self.el)
        o.append("</svg>")
        return "\n".join(o) + "\n"


def legend(d, y, items):
    """A row of colour keys along the bottom: (tone, text)."""
    x = 40
    for tone, s in items:
        d.dot(x + 4, y - 4, tone, 4.5)
        d.text(x + 15, y, s, 11, TEXT2)
        x += (18 + tw(s, 11) + 30) / SX


def steps(d, y, items, x0=40, x1=W - 40, h=96, gap=22, tone_of=None):
    """A chain of numbered step cards joined by arrows. items: (title, body)."""
    n = len(items)
    w = (x1 - x0 - gap * (n - 1)) / n
    for i, (title, body) in enumerate(items):
        x = x0 + i * (w + gap)
        tone = tone_of(i) if tone_of else "plain"
        t = TONES[tone]
        d._frame(x, y, w, h, tone, title)
        d.badge(x + 22, y + 24, i + 1, tone if tone != "plain" else "teal", 10)
        d.text(x + 41, y + 29, title, 14, TEXT, 700)
        ty = y + 52
        for ln in wrap(body, w * SX - 34, 11):
            d.text(x + 14, ty, ln, 11, "#E6DEF8" if tone == "teal" else TEXT2)
            ty += 14
        if i < n - 1:
            d.arrow([(x + w + 3, y + h / 2), (x + w + gap - 3, y + h / 2)], "grey")


# =============================================================================
# The diagrams
# =============================================================================

def sync():
    d = Doc("sync", "Registry sync", "Keep the backup registry holding the same images",
            "One way, adds only. Digests are preserved, so a node can pull the same image from either registry.", 580)
    a = d.store(40, 186, 190, 124, "Main registry", ["the source"], "teal", "the authority")
    d.node(370, 178, 280, 140, "quay-registry-sync", ["Compares both registries,", "then copies what the backup",
                                                      "is missing, digests preserved."], tone="green", kind="CronJob, weekly or by hand",
           mono=["skopeo copy --all"])
    b = d.store(810, 186, 190, 124, "Backup registry", ["the destination"], "violet", "never deleted from")
    d.node(370, 384, 280, 84, "Organisation list", ["from --orgs, or read from a", "quay-virtual-repos config"], kind=None)
    d.arrow([(a[1], a[2]), (368, a[2])], "teal", label="reads", sw=1.7)
    d.arrow([(650, b[2]), (b[0], b[2])], "green", label="adds missing tags", sw=1.8)
    d.arrow([(510, 384), (510, 320)], "grey")
    d.caps(40, 498, "Exit codes", TEXT3, 9.5)
    codes = [("exit 0", "in sync", "green"), ("exit 1", "run failed", "red"), ("exit 2", "compare found differences", "violet"),
             ("exit 3", "differences remain: flagged, never replaced", "red")]
    for i, (code, s, tone) in enumerate(codes):
        d.chip(40 if i % 2 == 0 else 440, 512 + (i // 2) * 28, code, tone, text=s)
    return d


def publish():
    d = Doc("publish", "Proxy config", "The proxy config travels with the images",
            "Pushed only after a clean sync, so a second proxy never learns of an organisation before its images arrive.", 600)
    d.node(40, 178, 230, 140, "First proxy config", ["The config.json of the proxy", "in front of the main registry."],
           tone="teal", kind="--proxy-config", mono=["virtualRepos"])
    d.node(370, 178, 280, 140, "quay-registry-sync", ["After a clean sync, packs", "config.json as a one-file image", "and pushes it."],
           tone="green", kind="--publish-proxy-config", mono=["org/repository:tag"])
    b = d.store(790, 186, 210, 124, "Backup registry", ["holds the config image"], "violet", "replaced when changed")
    d.node(790, 384, 210, 116, "Second proxy", ["A job beside it reads the", "image back and keeps only", "virtualRepos."],
           kind="in front of the backup")
    d.arrow([(272, 248), (368, 248)], "teal", label="reads", sw=1.7)
    d.arrow([(650, b[2]), (b[0], b[2])], "green", label="pushes", sw=1.8)
    d.arrow([(895, b[4]), (895, 382)], "violet", label="reads back", sw=1.7)
    d.note(40, 400, "One file, one layer",
           "The image holds exactly one file, config.json. It is built the same way every time, so its digest "
           "changes only when the file changes, and an unchanged config is not pushed again.", 560, "green")
    d.caps(40, 516, "When it is published", TEXT3, 9.5)
    rules = [("clean sync", "published, or already there", "green"), ("incomplete", "not published: images of its orgs left over or failed", "red"),
             ("compare", "nothing is pushed; reported as a difference", "violet"), ("push failed", "the run ends with exit 1", "red")]
    for i, (code, s, tone) in enumerate(rules):
        d.chip(40 if i % 2 == 0 else 440, 530 + (i // 2) * 28, code, tone, text=s)
    return d


ALL = [sync, publish]

if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    bad = 0
    for fn in ALL:
        doc = fn()
        path = os.path.join(here, doc.name + ".svg")
        with open(path, "w", encoding="utf-8") as f:
            f.write(doc.render())
        print("wrote", os.path.relpath(path))
        for w in doc.check():
            bad += 1
            print(f"  layout: {doc.name}: {w}", file=sys.stderr)
    if bad:
        sys.exit(f"{bad} layout problem(s)")
