"""Entrada de eventos em tempo real para conectar LLM, fala e expressão ao rosto."""

from dataclasses import dataclass
import json
import math
import queue
import sys
import threading
import time

from rich.console import Console
from rich.live import Live

from .expressions import Expression
from .face import render_expression
from .terminal import view


@dataclass
class FaceState:
    expression: Expression = Expression.CYN
    speech: str = ""
    gaze: float = 0.0
    yaw: float = 0.0
    pitch: float = 0.0
    blink: bool = False
    mouth_open: float = 0.0
    audio_level: float | None = None
    last_token_at: float = 0.0
    finished: bool = False

    def apply(self, event: dict, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        kind = event.get("type")
        if kind == "token":
            chunk = event.get("text", "")
            if isinstance(chunk, str):
                self.speech = (self.speech + chunk)[-240:]
                self.last_token_at = now
        elif kind == "speech":
            text = event.get("text", "")
            if isinstance(text, str):
                self.speech = text[-240:]
                self.last_token_at = now
        elif kind == "expression":
            self.expression = Expression(event["value"])
        elif kind == "audio_level":
            self.audio_level = max(0.0, min(1.0, float(event["value"])))
        elif kind == "gaze":
            self.gaze = max(-1.0, min(1.0, float(event["value"])))
        elif kind == "yaw":
            self.yaw = max(-180.0, min(180.0, float(event["value"])))
        elif kind == "pitch":
            self.pitch = max(-85.0, min(85.0, float(event["value"])))
        elif kind == "blink":
            if isinstance(event["value"], bool):
                self.blink = event["value"]
        elif kind == "mouth_open":
            self.mouth_open = max(0.0, min(1.0, float(event["value"])))
        elif kind == "done":
            self.finished = True

    def mouth(self, now: float) -> float:
        if self.audio_level is not None:
            return self.audio_level
        if now - self.last_token_at < 0.28 and self.speech:
            return 0.35 + 0.55 * abs(math.sin(now * 18))
        return self.mouth_open


def _read_events(events: queue.Queue[dict]) -> None:
    for line in sys.stdin:
        try:
            value = json.loads(line)
            if isinstance(value, dict):
                events.put(value)
        except json.JSONDecodeError:
            continue
    events.put({"type": "done"})


def run_stream(console: Console, size: tuple[int, int] = (128, 80)) -> None:
    """Renderiza durante a chegada de JSONL sem bloquear a interface."""
    events: queue.Queue[dict] = queue.Queue()
    threading.Thread(target=_read_events, args=(events,), daemon=True).start()
    state = FaceState()
    last_render = 0.0
    with Live(view(render_expression(state.expression, width=size[0], height=size[1])), console=console, refresh_per_second=15) as live:
        while True:
            try:
                state.apply(events.get(timeout=0.03))
                while True:
                    state.apply(events.get_nowait())
            except queue.Empty:
                pass
            except (ValueError, KeyError, TypeError):
                continue
            now = time.monotonic()
            if now - last_render >= 1 / 12 or state.finished:
                frame = render_expression(
                    state.expression, gaze=state.gaze, yaw=state.yaw, pitch=state.pitch,
                    blink=state.blink or (now % 3.8 < 0.11),
                    mouth_open=state.mouth(now), width=size[0], height=size[1],
                )
                live.update(view(frame, speech=state.speech))
                last_render = now
            if state.finished:
                return
