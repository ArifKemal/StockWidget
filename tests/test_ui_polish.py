"""UI/grafik cilalama regresyon testleri: PIL eğri render, tipografi, kontrast, çakışma önleme."""

from __future__ import annotations

import unittest
from typing import Any

import detail_overlays
import rendering
import stock_widget as sw
import ui_kit


class RenderingAntiAliasTest(unittest.TestCase):
    def test_render_polyline_layer_solid_dashed_and_dot(self) -> None:
        img = rendering.render_polyline_layer(
            80,
            40,
            [
                {
                    "points": [(2, 30), (40, 10), (78, 22)],
                    "color": "#3ddc84",
                    "width": 1.6,
                    "end_dot": 2.5,
                    "end_dot_outline": "#14181f",
                },
                {
                    "points": [(2, 20), (40, 25), (78, 12)],
                    "color": "#e8b13f",
                    "width": 1.2,
                    "dash": (3.0, 2.0),
                },
            ],
        )
        self.assertEqual(img.size, (80, 40))
        self.assertEqual(img.mode, "RGBA")
        alpha_extrema = img.getchannel("A").getextrema()
        self.assertGreater(alpha_extrema[1], 0)

    def test_render_polyline_layer_short_input_safe(self) -> None:
        img = rendering.render_polyline_layer(40, 20, [{"points": [(5, 5)], "color": "#fff"}])
        self.assertEqual(img.size, (40, 20))
        self.assertEqual(img.getchannel("A").getextrema(), (0, 0))

    def test_render_area_curve_fill_and_nofill(self) -> None:
        pts = [(4.0, 30.0), (40.0, 15.0), (76.0, 8.0)]
        filled = rendering.render_area_curve(80, 40, pts, 38.0, "#3ddc84", "#1c222d", fill=True)
        plain = rendering.render_area_curve(80, 40, pts, 38.0, "#3ddc84", "#1c222d", fill=False)
        self.assertEqual(filled.size, (80, 40))
        self.assertEqual(plain.size, (80, 40))
        # Dolgulu görüntüde daha fazla opak/yarı-opak piksel olmalı
        filled_nz = sum(1 for a in filled.getchannel("A").tobytes() if a > 0)
        plain_nz = sum(1 for a in plain.getchannel("A").tobytes() if a > 0)
        self.assertGreater(filled_nz, plain_nz)

    def test_render_area_curve_short_input_safe(self) -> None:
        img = rendering.render_area_curve(50, 25, [(10.0, 10.0)], 24.0, "#fff", "#000")
        self.assertEqual(img.size, (50, 25))
        self.assertEqual(img.getchannel("A").getextrema(), (0, 0))


class TypographyAndContrastTest(unittest.TestCase):
    def tearDown(self) -> None:
        ui_kit.sync_fonts(mono="Consolas", boost=0)

    def test_ui_font_and_boost_propagation(self) -> None:
        ui_kit.sync_fonts(mono="Cascadia Mono", boost=0)
        self.assertEqual(ui_kit.ui_font(8, "bold"), ("Segoe UI", 8, "bold"))
        self.assertEqual(ui_kit.font_role("mono_body_b"), ("Cascadia Mono", 8, "bold"))

        ui_kit.sync_fonts(boost=2)
        self.assertEqual(ui_kit.ui_font(8, "bold"), ("Segoe UI", 10, "bold"))
        self.assertEqual(ui_kit.ui_font(6, "bold", scalable=False), ("Segoe UI", 6, "bold"))
        self.assertEqual(ui_kit.font_role("mono_price"), ("Cascadia Mono", 13, "bold"))
        self.assertEqual(ui_kit.ui_font(9, family="Segoe UI Symbol"), ("Segoe UI Symbol", 11))

    def test_contrast_fg(self) -> None:
        self.assertEqual(ui_kit.contrast_fg("#14181f"), "#ffffff")
        self.assertEqual(ui_kit.contrast_fg("#4c8dff"), "#ffffff")
        self.assertEqual(ui_kit.contrast_fg("#f2f5fa"), "#111111")
        self.assertEqual(ui_kit.contrast_fg("#e8b13f"), "#111111")


class OverlayCollisionTest(unittest.TestCase):
    def test_upper_alarm_offsets_when_sma_active(self) -> None:
        class _FakeVar:
            def __init__(self, v: bool) -> None:
                self._v = v

            def get(self) -> bool:
                return self._v

        class _FakeCanvas:
            def __init__(self) -> None:
                self.texts: list[tuple[float, float, str]] = []

            def create_text(self, x: float, y: float, **kw: Any) -> None:
                self.texts.append((x, y, str(kw.get("text", ""))))

            def create_line(self, *_a: Any, **_kw: Any) -> None:
                pass

        class _DummyPanel:
            symbol = "AAPL"
            tf = "1D"

            def __init__(self, sma_on: bool) -> None:
                self.canvas = _FakeCanvas()
                self.sma_var = _FakeVar(sma_on)
                self.vwap_var = _FakeVar(False)
                self._plot = {"raw_lo": 100.0, "raw_hi": 120.0}
                self.app = type("App", (), {"cfg": {"alarms": {"AAPL": {"above": 150.0}}}})()

            def s(self, v: float) -> float:
                return float(v)

            def _chart_y(self, _v: float) -> float | None:
                return None

        p_off = _DummyPanel(sma_on=False)
        p_on = _DummyPanel(sma_on=True)
        detail_overlays.draw_alarm_lines(p_off, {"currency": "USD"}, 100, 120, 20, 10, 200, 20, 100)
        detail_overlays.draw_alarm_lines(p_on, {"currency": "USD"}, 100, 120, 20, 10, 200, 20, 100)
        self.assertEqual(len(p_off.canvas.texts), 1)
        self.assertEqual(len(p_on.canvas.texts), 1)
        self.assertGreater(p_on.canvas.texts[0][1], p_off.canvas.texts[0][1])
        self.assertIsNotNone(sw.THEME)


if __name__ == "__main__":
    unittest.main()
