"""화면 글꼴 — 대화방 · 모드 창처럼 글꼴 파일로 그리는 글자가 쓰는 파일을 골라요.

엔진이 먼저 읽는 `Asset/font/msyh.ttc` 자리에 고른 화면 글꼴 파일을 그대로 복사해요.
이 화면 글꼴은 변형하거나 일부만 떼어 내지 않아요. 자간 · 장평은 게임이 그릴 때 먹어요(runtime/43 · 44).

  malgun    게임에 든 맑은 고딕(한패의 처음 값)
  chosungu  조선굴림체 원본(mods/assets/screen-fonts/chosungu)
  own       사용자가 넣은 글꼴(backups/mods/own-font). 이 PC 밖으로 나가지 않아요

게임 안 [글자] 에서 고르는 나머지 아홉 글꼴은 `faces/faces.ttf` 한 파일에 모여 있어요(tools/build_faces.py).
그 파일은 이(彝) 문자 글꼴 `Asset/font/msyi.ttf` 자리에 두고, 되돌릴 원본은 `Asset/mod/` 에 챙겨요(tools/mods_link.py).
"""

from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ASSETS = HERE.parent / "assets" / "screen-fonts"
FACES = ASSETS / "faces"
VALID = ("malgun", "chosungu", "own")
TARGET = "Asset/font/msyh.ttc"
CHOSUNGU = ASSETS / "chosungu" / "ChosunGu.TTF"
CHOSUNGU_SHA256 = "d6fab61a754bc7bfd0e5e4259b3ab4156f0386a0ada0679329a31d130f38da81"
OWN_NAMES = ("own.ttf", "own.otf", "own.ttc")
MOST = 40 * 1024 * 1024
_HEADS = {b"\x00\x01\x00\x00": ".ttf", b"true": ".ttf", b"OTTO": ".otf", b"ttcf": ".ttc"}


def _table(data: bytes, want: bytes) -> bytes:
    base = struct.unpack_from(">I", data, 12)[0] if data[:4] == b"ttcf" else 0
    for i in range(struct.unpack_from(">H", data, base + 4)[0]):
        tag, _sum, start, size = struct.unpack_from(">4sIII", data, base + 12 + i * 16)
        if tag == want:
            if start + size > len(data):
                break
            return data[start:start + size]
    raise ValueError("글꼴 표를 읽지 못했어요")


def characters(data: bytes) -> set[int]:
    """이 글꼴이 그릴 수 있는 글자. 받은 파일을 믿지 않으니 표만 읽고, 틀리면 ValueError 예요."""
    try:
        cmap = _table(data, b"cmap")
        found: set[int] = set()
        for i in range(struct.unpack_from(">H", cmap, 2)[0]):
            platform, _enc, at = struct.unpack_from(">HHI", cmap, 4 + i * 8)
            if platform not in (0, 3):
                continue
            kind = struct.unpack_from(">H", cmap, at)[0]
            if kind == 4:
                n = struct.unpack_from(">H", cmap, at + 6)[0] // 2
                ends = struct.unpack_from(f">{n}H", cmap, at + 14)
                starts = struct.unpack_from(f">{n}H", cmap, at + 16 + n * 2)
                deltas = struct.unpack_from(f">{n}H", cmap, at + 16 + n * 4)
                spot = at + 16 + n * 6
                offsets = struct.unpack_from(f">{n}H", cmap, spot)
                for k in range(n):
                    for ch in range(starts[k], min(ends[k], 0xFFFE) + 1):
                        if offsets[k]:
                            p = spot + k * 2 + offsets[k] + (ch - starts[k]) * 2
                            glyph = struct.unpack_from(">H", cmap, p)[0] if p + 2 <= len(cmap) else 0
                            glyph = (glyph + deltas[k]) & 0xFFFF if glyph else 0
                        else:
                            glyph = (ch + deltas[k]) & 0xFFFF
                        if glyph:
                            found.add(ch)
            elif kind == 12:
                for k in range(min(struct.unpack_from(">I", cmap, at + 12)[0], 20000)):
                    lo, hi, glyph = struct.unpack_from(">III", cmap, at + 16 + k * 12)
                    if lo <= 0xFFFF:
                        found.update(c for c in range(lo, min(hi, 0xFFFF) + 1) if glyph + c - lo)
        return found
    except (struct.error, IndexError) as exc:
        raise ValueError("글꼴 표를 읽지 못했어요") from exc


def space_width(data: bytes) -> float:
    """빈칸의 폭(글자 크기를 1 로 본 값). 못 읽으면 0.3 이에요."""
    try:
        units = struct.unpack_from(">H", _table(data, b"head"), 18)[0]
        count = struct.unpack_from(">H", _table(data, b"hhea"), 34)[0]
        wide = _table(data, b"hmtx")
        cmap = _table(data, b"cmap")
        for i in range(struct.unpack_from(">H", cmap, 2)[0]):
            at = struct.unpack_from(">I", cmap, 8 + i * 8)[0]
            if struct.unpack_from(">H", cmap, at)[0] != 4:
                continue
            n = struct.unpack_from(">H", cmap, at + 6)[0] // 2
            for k in range(n):
                end, = struct.unpack_from(">H", cmap, at + 14 + k * 2)
                if end < 32:
                    continue
                start, = struct.unpack_from(">H", cmap, at + 16 + (n + k) * 2)
                delta, = struct.unpack_from(">H", cmap, at + 16 + (2 * n + k) * 2)
                offset, = struct.unpack_from(">H", cmap, at + 16 + (3 * n + k) * 2)
                if start > 32 or offset:
                    break
                glyph = min((32 + delta) & 0xFFFF, count - 1)
                return min(0.6, max(0.15, struct.unpack_from(">H", wide, glyph * 4)[0] / units))
    except (ValueError, struct.error, ZeroDivisionError):
        pass
    return 0.3


def check(data: bytes) -> str:
    """내 글꼴로 넣어도 되는 파일인지 보고 확장자를 돌려줘요. 아니면 까닭을 적어 멈춰요."""
    if not 1000 < len(data) <= MOST:
        raise ValueError("글꼴 파일은 40MB 까지 넣을 수 있어요.")
    kind = _HEADS.get(data[:4])
    if kind is None:
        raise ValueError("글꼴 파일(ttf · otf · ttc)이 아니에요.")
    if sum(0xAC00 <= ch <= 0xD7A3 for ch in characters(data)) < 2350:
        raise ValueError("한글이 모자란 글꼴이에요. 한글이 다 든 글꼴을 골라 주세요.")
    return kind


def own_file(state_dir: Path) -> Path | None:
    return next((p for n in OWN_NAMES if (p := state_dir / "own-font" / n).is_file()), None)


def save_own(state_dir: Path, data: bytes, name: str) -> dict[str, Any]:
    kind = check(data)
    folder = state_dir / "own-font"
    folder.mkdir(parents=True, exist_ok=True)
    fresh = folder / ("own" + kind)
    part = fresh.with_suffix(".part")
    part.write_bytes(data)
    part.replace(fresh)
    for other in OWN_NAMES:
        if other != fresh.name:
            (folder / other).unlink(missing_ok=True)
    label = "".join(c for c in Path(name).stem if c.isprintable())[:24] or "내 글꼴"
    (folder / "name.txt").write_text(label, encoding="utf-8")
    return {"name": label, "size": len(data)}


def own_label(state_dir: Path) -> str:
    try:
        return (state_dir / "own-font" / "name.txt").read_text(encoding="utf-8").strip()[:24] or "내 글꼴"
    except OSError:
        return "내 글꼴"


def source(pick: str, state_dir: Path) -> Path | None:
    """그 글꼴의 파일. 맑은 고딕이면 None(게임에 든 것을 써요)."""
    if pick not in VALID:
        raise ValueError(f"모르는 화면 글꼴이에요: {pick}")
    if pick == "malgun":
        return None
    path = CHOSUNGU if pick == "chosungu" else own_file(state_dir)
    if path is None or not path.is_file():
        raise ValueError("내 글꼴을 먼저 넣어 주세요." if pick == "own" else "조선굴림 파일이 없어요. 배포본을 다시 풀어 주세요.")
    if pick == "chosungu" and hashlib.sha256(path.read_bytes()).hexdigest() != CHOSUNGU_SHA256:
        raise ValueError("조선굴림 파일이 처음 받은 것과 달라요. 배포본을 다시 풀어 주세요.")
    return path


def _drawable() -> set[int]:
    """도트 글꼴이 그릴 수 있는 글자. 화면 글꼴에 없는 글자를 이것으로 채워요."""
    for fp in sorted((HERE.parent / "assets" / "fonts").glob("*/26.xfi")):
        raw = fp.read_bytes()
        return {struct.unpack_from("<H", raw, 20 + 14 * i + 12)[0] for i in range((len(raw) - 20) // 14)}
    return set()


def faces_table() -> dict[str, Any] | None:
    """글꼴 모음의 표. 파일이 없거나 표와 안 맞으면 None(그 글꼴들은 못 골라요)."""
    try:
        info = json.loads((FACES / "faces.json").read_text(encoding="utf-8"))
        ok = (FACES / "LICENSE.txt").is_file() and hashlib.sha256((FACES / "faces.ttf").read_bytes()).hexdigest() == info["sha256"]
        return info if ok else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


# 게임이 켤 때 읽는 글꼴(Asset/config.bin). 앞 글꼴에 없는 글자는 뒤 글꼴로 그려요
GAME_FONTS = ("msyh.ttc", "arial.ttf", "segoeui.ttf", "SansSerifCollection.ttf", "msyi.ttf", "cambria.ttc", "himalaya.ttf", "micross.ttf",
              "gadugi.ttf", "malgun.ttf", "tahoma.ttf", "l_10646.ttf", "seguiemj.ttf")


def gaps(game_font: Path, faces: bool) -> str:
    """맑은 고딕으로 볼 때 어느 글꼴에도 없어서 안 보이는 글자(얼굴 문자의 ﾟ · ー · ﾉ 등). 도트 글꼴로 메워요.

    원작의 msyh.ttc 는 이 글자를 갖고 있지만 한글이 없어서, 한패가 그 자리에 맑은 고딕을 놓아요.
    """
    need = {c for c in _drawable() if c > 32}
    for name in GAME_FONTS:
        file = game_font / ("malgun.ttf" if name == "msyh.ttc" else name)
        if name == "msyi.ttf" and faces:
            file = FACES / "faces.ttf"
        try:
            need -= characters(file.read_bytes())
        except (OSError, ValueError):
            if name == "msyh.ttc":
                return ""  # 바탕 글꼴을 못 읽으면 셈할 수 없어요
    return "".join(map(chr, sorted(need)))


def faces_entry(info: dict[str, Any], game_font: Path) -> dict[str, Any]:
    """게임 안 코드에 넘기는 글꼴 모음의 표. `lacks` 는 맑은 고딕에도 없어서 도트로 메울 글자예요."""
    try:
        lacks = "".join(chr(c) for c in sorted(_drawable() - characters((game_font / "malgun.ttf").read_bytes())) if c > 32)
    except (OSError, ValueError):
        lacks = ""
    return {**{k: info[k] for k in ("probe", "chars", "space", "map")}, "lacks": lacks}


def _clashes(have: set[int]) -> bool:
    """내 글꼴에 한자가 아주 많으면 모음 글꼴이 쓰는 자리와 겹쳐요. 그러면 엉뚱한 한자가 나와서 함께 못 써요."""
    info = faces_table()
    return bool(info) and any(ord(c) in have for c in info["probe"][0] + "".join(info["map"].values()) if c not in info["chars"])


def index_entry(pick: str, state_dir: Path, path: Path | None = None) -> dict[str, Any] | None:
    """게임 안 코드에 넘기는 값: 이름 · 빈칸 폭 · 없는 글자. `path` 를 주면 보관해 둔 것 대신 그 파일로 셈해요."""
    path = path or source(pick, state_dir)
    if path is None:
        return None
    data = path.read_bytes()
    have = characters(data)
    return {**({"clash": True} if pick == "own" and _clashes(have) else {}), "id": pick, "label": "조선굴림" if pick == "chosungu" else own_label(state_dir),
            "space": round(space_width(data), 3), "lacks": "".join(chr(c) for c in sorted(_drawable() - have) if c > 32)}


def screen_size() -> dict[str, Any] | None:
    """주 모니터의 크기와 배율. 창 화소에 맞춰 글자를 만들 때 써요. 못 읽으면 게임이 어림해요."""
    try:
        import ctypes

        user32, shcore = ctypes.windll.user32, ctypes.windll.shcore
        before = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        try:
            w, h = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
            dpi = user32.GetDpiForSystem()
            x, y = ctypes.c_uint(), ctypes.c_uint()
            if shcore.GetDpiForMonitor(ctypes.c_void_p(user32.MonitorFromWindow(None, 1)), 0, ctypes.byref(x), ctypes.byref(y)) == 0:
                dpi = x.value
        finally:
            user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(before))
        return {"w": int(w), "h": int(h), "dpi": round(dpi / 96, 3)} if w > 0 and h > 0 and dpi else None
    except (ImportError, AttributeError, OSError):
        return None
