"""《두칠(頭七)》 인게임 모드 설정 메뉴 런타임 패처 & 느슨한 에셋 배치기.

주요 기능:
  1. `deploy_loose_assets(touqi_dir, steam_dir, mods_dir, dry_run=False) -> dict`:
     `skins/cache/{princess,daylight,pastel}`, `ribbon/cache/`, `cute/cache/{blush,ribbon_blush,sprites,symbols,audio}`를
     순수 ASCII 파일명으로 Steam `Asset/mod/{ribbon,blush,ribbon_blush,skin_*,eyes_*,cute,symbols,audio}`에
     증분 배치하고 `Asset/mod/mod-index.json`을 생성합니다.
     (스탠딩 718장은 `standing` 단일 맵으로 `ribbon/`, `blush/`, `ribbon_blush/` 3폴더를 공유해
     `engine.cg` 내장 인덱스 크기를 최소화합니다.)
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
from typing import Any

_MODS_ROOT = str(Path(__file__).resolve().parent.parent)
if _MODS_ROOT not in sys.path:
    sys.path.insert(0, _MODS_ROOT)

import ko_patch  # noqa: E402
from safe_io import atomic_copy2 as _atomic_copy2  # noqa: E402
from safe_io import atomic_write_bytes as _atomic_write_bytes  # noqa: E402

from . import settings  # noqa: E402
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

# 스킨 그림을 만들 수 있는 판(원작 빼고). 목록 원본은 palettes.json 이에요
SKIN_THEMES: tuple[str, ...] = tuple(p["id"] for p in settings.palettes()["palettes"] if p["id"] != "original")
EYE_GROUPS: tuple[str, ...] = ("对话框眼睛", "背景眼", "直播眼", "番外眼")
# 주인공 머리 그림의 눈. 목록 원본은 skins/build_skins.py 의 AVATAR_EYE_PATHS 와 같아야 해요(시험이 대조해요).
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
    if (enableOutline && atlasSize.x == 1014 && atlasSize.y >= 26 && (atlasSize.y % 26) == 0 && luma >= 0.74 && ink < 1.0)
    {
        vec2 pixel = clamp(uv * vec2(atlasSize), vec2(0.0), vec2(atlasSize) - 0.001);
        vec2 cell = floor(pixel / 26.0) * 26.0;
        float edge = 0.0;
        for (int y = -1; y <= 1; ++y)
        for (int x = -1; x <= 1; ++x)
        {
            if (x == 0 && y == 0) continue;
            vec2 tap = clamp(pixel + vec2(x, y), cell + 0.5, cell + 25.5);
            edge = max(edge, textureLod(tex, tap / vec2(atlasSize), 0.0).a);
        }
        float strength = 0.88;
        if (isStrong)
        {
            float edge2 = 0.0;
            vec2 card[4] = vec2[4](vec2(-2.0, 0.0), vec2(2.0, 0.0), vec2(0.0, -2.0), vec2(0.0, 2.0));
            for (int i = 0; i < 4; ++i)
            {
                vec2 tap2 = clamp(pixel + card[i], cell + 0.5, cell + 25.5);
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
# 2. 느슨한 에셋 배치 (`Asset/mod/{ribbon,blush,ribbon_blush,skin_*,eyes_*,cute,symbols,audio}`)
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


def _load_compact_symbols(cute_cache_root: Path) -> tuple[dict[str, Any] | None, list[Path]]:
    sym_dir = cute_cache_root / "symbols"
    mf_path = sym_dir / "symbol_map.json"
    png_files = sorted(
        [p for p in sym_dir.iterdir() if p.is_file() and p.suffix.lower() == ".png" and p.stat().st_size > 0]
    ) if sym_dir.is_dir() else []

    if not mf_path.is_file():
        return None, png_files

    raw = json.loads(mf_path.read_text(encoding="utf-8"))
    compact = {
        "d": str(raw.get("default_symbol") or "default"),
        "e": raw.get("exact") or {},
        "c": raw.get("contains") or [],
    }
    return compact, png_files


def _load_compact_audio(cute_cache_root: Path) -> tuple[dict[str, Any] | None, list[Path]]:
    aud_dir = cute_cache_root / "audio"
    mf_path = aud_dir / "audio_map.json"
    mp3_files = sorted(
        [p for p in aud_dir.iterdir() if p.is_file() and p.suffix.lower() == ".mp3" and p.stat().st_size > 0]
    ) if aud_dir.is_dir() else []

    if not mf_path.is_file():
        return None, mp3_files

    raw = json.loads(mf_path.read_text(encoding="utf-8"))
    compact = {
        "ui": {_norm_logical_path(k): str(v) for k, v in (raw.get("ui_se_map") or {}).items()},
        "hs": [_norm_logical_path(x) for x in (raw.get("horror_se") or [])],
        "hb": [_norm_logical_path(x) for x in (raw.get("horror_bgs") or [])],
        "im": [_norm_logical_path(x) for x in (raw.get("impact_se") or [])],
    }
    return compact, mp3_files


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


def _dirs_on_disk(mod_root: Path) -> list[str]:
    """깔려 있는 재료 폴더 이름(`ribbon` · `skin_night` · `fonts/jua`)."""
    dirs = [d for d in mod_root.iterdir() if d.is_dir() and d.name != "fonts"] if mod_root.is_dir() else []
    dirs += [d for d in (mod_root / "fonts").iterdir() if d.is_dir()] if (mod_root / "fonts").is_dir() else []
    return [d.relative_to(mod_root).as_posix() for d in dirs if any(d.iterdir())]


def _check_asset_dir(name: str) -> None:
    """원복 도구가 지울 줄 아는 폴더에만 써요. 목록은 tools/mods_link.py 의 ASSET_DIRS 한 곳이에요."""
    ko_patch.ensure_tools_on_path(ko_patch.MODS_DIR.parent)
    try:
        from mods_link import is_asset_dir  # type: ignore
    except ImportError:  # 옛 한패 옆에 따로 둔 배치
        return
    if not is_asset_dir(name):
        raise ValueError(f"원복 도구가 모르는 폴더예요. tools/mods_link.py 의 ASSET_DIRS 에 먼저 더해 주세요: Asset/mod/{name}")


def deploy_loose_assets(
    touqi_dir: str | Path,
    steam_dir: str | Path,
    mods_dir: str | Path,
    dry_run: bool = False,
) -> dict[str, Any]:
    """스킨·리본·귀염 5종 에셋을 Steam `Asset/mod/`에 순수 ASCII 파일명으로 증분 배치합니다.

    스탠딩 718장은 `blush_manifest.json`의 `0000.png..0717.png` 명명 규칙을 `ribbon/`, `blush/`,
    `ribbon_blush/` 3개 폴더가 공유하도록 통일해 `EMBEDDED_INDEX`의 `standing` 단일 맵으로
    `engine.cg` 비대화 없이 4조합(원본/리본/표정 스티커/리본+표정 스티커)을 즉시 전환합니다.
    """
    _ = Path(touqi_dir)
    steam_path = Path(steam_dir)
    mods_path = Path(mods_dir)
    mod_root = steam_path / "Asset" / "mod"

    standing_map: dict[str, str] = {}
    eyes_map: dict[str, str] = {}
    skin_map: dict[str, str] = {}

    copy_plan: list[tuple[Path, Path]] = []
    seen_dst: set[str] = set()

    def enqueue_copy(src: Path, dst: Path) -> None:
        if not src.is_file() or src.stat().st_size <= 0:
            return
        _check_asset_dir(dst.relative_to(mod_root).parts[0])
        dst_key = str(dst).lower()
        if dst_key not in seen_dst:
            seen_dst.add(dst_key)
            copy_plan.append((src, dst))

    # 1) 테마 스킨 + 공포 눈알 캐시 수집 (`skins/cache/{princess,daylight,pastel}`)
    skins_cache_root = mods_path / "skins" / "cache"
    skin_themes_found: list[str] = []
    for theme in SKIN_THEMES:
        tdir = skins_cache_root / theme
        mf_path = tdir / "cache_manifest.json"
        if not mf_path.is_file():
            continue
        skin_themes_found.append(theme)
        mf = json.loads(mf_path.read_text(encoding="utf-8"))
        overrides = mf.get("overrides") or {}
        for logical_path, cache_fname in sorted(overrides.items()):
            src = tdir / cache_fname
            if not src.is_file() or src.stat().st_size <= 0:
                continue
            norm = _norm_logical_path(logical_path)
            ext = src.suffix.lower() or ".png"
            ascii_name = cache_fname if _is_ascii(cache_fname) else hashlib.sha1(norm.encode("utf-8")).hexdigest()[:16] + ext

            if _is_eye_logical_path(logical_path):
                eyes_map[norm] = ascii_name
                enqueue_copy(src, mod_root / f"eyes_{theme}" / ascii_name)
            else:
                skin_map[norm] = ascii_name
                enqueue_copy(src, mod_root / f"skin_{theme}" / ascii_name)

    # 2) 스탠딩 718장 통일 파일명(`0000.png..0717.png`) 매핑: `ribbon/` + `blush/` + `ribbon_blush/`
    cute_cache_root = mods_path / "cute" / "cache"
    blush_mf_path = cute_cache_root / "blush_manifest.json"
    blush_count = 0
    ribbon_blush_count = 0

    if blush_mf_path.is_file():
        bmf = json.loads(blush_mf_path.read_text(encoding="utf-8"))
        for logical_path, rec in sorted((bmf.get("records") or {}).items()):
            if not isinstance(rec, dict):
                continue
            norm = _norm_logical_path(rec.get("norm_path") or logical_path)
            b_fname = str(rec.get("blush_file") or "")
            rb_fname = str(rec.get("ribbon_blush_file") or b_fname)
            if not b_fname or not _is_ascii(b_fname):
                continue
            standing_map[norm] = b_fname

            b_src = cute_cache_root / "blush" / b_fname
            if b_src.is_file() and b_src.stat().st_size > 0:
                enqueue_copy(b_src, mod_root / "blush" / b_fname)
                blush_count += 1

            rb_src = cute_cache_root / "ribbon_blush" / rb_fname
            if rb_src.is_file() and rb_src.stat().st_size > 0:
                enqueue_copy(rb_src, mod_root / "ribbon_blush" / b_fname)
                ribbon_blush_count += 1

    ribbon_cache_root = mods_path / "ribbon" / "cache"
    ribbon_mf_path = ribbon_cache_root / "manifest.json"
    ribbon_count = 0
    if ribbon_mf_path.is_file():
        rmf = json.loads(ribbon_mf_path.read_text(encoding="utf-8"))
        records = rmf.get("records") or {}
        used_names = set(standing_map.values())
        next_fallback_idx = len(used_names)
        for logical_path, rec in sorted(records.items()):
            rel_cache = rec.get("cache_rel_path") if isinstance(rec, dict) else None
            if not rel_cache:
                continue
            src = ribbon_cache_root / rel_cache
            if not src.is_file() or src.stat().st_size <= 0:
                continue
            norm = _norm_logical_path(logical_path)
            ext = src.suffix.lower() or ".png"
            # blush_manifest에 이미 등록된 통일 파일명(`0000.png`)이 있으면 그대로 공유!
            ascii_name = standing_map.get(norm)
            if not ascii_name:
                while f"{next_fallback_idx:04d}{ext}" in used_names:
                    next_fallback_idx += 1
                ascii_name = f"{next_fallback_idx:04d}{ext}"
                used_names.add(ascii_name)
                standing_map[norm] = ascii_name
            enqueue_copy(src, mod_root / "ribbon" / ascii_name)
            ribbon_count += 1

    # 3) 귀염 스프라이트 (파티클 · 하트 커서 · 카오모지 마스코트 18종+ 및 폴백) -> `Asset/mod/cute/`
    cute_sprites_dir = cute_cache_root / "sprites"
    cute_sprites_count = 0
    if cute_sprites_dir.is_dir():
        for sp in sorted(cute_sprites_dir.iterdir()):
            if sp.is_file() and sp.suffix.lower() == ".png" and sp.stat().st_size > 0 and _is_ascii(sp.name):
                enqueue_copy(sp, mod_root / "cute" / sp.name)
                cute_sprites_count += 1

    # 4) 화자 미니 심볼 25종 + 경량 매핑 -> `Asset/mod/symbols/`
    compact_symbols, symbol_pngs = _load_compact_symbols(cute_cache_root)
    symbols_count = 0
    for sp in symbol_pngs:
        if _is_ascii(sp.name):
            enqueue_copy(sp, mod_root / "symbols" / sp.name)
            symbols_count += 1

    # 5) 귀염/공포순화 오디오 6종 MP3 + 경량 매핑 -> `Asset/mod/audio/`
    compact_audio, audio_mp3s = _load_compact_audio(cute_cache_root)
    audio_count = 0
    for ap in audio_mp3s:
        if _is_ascii(ap.name):
            enqueue_copy(ap, mod_root / "audio" / ap.name)
            audio_count += 1

    # 6) 구운 글꼴 묶음과 설정 창 견본 그림 -> `Asset/mod/fonts/<이름표>/` · `Asset/mod/preview/`
    fonts = _load_fonts(mods_path / "assets" / "fonts")
    for font_id, files in fonts.items():
        for fp in files:
            enqueue_copy(fp, mod_root / "fonts" / font_id / fp.relative_to(mods_path / "assets" / "fonts" / font_id))
    preview_dir = mods_path / "assets" / "preview"
    for fp in sorted(preview_dir.glob("*.png")) if preview_dir.is_dir() else []:
        enqueue_copy(fp, mod_root / "preview" / fp.name)

    # 이 PC 에 재료가 없어도(한패만 새 판으로 오른 경우) 전에 깔아 둔 그림이 게임 폴더에 있으면 이어 써요
    old_index = _read_old_index(mod_root)
    standing_map = standing_map or old_index.get("standing") or {}
    eyes_map = eyes_map or old_index.get("eyes") or {}
    skin_map = skin_map or old_index.get("skin") or {}
    compact_symbols = compact_symbols or old_index.get("symbols")
    compact_audio = compact_audio or old_index.get("audio")

    # 설정 창이 「재료가 있는 것」 을 가리는 목록. 항목의 needs 와 같은 이름이에요
    have: set[str] = set(_dirs_on_disk(mod_root)) if old_index else set()
    for _src, dst in copy_plan:
        parts = dst.relative_to(mod_root).parts
        have.add("/".join(parts[:2]) if parts[0] == "fonts" else parts[0])

    # 7) 증분 복사 실행
    copied = 0
    skipped = 0
    total_bytes = 0
    for src, dst in copy_plan:
        sz = src.stat().st_size
        total_bytes += sz
        if dry_run:
            if dst.is_file() and dst.stat().st_size == sz:
                skipped += 1
            else:
                copied += 1
            continue
        if _same_file_fast(src, dst):
            skipped += 1
        else:
            _atomic_copy2(src, dst)
            copied += 1

    # 8) 초경량 `compact_index` (`standing` 단일 공유 맵!) & `Asset/mod/mod-index.json`
    compact_index: dict[str, Any] = {
        "v": 2,
        "standing": standing_map,
        "eyes": eyes_map,
        "skin": skin_map,
        "symbols": compact_symbols,
        "audio": compact_audio,
        "have": sorted(have),
    }
    index_path = mod_root / "mod-index.json"
    if not dry_run:
        index_payload = {
            **compact_index,
            "generated_at_utc": _utc_now(),
            "skin_themes": skin_themes_found,
            "counts": {
                "standing": len(standing_map),
                "ribbon": ribbon_count,
                "blush": blush_count,
                "ribbon_blush": ribbon_blush_count,
                "eyes": len(eyes_map),
                "skin": len(skin_map),
                "cute_sprites": cute_sprites_count,
                "symbols": symbols_count,
                "audio": audio_count,
                "fonts": len(fonts),
            },
        }
        # 내용이 같으면 만든 시각도 그대로 둬요. 다시 깔아도 파일이 안 바뀌어요
        if {**old_index, "generated_at_utc": ""} == {**index_payload, "generated_at_utc": ""}:
            index_payload["generated_at_utc"] = old_index["generated_at_utc"]
        _atomic_write_bytes(
            index_path,
            (json.dumps(index_payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        )

    return {
        "dry_run": dry_run,
        "mod_root": str(mod_root),
        "index_path": str(index_path),
        "skin_themes": skin_themes_found,
        "standing_count": len(standing_map),
        "ribbon_count": ribbon_count,
        "blush_count": blush_count,
        "ribbon_blush_count": ribbon_blush_count,
        "eyes_count": len(eyes_map),
        "skin_count": len(skin_map),
        "cute_sprites_count": cute_sprites_count,
        "symbols_count": symbols_count,
        "audio_count": audio_count,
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
) -> str:
    """`base_js` 말미에 런타임(`runtime/*.js`)을 idempotent(중복 적용 시 교체)하게 주입합니다."""
    clean_base = strip_mod_runtime(base_js)
    rt_src = runtime_js if runtime_js is not None else settings.load_runtime_js()

    cfg_json = json.dumps(_sanitize_default_cfg(default_cfg), ensure_ascii=False, separators=(",", ":"))
    idx_obj = (
        mod_index
        if mod_index is not None
        else {"v": 2, "standing": {}, "eyes": {}, "skin": {}, "symbols": None, "audio": None, "have": []}
    )
    idx_json = json.dumps(idx_obj, ensure_ascii=False, separators=(",", ":"))

    if DEFAULTS_PLACEHOLDER in rt_src:
        rt_src = rt_src.replace(DEFAULTS_PLACEHOLDER, cfg_json, 1)
    if INDEX_PLACEHOLDER in rt_src:
        rt_src = rt_src.replace(INDEX_PLACEHOLDER, idx_json, 1)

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
) -> dict[str, Any]:
    """인게임 모드 설정 UI·귀염 5종·런타임 훅을 `engine.cg`와 `bitmap.cmgl`에 안전하게 설치합니다."""
    touqi_path = Path(touqi_dir)
    steam_path = Path(steam_dir)
    mods_path = Path(mods_dir)
    backup_path = Path(backup_dir)

    engine_path = steam_path / "Asset" / "script" / "engine.cg"
    config_path = steam_path / "Asset" / "config.bin"
    bitmap_path = steam_path / "Asset" / "shader" / "bitmap.cmgl"

    if not engine_path.is_file():
        raise FileNotFoundError(f"대상 engine.cg를 찾을 수 없습니다: {engine_path}")

    if not dry_run:
        _check_touqi_not_running()

    bk_info = _ensure_ingame_backups(touqi_path, steam_path, backup_path, dry_run=dry_run)
    assets_info = deploy_loose_assets(touqi_path, steam_path, mods_path, dry_run=dry_run)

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
                "standing_count": assets_info["standing_count"],
                "ribbon_count": assets_info["ribbon_count"],
                "blush_count": assets_info["blush_count"],
                "ribbon_blush_count": assets_info["ribbon_blush_count"],
                "eyes_count": assets_info["eyes_count"],
                "skin_count": assets_info["skin_count"],
                "cute_sprites_count": assets_info["cute_sprites_count"],
                "symbols_count": assets_info["symbols_count"],
                "audio_count": assets_info["audio_count"],
                "planned_files": assets_info["planned_files"],
            },
        }
        _atomic_write_bytes(
            backup_path / "ingame" / "install-state.json",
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
