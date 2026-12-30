"""《두칠(頭七)》 인게임 모드 설정 메뉴 런타임 패처 & 느슨한 에셋 배치기.

주요 기능:
  1. `deploy_loose_assets(touqi_dir, steam_dir, mods_dir, dry_run=False) -> dict`:
     `skins/cache/<판>` 의 스킨 · 눈 그림, `assets/fonts` · `assets/preview` 의 글꼴과 견본, 무음 소리 파일을
     순수 ASCII 파일명으로 Steam `Asset/mod/{skin_*,eyes_*,fonts,preview,audio}`에 증분 배치하고
     `Asset/mod/mod-index.json`을 생성합니다.
  2. `generate_dynamic_bitmap_shader() -> bytes`:
     런타임(`runtime/40-text.js`)이 전달하는 `baseColor.a` 미세 구간 시그널(`247..255 / 255`)을 읽어
     테마별 외곽선 색상과 `off`/`standard`/`strong` 강도를 실시간 전환하는 GLSL 330
     `bitmap.cmgl` 셰이더를 생성합니다.
  3. `install_ingame_runtime(touqi_dir, steam_dir, mods_dir, backup_dir, default_cfg=None, dry_run=False) -> dict`:
     현재 설치된 `engine.cg`(한패의 73곳 한글화 보존)를 메모리 복호화 →
     `;/*__TOUQI_MODS_BEGIN__*/.../*__TOUQI_MODS_END__*/` idempotent 주입 →
     `node --check` 구문 오류 0건 검증 → 재암호화 후 원자적으로 기록합니다.
  4. `restore_ingame_runtime(steam_dir, backup_dir, keep_v112_ko=True) -> dict`:
     인게임 런타임 주입을 제거하고 한패(또는 순정 원작) `engine.cg` / `bitmap.cmgl`로 원복합니다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import datetime
import hashlib
import importlib.util
import json
import re
import subprocess
from pathlib import Path
from typing import Any, Callable

_MODS_ROOT = str(Path(__file__).resolve().parent.parent)
if _MODS_ROOT not in sys.path:
    sys.path.insert(0, _MODS_ROOT)

import ko_patch  # noqa: E402
from safe_io import atomic_copy2 as _atomic_copy2  # noqa: E402
from safe_io import atomic_write_bytes as _atomic_write_bytes  # noqa: E402
from safe_io import check_child  # noqa: E402

from skins import shapes  # noqa: E402

from . import horror_sounds, modal_look, screen_font, settings  # noqa: E402
from .xor_codec import (
    NodeUnavailableError,
    decrypt_engine_cg,
    derive_key_from_config,
    encrypt_engine_cg,
    verify_engine_js_syntax,
)

MARKER_BEGIN = ";/*__TOUQI_MODS_BEGIN__*/"
MARKER_END = "/*__TOUQI_MODS_END__*/"

DEFAULTS_PLACEHOLDER = "/*__TOUQI_MOD_DEFAULTS__*/null"
INDEX_PLACEHOLDER = "/*__TOUQI_MOD_INDEX__*/null"
HUE_PLACEHOLDER = "/*__TOUQI_MOD_WINDOW_HUE__*/null"

# 만들어 둔 그림 묶음(`skins/cache/<이름표>`). 스킨 색의 원본은 palettes.json, 점무늬 두 벌은 skins/calm_skins.py 의 DOT_LEVELS 예요
SKIN_THEMES: tuple[str, ...] = (*(p["id"] for p in settings.palettes()["palettes"] if p["id"] != "original"), "dotsoft", "dotstrong")
EYE_GROUPS: tuple[str, ...] = ("对话框眼睛", "背景眼", "直播眼", "番外眼")
# 주인공 머리 그림의 눈. 목록 원본은 skins/eye_tint.py 의 AVATAR_EYE_PATHS 와 같아야 해요(시험이 대조해요).
AVATAR_EYE_PATHS: frozenset[str] = frozenset(
    p.lower()
    for p in (
        "Graphics/Button/眼.png",
        "Graphics/Face/眼.png",
        "Graphics/Half/头像/眼.png",
        "Graphics/Half/头像/眼-90%.png",
        *(f"Graphics/Other/头像详情/眼{i}.png" for i in range(1, 5)),
        *(f"Graphics/Oafs/{g}/{i}.png" for g in ("眼", "眼-80%", "眼-90%") for i in range(1, 5)),
        *(f"Graphics/Oafs/{g}_容错.png" for g in ("眼", "眼-80%", "眼-90%")),
    )
)

DEFAULT_MOD_CFG: dict[str, Any] = settings.default_cfg()

# 순정 254B bitmap.cmgl 표준 상수 (skins/patch_shaders.py와 일치)
BITMAP_ORIGINAL_SIZE = 254
BITMAP_ORIGINAL_SHA256 = "9b7b66269121d131b39f7053b77ba1ca0898e38ab9f73270bf0e6d57459f6318"
BITMAP_ORIGINAL_CANONICAL = (
    '#include "vertex.cmgl"\r\n'
    "\r\n"
    "#type fragment\r\n"
    "#version 330 core\r\n"
    "varying vec2 vTextureCoordinates;\r\n"
    "uniform vec4 baseColor;\r\n"
    "uniform sampler2D tex;\r\n"
    "void main()\r\n"
    "{\r\n"
    "    gl_FragColor = vec4(baseColor.rgb, baseColor.a * texture(tex, vTextureCoordinates).a);\r\n"
    "}"
).encode("utf-8")


def _patch_shaders() -> Any:
    """셰이더 도구. `skins` 묶음째 부르면 그림 부품(PIL 등)이 있어야 해서, 한패만 깐 PC 를 위해 이 파일만 불러요."""
    name = "touqi_patch_shaders"
    if name not in sys.modules:
        path = Path(__file__).resolve().parent.parent / "skins" / "patch_shaders.py"
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
        sys.modules[name] = module
        try:
            spec.loader.exec_module(module)  # type: ignore[union-attr]
        except BaseException:
            del sys.modules[name]
            raise
    return sys.modules[name]


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256_bytes(data: bytes | bytearray | memoryview) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            buf = f.read(chunk_size)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def _check_touqi_not_running() -> None:
    if sys.platform != "win32":
        return
    try:
        proc = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq Touqi.exe", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode == 0 and any(
            line.strip().lower().startswith('"touqi.exe"') for line in proc.stdout.splitlines()
        ):
            raise RuntimeError("Touqi.exe가 실행 중입니다. 게임을 완전히 종료한 뒤 다시 실행해 주세요.")
    except (OSError, subprocess.SubprocessError):
        pass


def _to_crlf(text: str) -> bytes:
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n").encode("utf-8")


def _norm_logical_path(path: str) -> str:
    return path.replace("\\", "/").replace("//", "/").lstrip("/").lower()


def _is_eye_logical_path(logical_path: str) -> bool:
    norm = logical_path.replace("\\", "/").lstrip("/")
    if norm.lower() in AVATAR_EYE_PATHS:
        return True
    if not norm.lower().startswith("graphics/oafs/"):
        return False
    return any(group in norm for group in EYE_GROUPS)


def _is_ascii(text: str) -> bool:
    try:
        text.encode("ascii")
        return True
    except UnicodeEncodeError:
        return False


def _sanitize_default_cfg(raw: dict[str, Any] | None) -> dict[str, Any]:
    """바깥 도구가 준 값을 설정 원본의 꼴로 맞춰요. `replace_eyes` 처럼 밑줄 이름으로 줘도 받아요."""
    named = {re.sub(r"_([a-z])", lambda m: m[1].upper(), k): v for k, v in (raw or {}).items()}
    return settings.normalize(named)


# ---------------------------------------------------------------------------
# 1. 동적 외곽선 시그널 호환 `bitmap.cmgl` 셰이더 생성 & 검증
# ---------------------------------------------------------------------------


def generate_dynamic_bitmap_shader() -> bytes:
    """`baseColor.a` 미세 구간 시그널(`247..255 / 255`)을 실시간 해석하는 `bitmap.cmgl`을 생성합니다.

    시그널 매핑:
      - 255: original + standard (검정, 0.88) — 순정 텍스트 기본값과 100% 하위 호환
      - 254: original + strong   (검정, 0.96 + 2px 십자 보강)
      - 253: princess + standard (로즈플럼, 0.88)
      - 252: daylight + standard (에스프레소, 0.88)
      - 251: pastel   + standard (인디고, 0.88)
      - 250: off                 (외곽선 비활성)
      - 249: princess + strong   (로즈플럼, 0.96 + 2px)
      - 248: daylight + strong   (에스프레소, 0.96 + 2px)
      - 247: pastel   + strong   (인디고, 0.96 + 2px)
    불투명 시그널(247..255)은 최종 알파를 1.0으로 복원해 시각적 투명도 손실이 전혀 없습니다.
    """
    src = """#include "vertex.cmgl"

#type fragment
#version 330 core
varying vec2 vTextureCoordinates;
uniform vec4 baseColor;
uniform sampler2D tex;
void main()
{
    vec2 uv = vTextureCoordinates;
    float ink = texture(tex, uv).a;
    float coverage = ink;
    int sig = int(floor(baseColor.a * 255.0 + 0.5));
    float outAlpha = (sig >= 247) ? 1.0 : baseColor.a;

    bool enableOutline = (sig != 250);
    bool isStrong = (sig == 254 || sig == 249 || sig == 248 || sig == 247);
    vec3 outlineColor = vec3(0.0, 0.0, 0.0);
    if (sig == 253 || sig == 249)
    {
        outlineColor = vec3(0.2200, 0.0800, 0.1400);
    }
    else if (sig == 252 || sig == 248)
    {
        outlineColor = vec3(0.1400, 0.0900, 0.0600);
    }
    else if (sig == 251 || sig == 247)
    {
        outlineColor = vec3(0.1200, 0.1100, 0.2400);
    }

    ivec2 atlasSize = textureSize(tex, 0);
    float luma = dot(baseColor.rgb, vec3(0.299, 0.587, 0.114));
    // 글자 칸은 26(원래 글꼴) 이나 52(꼴 스킨의 또렷한 글꼴). 외곽선 굵기는 화면에서 같아요
    int cellPx = atlasSize.x == 1014 ? 26 : atlasSize.x == 2028 ? 52 : 0;
    if (enableOutline && cellPx > 0 && atlasSize.y >= cellPx && (atlasSize.y % cellPx) == 0 && luma >= 0.74 && ink < 1.0)
    {
        float size = float(cellPx);
        float unit = size / 26.0;
        vec2 pixel = clamp(uv * vec2(atlasSize), vec2(0.0), vec2(atlasSize) - 0.001);
        vec2 cell = floor(pixel / size) * size;
        float edge = 0.0;
        for (int y = -1; y <= 1; ++y)
        for (int x = -1; x <= 1; ++x)
        {
            if (x == 0 && y == 0) continue;
            vec2 tap = clamp(pixel + vec2(x, y) * unit, cell + 0.5, cell + size - 0.5);
            edge = max(edge, textureLod(tex, tap / vec2(atlasSize), 0.0).a);
        }
        float strength = 0.88;
        if (isStrong)
        {
            float edge2 = 0.0;
            vec2 card[4] = vec2[4](vec2(-2.0, 0.0), vec2(2.0, 0.0), vec2(0.0, -2.0), vec2(0.0, 2.0));
            for (int i = 0; i < 4; ++i)
            {
                vec2 tap2 = clamp(pixel + card[i] * unit, cell + 0.5, cell + size - 0.5);
                edge2 = max(edge2, textureLod(tex, tap2 / vec2(atlasSize), 0.0).a);
            }
            edge = max(edge, edge2 * 0.45);
            strength = 0.96;
        }
        coverage += (1.0 - ink) * edge * strength;
    }
    float weight = coverage > ink ? ink / coverage : 1.0;
    vec3 finalRgb = mix(outlineColor, baseColor.rgb, weight);
    gl_FragColor = vec4(finalRgb, outAlpha * coverage);
}"""
    return _to_crlf(src)


def verify_dynamic_bitmap_shader(steam_dir: str | Path) -> dict[str, Any]:
    """`shaderc_shared.dll`로 동적 `bitmap.cmgl`의 GLSL 330 SPIR-V 컴파일 0오류를 검증합니다."""
    _ShadercCompiler = _patch_shaders()._ShadercCompiler

    dll_path = Path(steam_dir) / "shaderc_shared.dll"
    shader_bytes = generate_dynamic_bitmap_shader()
    with _ShadercCompiler(dll_path) as compiler:
        ok, spv_len, err = compiler.compile_cmgl_fragment("bitmap[dynamic-ingame]", shader_bytes)
    return {
        "ok": ok,
        "spv_bytes": spv_len,
        "error": err,
        "shader_size": len(shader_bytes),
        "shader_sha256": _sha256_bytes(shader_bytes),
    }


# ---------------------------------------------------------------------------
# 2. 느슨한 에셋 배치 (`Asset/mod/{skin_*,eyes_*,fonts,preview,audio}`)
# ---------------------------------------------------------------------------


def _same_file_fast(src: Path, dst: Path) -> bool:
    if not dst.is_file():
        return False
    try:
        st_s = src.stat()
        st_d = dst.stat()
        if st_s.st_size != st_d.st_size:
            return False
        if st_s.st_mtime_ns == st_d.st_mtime_ns:
            return True
        return _sha256_file(src) == _sha256_file(dst)
    except OSError:
        return False


def _load_fonts(fonts_root: Path) -> dict[str, list[Path]]:
    """`mods/assets/fonts/<이름표>/` 의 구운 글꼴. 라이선스 전문(LICENSE.txt)이 없으면 깔지 않아요."""
    out: dict[str, list[Path]] = {}
    for d in sorted(fonts_root.iterdir()) if fonts_root.is_dir() else []:
        files = sorted(p for p in d.rglob("*") if p.is_file() and p.stat().st_size > 0) if d.is_dir() else []
        if re.fullmatch(r"[a-z]+", d.name) and any(p.suffix == ".xfi" for p in files):
            if not (d / "LICENSE.txt").is_file():
                raise ValueError(f"글꼴 라이선스 전문이 없어요: {d / 'LICENSE.txt'}")
            out[d.name] = files
    return out


def _read_old_index(mod_root: Path) -> dict[str, Any]:
    try:
        obj = json.loads((mod_root / "mod-index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return obj if isinstance(obj, dict) else {}


def _mods_link() -> Any | None:
    """설치기와 함께 쓰는 도구(tools/mods_link.py). 옛 한패 옆에 모드팩을 따로 둔 배치에서는 없을 수 있어요."""
    ko_patch.ensure_tools_on_path(ko_patch.MODS_DIR.parent)
    try:
        import mods_link  # type: ignore
    except ImportError:
        return None
    return mods_link if hasattr(mods_link, "is_old_eye_dir") else None


def _dirs_on_disk(mod_root: Path, skin_art: dict[str, Any]) -> list[str]:
    """깔려 있는 재료 폴더 이름(`audio` · `skin_night` · `fonts/jua`). 없앤 항목의 폴더와 곧 지울 옛 눈알 폴더는 빼요."""
    link = _mods_link()
    dirs = [d for d in mod_root.iterdir() if d.is_dir() and d.name != "fonts"] if mod_root.is_dir() else []
    dirs = [d for d in dirs if link is None or link.is_asset_dir(d.name) and not link.is_retired_dir(d.name)]
    dirs = [d for d in dirs if link is None or not link.is_old_eye_dir(d.name, {"skin_art": skin_art})]
    # 옛 판에서 온 구운 글꼴은 설정 화면을 넣은 뒤에 정리해요. 첫 설치부터 목록에 싣지 않아요.
    fonts = mod_root / "fonts"
    retired = getattr(link, "RETIRED_FONTS", ())
    if fonts.is_dir():
        dirs += [d for d in fonts.iterdir() if d.name.casefold() not in retired and d.is_dir()]
    return [d.relative_to(mod_root).as_posix() for d in dirs if any(d.iterdir())]


def _check_asset_dir(name: str) -> None:
    """원복 도구가 지울 줄 아는 폴더에만 써요. 목록은 tools/mods_link.py 의 ASSET_DIRS 한 곳이에요."""
    link = _mods_link()
    if link is not None and (not link.is_asset_dir(name) or link.is_retired_dir(name)):
        raise ValueError(f"원복 도구가 모르는 폴더예요. tools/mods_link.py 의 ASSET_DIRS 에 먼저 더해 주세요: Asset/mod/{name}")


# 설치 목록에 파일별 지문을 적기 전의 모드 창 아이콘이에요.
# 공개 1.4.3의 tools/modal-icons.json과 ZIP 두 곳에서 확인한, 이번에 바뀐 그림만 남겨요.
_PREVIEW_143 = {
    "look-ikki-close.png": "74df5aad32f64cef6f116c01d6085eb9a3a311a5eca33a1e0e9599b6314fec2c",
    "look-ikki-tab-blind.png": "77f21afd3f23a94c6bfc51e986dd682f21c93f25f7221c9285891db8e201e769",
    "look-ikki-tab-book.png": "32b11f94ac75ac6a4b4c10e5683dfee3ec72aeafd4438d9c6e56fcd804b77c05",
    "look-ikki-tab-brush.png": "bd2688d4d4d79e927d3e4cab57b15d3d101abcf56de497795e0b486ade324c7a",
    "look-ikki-tab-incense.png": "66085c42525070c547cbcd1c82bb079e7c82928cd9953513cf04ceb2c5d74f4b",
    "look-ikki-tab-lantern.png": "49d81a9da481e9bafdb61fd0b8556981fb69a293723a0209575d421305a72879",
    "look-jijeon-close.png": "fc0e450745c37d34613e4b1cbcf4fa29b5327a0f94fecd1c40bc752a7eef1add",
    "look-jijeon-tab-blind.png": "4a4cfb548a0b9d32d8778e55967b7db8644f176be7ad64ce6fc27a9de05ccbc9",
    "look-jijeon-tab-book.png": "69d7438191a58c3838df989f07bbd8d726354fe4edd7c9ef99bdd26175a5474b",
    "look-jijeon-tab-brush.png": "dd5be5110e83e3e0b5b6ddbf61423ceaccde399834734476a82a42f3697201c2",
    "look-jijeon-tab-incense.png": "c94aa1c2799e9f5d527754ad9ed447aa25f3802e3294ef36f8410ad089fc20ab",
    "look-jijeon-tab-lantern.png": "fe4d4b772b7b2b09e6a3db3e144db688e951802f46b04e14363b7e5e6ffb3c0c",
    "look-jusa-close.png": "9fdc56d1f9c5ff7ad2736eff4a19d146fc7adabd6ca354129515a17785555aff",
    "look-jusa-tab-blind.png": "725f6a1d16dc546d45320ac2ebcd70da8e13035e4859cb81c24f03eb7078a687",
    "look-jusa-tab-book.png": "6cf07bc4a017e324843d952cfdf26f1d4bdd22076fc627542a8892df10d32e80",
    "look-jusa-tab-brush.png": "e3222083dba160f9470b8aeba2dd44089e89dcb8c0377cc6d3e40db85e3d5ea4",
    "look-jusa-tab-incense.png": "07bd2a387dfc9ee6dc68277dabb83bc37eb6537f15b83d20be49995e204dbc91",
    "look-jusa-tab-lantern.png": "a4f7fdaa6389f38ff3257a3d200805ca2770ad08bcd6b1e0c4a1b48847d35ce5",
}


def _legacy_preview_updates(mods_path: Path, touqi_path: Path, old_index: dict) -> dict:
    """옛 설치에 미리보기가 명시돼 있을 때만 이번 묶음의 공식 그림 지문을 읽어요."""
    have = old_index.get("have")
    if (old_index.get("v") != 2 or not isinstance(have, list) or "preview" not in have
            or "installed_files" in old_index or "pending_files" in old_index):
        return {}
    # 그림과 함께 받은 목록이 우선이에요. 옛 분리 배치에는 한패 쪽에만 목록이 있어요.
    for root in dict.fromkeys((mods_path.resolve().parent, touqi_path.resolve())):
        fp = ko_patch.tools_dir(root) / "modal-icons.json"
        try:
            check_child(root, fp)
            data = json.loads(fp.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            return {}
        return data["files"] if isinstance(data, dict) and isinstance(data.get("files"), dict) else {}
    return {}


def deploy_loose_assets(
    touqi_dir: str | Path,
    steam_dir: str | Path,
    mods_dir: str | Path,
    dry_run: bool = False,
    skins: bool = True,
    before_replace: Callable[[Path], None] | None = None,
    screen: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """스킨 · 눈 그림 · 글꼴 · 견본 · 무음 소리를 Steam `Asset/mod/`에 순수 ASCII 파일명으로 증분 배치합니다.

    `skins=False` 면 만들어 둔 스킨 그림이 있어도 안 풀어요(모드를 빼고 설정 화면만 남길 때).
    """
    touqi_path = Path(touqi_dir)
    steam_path = Path(steam_dir)
    mods_path = Path(mods_dir)
    mod_root = steam_path / "Asset" / "mod"
    check_child(steam_path, mod_root / "mod-index.json")

    eyes_map: dict[str, str] = {}
    skin_map: dict[str, str] = {}

    copy_plan: list[tuple[Path, Path]] = []
    seen_dst: set[str] = set()

    def enqueue_copy(src: Path, dst: Path) -> None:
        if not src.is_file() or src.stat().st_size <= 0:
            return
        check_child(mod_root, dst)
        _check_asset_dir(dst.relative_to(mod_root).parts[0])
        dst_key = str(dst).lower()
        if dst_key not in seen_dst:
            seen_dst.add(dst_key)
            copy_plan.append((src, dst))

    # 1) 테마 스킨 + 스킨 색 눈알 캐시 수집 (`skins/cache/<판>`)
    skins_cache_root = mods_path / "skins" / "cache"
    # 깔린 스킨 그림의 판을 스킨마다 적어요. 설치기가 옛 그림이 남았는지 볼 때 써요(이번에 안 깐 스킨은 전에 적은 값 그대로)
    old_index = _read_old_index(mod_root)
    if (mod_root / "mod-index.json").exists() and not old_index:
        raise OSError("설치 목록을 읽지 못해 기존 파일을 보존했어요. 목록을 먼저 확인해 주세요.")
    skin_art = old_index.get("skin_art")
    skin_art = dict(skin_art) if isinstance(skin_art, dict) else {}
    link = _mods_link()
    for theme in SKIN_THEMES if skins else ():
        tdir = skins_cache_root / theme
        mf_path = tdir / "cache_manifest.json"
        if not mf_path.is_file():
            continue
        mf = json.loads(mf_path.read_text(encoding="utf-8"))
        skin_art[theme] = mf.get("schema_version")
        overrides = mf.get("overrides") or {}
        # 대화 얼굴은 색 선택과 상관없이 달의 틈을 남겨요. 눈 색을 켜면 런타임이 eyes 쪽을 먼저 읽어요.
        plain = mf.get("plain_eyes") or {}
        files = [(lp, name, _is_eye_logical_path(lp)) for lp, name in overrides.items()
                 if name != plain.get(lp) or not _is_eye_logical_path(lp)]
        files.extend((lp, name, False) for lp, name in plain.items() if lp in overrides and _is_eye_logical_path(lp))
        for logical_path, cache_fname, is_eye in sorted(files):
            src = tdir / cache_fname
            check_child(tdir, src)
            if not src.is_file() or src.stat().st_size <= 0:
                # 한 장이 빠져도 이미 바꾼 눈을 장미로 오인해 걷어 내면 안 돼요.
                skin_art[theme] = (link.incomplete_skin_art(old_index, theme, mf.get("schema_version"))
                                   if hasattr(link, "incomplete_skin_art") else 0)
                continue
            norm = _norm_logical_path(logical_path)
            ext = src.suffix.lower() or ".png"
            ascii_name = cache_fname if _is_ascii(cache_fname) else hashlib.sha1(norm.encode("utf-8")).hexdigest()[:16] + ext

            if is_eye:
                eyes_map[norm] = ascii_name
                enqueue_copy(src, mod_root / f"eyes_{theme}" / ascii_name)
            else:
                skin_map[norm] = ascii_name
                enqueue_copy(src, mod_root / f"skin_{theme}" / ascii_name)

    # 꼴 스킨 그림(`skins/cache/shape_<꼴>/<색>`). 고를 수 있는 꼴만 깔아요
    for group in shapes.verified_cache(skins_cache_root).values() if skins else ():
        for relative, fp in sorted(group.items()):
            enqueue_copy(fp, mod_root / relative)

    # 2) 「공포음 무음」 이 쓰는 무음 파일
    silence = mods_path / "assets" / "audio" / "silence.mp3"
    audio_index = horror_sounds.INDEX if silence.is_file() else None
    enqueue_copy(silence, mod_root / "audio" / silence.name)

    # 3) 꼴 스킨의 2배 글꼴과 설정 창 견본 그림 -> `Asset/mod/fonts/<이름표>/` · `Asset/mod/preview/`
    #    나머지 구운 글꼴은 데이터 팩에 넣는 「폰용」 것이라 여기서는 안 깔아요(qol/font_preset.py)
    fonts = _load_fonts(mods_path / "assets" / "fonts")
    # 2배 글꼴은 꼴 그림이 깔릴 때만 함께 깔아요. 한패만 깐 사람에게는 필요 없어요
    laid = {dst.relative_to(mod_root).parts[0] for _src, dst in copy_plan}
    faces = {f"{s['text']['face']}hd" for k, s in shapes.usable().items() if skins and (f"shape_{k}" in laid or (mod_root / f"shape_{k}").is_dir())}
    fonts = {k: v for k, v in fonts.items() if k in faces}
    for font_id, files in fonts.items():
        for fp in files:
            enqueue_copy(fp, mod_root / "fonts" / font_id / fp.relative_to(mods_path / "assets" / "fonts" / font_id))
    preview_dir = mods_path / "assets" / "preview"
    for fp in sorted(preview_dir.glob("*.png")) if preview_dir.is_dir() else []:
        enqueue_copy(fp, mod_root / "preview" / fp.name)

    # 그림이 빠진 캐시의 눈알 폴더는 설치기가 옛 것으로 보고 지워요. 깔지도, 있다고 적지도 않아요
    if link is not None:
        copy_plan = [(s, d) for s, d in copy_plan if not link.is_old_eye_dir(d.relative_to(mod_root).parts[0], {"skin_art": skin_art})]
        planned = {d.name for _s, d in copy_plan if d.parent.name.startswith("eyes_")}
        eyes_map = {k: v for k, v in eyes_map.items() if v in planned}

    # 이 PC 에 재료가 없어도(한패만 새 판으로 오른 경우) 전에 깔아 둔 그림이 게임 폴더에 있으면 이어 써요
    eyes_map = eyes_map or old_index.get("eyes") or {}
    skin_map = skin_map or old_index.get("skin") or {}

    # 설정 창이 「재료가 있는 것」 을 가리는 목록. 항목의 needs 와 같은 이름이에요
    have: set[str] = set(_dirs_on_disk(mod_root, skin_art)) if old_index else set()
    for _src, dst in copy_plan:
        parts = dst.relative_to(mod_root).parts
        have.add("/".join(parts[:2]) if parts[0] == "fonts" else parts[0])
    # 갱신 ZIP에는 스킨 캐시가 없어도 전에 깐 그림이 남아 있어요. 빈 1.5.3 목록도 다시 채워요.
    skin_themes_found = [theme for theme in SKIN_THEMES if f"skin_{theme}" in have] if skins else []

    # 4) 증분 복사 실행
    copied = 0
    skipped = 0
    total_bytes = 0
    # 이전에 설치한 스킨도 남겨요. 복구용 목록은 게임 안으로 보내지 않아요.
    previous = old_index.get("installed_files")
    installed = dict(previous) if isinstance(previous, dict) else {}
    if hasattr(link, "asset_inventory"):
        installed = link.asset_inventory(mod_root, old_index)
    preview_updates = _legacy_preview_updates(mods_path, touqi_path, old_index)
    pending: dict[str, str] = {}
    changes: list[tuple[Path, Path, str | None]] = []
    for src, dst in copy_plan:
        sz = src.stat().st_size
        total_bytes += sz
        rel = dst.relative_to(mod_root).as_posix()
        digest = _sha256_file(src)
        actual = None
        if dst.is_file():
            actual = _sha256_file(dst)
            if actual == digest:
                if old_index and "installed_files" not in old_index:
                    installed[rel] = digest
                skipped += 1
                continue
            # 파일명과 옛 그림·새 그림 지문이 모두 일치할 때만 구형 목록을 보완해요.
            # 교체 도중 끊겨도 다음 시도에서 두 판을 구분할 수 있게 이전 지문부터 적어요.
            if (rel == f"preview/{dst.name}" and _PREVIEW_143.get(dst.name) == actual
                    and preview_updates.get(dst.name) == digest):
                installed[rel] = actual
            if installed.get(rel) != actual:
                raise FileExistsError(f"직접 넣거나 바꾼 파일을 보존했어요. 다른 곳에 보관한 뒤 다시 적용해 주세요: {rel}")
        pending[rel] = digest
        changes.append((src, dst, actual))
        copied += 1

    # 첫 파일을 쓰기 전부터 원복 도구가 새 자료를 식별할 수 있어야 해요.
    index_path = mod_root / "mod-index.json"
    if not dry_run:
        if pending:
            if before_replace is not None:
                before_replace(index_path)
            partial = {**old_index, "installed_files": installed, "pending_files": pending}
            _atomic_write_bytes(index_path, json.dumps(partial, ensure_ascii=False).encode("utf-8"))
        for src, dst, previous_digest in changes:
            rel = dst.relative_to(mod_root).as_posix()
            check_child(mod_root, dst)
            if dst.is_file() and _sha256_file(dst) != previous_digest:
                raise FileExistsError(f"설치 중 다른 곳에서 바뀐 파일을 보존했어요: {rel}")
            if before_replace is not None:
                before_replace(dst)
            _atomic_copy2(src, dst, expected_sha256=pending[rel], previous_sha256=previous_digest)
            if _sha256_file(dst) != pending[rel]:
                raise OSError(f"설치 중 그림이나 소리의 원본이 달라졌어요: {rel}")
        installed.update(pending)

    # 5) 엔진에 끼워 넣는 목록과 `Asset/mod/mod-index.json`
    # 화면 글꼴과 모니터는 이 PC 의 값이라 그림 목록과 따로 받아요(screen_font.py)
    # 한패 설치기는 이 값을 안 넘겨요. 그때도 모니터는 여기서 읽어요(안 그러면 배율이 다른 PC 의 글자가 어림값으로 그려져요)
    screen = {k: v for k, v in {"screen": screen_font.screen_size(), **(screen or {})}.items() if v}
    have -= {"fonts/engine", "fonts/faces"}
    if "engineFont" in screen:
        have.add("fonts/engine")
    # 게임 안에서 고르는 아홉 글꼴. 게임의 msyi.ttf 자리에 넣어요. 내 글꼴과 자리가 겹치면 이번에는 못 골라요
    face_plan = link.face_backup_plan(steam_path) if hasattr(link, "face_backup_plan") else None
    mix = screen_font.faces_table() if face_plan is not None else None
    if mix and not screen.get("engineFont", {}).get("clash"):
        have.add("fonts/faces")
        screen["faces"] = screen_font.faces_entry(mix, steam_path / "Asset" / "font")
    if "engineFont" not in screen and (gaps := screen_font.gaps(steam_path / "Asset" / "font", "faces" in screen)):
        screen["gaps"] = gaps
    compact_index: dict[str, Any] = {
        "v": 2,
        "eyes": eyes_map,
        "skin": skin_map,
        "audio": audio_index,
        "have": sorted(have),
        **screen,
    }
    if not dry_run:
        index_payload = {
            **compact_index,
            "installed_files": installed,
            "skin_themes": skin_themes_found,
            **({"skin_art": skin_art} if skin_art else {}),
            "counts": {
                "eyes": len(eyes_map),
                "skin": len(skin_map),
                "fonts": len(fonts),
            },
        }
        # 보관본 교체 전후 모두 재시도할 수 있게 원본과 직전 보관본 지문을 설치 목록에만 남겨요.
        if mix and "faces" in screen:
            index_payload["face_originals"] = list(dict.fromkeys(d for d in face_plan if d))
        elif "face_originals" in old_index:
            index_payload["face_originals"] = old_index["face_originals"]
        if pending or old_index != index_payload:
            if not pending and before_replace is not None:
                before_replace(index_path)
            _atomic_write_bytes(
                index_path,
                (json.dumps(index_payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
            )
        # 표시(mod-index.json)를 적은 다음에 넣어요. 도중에 끊겨도 원복 도구가 원본을 찾아요
        if mix and "faces" in screen:
            link.place_faces(steam_path, screen_font.FACES / "faces.ttf", before_replace, expected=face_plan)

    return {
        "dry_run": dry_run,
        "mod_root": str(mod_root),
        "index_path": str(index_path),
        "skin_themes": skin_themes_found,
        "eyes_count": len(eyes_map),
        "skin_count": len(skin_map),
        "fonts_count": len(fonts),
        "planned_files": len(copy_plan),
        "copied_files": copied,
        "skipped_files": skipped,
        "total_bytes": total_bytes,
        "compact_index": compact_index,
    }


# ---------------------------------------------------------------------------
# 3. `engine.cg` 런타임 JS idempotent 주입 / 제거
# ---------------------------------------------------------------------------


def strip_mod_runtime(js_text: str) -> str:
    """기존 `;/*__TOUQI_MODS_BEGIN__*/.../*__TOUQI_MODS_END__*/` 블록을 깨끗하게 제거합니다.

    주입 블록은 언제나 `engine.cg` 맨 끝에 붙으므로, 표식이 어긋난 반쯤 주입된 파일도 복구합니다.
      - 시작 표식만 있고 종료 표식이 없으면(잘린 블록) 시작 표식부터 끝까지 잘라냅니다.
      - 시작 표식 없이 남은 종료 표식 찌꺼기는 표식만 지웁니다.
    """
    out = js_text
    while True:
        start = out.find(MARKER_BEGIN)
        if start < 0:
            break
        end = out.find(MARKER_END, start + len(MARKER_BEGIN))
        if end < 0:
            out = out[:start]
            break
        out = out[:start] + out[end + len(MARKER_END) :]
    if MARKER_END in out:
        out = out.replace(MARKER_END, "")
    return out


def inject_mod_runtime(
    base_js: str,
    runtime_js: str | None = None,
    mod_index: dict[str, Any] | None = None,
    default_cfg: dict[str, Any] | None = None,
    window_hue: str | None = None,
) -> str:
    """`base_js` 말미에 런타임(`runtime/*.js`)을 idempotent(중복 적용 시 교체)하게 주입합니다.

    window_hue 는 모드-설정 창에서 고른 색이에요. 게임 안 창의 「창 색: 바깥 창」이 이 색을 써요.
    """
    clean_base = strip_mod_runtime(base_js)
    rt_src = runtime_js if runtime_js is not None else settings.load_runtime_js()

    cfg_json = json.dumps(_sanitize_default_cfg(default_cfg), ensure_ascii=False, separators=(",", ":"))
    idx_obj = (
        mod_index
        if mod_index is not None
        else {"v": 2, "eyes": {}, "skin": {}, "audio": None, "have": []}
    )
    idx_json = json.dumps(idx_obj, ensure_ascii=False, separators=(",", ":"))

    if DEFAULTS_PLACEHOLDER in rt_src:
        rt_src = rt_src.replace(DEFAULTS_PLACEHOLDER, cfg_json, 1)
    if INDEX_PLACEHOLDER in rt_src:
        rt_src = rt_src.replace(INDEX_PLACEHOLDER, idx_json, 1)
    if window_hue:
        rt_src = rt_src.replace(HUE_PLACEHOLDER, json.dumps(window_hue), 1)

    # 런타임 본문(또는 끼워 넣은 JSON)에 표식 문자열이 들어 있으면 다음 번 제거가 중간에서 끊겨요
    rt_src = rt_src.replace("__PACK_VERSION__", ko_patch.pack_version())
    for marker in (MARKER_BEGIN.lstrip(";"), MARKER_END):
        if marker in rt_src:
            raise ValueError(f"주입할 런타임 본문에 예약된 표식 문자열이 들어 있습니다: {marker}")

    return f"{clean_base}{MARKER_BEGIN}\n{rt_src.strip()}\n{MARKER_END}"


def _check_js_syntax(js_text: str) -> bool | None:
    """`node --check` 결과를 반환합니다. 구문 오류면 `SyntaxError`, Node.js가 없으면 `None`(검사 생략)."""
    try:
        verify_engine_js_syntax(js_text)
    except NodeUnavailableError:
        return None
    return True


# ---------------------------------------------------------------------------
# 4. 설치 (`install_ingame_runtime`) & 복원 (`restore_ingame_runtime`)
# ---------------------------------------------------------------------------


def _ensure_ingame_backups(
    touqi_path: Path,
    steam_path: Path,
    backup_path: Path,
    dry_run: bool,
) -> dict[str, Any]:
    """`engine.cg` 및 순정 `bitmap.cmgl` 백업을 최초 1회 안전하게 확보합니다."""
    bk_root = backup_path / "ingame"
    engine_dst = steam_path / "Asset" / "script" / "engine.cg"
    bitmap_dst = steam_path / "Asset" / "shader" / "bitmap.cmgl"

    pre_engine_bk = bk_root / "engine.pre_ingame.cg"
    orig_engine_bk = bk_root / "engine.original.cg"
    orig_bitmap_bk = bk_root / "bitmap.original.cmgl"

    touqi_orig = ko_patch.original_dir(touqi_path)
    touqi_orig_engine = touqi_orig / "engine.cg"
    touqi_orig_bitmap = touqi_orig / "bitmap.cmgl"

    created: list[str] = []

    if not dry_run:
        bk_root.mkdir(parents=True, exist_ok=True)
        if not pre_engine_bk.is_file() and engine_dst.is_file():
            cur_bytes = engine_dst.read_bytes()
            cur_js, cur_key = decrypt_engine_cg(cur_bytes)
            clean_js = strip_mod_runtime(cur_js)
            clean_bytes = encrypt_engine_cg(clean_js, cur_key) if clean_js != cur_js else cur_bytes
            _atomic_write_bytes(pre_engine_bk, clean_bytes)
            created.append(str(pre_engine_bk))

        if not orig_engine_bk.is_file() and touqi_orig_engine.is_file():
            _atomic_copy2(touqi_orig_engine, orig_engine_bk)
            created.append(str(orig_engine_bk))

        if not orig_bitmap_bk.is_file():
            if touqi_orig_bitmap.is_file() and _sha256_file(touqi_orig_bitmap) == BITMAP_ORIGINAL_SHA256:
                _atomic_copy2(touqi_orig_bitmap, orig_bitmap_bk)
            elif bitmap_dst.is_file() and _sha256_file(bitmap_dst) == BITMAP_ORIGINAL_SHA256:
                _atomic_copy2(bitmap_dst, orig_bitmap_bk)
            else:
                _atomic_write_bytes(orig_bitmap_bk, BITMAP_ORIGINAL_CANONICAL)
            created.append(str(orig_bitmap_bk))

    return {
        "backup_dir": str(bk_root),
        "pre_engine_backup": str(pre_engine_bk),
        "orig_engine_backup": str(orig_engine_bk),
        "orig_bitmap_backup": str(orig_bitmap_bk),
        "created": created,
    }


def install_ingame_runtime(
    touqi_dir: str | Path,
    steam_dir: str | Path,
    mods_dir: str | Path,
    backup_dir: str | Path,
    default_cfg: dict[str, Any] | None = None,
    dry_run: bool = False,
    skins: bool = True,
    before_replace: Callable[[Path], None] | None = None,
    screen: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """인게임 모드 설정 UI·런타임 훅을 `engine.cg`와 `bitmap.cmgl`에 안전하게 설치합니다."""
    touqi_path = Path(touqi_dir)
    steam_path = Path(steam_dir)
    mods_path = Path(mods_dir)
    backup_path = Path(backup_dir)

    engine_path = steam_path / "Asset" / "script" / "engine.cg"
    config_path = steam_path / "Asset" / "config.bin"
    bitmap_path = steam_path / "Asset" / "shader" / "bitmap.cmgl"

    if not engine_path.is_file():
        raise FileNotFoundError(f"대상 engine.cg를 찾을 수 없습니다: {engine_path}")

    for path in (engine_path, bitmap_path):
        check_child(steam_path, path)
    check_child(backup_path, backup_path / "ingame" / "install-state.json")
    if not dry_run:
        _check_touqi_not_running()

    bk_info = _ensure_ingame_backups(touqi_path, steam_path, backup_path, dry_run=dry_run)
    assets_info = deploy_loose_assets(touqi_path, steam_path, mods_path, dry_run=dry_run, skins=skins,
                                      before_replace=before_replace, screen=screen)

    cur_cipher = engine_path.read_bytes()
    base_js, key = decrypt_engine_cg(cur_cipher)
    if config_path.is_file():
        cfg_key = derive_key_from_config(config_path.read_bytes())
        if cfg_key != key:
            raise ValueError("engine.cg와 Asset/config.bin의 핑퐁 XOR 키가 일치하지 않습니다.")

    clean_base_js = strip_mod_runtime(base_js)
    has_ko_ui = "작품을 불러오고 있어요" in clean_base_js

    sanitized_cfg = _sanitize_default_cfg(default_cfg)
    injected_js = inject_mod_runtime(
        clean_base_js,
        mod_index=assets_info["compact_index"],
        default_cfg=sanitized_cfg,
        window_hue=modal_look.picked_hue(backup_path),
    )
    # Node.js가 없는 PC에서도 설치는 진행합니다(런타임은 저장소의 고정 JS + json.dumps 값만 끼워 넣음).
    js_syntax_ok = _check_js_syntax(injected_js)

    new_cipher = encrypt_engine_cg(injected_js, key)
    roundtrip_js, _ = decrypt_engine_cg(new_cipher, key=key)
    if roundtrip_js != injected_js:
        raise RuntimeError("engine.cg 재암호화 왕복 무결성 검증에 실패했습니다.")

    dyn_bitmap_bytes = generate_dynamic_bitmap_shader()
    shader_verify: dict[str, Any] | None = None
    if (steam_path / "shaderc_shared.dll").is_file():
        shader_verify = verify_dynamic_bitmap_shader(steam_path)
        if not shader_verify["ok"]:
            raise RuntimeError(f"동적 bitmap.cmgl GLSL 컴파일 실패: {shader_verify['error']}")

    if not dry_run:
        prev_bitmap = bitmap_path.read_bytes() if bitmap_path.is_file() else None
        try:
            _atomic_write_bytes(engine_path, new_cipher)
            if _sha256_file(engine_path) != _sha256_bytes(new_cipher):
                raise IOError("engine.cg 기록 후 SHA-256 검증 실패")

            if bitmap_path.parent.is_dir():
                _atomic_write_bytes(bitmap_path, dyn_bitmap_bytes)
                if _sha256_file(bitmap_path) != _sha256_bytes(dyn_bitmap_bytes):
                    raise IOError("bitmap.cmgl 기록 후 SHA-256 검증 실패")
        except BaseException:
            # engine.cg(런타임)와 bitmap.cmgl(동적 외곽선)은 짝이므로 한쪽만 바뀐 채 두지 않아요
            try:
                _atomic_write_bytes(engine_path, cur_cipher)
                if prev_bitmap is not None and bitmap_path.is_file():
                    _atomic_write_bytes(bitmap_path, prev_bitmap)
            except OSError:
                pass
            raise

        state = {
            "schema_version": 2,
            "installed_at_utc": _utc_now(),
            "engine_size": len(new_cipher),
            "engine_sha256": _sha256_bytes(new_cipher),
            "preserved_v112_ko_ui": has_ko_ui,
            "default_cfg": sanitized_cfg,
            "bitmap_sha256": _sha256_bytes(dyn_bitmap_bytes),
            "assets": {
                "eyes_count": assets_info["eyes_count"],
                "skin_count": assets_info["skin_count"],
                "planned_files": assets_info["planned_files"],
            },
        }
        state_path = backup_path / "ingame" / "install-state.json"
        if before_replace is not None:
            before_replace(state_path)
        _atomic_write_bytes(
            state_path,
            (json.dumps(state, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        )

    return {
        "dry_run": dry_run,
        "engine_path": str(engine_path),
        "engine_before_bytes": len(cur_cipher),
        "engine_after_bytes": len(new_cipher),
        "engine_sha256": _sha256_bytes(new_cipher),
        "preserved_v112_ko_ui": has_ko_ui,
        "had_previous_injection": clean_base_js != base_js,
        "js_syntax_ok": js_syntax_ok,
        "bitmap_path": str(bitmap_path),
        "bitmap_size": len(dyn_bitmap_bytes),
        "bitmap_sha256": _sha256_bytes(dyn_bitmap_bytes),
        "shader_verify": shader_verify,
        "default_cfg": sanitized_cfg,
        "backup": bk_info,
        "assets": {k: v for k, v in assets_info.items() if k != "compact_index"},
    }


def _build_v112_bitmap_bytes(orig_254: bytes) -> bytes:
    return _patch_shaders().build_v112_bitmap_shader(orig_254)


def restore_ingame_runtime(
    steam_dir: str | Path,
    backup_dir: str | Path,
    keep_v112_ko: bool = True,
) -> dict[str, Any]:
    """인게임 런타임 주입을 제거하고 `engine.cg` 및 `bitmap.cmgl`을 깨끗하게 복원합니다."""
    steam_path = Path(steam_dir)
    backup_path = Path(backup_dir)
    bk_root = backup_path / "ingame"

    engine_path = steam_path / "Asset" / "script" / "engine.cg"
    bitmap_path = steam_path / "Asset" / "shader" / "bitmap.cmgl"

    _check_touqi_not_running()

    pre_engine_bk = bk_root / "engine.pre_ingame.cg"
    orig_engine_bk = bk_root / "engine.original.cg"

    if not keep_v112_ko:
        if not orig_engine_bk.is_file():
            raise FileNotFoundError(f"순정 원본 engine.cg 백업이 없습니다: {orig_engine_bk}")
        restored_engine = orig_engine_bk.read_bytes()
        engine_mode = "original"
    else:
        # 지금 깔린 engine.cg에서 주입 블록만 걷어내는 쪽을 먼저 씁니다. 주입 전 백업은 최초 1회만
        # 만들어지므로, 그 뒤 한글패치가 갱신됐다면 백업으로 되돌리는 순간 옛 본문으로 내려가 버려요.
        restored_engine = None
        engine_mode = ""
        if engine_path.is_file():
            try:
                cur_js, key = decrypt_engine_cg(engine_path.read_bytes())
                restored_engine = encrypt_engine_cg(strip_mod_runtime(cur_js), key)
                engine_mode = "stripped_in_place"
            except ValueError:
                restored_engine = None  # 복호화가 안 되는 손상 파일 -> 주입 전 백업으로
        if restored_engine is None and pre_engine_bk.is_file():
            restored_engine = pre_engine_bk.read_bytes()
            engine_mode = "pre_ingame_backup"
        if restored_engine is None:
            raise FileNotFoundError(f"복원할 engine.cg 또는 백업을 찾을 수 없습니다: {engine_path}")

    restored_js, _ = decrypt_engine_cg(restored_engine)
    js_syntax_ok = _check_js_syntax(restored_js)
    _atomic_write_bytes(engine_path, restored_engine)
    if _sha256_file(engine_path) != _sha256_bytes(restored_engine):
        raise IOError("engine.cg 복원 후 SHA-256 검증 실패")

    orig_bitmap_bk = bk_root / "bitmap.original.cmgl"
    if orig_bitmap_bk.is_file() and _sha256_file(orig_bitmap_bk) == BITMAP_ORIGINAL_SHA256:
        orig_bitmap = orig_bitmap_bk.read_bytes()
    else:
        orig_bitmap = BITMAP_ORIGINAL_CANONICAL

    if keep_v112_ko:
        restored_bitmap = _build_v112_bitmap_bytes(orig_bitmap)
        bitmap_mode = "v1.1.2"
    else:
        restored_bitmap = orig_bitmap
        bitmap_mode = "original"

    if bitmap_path.parent.is_dir():
        _atomic_write_bytes(bitmap_path, restored_bitmap)
        if _sha256_file(bitmap_path) != _sha256_bytes(restored_bitmap):
            raise IOError("bitmap.cmgl 복원 후 SHA-256 검증 실패")

    return {
        "keep_v112_ko": keep_v112_ko,
        "engine_mode": engine_mode,
        "engine_path": str(engine_path),
        "engine_size": len(restored_engine),
        "engine_sha256": _sha256_bytes(restored_engine),
        "has_mod_marker": MARKER_BEGIN in restored_js,
        "js_syntax_ok": js_syntax_ok,
        "bitmap_mode": bitmap_mode,
        "bitmap_path": str(bitmap_path),
        "bitmap_size": len(restored_bitmap),
        "bitmap_sha256": _sha256_bytes(restored_bitmap),
    }
