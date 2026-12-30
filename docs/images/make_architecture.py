"""Generate architecture diagrams for DESIGN.md.

Run from the repository root:
    python docs/images/make_architecture.py

Produces docs/images/architecture-layers.png and docs/images/state-model.png
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT_DIR = Path(__file__).resolve().parent

BG = (250, 250, 248)
INK = (38, 43, 50)
MUTED = (108, 116, 128)
LINE = (203, 209, 218)

BLUE_L = (236, 242, 249)
BLUE = (86, 118, 152)
GREEN_L = (237, 246, 240)
GREEN = (104, 155, 122)
AMBER_L = (253, 245, 232)
AMBER = (191, 148, 74)
ROSE_L = (252, 238, 236)
ROSE = (186, 98, 84)
VIOLET_L = (243, 240, 250)
VIOLET = (124, 108, 166)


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


def rr(d, box, r=10, fill=None, outline=None, width=2):
    d.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)


def arrow(d, p1, p2, color=INK, width=2, head=8):
    d.line([p1, p2], fill=color, width=width)
    (x1, y1), (x2, y2) = p1, p2
    if abs(x2 - x1) >= abs(y2 - y1):
        s = 1 if x2 > x1 else -1
        d.polygon([(x2, y2), (x2 - s * head, y2 - head * 0.55), (x2 - s * head, y2 + head * 0.55)], fill=color)
    else:
        s = 1 if y2 > y1 else -1
        d.polygon([(x2, y2), (x2 - head * 0.55, y2 - s * head), (x2 + head * 0.55, y2 - s * head)], fill=color)


def pill(d, xy, text, fill, fg=(255, 255, 255), f=None):
    f = f or font(12, True)
    tw = d.textlength(text, font=f)
    x, y = xy
    rr(d, (x, y, x + tw + 20, y + 24), 12, fill, None, 0)
    d.text((x + 10, y + 12), text, font=f, fill=fg, anchor="lm")


# ---------------------------------------------------------------------------
# Diagram 1: layered architecture
# ---------------------------------------------------------------------------


def architecture_layers():
    W, H = 1180, 720
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    d.text((44, 34), "System layers and call order", font=font(26, True), fill=INK)
    d.text(
        (44, 68),
        "Every request passes the gate layer before the kernel can read or write anything.",
        font=font(14),
        fill=MUTED,
    )

    # Edge layer
    rr(d, (44, 108, W - 44, 200), 14, BLUE_L, BLUE, 2)
    d.text((64, 122), "INTERFACE EDGE", font=font(13, True), fill=BLUE)
    rr(d, (64, 146, 380, 186), 10, (255, 255, 255), BLUE, 2)
    d.text((222, 166), "Streamlit interface", font=font(15, True), fill=INK, anchor="mm")
    rr(d, (400, 146, 716, 186), 10, (255, 255, 255), BLUE, 2)
    d.text((558, 166), "CLI benchmark adapter", font=font(15, True), fill=INK, anchor="mm")
    rr(d, (736, 146, 1036, 186), 10, (255, 255, 255), BLUE, 2)
    d.text((886, 166), "MCP client surface", font=font(15, True), fill=INK, anchor="mm")

    arrow(d, (W // 2, 200), (W // 2, 236))

    # Gate layer
    rr(d, (44, 236, W - 44, 360), 14, AMBER_L, AMBER, 2)
    d.text((64, 250), "GATE LAYER, FIXED ORDER", font=font(13, True), fill=AMBER)
    gates = [
        ("1  Actor resolution", "trusted scenario identity"),
        ("2  Matter scope", "actor holds the matter"),
        ("3  Visibility tier", "tier is permitted"),
        ("4  Approval currency", "payload and versions match"),
    ]
    gx = 64
    gw = 254
    for i, (title, sub) in enumerate(gates):
        x0 = gx + i * (gw + 12)
        rr(d, (x0, 278, x0 + gw, 342), 10, (255, 255, 255), AMBER, 2)
        d.text((x0 + 16, 294), title, font=font(14, True), fill=INK)
        d.text((x0 + 16, 318), sub, font=font(12), fill=MUTED)
        if i < 3:
            arrow(d, (x0 + gw + 1, 310), (x0 + gw + 11, 310), AMBER, 2, 6)

    arrow(d, (W // 2, 360), (W // 2, 396))

    # Kernel
    rr(d, (44, 396, W - 44, 548), 14, GREEN_L, GREEN, 2)
    d.text((64, 410), "AGENT KERNEL, ONE LOOP WITH FIVE STAGES", font=font(13, True), fill=GREEN)
    stages = [
        ("Planner", "tasks, deps, budget"),
        ("Selector", "capability and cost"),
        ("Executor", "ordered and parallel"),
        ("Verifier", "label, quote, substring"),
        ("Reporter", "refuses unverified"),
    ]
    sw = 208
    for i, (title, sub) in enumerate(stages):
        x0 = 64 + i * (sw + 10)
        rr(d, (x0, 438, x0 + sw, 524), 10, (255, 255, 255), GREEN, 2)
        d.text((x0 + 14, 456), title, font=font(15, True), fill=INK)
        d.text((x0 + 14, 482), sub, font=font(12), fill=MUTED)
        d.text((x0 + 14, 502), "policy object", font=font(11), fill=GREEN)
        if i < 4:
            arrow(d, (x0 + sw + 1, 481), (x0 + sw + 9, 481), GREEN, 2, 5)

    arrow(d, (W // 2, 548), (W // 2, 584))

    # State layer
    rr(d, (44, 584, W - 44, 690), 14, VIOLET_L, VIOLET, 2)
    d.text((64, 598), "STATE AND EVIDENCE", font=font(13, True), fill=VIOLET)
    stores = [
        ("Event log", "append only trace"),
        ("Memory records", "validity, contradiction"),
        ("Task graph", "owners and deps"),
        ("Approval ledger", "payload hashes"),
        ("Effect ledger", "idempotency keys"),
        ("Prompt registry", "versions and hashes"),
    ]
    ew = 170
    for i, (title, sub) in enumerate(stores):
        x0 = 64 + i * (ew + 9)
        rr(d, (x0, 626, x0 + ew, 674), 10, (255, 255, 255), VIOLET, 2)
        d.text((x0 + ew // 2, 642), title, font=font(13, True), fill=INK, anchor="mm")
        d.text((x0 + ew // 2, 661), sub, font=font(10), fill=MUTED, anchor="mm")

    path = OUT_DIR / "architecture-layers.png"
    img.save(path)
    print(f"wrote {path}")


# ---------------------------------------------------------------------------
# Diagram 2: state model and data flow
# ---------------------------------------------------------------------------


def state_model():
    W, H = 1180, 620
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    d.text((44, 34), "State model and write path", font=font(26, True), fill=INK)
    d.text(
        (44, 68),
        "A correction closes a validity window and a retry reads the effect ledger, so neither stale facts nor duplicate writes survive a restart.",
        font=font(14),
        fill=MUTED,
    )

    # Column 1: sources
    rr(d, (44, 108, 316, 300), 14, BLUE_L, BLUE, 2)
    d.text((64, 122), "SOURCES", font=font(13, True), fill=BLUE)
    for i, (t, s) in enumerate(
        [
            ("Client records", "ten versioned documents"),
            ("Court library", "230 judgments"),
            ("Supplied units", "eight NLP outputs"),
            ("Retrieval sets", "plain and metadata"),
        ]
    ):
        y = 150 + i * 36
        rr(d, (62, y, 298, y + 30), 8, (255, 255, 255), BLUE, 1)
        d.text((74, y + 8), t, font=font(13, True), fill=INK)
        d.text((190, y + 9), s, font=font(10), fill=MUTED)

    arrow(d, (316, 204), (356, 204), MUTED)

    # Column 2: kernel
    rr(d, (356, 108, 636, 300), 14, GREEN_L, GREEN, 2)
    d.text((376, 122), "KERNEL", font=font(13, True), fill=GREEN)
    for i, (t, s) in enumerate(
        [
            ("Reason and act", "bounded step budget"),
            ("Claim verification", "span checked in code"),
            ("Decision event", "chosen action and why"),
        ]
    ):
        y = 150 + i * 46
        rr(d, (374, y, 618, y + 40), 8, (255, 255, 255), GREEN, 1)
        d.text((386, y + 6), t, font=font(13, True), fill=INK)
        d.text((386, y + 24), s, font=font(11), fill=MUTED)

    arrow(d, (636, 204), (676, 204), MUTED)

    # Column 3: event log
    rr(d, (676, 108, 1136, 300), 14, VIOLET_L, VIOLET, 2)
    d.text((696, 122), "EVENT LOG, APPEND ONLY", font=font(13, True), fill=VIOLET)
    for i, (t, s) in enumerate(
        [
            ("plan.created", "tasks, deps, budget"),
            ("tool.called", "input, output, cost"),
            ("access.checked", "allow or deny, reason"),
            ("claim.verified", "label, quote, substring"),
            ("prompt.version", "id and content hash"),
            ("effect.committed", "idempotency key"),
        ]
    ):
        y = 146 + i * 25
        d.text((700, y), t, font=font(12, True), fill=INK)
        d.text((860, y + 1), s, font=font(11), fill=MUTED)

    # Downward flows
    arrow(d, (806, 300), (806, 344), VIOLET)
    arrow(d, (188, 300), (188, 344), BLUE)

    # Bottom row: memory, tasks, ledgers
    bottom = [
        (44, 344, 356, 500, BLUE_L, BLUE, "MEMORY RECORDS", [
            ("fact", "validity window, source version"),
            ("lesson", "producing and using execution"),
            ("contradiction", "closes superseded window on write"),
        ]),
        (376, 344, 688, 500, AMBER_L, AMBER, "TASK GRAPH", [
            ("task", "owner, due, status"),
            ("dependency", "explicit, not inferred"),
            ("proposal", "awaits exact approval"),
        ]),
        (708, 344, 1136, 500, ROSE_L, ROSE, "LEDGERS", [
            ("approval", "payload hash and versions"),
            ("effect", "one row per committed write"),
            ("recovery", "reads effect before retry"),
        ]),
    ]
    for x0, y0, x1, y1, fill, outline, title, rows in bottom:
        rr(d, (x0, y0, x1, y1), 14, fill, outline, 2)
        d.text((x0 + 18, y0 + 14), title, font=font(13, True), fill=outline)
        for i, (t, s) in enumerate(rows):
            y = y0 + 44 + i * 34
            d.text((x0 + 18, y), t, font=font(13, True), fill=INK)
            d.text((x0 + 18, y + 18), s, font=font(11), fill=MUTED)

    # Bottom banner
    rr(d, (44, 528, 1136, 584), 12, INK, None, 0)
    d.text((68, 556), "A restart rebuilds context from memory and the ledgers, never by replaying the event stream.", font=font(15, True), fill=(255, 255, 255), anchor="lm")

    path = OUT_DIR / "state-model.png"
    img.save(path)
    print(f"wrote {path}")


# ---------------------------------------------------------------------------
# Diagram 3: request lifecycle and the two early exits
# ---------------------------------------------------------------------------


def request_lifecycle():
    W, H = 1200, 560
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    d.text((44, 30), "Request lifecycle and the two early exits", font=font(26, True), fill=INK)
    d.text(
        (44, 64),
        "Every request clears the gates before the kernel runs, and every step appends one event.",
        font=font(14),
        fill=MUTED,
    )

    stages = [
        ("Request", ["actor, matter", "payload"], BLUE_L, BLUE),
        ("Gate layer", ["four checks", "in order"], AMBER_L, AMBER),
        ("Plan + budget", ["fits the", "call limits"], GREEN_L, GREEN),
        ("Reason + act", ["select and", "execute"], GREEN_L, GREEN),
        ("Verify", ["citation", "lock"], GREEN_L, GREEN),
        ("Report", ["verified", "claims only"], GREEN_L, GREEN),
        ("Commit", ["effect ledger", "idempotent"], VIOLET_L, VIOLET),
    ]
    left = 44
    bw = 126
    step = 163
    gap = step - bw
    top = 244
    bot = 332
    cys = (top + bot) // 2
    centers = []
    for i, (title, subs, fill, outline) in enumerate(stages):
        x0 = left + i * step
        x1 = x0 + bw
        cx = (x0 + x1) // 2
        rr(d, (x0, top, x1, bot), 12, fill, outline, 2)
        d.text((cx, top + 20), title, font=font(14, True), fill=INK, anchor="mm")
        for j, s in enumerate(subs):
            d.text((cx, top + 44 + j * 18), s, font=font(11), fill=MUTED, anchor="mm")
        centers.append(cx)
        if i < len(stages) - 1:
            arrow(d, (x1 + 2, cys), (x1 + gap - 2, cys), INK, 2, 7)

    # Early exit: denial from the gate layer
    gx = centers[1]
    rr(d, (gx - 104, 150, gx + 104, 210), 12, ROSE_L, ROSE, 2)
    d.text((gx, 170), "Typed denial", font=font(14, True), fill=ROSE, anchor="mm")
    d.text((gx, 192), "no kernel work runs", font=font(11), fill=MUTED, anchor="mm")
    arrow(d, (gx, top - 1), (gx, 212), ROSE, 2, 7)

    # Early exit: abstention from the verifier
    vx = centers[4]
    rr(d, (vx - 104, 150, vx + 104, 210), 12, AMBER_L, AMBER, 2)
    d.text((vx, 170), "Abstention", font=font(14, True), fill=AMBER, anchor="mm")
    d.text((vx, 192), "missing items listed", font=font(11), fill=MUTED, anchor="mm")
    arrow(d, (vx, top - 1), (vx, 212), AMBER, 2, 7)

    # Event log banner that every stage writes to
    for cx in centers:
        arrow(d, (cx, bot + 1), (cx, 392), LINE, 1, 5)
    rr(d, (44, 394, W - 44, 430), 12, INK, None, 0)
    d.text((W // 2, 412), "Event log, append only. Every step above writes one row.", font=font(14, True), fill=(255, 255, 255), anchor="mm")

    # Citation-lock contract callout
    rr(d, (44, 450, W - 44, 526), 12, GREEN_L, GREEN, 2)
    d.text((64, 462), "Citation-lock contract", font=font(13, True), fill=GREEN)
    d.text(
        (64, 486),
        "The model sees only labelled passages and returns each sentence as a label plus an eight to forty word quote.",
        font=font(12),
        fill=INK,
    )
    d.text(
        (64, 506),
        "Code confirms the quote is an exact substring of the passage before the sentence is shown, otherwise the sentence is dropped.",
        font=font(12),
        fill=INK,
    )

    path = OUT_DIR / "request-lifecycle.png"
    img.save(path)
    print(f"wrote {path}")


if __name__ == "__main__":
    architecture_layers()
    state_model()
    request_lifecycle()
