"""꼴 스킨이 같이 쓰는 원작 화면의 자리 — 메뉴 · 저장 · 설정 · 대사 기록 · 생방송 창 · 귀왕 창.

그림 이름 · 크기 · 놓이는 자리 · 적힌 글은 여기 한 곳에만 적어요(게임 자료에서 읽은 값이고, 원작 그림은 없어요).
꼴마다 굽는 대본이 「어떻게 생겼나」 만 `Kit` 으로 채우면, `dress` 가 skin.json 의 art · images 줄을 만들어 줘요.
자리는 모두 960×540 좌표예요.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

Layers = list[dict[str, Any]]

# 메뉴 단추: (평소 그림, 가리킬 때 그림, 글, 원작 x, 원작 y). 차례는 눈으로 읽는 순서예요
MENU = (
    ("菜单存档A", "菜单存档B", "저장", 92, 129), ("菜单读档A", "菜单读档B", "불러오기", 335, 158), ("菜单回顾A", "菜单回顾B", "대사 기록", 600, 142),
    ("菜单资料A", "菜单资料B", "자료", 66, 246), ("菜单设置A", "菜单设置B", "설정", 320, 262), ("操作说明A", "操作说明B", "조작 설명", 583, 244),
    ("菜单特典A", "菜单特典B", "특전", 80, 341), ("菜单商城A", "菜单商城B", "상점", 331, 358), ("退出1", "退出2", "종료", 595, 351),
)
MENU_SIZE = (222, 76)
MENU_BACK = (805, 65, 99, 32)  # 특전 화면도 같은 그림을 다른 자리에 써서 옮기면 안 돼요
SAVE_BACK = (740, 240)
SETTING_BACK, SETTING_TITLE = (735, 70), (685, 170)
SLIDER = (284, 36)  # 설정의 소리 막대. x 225, y 89 · 188 · 285
SETTING_ROWS = (("배경음", 107), ("효과음", 206), ("음성", 303))  # 글과 세로 가운데. 막대 왼쪽(x 225)에 적어요
SETTING_TOGGLES = (("전체 화면", 92), ("창 모드", 158), ("수동", 257), ("자동", 322))  # 동그라미 왼쪽(x 610)에 적어요
LIVE_AT = {"window": [1, -20]}  # 생방송 창은 (-1, 380)에 놓여요. 보통 대화 창(0, 360) 자리로 옮겨 이름표와 글 자리를 같이 써요


def text(words: str, role: str, center: tuple[float, float], size: float, font: str, weight: int = 600, anchor: str = "center", spacing: float = 0) -> dict[str, Any]:
    out = {"draw": "text", "role": role, "text": words, "font": font, "weight": weight, "size": size, "center": list(center)}
    return out | ({"anchor": anchor} if anchor != "center" else {}) | ({"spacing": spacing} if spacing else {})


class Kit:
    """꼴 하나의 생김새. 돌려주는 값은 (너비, 높이, 겹) 이고, 자리를 옮기고 싶으면 넷째에 화면 자리 [x, y] 를 적어요."""

    def menu_page(self) -> Layers: ...
    def menu_button(self, n: int, words: str, on: bool) -> tuple: ...
    def menu_back(self) -> tuple: ...
    def save_page(self) -> Layers: ...
    def save_slot(self) -> tuple: ...
    def save_arrow(self, left: bool) -> tuple: ...  # 자료 화면도 같이 써요. 45×48 을 지켜요
    def save_back(self, on: bool) -> tuple: ...
    def setting_page(self) -> Layers: ...
    def setting_slider(self, full: bool) -> Layers: ...
    def setting_toggle(self, on: bool) -> tuple: ...  # 55×54
    def setting_button(self, words: str, n: int) -> tuple: ...
    def log_page(self) -> Layers | None: ...
    def log_close(self) -> tuple | None: ...  # 다른 두 화면도 같이 써요. 63×134 를 지켜요
    def ghost(self) -> Layers: ...


def dress(kit: Kit) -> tuple[dict[str, Any], dict[str, Any]]:
    """메뉴 · 저장 · 설정 · 대사 기록 · 귀왕 창의 art 와 images."""
    art: dict[str, Any] = {}
    images: dict[str, Any] = {}

    def put(path: str, name: str, got: tuple | Layers, home: tuple[float, float] | None = None, part: str = "menu", **more: Any) -> None:
        w, h, layers, *moved = got if isinstance(got, tuple) else (960, 540, got)
        art[name] = {"size": [w, h], "layers": layers}
        images[f"Graphics/{path}.png"] = {"art": name, "part": part}
        if moved and home:
            images[f"Graphics/{path}.png"]["at"] = [moved[0][0] - home[0], moved[0][1] - home[1]]
        images[f"Graphics/{path}.png"].update(more)

    put("Other/菜单", "menu-page", kit.menu_page())
    for n, (off, on, words, x, y) in enumerate(MENU):
        put(f"Button/{off}", f"menu-{n + 1}", kit.menu_button(n, words, False), (x, y))
        put(f"Button/{on}", f"menu-{n + 1}-on", kit.menu_button(n, words, True), (x, y))
    put("Button/菜单返回", "menu-back", kit.menu_back())
    put("UI/档案", "save-page", kit.save_page())
    put("Button/档案按钮", "save-slot", kit.save_slot())
    put("Button/档案左翻页", "save-prev", kit.save_arrow(True))
    put("Button/档案右翻页", "save-next", kit.save_arrow(False))
    put("Button/档案返回A", "save-back", kit.save_back(False), SAVE_BACK)
    put("Button/档案返回B", "save-back-on", kit.save_back(True), SAVE_BACK)
    put("UI/设置", "setting-page", kit.setting_page())
    put("UI/滚动条A", "slider", (*SLIDER, kit.setting_slider(False)))
    put("UI/滚动条B", "slider-full", (*SLIDER, kit.setting_slider(True)))
    put("Button/设置选中A", "toggle", kit.setting_toggle(False))
    put("Button/设置选中B", "toggle-on", kit.setting_toggle(True))
    put("Button/设置返回", "setting-back", kit.setting_button("돌아가기", 0), SETTING_BACK)
    put("Button/返回标题", "setting-title", kit.setting_button("타이틀로", 1), SETTING_TITLE)
    if (page := kit.log_page()) is not None:
        put("UI/回顾", "log-page", page)
        put("Button/回顾返回", "log-close", kit.log_close())
    put("Half/鬼王立绘/对话框", "ghost", kit.ghost(), part="dialog", window=True)
    return art, images


def lines(value: Any, depth: int = 0) -> str:
    """그림 겹 하나가 한 줄이 되게 적어요. 바뀐 곳을 눈으로 견주기 쉬워요."""
    flat = json.dumps(value, ensure_ascii=False)
    if not isinstance(value, (dict, list)) or not value or (len(flat) < 230 and depth):
        return flat
    pad, end = "  " * (depth + 1), "\n" + "  " * depth
    if isinstance(value, list):
        return "[\n" + ",\n".join(pad + lines(v, depth + 1) for v in value) + end + "]"
    return "{\n" + ",\n".join(f"{pad}{json.dumps(k, ensure_ascii=False)}: {lines(v, depth + 1)}" for k, v in value.items()) + end + "}"


def skin_json(path: Path, kit: Kit, more_art: dict[str, Any] | None = None, more_images: dict[str, Any] | None = None) -> bytes:
    """art · images 를 굽는 대본이 만든 줄로 새로 채운 skin.json. 대본에서 뺀 그림은 여기서도 빠져요."""
    data = json.loads(path.read_text(encoding="utf-8"))
    art, images = dress(kit)
    for key, new in (("art", (more_art or {}) | art), ("images", (more_images or {}) | images)):
        data[key] = {k: new[k] for k in data[key] if k in new} | new  # 적힌 차례는 그대로예요
    return (lines(data) + "\n").encode("utf-8")
