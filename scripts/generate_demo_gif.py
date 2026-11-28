#!/usr/bin/env python3
"""Generate a reproducible portfolio overview GIF from project facts."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT = PROJECT_ROOT / "assets" / "demo-overview.gif"
WIDTH, HEIGHT = 1200, 700


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    """Load a readable TrueType font with a safe fallback."""
    candidates = [
        Path("C:/Windows/Fonts/consolab.ttf" if bold else "C:/Windows/Fonts/consola.ttf"),
        Path("C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return ImageFont.truetype(str(candidate), size)
    return ImageFont.load_default(size=size)


def _base(title: str, subtitle: str = "") -> tuple[Image.Image, ImageDraw.ImageDraw]:
    """Create the shared visual frame for a demo slide."""
    image = Image.new("RGB", (WIDTH, HEIGHT), "#07111f")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((40, 35, WIDTH - 40, HEIGHT - 35), 20, fill="#0d1b2f", outline="#24476c", width=2)
    draw.text((80, 70), title, font=_font(38, True), fill="#e2e8f0")
    if subtitle:
        draw.text((82, 122), subtitle, font=_font(19), fill="#7dd3fc")
    return image, draw


def _query_frame() -> Image.Image:
    """Render the demo question and route frame."""
    image, draw = _base("1. Ask a business question", "Streamlit -> FastAPI NDJSON")
    draw.rounded_rectangle((90, 190, 1110, 280), 14, fill="#111827", outline="#334155", width=2)
    draw.text((120, 216), "What is the MRR as of 2026-09-30?", font=_font(28, True), fill="#f8fafc")
    draw.text((120, 320), "route: text2sql", font=_font(22), fill="#34d399")
    draw.text((120, 365), "step: text2sql completed", font=_font(22), fill="#cbd5e1")
    draw.text((120, 410), "final: traceable answer", font=_font(22), fill="#cbd5e1")
    return image


def _sql_frame() -> Image.Image:
    """Render the demo SQL evidence frame."""
    image, draw = _base("2. Inspect generated SQL", "Safety, catalog checks and audit")
    sql_lines = [
        "SELECT ROUND(SUM(s.mrr_amount), 2) AS mrr",
        "FROM subscriptions AS s",
        "WHERE s.start_date <= '2026-09-30'",
        "  AND (s.end_date IS NULL OR s.end_date > '2026-09-30');",
    ]
    draw.rounded_rectangle((80, 175, 1120, 390), 14, fill="#020617", outline="#334155", width=2)
    for index, line in enumerate(sql_lines):
        draw.text((110, 205 + index * 45), line, font=_font(22), fill="#93c5fd")
    draw.text((80, 450), "request_id / thread_id / user_id correlated in SQL audit", font=_font(20), fill="#94a3b8")
    return image


def _result_frame() -> Image.Image:
    """Render the demo result-table frame."""
    image, draw = _base("3. Verify the result", "Semantic match is the primary metric")
    draw.rounded_rectangle((100, 205, 1100, 480), 14, fill="#0b1220", outline="#334155", width=2)
    draw.rectangle((100, 205, 1100, 270), fill="#172554")
    draw.text((145, 225), "metric", font=_font(22, True), fill="#e2e8f0")
    draw.text((650, 225), "value", font=_font(22, True), fill="#e2e8f0")
    draw.text((145, 315), "MRR", font=_font(26), fill="#cbd5e1")
    draw.text((650, 315), "181,335.00 USD", font=_font(28, True), fill="#34d399")
    draw.text((145, 410), "execution accuracy: 30/30", font=_font(21), fill="#cbd5e1")
    draw.text((650, 410), "semantic match: 30/30", font=_font(21), fill="#cbd5e1")
    return image


def _forecast_frame() -> Image.Image:
    """Render the demo forecast chart frame."""
    image, draw = _base(
        "4. Plan the next quarter",
        "MA6 forecast generated from the verified synthetic dataset",
    )
    draw.line((120, 520, 1080, 520), fill="#64748b", width=2)
    draw.line((120, 190, 120, 520), fill="#64748b", width=2)
    points = [(170, 455), (400, 420), (630, 390), (860, 360), (1060, 360)]
    draw.line(points, fill="#38bdf8", width=5)
    for x, y in points:
        draw.ellipse((x - 8, y - 8, x + 8, y + 8), fill="#7dd3fc")
    for label, x in (("2026-10", 170), ("2026-11", 630), ("2026-12", 1060)):
        draw.text((x - 45, 545), label, font=_font(17), fill="#94a3b8")
    draw.text((160, 225), "MA6 · MAPE 6.94%", font=_font(27, True), fill="#e2e8f0")
    draw.text((160, 280), "forecast ≈ 213,020 USD", font=_font(23), fill="#38bdf8")
    return image


def _attribution_frame() -> Image.Image:
    """Render the demo attribution chart frame."""
    image, draw = _base("5. Explain the MRR drop", "Exact snapshot attribution with reconciliation")
    draw.line((120, 520, 1080, 520), fill="#64748b", width=2)
    bars = [
        ("Enterprise", -29446, "#ef4444"),
        ("Pro", -824, "#f97316"),
        ("Starter", -99, "#facc15"),
        ("Business", 50, "#22c55e"),
        ("Growth", 299, "#16a34a"),
    ]
    for index, (label, value, color) in enumerate(bars):
        x = 160 + index * 180
        height = max(8, abs(value) / 29446 * 240)
        y = 500 - height if value < 0 else 500
        draw.rectangle((x, y, x + 90, y + height), fill=color)
        draw.text((x - 5, 530), label, font=_font(15), fill="#cbd5e1")
    draw.text((160, 220), "Net delta: -30,020 USD", font=_font(27, True), fill="#f87171")
    draw.text((160, 270), "Primary dimension: plan", font=_font(22), fill="#e2e8f0")
    draw.text((160, 310), "Enterprise: -29,446 (98.1% of net drop)", font=_font(21), fill="#cbd5e1")
    return image


def _quality_frame() -> Image.Image:
    """Render the demo verification summary frame."""
    image, draw = _base(
        "6. Reproducible quality gates",
        "Runtime verification · semantic evaluation · safety · tracing",
    )
    checks = [
        ("135/135", "unit and integration tests"),
        ("30/30", "fixture Gold semantic match"),
        ("5/5", "analysis cases"),
        ("6/6", "routing cases"),
        ("6/6", "streaming cases"),
        ("12/12", "dangerous SQL blocked"),
        ("3/3", "controlled failures classified"),
        ("8/8", "runtime verification tests"),
    ]
    for index, (count, label) in enumerate(checks):
        column = index // 4
        row = index % 4
        x = 100 + column * 520
        y = 185 + row * 105
        draw.text((x, y), count, font=_font(31, True), fill="#34d399")
        draw.text((x + 145, y + 7), label, font=_font(20), fill="#cbd5e1")
    return image


def main() -> int:
    """Render and save the portfolio overview GIF."""
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    frames = [
        _query_frame(),
        _sql_frame(),
        _result_frame(),
        _forecast_frame(),
        _attribution_frame(),
        _quality_frame(),
    ]
    frames[0].save(
        OUTPUT,
        save_all=True,
        append_images=frames[1:],
        duration=[1300, 1600, 1400, 1800, 1800, 2200],
        loop=0,
        optimize=True,
    )
    print(OUTPUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
