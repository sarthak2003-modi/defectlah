"""DefectLah architecture segment: 60 s at 1920x1080, built with Manim Community Edition.

Render:  manim -qh --fps 30 demo/arch/arch_scene.py Architecture
Numbers come only from demo/arch/numbers.json, which is filled from eval/results*.md and
eval/bench_results.md. If the benchmark is missing, the chart shows a clearly marked placeholder.
"""
import json
import random

import numpy as np
from pathlib import Path

from manim import (
    BOLD, DOWN, LEFT, ORIGIN, RIGHT, UP, AnimationGroup, Arrow, Circle, Create, Dot, FadeIn,
    FadeOut, GrowArrow, GrowFromEdge, ImageMobject, LaggedStart, Line, Polygon, Rectangle,
    RoundedRectangle, Scene, Succession, Text, VGroup, Write, config, rate_functions,
    MoveAlongPath,
    UpdateFromAlphaFunc,
    VMobject,
)

# v4 palette: deep blue-black night with saturated Gemini-style accents (user: "make it less sad").
config.background_color = "#0b1220"

CONCRETE = "#0b1220"   # background
SLAB = "#131d33"       # card / node base
SEAM = "#2b3a5c"       # neutral strokes
CHALK = "#f8fafc"      # main text
DUST = "#a9b6cf"       # secondary text
TAPE = "#4285f4"       # Gemini 4 Live / cascade blue
TAPE_INK = "#ffffff"
AMBER = "#fbbc04"      # Decision 1 yellow
AMBER_INK = "#2a1d00"
GREEN = "#34a853"      # Managed Agent green
GREEN_INK = "#ffffff"
FLAG = "#ff6b5b"       # Gemini 4 coral / plain bars
FLAG_INK = "#2b0703"
MONO = "DejaVu Sans Mono"
TILE_IMG = Path("/tmp/arch_assets/tile.jpg")


def mix(a, b, t):
    a, b = a.lstrip("#"), b.lstrip("#")
    ca = [int(a[i:i + 2], 16) for i in (0, 2, 4)]
    cb = [int(b[i:i + 2], 16) for i in (0, 2, 4)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(ca, cb))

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


class Group_(list):
    def add(self, *m):
        self.extend(m)


def fit(m, maxw=13.4):
    if m.width > maxw:
        m.scale_to_fit_width(maxw)
    return m


def node(title, sub=None, w=3.6, h=1.5, accent=SEAM, title_size=34, sub_size=24):
    box = RoundedRectangle(corner_radius=0.22, width=w, height=h, stroke_color=accent, stroke_width=5,
                           fill_color=mix(SLAB, accent, 0.16), fill_opacity=1)
    parts = [txt(title, title_size, CHALK, HEAD)]
    if sub:
        parts.append(txt(sub, sub_size, DUST, BODY))
    label = VGroup(*parts).arrange(DOWN, buff=0.12)
    if label.width > w - 0.3:
        label.scale_to_fit_width(w - 0.3)
    label.move_to(box)
    return VGroup(box, label)


def arrow(a, b, color=DUST, buff=0.12, width=8):
    return Arrow(a, b, buff=buff, stroke_width=width, color=color, max_tip_length_to_length_ratio=0.12,
                 max_stroke_width_to_length_ratio=8)


class Architecture(Scene):
    def until(self, t):
        """Wait until absolute time t (seconds) so beats line up with the voiceover."""
        now = self.renderer.time
        if t - now > 1 / 60:
            self.wait(t - now)

    def backdrop(self):
        """Soft colour glows behind everything (stays for the whole segment)."""
        glows = VGroup()
        for color, pos, radii in ((TAPE, LEFT * 5.2 + UP * 2.6, (4.6, 3.4, 2.2)),
                                  ("#8b5cf6", RIGHT * 5.4 + DOWN * 2.8, (4.8, 3.6, 2.4)),
                                  (GREEN, RIGHT * 6.2 + UP * 3.6, (2.6, 1.8))):
            for k, r in enumerate(radii):
                glows.add(Circle(radius=r, stroke_width=0, fill_color=color, fill_opacity=0.035 + 0.02 * k).move_to(pos))
        grid = VGroup(*[Line(LEFT * 7.2 + UP * y, RIGHT * 7.2 + UP * y, stroke_width=1, color=SEAM,
                             stroke_opacity=0.35) for y in (-3, -1.5, 0, 1.5, 3)])
        bg = VGroup(glows, grid)
        bg.set_z_index(-10)
        self.add(bg)

    # ------------------------------------------------------------------ 0:00–0:05
    def beat_problem(self):
        title = fit(txt("How DefectLah stays fast and cheap", 58, CHALK, HEAD)).to_edge(UP, buff=0.7)
        phone = node("Phone camera", "1 frame every second", w=3.9).move_to(LEFT * 4.6 + DOWN * 0.3)
        big = node("Big model", "on every frame", w=3.9, accent=FLAG).move_to(RIGHT * 4.2 + DOWN * 0.3)
        a = arrow(phone.get_right(), big.get_left(), color=CHALK)
        self.play(FadeIn(title, shift=DOWN * 0.2), FadeIn(phone, shift=RIGHT * 0.2),
                  FadeIn(big, shift=LEFT * 0.2), GrowArrow(a), run_time=0.9)
        random.seed(3)
        dots = [Dot(phone.get_right() + RIGHT * 0.1 + UP * random.uniform(-0.35, 0.35), radius=0.09, color=CHALK)
                for _ in range(12)]
        moves = [Succession(FadeIn(d, run_time=0.05), d.animate(run_time=0.8).move_to(big.get_left() + RIGHT * 0.25),
                            FadeOut(d, run_time=0.1)) for d in dots]
        tags = VGroup(txt("Slow", 44, FLAG, HEAD), txt("Expensive", 44, FLAG, HEAD)).arrange(RIGHT, buff=0.7)
        tags.next_to(big, DOWN, buff=0.45)
        self.play(LaggedStart(*moves, lag_ratio=0.14), run_time=2.2)
        self.play(FadeIn(tags, shift=UP * 0.15), run_time=0.5)
        self.until(4.5)
        self.play(FadeOut(VGroup(title, phone, big, a, tags)), run_time=0.5)
        self.until(5.0)

    # ------------------------------------------------------------------ 0:05–0:19
    def beat_cascade(self):
        live = node("Gemini 4 Live", "talks with you and watches", w=4.7, accent=TAPE).move_to(UP * 2.75 + LEFT * 3.0)
        phone = node("Phone", "camera and voice", w=2.6, accent=CHALK).move_to(LEFT * 5.75 + DOWN * 0.7)
        gate_box = RoundedRectangle(corner_radius=0.22, width=3.5, height=3.3, stroke_color=AMBER, stroke_width=7,
                                    fill_color=mix(SLAB, AMBER, 0.14), fill_opacity=1).move_to(LEFT * 1.85 + DOWN * 0.7)
        gate_t = txt("Decision 1", 40, CHALK, HEAD).next_to(gate_box.get_top(), DOWN, buff=0.28)
        gate_s = txt("every frame, ~0.4 s", 26, AMBER, SEMI).next_to(gate_t, DOWN, buff=0.1)
        qs = VGroup(txt("Defect?", 26), txt("Usable photo?", 26), txt("Logged already?", 26)).arrange(
            DOWN, buff=0.08, aligned_edge=LEFT).next_to(gate_s, DOWN, buff=0.2)
        gate = VGroup(gate_box, gate_t, gate_s, qs)
        g4 = node("Gemini 4", "names, boxes, routes", w=2.8, accent=FLAG).move_to(RIGHT * 2.1 + DOWN * 0.7)
        card_box = RoundedRectangle(corner_radius=0.18, width=2.6, height=1.9, stroke_color=CHALK, stroke_width=3,
                                    fill_color=SLAB, fill_opacity=1).move_to(RIGHT * 5.6 + DOWN * 0.7)
        crack = VGroup(Line(card_box.get_center() + UP * 0.45 + LEFT * 0.5, card_box.get_center() + LEFT * 0.1,
                            color=DUST, stroke_width=4),
                       Line(card_box.get_center() + LEFT * 0.1, card_box.get_center() + DOWN * 0.15 + RIGHT * 0.45,
                            color=DUST, stroke_width=4))
        box_hl = Rectangle(width=1.35, height=0.95, stroke_color=TAPE, stroke_width=7).move_to(
            card_box.get_center() + UP * 0.12)
        card_tape = tape("#1", size=28).move_to(card_box.get_corner(UP + LEFT) + RIGHT * 0.35 + DOWN * 0.08)
        card_l = txt("Crack, floor tile", 22, CHALK, SEMI).next_to(card_box.get_bottom(), UP, buff=0.12)
        card = VGroup(card_box, crack, box_hl, card_tape, card_l)

        a_live = arrow(live.get_bottom() + LEFT * 1.4, phone.get_top() + RIGHT * 0.3, color=TAPE)
        a_voice = txt("voice", 26, TAPE, SEMI).next_to(a_live, LEFT, buff=0.1)
        a_this = arrow(live.get_bottom() + RIGHT * 1.2, gate_box.get_top() + LEFT * 0.4, color=TAPE)
        a_this_t = txt("you say “this”", 26, TAPE, SEMI).next_to(a_this, RIGHT, buff=0.1)
        a1 = arrow(phone.get_right(), gate_box.get_left(), color=CHALK)
        a2 = arrow(gate_box.get_right(), g4.get_left(), color=FLAG)
        a3 = arrow(g4.get_right(), card_box.get_left(), color=FLAG)
        only = txt("only frames that pass", 28, FLAG, SEMI).next_to(g4, UP, buff=0.3)
        # Keep every node at least ~0.4 units inside the frame.
        VGroup(live, phone, gate, g4, card, a_live, a_voice, a_this, a_this_t, a1, a2, a3, only).scale(
            0.94, about_point=ORIGIN).shift(RIGHT * 0.06)

        self.play(FadeIn(live, shift=DOWN * 0.2), FadeIn(phone, shift=RIGHT * 0.2), GrowArrow(a_live),
                  FadeIn(a_voice), run_time=1.0)
        self.play(GrowArrow(a1), FadeIn(gate_box), Write(gate_t), FadeIn(gate_s), run_time=1.0)
        self.play(LaggedStart(*[FadeIn(q, shift=RIGHT * 0.15) for q in qs], lag_ratio=0.3), run_time=1.0)
        self.play(GrowArrow(a_this), FadeIn(a_this_t), run_time=0.6)

        random.seed(7)
        start = phone.get_right() + RIGHT * 0.15
        left_x = gate_box.get_left()[0] + 0.14
        right_x = gate_box.get_right()[0] - 0.14
        tray_y = gate_box.get_bottom()[1] + 0.3
        mid_y = gate_box.get_center()[1]
        passing = {4, 11, 17}
        anims = []
        for i in range(20):
            d = Dot(start + UP * random.uniform(-0.25, 0.25), radius=0.08, color=CHALK)
            # Enter below the question text, rest in a tray under it; passing dots leave at the
            # bottom-right corner and go straight to Gemini 4, never crossing any text.
            entry = np.array([gate_box.get_left()[0] - 0.35, tray_y, 0])
            drop = np.array([left_x, tray_y, 0])
            p0 = d.get_center()
            if i in passing:
                pts = [p0, entry, drop, np.array([right_x, tray_y, 0]),
                       np.array([gate_box.get_right()[0] + 0.3, tray_y, 0]), g4.get_left() + LEFT * 0.08]
                turn = 0.45
            else:
                rest = np.array([random.uniform(left_x + 0.35, right_x - 0.6), tray_y + random.uniform(-0.08, 0.08), 0])
                pts = [p0, entry, drop, rest]
                turn = 0.6
            path = VMobject().set_points_as_corners(pts)
            col_from, col_to = (CHALK, FLAG) if i in passing else (CHALK, SEAM)
            anims.append(Succession(
                FadeIn(d, run_time=0.05),
                AnimationGroup(
                    MoveAlongPath(d, path, rate_func=rate_functions.linear),
                    UpdateFromAlphaFunc(d, lambda m, al, c0=col_from, c1=col_to, t=turn: m.set_color(c1 if al > t else c0)),
                    run_time=1.5 if i in passing else 1.0),
                FadeOut(d, run_time=0.1 if i in passing else 0.5)))
        self.play(GrowArrow(a2), FadeIn(only), FadeIn(g4, shift=LEFT * 0.2), run_time=0.8)
        stop = txt("most frames stop here", 30, AMBER, SEMI).next_to(gate_box, DOWN, buff=0.3)
        self.play(LaggedStart(*anims, lag_ratio=0.11), FadeIn(stop, run_time=0.8), run_time=3.8)
        self.play(GrowArrow(a3), FadeIn(card_box), Create(crack), run_time=0.7)
        self.play(Create(box_hl), FadeIn(card_tape, scale=1.6), FadeIn(card_l), run_time=0.7)
        self.until(18.5)
        self.play(FadeOut(VGroup(live, phone, gate, g4, card, a_live, a_voice, a_this, a_this_t, a1, a2, a3,
                                 only, stop)), run_time=0.5)
        self.until(19.0)

    # ------------------------------------------------------------------ 0:19–0:31  example input -> output
    def io_card(self, name, color, ink, inputs, outputs, image=None, box=None, note=None):
        """One model's real input and output, side by side. Values come from today's runs."""
        head = tape(name, color, ink, 40, angle=-0.03).to_corner(UP + LEFT, buff=0.6)
        sub = txt("real input → real output", 26, DUST, SEMI).next_to(head, RIGHT, buff=0.4)
        panel_in = RoundedRectangle(corner_radius=0.22, width=5.6, height=5.2, stroke_color=SEAM, stroke_width=3,
                                    fill_color=SLAB, fill_opacity=1).move_to(LEFT * 3.65 + DOWN * 0.55)
        panel_out = RoundedRectangle(corner_radius=0.22, width=6.6, height=5.2, stroke_color=color, stroke_width=5,
                                     fill_color=mix(SLAB, color, 0.12), fill_opacity=1).move_to(RIGHT * 3.25 + DOWN * 0.55)
        lab_in = txt("INPUT", 24, DUST, HEAD).next_to(panel_in.get_corner(UP + LEFT), DOWN + RIGHT, buff=0.25)
        lab_out = txt("OUTPUT", 24, color, HEAD).next_to(panel_out.get_corner(UP + LEFT), DOWN + RIGHT, buff=0.25)
        a = arrow(panel_in.get_right(), panel_out.get_left(), color=color, buff=0.08)

        in_items = Group_()
        if image is not None and TILE_IMG.exists():
            img = ImageMobject(str(TILE_IMG))
            img.height = 2.9 if inputs else 3.6
            img.move_to(panel_in.get_center() + (UP * 0.55 if inputs else UP * 0.0))
            in_items.add(img)
            if box:
                y0, x0, y1, x1 = box
                w, h = img.width, img.height
                tl = img.get_corner(UP + LEFT)
                rect = Rectangle(width=(x1 - x0) / 1000 * w, height=(y1 - y0) / 1000 * h, stroke_color=TAPE,
                                 stroke_width=7)
                rect.move_to(tl + RIGHT * (x0 + x1) / 2000 * w + DOWN * (y0 + y1) / 2000 * h)
                self._pending_box = rect
        if image is not None and TILE_IMG.exists() and inputs:
            lines_in = VGroup(*[txt(t, 28, CHALK, SEMI) for t in inputs]).arrange(DOWN, buff=0.1)
            lines_in.next_to(in_items[0], DOWN, buff=0.22)
            if lines_in.width > 5.0:
                lines_in.scale_to_fit_width(5.0)
        else:
            lines_in = VGroup(*[txt(t, 36, CHALK, SEMI) for t in inputs]).arrange(DOWN, buff=0.2, aligned_edge=LEFT)
            lines_in.move_to(panel_in.get_center() + DOWN * 0.1)
            if lines_in.width > 5.0:
                lines_in.scale_to_fit_width(5.0)
        code = VGroup(*[Text(t, font=MONO, font_size=28, color=CHALK) for t in outputs]).arrange(
            DOWN, buff=0.16, aligned_edge=LEFT)
        if code.width > 6.0:
            code.scale_to_fit_width(6.0)
        code.move_to(panel_out.get_center() + DOWN * 0.15).align_to(panel_out.get_left() + RIGHT * 0.35, LEFT)
        foot = txt(note, 24, color, SEMI).next_to(panel_out, DOWN, buff=0.18) if note else None
        return head, sub, panel_in, panel_out, lab_in, lab_out, a, in_items, lines_in, code, foot

    def show_card(self, parts, hold_until, has_box=False):
        head, sub, panel_in, panel_out, lab_in, lab_out, a, in_items, lines_in, code, foot = parts
        self.play(FadeIn(head, shift=RIGHT * 0.2), FadeIn(sub), FadeIn(panel_in), FadeIn(lab_in),
                  *[FadeIn(m) for m in in_items], FadeIn(lines_in), run_time=0.6)
        self.play(GrowArrow(a), FadeIn(panel_out), FadeIn(lab_out), run_time=0.45)
        self.play(LaggedStart(*[FadeIn(l, shift=RIGHT * 0.1) for l in code], lag_ratio=0.22),
                  *([Create(self._pending_box)] if has_box else []),
                  *([FadeIn(foot)] if foot is not None else []), run_time=1.0)
        self.until(hold_until)
        mobs = [head, sub, panel_in, panel_out, lab_in, lab_out, a, lines_in, code] + list(in_items)
        if foot is not None:
            mobs.append(foot)
        if has_box:
            mobs.append(self._pending_box)
        self.play(*[FadeOut(m) for m in mobs], run_time=0.35)

    def beat_io(self):
        ex = NUMBERS["io"]
        self.wait(0.3)
        # Gemini 4 Live: your words + the camera -> a tool call
        live = ex["live"]
        self.show_card(self.io_card("Gemini 4 Live", TAPE, TAPE_INK,
                                    live["said_lines"] + ["+ camera frame"],
                                    ["log_defect({", f'  room: "{live["room"]}",', f'  note: "{live["note"]}"', "})"],
                                    note="a tool call, while it keeps talking"), 22.0)
        dec = ex["decision"]
        self.show_card(self.io_card("Decision 1", AMBER, AMBER_INK,
                                    ["Is it a defect?", "Usable photo?", "Logged already?"],
                                    ["{", f"  is_defect: {dec['defect']:.2f},", f"  usable:    {dec['usable']:.2f},",
                                     f'  which:     "{dec["which"]}"', "}"],
                                    image=True, note=f"answered in {dec['ms']} ms"), 25.0)
        g4 = ex["gemini4"]
        self.show_card(self.io_card("Gemini 4", FLAG, FLAG_INK, [],
                                    g4["out"],
                                    image=True, box=g4["box_2d"], note=f"named and boxed in {g4['s']:.1f} s"),
                       28.2, has_box=True)
        ma = ex["agent"]
        self.show_card(self.io_card("Managed Agent", GREEN, GREEN_INK,
                                    ["defects.json", "+ photos", "+ the report skill"],
                                    [line for line in ma["out"]],
                                    note=ma["note"]), 30.6)
        self.until(31.0)

    # ------------------------------------------------------------------ 0:31–0:37
    def beat_numbers(self):
        bench = NUMBERS.get("bench")
        title = fit(txt("Measured on the live app", 48, CHALK, HEAD)).to_edge(UP, buff=0.5)
        self.play(FadeIn(title, shift=DOWN * 0.2), run_time=0.45)
        chart = VGroup()
        rows = bench["rows"][:3]
        legend = VGroup(
            VGroup(Rectangle(width=0.42, height=0.3, fill_color=FLAG, fill_opacity=1, stroke_width=0),
                   txt("Every frame to Gemini 4", 28, CHALK)).arrange(RIGHT, buff=0.2),
            VGroup(Rectangle(width=0.42, height=0.3, fill_color=TAPE, fill_opacity=1, stroke_width=0),
                   txt("DefectLah cascade", 28, CHALK)).arrange(RIGHT, buff=0.2),
        ).arrange(RIGHT, buff=0.9).next_to(title, DOWN, buff=0.4)
        gridlines = VGroup(*[Line(UP * 1.9, DOWN * 2.9, stroke_width=1.5, color=CHALK, stroke_opacity=0.18).move_to(
            LEFT * 1.4 + RIGHT * (6.2 * f) + DOWN * 0.5) for f in (0.25, 0.5, 0.75, 1.0)])
        groups, grows = [], []
        for r in rows:
            hi = max(float(r["plain"]), float(r["cascade"]), 1e-9)
            fmt = r.get("fmt", "{:g}")
            label = txt(r["label"], 30, CHALK, SEMI, line_spacing=0.8)
            bars = VGroup()
            for key, col in (("plain", FLAG), ("cascade", TAPE)):
                v = float(r[key])
                wbar = max(0.06, 6.2 * v / hi)
                bar = RoundedRectangle(corner_radius=0.08, width=wbar, height=0.44, fill_color=col, fill_opacity=1,
                                       stroke_width=0)
                val = txt(fmt.format(v), 28, CHALK, HEAD)
                bars.add(VGroup(bar, val))
            groups.append((label, bars))
        y = 1.15
        for label, bars in groups:
            label.move_to(LEFT * 4.6 + UP * y).align_to(LEFT * 6.6, LEFT)
            for k, b in enumerate(bars):
                bar, val = b
                bar.move_to(LEFT * 1.4 + UP * (y + 0.26 - 0.54 * k), aligned_edge=LEFT)
                bar.align_to(LEFT * 1.4, LEFT)
                val.next_to(bar, RIGHT, buff=0.2)
                grows.append(AnimationGroup(GrowFromEdge(bar, LEFT), FadeIn(val)))
            chart.add(label, bars)
            y -= 1.45
        self.play(FadeIn(legend), FadeIn(gridlines), LaggedStart(*[FadeIn(lbl) for lbl, _ in groups], lag_ratio=0.2),
                  run_time=0.7)
        self.play(LaggedStart(*grows, lag_ratio=0.22), run_time=2.4)
        chart.add(legend, gridlines)
        self.until(36.5)
        self.play(FadeOut(chart), FadeOut(title), run_time=0.5)
        self.until(37.0)

    # ------------------------------------------------------------------ 0:37–0:43
    def beat_accuracy(self):
        acc = NUMBERS["accuracy_v2"]
        title = fit(txt("Accuracy, labelled before the run", 48, CHALK, HEAD)).to_edge(UP, buff=0.5)
        sub = txt(acc["subtitle"], 34, DUST, SEMI).next_to(title, DOWN, buff=0.3)
        cells = [self.stat(s["big"], s["small"], GREEN) for s in acc["stats"]]
        stats = VGroup(VGroup(*cells[:2]).arrange(RIGHT, buff=0.45), VGroup(*cells[2:]).arrange(RIGHT, buff=0.45)
                       ).arrange(DOWN, buff=0.35)
        fit(stats, 12.6).next_to(sub, DOWN, buff=0.45)
        extra = fit(txt(acc.get("extra", ""), 28, DUST, SEMI), 12.6).next_to(stats, DOWN, buff=0.3) if acc.get("extra") else None
        self.play(FadeIn(title, shift=DOWN * 0.2), FadeIn(sub), run_time=0.5)
        self.play(LaggedStart(*[FadeIn(s, shift=UP * 0.2) for s in stats], lag_ratio=0.2),
                  *([FadeIn(extra)] if extra else []), run_time=1.6)
        self.until(42.5)
        self.play(FadeOut(VGroup(title, sub, stats, *([extra] if extra else []))), run_time=0.5)
        self.until(43.0)

    def stat(self, big, small, color):
        card = VGroup(txt(big, 84, color, HEAD), txt(small, 30, CHALK, SEMI)).arrange(DOWN, buff=0.12)
        if card.width > 5.6:
            card.scale_to_fit_width(5.6)
        bg = RoundedRectangle(corner_radius=0.22, width=6.0, height=2.1, stroke_color=color, stroke_width=2,
                              stroke_opacity=0.5, fill_color=mix(SLAB, color, 0.14), fill_opacity=1).move_to(card)
        return VGroup(bg, card)

    # ------------------------------------------------------------------ 0:43–0:50.5
    def beat_agents(self):
        title = txt("Then the agents take over", 48, CHALK, HEAD).to_edge(UP, buff=0.55)
        ma = node("Managed Agent", "own sandbox", w=4.0, accent=GREEN).move_to(LEFT * 4.4 + UP * 0.6)
        pdf = node("report.pdf", "checked before sign-off", w=4.0, accent=GREEN).move_to(LEFT * 4.4 + DOWN * 2.0)
        a_pdf = arrow(ma.get_bottom(), pdf.get_top(), color=GREEN)
        retake = tape("Blurry photo: retake", FLAG, FLAG_INK, size=26).next_to(a_pdf, RIGHT, buff=0.3)
        bk = node("Gemini 4 Live", "booking agent", w=3.0, accent=TAPE).move_to(RIGHT * 0.9 + UP * 0.6)
        pro = node("Plumber's phone", "incoming call", w=3.0, accent=AMBER).move_to(RIGHT * 5.45 + UP * 0.6)
        a_call = arrow(bk.get_right(), pro.get_left(), color=TAPE)
        a_back = arrow(pro.get_left() + DOWN * 0.35, bk.get_right() + DOWN * 0.35, color=AMBER)
        owner = node("You confirm", "slot and quote", w=3.6, accent=GREEN).move_to(RIGHT * 3.3 + DOWN * 2.0)
        a_ok = arrow(VGroup(bk, pro).get_bottom() + DOWN * 0.05, owner.get_top(), color=GREEN)
        self.play(FadeIn(title, shift=DOWN * 0.2), FadeIn(ma, shift=RIGHT * 0.2), run_time=0.6)
        self.play(GrowArrow(a_pdf), FadeIn(pdf, shift=UP * 0.2), FadeIn(retake, scale=1.4), run_time=0.8)
        self.until(45.6)
        self.play(FadeIn(bk, shift=RIGHT * 0.2), GrowArrow(a_call), FadeIn(pro, shift=LEFT * 0.2), run_time=0.8)
        ring = Circle(radius=0.5, color=AMBER, stroke_width=5).move_to(pro.get_top() + DOWN * 0.1)
        self.play(ring.animate.scale(2.0).set_stroke(opacity=0), run_time=0.6)
        self.play(GrowArrow(a_back), run_time=0.5)
        self.play(GrowArrow(a_ok), FadeIn(owner, shift=UP * 0.2), run_time=0.8)
        self.until(50.0)
        self.play(FadeOut(VGroup(title, ma, pdf, a_pdf, retake, bk, pro, a_call, a_back, owner, a_ok)), run_time=0.5)
        self.until(50.5)

    # ------------------------------------------------------------------ 0:50.5–1:00
    def beat_close(self):
        rows = VGroup(
            VGroup(tape("Gemini 4 Live", TAPE, TAPE_INK, 34), txt("talks to you, and to the plumber", 32)).arrange(RIGHT, buff=0.4),
            VGroup(tape("Decision 1", AMBER, AMBER_INK, 34), txt("gates every frame in ~0.4 s", 32)).arrange(RIGHT, buff=0.4),
            VGroup(tape("Gemini 4", FLAG, FLAG_INK, 34), txt("names and boxes every defect", 32)).arrange(RIGHT, buff=0.4),
            VGroup(tape("Managed Agent", GREEN, GREEN_INK, 34), txt("builds and checks the report", 32)).arrange(RIGHT, buff=0.4),
        ).arrange(DOWN, buff=0.4, aligned_edge=LEFT)
        fit(rows).move_to(UP * 0.2)
        self.play(LaggedStart(*[FadeIn(r, shift=RIGHT * 0.3) for r in rows], lag_ratio=0.35), run_time=2.0)
        self.until(55.6)
        self.play(FadeOut(rows), run_time=0.5)
        brand = txt("DefectLah", 120, CHALK, HEAD)
        tag = txt("Point, say “this”, done.", 48, DUST, SEMI)
        end = VGroup(brand, tag).arrange(DOWN, buff=0.35)
        strip = tape("Built with Gemini", TAPE, TAPE_INK, 32).next_to(end, UP, buff=0.5)
        self.play(FadeIn(end, shift=UP * 0.2), FadeIn(strip, scale=1.5), run_time=1.0)
        self.until(60.0)

    def construct(self):
        self.backdrop()
        self.beat_problem()
        self.beat_cascade()
        self.beat_io()
        self.beat_numbers()
        self.beat_accuracy()
        self.beat_agents()
        self.beat_close()
