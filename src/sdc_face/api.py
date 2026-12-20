"""API HTTP v1 para integrar conversa, voz, expressões e displays."""

from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import threading
from urllib.parse import parse_qs, urlsplit

from .expressions import EXPRESSION_NAMES, Expression
from .face import render_expression, render_png_bytes

VERSION = "1.0"
FIELDS = {"expression", "speech", "gaze", "yaw", "pitch", "blink", "mouth_open", "audio_level"}
EVENT_FIELDS = {
    "token": "text", "speech": "text", "expression": "value",
    "gaze": "value", "yaw": "value", "pitch": "value", "blink": "value",
    "mouth_open": "value", "audio_level": "value", "done": None, "reset": None,
}

OPENAPI = {
    "openapi": "3.1.0",
    "info": {"title": "SDC FACE API", "version": VERSION,
             "description": "Controle local do rosto da Cyn. Estado e eventos são compartilhados entre clientes."},
    "servers": [{"url": "http://127.0.0.1:8765"}],
    "paths": {
        "/v1/health": {"get": {"summary": "Verificar disponibilidade", "responses": {"200": {"description": "Online"}}}},
        "/v1/capabilities": {"get": {"summary": "Listar expressões, eventos e formatos", "responses": {"200": {"description": "Capacidades"}}}},
        "/v1/state": {
            "get": {"summary": "Ler estado e revisão", "responses": {"200": {"description": "Estado atual"}}},
            "patch": {"summary": "Atualizar campos do estado de forma atômica",
                      "requestBody": {"required": True, "content": {"application/json": {"schema": {"$ref": "#/components/schemas/StatePatch"}}}},
                      "responses": {"200": {"description": "Estado atualizado"}, "400": {"description": "Dados inválidos"}}},
        },
        "/v1/events": {"post": {"summary": "Enviar token, fala, expressão, sinal de áudio ou término",
                                  "requestBody": {"required": True, "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Event"}}}},
                                  "responses": {"200": {"description": "Estado atualizado"}, "400": {"description": "Evento inválido"}}}},
        "/v1/events/stream": {"get": {"summary": "Receber estados em Server-Sent Events",
                                       "responses": {"200": {"description": "Eventos state com id da revisão",
                                                              "content": {"text/event-stream": {"schema": {"type": "string"}}}}}}},
        "/v1/frame.png": {"get": {"summary": "Renderizar PNG do estado atual",
                                     "parameters": [{"$ref": "#/components/parameters/width"}, {"$ref": "#/components/parameters/height"}],
                                     "responses": {"200": {"description": "Imagem", "content": {"image/png": {"schema": {"type": "string", "format": "binary"}}}}}}},
        "/v1/frame.json": {"get": {"summary": "Renderizar células RGB para terminal ou display",
                                      "parameters": [{"$ref": "#/components/parameters/width"}, {"$ref": "#/components/parameters/height"}],
                                      "responses": {"200": {"description": "Matriz de células com char, color e role"}}}},
        "/v1/openapi.json": {"get": {"summary": "Ler este contrato OpenAPI", "responses": {"200": {"description": "Contrato"}}}},
    },
    "components": {
        "parameters": {
            "width": {"name": "width", "in": "query", "schema": {"type": "integer", "minimum": 16, "maximum": 1024}},
            "height": {"name": "height", "in": "query", "schema": {"type": "integer", "minimum": 16, "maximum": 1024}},
        },
        "schemas": {
            "StatePatch": {"type": "object", "minProperties": 1, "additionalProperties": False,
                           "properties": {
                               "expression": {"type": "string", "enum": list(EXPRESSION_NAMES)},
                               "speech": {"type": "string", "maxLength": 240},
                               "gaze": {"type": "number", "minimum": -1, "maximum": 1},
                               "yaw": {"type": "number", "minimum": -180, "maximum": 180},
                               "pitch": {"type": "number", "minimum": -85, "maximum": 85},
                               "blink": {"type": "boolean"},
                               "mouth_open": {"type": "number", "minimum": 0, "maximum": 1},
                               "audio_level": {"type": ["number", "null"], "minimum": 0, "maximum": 1},
                           }},
            "Event": {"type": "object", "required": ["type"],
                      "properties": {"type": {"type": "string", "enum": list(EVENT_FIELDS)},
                                     "text": {"type": "string", "maxLength": 240}, "value": {}},
                      "description": "token e speech usam text; expression, gaze, yaw, pitch, blink, mouth_open e audio_level usam value; done e reset não usam valor."},
        },
    },
}


def _number(value: object, name: str, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value):
        raise ValueError(f"{name} deve ser um número finito")
    if not low <= value <= high:
        raise ValueError(f"{name} deve estar entre {low} e {high}")
    return float(value)


def _validate(field: str, value: object) -> object:
    if field == "expression":
        if not isinstance(value, str) or value not in EXPRESSION_NAMES:
            raise ValueError(f"expression deve ser uma de: {', '.join(EXPRESSION_NAMES)}")
        return value
    if field == "speech":
        if not isinstance(value, str) or len(value) > 240:
            raise ValueError("speech deve ser texto de até 240 caracteres")
        return value
    if field == "blink":
        if not isinstance(value, bool):
            raise ValueError("blink deve ser booleano")
        return value
    if field == "audio_level":
        if value is None:
            return None
        return _number(value, field, 0, 1)
    bounds = {"gaze": (-1, 1), "yaw": (-180, 180), "pitch": (-85, 85),
              "mouth_open": (0, 1)}
    return _number(value, field, *bounds[field])


class FaceStore:
    """Estado compartilhado com atualização atômica e número de revisão."""

    def __init__(self) -> None:
        self.condition = threading.Condition()
        self.state: dict = self._initial()
        self.revision = 0

    @staticmethod
    def _initial() -> dict:
        return {"expression": Expression.CYN.value, "speech": "", "gaze": 0.0,
                "yaw": 0.0, "pitch": 0.0, "blink": False,
                "mouth_open": 0.0, "audio_level": None, "finished": False}

    def snapshot(self) -> dict:
        with self.condition:
            return {"revision": self.revision, **self.state}

    def patch(self, changes: dict) -> dict:
        if not isinstance(changes, dict) or not changes:
            raise ValueError("envie um objeto com ao menos um campo")
        unknown = set(changes) - FIELDS
        if unknown:
            raise ValueError(f"campos desconhecidos: {', '.join(sorted(unknown))}")
        validated = {key: _validate(key, value) for key, value in changes.items()}
        with self.condition:
            self.state.update(validated)
            self.revision += 1
            result = {"revision": self.revision, **self.state}
            self.condition.notify_all()
            return result

    def event(self, event: dict) -> dict:
        if not isinstance(event, dict) or not isinstance(event.get("type"), str) or event["type"] not in EVENT_FIELDS:
            raise ValueError(f"type deve ser um de: {', '.join(EVENT_FIELDS)}")
        kind = event["type"]
        expected = EVENT_FIELDS[kind]
        allowed = {"type"} | ({expected} if expected else set())
        if set(event) != allowed:
            raise ValueError(f"evento {kind} requer exatamente: {', '.join(sorted(allowed))}")
        if kind == "reset":
            with self.condition:
                self.state = self._initial()
                self.revision += 1
                result = {"revision": self.revision, **self.state}
                self.condition.notify_all()
                return result
        if kind == "done":
            with self.condition:
                self.state["finished"] = True
                self.revision += 1
                result = {"revision": self.revision, **self.state}
                self.condition.notify_all()
                return result
        if kind == "token":
            text = event["text"]
            if not isinstance(text, str) or len(text) > 240:
                raise ValueError("text deve ser texto de até 240 caracteres")
            with self.condition:
                self.state["speech"] = (self.state["speech"] + text)[-240:]
                self.state["finished"] = False
                self.revision += 1
                result = {"revision": self.revision, **self.state}
                self.condition.notify_all()
                return result
        field = "speech" if kind == "speech" else "expression" if kind == "expression" else kind
        value = _validate(field, event[expected])
        return self.patch({field: value})


def _dimension(query: dict, name: str, default: int, maximum: int) -> int:
    values = query.get(name, [str(default)])
    if len(values) != 1:
        raise ValueError(f"{name} deve aparecer uma vez")
    try:
        value = int(values[0])
    except ValueError as exc:
        raise ValueError(f"{name} deve ser inteiro") from exc
    if not 16 <= value <= maximum:
        raise ValueError(f"{name} deve estar entre 16 e {maximum}")
    return value


class FaceHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], cors_origin: str | None = None):
        self.store = FaceStore()
        self.cors_origin = cors_origin
        super().__init__(address, FaceHandler)


class FaceHandler(BaseHTTPRequestHandler):
    server: FaceHTTPServer

    def _reply(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if self.server.cors_origin:
            self.send_header("Access-Control-Allow-Origin", self.server.cors_origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data: object) -> None:
        self._reply(status, json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(),
                    "application/json; charset=utf-8")

    def _error(self, status: int, message: str) -> None:
        self._json(status, {"error": {"code": HTTPStatus(status).phrase.lower().replace(" ", "_"),
                                      "message": message}})

    def _read_json(self) -> dict:
        if self.headers.get_content_type() != "application/json":
            raise TypeError("Content-Type deve ser application/json")
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError as exc:
            raise ValueError("Content-Length inválido") from exc
        if not 0 < length <= 8192:
            raise ValueError("corpo deve ter entre 1 e 8192 bytes")
        try:
            value = json.loads(self.rfile.read(length))
        except (ValueError, UnicodeDecodeError) as exc:
            raise ValueError("JSON inválido") from exc
        if not isinstance(value, dict):
            raise ValueError("corpo deve ser objeto JSON")
        return value

    def do_OPTIONS(self) -> None:
        self._reply(204, b"", "text/plain")

    def do_GET(self) -> None:
        route = urlsplit(self.path)
        try:
            if route.path == "/v1/health":
                self._json(200, {"status": "ok", "api_version": VERSION})
            elif route.path == "/v1/capabilities":
                self._json(200, {"api_version": VERSION, "expressions": EXPRESSION_NAMES,
                                 "events": tuple(EVENT_FIELDS), "frame_formats": ("png", "json"),
                                 "terminal_size": {"width": 128, "height": 80}})
            elif route.path == "/v1/state":
                self._json(200, self.server.store.snapshot())
            elif route.path == "/v1/openapi.json":
                self._json(200, OPENAPI)
            elif route.path in ("/v1/frame.png", "/v1/frame.json"):
                query = parse_qs(route.query, keep_blank_values=True)
                if set(query) - {"width", "height"}:
                    raise ValueError("parâmetro de imagem desconhecido")
                png = route.path.endswith(".png")
                width = _dimension(query, "width", 1024 if png else 128, 1024 if png else 320)
                height = _dimension(query, "height", 640 if png else 80, 1024 if png else 320)
                if width * height > 1024 * 640:
                    raise ValueError("imagem excede 655360 pixels")
                if not png and height % 2:
                    raise ValueError("height do frame JSON deve ser par")
                state = self.server.store.snapshot()
                args = {key: state[key] for key in ("expression", "blink", "gaze", "yaw", "pitch")}
                args["mouth_open"] = state["audio_level"] if state["audio_level"] is not None else state["mouth_open"]
                if png:
                    data = render_png_bytes(**args, width=width, height=height)
                    self._reply(200, data, "image/png")
                else:
                    frame = render_expression(**args, width=width, height=height)
                    self._json(200, {"revision": state["revision"], "expression": frame.expression.value,
                                     "pixel_width": width, "pixel_height": height,
                                     "cells": [[asdict(cell) for cell in row] for row in frame.cells]})
            elif route.path == "/v1/events/stream":
                self._events_stream()
            else:
                self._error(404, "rota não encontrada")
        except ValueError as exc:
            self._error(400, str(exc))

    def _events_stream(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        if self.server.cors_origin:
            self.send_header("Access-Control-Allow-Origin", self.server.cors_origin)
        self.end_headers()
        revision = -1
        try:
            while True:
                with self.server.store.condition:
                    self.server.store.condition.wait_for(
                        lambda: self.server.store.revision != revision, timeout=15)
                    state = {"revision": self.server.store.revision, **self.server.store.state}
                if state["revision"] != revision:
                    revision = state["revision"]
                    self.wfile.write((f"id: {revision}\nevent: state\ndata: "
                                      + json.dumps(state, ensure_ascii=False) + "\n\n").encode())
                else:
                    self.wfile.write(b": keepalive\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            return

    def do_PATCH(self) -> None:
        if urlsplit(self.path).path != "/v1/state":
            self._error(404, "rota não encontrada")
            return
        try:
            self._json(200, self.server.store.patch(self._read_json()))
        except TypeError as exc:
            self._error(415, str(exc))
        except ValueError as exc:
            self._error(400, str(exc))

    def do_POST(self) -> None:
        if urlsplit(self.path).path != "/v1/events":
            self._error(404, "rota não encontrada")
            return
        try:
            self._json(200, self.server.store.event(self._read_json()))
        except TypeError as exc:
            self._error(415, str(exc))
        except ValueError as exc:
            self._error(400, str(exc))


def serve(host: str = "127.0.0.1", port: int = 8765,
          cors_origin: str | None = None) -> None:
    server = FaceHTTPServer((host, port), cors_origin)
    try:
        print(f"SDC FACE API: http://{host}:{server.server_port}/v1/health")
        server.serve_forever()
    finally:
        server.server_close()
