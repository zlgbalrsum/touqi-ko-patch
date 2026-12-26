"""두칠 화면의 색 · 아이콘 · 글꼴 · 공용 부품. 모드 창과 컴패니언이 똑같이 받아 써요(표준 라이브러리만).

고칠 곳
  색          look.json   — 색 세 벌 × 낮 · 밤. 여기 한 값을 바꾸면 두 화면이 함께 바뀌어요
  아이콘      icons.json  — 두칠 아이콘 한 벌
  부품        base.css · look.js
폰 안내와 README 머리 그림은 파일로 굳혀 두니 색을 바꾼 뒤 `python -B tools/build_look.py` 를 한 번 돌려요.
"""

from __future__ import annotations

import json
import re
import threading
import urllib.parse
from pathlib import Path
from typing import Any

import safe_io

LOOK_DIR = Path(__file__).resolve().parent
FONTS = {"font-400.woff2": 400, "font-700.woff2": 700}
SAVE_NAME = "look.json"
SEAL = ('<svg class="seal" viewBox="0 0 24 24" aria-hidden="true"><path class="b" d="M4 1.5h15.5l3 3V20l-2.5 2.5H4.5l-3-3V4z"/>'
        '<path class="c" d="M5 12.2 19 9.4M10.8 5v11l1.7 1.8h6.3v-2.8"/></svg>')

_lock = threading.RLock()
# 마지막으로 읽은 값과, 아직 저장하지 못한 칸만 따로 기억해요.
_unsaved: dict[str, tuple[dict[str, Any], dict[str, str]]] = {}


def source() -> dict[str, Any]:
    return json.loads((LOOK_DIR / "look.json").read_text(encoding="utf-8"))


def icons() -> dict[str, str]:
    raw = json.loads((LOOK_DIR / "icons.json").read_text(encoding="utf-8"))
    return {k: v for k, v in raw.items() if not k.startswith("_")}


def icon(name: str, cls: str = "") -> str:
    return f'<svg class="ic{" " + cls if cls else ""}" viewBox="0 0 24 24" aria-hidden="true">{icons()[name]}</svg>'


def colors(hue: str, tone: str) -> dict[str, str]:
    """색 한 벌(낮 · 밤이 함께 쓰는 뜻 색 + 고른 색)."""
    src = source()
    return {**src["common"][tone], **next(h for h in src["hues"] if h["id"] == hue)[tone]}


def tab_icon(hue: str) -> str:
    """브라우저 탭 아이콘 — 화면 왼쪽 위와 같은 도장이에요. 탭 띠가 밝든 어둡든 보이게 도장만 두고 바탕은 비워요."""
    c = colors(hue, "day")
    seal = (SEAL.replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ', 1).replace('viewBox="0 0 24 24"', 'viewBox="1 1 22 22"', 1)
            .replace('class="b"', f'fill="{c["strip-icon"]}"', 1)
            .replace('class="c"', f'fill="none" stroke="{c["strip"]}" stroke-width="2.6"', 1))
    return '<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,' + urllib.parse.quote(seal, safe="") + '">'


def css() -> str:
    """두 화면이 받는 스타일 하나: 글꼴 + 색 변수 + 공용 부품."""
    src = source()
    out = [f"@font-face{{ font-family:'Touqi UI'; font-weight:{w}; font-display:swap; src:url('/look/{f}') format('woff2') }}"
           for f, w in FONTS.items()]
    out.append(":root{ " + "; ".join(f"--mix-{k}:{v}%" for k, v in src["mix"].items()) + " }")
    for hue in src["hues"]:
        for tone in ("day", "night"):
            body = "; ".join(f"--{k}:{v}" for k, v in colors(hue["id"], tone).items())
            out.append(f":root[data-hue={hue['id']}][data-tone={tone}]{{ color-scheme:{'dark' if tone == 'night' else 'light'}; {body} }}")
    out.extend((LOOK_DIR / name).read_text(encoding="utf-8") for name in ("design-shared.css", "base.css"))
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


def read(state_dir: Path) -> dict[str, str]:
    return _update(state_dir)


def save(state_dir: Path, raw: Any) -> dict[str, str]:
    return _update(state_dir, raw)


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
    page = page.replace("<html lang=\"ko\"", f"<html lang=\"ko\" data-hue=\"{picked['hue']}\" data-tone=\"{tone}\" data-tone-set=\"{picked['tone']}\"", 1)
    page = page.replace("<!--look-->", head, 1).replace("<!--seal-->", SEAL)
    return re.sub(r'<i data-ic="([\w-]+)"(?: class="([\w ]+)")?></i>', lambda m: icon(m[1], m[2] or ""), page)


def js() -> str:
    data = json.dumps({"icons": icons(), **choices()}, ensure_ascii=False)
    return (LOOK_DIR / "look.js").read_text(encoding="utf-8").replace('"__LOOK_DATA__"', data, 1)


def asset(path: str) -> tuple[str, bytes] | None:
    """두 서버가 함께 쓰는 주소. 우리 것이 아니면 None."""
    if path == "/look.css":
        return "text/css; charset=utf-8", css().encode("utf-8")
    if path == "/look.js":
        return "application/javascript; charset=utf-8", js().encode("utf-8")
    name = path.removeprefix("/look/")
    if path.startswith("/look/") and name in FONTS:
        return "font/woff2", (LOOK_DIR / name).read_bytes()
    return None
