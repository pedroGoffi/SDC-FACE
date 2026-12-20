"""Validação do contrato e das operações usadas pela API HTTP."""

import io
import json
from types import SimpleNamespace
import unittest

from sdc_face.api import EVENT_FIELDS, OPENAPI, FaceHandler, FaceStore, _dimension
from sdc_face.face import _render_pixels, render_expression, render_png_bytes


class APITest(unittest.TestCase):
    def test_http_routes_without_network_socket(self):
        class MemoryHandler(FaceHandler):
            def __init__(self, request, server):
                self.rfile = io.BytesIO(request)
                self.wfile = io.BytesIO()
                self.server = server
                self.client_address = ("local", 0)
                self.close_connection = True
                self.handle_one_request()

            def log_message(self, *_args):
                pass

        server = SimpleNamespace(store=FaceStore(), cors_origin=None)

        def send(method, path, payload=None):
            body = json.dumps(payload).encode() if payload is not None else b""
            request = (f"{method} {path} HTTP/1.1\r\nHost: localhost\r\n"
                       f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n").encode() + body
            response = MemoryHandler(request, server).wfile.getvalue()
            head, data = response.split(b"\r\n\r\n", 1)
            return int(head.split(b" ")[1]), data

        status, data = send("PATCH", "/v1/state", {"expression": "cyn_happy"})
        self.assertEqual((status, json.loads(data)["expression"]), (200, "cyn_happy"))
        status, data = send("POST", "/v1/events", {"type": "token", "text": "Oi"})
        self.assertEqual((status, json.loads(data)["speech"]), (200, "Oi"))
        status, data = send("GET", "/v1/frame.png?width=32&height=32")
        self.assertEqual(status, 200)
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        status, data = send("GET", "/v1/frame.json?width=32&height=32")
        self.assertEqual((status, json.loads(data)["pixel_width"]), (200, 32))
        status, data = send("GET", "/v1/openapi.json")
        self.assertEqual((status, json.loads(data)["openapi"]), (200, "3.1.0"))

    def test_state_events_and_frames(self):
        store = FaceStore()
        state = store.patch({"expression": "cyn_curious", "yaw": 22,
                             "speech": "Olá", "blink": True})
        self.assertEqual((state["expression"], state["yaw"], state["blink"]),
                         ("cyn_curious", 22, True))
        state = store.event({"type": "token", "text": " Pedro"})
        self.assertEqual(state["speech"], "Olá Pedro")
        self.assertEqual(state["revision"], 2)
        self.assertEqual(store.event({"type": "done"})["finished"], True)
        self.assertEqual(store.event({"type": "reset"})["speech"], "")

        data = render_png_bytes(state["expression"], yaw=state["yaw"],
                                blink=state["blink"], width=64, height=64)
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        frame = render_expression(state["expression"], width=32, height=32)
        self.assertEqual((frame.width, frame.height), (32, 16))

    def test_invalid_updates_do_not_mutate_state(self):
        store = FaceStore()
        before = store.snapshot()
        for changes in ({"yaw": 181}, {"expression": "unknown"},
                        {"bad": 1}, {"blink": 1}, {"mouth_open": float("nan")}):
            with self.assertRaises(ValueError):
                store.patch(changes)
        for event in ({"type": "token", "text": 42},
                      {"type": []}, {"type": "done", "value": 1}):
            with self.assertRaises(ValueError):
                store.event(event)
        self.assertEqual(before, store.snapshot())

    def test_schema_and_dimensions(self):
        self.assertEqual(OPENAPI["openapi"], "3.1.0")
        self.assertEqual(set(OPENAPI["paths"]), {
            "/v1/health", "/v1/capabilities", "/v1/state", "/v1/events",
            "/v1/events/stream", "/v1/frame.png", "/v1/frame.json", "/v1/openapi.json"})
        self.assertIn("audio_level", EVENT_FIELDS)
        self.assertEqual(_dimension({"width": ["128"]}, "width", 32, 320), 128)
        with self.assertRaises(ValueError):
            _dimension({"width": ["2000"]}, "width", 32, 320)

    def test_shell_is_neutral_white(self):
        pixels, roles, _ = _render_pixels("cyn", width=128, height=80)
        colors = [pixels[y][x] for y, row in enumerate(roles)
                  for x, role in enumerate(row) if role == "shell"]
        self.assertTrue(colors)
        for red, green, blue in colors:
            self.assertLessEqual(abs(red - green), 12)
            self.assertLessEqual(abs(green - blue), 12)
        self.assertGreater(sum(sum(color) for color in colors) / len(colors) / 3, 175)


if __name__ == "__main__":
    unittest.main()
