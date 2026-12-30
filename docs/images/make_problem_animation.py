"""Generate an animated explainer of the assignment problem.

Run from the repository root:
    python docs/images/make_problem_animation.py

Produces docs/images/problem-animation.gif
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 960, 440
OUT = Path(__file__).resolve().parent / "problem-animation.gif"

BG = (250, 250, 248)
INK = (42, 47, 54)
MUTED = (107, 114, 128)
LINE = (208, 213, 221)

AMBER = (232, 163, 61)
AMBER_L = (253, 240, 238)
SLATE = (91, 122, 153)
SLATE_L = (238, 242, 247)
GREEN = (111, 165, 127)
GREEN_L = (238, 247, 240)
RED = (198, 90, 74)
RED_L = (252, 238, 235)
GOLD = (201, 168, 106)
GOLD_L = (253, 246, 232)


def font(size, bold=False):
    names = (
        ["C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf"]
        if bold
        else ["C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf"]
    )
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


F_TITLE = font(25, True)
F_STEP = font(13, True)
F_CARD = font(16, True)
F_BODY = font(14)
F_SMALL = font(12)
F_BAR = font(15, True)


def rr(d, box, r=12, fill=None, outline=None, width=2):
    d.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)


def dash_rect(d, box, color, dash=7, gap=6, width=2):
    x0, y0, x1, y1 = box
    for y in (y0, y1):
        x = x0
        while x < x1:
            d.line([(x, y), (min(x + dash, x1), y)], fill=color, width=width)
            x += dash + gap
    for x in (x0, x1):
        y = y0
        while y < y1:
            d.line([(x, y), (x, min(y + dash, y1))], fill=color, width=width)
            y += dash + gap


def arrow(d, p1, p2, color=INK, width=2, head=9):
    d.line([p1, p2], fill=color, width=width)
    (x1, y1), (x2, y2) = p1, p2
    if abs(x2 - x1) >= abs(y2 - y1):
        s = 1 if x2 > x1 else -1
        d.polygon([(x2, y2), (x2 - s * head, y2 - head * 0.6), (x2 - s * head, y2 + head * 0.6)], fill=color)
    else:
        s = 1 if y2 > y1 else -1
        d.polygon([(x2, y2), (x2 - head * 0.6, y2 - s * head), (x2 + head * 0.6, y2 - s * head)], fill=color)


def card(d, box, lines, fill, outline, first_bold=True, size=16, body_size=14, align="left"):
    rr(d, box, 12, fill, outline, 2)
    x0, y0, x1, y1 = box
    pad = 16
    f1 = font(size, True)
    f2 = font(body_size)
    lh1 = size + 6
    lh2 = body_size + 6
    total = lh1 + lh2 * (len(lines) - 1)
    y = y0 + ((y1 - y0) - total) / 2
    for i, text in enumerate(lines):
        f = f1 if (i == 0 and first_bold) else f2
        if align == "center":
            d.text(((x0 + x1) / 2, y + (lh1 if i == 0 else lh2) / 2), text, font=f, fill=INK, anchor="mm")
        else:
            d.text((x0 + pad, y), text, font=f, fill=INK)
        y += lh1 if i == 0 else lh2


def tag(d, xy, text, fill, text_fill=(255, 255, 255), f=None):
    f = f or F_SMALL
    tw = d.textlength(text, font=f)
    x, y = xy
    rr(d, (x, y, x + tw + 18, y + 22), 11, fill, None, 0)
    d.text((x + 9, y + 11), text, font=f, fill=text_fill, anchor="lm")


def check(d, cx, cy, r=11, color=GREEN, width=3):
    d.line([(cx - r * 0.55, cy), (cx - r * 0.1, cy + r * 0.5)], fill=color, width=width)
    d.line([(cx - r * 0.1, cy + r * 0.5), (cx + r * 0.6, cy - r * 0.5)], fill=color, width=width)


def cross(d, cx, cy, r=10, color=RED, width=3):
    d.line([(cx - r * 0.6, cy - r * 0.6), (cx + r * 0.6, cy + r * 0.6)], fill=color, width=width)
    d.line([(cx - r * 0.6, cy + r * 0.6), (cx + r * 0.6, cy - r * 0.6)], fill=color, width=width)


# --------------------------------------------------------------------------
# Scenes
# --------------------------------------------------------------------------


def scene1(d, p):
    if p >= 0.12:
        card(d, (60, 108, 440, 188), ["Client", "Only part of the money arrived"], AMBER_L, AMBER)
    if p >= 0.30:
        card(d, (520, 108, 900, 188), ["Supplier", "The account was settled in full"], SLATE_L, SLATE)
    if p >= 0.48:
        d.text((480, 200), "Both are assertions, not findings", font=F_SMALL, fill=MUTED, anchor="mm")
    if p >= 0.62:
        labels = ["bank record", "transfer proof", "signed copy"]
        for i, label in enumerate(labels):
            x0 = 60 + i * 285
            box = (x0, 232, x0 + 250, 306)
            dash_rect(d, box, LINE)
            d.text(((box[0] + box[2]) / 2, 258), label, font=F_BODY, fill=MUTED, anchor="mm")
            d.text(((box[0] + box[2]) / 2, 282), "not produced", font=F_SMALL, fill=RED, anchor="mm")
    if p >= 0.80:
        d.text((480, 326), "Nothing here is established yet", font=F_BODY, fill=INK, anchor="mm")


def scene2(d, p):
    if p >= 0.10:
        card(d, (60, 118, 370, 196), ["Statement v1", "date: 28 March"], SLATE_L, SLATE)
    if p >= 0.28:
        arrow(d, (382, 157), (466, 157))
    if p >= 0.38:
        card(d, (478, 118, 800, 196), ["Statement v2", "corrected date: 30 March"], GREEN_L, GREEN)
    if p >= 0.55:
        rr(d, (60, 240, 370, 312), 12, (243, 244, 246), LINE, 2)
        d.text((76, 256), "Earlier summary", font=F_CARD, fill=MUTED)
        d.text((76, 280), "built on the 28 March figure", font=F_BODY, fill=MUTED)
        tag(d, (386, 236), "stale", RED)
    if p >= 0.75:
        d.text((478, 258), "Any summary or approval built on v1", font=F_BODY, fill=INK)
        d.text((478, 282), "has to be re-examined, not reused.", font=F_BODY, fill=INK)


def scene3(d, p):
    if p >= 0.10:
        card(d, (60, 110, 350, 182), ["Notice v1", "hearing: 20 April"], SLATE_L, SLATE)
    if p >= 0.26:
        rr(d, (368, 122, 520, 170), 24, GREEN_L, GREEN, 2)
        check(d, 392, 146)
        d.text((410, 146), "approved", font=F_SMALL, fill=INK, anchor="lm")
    if p >= 0.44:
        card(d, (556, 110, 900, 182), ["Notice v2 (amended)", "hearing: 23 April"], GOLD_L, GOLD)
    if p >= 0.60:
        rr(d, (368, 200, 560, 248), 24, RED_L, RED, 2)
        cross(d, 392, 224)
        d.text((412, 224), "no longer current", font=F_SMALL, fill=INK, anchor="lm")
    if p >= 0.76:
        d.text((60, 274), "The source moved, so the approval that pointed at it expired.", font=F_BODY, fill=INK)
        d.text((60, 298), "A fresh, exact approval is required before anything runs.", font=F_BODY, fill=MUTED)


def scene4(d, p):
    if p >= 0.10:
        card(d, (56, 128, 216, 196), ["Write", "request"], SLATE_L, SLATE, size=15, body_size=13)
    if p >= 0.24:
        arrow(d, (228, 162), (286, 162))
    if p >= 0.34:
        card(d, (298, 128, 486, 196), ["Saved once", "effect committed"], GREEN_L, GREEN, size=15, body_size=13)
        check(d, 470, 142, r=8, width=2)
    if p >= 0.48:
        tag(d, (298, 206), "timeout returned", RED)
    if p >= 0.60:
        arrow(d, (498, 162), (556, 162))
        card(d, (568, 128, 716, 196), ["Restart", "worker"], SLATE_L, SLATE, size=15, body_size=13)
    if p >= 0.74:
        arrow(d, (728, 162), (786, 162))
        card(d, (798, 128, 902, 196), ["Ledger", "1 effect"], GREEN_L, GREEN, size=14, body_size=13)
    if p >= 0.86:
        d.text((56, 274), "The write succeeded even though the caller saw an error.", font=F_BODY, fill=INK)
        d.text((56, 298), "Recovery must reconcile it, not repeat it.", font=F_BODY, fill=MUTED)


def scene5(d, p):
    tiers = [
        ("client-shareable", AMBER_L, AMBER, 60),
        ("internal", SLATE_L, SLATE, 370),
        ("private", GOLD_L, GOLD, 680),
    ]
    for i, (label, fill, outline, x0) in enumerate(tiers):
        if p >= 0.10 + i * 0.12:
            rr(d, (x0, 112, x0 + 220, 180), 12, fill, outline, 2)
            d.text((x0 + 110, 146), label, font=F_CARD, fill=INK, anchor="mm")
    if p >= 0.52:
        rr(d, (60, 236, 280, 296), 12, (243, 244, 246), LINE, 2)
        d.text((170, 266), "Client representative", font=F_BODY, fill=INK, anchor="mm")
    if p >= 0.66:
        arrow(d, (292, 266), (400, 266), MUTED)
        arrow(d, (400, 266), (330, 200), MUTED)
        cross(d, 352, 236, r=13, width=3)
    if p >= 0.78:
        d.text((430, 256), "Blocked: same matter, wrong visibility tier.", font=F_BODY, fill=INK)
        d.text((430, 280), "Matter access alone is not enough.", font=F_BODY, fill=MUTED)


SCENES = [
    ("One matter, two conflicting accounts", "Separate what is established from what is only asserted.", scene1),
    ("The file changes while the team works", "Re-check the work when a source is corrected.", scene2),
    ("An approval can expire", "Run only the exact approved action, on the current source.", scene3),
    ("Execution can fail after it succeeds", "Recover cleanly, with no duplicate effects.", scene4),
    ("Access and visibility are separate checks", "Check visibility separately from matter access.", scene5),
]


def frame(index, progress):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    title, action, content = SCENES[index]

    d.text((44, 30), title, font=F_TITLE, fill=INK)
    d.text((44, 64), f"step {index + 1} of {len(SCENES)}", font=F_STEP, fill=MUTED)

    # step dots
    for i in range(len(SCENES)):
        cx = W - 60 - (len(SCENES) - 1 - i) * 22
        fill = INK if i == index else LINE
        d.ellipse([cx - 5, 42 - 5, cx + 5, 42 + 5], fill=fill)

    content(d, progress)

    if progress >= 0.9:
        rr(d, (44, 356, W - 44, 408), 12, INK, None, 0)
        d.text((68, 382), action, font=F_BAR, fill=(255, 255, 255), anchor="lm")

    return img


def main():
    frames = []
    holds = [0.0, 0.15, 0.30, 0.45, 0.62, 0.80, 1.0, 1.0, 1.0]
    for i in range(len(SCENES)):
        for p in holds:
            frames.append(frame(i, p).convert("P", palette=Image.ADAPTIVE, colors=128))

    frames[0].save(
        OUT,
        save_all=True,
        append_images=frames[1:],
        duration=140,
        loop=0,
        optimize=True,
        disposal=2,
    )
    print(f"wrote {OUT} ({len(frames)} frames)")


if __name__ == "__main__":
    main()
