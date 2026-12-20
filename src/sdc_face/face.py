"""Cabeça 3D simplificada, sombreada por pixel e projetada no terminal."""

from dataclasses import dataclass
from functools import lru_cache
import math
import struct
import zlib

from .expressions import EXPRESSION_NAMES, Expression

Color = tuple[int, int, int]
WIDTH, HEIGHT = 128, 80
BLACK: Color = (3, 4, 7)
HAIR: Color = (175, 178, 179)
SHELL: Color = (239, 243, 247)
YELLOW: Color = (255, 221, 46)


@dataclass(frozen=True)
class FaceCell:
    char: str = "▀"
    color: str = "#05060b on #05060b"
    role: str = "background"


@dataclass(frozen=True)
class FaceFrame:
    cells: tuple[tuple[FaceCell, ...], ...]
    expression: Expression
    pixel_width: int = WIDTH
    pixel_height: int = HEIGHT

    @property
    def width(self) -> int:
        return len(self.cells[0]) if self.cells else 0

    @property
    def height(self) -> int:
        return len(self.cells)


def _hex(color: Color) -> str:
    return f"#{color[0]:02x}{color[1]:02x}{color[2]:02x}"


def _shade(color: Color, light: float) -> Color:
    return tuple(max(0, min(255, round(c * light))) for c in color)  # type: ignore[return-value]


def _blend(a: Color, b: Color, t: float) -> Color:
    return tuple(round(u * (1 - t) + v * t) for u, v in zip(a, b))  # type: ignore[return-value]


@lru_cache(maxsize=2)
def _background(width: int, height: int) -> tuple[tuple[Color, ...], ...]:
    cx, cy = width / 2, height / 2
    return tuple(tuple(
        _blend((5, 6, 11), (20, 23, 29), max(
            0, 0.45 * (1 - math.hypot((px - cx) / (width * 0.43), (py - cy) / (height * 0.55)))
        ))
        for px in range(width)
    ) for py in range(height))


@lru_cache(maxsize=2)
def _rays(width: int, height: int) -> tuple[tuple[int, int, float, float, float, float], ...]:
    cx, cy, radius = width // 2, height // 2, height * 0.4375
    rays = []
    for py in range(height):
        sy = (py - cy) / radius
        for px in range(width):
            sx = (px - cx) / radius
            head_x = sx / (1 - 0.22 * max(0.0, sy))
            r2 = head_x * head_x + sy * sy
            if r2 < 1:
                rays.append((px, py, head_x, sy, math.sqrt(1 - r2), sx))
    return tuple(rays)


def _rotate(x: float, y: float, z: float, yaw: float, pitch: float) -> tuple[float, float, float]:
    cy, sy = math.cos(yaw), math.sin(yaw)
    cp, sp = math.cos(pitch), math.sin(pitch)
    x, z = x * cy + z * sy, -x * sy + z * cy
    return x, y * cp - z * sp, y * sp + z * cp


def _local(x: float, y: float, z: float, yaw: float, pitch: float) -> tuple[float, float, float]:
    cp, sp = math.cos(pitch), math.sin(pitch)
    cy, sy = math.cos(yaw), math.sin(yaw)
    y, z = y * cp + z * sp, -y * sp + z * cp
    return x * cy - z * sy, y, x * sy + z * cy


def _emotion(expression: Expression) -> tuple[str, str, float]:
    """(olhos, boca, inclinação): geometria em coordenadas da cabeça."""
    if expression == Expression.CYN:
        return "oval", "crooked", 0.03
    if expression == Expression.PREDATOR:
        return "x", "round", -0.16
    if expression == Expression.CYN_MAD:
        return "x", "grin", -0.18
    if expression == Expression.ANGRY:
        return "x", "teeth", -0.12
    if expression == Expression.CYN_GLITCH:
        return "x", "crooked", 0.14
    if expression == Expression.GLITCH:
        return "x", "glitch", 0.08
    if expression == Expression.CYN_HAPPY:
        return "soft", "grin", -0.08
    if expression == Expression.CYN_UWU:
        return "closed", "smile", -0.04
    if expression == Expression.LOVE:
        return "wide", "smile", -0.04
    if expression == Expression.HAPPY:
        return "soft", "smile", -0.04
    if expression == Expression.SAD:
        return "small", "sad", 0.12
    if expression == Expression.SLEEPY:
        return "closed", "flat", 0.05
    if expression == Expression.SURPRISED:
        return "wide", "round", 0.0
    if expression == Expression.SUSPICIOUS:
        return "narrow", "crooked", -0.08
    if expression == Expression.CYN_ANXIOUS:
        return "uneven", "wince", 0.13
    if expression == Expression.CYN_CURIOUS:
        return "curious", "crooked", 0.13
    if expression == Expression.CYN_DETERMINED:
        return "focused", "flat", -0.12
    if expression == Expression.CYN_SPEAKING:
        return "oval", "round", 0.0
    return "oval", "smile", 0.0


def _paint_head(
    lx: float, ly: float, lz: float, normal: tuple[float, float, float],
    emotion: tuple[str, str, float], blink: bool, gaze: float, mouth_open: float,
) -> tuple[Color, str]:
    eyes, mouth, tilt = emotion
    nx, ny, nz = normal
    light = 0.75 + max(0, nx * -0.25 + ny * -0.28 + nz * 0.72) * 0.30
    # Franja prateada da Worker Drone, separada do visor negro.
    strand = 0.10 * math.sin(lx * 26 + ly * 11) + 0.035 * math.sin(lx * 54)
    sweep = math.exp(-((lx + 0.38) / 0.52) ** 2)
    hairline = -0.60 + 0.31 * sweep + 0.05 * math.sin(lx * 13)
    side_lock = (lx < -0.87 and -0.35 < ly < 0.63) or (lx > 0.90 and -0.42 < ly < 0.23)
    if lz < 0.12 or ly < hairline or side_lock:
        tone = _blend(HAIR, (230, 231, 229), max(0, 0.48 - lx * 0.20 + strand))
        return _shade(tone, light), "hair"

    # Máscara de baixo separada do visor: a boca fica na peça clara.
    lower_edge = 0.36 + 0.05 * math.cos(lx * 4)
    if ly > lower_edge:
        # Borda superior da peça clara e sombra inferior fazem a mandíbula ler em 3D.
        if ly < lower_edge + 0.035:
            return _shade((119, 127, 136), light), "jaw_seam"
        base = _shade(SHELL, light + 0.08 - max(0, ly - 0.74) * 0.18), "shell"
        u, v = lx, ly - 0.65
        opening = max(0.0, min(1.0, mouth_open))
        inside = False
        tooth = False
        if mouth == "round":
            inside = (u / (0.15 + opening * 0.10)) ** 2 + (v / (0.12 + opening * 0.16)) ** 2 < 1
        elif mouth == "sad":
            curve = -0.08 + 0.24 * abs(u)
            inside = abs(v - curve) < 0.025 + opening * 0.11 and abs(u) < 0.40
        elif mouth == "flat":
            inside = abs(v + 0.01) < 0.025 + opening * 0.10 and abs(u) < 0.36
        elif mouth == "crooked":
            # O sorriso padrão da Cyn sobe de um lado e deixa a boca ligeiramente torta.
            curve = 0.02 - 0.24 * u - 0.31 * u * u
            half_gap = 0.025 + opening * 0.13
            inside = abs(v - curve) < half_gap and abs(u) < 0.39
        elif mouth == "wince":
            inside = abs(v - 0.055 * math.sin(u * 15)) < 0.027 + opening * 0.12 and abs(u) < 0.39
        elif mouth == "glitch":
            if abs(u) < 0.43:
                stagger = (int((u + 0.43) * 18) % 3 - 1) * 0.045
                inside = abs(v - stagger) < 0.055 + opening * 0.12
        else:
            curve = 0.055 - 0.38 * u * u
            half_gap = (0.11 if mouth in ("grin", "teeth") else 0.025) + opening * 0.14
            inside = abs(v - curve) < half_gap and abs(u) < (0.49 if mouth in ("grin", "teeth") else 0.43)
            tooth = mouth in ("grin", "teeth") and inside and v < curve - half_gap + 0.07
        if inside:
            if tooth and int((u + 0.49) * 21) % 5 != 0:
                return (245, 248, 250), "teeth"
            if opening > 0.45 and v > 0.08 and abs(u) < 0.15:
                return (91, 76, 84), "tongue"
            return BLACK, "mouth"
        if mouth in ("crooked", "smile", "grin", "teeth") and abs(u) < 0.44:
            curve = (0.02 - 0.24 * u - 0.31 * u * u) if mouth == "crooked" else (0.055 - 0.38 * u * u)
            if abs(v - curve) < 0.048 + opening * 0.14:
                return _shade((155, 164, 173), light), "lip"
        return base

    # Visor de vidro negro com uma faixa especular discreta.
    visor = _shade((5, 7, 11), 0.90 + max(0, nx * -0.5 + ny * -0.25) * 0.28)
    if -0.35 < ly < -0.32 and -0.62 < lx < 0.62:
        visor = (31, 36, 43)
    if lz < 0.24 or abs(lx) > 0.91:
        return _shade(SHELL, light), "shell"

    for side in (-1, 1):
        ex = side * 0.36 + max(-0.10, min(0.10, gaze * 0.10))
        ey = -0.015 + side * tilt * 0.48
        rx, ry = 0.165, 0.265
        if eyes == "wide" or (eyes in ("uneven", "curious") and side < 0):
            rx, ry = 0.18, 0.295
        elif eyes == "small":
            rx, ry = 0.14, 0.22
        elif eyes in ("focused", "narrow"):
            rx, ry = 0.18, 0.23
        dx, dy = (lx - ex) / rx, (ly - ey) / ry
        radius = dx * dx + dy * dy

        # A parte superior da luz é recortada por uma pálpebra digital.
        lid = -0.90 + 0.08 * dx * dx
        if eyes == "soft":
            lid = -0.04 + 0.18 * dx * dx
        elif eyes == "small":
            lid = -0.28 + 0.10 * dx * dx
        elif eyes == "narrow":
            lid = 0.16 + side * 0.18 * dx
        elif eyes == "focused":
            lid = -0.18 + side * 0.40 * dx
        elif eyes == "curious":
            lid = -0.98 if side < 0 else 0.04 + 0.12 * dx
        elif eyes == "uneven":
            lid = -0.92 if side < 0 else 0.13 + 0.18 * dx

        # Sobrancelhas luminosas movem-se independentemente dos olhos.
        if eyes in ("focused", "narrow", "curious", "uneven", "small", "wide"):
            brow_y = ey - ry * 1.24
            if eyes == "curious" and side < 0:
                brow_y -= 0.045
            if eyes == "uneven" and side > 0:
                brow_y += 0.045
            brow_slope = (0.10 if eyes in ("focused", "narrow") else -0.04) * side
            if abs(dx) < 0.95 and abs(ly - brow_y - brow_slope * dx) < 0.018:
                return (224, 166, 27), "brow"

        if blink or eyes == "closed":
            arc = (0.14 if mouth == "flat" else -0.18 + 0.36 * dx * dx)
            if abs(dx) < 1.05 and abs(dy - arc) < 0.10:
                return YELLOW, "eye"
            continue
        if eyes == "x":
            if abs(dx) < 0.95 and abs(dy) < 0.95 and min(abs(dx - dy), abs(dx + dy)) < 0.19:
                return (255, 229, 60), "eye"
            if radius < 1.35:
                return _blend(visor, (70, 46, 7), 0.32), "eye_glow"
            continue
        if radius < 1.0 and dy >= lid:
            if dy - lid < 0.11 or radius > 0.83:
                return (255, 188, 24), "eyelid"
            if -0.52 < dx < -0.25 and -0.4 < dy < 0.3:
                return (255, 252, 179), "eye_highlight"
            return YELLOW, "eye"
        if radius < 1.26 and dy >= lid - 0.12:
            return _blend(visor, (91, 62, 12), 0.38), "eye_glow"
    return visor, "visor"


def _render_pixels(
    expression: Expression | str, *, blink: bool = False, gaze: float = 0.0,
    yaw: float = 0.0, pitch: float = 0.0, mouth_open: float = 0.0,
    width: int = WIDTH, height: int = HEIGHT,
) -> tuple[list[list[Color]], list[list[str]], Expression]:
    """Amostra os mesmos materiais em qualquer resolução."""
    try:
        expression = Expression(expression)
    except ValueError as exc:
        raise ValueError(f"expressão desconhecida: {expression!r}; use: {', '.join(EXPRESSION_NAMES)}") from exc
    if width < 16 or height < 16:
        raise ValueError("resolução mínima: 16x16")
    image_width = width
    cx, cy, radius = width // 2, height // 2, height * 0.4375
    yaw, pitch = math.radians(yaw), math.radians(max(-85, min(85, pitch)))
    if width <= 160 and height <= 96:
        pixels: list[list[Color]] = [list(row) for row in _background(width, height)]
    else:
        pixels = [[(5, 6, 11) for _ in range(width)] for _ in range(height)]
        for py in range(height):
            for px in range(width):
                distance = math.hypot((px - cx) / (width * 0.43), (py - cy) / (height * 0.55))
                pixels[py][px] = _blend((5, 6, 11), (20, 23, 29), max(0, 0.45 * (1 - distance)))
    roles = [["background" for _ in range(width)] for _ in range(height)]
    emotion = _emotion(expression)

    # Duas caudas baixas, presas perto da ponta, como no uniforme da mansão.
    locks = []
    for side in (-1, 1):
        samples = []
        for index in range(160):
            t = index / 159
            tx, ty, _ = _rotate(
                side * (1.00 + 0.10 * math.sin(t * 3.4)),
                -0.45 + (1.40 if side < 0 else 1.35) * t,
                -0.20, yaw, pitch,
            )
            samples.append((tx, ty, t))
        locks.append(samples)
    for samples in locks:
        for py in range(height):
            sy = (py - cy) / radius
            nearest = min(samples, key=lambda point: abs(point[1] - sy))
            tx, ty, t = nearest
            if abs(ty - sy) > 0.025:
                continue
            width = 0.17 * (1 - 0.42 * t)
            left = max(0, int(cx + (tx - width) * radius))
            right = min(image_width, int(cx + (tx + width) * radius) + 2)
            for px in range(left, right):
                sx = (px - cx) / radius
                offset = abs((sx - tx) / width)
                if offset < 1:
                    streak = 0.42 + 0.40 * (1 - offset) + 0.05 * math.sin(t * 55 + offset * 8)
                    if 0.79 < t < 0.84:
                        pixels[py][px], roles[py][px] = (38, 40, 45), "hairband"
                    else:
                        pixels[py][px] = _blend((115, 119, 125), (235, 238, 239), streak)
                        roles[py][px] = "hair_lock"
    # Superfície elipsoidal: coeficientes de rotação calculados uma vez por frame.
    cos_yaw, sin_yaw = math.cos(yaw), math.sin(yaw)
    cos_pitch, sin_pitch = math.cos(pitch), math.sin(pitch)
    for px, py, head_x, sy, sz, sx in _rays(image_width, height):
        ly = sy * cos_pitch + sz * sin_pitch
        turned_z = -sy * sin_pitch + sz * cos_pitch
        lx = head_x * cos_yaw - turned_z * sin_yaw
        lz = head_x * sin_yaw + turned_z * cos_yaw
        color, role = _paint_head(lx, ly, lz, (head_x, sy, sz), emotion, blink, gaze, mouth_open)
        # Tiara de renda e ornamentos na mesma superfície da cabeça.
        if lz > 0.12 and abs(lx) < 0.58 and -0.96 < ly < -0.69:
                arch = -0.82 - 0.075 * math.cos(lx * 5)
                ring = abs(ly - arch) < 0.014
                rosettes = any(
                    0.72 < ((lx - center) / 0.055) ** 2
                    + ((ly - arch + 0.025) / 0.045) ** 2 < 1.25
                    for center in (-0.39, -0.20, 0.0, 0.20, 0.39)
                )
                if ring or rosettes:
                    color, role = (238, 242, 245), "headband"
        pixels[py][px], roles[py][px] = color, role

    # O laço fica na frente do cabelo; pintá-lo antes da cabeça o ocultava.
    if math.cos(yaw) > 0:
        bx, by, _ = _rotate(0.83, -0.67, 0.55, yaw, pitch)
        for py in range(max(0, int(cy + (by - 0.25) * radius)),
                        min(height, int(cy + (by + 0.25) * radius) + 2)):
            sy = (py - cy) / radius
            for px in range(max(0, int(cx + (bx - 0.34) * radius)),
                            min(image_width, int(cx + (bx + 0.34) * radius) + 2)):
                sx = (px - cx) / radius
                u, v = (sx - bx) / 0.34, (sy - by) / 0.25
                wing = 0.16 < abs(u) < 0.96 and abs(v) < 0.20 + 0.40 * abs(u)
                knot = abs(u) < 0.19 and abs(v) < 0.26
                if wing or knot:
                    rim = wing and abs(v) > 0.09 + 0.40 * abs(u)
                    pixels[py][px], roles[py][px] = ((105, 108, 118) if rim else (50, 51, 60)), "bow"

    return pixels, roles, expression


def render_expression(
    expression: Expression | str, *, blink: bool = False, gaze: float = 0.0,
    yaw: float = 0.0, pitch: float = 0.0, mouth_open: float = 0.0,
    width: int = WIDTH, height: int = HEIGHT,
) -> FaceFrame:
    """Projeção 3D para o terminal, com dois pixels RGB por célula."""
    pixels, roles, expression = _render_pixels(
        expression, blink=blink, gaze=gaze, yaw=yaw, pitch=pitch,
        mouth_open=mouth_open, width=width, height=height,
    )
    if height % 2:
        raise ValueError("a altura do terminal deve ser par")
    rows = []
    for y in range(0, height, 2):
        rows.append(tuple(
            FaceCell("▀", f"{_hex(pixels[y][x])} on {_hex(pixels[y + 1][x])}",
                     roles[y][x] if roles[y][x] != "background" else roles[y + 1][x])
            for x in range(width)
        ))
    return FaceFrame(tuple(rows), expression, width, height)


def render_png_bytes(
    expression: Expression | str, *, blink: bool = False, gaze: float = 0.0,
    yaw: float = 0.0, pitch: float = 0.0, mouth_open: float = 0.0,
    width: int = 1024, height: int = 640,
) -> bytes:
    """Renderiza um PNG RGB para HTTP ou armazenamento."""
    pixels, _, _ = _render_pixels(
        expression, blink=blink, gaze=gaze, yaw=yaw, pitch=pitch, mouth_open=mouth_open,
        width=width, height=height,
    )

    def chunk(kind: bytes, payload: bytes) -> bytes:
        body = kind + payload
        return struct.pack(">I", len(payload)) + body + struct.pack(">I", zlib.crc32(body))

    raw = bytearray()
    for row in pixels:
        raw.append(0)  # Filtro PNG: none.
        for red, green, blue in row:
            raw.extend((red, green, blue))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(raw, level=6)) + chunk(b"IEND", b""))


def export_png(
    path: str, expression: Expression | str, *, yaw: float = 0.0,
    pitch: float = 0.0, mouth_open: float = 0.0,
    width: int = 1024, height: int = 640,
) -> None:
    """Exporta a superfície 3D amostrada em alta resolução, sem dependências extras."""
    data = render_png_bytes(expression, yaw=yaw, pitch=pitch,
                            mouth_open=mouth_open, width=width, height=height)
    with open(path, "xb") as image:
        image.write(data)


def transition(start: FaceFrame, end: FaceFrame, progress: float) -> FaceFrame:
    if (start.width, start.height) != (end.width, end.height):
        raise ValueError("frames incompatíveis para transição")
    progress = max(0.0, min(1.0, progress))
    if progress == 0:
        return start
    if progress == 1:
        return end

    def mix_cell(before: FaceCell, after: FaceCell) -> FaceCell:
        if before == after:
            return after
        first = before.color.replace(" on ", " ").split()
        second = after.color.replace(" on ", " ").split()
        colors = []
        for left, right in zip(first, second):
            a = tuple(int(left[i:i + 2], 16) for i in (1, 3, 5))
            b = tuple(int(right[i:i + 2], 16) for i in (1, 3, 5))
            colors.append(_hex(_blend(a, b, progress)))
        return FaceCell(after.char, f"{colors[0]} on {colors[1]}", after.role)

    rows = tuple(tuple(
        mix_cell(a, b) for a, b in zip(before, after)
    ) for y, (before, after) in enumerate(zip(start.cells, end.cells)))
    return FaceFrame(rows, end.expression if progress >= 0.5 else start.expression,
                     end.pixel_width, end.pixel_height)
