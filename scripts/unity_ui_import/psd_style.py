"""The look a layer's own settings describe: colours, sizes and effects someone would retype in Unity."""
from __future__ import annotations

import colorsys
import re

from psd_tools.constants import Tag
from psd_tools.terminology import Key

from .exporter import _text
from .source_tree import effectful

_FIELDS = ("color", "gradient", "highlight_color", "shadow_color", "opacity", "highlight_opacity", "shadow_opacity", "blend_mode",
           "position", "size", "distance", "choke", "depth", "angle", "scale", "reversed")


def hex_color(channels) -> str:
    """#RRGGBB from channels between 0 and 1."""
    return "#" + "".join(f"{round(min(max(value, 0), 1) * 255):02X}" for value in channels)


def _color(descriptor) -> str | None:
    if descriptor is None:
        return None
    if Key.Red in descriptor:
        return hex_color(float(descriptor[key]) / 255 for key in (Key.Red, Key.Green, Key.Blue))
    if Key.Hue in descriptor:
        hue, saturation, brightness = (float(descriptor[key]) for key in (Key.Hue, Key.Saturation, Key.Brightness))
        return hex_color(colorsys.hsv_to_rgb(hue / 360, saturation / 100, brightness / 100))
    return " ".join(f"{bytes(key).decode('latin-1').strip()}={value}" for key, value in descriptor.items())


def _gradient(descriptor) -> str | None:
    """The colour stops, such as "#FFFFFF 0% → #450F7C 100%"."""
    if descriptor is None or Key.Colors not in descriptor:
        return None
    return " → ".join(f"{_color(stop.get(Key.Color)) or 'foreground/background'} {float(stop[Key.Location]) / 40.96:.0f}%"
                      for stop in descriptor[Key.Colors])


def _paint(descriptor) -> dict:
    """A fill or stroke content: one colour or a gradient."""
    found = {"color": _color(descriptor.get(Key.Color)), "gradient": _gradient(descriptor.get(Key.Gradient))} if descriptor else {}
    return {key: value for key, value in found.items() if value}


def _effect(effect) -> dict:
    values = {}
    for name in _FIELDS:
        value = getattr(effect, name, None)
        if name.endswith("color"):
            value = _color(value)
        elif name == "gradient":
            value = _gradient(value)
        elif name == "angle" and hasattr(effect, "gradient") and effect.gradient is None:
            continue
        elif isinstance(value, float):
            value = round(value, 1)
        elif hasattr(value, "name"):
            value = value.name
        if value is not None:
            values[name.replace("_", " ")] = value
    return values


def layer_style(layer) -> dict[str, dict]:
    """Settings by what they belong to, such as {"text": {"color": "#450F7C"}, "stroke": {"size": 3.0}}."""
    style = {}
    if layer.kind == "type":
        text = _text(layer)

        def runs(value):
            # A text may mix styles; each one is named once, in reading order.
            return " / ".join(dict.fromkeys(value(run) for run in text["runs"]))
        style["text"] = {"color": runs(lambda run: hex_color(run["color"][key] for key in "rgb")), "font": runs(lambda run: run["font"]),
                       "size": runs(lambda run: f"{run['fontSize']:.1f}"), "alignment": text["alignment"]}
    blocks, stroke = layer.tagged_blocks, getattr(layer, "stroke", None)
    if stroke is None or stroke.fill_enabled:
        for tag in (Tag.SOLID_COLOR_SHEET_SETTING, Tag.GRADIENT_FILL_SETTING, Tag.VECTOR_STROKE_CONTENT_DATA):
            if paint := _paint(blocks.get_data(tag)):
                style["fill"] = paint
                break
    if stroke is not None and stroke.enabled:
        style["shape stroke"] = {**_paint(stroke.content), "width": round(stroke.line_width, 1)}
    counts = {}
    for effect in layer.effects if effectful(layer) else []:
        if effect.enabled:
            label = re.sub(r"(?<!^)(?=[A-Z])", " ", effect.name).lower()
            counts[label] = counts.get(label, 0) + 1
            style[label + (f" {counts[label]}" if counts[label] > 1 else "")] = _effect(effect)
    return style


def style_changes(old: dict[str, dict], new: dict[str, dict]) -> dict[str, list]:
    """Old and new value of each setting that differs; an effect that came or went is one entry."""
    changes = {}
    for part in dict.fromkeys([*old, *new]):
        first, second = old.get(part), new.get(part)
        if first is None or second is None:
            changes[part] = [first, second]
            continue
        for field in dict.fromkeys([*first, *second]):
            if first.get(field) != second.get(field):
                changes[f"{part} {field}"] = [first.get(field), second.get(field)]
    return changes
