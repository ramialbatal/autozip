"""Draws the README images in docs/. Each one carries GitHub's light and dark colours, and shows the dark ones
when the viewer prefers dark: one plain image, which every GitHub app shows (some skip <picture>).

  python3 docs/make_images.py

The two charts come from results.tsv, so research.sh redraws them after every round.
The reference encoders' numbers come from docs/calibrate.py, measured once before round 1.
"""
import math
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
import bench  # noqa: E402  (for the levels and their budgets)

FILES = len((HERE.parent / 'data' / 'dev' / 'SHA256SUMS').read_text().splitlines())  # the practice files
FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
THEMES = {  # GitHub's own text and border colours, plus one accent: violet for autozip, grey for the rest
    'light': dict(ink='#1f2328', ink2='#59636e', line='#d1d9e0', accent='#8250df', tint='#fbefff', other='#afb8c1',
                  box='#f6f8fa', card='#ffffff', on_accent='#ffffff'),
    'dark': dict(ink='#e6edf3', ink2='#9198a1', line='#3d444d', accent='#a371f7', tint='#a371f726', other='#6e7681',
                 box='#151b23', card='#0d1117', on_accent='#0d1117'),
}
REFERENCES = [  # name, time for data/dev in zip -9's times, mean % smaller than zip -9, label (dx, dy, side)
    ('zip -9', 1.0, 0.0, (0, 22, 'middle')),
    ('libdeflate -6', 0.82, 0.995, (12, 5, 'start')),
    ('libdeflate -12', 1.43, 6.011, (12, 5, 'start')),
    ('zopfli (Google)', 11.44, 6.245, (-12, -10, 'end')),
]


def log_rows():
    """results.tsv as (score or None, status, per-level savings, per-level times in zip -9's) rows, in order."""
    rows = []
    for line in (HERE.parent / 'results.tsv').read_text().splitlines()[1:]:
        r = line.split('\t')
        if len(r) == 10:
            score = float(r[1]) if r[1] else None
            rows.append((score, r[8], [float(v) if v else None for v in r[2:5]], [float(v) if v else None for v in r[5:8]]))
    return rows


def nice_ticks(lo, hi, count=6):
    """Round tick values from lo to hi, at most count of them."""
    step = next(s * 10 ** e for e in range(-1, 9) for s in (1, 2, 5) if (hi - lo) / (s * 10 ** e) <= count)
    return [round(k * step, 6) for k in range(math.floor(lo / step), math.ceil(hi / step) + 1)]


def svg(w, h, body, label):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'font-family="{FONT}" role="img" aria-label="{label}">\n' + '\n'.join(body) + '\n</svg>\n')


def themed(w, h, body, label):
    """An image drawn in the light colours, on its own background, with a style that swaps in the dark colours.
    The style matches the colour attributes themselves, since CSS overrides them, so nothing else needs marking."""
    light, dark = THEMES['light'], THEMES['dark']
    swaps = {f'[{a}="{light[k]}"]{{{a}:{dark[k]}}}' for k in light for a in ('fill', 'stroke') if light[k] != dark[k]}
    style = f'<style>@media (prefers-color-scheme: dark) {{ {" ".join(sorted(swaps))} }}</style>'
    return svg(w, h, [style, f'<rect width="{w}" height="{h}" rx="12" fill="{light["card"]}"/>'] + body, label)


def number(x, y, n, t):  # a step number in a filled circle
    return (f'<circle cx="{x}" cy="{y}" r="12" fill="{t["accent"]}"/>'
            f'<text x="{x}" y="{y + 4.5}" text-anchor="middle" font-size="13" font-weight="700" fill="{t["on_accent"]}">{n}</text>')


def arrow_defs(t):
    return (f'<defs><marker id="tip" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
            f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{t["ink2"]}"/></marker></defs>')


def banner():
    """The wordmark on a dark card, with a zipper arrow from its a to its z: from a to z, smaller."""
    size, base, gap = 140, 196, -3
    advance = {'a': .556, 'u': .611, 't': .333, 'o': .611, 'z': .5, 'i': .278, 'p': .611}  # Helvetica Bold, in em
    xs, x = [], 600 - (sum(advance.values()) * size + gap * 6) / 2  # where each letter lands, roughly, in any font
    for ch in 'autozip':
        xs.append(x)
        x += advance[ch] * size + gap
    a_mid, z_mid = xs[0] + advance['a'] * size * 0.45, xs[4] + advance['z'] * size * 0.55
    body = ['<defs><linearGradient id="teeth" x1="0" y1="0" x2="1" y2="1">'
            '<stop offset="0" stop-color="#e2c5ff"/><stop offset="1" stop-color="#8250df"/></linearGradient>'
            '<linearGradient id="word" x1="0" y1="0" x2="1" y2="0">'
            '<stop offset="0" stop-color="#d2a8ff"/><stop offset="1" stop-color="#a371f7"/></linearGradient></defs>',
            '<rect width="1200" height="360" rx="20" fill="#0d1117"/>',
            f'<text x="600" y="{base}" text-anchor="middle" font-size="{size}" font-weight="800" letter-spacing="{gap}" '
            'fill="#f0f6fc">auto<tspan fill="url(#word)">zip</tspan></text>']

    def along(t):  # a smile from under the a up to under the z
        return a_mid + (z_mid - a_mid) * t, base + 30 + 30 * 4 * t * (1 - t) - 14 * t

    t, i = 0.02, 0
    while t < 0.9:  # the teeth pack tighter on the way to the z
        (x, y), (x2, y2) = along(t), along(t + 0.01)
        angle = math.atan2(y2 - y, x2 - x)
        off = 4.5 if i % 2 else -4.5  # alternate sides, like interlocked teeth
        x, y = x - math.sin(angle) * off, y + math.cos(angle) * off
        body.append(f'<rect x="{x - 6:.1f}" y="{y - 6:.1f}" width="12" height="12" rx="2.6" fill="url(#teeth)" '
                    f'transform="rotate({math.degrees(angle):.1f} {x:.1f} {y:.1f})"/>')
        t, i = t + 0.075 * (1 - t * 0.75), i + 1
    x, y = along(0.9)
    tip, angle = (x + 16, y - 14), math.radians(-50)  # the arrowhead points up at the z
    head = [(20, 0), (-7, -14), (-7, 14)]
    points = ' '.join(f'{tip[0] + u * math.cos(angle) - v * math.sin(angle):.1f},{tip[1] + u * math.sin(angle) + v * math.cos(angle):.1f}'
                      for u, v in head)
    body.append(f'<polygon points="{points}" fill="#ffffff"/>')
    body.append('<text x="600" y="318" text-anchor="middle" font-size="30" fill="#9198a1">smaller zip files, found by AI agents</text>')
    return svg(1200, 360, body, 'autozip: smaller zip files, found by AI agents')


def progress(t):
    """Every experiment's score, the kept ones in the accent colour, and the best so far as a line."""
    w, h, l, r, top, bottom = 820, 420, 76, 40, 100, 62
    rows = log_rows()
    scored = [(i, row[0], row[1] == 'keep') for i, row in enumerate(rows) if row[0] is not None]
    ticks = nice_ticks(min([0] + [s for _, s, _ in scored]), max([1] + [s for _, s, _ in scored]))
    x_hi = max(10, len(rows) - 1)

    def x(i):
        return l + (w - l - r) * i / x_hi

    def y(v):
        return h - bottom - (h - top - bottom) * (v - ticks[0]) / (ticks[-1] - ticks[0])

    body = [f'<text x="30" y="34" font-size="19" font-weight="700" fill="{t["ink"]}">Every experiment, and the best so far</text>',
            f'<text x="30" y="57" font-size="13.5" fill="{t["ink2"]}">Score: how much smaller than zip -9, '
            f'averaged over the {FILES} practice files and the three levels. Higher is better.</text>']
    for v in ticks:
        body.append(f'<line x1="{l}" x2="{w - r}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="{t["line"]}" stroke-width="0.8"/>')
        body.append(f'<text x="{l - 10}" y="{y(v) + 4:.1f}" text-anchor="end" font-size="12" fill="{t["ink2"]}">{v:g}%</text>')
    for i in nice_ticks(0, x_hi, 8):
        if i <= x_hi:
            body.append(f'<text x="{x(i):.1f}" y="{h - bottom + 20}" text-anchor="middle" font-size="12" fill="{t["ink2"]}">{i:g}</text>')
    body.append(f'<text x="{(l + w - r) / 2:.0f}" y="{h - 20}" text-anchor="middle" font-size="13" fill="{t["ink"]}">'
                'Experiment (0 is v0, zip\'s own algorithm in C)</text>')
    best, path = None, []
    for i, score, kept in scored:
        if kept and (best is None or score >= best):
            path += [(x(i), y(best))] if best is not None else []
            best = score
            path.append((x(i), y(best)))
    if path:
        path.append((x(len(rows) - 1), y(best)))
        body.append(f'<path d="M' + ' L'.join(f'{px:.1f},{py:.1f}' for px, py in path) +
                    f'" fill="none" stroke="{t["accent"]}" stroke-width="2"/>')
    for i, score, kept in sorted(scored, key=lambda e: e[2]):  # kept dots on top
        body.append(f'<circle cx="{x(i):.1f}" cy="{y(score):.1f}" r="{5 if kept else 3.5}" '
                    f'fill="{t["accent"] if kept else t["other"]}" stroke="{t["card"]}" stroke-width="1.5"/>')
    if best is not None:
        body.append(f'<text x="{w - r}" y="{y(best) - 10:.1f}" text-anchor="end" font-size="13.5" font-weight="600" '
                    f'fill="{t["ink"]}">best: {best:.2f}%</text>')
    lx = w - r - 300  # the legend: shape and colour both say which is which
    body.append(f'<circle cx="{lx}" cy="{top - 22}" r="5" fill="{t["accent"]}"/>'
                f'<text x="{lx + 11}" y="{top - 17.5}" font-size="13" fill="{t["ink"]}">kept</text>'
                f'<circle cx="{lx + 64}" cy="{top - 22}" r="3.5" fill="{t["other"]}"/>'
                f'<text x="{lx + 74}" y="{top - 17.5}" font-size="13" fill="{t["ink"]}">not kept</text>'
                f'<line x1="{lx + 150}" x2="{lx + 176}" y1="{top - 22}" y2="{top - 22}" stroke="{t["accent"]}" stroke-width="2"/>'
                f'<text x="{lx + 183}" y="{top - 17.5}" font-size="13" fill="{t["ink"]}">best so far</text>')
    return themed(w, h, body, f'Every experiment and the best score so far: {best:.2f}%' if best is not None else 'No experiments yet')


def text_box(x, y, text, size, anchor):
    """A label's rough box (left, top, right, bottom), at about 0.6 em per character, from its baseline."""
    width = 0.6 * size * len(text)
    left = {'start': x, 'middle': x - width / 2, 'end': x - width}[anchor]
    return left, y - size, left + width, y + 0.3 * size


def overlaps(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def levels(t):
    """The best version's three levels against the reference encoders, with each level's time budget."""
    w, h, l, r, top, bottom = 820, 470, 76, 40, 100, 70
    x_hi = 12
    best = max(((row[0], i, row) for i, row in enumerate(log_rows()) if row[1] == 'keep'), default=None)
    ours = [] if best is None else [(level, sec, sav) for level, sec, sav in zip(bench.LEVELS, best[2][3], best[2][2])]
    y_hi = max([6.5] + [sav + 0.5 for _, _, sav in ours])
    ticks = nice_ticks(min([0] + [sav for _, _, sav in ours]), y_hi, 7)

    def x(s):
        return l + (w - l - r) * s / x_hi

    def y(v):
        return h - bottom - (h - top - bottom) * (v - ticks[0]) / (ticks[-1] - ticks[0])

    zopfli = REFERENCES[3]
    body = [f'<text x="30" y="34" font-size="19" font-weight="700" fill="{t["ink"]}">Three levels, three time budgets</text>',
            f'<text x="30" y="57" font-size="13.5" fill="{t["ink2"]}">All {FILES} practice files, each in its own sandbox, '
            f'timed against zip -9. The goal: beat zopfli at max, in half its time.</text>',
            f'<rect x="{l}" y="{y(ticks[-1]):.1f}" width="{x(bench.BUDGETS["max"]) - l:.1f}" '
            f'height="{y(zopfli[2]) - y(ticks[-1]):.1f}" fill="{t["tint"]}"/>',
            f'<text x="{l + 10}" y="{y(ticks[-1]) + 20:.1f}" font-size="12.5" fill="{t["ink2"]}">goal for max'
            '</text>']
    for v in ticks:
        body.append(f'<line x1="{l}" x2="{w - r}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="{t["line"]}" stroke-width="0.8"/>')
        body.append(f'<text x="{l - 10}" y="{y(v) + 4:.1f}" text-anchor="end" font-size="12" fill="{t["ink2"]}">{v:g}%</text>')
    for s in range(0, x_hi + 1, 2):
        body.append(f'<text x="{x(s):.1f}" y="{h - bottom + 20}" text-anchor="middle" font-size="12" fill="{t["ink2"]}">{s}x</text>' if s else '')
    body.append(f'<text x="{(l + w - r) / 2:.0f}" y="{h - 24}" text-anchor="middle" font-size="13" fill="{t["ink"]}">'
                f'Time for all {FILES} files, in zip -9\'s times</text>')
    body.append(f'<text transform="translate({l - 52} {(top + h - bottom) / 2:.0f}) rotate(-90)" text-anchor="middle" '
                f'font-size="13" fill="{t["ink"]}">Smaller than zip -9 (mean per file)</text>')
    for level in bench.LEVELS:
        bx = x(bench.BUDGETS[level])
        body.append(f'<line x1="{bx:.1f}" x2="{bx:.1f}" y1="{top - 8}" y2="{h - bottom}" stroke="{t["ink2"]}" '
                    f'stroke-width="1.2" stroke-dasharray="5 4"/>')
        body.append(f'<text x="{bx:.1f}" y="{top - 14}" text-anchor="middle" font-size="12" fill="{t["ink2"]}">'
                    f'{level}: {bench.BUDGETS[level]}x</text>')
    taken = []  # the labels placed so far, so ours can move out of their way
    for name, s, v, (dx, dy, side) in REFERENCES:
        body.append(f'<circle cx="{x(s):.1f}" cy="{y(v):.1f}" r="6" fill="none" stroke="{t["other"]}" stroke-width="2.5"/>')
        body.append(f'<text x="{x(s) + dx:.1f}" y="{y(v) + dy:.1f}" text-anchor="{side}" font-size="13" fill="{t["ink"]}">{name}</text>')
        taken.append(text_box(x(s) + dx, y(v) + dy, name, 13, side))
    groups = []  # autozip's levels, one label for levels that sit on top of each other
    for level, s, v in sorted(ours, key=lambda e: e[1]):
        if groups and abs(x(s) - x(groups[-1][-1][1])) < 30 and abs(y(v) - y(groups[-1][-1][2])) < 14:
            groups[-1].append((level, s, v))
        else:
            groups.append([(level, s, v)])
    for group in groups:
        for _, s, v in group:
            body.append(f'<circle cx="{x(s):.1f}" cy="{y(v):.1f}" r="7" fill="{t["accent"]}" stroke="{t["card"]}" stroke-width="1.5"/>')
        mid = (x(group[0][1]) + x(group[-1][1])) / 2
        label = ', '.join(sorted((e[0] for e in group), key=bench.LEVELS.index))
        for ly in (y(max(e[2] for e in group)) - 13, y(min(e[2] for e in group)) + 24):  # above the dots, else below
            box = text_box(mid, ly, label, 13.5, 'middle')
            if not any(overlaps(box, other) for other in taken):
                break
        taken.append(box)
        body.append(f'<text x="{mid:.1f}" y="{ly:.1f}" text-anchor="middle" font-size="13.5" font-weight="600" '
                    f'fill="{t["ink"]}">{label}</text>')
    lx = w - r - 176  # the legend, top right: shape and colour both say which is which
    body.append(f'<circle cx="{lx}" cy="{top - 19}" r="6" fill="{t["accent"]}"/>'
                f'<text x="{lx + 11}" y="{top - 14.5}" font-size="12.5" fill="{t["ink"]}">autozip</text>'
                f'<circle cx="{lx + 75}" cy="{top - 19}" r="5" fill="none" stroke="{t["other"]}" stroke-width="2.2"/>'
                f'<text x="{lx + 86}" y="{top - 14.5}" font-size="12.5" fill="{t["ink"]}">other encoders</text>')
    return themed(w, h, body, 'The best version at its three levels, against zip -9, libdeflate and zopfli')


def round_steps(t):
    """One round of the loop, as four cards and an arrow back to the start."""
    steps = [('Try one idea', 'an AI agent changes', 'the encoder'),
             ('Check it', 'every file must unzip', 'to exactly the original'),
             ('Score it', 'size against zip -9, at', 'three speeds, each timed'),
             ('Keep or undo', 'better: keep it', 'worse: undo, save the idea')]
    cw, ch, gap, x0, y0 = 214, 104, 44, 20, 20
    body = [arrow_defs(t)]
    for i, (title, a, b) in enumerate(steps):
        x = x0 + i * (cw + gap)
        body.append(f'<rect x="{x}" y="{y0}" width="{cw}" height="{ch}" rx="12" fill="{t["tint"]}" stroke="{t["accent"]}" stroke-width="1.5"/>')
        body.append(number(x + 26, y0 + 30, i + 1, t))
        body.append(f'<text x="{x + 46}" y="{y0 + 35}" font-size="16" font-weight="700" fill="{t["ink"]}">{title}</text>')
        body.append(f'<text font-size="13.5" fill="{t["ink2"]}"><tspan x="{x + 18}" y="{y0 + 66}">{a}</tspan>'
                    f'<tspan x="{x + 18}" y="{y0 + 86}">{b}</tspan></text>')
        if i < 3:
            body.append(f'<path d="M{x + cw + 6},{y0 + ch / 2} L{x + cw + gap - 6},{y0 + ch / 2}" stroke="{t["ink2"]}" '
                        f'stroke-width="2" marker-end="url(#tip)"/>')
    right, left, low = x0 + 3 * (cw + gap) + cw / 2, x0 + cw / 2, y0 + ch + 44
    body.append(f'<path d="M{right},{y0 + ch + 6} L{right},{low - 12} Q{right},{low} {right - 12},{low} L{left + 12},{low} '
                f'Q{left},{low} {left},{low - 12} L{left},{y0 + ch + 8}" fill="none" stroke="{t["ink2"]}" stroke-width="2" '
                f'stroke-dasharray="6 5" marker-end="url(#tip)"/>')
    body.append(f'<text x="{(left + right) / 2}" y="{low - 8}" text-anchor="middle" font-size="13.5" fill="{t["ink2"]}">'
                'write it in the notebook, then the next round starts</text>')
    return themed(x0 * 2 + 4 * cw + 3 * gap, low + 16, body, 'One round: try one idea, check it, score it, keep or undo it, then start again')


def pieces(t):
    """Who runs what: the AI's code in throwaway containers, every decision on your computer."""
    body = [arrow_defs(t)]

    def side_box(x, title, sub, card_title, lines):
        body.append(f'<rect x="{x}" y="70" width="230" height="300" rx="14" fill="{t["box"]}" stroke="{t["other"]}" '
                    f'stroke-width="1.5" stroke-dasharray="7 5"/>')
        body.append(f'<text x="{x + 115}" y="102" text-anchor="middle" font-size="17" font-weight="700" fill="{t["ink"]}">{title}</text>')
        body.append(f'<text x="{x + 115}" y="122" text-anchor="middle" font-size="12.5" fill="{t["ink2"]}">{sub}</text>')
        body.append(f'<rect x="{x + 20}" y="140" width="190" height="200" rx="10" fill="{t["card"]}" stroke="{t["line"]}"/>')
        body.append(f'<text x="{x + 115}" y="172" text-anchor="middle" font-size="15" font-weight="700" fill="{t["ink"]}">{card_title}</text>')
        for k, line in enumerate(lines):
            indent = 44
            bullet = '' if line.startswith(' ') else f'<circle cx="{x + 34}" cy="{197.5 + k * 24}" r="2.5" fill="{t["accent"]}"/>'
            body.append(bullet + f'<text x="{x + indent}" y="{202 + k * 24}" font-size="13" fill="{t["ink"]}">{line.strip()}</text>')

    side_box(20, 'The researcher', 'a throwaway container', 'AI agent',
             ['reads the guide, the', ' notebook, old attempts', 'picks one new idea', 'builds it into codec.py', 'tests it on its copy'])
    side_box(780, 'The sandbox', 'a throwaway container per file', 'codec.py',
             ['compresses one file', 'no network', 'one CPU, 2 GB memory', 'read-only disk', 'strict time limit'])
    body.append(f'<rect x="392" y="40" width="246" height="360" rx="14" fill="{t["tint"]}" stroke="{t["accent"]}" stroke-width="2"/>')
    body.append(f'<text x="515" y="72" text-anchor="middle" font-size="17" font-weight="700" fill="{t["ink"]}">Your computer</text>')
    body.append(f'<text x="515" y="92" text-anchor="middle" font-size="12.5" fill="{t["ink2"]}">everything that decides</text>')
    for k, (title, lines) in enumerate([('The loop', ['research.sh runs the rounds']),
                                        ('The referee', ['bench.py checks every', 'byte, times and scores']),
                                        ('The notebook', ['results.tsv and attempts/']),
                                        ('git', ['keeps or undoes the change'])]):
        y = [108, 174, 256, 322][k]
        hgt = 72 if len(lines) == 2 else 56
        body.append(f'<rect x="408" y="{y}" width="214" height="{hgt}" rx="9" fill="{t["card"]}" stroke="{t["line"]}"/>')
        body.append(f'<text x="424" y="{y + 23}" font-size="13" font-weight="700" fill="{t["ink"]}">{title}</text>')
        for j, line in enumerate(lines):
            body.append(f'<text x="424" y="{y + 43 + j * 18}" font-size="13" fill="{t["ink2"]}">{line}</text>')
    for x1, x2, y, n, lines in [(392, 252, 150, 1, ['a copy of the project,', 'hidden files removed']),
                                (252, 390, 290, 2, ['the new codec.py', 'and a one-line note']),
                                (640, 778, 150, 3, ['codec.py and', 'one sample file']),
                                (778, 640, 290, 4, ['compressed bytes,', 'nothing else'])]:
        body.append(f'<path d="M{x1},{y} L{x2},{y}" stroke="{t["ink2"]}" stroke-width="2" marker-end="url(#tip)"/>')
        mid = (x1 + x2) / 2
        body.append(number(mid, y - 22, n, t))
        body.append(f'<text font-size="12.5" text-anchor="middle" fill="{t["ink2"]}"><tspan x="{mid}" y="{y + 22}">{lines[0]}</tspan>'
                    f'<tspan x="{mid}" y="{y + 38}">{lines[1]}</tspan></text>')
    body.append(number(32, 428, 5, t))
    body.append(f'<text x="52" y="433" font-size="13.5" fill="{t["ink"]}">The referee checks every byte, scores the round and writes it '
                'in the notebook. git keeps the change if it is better, or undoes it.</text>')
    body.append(f'<rect x="20" y="448" width="14" height="10" rx="2" fill="{t["tint"]}" stroke="{t["accent"]}"/>'
                f'<text x="40" y="457" font-size="12" fill="{t["ink2"]}">trusted: decides and checks</text>')
    body.append(f'<rect x="222" y="448" width="14" height="10" rx="2" fill="{t["box"]}" stroke="{t["other"]}" stroke-dasharray="3 2"/>'
                f'<text x="242" y="457" font-size="12" fill="{t["ink2"]}">runs code the AI wrote, deleted after each use</text>')
    return themed(1030, 470, body, 'How one round works: the AI agent and the encoder run in throwaway containers, your computer decides')


if __name__ == '__main__':
    (HERE / 'banner.svg').write_text(banner())
    for name, draw in (('progress', progress), ('levels', levels), ('round', round_steps), ('how-it-works', pieces)):
        (HERE / f'{name}.svg').write_text(draw(THEMES['light']))
    print('wrote', ', '.join(sorted(p.name for p in HERE.glob('*.svg'))))
