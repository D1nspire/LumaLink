"""Colour algorithms retained from the existing LED Lamp Controller."""
import colorsys
import json
from pathlib import Path
SETTINGS_FILE = Path(__file__).parent / "data" / "calibration.json"

class ColorTools:
    @staticmethod
    def load_calibration(raw=None):
        identity = {
            "red": [255, 0, 0],
            "yellow": [255, 255, 0],
            "green": [0, 255, 0],
            "cyan": [0, 255, 255],
            "blue": [0, 0, 255],
            "magenta": [255, 0, 255],
            "white": [255, 255, 255],
        }
        defaults = {
            "screen_interval_ms": 120,
            "transition_ms": 300,
            "red": 100,
            "green": 100,
            "blue": 100,
            "anchors": {name: value[:] for name, value in identity.items()},
        }
        try:
            saved = raw if raw is not None else json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if not isinstance(saved, dict):
                return defaults
            for key, allowed in (
                ("screen_exit", ("Вернуть прежний свет", "Оставить цвет кадра", "Выключить")),
                ("screen_hold", ("0", "100", "200", "350")),
                ("screen_dark", ("Выкл.", "5", "10", "20")),
            ):
                if saved.get(key) in allowed:
                    defaults[key] = saved[key]

            def valid_rgb(value):
                return isinstance(value, list) and len(value) == 3 and all(
                    type(channel) is int and 0 <= channel <= 255 for channel in value
                )

            recent = saved.get("recent_colors")
            if isinstance(recent, list):
                defaults["recent_colors"] = [rgb for rgb in recent if valid_rgb(rgb)][:6]
            if valid_rgb(saved.get("pinned_color")):
                defaults["pinned_color"] = saved["pinned_color"]
            defaults["transition_ms"] = max(0, min(1000, int(saved.get("transition_ms", 300))))
            defaults["screen_interval_ms"] = max(1, min(200, int(saved.get("screen_interval_ms", 120))))
            for channel in ("red", "green", "blue"):
                defaults[channel] = max(40, min(160, int(saved.get(channel, 100))))
            saved_anchors = saved.get("anchors")
            if isinstance(saved_anchors, dict):
                for name, fallback in identity.items():
                    value = saved_anchors.get(name, fallback)
                    if isinstance(value, list) and len(value) == 3:
                        defaults["anchors"][name] = [
                            max(0, min(255, int(component))) for component in value
                        ]
            else:
                # Migrate the original three-channel white-balance profile into
                # the new multi-colour profile without changing its appearance.
                gains = [defaults["red"], defaults["green"], defaults["blue"]]
                for name, value in identity.items():
                    defaults["anchors"][name] = [
                        max(0, min(255, round(component * gain / 100)))
                        for component, gain in zip(value, gains)
                    ]
                defaults.update(red=100, green=100, blue=100)
        except (OSError, ValueError, TypeError):
            pass
        return defaults

    def apply_calibration(self, rgb):
        red, green, blue = (max(0, min(255, int(value))) for value in rgb)
        hue, saturation, value = colorsys.rgb_to_hsv(
            red / 255.0, green / 255.0, blue / 255.0
        )
        if value <= 0:
            return (0, 0, 0)

        anchors = self.calibration["anchors"]
        names = ("red", "yellow", "green", "cyan", "blue", "magenta")
        position = hue * 6.0
        left_index = int(position) % 6
        blend = position - int(position)
        left = anchors[names[left_index]]
        right = anchors[names[(left_index + 1) % 6]]
        chromatic = [
            left[channel] * (1.0 - blend) + right[channel] * blend
            for channel in range(3)
        ]
        white = anchors["white"]
        mapped = [
            value * (white[channel] * (1.0 - saturation) + chromatic[channel] * saturation)
            for channel in range(3)
        ]
        return tuple(
            max(0, min(255, round(component * self.calibration[channel] / 100)))
            for component, channel in zip(mapped, ("red", "green", "blue"))
        )

    @staticmethod
    def analyse_screen_color(image):
        """Return a vivid representative colour from the entire screen."""
        pixels = list(image.getdata())
        hue_bins = [0.0] * 24
        colourful = []
        neutral_sum = [0.0, 0.0, 0.0]
        neutral_weight = 0.0

        for red, green, blue in pixels:
            hue, saturation, value = colorsys.rgb_to_hsv(
                red / 255.0, green / 255.0, blue / 255.0
            )
            # Ignore almost-black pixels such as cinema bars.
            if value < 0.035:
                continue
            if saturation >= 0.16:
                weight = (saturation ** 1.7) * (0.20 + value)
                bin_index = int(hue * len(hue_bins)) % len(hue_bins)
                hue_bins[bin_index] += weight
                colourful.append((hue, saturation, value, red, green, blue, weight))
            else:
                weight = 0.12 + value
                neutral_sum[0] += red * weight
                neutral_sum[1] += green * weight
                neutral_sum[2] += blue * weight
                neutral_weight += weight

        colour_coverage = len(colourful) / max(1, len(pixels))
        if colourful and colour_coverage >= 0.018:
            winner = max(range(len(hue_bins)), key=hue_bins.__getitem__)
            selected = []
            for item in colourful:
                item_bin = int(item[0] * len(hue_bins)) % len(hue_bins)
                distance = min(
                    (item_bin - winner) % len(hue_bins),
                    (winner - item_bin) % len(hue_bins),
                )
                if distance <= 1:
                    selected.append(item)

            total = sum(item[6] for item in selected) or 1.0
            red = sum(item[3] * item[6] for item in selected) / total
            green = sum(item[4] * item[6] for item in selected) / total
            blue = sum(item[5] * item[6] for item in selected) / total
            hue, saturation, value = colorsys.rgb_to_hsv(red / 255, green / 255, blue / 255)
            # Compensate for the relatively low light output of a 30 LED/m strip:
            # favour richer colours and lift darker film scenes without clipping.
            saturation = min(1.0, max(0.48, saturation * 1.48))
            value = min(1.0, max(0.16, value * 1.16 + 0.035))
            red, green, blue = colorsys.hsv_to_rgb(hue, saturation, value)
            return tuple(round(channel * 255) for channel in (red, green, blue))

        if neutral_weight:
            return tuple(round(channel / neutral_weight) for channel in neutral_sum)
        return (0, 0, 0)
