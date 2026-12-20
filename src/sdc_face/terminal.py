"""Apresentação Rich com cor 24-bit e troca direta de expressão."""

import sys
import time
import colorsys
import re
import math
from contextlib import contextmanager

from rich.align import Align
from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.text import Text

from .expressions import EXPRESSION_NAMES, Expression
from .face import FaceFrame, render_expression


_HEX = re.compile(r"#([0-9a-fA-F]{6})")


def _shift_rgb(style: str, phase: float, role: str) -> str:
    """Move levemente o matiz dos elementos vivos, preservando o fundo RGB."""
    if phase == 0:
        return style
    if role not in {"eye", "pupil", "mouth", "brow", "spark", "frame"}:
        return style
    matches = list(_HEX.finditer(style))
    if not matches:
        return style
    pulse = 0.96 + 0.04 * math.sin(phase * math.tau)
    result = style
    for match in reversed(matches):
        value = match.group(1)
        rgb = tuple(int(value[i:i + 2], 16) / 255 for i in (0, 2, 4))
        hue, saturation, brightness = colorsys.rgb_to_hsv(*rgb)
        shifted = colorsys.hsv_to_rgb(hue, saturation, min(1.0, brightness * pulse))
        replacement = "#" + "".join(f"{round(channel * 255):02x}" for channel in shifted)
        result = result[:match.start()] + replacement + result[match.end():]
    return result


def frame_to_text(frame: FaceFrame, phase: float = 0.0) -> Text:
    output = Text()
    for y, row in enumerate(frame.cells):
        for cell in row:
            output.append(cell.char, style=_shift_rgb(cell.color, phase, cell.role))
        if y < frame.height - 1:
            output.append("\n")
    return output


def view(frame: FaceFrame, phase: float = 0.0, speech: str = "") -> Panel:
    content = [Align.center(frame_to_text(frame, phase))]
    if speech.strip():
        content.insert(0, Align.center(Text(f"‹ {speech.strip()} ›", style="bold #fff3a3")))
    return Panel(
        Group(*content),
        title="SDC FACE  •  CYN  •  LED READY",
        border_style="#e8bd45",
        padding=(1, 2),
    )


@contextmanager
def _keypress_mode():
    if not sys.stdin.isatty():
        yield None
        return
    import select
    import termios
    import tty

    old = termios.tcgetattr(sys.stdin)
    tty.setcbreak(sys.stdin.fileno())
    try:
        yield lambda: sys.stdin.read(1) if select.select([sys.stdin], [], [], 0)[0] else None
    finally:
        termios.tcsetattr(sys.stdin, termios.TCSADRAIN, old)


def run_demo(console: Console, speech: str = "", size: tuple[int, int] = (128, 80)) -> None:
    expressions = [Expression(name) for name in EXPRESSION_NAMES if name.startswith("cyn")] + [
        Expression(name) for name in EXPRESSION_NAMES if not name.startswith("cyn")
    ]
    index, blink, phase = 0, False, 0.0
    first_frame = render_expression(expressions[index], width=size[0], height=size[1])
    next_auto_change = time.monotonic() + 1.2
    with _keypress_mode() as read_key, Live(view(first_frame, speech=speech), console=console, refresh_per_second=20) as live:
        while True:
            key = read_key() if read_key else None
            if key and key.lower() == "q":
                return
            if key in (" ", "n", "N") or time.monotonic() >= next_auto_change:
                index = (index + 1) % len(expressions)
                next_auto_change = time.monotonic() + 1.2
            elif key in ("b", "B"):
                blink = not blink
            phase = (phase + 0.018) % 1.0
            now = time.monotonic()
            gaze = math.sin(now * 1.35)
            yaw = math.sin(now * 0.82) * 26.0
            pitch = math.sin(now * 0.38) * 5.0
            natural_blink = (now % 3.7) < 0.11
            mouth_open = (0.45 + 0.45 * math.sin(now * 13)) if speech else 0.0
            live.update(view(render_expression(expressions[index], blink=blink or natural_blink, gaze=gaze, yaw=yaw, pitch=pitch, mouth_open=mouth_open, width=size[0], height=size[1]), phase, speech))
            time.sleep(0.02)


def print_expression(console: Console, name: str, blink: bool = False, speech: str = "", yaw: float = 0.0, pitch: float = 0.0, mouth_open: float = 0.0, size: tuple[int, int] = (128, 80)) -> None:
    console.print(view(render_expression(name, blink=blink, yaw=yaw, pitch=pitch, mouth_open=mouth_open, width=size[0], height=size[1]), phase=0.15, speech=speech))
