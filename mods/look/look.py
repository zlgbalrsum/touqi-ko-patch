"""두칠 화면의 색 · 아이콘 · 글꼴 · 공용 부품. 모드 창과 컴패니언이 똑같이 받아 써요(표준 라이브러리만).

고칠 곳
  색과 치수   look.json   — 색 세 벌 × 낮 · 밤. 여기 한 값을 바꾸면 두 화면이 함께 바뀌어요
  아이콘      icons.json  — 두칠 아이콘 한 벌
  부품        base.css · look.js
폰 안내와 README 머리 그림은 파일로 굳혀 두니 색을 바꾼 뒤 `python -B tools/build_look.py` 를 한 번 돌려요.
"""

from __future__ import annotations

import json
import re
import threading
from contextlib import nullcontext
from pathlib import Path
from typing import Any

import safe_io

LOOK_DIR = Path(__file__).resolve().parent
FONTS = {"font-400.woff2": 400, "font-700.woff2": 700}
BUTTON_SOUNDS = {name: f"/look/{name}.wav" for name in ("tap", "slide", "press", "return")}
SAVE_NAME = "look.json"
EMBER = {"ember": "main-icon", "ember-gold": "pair-text", "strip-ember": "strip-icon", "strip-ember-gold": "strip-pair"}
SEAL = ('<svg class="seal" viewBox="0 0 24 24" aria-hidden="true"><path class="b" d="M4 1.5h15.5l3 3V20l-2.5 2.5H4.5l-3-3V4z"/>'
        '<path class="c" d="M5 12.2 19 9.4M10.8 5v11l1.7 1.8h6.3v-2.8"/></svg>')

_lock = threading.RLock()
# 마지막으로 읽은 값과, 아직 저장하지 못한 칸만 따로 기억해요.
_unsaved: dict[str, tuple[dict[str, Any], dict[str, str]]] = {}
_pending_sound: dict[Path, tuple[int | None, str]] = {}


def source() -> dict[str, Any]:
    return json.loads((LOOK_DIR / "look.json").read_text(encoding="utf-8"))


def paper_colors(mods_root: Path) -> dict[str, str]:
    """Use the same paper, ink and contrast corrections as the in-game menu."""
    from skins import shapes

    palettes = json.loads((mods_root / "ingame" / "palettes.json").read_text(encoding="utf-8"))
    meok = {p["id"]: p for p in palettes["palettes"]}["meok"]
    colors = shapes.colors(meok)
    return {
        "ground": colors["desk"], "white": colors["text"], "shadow": colors["paper"],
        "secondary": colors["muted"], "border": colors["line"], "scarlet": colors["accent"],
        "gold": colors["pair"], "lit": colors["accentText"],
    }


def icons() -> dict[str, str]:
    raw = json.loads((LOOK_DIR / "icons.json").read_text(encoding="utf-8"))
    return {k: v for k, v in raw.items() if not k.startswith("_")}


def icon(name: str, cls: str = "") -> str:
    return f'<svg class="ic{" " + cls if cls else ""}" viewBox="0 0 24 24" aria-hidden="true">{icons()[name]}</svg>'


def colors(hue: str, tone: str) -> dict[str, str]:
    """색 한 벌(낮 · 밤이 함께 쓰는 뜻 색 + 고른 색)."""
    src = source()
    hues = {h["id"]: h[tone] for h in src["hues"]}
    return {**src["common"][tone], **hues[hue], **{name: hues[src["ember"]][key] for name, key in EMBER.items()}}


def tab_icon(hue: str) -> str:
    """탭에는 고른 색의 등롱을 걸어요. 화면 안의 七 도장은 그대로예요."""
    return f'<link rel="icon" type="image/x-icon" href="/look/lantern-{hue}.ico">'


def controls(src: dict[str, Any]) -> dict[str, int]:
    """게임과 웹에 같은 치수를 보내고, 설명 등 다른 항목은 내보내지 않아요."""
    keys = ("height", "text", "minText", "pad", "row", "gap", "switchW", "switchH", "tap")
    c = {key: src["controls"][key] for key in keys}
    if any(type(v) is not int or v < 0 for v in c.values()) or c["tap"] < 28 or not 0 < c["minText"] <= 20:
        raise ValueError("look.json의 조작 치수를 확인해 주세요.")
    # 웹에서 사용자 조절값에 적용하는 범위를 원본에도 적용해요.
    c["height"] = min(c["tap"], max(28, c["height"]))
    c["text"] = min(20, max(c["minText"], c["text"]))
    c["row"] = min(12, c["row"])
    return c


def css() -> str:
    """두 화면이 받는 스타일 하나: 글꼴 + 색 변수 + 공용 부품."""
    src = source()
    out = [f"@font-face{{ font-family:'Touqi UI'; font-weight:{w}; font-display:swap; src:url('/look/{f}') format('woff2') }}"
           for f, w in FONTS.items()]
    out.append(":root{ " + "; ".join(f"--mix-{k}:{v}%" for k, v in src["mix"].items()) + " }")
    out.append(":root{ " + "; ".join(f"--{k}:{v}" for k, v in src["popup"].items()) + " }")
    for hue in src["hues"]:
        for tone in ("day", "night"):
            body = "; ".join(f"--{k}:{v}" for k, v in colors(hue["id"], tone).items())
            out.append(f":root[data-hue={hue['id']}][data-tone={tone}]{{ color-scheme:{'dark' if tone == 'night' else 'light'}; {body} }}")
    # 게임 설정 창도 이 치수를 읽어요. 옛 화면에 저장된 사용자 조절값은 그대로 적용해요.
    c = controls(src)
    defaults = {"control": c["height"], "body": c["text"], "row": c["row"]}
    for key, value in defaults.items():
        out.append(f'@property --ds-user-{key} {{ syntax: "<length>"; inherits: true; initial-value: {value}px; }}')
    out.append(":root{ " + "; ".join(f"--tq-{k}:{v}px" for k, v in c.items()) + " }")
    out.extend((LOOK_DIR / name).read_text(encoding="utf-8") for name in ("base.css", "icons.css"))
    return "\n".join(out)


def clean(raw: Any) -> dict[str, str]:
    """모르는 값은 처음 값으로."""
    src, raw = source(), raw if isinstance(raw, dict) else {}
    hue, tone = raw.get("hue"), raw.get("tone")
    return {"hue": hue if hue in [h["id"] for h in src["hues"]] else src["default"]["hue"],
            "tone": tone if isinstance(tone, str) and tone in src["tones"] else src["default"]["tone"]}


def _write(state_dir: Path, picked: dict[str, Any]) -> bool:
    if not state_dir.parent.is_dir():
        return False
    try:
        target = state_dir / SAVE_NAME
        safe_io.check_child(state_dir.parent, target)
        safe_io.atomic_write_bytes(target, (json.dumps(picked) + "\n").encode("utf-8"))
        return True
    except (ValueError, OSError):
        return False


def _merge(state_dir: Path, change: dict[str, str], writable: bool) -> dict[str, str]:
    key = str(state_dir)
    base, pending = _unsaved.get(key, ({}, {}))
    try:
        file = state_dir / SAVE_NAME
        safe_io.check_child(state_dir.parent, file)
        current = json.loads(file.read_text(encoding="utf-8-sig"))
        if not isinstance(current, dict):
            raise ValueError("보기 설정 형식이 달라요.")
    except FileNotFoundError:
        current = {}
    except (ValueError, OSError):
        # 읽기 실패 때 빈 값으로 덮지 않아요.
        current, writable = base, False
    # 다른 창에서 새로 고른 칸은 그 선택을 지켜요.
    changes = {k: v for k, v in pending.items() if base.get(k) == current.get(k)}
    changes.update(change)
    picked = clean({**current, **changes})
    if changes and not (writable and _write(state_dir, {**current, **changes})):
        _unsaved[key] = (current, changes)
    else:
        _unsaved.pop(key, None)
    return picked


def _update(state_dir: Path, raw: Any = None) -> dict[str, str]:
    state_dir = Path(state_dir)
    if safe_io.is_same_path(state_dir, LOOK_DIR):
        raise ValueError("색 원본 폴더에는 보기 설정을 적지 않아요.")
    valid = clean(raw)
    change = {k: v for k, v in valid.items() if isinstance(raw, dict) and raw.get(k) == v}
    with _lock:
        if change or str(state_dir) in _unsaved:
            try:
                with safe_io.lock_folders(state_dir / SAVE_NAME):
                    return _merge(state_dir, change, True)
            except (RuntimeError, OSError):
                pass  # 다른 창에서 저장 중이면 다음 조회 때 아직 바뀌지 않은 칸만 다시 써요.
        return _merge(state_dir, change, False)


def _sound_path(state_dir: Path) -> Path:
    # 백업은 첫 설치 전에 없고 게임 판이 바뀌면 이동해요. 두 창이 함께 쓰는 패치 폴더를 기준으로 삼아요.
    root = state_dir.parent.parent if state_dir.name == "mods" and state_dir.parent.name in ("backup", "backups") else state_dir
    return root / ".touqi-button-sound.json"


def _sound_record(path: Path) -> dict[str, Any]:
    safe_io.check_child(path.parent, path)
    try:
        item = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    if (not isinstance(item, dict) or item.get("buttonSound") not in ("on", "off")
            or type(item.get("revision")) is not int or item["revision"] < 0):
        raise ValueError("버튼 소리 설정을 읽지 못했어요.")
    return item


def _sound(state_dir: Path, raw: Any = None) -> dict[str, str]:
    path = _sound_path(Path(state_dir))
    raw = raw if isinstance(raw, dict) else {}
    change = raw.get("buttonSound")
    wanted = change if change in ("on", "off") else None
    # 사용자가 보고 누른 판을 기준으로 해요. 옛 창은 잠금을 잡기 직전에 미리 읽어요.
    stamp = raw.get("soundRevision")
    seen = int(stamp) if isinstance(stamp, str) and re.fullmatch(r"[0-9]{1,18}", stamp) else None
    with _lock:
        pending = _pending_sound.get(path)
        try:
            if wanted and "soundRevision" not in raw:
                seen = _sound_record(path).get("revision", 0)
            with safe_io.lock_folders(path) if wanted or pending else nullcontext():
                item = _sound_record(path)
                revision = item.get("revision", 0)
                if pending and not wanted:
                    seen, wanted = pending
                # 보류 중 다른 창이 새로 저장했다면 값이 돌아왔어도 덮지 않아요.
                conflict = wanted is not None and seen != revision
                if wanted and not conflict:
                    item.update(buttonSound=wanted, revision=revision + 1)
                    safe_io.atomic_write_bytes(path, (json.dumps(item) + "\n").encode("utf-8"))
                _pending_sound.pop(path, None)
                out = {"buttonSound": item["buttonSound"], "soundRevision": str(item["revision"])} if item else {}
                if conflict:
                    out["soundChanged"] = "true"
                return out
        except (RuntimeError, ValueError, OSError):
            if wanted:
                _pending_sound[path] = (seen, wanted)
            prior, value = _pending_sound.get(path, (None, "off"))
            out = {"buttonSound": value, "soundPending": "true"}
            if prior is not None:
                out["soundRevision"] = str(prior)
            return out


_WINDOWS = {"gui": (1280, 800), "companion": (1366, 768)}


def _window_valid(item: Any) -> bool:
    if not isinstance(item, dict) or item.keys() != {"width", "height", "locked", "fit", "revision"}:
        return False
    return (type(item["width"]) is int and 320 <= item["width"] <= 7680
            and type(item["height"]) is int and 320 <= item["height"] <= 7680
            and type(item["locked"]) is bool and type(item["fit"]) is bool
            and type(item["revision"]) is int and 0 <= item["revision"] < 2**48)


def window_size(state_dir: Path, window: str, change: Any = None, before: Any = None) -> dict[str, Any]:
    """두 전용 창의 크기는 색과 달리 따로 기록해요. 종류와 경로는 서버가 정해요."""
    width, height = _WINDOWS[window]
    default = dict(width=width, height=height, locked=False, fit=False, revision=0)
    path = _sound_path(Path(state_dir)).with_name(f".touqi-window-{window}.json")
    with _lock:
        try:
            with safe_io.lock_folders(path) if change is not None or path.exists() else nullcontext():
                safe_io.check_child(path.parent, path)
                try:
                    current = json.loads(path.read_text(encoding="utf-8-sig"))
                except FileNotFoundError:
                    current = default
                if not _window_valid(current):
                    raise ValueError()
                if change is not None:
                    if not _window_valid(change):
                        return {"windowSize": current, "windowIssue": "invalid"}
                    if change["revision"] != current["revision"]:
                        # 이전 저장이 성공했지만 응답만 늦을 때도 다른 창이 고른 값은 지켜요.
                        if not (_window_valid(before) and before["revision"] == change["revision"] and
                                current == {**before, "revision": before["revision"] + 1}):
                            return {"windowSize": current, "windowIssue": "changed"}
                        change = {**change, "revision": current["revision"]}
                    if change != current:
                        next_size = {**change, "revision": current["revision"] + 1}
                        if not _window_valid(next_size):
                            raise ValueError()
                        safe_io.atomic_write_bytes(path, (json.dumps(next_size) + "\n").encode("ascii"))
                        current = next_size
                return {"windowSize": current}
        except (OSError, ValueError, RuntimeError):
            # 읽을 수 없는 파일, 다른 앱이 사용 중인 파일은 덮어쓰지 않아요.
            return {"windowIssue": "storage"}


def read(state_dir: Path, window: str = "") -> dict[str, Any]:
    size = window_size(state_dir, window) if window else {}
    return {**_update(state_dir), **_sound(state_dir), **size}


def save(state_dir: Path, raw: Any, window: str = "") -> dict[str, Any]:
    if window and isinstance(raw, dict) and "windowSize" in raw:
        return window_size(state_dir, window, raw["windowSize"], raw.get("beforeSize"))
    return {**_update(state_dir, raw), **_sound(state_dir, raw)}


def choices() -> dict[str, Any]:
    src = source()
    return {"hues": [{"id": h["id"], "name": h["name"], "help": h["help"],
                      "day": [h["day"][k] for k in ("paper", "strip", "main")], "night": [h["night"][k] for k in ("paper", "strip", "main")]}
                     for h in src["hues"]], "tones": src["tones"]}


def render(page: str, state_dir: Path) -> str:
    """`<!--look-->` 와 `<i data-ic="이름"></i>` 자리를 채워요. 고른 색이 처음부터 보여서 화면이 번쩍이지 않아요."""
    picked = read(state_dir)
    tone = "night" if picked["tone"] == "night" else "day"
    head = (tab_icon(picked["hue"]) + '\n<link rel="stylesheet" href="/look.css">\n<script>'
            + ("matchMedia('(prefers-color-scheme: dark)').matches&&(document.documentElement.dataset.tone='night');" if picked["tone"] == "auto" else "")
            + "</script>\n<script src=\"/look.js\"></script>")
    page = page.replace("<html lang=\"ko\"", f"<html lang=\"ko\" data-hue=\"{picked['hue']}\" data-tone=\"{tone}\" data-tone-set=\"{picked['tone']}\" data-button-sound=\"{picked.get('buttonSound', 'on')}\"", 1)
    mark = "server" if picked.get("soundPending") else "changed" if picked.get("soundChanged") else ""
    revision = picked.get("soundRevision", "" if mark == "server" else "0")
    page = page.replace('<html lang="ko"', f'<html lang="ko" data-sound-revision="{revision}" data-sound-pending="{mark}"', 1)
    page = page.replace("<!--look-->", head, 1).replace("<!--seal-->", SEAL)
    return re.sub(r'<i data-ic="([\w-]+)"(?: class="([\w ]+)")?></i>', lambda m: icon(m[1], m[2] or ""), page)


def js() -> str:
    data = json.dumps({"icons": icons(), "sounds": BUTTON_SOUNDS, **choices()}, ensure_ascii=False)
    return (LOOK_DIR / "look.js").read_text(encoding="utf-8").replace('"__LOOK_DATA__"', data, 1)


def asset(path: str) -> tuple[str, bytes] | None:
    """두 서버가 함께 쓰는 주소. 우리 것이 아니면 None."""
    if path == "/favicon.ico" or path.startswith("/look/lantern-"):
        src = source()
        name = f"lantern-{src['default']['hue']}.ico" if path == "/favicon.ico" else path.removeprefix("/look/")
        if name not in {f"lantern-{h['id']}.ico" for h in src["hues"]}:
            return None
        return "image/x-icon", (LOOK_DIR / name).read_bytes()
    if path == "/look.css":
        return "text/css; charset=utf-8", css().encode("utf-8")
    if path == "/look.js":
        return "application/javascript; charset=utf-8", js().encode("utf-8")
    if path in BUTTON_SOUNDS.values():
        file = LOOK_DIR / path.rsplit("/", 1)[-1]
        try:
            if file.resolve(strict=True) == file and file.is_file():
                return "audio/wav", file.read_bytes()
        except (OSError, RuntimeError):
            pass
        return None
    if path == "/look/title.woff2":
        return "font/woff2", (LOOK_DIR / "title.woff2").read_bytes()
    name = path.removeprefix("/look/")
    if path.startswith("/look/") and name in FONTS:
        return "font/woff2", (LOOK_DIR / name).read_bytes()
    return None
