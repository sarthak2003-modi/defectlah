"""DefectLah architecture segment: 60 s at 1920x1080, built with Manim Community Edition.

Render:  manim -qh --fps 30 demo/arch/arch_scene.py Architecture
Numbers come only from demo/arch/numbers.json, which is filled from eval/results*.md and
eval/bench_results.md. If the benchmark is missing, the chart shows a clearly marked placeholder.
"""
import json
import random
from pathlib import Path

from manim import (
    BOLD, DOWN, LEFT, ORIGIN, RIGHT, UP, AnimationGroup, Arrow, Circle, Create, Dot, FadeIn,
    FadeOut, GrowArrow, GrowFromEdge, LaggedStart, Line, Polygon, Rectangle, RoundedRectangle,
    Scene, Succession, Text, VGroup, Write, config, rate_functions,
)

config.background_color = "#2a2c2e"

CONCRETE = "#2a2c2e"
SLAB = "#34373a"
SEAM = "#4a4e52"
CHALK = "#edebe6"
DUST = "#a6a49e"
TAPE = "#3d8bd9"
TAPE_INK = "#0e2a47"
AMBER = "#e9a23b"
AMBER_INK = "#3d2706"
GREEN = "#4cc38a"
GREEN_INK = "#0b2b1c"
FLAG = "#e2564b"

HEAD = "Archivo ExtraBold"
SEMI = "Archivo SemiBold"
BODY = "Archivo"
NARROW = "Archivo Narrow"

NUMBERS = json.loads((Path(__file__).parent / "numbers.json").read_text())


def txt(s, size=32, color=CHALK, font=SEMI, **kw):
    return Text(s, font=font, font_size=size, color=color, **kw)


def tape(label, color=TAPE, ink=TAPE_INK, size=30, angle=-0.05):
    """A strip of painter's tape with a label, the app's signature device."""
    t = Text(label, font=NARROW, weight=BOLD, font_size=size, color=ink)
    w, h = t.width + 0.5, t.height + 0.32
    j = 0.05
    strip = Polygon(
        [-w / 2, -h / 2 + j, 0], [-w / 2 + j, h / 2, 0], [w / 2 - 0.1, h / 2 - j, 0],
        [w / 2, h / 2, 0], [w / 2 - j, -h / 2, 0], [-w / 2 + 0.1, -h / 2 + j, 0],
        stroke_width=0, fill_color=color, fill_opacity=1,
    )
    g = VGroup(strip, t)
    g.rotate(angle)
    return g


def fit(m, maxw=13.4):
    if m.width > maxw:
        m.scale_to_fit_width(maxw)
    return m


def node(title, sub=None, w=3.6, h=1.5, accent=SEAM, title_size=34, sub_size=24):
    box = RoundedRectangle(corner_radius=0.18, width=w, height=h, stroke_color=accent, stroke_width=4,
                           fill_color=SLAB, fill_opacity=1)
    parts = [txt(title, title_size, CHALK, HEAD)]
    if sub:
        parts.append(txt(sub, sub_size, DUST, BODY))
    label = VGroup(*parts).arrange(DOWN, buff=0.12)
    if label.width > w - 0.3:
        label.scale_to_fit_width(w - 0.3)
    label.move_to(box)
    return VGroup(box, label)


def arrow(a, b, color=DUST, buff=0.12, width=5):
    return Arrow(a, b, buff=buff, stroke_width=width, color=color, max_tip_length_to_length_ratio=0.12,
                 max_stroke_width_to_length_ratio=8)


class Architecture(Scene):
    def until(self, t):
        """Wait until absolute time t (seconds) so beats line up with the voiceover."""
        now = self.renderer.time
        if t - now > 1 / 60:
            self.wait(t - now)

    # ------------------------------------------------------------------ 0:00–0:08
    def beat_problem(self):
        title = fit(txt("How DefectLah stays fast and cheap", 54, CHALK, HEAD)).to_edge(UP, buff=0.6)
        phone = node("Phone camera", "1 frame every second", w=3.8).move_to(LEFT * 4.6 + DOWN * 0.3)
        big = node("Big model", "on every frame", w=3.8, accent=FLAG).move_to(RIGHT * 4.2 + DOWN * 0.3)
        a = arrow(phone.get_right(), big.get_left())
        self.play(FadeIn(title, shift=DOWN * 0.2), run_time=0.8)
        self.play(FadeIn(phone, shift=RIGHT * 0.2), FadeIn(big, shift=LEFT * 0.2), GrowArrow(a), run_time=1.0)

        random.seed(3)
        dots = [Dot(phone.get_right() + RIGHT * 0.1 + UP * random.uniform(-0.35, 0.35), radius=0.08, color=CHALK)
                for _ in range(14)]
        moves = [Succession(FadeIn(d, run_time=0.05), d.animate(run_time=1.1).move_to(big.get_left() + RIGHT * 0.25),
                            FadeOut(d, run_time=0.1)) for d in dots]
        slow = txt("Slow", 40, FLAG, HEAD)
        costly = txt("Expensive", 40, FLAG, HEAD)
        tags = VGroup(slow, costly).arrange(RIGHT, buff=0.6).next_to(big, DOWN, buff=0.45)
        self.play(LaggedStart(*moves, lag_ratio=0.18), run_time=3.2)
        self.play(FadeIn(tags, shift=UP * 0.15), run_time=0.6)
        self.until(7.4)
        self.play(FadeOut(VGroup(title, phone, big, a, tags)), run_time=0.6)
        self.until(8.0)

    # ------------------------------------------------------------------ 0:08–0:25
    def beat_cascade(self):
        live = node("Gemini 4 Live", "talks with you and watches", w=4.6, accent=TAPE).move_to(UP * 2.75 + LEFT * 3.0)
        phone = node("Phone", "camera and voice", w=2.6).move_to(LEFT * 5.75 + DOWN * 0.7)
        gate_box = RoundedRectangle(corner_radius=0.18, width=3.4, height=3.3, stroke_color=TAPE, stroke_width=6,
                                    fill_color=SLAB, fill_opacity=1).move_to(LEFT * 1.85 + DOWN * 0.7)
        gate_t = txt("Decision 1", 38, CHALK, HEAD).next_to(gate_box.get_top(), DOWN, buff=0.28)
        gate_s = txt("every frame, ~0.4 s", 24, DUST, BODY).next_to(gate_t, DOWN, buff=0.1)
        qs = VGroup(txt("Defect?", 24), txt("Usable photo?", 24), txt("Logged already?", 24)).arrange(
            DOWN, buff=0.08, aligned_edge=LEFT).next_to(gate_s, DOWN, buff=0.2)
        gate = VGroup(gate_box, gate_t, gate_s, qs)
        g4 = node("Gemini 4", "names, boxes, routes", w=2.7, accent=AMBER).move_to(RIGHT * 2.05 + DOWN * 0.7)
        card_box = RoundedRectangle(corner_radius=0.16, width=2.6, height=1.9, stroke_color=SEAM, stroke_width=3,
                                    fill_color=CONCRETE, fill_opacity=1).move_to(RIGHT * 5.6 + DOWN * 0.7)
        crack = VGroup(Line(card_box.get_center() + UP * 0.45 + LEFT * 0.5, card_box.get_center() + LEFT * 0.1,
                            color=DUST, stroke_width=4),
                       Line(card_box.get_center() + LEFT * 0.1, card_box.get_center() + DOWN * 0.15 + RIGHT * 0.45,
                            color=DUST, stroke_width=4))
        box_hl = Rectangle(width=1.35, height=0.95, stroke_color=TAPE, stroke_width=6).move_to(
            card_box.get_center() + UP * 0.12)
        card_tape = tape("#1", size=28).move_to(card_box.get_corner(UP + LEFT) + RIGHT * 0.35 + DOWN * 0.08)
        card_l = txt("Crack, wall tile", 22, CHALK, SEMI).next_to(card_box.get_bottom(), UP, buff=0.12)
        card = VGroup(card_box, crack, box_hl, card_tape, card_l)

        a_live = arrow(live.get_bottom() + LEFT * 1.4, phone.get_top() + RIGHT * 0.3, color=TAPE)
        a_voice = txt("voice", 24, TAPE, SEMI).next_to(a_live, LEFT, buff=0.1)
        a_this = arrow(live.get_bottom() + RIGHT * 1.2, gate_box.get_top() + LEFT * 0.4, color=TAPE)
        a_this_t = txt("you say “this”", 24, TAPE, SEMI).next_to(a_this, RIGHT, buff=0.1)
        a1 = arrow(phone.get_right(), gate_box.get_left())
        a2 = arrow(gate_box.get_right(), g4.get_left(), color=AMBER)
        a3 = arrow(g4.get_right(), card_box.get_left(), color=AMBER)
        only = txt("only frames that pass", 26, AMBER, SEMI).next_to(g4, UP, buff=0.3)

        self.play(FadeIn(live, shift=DOWN * 0.2), run_time=0.8)
        self.play(FadeIn(phone, shift=RIGHT * 0.2), GrowArrow(a_live), FadeIn(a_voice), run_time=0.9)
        self.until(11.0)
        self.play(GrowArrow(a1), FadeIn(gate_box), Write(gate_t), FadeIn(gate_s), run_time=1.2)
        self.play(LaggedStart(*[FadeIn(q, shift=RIGHT * 0.15) for q in qs], lag_ratio=0.35), run_time=1.6)
        self.play(GrowArrow(a_this), FadeIn(a_this_t), run_time=0.8)

        # The funnel: many frames reach the gate, most stop there, a few pass to Gemini 4.
        random.seed(7)
        start = phone.get_right() + RIGHT * 0.15
        gate_in = gate_box.get_left() + RIGHT * 0.1
        passing = {4, 11, 17}
        anims = []
        for i in range(20):
            d = Dot(start + UP * random.uniform(-0.3, 0.3), radius=0.085, color=CHALK)
            y = random.uniform(-0.5, 0.5)
            if i in passing:
                anims.append(Succession(
                    FadeIn(d, run_time=0.05),
                    d.animate(run_time=0.7).move_to(gate_in + UP * y * 0.3),
                    d.animate(run_time=0.15).set_color(AMBER),
                    d.animate(run_time=0.9).move_to(g4.get_left() + RIGHT * 0.2),
                    FadeOut(d, run_time=0.1)))
            else:
                anims.append(Succession(
                    FadeIn(d, run_time=0.05),
                    d.animate(run_time=0.7).move_to(gate_in + UP * y),
                    d.animate(run_time=0.5).set_color(SEAM).shift(DOWN * 1.2 + RIGHT * random.uniform(0.3, 2.4)),
                    FadeOut(d, run_time=0.2)))
        self.until(15.0)
        self.play(GrowArrow(a2), FadeIn(only), FadeIn(g4, shift=LEFT * 0.2), run_time=1.0)
        stop = txt("most frames stop here", 28, DUST, SEMI).next_to(gate_box, DOWN, buff=0.3)
        self.play(LaggedStart(*anims, lag_ratio=0.12), FadeIn(stop, run_time=1.0), run_time=4.6)
        self.play(GrowArrow(a3), FadeIn(card_box), Create(crack), run_time=0.8)
        self.play(Create(box_hl), FadeIn(card_tape, scale=1.6), FadeIn(card_l), run_time=0.8)
        self.until(24.4)
        self.play(FadeOut(VGroup(live, phone, gate, g4, card, a_live, a_voice, a_this, a_this_t, a1, a2, a3,
                                 only, stop)), run_time=0.6)
        self.until(25.0)

    # ------------------------------------------------------------------ 0:25–0:40
    def beat_numbers(self):
        acc = NUMBERS["accuracy"]
        bench = NUMBERS.get("bench")
        title = fit(txt("Measured on the live app", 46, CHALK, HEAD)).to_edge(UP, buff=0.55)
        self.play(FadeIn(title, shift=DOWN * 0.2), run_time=0.6)

        chart = VGroup()
        if bench and bench.get("rows"):
            rows = bench["rows"][:3]
            legend = VGroup(
                VGroup(Rectangle(width=0.4, height=0.28, fill_color=FLAG, fill_opacity=1, stroke_width=0),
                       txt("Every frame to Gemini 4", 26, CHALK)).arrange(RIGHT, buff=0.2),
                VGroup(Rectangle(width=0.4, height=0.28, fill_color=TAPE, fill_opacity=1, stroke_width=0),
                       txt("DefectLah cascade", 26, CHALK)).arrange(RIGHT, buff=0.2),
            ).arrange(RIGHT, buff=0.9).next_to(title, DOWN, buff=0.45)
            groups, grows = [], []
            for r in rows:
                hi = max(float(r["plain"]), float(r["cascade"]), 1e-9)
                fmt = r.get("fmt", "{:g}")
                label = txt(r["label"], 28, CHALK, SEMI, line_spacing=0.8)
                bars = VGroup()
                for key, col in (("plain", FLAG), ("cascade", TAPE)):
                    v = float(r[key])
                    wbar = max(0.06, 6.2 * v / hi)
                    bar = Rectangle(width=wbar, height=0.42, fill_color=col, fill_opacity=1, stroke_width=0)
                    val = txt(fmt.format(v) + r.get("unit", ""), 26, CHALK, HEAD)
                    bars.add(VGroup(bar, val))
                groups.append((label, bars))
            y = 1.25
            for label, bars in groups:
                label.move_to(LEFT * 4.6 + UP * y).align_to(LEFT * 6.6, LEFT)
                for k, b in enumerate(bars):
                    bar, val = b
                    bar.move_to(LEFT * 1.4 + UP * (y + 0.25 - 0.52 * k), aligned_edge=LEFT)
                    bar.align_to(LEFT * 1.4, LEFT)
                    val.next_to(bar, RIGHT, buff=0.2)
                    grows.append(AnimationGroup(GrowFromEdge(bar, LEFT), FadeIn(val)))
                chart.add(label, bars)
                y -= 1.4
            self.play(FadeIn(legend), run_time=0.6)
            self.play(LaggedStart(*[FadeIn(lbl) for lbl, _ in groups], lag_ratio=0.3), run_time=0.8)
            self.play(LaggedStart(*grows, lag_ratio=0.25), run_time=3.2)
            chart.add(legend)
            if bench.get("tradeoff"):
                trade = fit(txt(bench["tradeoff"], 32, AMBER, SEMI, line_spacing=0.9), 12.8).to_edge(DOWN, buff=0.45)
                self.play(FadeIn(trade, shift=UP * 0.15), run_time=0.7)
                chart.add(trade)
        else:
            ph_box = RoundedRectangle(corner_radius=0.18, width=11.5, height=2.4, stroke_color=AMBER,
                                      stroke_width=3, fill_color=SLAB, fill_opacity=1).move_to(UP * 0.55)
            ph_t = fit(txt("Benchmark: every frame to Gemini 4  vs  the cascade", 32, CHALK, HEAD), 11.0)
            ph_s = fit(txt("PLACEHOLDER: numbers pending eval/bench_results.md", 28, AMBER, SEMI), 11.0)
            ph = VGroup(ph_t, ph_s).arrange(DOWN, buff=0.25).move_to(ph_box)
            chart.add(ph_box, ph)
            self.play(FadeIn(ph_box), Write(ph_t), FadeIn(ph_s), run_time=1.6)

        self.until(32.6)
        self.play(FadeOut(chart), run_time=0.5)
        lines = VGroup(
            txt(f"{acc['photos']} photos, labelled before the run", 36, DUST, SEMI),
            VGroup(
                self.stat(f"{acc['issues_caught'][0]}/{acc['issues_caught'][1]}", "real issues detected", GREEN),
                self.stat(f"{acc['decoys_ignored'][0]}/{acc['decoys_ignored'][1]}", "clean decoys ignored", GREEN),
                self.stat(f"{acc['repeats_merged'][0]}/{acc['repeats_merged'][1]}", "repeats merged", GREEN),
                self.stat(f"{acc['category_right'][0]}/{acc['category_right'][1]}", "right trade", GREEN),
            ).arrange(RIGHT, buff=0.5),
        ).arrange(DOWN, buff=0.5)
        fit(lines, 13.2).move_to(DOWN * 0.2)
        self.play(FadeIn(lines[0]), LaggedStart(*[FadeIn(s, shift=UP * 0.2) for s in lines[1]], lag_ratio=0.25),
                  run_time=2.0)
        self.until(39.4)
        self.play(FadeOut(VGroup(title, lines)), run_time=0.6)
        self.until(40.0)

    def stat(self, big, small, color):
        return VGroup(txt(big, 84, color, HEAD), txt(small, 30, CHALK, SEMI)).arrange(DOWN, buff=0.12)

    # ------------------------------------------------------------------ 0:40–0:52
    def beat_agents(self):
        title = txt("Then the agents take over", 46, CHALK, HEAD).to_edge(UP, buff=0.55)
        ma = node("Managed Agent", "own sandbox", w=4.0, accent=GREEN).move_to(LEFT * 4.4 + UP * 0.6)
        pdf = node("report.pdf", "checked before sign-off", w=4.0, accent=GREEN).move_to(LEFT * 4.4 + DOWN * 2.0)
        a_pdf = arrow(ma.get_bottom(), pdf.get_top(), color=GREEN)
        retake = tape("Blurry photo: retake", FLAG, "#ffffff", size=26).next_to(a_pdf, RIGHT, buff=0.3)

        bk = node("Gemini 4 Live", "booking agent", w=3.0, accent=TAPE).move_to(RIGHT * 0.9 + UP * 0.6)
        pro = node("Plumber's phone", "incoming call", w=3.0, accent=AMBER).move_to(RIGHT * 5.45 + UP * 0.6)
        a_call = arrow(bk.get_right(), pro.get_left(), color=TAPE)
        a_back = arrow(pro.get_left() + DOWN * 0.35, bk.get_right() + DOWN * 0.35, color=AMBER)
        owner = node("You confirm", "slot and quote", w=3.6, accent=GREEN).move_to(RIGHT * 3.3 + DOWN * 2.0)
        a_ok = arrow(VGroup(bk, pro).get_bottom() + DOWN * 0.05, owner.get_top(), color=GREEN)

        self.play(FadeIn(title, shift=DOWN * 0.2), run_time=0.6)
        self.play(FadeIn(ma, shift=RIGHT * 0.2), run_time=0.7)
        self.play(GrowArrow(a_pdf), FadeIn(pdf, shift=UP * 0.2), run_time=0.9)
        self.play(FadeIn(retake, scale=1.4), run_time=0.6)
        self.until(46.0)
        self.play(FadeIn(bk, shift=RIGHT * 0.2), run_time=0.6)
        self.play(GrowArrow(a_call), FadeIn(pro, shift=LEFT * 0.2), run_time=0.9)
        ring = Circle(radius=0.5, color=AMBER, stroke_width=4).move_to(pro.get_top() + DOWN * 0.1)
        self.play(ring.animate.scale(2.0).set_stroke(opacity=0), run_time=0.7)
        self.play(GrowArrow(a_back), run_time=0.6)
        self.play(GrowArrow(a_ok), FadeIn(owner, shift=UP * 0.2), run_time=0.9)
        self.until(51.4)
        self.play(FadeOut(VGroup(title, ma, pdf, a_pdf, retake, bk, pro, a_call, a_back, owner, a_ok)), run_time=0.6)
        self.until(52.0)

    # ------------------------------------------------------------------ 0:52–1:00
    def beat_close(self):
        rows = VGroup(
            VGroup(tape("Gemini 4 Live", TAPE, TAPE_INK, 32), txt("talks to you, and to the plumber", 30)).arrange(RIGHT, buff=0.4),
            VGroup(tape("Decision 1", CHALK, "#2a2c2e", 32), txt("gates every frame in ~0.4 s", 30)).arrange(RIGHT, buff=0.4),
            VGroup(tape("Managed Agent", GREEN, GREEN_INK, 32), txt("builds and checks the report", 30)).arrange(RIGHT, buff=0.4),
            VGroup(tape("Gemini 4", AMBER, AMBER_INK, 32), txt("names and boxes every defect", 30)).arrange(RIGHT, buff=0.4),
        ).arrange(DOWN, buff=0.38, aligned_edge=LEFT)
        fit(rows).move_to(UP * 0.3)
        self.play(LaggedStart(*[FadeIn(r, shift=RIGHT * 0.3) for r in rows], lag_ratio=0.4), run_time=2.2)
        self.until(56.0)
        self.play(FadeOut(rows), run_time=0.5)
        brand = txt("DefectLah", 110, CHALK, HEAD)
        tag = txt("Point, say “this”, done.", 46, DUST, SEMI)
        end = VGroup(brand, tag).arrange(DOWN, buff=0.35)
        strip = tape("Built with Gemini", TAPE, TAPE_INK, 30).next_to(end, UP, buff=0.5)
        self.play(FadeIn(end, shift=UP * 0.2), FadeIn(strip, scale=1.5), run_time=1.0)
        self.until(60.0)

    def construct(self):
        self.beat_problem()
        self.beat_cascade()
        self.beat_numbers()
        self.beat_agents()
        self.beat_close()
