"""《두칠(頭七)》 공유용 한국어 패치 배포 ZIP 빌더.

- 원본 게임 파일(data00~05.bin, filemap.bin, Touqi.exe, config.bin, engine.cg 등)은
  단 1바이트도 포함하지 않습니다.
- 번역 텍스트는 원본 중국어 대사를 싣지 않고 d_/c_/v_ SHA-1 해시 키만 배포해
  사용자의 로컬 원본 Data/Game.bin에 직접 매칭·적용합니다.
- 모든 ZIP 경로는 '/' 구분자(zipfile.ZIP_DEFLATED)로 저장하며 출고 전 안전 검사를 수행합니다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import datetime
import hashlib
import io
import json
import math
import os
import re
import struct
import subprocess
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

from apply_translations import BITMAP_FONT_FILES, HEADER_TITLE_KO
from check_batches import load_done_items, load_speaker_glossary
from make_batches import CTRL_RE, SYSTEM_SENTINELS
import mods_link
from pack import default_work_dir
from build_companion_notes import NAME as NOTES_NAME, render as render_notes
import sync_name
from sync_version import load_release, sync, zip_name

BUNDLE_SCRIPTS = (
    "orgdat.py",
    "pack.py",
    "make_batches.py",
    "check_batches.py",
    "apply_translations.py",
    "restore.py",
    "mods_link.py",
    "modal-icons.json",  # 옛 모드 창의 아이콘을 바꿔도 되는지 새 그림의 지문과 대조해요
    "install.py",
    # 모드팩이 불러 쓰는 도구 (한패 설치만 할 때는 안 써요)
    "build_font.py",
    "render_posts.py",
)
# 시험, 저장소 전용 파일, 두칠 독립 전에 쓰던 치수 사본은 ZIP에서 빼요.
MODS_SKIP_RE = re.compile(r"(^|/)(tests/|docs/|test_[^/]*\.py$|\.git[^/]*$)|^look/design-shared\.(css|json)$")
MODS_REQUIRED = (
    "LICENSE", "requirements.txt", "ko_patch.py", "mod_manager.py", "mod_gui.py", "game_window.py", "safe_io.py",
    "live_settings.py", "gui/live-settings.js", "gui/live-settings.css",
    "ingame/runtime/12-preview.js", "ingame/runtime/88-remote.js",
    "companion/server.py", "companion/build_data.py", "companion/web/index.html",
    "companion/web/app.js", "companion/web/style.css",
    # 두 창에서 함께 읽는 그림, 글꼴과 사용권을 모두 확인해요.
    "assets/burst.svg", "assets/filaments.svg", "assets/help-tag.svg", "assets/scatter.svg", "assets/spark.svg",
    "assets/ink-0.webp", "assets/ink-1.webp", "assets/ink-2.webp",
    "gui/clock.woff2", "gui/paper.woff2", "gui/title-han.woff2", "gui/OFL-gowunbatang.txt", "gui/OFL-hanja.txt",
    "ingame/patch_ingame_menu.py", "ingame/settings.py", "ingame/modal_look.py", "assets/preview/look-jusa-seal.png", "ingame/horror_sounds.py", "ingame/screen_font.py",
    "assets/screen-fonts/chosungu/ChosunGu.TTF", "assets/screen-fonts/chosungu/LICENSE.txt",
    "assets/screen-fonts/faces/faces.ttf", "assets/screen-fonts/faces/faces.json", "assets/screen-fonts/faces/LICENSE.txt",
    "ingame/palettes.json", "ingame/options/10-skin.json",
    "ingame/runtime/00-base.js", "ingame/runtime/21-shape.js", "ingame/runtime/22-density.js",
    "ingame/runtime/44-face.js", "ingame/runtime/45-mall.js", "ingame/runtime/47-dialog-plan.js",
    "ingame/runtime/48-shape-layout.js", "ingame/runtime/49-chat-flow.js", "ingame/runtime/85-system.js", "ingame/runtime/90-bridge.js",
    "look/look.py", "look/look.json", "look/icons.json", "look/base.css", "look/look.js", "look/font-400.woff2", "look/font-700.woff2",
    "look/icons.css", "look/lantern-jusa.ico", "look/lantern-jijeon.ico", "look/lantern-ikki.ico",
    "look/tap.wav", "look/slide.wav", "look/press.wav", "look/return.wav",
    "gui/icons.json", "assets/mark.svg", "assets/moon-pass.svg", "assets/strips.svg",
    "assets/thread.svg", "look/title.woff2", "look/OFL-kirang.txt",
    "gui/index.html", "gui/gui.js", "gui/gui.css", "gui/skins.json",
    "assets/find-python.cmd", "assets/fonts/fonts.json", "assets/preview/font-pixel.png", "assets/audio/silence.mp3",
    "assets/fonts/notoserifhd/52.xfi", "assets/fonts/notoserifhd/LICENSE.txt",
    "qol/patch_qol.py", "qol/font_preset.py", "skins/build_skins.py", "skins/calm_skins.py", "skins/shapes.py", "skins/game_art.py",
    "skins/patch_shaders.py",
)

FORBIDDEN_BASENAMES = {
    "filemap.bin",
    "map.bin",
    "touqi.exe",
    "config.bin",
    "engine.cg",
    "bitmap.cmgl",
    "msyh.ttc",
    "malgun.ttf",
    "game.bin",
    "project.bin",
    "var.bin",
    "story.bin",
    "dress.bin",
    "welfare.bin",
    "mall.bin",
    "mallnew.bin",
    "malllimite.bin",
    "name.bin",
    "steam_api64.dll",
    "steam_api.dll",
    "sdkencryptedappticket64.dll",
    "secrets" + ".json",
    "desktop.ini",
    "latest.json",
    "hanja-map.json",
}
EXPECTED_MSYH_SHA256 = mods_link.EXPECTED_MSYH_SHA256
GITHUB_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
FORBIDDEN_PACK_RE = re.compile(r"^data\d+\.bin$", re.I)
IMAGE_EXTS = {".png", ".jpg", ".jpeg"}
TEXT_EXTS = {".cmd", ".py", ".json", ".txt", ".md", ".bat", ".js", ".css", ".html"}

# 개인 경로/민감 파일명 오탐·유출 검사 (도구 자체 문자열에 실제 경로가 남지 않도록 패턴 조합)
LEAK_PATTERNS = (
    re.compile(r"[A-Za-z]:[/\\]{1,4}Users[/\\]", re.I),
    re.compile(r"/home/[A-Za-z0-9._-]+/", re.I),
    re.compile(r"secrets\.json", re.I),
    re.compile(r'"LastOwner"', re.I),
)


def _now_utc() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256_file_stream(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _validate_github_repo(repo: str) -> str:
    cleaned = (repo or "").strip()
    if not cleaned:
        return ""
    if not GITHUB_REPO_RE.fullmatch(cleaned):
        raise ValueError(f"올바르지 않은 --github-repo 형식입니다(OWNER/REPO 필요): {repo!r}")
    owner, name = cleaned.split("/", 1)
    if owner in (".", "..") or name in (".", ".."):
        raise ValueError(f"허용되지 않은 --github-repo 세그먼트입니다: {repo!r}")
    return cleaned


def _git(work_dir: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "core.quotepath=off", "-C", str(work_dir), *args],
        capture_output=True, text=True, encoding="utf-8", check=True,
    ).stdout


GAME_APP_ID = mods_link.STEAM_APPID
RELEASE_PACKS = ("filemap.bin", "data02.bin", "data03.bin", "data04.bin", "data05.bin")


def _check_base(appid, buildid, packs: dict) -> None:
    """입력과 만든 ZIP에서 같은 게임·빌드와 원본 묶음을 확인해요."""
    if str(appid) != str(GAME_APP_ID) or not re.fullmatch(r"[1-9][0-9]*", str(buildid)):
        raise ValueError("두칠의 게임 번호 또는 기준 빌드 번호가 올바르지 않아요.")
    for name in RELEASE_PACKS:
        entry = packs.get(name) if isinstance(packs, dict) else None
        if not isinstance(entry, dict) or type(entry.get("size")) is not int or entry["size"] <= 0 or not re.fullmatch(r"[0-9a-f]{64}", str(entry.get("sha256", ""))):
            raise ValueError(f"기준 원본의 크기나 확인값이 없거나 잘못됐어요: {name}")


def _check_ready(work_dir: Path, version: str) -> None:
    """이미 나간 판 번호를 다시 쓰거나, 판 번호가 서로 어긋난 채로 나가지 않게 막아요."""
    if _git(work_dir, "tag", "--list", f"v{version}").strip():
        raise RuntimeError(f"v{version} 은 이미 나간 판이에요. release.json 의 version 을 올려 주세요.")
    stale = sync(work_dir, check=True)
    if stale:
        raise RuntimeError(f"판 번호가 어긋난 파일이 있어요: {stale} — python tools/sync_version.py 를 먼저 돌려 주세요.")
    wrong = sync_name.problems(work_dir)
    if wrong:
        raise RuntimeError(f"이름이 어긋난 자리가 있어요: {wrong[:5]} — python tools/sync_name.py 를 먼저 돌려 주세요.")
    for name in ("translations-hanja-delta.json", "glossary-hanja.json"):
        obj = json.loads((work_dir / "translations" / name).read_text(encoding="utf-8"))
        found = (obj.get("meta") or obj).get("patch_version")
        if found != version:
            raise RuntimeError(f"{name} 이 v{found} 자료예요 — python tools/build_hanja_delta.py --verify 를 먼저 돌려 주세요.")


def _shapes_module():
    mods_dir = str(Path(__file__).resolve().parent.parent / "mods")
    if mods_dir not in sys.path:
        sys.path.append(mods_dir)
    from skins import shapes

    return shapes


def _check_shape_bundle(
    available: set[str],
    read_bytes: Callable[[str], bytes],
    *,
    expected_ready: set[str] | None = None,
) -> None:
    """꼴 스킨 `skins/*/skin.json` · 각 겹의 `art/*.png` · 쓰는 2배(`*hd`) 글꼴이 빠짐없이 들어 있는지 검사해요."""
    shapes = _shapes_module()
    skin_files = sorted(n for n in available if re.fullmatch(r"skins/[^/]+/skin\.json", n))
    ready: dict[str, dict] = {}
    for rel in skin_files:
        sid = rel.split("/")[1]
        parsed = shapes.check(sid, json.loads(read_bytes(rel).decode("utf-8-sig")))
        if parsed["status"] == "ready":
            ready[sid] = parsed
    missing: list[str] = []
    if expected_ready is not None:
        for sid in sorted(expected_ready - set(ready)):
            missing.append(f"skins/{sid}/skin.json")
    if not ready and not missing:
        raise ValueError("꼴 스킨(status=ready) skin.json 이 하나도 없어요.")
    seen_fonts: set[str] = set()
    for sid, shape in ready.items():
        d = shape["density"]
        for art in shape["art"].values():
            for layer in shapes.flat_layers(art["layers"]):
                if layer.get("file"):
                    rel = f"skins/{sid}/art/{layer['file']}"
                elif layer["draw"] == "text":
                    rel = f"skins/{sid}/art/{shapes.text_file(layer, d)}"
                else:
                    continue
                if rel not in available:
                    missing.append(rel)
        face = shape["text"]["face"]
        if face and face not in seen_fonts:
            seen_fonts.add(face)
            hd = f"{face}hd"
            xfi_rel = f"assets/fonts/{hd}/52.xfi"
            lic_rel = f"assets/fonts/{hd}/LICENSE.txt"
            for rel in (xfi_rel, lic_rel):
                if rel not in available:
                    missing.append(rel)
            if xfi_rel in available:
                buf = read_bytes(xfi_rel)
                if len(buf) < 20:
                    raise ValueError(f"꼴 글꼴 헤더가 너무 짧아요: {xfi_rel}")
                cols, rows, cell, _, count = struct.unpack_from("<5i", buf, 0)
                if cell != 52 or cols <= 0 or rows <= 0 or count <= 0 or len(buf) != 20 + 14 * count:
                    raise ValueError(f"꼴 글꼴 52.xfi 형식이 올바르지 않아요: {xfi_rel}")
                pages = math.ceil(count / (cols * rows))
                for i in range(1, pages + 1):
                    page_rel = f"assets/fonts/{hd}/52-{i}.png"
                    if page_rel not in available:
                        missing.append(page_rel)
    if missing:
        raise ValueError(f"꼴 스킨 필수 파일 누락: {sorted(set(missing))}")


def _mod_files(work_dir: Path) -> dict[str, Path]:
    """ZIP 에 넣을 모드팩 파일. 내려받는 사람 PC 에서 만드는 캐시 · 백업은 .gitignore 가 걸러 줘요."""
    mods = work_dir / "mods"
    stray = [n for n in _git(mods, "ls-files", "--others", "--exclude-standard").splitlines() if not MODS_SKIP_RE.search(n)]
    if stray:
        raise RuntimeError(f"mods 폴더에 커밋하지 않은 새 파일이 있어요. 커밋하거나 치운 뒤 다시 만들어 주세요: {stray[:5]}")
    names = _git(mods, "ls-files", "--cached").splitlines()
    files = {n: mods / n for n in sorted(names) if not MODS_SKIP_RE.search(n) and (mods / n).is_file()}
    missing = [n for n in MODS_REQUIRED if n not in files]
    if missing or not any(n.endswith(".bat") for n in files):
        raise RuntimeError(f"모드팩에 빠진 파일이 있어요: {missing or '실행 파일'}")
    shapes = _shapes_module()
    expected_ready = {sid for sid, s in shapes.load(mods / "skins", strict=True).items() if s["status"] == "ready"}
    _check_shape_bundle(set(files), lambda rel: files[rel].read_bytes(), expected_ready=expected_ready)
    return files


# ZIP 에 함께 넣는 파이썬. python.org 의 공식 「Windows embeddable package (64-bit)」 와 PyPI 의 pip 예요.
# 판을 올릴 때는 주소와 SHA-256 을 함께 바꿔요. 모드 부품(numpy · opencv)이 그 파이썬용으로 나와 있는지 먼저 봐요
PYTHON_PARTS = {
    "python-3.12.10-embed-amd64.zip": (
        "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip",
        "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3",
    ),
    "pip-26.3.1-py3-none-any.whl": (
        "https://files.pythonhosted.org/packages/81/58/267b69da183283de67d6f1567dca30b7725f556a5a96451a096e426097e4/pip-26.3.1-py3-none-any.whl",
        "5a08f47025d7d2502ca1434017098ba9ad26ab253cbfde8065aa4accc0d22afb",
    ),
}


def _python_files(work_dir: Path) -> dict[str, bytes]:
    """사용자가 파이썬을 따로 깔지 않아도 되게 `python/` 폴더에 넣을 파일. 처음 한 번만 받고 `build/python` 에 둬요."""
    cache = work_dir / "build" / "python"
    cache.mkdir(parents=True, exist_ok=True)
    raws: dict[str, bytes] = {}
    for name, (url, sha) in PYTHON_PARTS.items():
        fp = cache / name
        if not fp.is_file() or _sha256_file_stream(fp) != sha:
            with urllib.request.urlopen(url, timeout=60) as resp:
                raw = resp.read()
            if hashlib.sha256(raw).hexdigest() != sha:
                raise RuntimeError(f"받은 파이썬 파일이 적어 둔 것과 달라요: {name}")
            mods_link.write_atomic(fp, raw)
        raws[name] = fp.read_bytes()
    out: dict[str, bytes] = {}
    for name, raw in raws.items():
        if name.endswith(".whl"):
            out[f"python/{name}"] = raw
            continue
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            out |= {f"python/{i.filename}": zf.read(i) for i in zf.infolist() if not i.is_dir()}
    pth = next(n for n in out if n.endswith("._pth"))
    # 이 파일이 있으면 PC 에 깔린 다른 파이썬 · 환경변수를 안 봐요. site 는 부품(python-parts)을 쓰려고 켜요
    out[pth] = (Path(pth).stem.split(".")[0] + ".zip\r\n.\r\nimport site\r\n").encode("ascii")
    out["python/touqi-python.txt"] = (
        "두칠 한국어 패치에 함께 넣은 파이썬이에요. 이 폴더는 이 패치만 쓰고, PC 에는 아무것도 깔지 않아요.\r\n"
        + "".join(f"  {name}\r\n    {url}\r\n    SHA-256 {sha}\r\n" for name, (url, sha) in PYTHON_PARTS.items())
        + "라이선스: LICENSE.txt (Python) · pip 는 MIT\r\n"
    ).encode("utf-8")
    return out


def _is_done_batch_file(fp: Path) -> bool:
    name = fp.name
    if not fp.is_file():
        return False
    if name.startswith(".") or name.endswith(".error.json") or ".tmp" in name:
        return False
    return name.startswith("batch_") and name.endswith(".json")


def _validate_arcname(arcname: str) -> None:
    if "\\" in arcname:
        raise ValueError(f"ZIP 경로에 역슬래시가 포함됨: {arcname}")
    if arcname.startswith("/") or re.match(r"^[A-Za-z]:", arcname):
        raise ValueError(f"ZIP 절대 경로 금지: {arcname}")
    parts = arcname.split("/")
    if any(p in ("", ".", "..", "__pycache__") for p in parts):
        raise ValueError(f"허용되지 않은 ZIP 경로 세그먼트: {arcname}")
    base = parts[-1].lower()
    if base in FORBIDDEN_BASENAMES or FORBIDDEN_PACK_RE.match(base) or base.endswith(".pyc"):
        raise ValueError(f"배포 금지 파일명 감지: {arcname}")


def _scan_text_leaks(arcname: str, raw: bytes) -> None:
    if Path(arcname).suffix.lower() not in TEXT_EXTS and Path(arcname).name.lower() not in {"license", "readme"}:
        return
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise ValueError(f"텍스트 파일 UTF-8 디코드 실패: {arcname} ({exc})") from exc
    for pat in LEAK_PATTERNS:
        if pat.search(text):
            raise ValueError(f"개인 경로/민감 패턴 감지 ({pat.pattern}): {arcname}")


def _merge_translations(
    done_dir: Path,
    input_dir: Path,
    version: str,
    include_partial: bool,
) -> tuple[dict, dict]:
    index_path = input_dir / "index.json"
    if not index_path.is_file():
        raise FileNotFoundError(f"index.json이 없습니다: {index_path}")
    index = json.loads(index_path.read_text(encoding="utf-8"))
    index_batches: list[dict] = index["batches"]
    meta_by_id = {b["batch_id"]: b for b in index_batches}
    total_batches = len(index_batches)
    total_items = int(index["summary"]["total_items"])
    total_cjk = int(index["summary"]["total_cjk"])

    merged: dict[str, str] = {}
    done_batch_ids: list[str] = []
    done_cjk = 0

    if done_dir.is_dir():
        for fp in sorted(done_dir.glob("batch_*.json")):
            if not _is_done_batch_file(fp):
                continue
            bid = fp.stem
            items, errs = load_done_items(fp)
            if errs:
                raise ValueError(f"{fp.name} 파싱 오류: {errs}")
            done_batch_ids.append(bid)
            if bid in meta_by_id:
                done_cjk += int(meta_by_id[bid]["cjk_chars"])
            for rid, val in items.items():
                if not isinstance(val, str) or not val.strip():
                    continue
                if any(s in val for s in SYSTEM_SENTINELS):
                    raise ValueError(f"{fp.name}에 시스템 마커가 포함된 항목이 있습니다: {rid}")
                if rid.startswith(("d_", "c_", "v_")):
                    merged[rid] = val

    is_partial = len(done_batch_ids) < total_batches or len(merged) < total_items
    if is_partial and not include_partial:
        raise RuntimeError(
            f"부분 번역 상태입니다(배치 {len(done_batch_ids)}/{total_batches}, "
            f"항목 {len(merged)}/{total_items}). 부분 패치를 만들려면 --include-partial을 지정하세요."
        )
    if len(merged) == 0:
        raise RuntimeError("완료된 번역 항목이 0건이라 배포본을 생성할 수 없습니다.")

    ordered_items = dict(sorted(merged.items()))
    counts = {
        "d_": sum(1 for k in ordered_items if k.startswith("d_")),
        "c_": sum(1 for k in ordered_items if k.startswith("c_")),
        "v_": sum(1 for k in ordered_items if k.startswith("v_")),
    }
    pct_items = round(len(ordered_items) / max(1, total_items) * 100, 2)
    pct_cjk = round(done_cjk / max(1, total_cjk) * 100, 2)
    built_at = _now_utc()

    progress = {
        "is_partial": is_partial,
        "done_batches": len(done_batch_ids),
        "total_batches": total_batches,
        "done_items": len(ordered_items),
        "total_items": total_items,
        "items_pct": pct_items,
        "done_cjk": done_cjk,
        "total_cjk": total_cjk,
        "cjk_pct": pct_cjk,
    }
    key_map = {
        "source_text_included": False,
        "counts": counts,
        "rules": {
            "d_": "sha1(f'{op}\\x1f{speaker}\\x1f{text}')[:16]",
            "c_": "sha1(f'choice\\x1f{text}')[:16]",
            "v_": "sha1(f'dyn\\x1f{text}')[:16]",
        },
        "header_title_ko": HEADER_TITLE_KO,
    }
    payload = {
        "meta": {
            "schema_version": 1,
            "patch_version": version,
            "built_at_utc": built_at,
            **progress,
        },
        "key_map": key_map,
        "items": ordered_items,
    }
    return payload, progress


def _build_minimal_glossary(glossary_path: Path) -> tuple[dict, int]:
    """화자 ko 치환에 필요한 최소 맵만 추출합니다(번역 메모 note · terms 제외 — 설명은 companion-notes.json 이 따로 맡아요)."""
    full_map = load_speaker_glossary(glossary_path)
    minimal: dict[str, str] = {}
    for zh, ko in sorted(full_map.items()):
        if not zh or not ko.strip():
            continue
        if not CTRL_RE.sub("", zh).strip():
            continue
        if zh == ko:
            continue
        minimal[zh] = ko
    return {"schema_version": 1, "speakers": minimal}, len(full_map)


def _render_launcher_bat(restore: bool) -> str:
    """Windows 더블클릭 실행용 ASCII 이름 런처(CRLF, UTF-8 no BOM)를 생성한다."""
    args = "--restore %*" if restore else "%*"
    help_line = ("echo 기존 backup 폴더를 보관하고 그 옆에 같은 판의 ZIP을 다시 풀어 restore.bat을 실행해 주세요."
                 if restore else "echo ZIP을 한 폴더에 모두 다시 풀어 주세요. 기존 backup 폴더는 보관해 주세요.")
    lines = [
        "@echo off",
        "setlocal",
        'set "ERRORLEVEL="',
        'set "PYTHONUTF8=1"',
        "chcp 65001 >nul",
        'cd /d "%~dp0" || goto :cd_fail',
        'if not exist "scripts\\install.py" goto :no_script',
        'if not exist "%~dp0python\\python.exe" goto :find_python',
        '"%~dp0python\\python.exe" -s -c "import ssl" >nul 2>&1',
        'if "%ERRORLEVEL%"=="0" goto :use_bundled',
        ":find_python",
        'py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1',
        'if "%ERRORLEVEL%"=="0" goto :use_py',
        'python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1',
        'if "%ERRORLEVEL%"=="0" goto :use_python',
        "echo [오류] ZIP에 함께 든 파이썬(python 폴더)을 열지 못했습니다.",
        help_line,
        "echo 그래도 안 되면 https://www.python.org/downloads/ 에서 Python 3.10 이상을 설치해 주세요.",
        'set "RC=1"',
        "goto :done",
        ":cd_fail",
        "echo [오류] 패치 폴더로 이동할 수 없습니다.",
        'set "RC=1"',
        "goto :done",
        ":no_script",
        "echo [오류] scripts\\install.py 파일을 찾을 수 없습니다.",
        help_line,
        'set "RC=1"',
        "goto :done",
        ":use_bundled",
        f'"%~dp0python\\python.exe" -s -X utf8 -B scripts\\install.py {args}',
        'set "RC=%ERRORLEVEL%"',
        "goto :done",
        ":use_py",
        f"py -3 -B scripts\\install.py {args}",
        'set "RC=%ERRORLEVEL%"',
        "goto :done",
        ":use_python",
        f"python -B scripts\\install.py {args}",
        'set "RC=%ERRORLEVEL%"',
        "goto :done",
        ":done",
        "echo.",
        "pause",
        "endlocal & exit /b %RC%",
    ]
    return "\r\n".join(lines) + "\r\n"


def _render_play_bat() -> str:
    """자동 업데이트 확인 후 Steam 정품 게임을 실행하는 선택용 런처(CRLF, UTF-8 no BOM)를 생성한다."""
    lines = [
        "@echo off",
        "setlocal",
        'set "ERRORLEVEL="',
        'set "PYTHONUTF8=1"',
        "chcp 65001 >nul",
        'cd /d "%~dp0" || goto :cd_fail',
        'if not exist "scripts\\install.py" goto :no_script',
        'if not exist "%~dp0python\\python.exe" goto :find_python',
        '"%~dp0python\\python.exe" -s -c "import ssl" >nul 2>&1',
        'if "%ERRORLEVEL%"=="0" goto :use_bundled',
        ":find_python",
        'py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1',
        'if "%ERRORLEVEL%"=="0" goto :use_py',
        'python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1',
        'if "%ERRORLEVEL%"=="0" goto :use_python',
        "echo [안내] 함께 든 파이썬(python 폴더)을 열지 못해 업데이트 확인을 건너뜁니다. ZIP을 다시 풀면 풀려요.",
        'choice /c YN /n /m "그래도 Steam으로 게임을 실행할까요? [Y/N]: "',
        'if "%ERRORLEVEL%"=="1" goto :launch',
        "goto :end_fail",
        ":cd_fail",
        "echo [오류] 패치 폴더로 이동할 수 없습니다.",
        "pause",
        "endlocal & exit /b 1",
        ":no_script",
        "echo [안내] scripts\\install.py 파일을 찾을 수 없어 업데이트 확인을 건너뜁니다.",
        "echo ZIP 압축을 한 폴더에 모두 푼 뒤 실행해 주세요.",
        'choice /c YN /n /m "그래도 Steam으로 게임을 실행할까요? [Y/N]: "',
        'if "%ERRORLEVEL%"=="1" goto :launch',
        "goto :end_fail",
        ":use_bundled",
        'set PY_CMD="%~dp0python\\python.exe" -s -X utf8',
        "goto :check_update",
        ":use_py",
        'set "PY_CMD=py -3"',
        "goto :check_update",
        ":use_python",
        'set "PY_CMD=python"',
        "goto :check_update",
        ":check_update",
        '%PY_CMD% -B "%~dp0scripts\\install.py" --yes --update-only %*',
        'set "RC=%ERRORLEVEL%"',
        'if "%RC%"=="0" goto :launch',
        'if "%RC%"=="-1073741510" goto :end_cancel',
        'if "%RC%"=="3221225786" goto :end_cancel',
        'if "%RC%"=="130" goto :end_cancel',
        "echo [오류] 업데이트 확인 또는 적용 중 오류가 발생했습니다 (코드 %RC%).",
        "echo 게임을 켜지 않고 멈춥니다. 게임을 닫고 install.bat으로 다시 확인해 주세요.",
        "echo 설치가 중단됐다면 모드 설정의 고치기에서 복구한 뒤 다시 실행해 주세요.",
        "pause",
        "goto :end_fail_rc",
        ":launch",
        "echo Steam으로 게임을 실행합니다...",
        f'start "" "steam://rungameid/{GAME_APP_ID}"',
        'set "LRC=%ERRORLEVEL%"',
        'if not "%LRC%"=="0" goto :launch_fail',
        "timeout /t 1 /nobreak >nul 2>&1",
        "endlocal & exit /b 0",
        ":launch_fail",
        "echo [오류] Steam 실행에 실패했습니다 (코드 %LRC%).",
        "pause",
        "endlocal & exit /b %LRC%",
        ":end_cancel",
        "echo [안내] 사용자가 취소하여 실행을 중단했습니다.",
        "endlocal & exit /b %RC%",
        ":end_fail_rc",
        "endlocal & exit /b %RC%",
        ":end_fail",
        "endlocal & exit /b 1",
    ]
    return "\r\n".join(lines) + "\r\n"


def _system_label_count(patches) -> int:
    # 상점은 단위 두 곳과 보유 한 곳을 묶어 고쳐요. 대화 줄바꿈은 번역 문구로 세지 않아요.
    return sum(0 if p.entry_id == "e_074" else
               3 if p.entry_id == "e_069" and p.ko_preview == "위안" else 1 for p in patches)


def _render_readme(meta: dict, *, system_labels: int = 0) -> str:
    prog = meta["progress"]
    status = "부분 번역판 (일부 미번역 구간은 중국어 원문 유지)" if prog["is_partial"] else "전체 번역판"
    eng_included = bool(meta.get("engine_ui_included"))
    eng_cnt = int(meta.get("engine_ui_patches") or 0)
    eng_summary = f" / 엔진 변경 {eng_cnt}건" if (eng_included and eng_cnt > 0) else ""
    shader_included = bool(meta.get("bitmap_shader_included"))
    shader_summary = " / $26 밝은 글자 외곽선 셰이더 포함" if shader_included else ""
    shader_note = (
        "- 밝은 배경에서도 대사가 잘 보이도록 Asset/shader/bitmap.cmgl에 $26 고휘도(흰색·기본 회색·밝은 노랑/금색)\n"
        "  8방향 1px 검정 외곽선 패치가 함께 적용됩니다($18 저장 화면 및 빨강·파랑·검정 글자는 원본 유지).\n"
        "  (원본 셰이더 파일 미포함, 자동 백업/restore.bat 원복 포함 / 제외하려면 --no-shader 옵션 사용)\n"
        if shader_included
        else ""
    )
    if eng_included and eng_cnt > 0:
        shown = f" {system_labels}곳을" if system_labels else "를"
        engine_note = (
            f"- 이어보기·확인·취소·저장 완료 등 시스템 문구{shown} 한국어로 표시합니다.\n"
            f"  (engine.cg 가 다른 도구로 바뀌어 있으면 안전하게 중단되며, --force-version 시 "
            f"엔진 UI 패치만 건너뛰고 설치할 수 있습니다.)\n"
            f"  ※ 팝업 본문 한글 표시를 위해 로컬에 기본 설치된 Asset/font/malgun.ttf를 복제해 "
            f"Asset/font/msyh.ttc에 적용합니다(맑은 고딕 파일은 배포 ZIP에 없어요, 백업/원복 포함).\n"
        )
    else:
        engine_note = (
            f"- 실행 시 나타날 수 있는 흰색 시스템 팝업은 청광 엔진 공용 난독화 스크립트 안의 기본 창이라 "
            f"패치 대상에서 제외되어 있으며, 버튼 의미는 아래와 같습니다.\n"
            f"  · 상단 안내 문구 = \"마지막으로 본 곳에서 이어서 보시겠습니까?\"\n"
            f"  · 왼쪽 회색 버튼 = 처음부터 시작 / 오른쪽 주황 버튼 = 이어서 보기\n"
        )
    img_cnt = int(meta.get("included_images") or 0)
    img_entries = int(meta.get("included_image_entries") or 0)
    img_manifest_note = f" (매니페스트 {img_entries}건)" if img_entries > 0 else ""
    if img_cnt > 0:
        img_license_note = (
            f"- 이미지 한글화 {img_cnt}장{img_manifest_note}은 무료 재배포 가능 폰트(SIL OFL 1.1)\n"
            f"  (Fusion Pixel / Hahmlet / East Sea Dokdo / Song Myung / Noto Sans KR)로 제작·식자되었습니다.\n"
        )
    else:
        img_license_note = "- 본 배포본에는 UI 이미지 교체가 포함되어 있지 않습니다.\n"
    partial_note = (
        "- 본 배포본은 부분 번역판이므로 일부 미번역 구간이 원문으로 표시될 수 있습니다.\n"
        if prog["is_partial"]
        else ""
    )
    github_repo = str(meta.get("github_repo") or "").strip()
    if github_repo:
        update_section = (
            f"3-1. 업데이트 방법\n"
            f"  - install.bat을 다시 더블클릭하면 최신 버전을\n"
            f"    자동으로 확인·다운로드하고 SHA-256 무결성을 검증한 뒤 업데이트합니다.\n"
            f"  - 인터넷에 연결되지 않은 환경에서는 자동으로 건너뛰고 현재 버전으로 진행합니다.\n"
            f"  - 업데이트 확인을 건너뛰려면 명령 프롬프트에서 install.bat --no-update 를 실행합니다.\n"
            f"  - 기존 backup/ 폴더의 원본 파일은 업데이트 후에도 그대로 유지됩니다.\n"
            f"  - 선택: play.bat을 더블클릭하면 최신 버전만 확인(이미 최신이면 스킵)한 뒤 바로 Steam으로 게임을 실행합니다.\n\n"
        )
    else:
        update_section = ""
    return (
        f"============================================================\n"
        f"  《두칠(頭七)》 비공식 한국어 팬 패치 v{meta['patch_version']}\n"
        f"============================================================\n\n"
        f"1. 패치 정보\n"
        f"- 대상 게임: Steam 《頭七》 (AppID: {meta['steam_appid']})\n"
        f"- 기준 빌드: buildid {meta['steam_buildid']}\n"
        f"- 상태: {status}\n"
        f"- 번역 진행률: 배치 {prog['done_batches']}/{prog['total_batches']}, "
        f"고유 줄 {prog['done_items']:,}/{prog['total_items']:,} ({prog['items_pct']:.2f}%), "
        f"한자 {prog['done_cjk']:,}/{prog['total_cjk']:,} ({prog['cjk_pct']:.2f}%)\n"
        f"- 포함 폰트: {len(meta['included_fonts'])}개 / 포함 이미지: {img_cnt}장{img_manifest_note}{eng_summary}{shader_summary}\n"
        f"- 빌드 시각(UTC): {meta['built_at_utc']}\n\n"
        f"2. 사전 준비\n"
        f"- Windows 10 이상(64비트). 파이썬은 이 ZIP의 python 폴더에 함께 들어 있어서 따로 깔지 않아도 됩니다.\n"
        f"- 패치 적용 전 게임(Touqi.exe)을 완전히 종료합니다.\n\n"
        f"3. 설치 방법\n"
        f"  (1) 이 ZIP 파일의 압축을 원하는 폴더에 풉니다.\n"
        f"  (2) 압축을 푼 폴더의 install.bat 파일을 더블클릭합니다.\n"
        f"      (옵션을 붙이려면 이 폴더의 주소창에 cmd 를 치고 Enter를 누른 뒤, 열린 명령 프롬프트에서 install.bat 뒤에 적습니다.)\n"
        f"  ※ 스팀 폴더를 자동으로 찾지 못하면 명령 프롬프트에서 --game-dir로 지정합니다.\n"
        f"      install.bat --game-dir \"C:\\Program Files (x86)\\Steam\\steamapps\\common\\頭七\"\n"
        f"  ※ 최초 실행 시 패치 폴더 안의 backup/ 폴더에 원본 파일이 자동 백업됩니다.\n"
        f"  ※ 먼저 검사만 하려면 명령 프롬프트에서 --dry-run 옵션을 붙입니다.\n"
        f"  ※ 인물 이름 표기는 설치 시 1. 한국 한자 독음 (기본) / 2. 중국어 발음 중 선택할 수 있습니다.\n"
        f"     (명령 프롬프트에서 지정: --name-mode hanja 또는 --name-mode pinyin / --yes·play.bat 자동 업데이트 시 기존 선택 유지, 미설치·구버전 업그레이드는 기본 한자 독음)\n"
        + (
            f"     ※ 이미지 속 이름도 고른 표기를 따릅니다(한자 독음판 이미지 {meta['included_images_hanja']}장).\n\n"
            if meta.get("included_images_hanja")
            else "\n"
        )
        + f"{update_section}"
        f"3-2. 모드 쓰기 (선택)\n"
        f"  - 한국어 패치를 설치한 뒤에 쓸 수 있습니다. 안 쓰면 아무것도 달라지지 않습니다.\n"
        f"  (1) 모드-설정.bat 더블클릭 (처음 한 번은 화면 맨 위의 「지금 받기」를 눌러 필요한 부품을 받습니다)\n"
        f"  (2) 원하는 옵션을 고르고 「적용」 (테마 · 공포 완화 · 편의 기능 · 폰트)\n"
        f"  (3) 원복.bat: 모드만 빼거나 원작까지 되돌리기 / 컴패니언-열기.bat: 포럼 · 분기 · 도감 보기\n"
        f"  - 게임 창: 두칠을 창 모드로 켠 다음 모드-설정.bat → 설치 → 게임 창 크기에서 조절합니다.\n"
        f"    원래 비율 유지(16:9) 또는 자유 크기를 고릅니다. 지금 열린 게임 창에만 적용됩니다.\n"
        f"    숫자 칸에서 −·+ 단추나 위아래 방향키로 1픽셀씩 바꿉니다. Windows 배율에 따라 실제 크기는 달라질 수 있습니다.\n"
        f"  - 설정 창·컴패니언: 오른쪽 위 붓에서 전용 창을 열면 두 창의 크기를 따로 기억합니다.\n"
        f"  - 게임 안 [모드 설정] → 글자의 「배치」에서 대사 간격·정렬·여백을, 「먹선」에서 외곽선과 그림자를 조절합니다.\n"
        f"    도트 글꼴은 기존 외곽선 세 단계만 지원합니다. 외곽선 세부 조절은 밝은 글자와 보통 굵기의 파일 글꼴에서 지원합니다.\n"
        f"  - 게임 안 설정은 「게임 보기」에서 확인하고 「변경 취소」로 되돌리거나 「적용」으로 저장합니다.\n"
        f"    무서운 소리는 저장할 때, 또렷한 글자는 화면을 다시 열 때, 시간과 퍼즐은 새 이벤트부터 바뀝니다.\n"
        f"  - 같은 PC에서 모드 → 게임에 바로 적용을 열고, 게임 안의 PC 연결 → 연결 요청을 누릅니다.\n"
        f"    양쪽 창에 표시된 여섯 글자가 모두 같을 때만 PC에서 「이 창 허용」을 누릅니다.\n"
        f"    게임에서 「연결 확인」 → 「설정으로」 → 「닫기」를 차례로 누릅니다.\n"
        f"    PC에서 조절하고 게임에 저장을 누릅니다. 연결이 안 되는 환경에서는 게임 안에서 직접 조절해 주십시오.\n"
        f"    연결을 끊으면 저장하지 않은 변경만 취소됩니다. 새 스킨·글꼴 파일 설치와 이름 표기 변경은 게임을 끈 뒤 해 주십시오.\n"
        f"  - 예전 모드팩(touqi-mods)을 쓰던 분: 그 폴더를 이 폴더 옆에 둔 채 실행하면 백업과 설정을 이어받습니다.\n\n"
        f"3-3. 폰으로 하기 (선택)\n"
        f"  - 폰으로-하기.bat 더블클릭: 무료 앱 Steam Link로 폰에서 하는 방법을 그림으로 보여 줍니다 (인터넷 없이도 열립니다)\n\n"
        f"4. 원본 복구(원복) 방법\n"
        f"  압축을 푼 폴더의 restore.bat 파일을 더블클릭합니다.\n"
        f"  (명령 프롬프트에서 실행: restore.bat)\n"
        f"  (또는 Steam 라이브러리 -> 게임 우클릭 -> 속성 -> 설치된 파일 -> 게임 파일 무결성 검사)\n\n"
        f"5. DLC 지원 안내\n"
        f"- 頭七-樱桃小姐 DLC(3장 하)는 별도 다운로드 파일 없이 본편 buildid {meta['steam_buildid']} 데이터에 "
        f"함께 포함된 권한 해제형 DLC(스팀 속성 -> DLC 탭 크기 공란)이므로, "
        f"단일 패치 ZIP으로 현재 빌드 기준 DLC 구간까지 함께 적용됩니다.\n"
        f"- 본 패치는 스팀 DLC 구매·잠금·인증 확인을 일절 변경하지 않으며, DLC를 정식 구매한 계정에서만 해금됩니다.\n"
        f"- 3장(하)은 연재 중이므로 추후 스팀 업데이트로 새 에피소드가 추가되면 패치 업데이트가 필요합니다.\n\n"
        f"6. 폰트·이미지 라이선스 및 저작권 안내\n"
        f"- 본 패치는 비공식 팬 패치이며, 원작 게임의 권리는 원저작자 및 유통사에 있습니다.\n"
        f"- 본 패치의 배포 스크립트·번역 데이터·문서는 깡통 커뮤니티 안에서만 쓸 수 있고(LICENSE.txt), 모드팩도 같으며(mods/LICENSE), 원작 게임의 리소스·스토리·상표·저작권은 제외됩니다.\n"
        f"- 본 패치는 있는 그대로 제공되며 보증이 없고, 사용 중 생긴 문제는 만든 사람이 책임지지 않습니다.\n"
        f"- 이 배포본에는 원작 게임의 원본 리소스 파일이나 전체 대사 원문이 포함되어 있지 않습니다.\n"
        f"- 포함된 한국어 비트맵 폰트는 SIL Open Font License 1.1(OFL 1.1) 기반 오픈소스 폰트"
        f"(Fusion Pixel / Ark Pixel / Cubic 11 / Galmuri / BoutiqueBitmap9x9, 없는 기호는 Noto)를 바탕으로 생성되었습니다.\n"
        f"{img_license_note}"
        f"  각 폰트의 전문 라이선스는 licenses/ 폴더에 있습니다.\n\n"
        f"7. 주의사항 및 원작 보존·미확인 항목\n"
        f"- 게임이 업데이트되어 원본이 달라지면 아무것도 바꾸지 않고 멈추고, 새 패치가 준비 중인지와 할 일을 알려 줍니다.\n"
        f"  새 패치가 나오면 Steam 무결성 검사 후 install.bat을 다시 누르면 되고, 예전 백업은 backup-빌드번호 폴더로 자동으로 옮겨 둡니다.\n"
        f"- 원본으로 되돌린 뒤 play.bat을 누르면 원작 그대로 켤지, 한국어 패치를 다시 깔지 물어봅니다.\n"
        f"- 설치·복구·모드 적용은 한 번에 하나만 돌아갑니다. 도중에 꺼졌으면 install.bat(또는 play.bat)을 다시 누릅니다.\n"
        f"{partial_note}"
        f"- 원작 그대로 유지되는 항목:\n"
        f"  · 판독 불가한 반전 벽면 낙서 1장(handwritten_wall), 초소형 탐색 소품 2장, 비표준 파일 헤더 원본 PNG 2장\n"
        f"  · 타이틀 원작 로고(頭七) 및 일부 배경 장식\n"
        f"- 두칠 테마와 도트 글꼴을 함께 쓰면 긴 이름에 맞춰 이름판이 늘어납니다. 긴 선택지도 칸 안에 맞췄습니다.\n"
        f"  게임 안 모드 메뉴가 설치되어 있으면 상점의 구매·수령 결과와 자료 읽기, 이름 변경, 저장 오류 안내도 한국어로 표시됩니다.\n"
        f"  모의 화면에서 이름판과 선택지를 확인하고 결제 없이 결과창만 검증했습니다. 실제 게임 화면은 확인하지 못했습니다.\n"
        f"- 이전 판에서 게임 화면으로 확인한 곳\n"
        f"  · 하얀 이어보기 팝업(본문·버튼), 표지·메뉴·대사기록(EastSeaDokdo 붓글씨)\n"
        f"  · 저장과 불러오기, 설정, 상점(보유 0위안·호감팩 1위안), 상품 상세 창의 가격과 두 줄 설명\n"
        f"  · 시작 선택지, 포럼 홈·회원가입, 이름·별명 입력 창, 사원증(동적 텍스트·한글 도장)\n"
        f"  · 쪽지(뒤로·답장) 및 2~4줄 채팅 말풍선·스크롤, 2줄 픽셀 대사창($26), engine.log 오류 0건\n"
        f"- 실게임 화면 미확인 항목:\n"
        f"  · 모든 창 크기에서의 그림과 클릭 위치, 모든 장면에서의 글자 설정\n"
        f"  · 하단 테두리 대사창(TalkWin) 3줄 이상 세로 여백·장문 자동 줄바꿈\n"
        f"  · 포럼 개별 게시글 내부, 괴담·특전 등 하위 메뉴 일부\n"
        f"  · Dress.bin·Welfare.bin 보조 템플릿\n"
        f"  · 후반부 및 DLC 구간 전수 실제 화면 확인\n"
        f"{engine_note}"
        f"{shader_note}"
        f"- 패치 적용 후 문제가 발생하면 언제든 restore.bat 또는 스팀 무결성 검사로 원복할 수 있습니다.\n"
        f"- 이상한 곳은 깡통 글(https://kkangtong.xyz/posts/179876) 댓글로 알려 주십시오.\n"
    )


def _launcher_bytes(name: str, raw: bytes) -> bytes:
    # 저장소를 LF로 받아도 cmd.exe가 한글과 goto 뒤의 줄을 잘못 읽지 않게 해요.
    if name.lower().endswith((".bat", ".cmd")):
        return raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n").replace(b"\n", b"\r\n")
    return raw


def _audit_zip(zip_path: Path, expect_fonts: bool, *, expected_meta: dict | None = None) -> dict:
    with zipfile.ZipFile(zip_path, "r") as zf:
        bad_member = zf.testzip()
        if bad_member is not None:
            raise ValueError(f"ZIP CRC 손상 감지: {bad_member}")
        names = zf.namelist()
        if len(names) != len(set(names)):
            raise ValueError("ZIP 내 중복 파일 경로가 있습니다.")
        for name in names:
            _validate_arcname(name)
            raw = zf.read(name)
            _scan_text_leaks(name, raw)
            if _launcher_bytes(name, raw) != raw:
                raise ValueError(f"실행 파일 줄바꿈이 윈도우 형식과 달라요. {name}")
        name_set = set(names)
        required = {
            "patch-data/meta.json",
            "patch-data/translations.json",
            "patch-data/glossary.json",
            f"patch-data/{NOTES_NAME}",
            *(f"scripts/{fn}" for fn in BUNDLE_SCRIPTS),
            "scripts/patch_bitmap_shader.py",
            *(f"{fn}.bat" for fn in ("모드-설정", "원복", "컴패니언-열기", "폰으로-하기")),
            "mods/assets/phone/guide.html",
            "install.bat",
            "restore.bat",
            "play.bat",
            "python/python.exe",
            "python/python312._pth",
            "python/touqi-python.txt",
            "python/LICENSE.txt",
            "README.txt",
            "LICENSE.txt",
            "patch-data/translations-hanja-delta.json",
            "patch-data/glossary-hanja.json",
            "patch-data/story-names.json",
            "patch-data/portrait-edges.json",
            "patch-data/images/manifest.json",
            "patch-data/images-hanja/manifest.json",
            "patch-data/engine-ui.json",
            *(f"patch-data/fonts/{fn}" for fn in BITMAP_FONT_FILES),
            *(f"mods/{fn}" for fn in MODS_REQUIRED),
        }
        missing = sorted(required - name_set)
        if missing:
            raise ValueError(f"ZIP 필수 파일 누락: {missing}")
        if expect_fonts and not any(n.startswith("licenses/") for n in names):
            raise ValueError("폰트가 포함되었지만 licenses/ 파일이 누락되었습니다.")
        if ("patch-data/engine-ui.json" in name_set) != ("scripts/patch_engine_cg.py" in name_set):
            raise ValueError("ZIP 내 engine-ui.json과 patch_engine_cg.py는 반드시 함께 포함되어야 합니다.")
        meta_obj = json.loads(zf.read("patch-data/meta.json").decode("utf-8"))
        if not isinstance(meta_obj, dict):
            raise ValueError("ZIP 안의 판 정보가 올바르지 않아요.")
        if expected_meta is not None and json.dumps(meta_obj, sort_keys=True, allow_nan=False) != json.dumps(
            expected_meta, sort_keys=True, allow_nan=False
        ):
            raise ValueError("ZIP 안의 판 정보가 이번에 확인한 입력과 달라요. 묶음과 자동 갱신 공지를 바꾸지 않아요.")
        _check_base(meta_obj.get("steam_appid"), meta_obj.get("steam_buildid"), meta_obj.get("expected_originals"))
        # 하나라도 빠지면 설치는 되지만 그림이 중국어로 남거나 자동 업데이트가 끊겨요
        for key in ("github_repo", "included_images", "included_images_hanja", "hanja_delta_items", "included_mod_files"):
            if not meta_obj.get(key):
                raise ValueError(f"배포본에 빠진 것이 있어요: meta.json {key}")
        # 저장소 주소와 계정 이름은 자동 업데이트가 읽는 meta.json 한 곳에만 둬요. 사람이 읽는 글에는 넣지 않아요
        owner = str(meta_obj["github_repo"]).split("/")[0].encode("utf-8").lower()
        told = [n for n in names if n != "patch-data/meta.json" and not n.startswith("python/") and owner in zf.read(n).lower()]
        if told:
            raise ValueError(f"계정 이름이 든 파일이 있어요: {told[:5]}")
        for folder in ("images", "images-hanja"):
            listed = json.loads(zf.read(f"patch-data/{folder}/manifest.json").decode("utf-8"))
            lost = sorted({v for v in listed.values() if f"patch-data/{folder}/{v}" not in name_set})
            if lost:
                raise ValueError(f"{folder} 목록에는 있는데 ZIP 에 없는 그림: {lost[:5]}")
        if bool(meta_obj.get("bitmap_shader_included")) != ("scripts/patch_bitmap_shader.py" in name_set):
            raise ValueError("ZIP 내 meta.json bitmap_shader_included와 scripts/patch_bitmap_shader.py가 일치하지 않습니다.")
        edges_obj = json.loads(zf.read("patch-data/portrait-edges.json").decode("utf-8"))
        if not isinstance(edges_obj.get("edges"), dict) or not edges_obj["edges"]:
            raise ValueError("ZIP 내 patch-data/portrait-edges.json 의 edges 가 비어 있습니다.")
        mod_names = {n[5:] for n in name_set if n.startswith("mods/")}
        _check_shape_bundle(mod_names, lambda rel: zf.read(f"mods/{rel}"))
    return {"entries": len(names), "zip_bytes": zip_path.stat().st_size}


def build_release(
    work_dir: Path,
    out_zip: Path,
    version: str,
    font_dir: Path,
    image_dir: Path,
    include_partial: bool,
    *,
    github_repo: str,
    release_notes: str = "",
    out_latest: Path | None = None,
) -> dict:
    github_repo = _validate_github_repo(github_repo)
    if not github_repo:
        raise ValueError("release.json 의 github_repo 가 비어 있어요. 없으면 자동 업데이트가 끊겨요.")
    if out_zip.name != zip_name(version):
        raise ValueError(f"자동 업데이트를 위해 ZIP 파일 이름을 {zip_name(version)}로 맞춰 주세요.")
    _check_ready(work_dir, version)
    bk_manifest_path = work_dir / "backups" / "manifest.json"
    if not bk_manifest_path.is_file():
        raise FileNotFoundError(f"백업 manifest.json이 없습니다: {bk_manifest_path}")
    bk_manifest = json.loads(bk_manifest_path.read_text(encoding="utf-8"))
    by_name = {e["name"]: e for e in bk_manifest["files"]}
    if len(by_name) != len(bk_manifest["files"]):
        raise ValueError("원본 목록에 같은 이름이 두 번 있어요.")
    _check_base(bk_manifest.get("steam_appid"), bk_manifest.get("buildid"), by_name)
    if "msyh.ttc" in by_name and by_name["msyh.ttc"].get("sha256") != EXPECTED_MSYH_SHA256:
        raise ValueError("중국어 글꼴 원본이 기준판과 달라요.")
    expected_originals = {
        fn: {"size": by_name[fn]["size"], "sha256": by_name[fn]["sha256"]}
        for fn in RELEASE_PACKS
    }

    tr_dir = work_dir / "translations"
    tr_payload, progress = _merge_translations(
        done_dir=tr_dir / "done",
        input_dir=tr_dir / "input",
        version=version,
        include_partial=include_partial,
    )
    glossary_payload, total_spk = _build_minimal_glossary(tr_dir / "glossary.json")

    entries: list[tuple[str, bytes]] = []

    def add_bytes(arcname: str, raw: bytes) -> None:
        _validate_arcname(arcname)
        _scan_text_leaks(arcname, raw)
        entries.append((arcname, _launcher_bytes(arcname, raw)))

    def add_json(arcname: str, obj: object, compact: bool = False) -> None:
        if compact:
            txt = json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n"
        else:
            txt = json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
        add_bytes(arcname, txt.encode("utf-8"))

    # 1) 번역 · 최소 용어집 · 선택 한자 독음 델타
    add_json("patch-data/translations.json", tr_payload, compact=True)
    add_json("patch-data/glossary.json", glossary_payload, compact=False)
    notes_raw = render_notes(work_dir)   # 작업용 말이 섞였으면 여기서 멈춰요
    if (tr_dir / NOTES_NAME).read_bytes().replace(b"\r\n", b"\n") != notes_raw:
        raise RuntimeError(f"{NOTES_NAME} 이 낡았어요 — python tools/build_companion_notes.py 를 먼저 돌려 주세요.")
    add_bytes(f"patch-data/{NOTES_NAME}", notes_raw)
    hanja_delta_path = tr_dir / "translations-hanja-delta.json"
    hanja_glossary_path = tr_dir / "glossary-hanja.json"
    hanja_delta_included = False
    hanja_delta_items = 0
    hanja_glossary_speakers = 0
    if hanja_delta_path.is_file() and hanja_glossary_path.is_file():
        hd_raw = hanja_delta_path.read_bytes()
        hg_raw = hanja_glossary_path.read_bytes()
        hd_obj = json.loads(hd_raw.decode("utf-8"))
        hg_obj = json.loads(hg_raw.decode("utf-8"))
        hanja_delta_items = len(hd_obj.get("items") or {})
        hanja_glossary_speakers = len(hg_obj.get("speakers") or {})
        add_bytes("patch-data/translations-hanja-delta.json", hd_raw)
        add_bytes("patch-data/glossary-hanja.json", hg_raw)
        hanja_delta_included = True
    for name in ("story-names.json", "portrait-edges.json"):  # 저장 칸의 장소 이름 · 인물 그림 자리
        add_bytes(f"patch-data/{name}", (tr_dir / name).read_bytes())

    # 2) 폰트 + 라이선스
    included_fonts: list[str] = []
    included_licenses: list[str] = []
    if font_dir is not None:
        if not font_dir.is_dir():
            raise FileNotFoundError(f"폰트 폴더가 없습니다: {font_dir}")
        import pixel_fill  # 원작 글꼴에서 옮겨 온 글자가 남은 글꼴은 배포하지 않아요

        stale = pixel_fill.check(font_dir, work_dir / "backups" / "original")
        if stale:
            raise RuntimeError("\n".join(stale))
        for fn in BITMAP_FONT_FILES:
            fp = font_dir / fn
            if fp.is_file():
                add_bytes(f"patch-data/fonts/{fn}", fp.read_bytes())
                included_fonts.append(fn)
        if not included_fonts:
            raise RuntimeError(f"폰트 폴더에 포함할 비트맵 폰트 파일이 없습니다: {font_dir}")

        src_ofl = work_dir / "fonts" / "source" / "OFL.txt"
        if src_ofl.is_file():
            add_bytes("licenses/fusion-pixel/OFL.txt", src_ofl.read_bytes())
            included_licenses.append("licenses/fusion-pixel/OFL.txt")
        lic_root = work_dir / "fonts" / "licenses"
        if lic_root.is_dir():
            for fp in sorted(lic_root.rglob("*")):
                if fp.is_file():
                    rel = fp.relative_to(lic_root).as_posix()
                    arc = f"licenses/{rel}"
                    add_bytes(arc, fp.read_bytes())
                    included_licenses.append(arc)
        if not included_licenses:
            raise RuntimeError("SIL OFL 1.1 라이선스 파일이 없어 폰트를 배포할 수 없습니다.")

    # 3) 선택 이미지
    included_images = 0
    included_image_entries = 0
    if image_dir is not None:
        if not image_dir.is_dir():
            raise FileNotFoundError(f"이미지 폴더가 없습니다: {image_dir}")
        for fp in sorted(image_dir.rglob("*")):
            if not fp.is_file():
                continue
            rel = fp.relative_to(image_dir).as_posix()
            if fp.name == "manifest.json" or fp.suffix.lower() in IMAGE_EXTS:
                raw_img = fp.read_bytes()
                add_bytes(f"patch-data/images/{rel}", raw_img)
                if fp.name == "manifest.json":
                    mf_obj = json.loads(raw_img.decode("utf-8"))
                    if isinstance(mf_obj, (dict, list)):
                        included_image_entries += len(mf_obj)
                elif fp.suffix.lower() in IMAGE_EXTS:
                    included_images += 1

    # 3-0) 선택 한자 독음판 이미지: 이름이 달라지는 장만, 자체 manifest와 함께
    included_images_hanja = 0
    hanja_image_dir = image_dir.parent / "hanja" if image_dir is not None else None
    if hanja_delta_included and hanja_image_dir is not None and hanja_image_dir.is_dir():
        base_map = json.loads((image_dir / "manifest.json").read_text(encoding="utf-8"))
        have = {fp.name: fp for fp in sorted(hanja_image_dir.iterdir()) if fp.suffix.lower() in IMAGE_EXTS}
        sub_map = {k: v for k, v in base_map.items() if v in have}
        unknown = sorted(set(have) - set(sub_map.values()))
        if unknown:
            raise ValueError(f"images/hanja에 manifest에 없는 파일이 있습니다: {unknown[:5]}")
        for name, fp in have.items():
            add_bytes(f"patch-data/images-hanja/{name}", fp.read_bytes())
        if sub_map:
            add_json("patch-data/images-hanja/manifest.json", sub_map)
            included_images_hanja = len(have)

    # 3-1) 선택 엔진 공용 UI Δ=0 델타 패치 (원본 engine.cg·키 미포함)
    tools_dir = work_dir / "tools"
    engine_ui_path = tr_dir / "engine-ui.json"
    engine_tool_path = tools_dir / "patch_engine_cg.py"
    engine_ui_included = False
    engine_ui_patches = 0
    system_labels = 0
    if engine_ui_path.is_file() and engine_tool_path.is_file():
        from patch_engine_cg import load_patch_spec

        engine_spec = load_patch_spec(engine_ui_path)
        engine_ui_patches = len(engine_spec.patches)
        system_labels = _system_label_count(engine_spec.patches)
        add_bytes("patch-data/engine-ui.json", engine_ui_path.read_bytes())
        engine_ui_included = True

    # 3-2) 선택 비트맵 글자 외곽선 셰이더 패처 (원본 bitmap.cmgl 미포함)
    shader_tool_path = tools_dir / "patch_bitmap_shader.py"
    bitmap_shader_included = False
    expected_bitmap_shader_sha256 = ""
    patched_bitmap_shader_sha256 = ""
    if shader_tool_path.is_file():
        import patch_bitmap_shader as pbs

        bm_entry = by_name.get("bitmap.cmgl", {})
        if bm_entry.get("sha256") != pbs.ORIGINAL_SHA256 or bm_entry.get("size") != pbs.ORIGINAL_SIZE:
            raise ValueError("비트맵 셰이더 원본 목록이 빠졌거나 기준과 달라요.")
        bitmap_shader_included = True
        expected_bitmap_shader_sha256 = pbs.ORIGINAL_SHA256
        patched_bitmap_shader_sha256 = pbs.PATCHED_SHA256

    # 4) 메타데이터
    meta = {
        "schema_version": 1,
        "patch_version": version,
        "steam_appid": int(bk_manifest["steam_appid"]),
        "steam_buildid": str(bk_manifest["buildid"]),
        "expected_originals": expected_originals,
        "progress": progress,
        "glossary_speaker_overrides": len(glossary_payload["speakers"]),
        "glossary_total_speakers": total_spk,
        "included_fonts": included_fonts,
        "included_licenses": included_licenses,
        "included_images": included_images,
        "included_image_entries": included_image_entries,
        "included_images_hanja": included_images_hanja,
        "engine_ui_included": engine_ui_included,
        "engine_ui_patches": engine_ui_patches,
        "bitmap_shader_included": bitmap_shader_included,
        "expected_bitmap_shader_sha256": expected_bitmap_shader_sha256,
        "patched_bitmap_shader_sha256": patched_bitmap_shader_sha256,
        "hanja_delta_included": hanja_delta_included,
        "hanja_delta_items": hanja_delta_items,
        "hanja_glossary_speakers": hanja_glossary_speakers,
        "default_name_mode": "hanja" if hanja_delta_included else "pinyin",
        "expected_msyh_sha256": EXPECTED_MSYH_SHA256,
        "github_repo": github_repo,
        "included_mod_files": len(_mod_files(work_dir)),
        "built_at_utc": _now_utc(),
    }
    add_json("patch-data/meta.json", meta, compact=False)

    # 5) 독립 실행 스크립트 + install.py
    for sname in BUNDLE_SCRIPTS:
        sp = tools_dir / sname
        if not sp.is_file():
            raise FileNotFoundError(f"필수 스크립트 누락: tools/{sname}")
        add_bytes(f"scripts/{sname}", sp.read_bytes())
    if engine_ui_included:
        add_bytes("scripts/patch_engine_cg.py", engine_tool_path.read_bytes())
    if bitmap_shader_included:
        add_bytes("scripts/patch_bitmap_shader.py", shader_tool_path.read_bytes())
    mod_files = _mod_files(work_dir)
    for name, fp in mod_files.items():
        add_bytes(f"mods/{name}", fp.read_bytes())
    for name, raw in mods_link.launchers(work_dir / "mods", "mods\\").items():
        add_bytes(name, raw)
    for name, raw in _python_files(work_dir).items():
        add_bytes(name, raw)
    add_bytes("LICENSE.txt", (work_dir / "LICENSE").read_bytes())
    add_bytes("install.bat", _render_launcher_bat(restore=False).encode("utf-8"))
    add_bytes("restore.bat", _render_launcher_bat(restore=True).encode("utf-8"))
    add_bytes("play.bat", _render_play_bat().encode("utf-8"))

    # 6) README.txt
    add_bytes("README.txt", _render_readme(meta, system_labels=system_labels).encode("utf-8"))

    # 7) ZIP 기록 (전부 '/' 구분자, ZIP_DEFLATED)
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    part = out_zip.with_name(f".{out_zip.name}.{os.getpid()}.{time.time_ns()}.part")  # 동시에 만든 다른 묶음과 섞이지 않아요.
    with zipfile.ZipFile(part, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for arcname, raw in entries:
            zf.writestr(arcname, raw)

    # 8) 출고 전 ZIP 재열기 안전 검사
    zip_sha256 = _sha256_file_stream(part)
    audit = _audit_zip(part, expect_fonts=bool(included_fonts), expected_meta=meta)
    if _sha256_file_stream(part) != zip_sha256:
        raise ValueError("검사 도중 ZIP이 바뀌어 이전 묶음을 보존했어요.")
    os.replace(part, out_zip)
    if _sha256_file_stream(out_zip) != zip_sha256:
        raise ValueError("ZIP이 바뀌어 자동 갱신 안내를 만들지 않았어요.")
    zip_size = out_zip.stat().st_size
    result: dict = {"out_zip": out_zip.name, "zip_sha256": zip_sha256, "audit": audit, "meta": meta}

    # 9) 선택 latest.json 생성 (ZIP 바깥)
    if github_repo:
        latest_path = out_latest or (out_zip.parent / "latest.json")
        latest_obj = {
            "schema_version": 1,
            "version": version,
            "steam_buildid": meta["steam_buildid"],
            "asset_name": out_zip.name,
            "download_url": f"https://github.com/{github_repo}/releases/download/v{version}/{out_zip.name}",
            "sha256": zip_sha256,
            "size_bytes": zip_size,
            "released_at_utc": meta["built_at_utc"],
            "notes_ko": release_notes,
        }
        news = mods_link.clean_news(load_release(work_dir).get("game_update"))
        if news:
            latest_obj["game_update"] = news
        latest_raw = (json.dumps(latest_obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        _scan_text_leaks("latest.json", latest_raw)
        latest_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_latest = latest_path.parent / f".{latest_path.name}.tmp.{os.getpid()}.{time.time_ns()}"
        try:
            tmp_latest.write_bytes(latest_raw)
            if _sha256_file_stream(out_zip) != zip_sha256:
                raise ValueError("안내를 준비하는 동안 ZIP이 바뀌었어요. 다시 확인해 주세요.")
            os.replace(tmp_latest, latest_path)
        except BaseException:
            tmp_latest.unlink(missing_ok=True)
            raise
        result["latest_json"] = latest_path.name
    return result


def main() -> int:
    work = default_work_dir()
    parser = argparse.ArgumentParser(description="《두칠(頭七)》 공유용 패치 배포 ZIP 빌더")
    parser.add_argument("--work-dir", type=Path, default=work, help="작업 루트 폴더 (기본: touqi/)")
    parser.add_argument("--out-zip", type=Path, default=None, help="출력 ZIP 경로 (기본: build/release/ 아래 판 이름)")
    parser.add_argument(
        "--font-dir",
        type=Path,
        default=None,
        help="포함할 비트맵 폰트 폴더 (기본: fonts/built-size24)",
    )
    parser.add_argument("--image-dir", type=Path, default=None, help="이미지 폴더 (기본: images/all)")
    parser.add_argument("--include-partial", action="store_true", help="부분 번역판 빌드 허용")
    parser.add_argument("--out-latest", type=Path, default=None, help="latest.json 저장 경로 (기본: ZIP 옆 latest.json)")
    args = parser.parse_args()

    # 판 번호 · 저장소 · 변경 내용은 release.json 한 곳에서만 정해요
    info = load_release(args.work_dir)
    res = build_release(
        work_dir=args.work_dir,
        out_zip=args.out_zip or args.work_dir / "build" / "release" / zip_name(info["version"]),
        version=info["version"],
        font_dir=args.font_dir or args.work_dir / "fonts" / "built-size24",
        image_dir=args.image_dir or args.work_dir / "images" / "all",
        include_partial=args.include_partial,
        github_repo=info["github_repo"],
        release_notes=info["notes_ko"],
        out_latest=args.out_latest,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
