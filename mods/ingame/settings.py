"""설정값의 원본(`options/*.json` · `palettes.json` · 색은 `look/look.json` 도)과 화면 코드(`runtime/*.js`)를 읽는 한 곳.

새 항목은 `options/` 에 한 덩어리 더하면 끝나요. 게임 안 화면 · 저장 검사 · 처음 값이 모두 이 원본에서 나와요.
같은 검사가 `runtime/10-settings.js` 에도 있어요. 둘이 어긋나면 `mods/tests/test_settings.py` 가 알려 줘요.
파이썬 기본 기능만 써요(한패 설치기도 이 파일을 불러요).
"""

from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from look import look
from skins import shapes

HERE = Path(__file__).resolve().parent
OPTIONS_DIR = HERE / "options"
PALETTES_PATH = HERE / "palettes.json"
RUNTIME_DIR = HERE / "runtime"

CFG_VERSION = 2
STORAGE_KEY = "touqi_mod_cfg"
BOOT_KEY = "touqi_mod_boot"
TABS = ("skin", "text", "screen", "effect", "ease")
APPLY = ("now", "next", "restart")
TYPES = ("choice", "bool", "range", "parts")
# 옛 판(v1.2.x)이 읽는 이름. 새 항목 셋에서 거꾸로 셈해 같이 적어 둬요
CALM_KEYS = ("flashCalm", "shakeCalm", "effectCalm")

_KEY = re.compile(r"[a-z][A-Za-z0-9]*")
_PALETTE_ID = re.compile(r"[a-z]+")
_NUMBER = re.compile(r"-?[0-9]{1,9}(\.[0-9]{1,6})?")
_HEX = re.compile(r"#[0-9a-f]{6}")
_RUNTIME_FILE = re.compile(r"\d\d-[a-z0-9-]+\.js")


def _read(path: Path) -> dict[str, Any]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError(f"{path.name}: 맨 바깥이 {{ }} 꼴이어야 해요.")
    return obj


def _fill_from_look(raw: dict[str, Any]) -> None:
    """`look` 이 적힌 판의 이름과 색을 `look/look.json` 에서 채워요. 게임 밖 창과 같은 원본이라 거기 한 값을 바꾸면 스킨도 따라와요."""
    raw.pop("look_설명", None)
    pairs = raw.pop("look", None)
    names = {h["id"]: h["name"] for h in look.source()["hues"]}
    for p in raw["palettes"]:
        if "look" not in p:
            continue
        written = {"label", "colors", "modal", "flash"} & p.keys()
        if written:
            raise ValueError(f"palettes.json: {p['id']} 의 색과 이름은 look.json 에서 받아요. {sorted(written)} 을 지워 주세요.")
        if pairs is None:
            raise ValueError(f"palettes.json: 색 이름을 잇는 look 표가 없어서 {p['id']} 의 색을 못 채워요.")
        if p["look"] not in names:
            raise ValueError(f"palettes.json: {p['id']} 이 가리키는 색이 look.json 에 없어요: {p['look']}")
        src = look.colors(p["look"], pairs["tone"])

        def pick(name: str) -> str:
            color = str(src.get(name)).lower()
            if re.fullmatch(r"#[0-9a-f]{3}", color):
                color = "#" + "".join(c * 2 for c in color[1:])
            if not _HEX.fullmatch(color):
                raise ValueError(f"palettes.json: look.json 의 {name} 은 불투명한 색이 아니라서 스킨에 못 써요: {src.get(name)}")
            return color

        p["label"] = names[p["look"]]
        for group in ("colors", "modal"):
            p[group] = {k: pick(v) for k, v in pairs[group].items()}
        flash = pick(pairs["flash"])
        p["flash"] = ",".join(str(int(flash[i : i + 2], 16)) for i in (1, 3, 5))


@lru_cache(maxsize=None)
def _palettes_json() -> str:
    raw = _read(PALETTES_PATH)
    _fill_from_look(raw)
    base = raw["palettes"][0]
    if base["id"] != "original":
        raise ValueError("palettes.json: 첫 판은 original 이어야 해요.")
    seen: set[str] = set()
    for p in raw["palettes"]:
        pid = p["id"]
        if not _PALETTE_ID.fullmatch(pid) or pid in seen or pid == "auto":
            raise ValueError(f"palettes.json: 판 이름표는 겹치지 않는 영문 소문자만 돼요: {pid}")
        seen.add(pid)
        if p["status"] not in ("ready", "making", "empty"):
            raise ValueError(f"palettes.json: {pid} 의 status 를 모르겠어요: {p['status']}")
        if set(p["modal"]) != set(base["modal"]):
            raise ValueError(f"palettes.json: {pid} 의 modal 색 자리가 original 과 달라요.")
        for name, color in {**p["colors"], **p["modal"]}.items():
            if not _HEX.fullmatch(color):
                raise ValueError(f"palettes.json: {pid}.{name} 은 #rrggbb 소문자로 적어요: {color}")
        if len(p["outline"]) != 2 or not all(isinstance(n, int) and 247 <= n <= 255 and n != 250 for n in p["outline"]):
            raise ValueError(f"palettes.json: {pid} 의 outline 은 [표준, 진하게] 신호(247~255, 250 빼고)예요.")
    return json.dumps(raw, ensure_ascii=False)


def palettes() -> dict[str, Any]:
    return json.loads(_palettes_json())


def calm_themes() -> tuple[str, ...]:
    """원작 그림의 모양은 두고 색만 바꾸는 판. 바탕 색(`paperBg`)까지 적힌 판이에요(`runtime/56-skin-text.js` 와 같은 기준)."""
    return tuple(p["id"] for p in palettes()["palettes"] if p["status"] == "ready" and "paperBg" in p["colors"])


def _palette_values(auto: bool) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [{"value": "auto", "text": "스킨 따라"}] if auto else []
    for p in palettes()["palettes"]:
        v: dict[str, Any] = {"value": p["id"], "text": p["label"]}
        if p["id"] != "original":
            v["needs"] = f"skin_{p['id']}"
        if p["status"] != "ready":
            v["ready"] = False
        out.append(v)
    return out


def _check_option(opt: dict[str, Any], where: str) -> None:
    def bad(msg: str) -> None:
        raise ValueError(f"{where} · {opt.get('key')}: {msg}")

    if not _KEY.fullmatch(str(opt.get("key"))) or opt["key"] in ("v", "horrorCalm"):
        bad("쓸 수 없는 이름이에요.")
    if opt["type"] not in TYPES or opt["apply"] not in APPLY or not opt.get("label"):
        bad("type · apply · label 을 확인해 주세요.")
    if opt["type"] == "choice":
        vals = [v["value"] for v in opt["values"]]
        if len({type(v) for v in vals}) != 1 or type(vals[0]) not in (str, int) or len(set(vals)) != len(vals):
            bad("values 는 겹치지 않는 같은 꼴(글자 또는 정수)이어야 해요.")
        if isinstance(vals[0], str) and any(v != v.lower() for v in vals):
            bad("값은 소문자로 적어요(읽을 때 소문자로 맞춰요).")
        if not set(opt.get("aliases", {}).values()) <= set(vals):
            bad("aliases 가 없는 값을 가리켜요.")
    if opt["type"] == "range":
        lo, hi, step = opt["min"], opt["max"], opt["step"]
        if step <= 0 or hi <= lo or abs((hi - lo) / step - round((hi - lo) / step)) > 1e-6:
            bad("min · max · step 이 딱 나누어떨어져야 해요.")
    if _coerce(opt, opt["default"]) != opt["default"]:
        bad("default 가 고를 수 있는 값이 아니에요.")


@lru_cache(maxsize=None)
def _schema_json() -> str:
    labels: dict[str, str] = {}
    notes: dict[str, str] = {}
    options: list[dict[str, Any]] = []
    bundles: list[dict[str, Any]] = []
    retired: list[str] = []  # 없앤 항목의 이름. 옛 저장본에 남아 있으면 조용히 버려요
    for fp in sorted(OPTIONS_DIR.glob("*.json")):
        raw = _read(fp)
        tab = raw["tab"]
        if tab not in TABS:
            raise ValueError(f"{fp.name}: 모르는 탭이에요: {tab}")
        if raw.get("label"):
            labels[tab] = raw["label"]
        if raw.get("note"):
            notes[tab] = raw["note"]
        for opt in raw["options"]:
            if opt.get("values") in ("@palettes", "@parts"):
                opt["values"] = _palette_values(opt["values"] == "@parts")
            if opt.get("values") == "@hues":  # 창 색 이름은 게임 밖 창과 같은 원본(look.json)에서 받아요
                from . import modal_look
                opt["values"] = modal_look.hue_values()
            if opt.get("values") == "@shapes":  # 꼴은 mods/skins/<이름표>/skin.json 한 폴더가 하나예요. 고를 꼴이 없으면 줄을 안 보여요
                opt["values"] = shapes.option_values()
                if len(opt["values"]) == 1:
                    opt["ready"] = False
            if opt["type"] == "choice":
                opt["values"] += opt.pop("more", [])
            opt["tab"] = tab
            _check_option(opt, fp.name)
            options.append(opt)
        retired += raw.get("retired", [])
        bundles += [{**b, "tab": tab} for b in raw.get("bundles", [])]
    by_key = {o["key"]: o for o in options}
    if len(by_key) != len(options):
        raise ValueError("options: 같은 key 가 두 번 나와요.")
    if set(retired) & {n for o in options for n in (o["key"], *o.get("from", []))}:
        raise ValueError("options: retired 에 적은 이름을 아직 쓰는 항목이 있어요.")
    if set(labels) != set(TABS):
        raise ValueError(f"options: 이름이 없는 탭이 있어요: {sorted(set(TABS) - set(labels))}")
    for b in bundles:
        for k, v in b["set"].items():
            if k not in by_key or _coerce(by_key[k], v) != v:
                raise ValueError(f"options: 묶음 「{b['label']}」 의 {k} 값이 이상해요.")
    tabs = [{"id": t, "label": labels[t], **({"note": notes[t]} if t in notes else {})} for t in TABS]
    return json.dumps({"tabs": tabs, "options": options, "bundles": bundles, "retired": retired}, ensure_ascii=False)


def schema() -> dict[str, Any]:
    """`{tabs, options, bundles, retired}`. 읽을 때마다 새 사본이라 고쳐도 원본은 그대로예요."""
    return json.loads(_schema_json())


def _coerce(opt: dict[str, Any], raw: Any) -> Any:
    """저장된 값 하나를 고를 수 있는 값으로 맞춰요. 못 맞추면 None(= 그 항목만 처음 값)."""
    if raw is None:
        return None
    kind = opt["type"]
    if kind == "parts":
        info = palettes()
        ids = {p["id"] for p in info["palettes"]}
        if not isinstance(raw, dict):
            return None
        return {part: raw[part] if isinstance(raw.get(part), str) and raw[part] in ids else "original" for part in info["parts"]}
    if isinstance(raw, (dict, list)):
        return None
    if isinstance(raw, bool):
        text = "true" if raw else "false"
    elif isinstance(raw, (int, float)):
        if abs(raw) > 1e300 or raw != raw:  # 무한대 · NaN · 터무니없이 긴 정수
            return None
        text = None
    else:
        text = str(raw).strip().lower()
    if kind == "bool":
        if raw is True or raw == 1 or text in ("true", "1"):
            return True
        return False if raw is False or raw == 0 or text in ("false", "0") else None
    if kind == "choice" and isinstance(opt["values"][0]["value"], str):
        text = opt.get("aliases", {}).get(text, text)
        return next((v["value"] for v in opt["values"] if v["value"] == text), None)
    # 여기부터는 수
    if isinstance(raw, bool) or (text is not None and not _NUMBER.fullmatch(text)):
        return None
    num = float(raw if text is None else text)
    if kind == "choice":
        return next((v["value"] for v in opt["values"] if v["value"] == num), None)
    num = min(max(num, opt["min"]), opt["max"])
    val = opt["min"] + math.floor((num - opt["min"]) / opt["step"] + 0.5) * opt["step"]
    val = round(val * 1e6) / 1e6
    return int(val) if val == int(val) else val


def horror_calm(cfg: dict[str, Any]) -> str:
    """옛 이름 하나로 줄인 값. 셋이 같으면 그 값, 다르면 하나라도 켰는지만 알려요."""
    vals = {cfg[k] for k in CALM_KEYS}
    return vals.pop() if len(vals) == 1 else "soft"


def default_cfg() -> dict[str, Any]:
    return normalize({})


def normalize(raw: Any) -> dict[str, Any]:
    """저장본 · 바깥 도구가 준 값을 지금 꼴로 맞춰요. 틀린 값은 그 항목만 처음 값, 모르는 이름은 그대로 남기고 없앤 항목은 버려요."""
    src = raw if isinstance(raw, dict) else {}
    info = schema()
    options = info["options"]
    old_names = {n for o in options for n in o.get("from", [])} | set(info["retired"])
    out = {k: v for k, v in src.items() if k not in old_names}
    for opt in options:
        val = None
        for name in (opt["key"], *opt.get("from", [])):
            if src.get(name) is not None:  # 새 이름이 있으면 옛 이름은 안 봐요
                val = _coerce(opt, src[name])
                break
        out[opt["key"]] = opt["default"] if val is None else val
    out["horrorCalm"] = horror_calm(out)
    ver = src.get("v")
    out["v"] = int(ver) if type(ver) in (int, float) and CFG_VERSION < ver < 1000 and ver == int(ver) else CFG_VERSION
    return out


def merge(saved: Any, patch: dict[str, Any]) -> dict[str, Any]:
    """저장본에 바깥 도구가 고른 것만 얹어요. 게임 안에서만 고를 수 있는 값은 그대로예요."""
    old = normalize(saved)
    new = {k: v for k, v in patch.items() if k != "horrorCalm" and v is not None}
    if patch.get("horrorCalm") is not None:
        new.update({k: patch["horrorCalm"] for k in CALM_KEYS if k not in new})
    for opt in schema()["options"]:
        key = opt["key"]
        if key not in new:
            continue
        value = _coerce(opt, new[key])
        if value is None:
            del new[key]  # 알 수 없는 값으로 이미 고른 칸을 초기화하지 않아요.
        elif opt["type"] == "parts":
            # 일부만 들어온 내 판도 나머지 부위를 그대로 가져와요.
            valid = {k: v for k, v in value.items() if new[key].get(k) == v}
            if valid:
                new[key] = {**(old[key] or {}), **valid}
            else:
                del new[key]
    result = normalize({**old, **new})
    result["v"] = max(old["v"], result["v"])
    return result


def runtime_files() -> list[Path]:
    files = sorted(RUNTIME_DIR.glob("*.js"))
    wrong = [f.name for f in files if not _RUNTIME_FILE.fullmatch(f.name)]
    if wrong or not files:
        raise ValueError(f"runtime/ 의 파일 이름은 `번호-이름.js` 꼴이어야 해요: {wrong}")
    return files


def _compact(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def load_runtime_js() -> str:
    """`runtime/*.js` 를 번호 순으로 이어 붙인 한 덩어리. 어디서 오류가 나도 게임 스크립트는 계속 돌아요.

    게임에 넣을 때는 빈 줄 · 주석만 있는 줄 · 들여쓰기를 빼요. 여러 줄에 걸친 글(백틱)은 쓰지 않는 약속이에요(시험이 봐요).
    """
    from . import modal_look

    lines = (ln.strip() for f in runtime_files() for ln in f.read_text(encoding="utf-8").splitlines())
    body = "\n".join(ln for ln in lines if ln and not ln.startswith("//"))
    body = body.replace("/*__TOUQI_MOD_SCHEMA__*/null", _compact(schema()), 1)
    body = body.replace("/*__TOUQI_MOD_PALETTES__*/null", _compact(palettes()), 1)
    body = body.replace("/*__TOUQI_MOD_CONTROLS__*/null", _compact(modal_look.control_source()), 1)
    body = body.replace("/*__TOUQI_MOD_LOOK__*/null", _compact(modal_look.window_source()), 1)
    body = body.replace("/*__TOUQI_MOD_SHAPES__*/null", _compact(shapes.runtime_source()), 1)
    return (
        "(function (root) {\n"
        '  "use strict";\n'
        "  if (!root || root.__TOUQI_MODS_INSTALLED__) return;\n"
        "  root.__TOUQI_MODS_INSTALLED__ = true;\n"
        "  try {\n\n"
        f"{body}\n"
        "  } catch (err) {\n"
        "    root.__TOUQI_MODS_ERROR__ = String((err && err.stack) || err);\n"
        "  }\n"
        '})(typeof globalThis !== "undefined" ? globalThis : typeof window !== "undefined" ? window : this);\n'
    )
