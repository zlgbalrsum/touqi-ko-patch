"""《두칠(頭七)》 글자 외곽선 · 공포 셰이더 완화 패처.

- `normal.cmgl`: 원작 그대로예요. 옛 판이 깔아 둔 것만 지문으로 알아보고 되돌려요(`old_normal_theme`).
- `bitmap.cmgl`: 한패 v1.1.2 `$26` 감지(`atlasSize.x == 1014 && atlasSize.y % 26 == 0`) 기반
  외곽선 `standard`/`strong` 강도 지원.
- `effect/{glitch,shake,palpitation,drug,gray}.cmgl`: `off` / `soft` / `zero` 공포 연출 완화.
- `verify_all_shader_variants(steam_dir)`: 게임 내장 `shaderc_shared.dll`로 모든 GLSL 330 조합
  실제 SPIR-V 컴파일 무결성 검증.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import ctypes
import hashlib
import json
import stat
import subprocess
from pathlib import Path
from typing import Any

_MODS_ROOT = str(Path(__file__).resolve().parent.parent)
if _MODS_ROOT not in sys.path:
    sys.path.insert(0, _MODS_ROOT)

from safe_io import atomic_write_bytes as _atomic_write_bytes  # noqa: E402

HORROR_CALM_LEVELS = ("off", "soft", "zero")
TEXT_OUTLINE_MODES = ("off", "standard", "strong")

MANAGED_SHADERS = (
    "normal.cmgl",
    "bitmap.cmgl",
    "effect/glitch.cmgl",
    "effect/shake.cmgl",
    "effect/palpitation.cmgl",
    "effect/drug.cmgl",
    "effect/gray.cmgl",
)

EFFECT_SHADERS = (
    "effect/glitch.cmgl",
    "effect/shake.cmgl",
    "effect/palpitation.cmgl",
    "effect/drug.cmgl",
    "effect/gray.cmgl",
)

# touqi/tools/patch_bitmap_shader.py 검증 상수 (순정 원본 & 한패 v1.1.2)
BITMAP_ORIGINAL_SIZE = 254
BITMAP_ORIGINAL_SHA256 = "9b7b66269121d131b39f7053b77ba1ca0898e38ab9f73270bf0e6d57459f6318"
BITMAP_V112_SIZE = 1135
BITMAP_V112_SHA256 = "a26a719f5ea45b462329dcc9c9ff6c1eee5c5fe06e7e9d6c22fec2a7600225f5"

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

BITMAP_V112_OUTLINE_BODY = b"""\
    vec2 uv = vTextureCoordinates;
    float ink = texture(tex, uv).a;
    float coverage = ink;
    ivec2 atlasSize = textureSize(tex, 0);
    float luma = dot(baseColor.rgb, vec3(0.299, 0.587, 0.114));
    if (atlasSize.x == 1014 && atlasSize.y >= 26 && (atlasSize.y % 26) == 0 && luma >= 0.74 && ink < 1.0)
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
        coverage += (1.0 - ink) * edge * 0.88;
    }
    float weight = coverage > ink ? ink / coverage : 1.0;
    gl_FragColor = vec4(baseColor.rgb * weight, baseColor.a * coverage);
"""

# 옛 판(v1.4.x 까지)의 세 스킨이 깔던 `normal.cmgl` 의 지문. 이제 만들지 않지만, 남아 있으면 원작이 아니라고 알아봐야 해요
OLD_NORMAL_SHA256: dict[str, str] = {
    "20d8674a23163813697703e57b37eb29223d14be58c7a2af95945ccff9b50218": "princess",
    "1f7f9c3ef1779ae7bbc1d32a9d489bf92b1fede98544d14ac39ad8684f5c1fa2": "daylight",
    "614250d31bd41d744e9b189e93a8dad53ae664c4266490c68d80bab1c3b6ae9f": "pastel",
}


def sha256_bytes(data: bytes | bytearray | memoryview) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_regular_nonlink(path: Path, max_size: int = 262144) -> bool:
    try:
        st = path.lstat()
    except OSError:
        return False
    if not stat.S_ISREG(st.st_mode):
        return False
    attrs = getattr(st, "st_file_attributes", 0)
    reparse = getattr(st, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    if reparse and (attrs & reparse):
        return False
    return 0 <= st.st_size <= max_size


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


# ---------------------------------------------------------------------------
# Shader source builders
# ---------------------------------------------------------------------------


def old_normal_theme(data: bytes) -> str | None:
    """`normal.cmgl` 이 옛 판의 스킨이 깔아 둔 것이면 그 스킨의 이름표."""
    return OLD_NORMAL_SHA256.get(sha256_bytes(data))


def build_v112_bitmap_shader(orig_bitmap_bytes: bytes) -> bytes:
    """순정 원본 `bitmap.cmgl`(254B)에서 한패 v1.1.2 외곽선 버전을 정확히 생성합니다."""
    if len(orig_bitmap_bytes) != BITMAP_ORIGINAL_SIZE or sha256_bytes(orig_bitmap_bytes) != BITMAP_ORIGINAL_SHA256:
        raise ValueError("bitmap.cmgl 순정 원본(254B) SHA-256 검증에 실패했습니다.")
    lines = orig_bitmap_bytes.splitlines(keepends=True)
    lines[-2] = BITMAP_V112_OUTLINE_BODY.replace(b"\n", b"\r\n")
    patched = b"".join(lines)
    if len(patched) != BITMAP_V112_SIZE or sha256_bytes(patched) != BITMAP_V112_SHA256:
        raise RuntimeError("한패 v1.1.2 bitmap.cmgl 재생성 SHA-256 불일치")
    return patched


def build_bitmap_shader(orig_bitmap_bytes: bytes, text_outline: str = "standard") -> bytes:
    """외곽선 강도에 따른 `bitmap.cmgl` 바이트를 생성합니다."""
    if text_outline not in TEXT_OUTLINE_MODES:
        raise ValueError(f"지원하지 않는 외곽선 모드입니다: {text_outline}")

    if text_outline == "off":
        return orig_bitmap_bytes

    if text_outline == "standard":
        if len(orig_bitmap_bytes) == BITMAP_ORIGINAL_SIZE and sha256_bytes(orig_bitmap_bytes) == BITMAP_ORIGINAL_SHA256:
            return build_v112_bitmap_shader(orig_bitmap_bytes)

    if text_outline == "strong":
        edge_strength = "0.96"
        extra_taps = """
        float edge2 = 0.0;
        vec2 card[4] = vec2[4](vec2(-2.0, 0.0), vec2(2.0, 0.0), vec2(0.0, -2.0), vec2(0.0, 2.0));
        for (int i = 0; i < 4; ++i)
        {
            vec2 tap2 = clamp(pixel + card[i], cell + 0.5, cell + 25.5);
            edge2 = max(edge2, textureLod(tex, tap2 / vec2(atlasSize), 0.0).a);
        }
        edge = max(edge, edge2 * 0.45);"""
    else:
        edge_strength = "0.88"
        extra_taps = ""

    src = f"""#include "vertex.cmgl"

#type fragment
#version 330 core
varying vec2 vTextureCoordinates;
uniform vec4 baseColor;
uniform sampler2D tex;
void main()
{{
    vec2 uv = vTextureCoordinates;
    float ink = texture(tex, uv).a;
    float coverage = ink;
    ivec2 atlasSize = textureSize(tex, 0);
    float luma = dot(baseColor.rgb, vec3(0.299, 0.587, 0.114));
    if (atlasSize.x == 1014 && atlasSize.y >= 26 && (atlasSize.y % 26) == 0 && luma >= 0.74 && ink < 1.0)
    {{
        vec2 pixel = clamp(uv * vec2(atlasSize), vec2(0.0), vec2(atlasSize) - 0.001);
        vec2 cell = floor(pixel / 26.0) * 26.0;
        float edge = 0.0;
        for (int y = -1; y <= 1; ++y)
        for (int x = -1; x <= 1; ++x)
        {{
            if (x == 0 && y == 0) continue;
            vec2 tap = clamp(pixel + vec2(x, y), cell + 0.5, cell + 25.5);
            edge = max(edge, textureLod(tex, tap / vec2(atlasSize), 0.0).a);
        }}{extra_taps}
        coverage += (1.0 - ink) * edge * {edge_strength};
    }}
    float weight = coverage > ink ? ink / coverage : 1.0;
    vec3 outlineColor = vec3(0.0000, 0.0000, 0.0000);
    vec3 finalRgb = mix(outlineColor, baseColor.rgb, weight);
    gl_FragColor = vec4(finalRgb, baseColor.a * coverage);
}}"""
    return _to_crlf(src)


def build_effect_shader(rel_name: str, orig_bytes: bytes, horror_calm: str) -> bytes:
    """`effect/*.cmgl` 공포 셰이더 완화 버전을 생성합니다."""
    if horror_calm not in HORROR_CALM_LEVELS:
        raise ValueError(f"지원하지 않는 horror_calm 단계입니다: {horror_calm}")
    if horror_calm == "off":
        return orig_bytes

    if rel_name == "effect/glitch.cmgl":
        if horror_calm == "zero":
            src = """#include "vertex.cmgl"

#type fragment
#version 330 core
precision highp float;
uniform sampler2D uTextureUnit;
varying vec2 vTextureCoordinates;
uniform vec3 param;
uniform float alpha;

void main(void)
{
    float unusedP = param.x * 0.0;
    vec4 clean = texture2D(uTextureUnit, vTextureCoordinates);
    gl_FragColor = clean * (alpha + unusedP);
}"""
            return _to_crlf(src)
        # soft (~28%)
        src = """#include "vertex.cmgl"

#type fragment
#version 330 core
precision highp float;
uniform sampler2D uTextureUnit;
varying vec2 vTextureCoordinates;
uniform vec3 param;
uniform float alpha;
const float PI = 3.1415926;
float rand(float n)
{
    return fract(sin(n) * 43758.5453123);
}

void main(void)
{
    float duration = max(param.y, 0.001);
    float maxJitter = param.z * 0.28;
    float colorROffset = 0.0028;
    float colorBOffset = -0.0068;
    float time = mod(param.x, duration * 2.0);
    float amplitude = abs(sin(time * (PI / duration)));
    float jitter = rand(vTextureCoordinates.y) * 2.0 - 1.0;
    bool needOffset = abs(jitter) < maxJitter * amplitude;
    float textureX = vTextureCoordinates.x + (needOffset ? jitter * 0.28 : (jitter * amplitude * 0.0018));
    vec2 textureCoords = clamp(vec2(textureX, vTextureCoordinates.y), vec2(0.0), vec2(1.0));
    vec4 clean = texture2D(uTextureUnit, vTextureCoordinates);
    vec4 mask = texture2D(uTextureUnit, textureCoords);
    vec4 maskR = texture2D(uTextureUnit, clamp(textureCoords + vec2(colorROffset * amplitude, 0.0), vec2(0.0), vec2(1.0)));
    vec4 maskB = texture2D(uTextureUnit, clamp(textureCoords + vec2(colorBOffset * amplitude, 0.0), vec2(0.0), vec2(1.0)));
    vec4 glitched = vec4(maskR.r, mask.g, maskB.b, mask.a);
    gl_FragColor = mix(clean, glitched, 0.30) * alpha;
}"""
        return _to_crlf(src)

    if rel_name == "effect/shake.cmgl":
        if horror_calm == "zero":
            src = """#include "vertex.cmgl"

#type fragment
#version 330 core
precision highp float;
uniform sampler2D uTextureUnit;
varying vec2 vTextureCoordinates;
uniform float param;
void main()
{
    float unusedP = param * 0.0;
    vec4 clean = texture2D(uTextureUnit, vTextureCoordinates + vec2(unusedP, 0.0));
    gl_FragColor = clean;
}"""
            return _to_crlf(src)
        # soft (~27%)
        src = """#include "vertex.cmgl"

#type fragment
#version 330 core
precision highp float;
uniform sampler2D uTextureUnit;
varying vec2 vTextureCoordinates;
uniform float param;
void main()
{
    float duration = 0.7;
    float maxScale = 1.028;
    float offset = 0.0055;
    float progress = mod(param, duration) / duration;
    vec2 offsetCoords = vec2(offset, offset) * progress;
    float scale = 1.0 + (maxScale - 1.0) * progress;
    vec2 scaleCoords = vec2(0.5, 0.5) + (vTextureCoordinates - vec2(0.5, 0.5)) / scale;
    vec4 maskR = texture2D(uTextureUnit, clamp(scaleCoords + offsetCoords, vec2(0.0), vec2(1.0)));
    vec4 maskB = texture2D(uTextureUnit, clamp(scaleCoords - offsetCoords, vec2(0.0), vec2(1.0)));
    vec4 mask = texture2D(uTextureUnit, clamp(scaleCoords, vec2(0.0), vec2(1.0)));
    gl_FragColor = vec4(maskR.r, maskB.g, mask.b, mask.a);
}"""
        return _to_crlf(src)

    if rel_name == "effect/palpitation.cmgl":
        if horror_calm == "zero":
            src = """#include "vertex.cmgl"

#type fragment
#version 330 core
precision highp float;
uniform sampler2D uTextureUnit;
varying vec2 vTextureCoordinates;
uniform vec3 param;
uniform float alpha;
void main(void)
{
    float unusedP = param.x * 0.0;
    vec4 mask = texture2D(uTextureUnit, vTextureCoordinates);
    gl_FragColor = mask * (alpha + unusedP);
}"""
            return _to_crlf(src)
        # soft (~28%)
        src = """#include "vertex.cmgl"

#type fragment
#version 330 core
precision highp float;
uniform sampler2D uTextureUnit;
varying vec2 vTextureCoordinates;
uniform vec3 param;
uniform float alpha;
void main(void)
{
    float maxAlpha = 0.28;
    float denom = max(param.y, 0.001);
    float progress = mod(param.x, denom) / denom;
    float mixAlpha = maxAlpha * (1.0 - progress);
    float scale = 1.0 + (param.z - 1.0) * 0.28 * progress;
    vec2 weakCoords = vec2(0.5, 0.5) + (vTextureCoordinates - vec2(0.5, 0.5)) / max(scale, 0.5);
    vec4 weakMask = texture2D(uTextureUnit, clamp(weakCoords, vec2(0.0), vec2(1.0)));
    vec4 mask = texture2D(uTextureUnit, vTextureCoordinates);
    vec4 base = mask * (1.0 - mixAlpha) + weakMask * mixAlpha;
    gl_FragColor = base * alpha;
}"""
        return _to_crlf(src)

    if rel_name == "effect/drug.cmgl":
        if horror_calm == "zero":
            src = """#include "vertex.cmgl"

#type fragment
#version 330 core
precision highp float;
uniform sampler2D uTextureUnit;
varying vec2 vTextureCoordinates;
uniform float param;
void main(void)
{
    float unusedP = param * 0.0;
    vec4 mask = texture2D(uTextureUnit, vTextureCoordinates + vec2(unusedP, 0.0));
    gl_FragColor = mask;
}"""
            return _to_crlf(src)
        # soft (~28%, 붉은 잔상 완화)
        src = """#include "vertex.cmgl"

#type fragment
#version 330 core
precision highp float;
uniform sampler2D uTextureUnit;
varying vec2 vTextureCoordinates;
uniform float param;
const float PI = 3.1415926;
const float duration = 2.0;
vec4 getMask(float time, vec2 textureCoords, float padding)
{
    vec2 translation = vec2(sin(time * (PI * 2.0 / duration)), cos(time * (PI * 2.0 / duration)));
    vec2 translationTextureCoords = clamp(textureCoords + padding * translation, vec2(0.0), vec2(1.0));
    return texture2D(uTextureUnit, translationTextureCoords);
}

float maskAlphaProgress(float currentTime, float hideTime, float startTime)
{
    float time = mod(duration + currentTime - startTime, duration);
    return min(time, hideTime);
}

void main(void)
{
    float time = mod(param, duration);
    float scale = 1.055;
    float padding = 0.5 * (1.0 - 1.0 / scale);
    vec2 textureCoords = vec2(0.5, 0.5) + (vTextureCoordinates - vec2(0.5, 0.5)) / scale;
    float hideTime = 0.75;
    const float timeGap = 0.25;
    float maxAlphaR = 0.12;
    float maxAlphaG = 0.07;
    float maxAlphaB = 0.09;
    vec4 mask = getMask(time, textureCoords, padding);
    float alphaR = 1.0;
    float alphaG = 1.0;
    float alphaB = 1.0;
    vec4 resultMask = vec4(0.0, 0.0, 0.0, 0.0);
    for (float f = 0.0; f < duration; f += timeGap)
    {
        vec4 tmpMask = getMask(f, textureCoords, padding);
        float factor = 1.0 - maskAlphaProgress(time, hideTime, f) / hideTime;
        float tmpAlphaR = maxAlphaR * factor;
        float tmpAlphaG = maxAlphaG * factor;
        float tmpAlphaB = maxAlphaB * factor;
        resultMask += vec4(tmpMask.r * tmpAlphaR, tmpMask.g * tmpAlphaG, tmpMask.b * tmpAlphaB, 0.0);
        alphaR -= tmpAlphaR;
        alphaG -= tmpAlphaG;
        alphaB -= tmpAlphaB;
    }
    resultMask += vec4(mask.r * alphaR, mask.g * alphaG, mask.b * alphaB, mask.a);
    vec4 clean = texture2D(uTextureUnit, vTextureCoordinates);
    gl_FragColor = mix(clean, resultMask, 0.30);
}"""
        return _to_crlf(src)

    if rel_name == "effect/gray.cmgl":
        if horror_calm == "zero":
            # 부드러운 세피아/로즈 틴트 15%만
            src = """#include "vertex.cmgl"

#type fragment
#version 330 core
precision mediump float;
uniform sampler2D uTextureUnit;
varying vec2 vTextureCoordinates;
const highp vec3 W = vec3(0.2125, 0.7154, 0.0721);

void main()
{
    vec4 color = texture2D(uTextureUnit, vTextureCoordinates);
    float grayValue = dot(color.rgb, W);
    vec3 warmTint = clamp(vec3(grayValue * 1.08, grayValue * 0.96, grayValue * 0.94), 0.0, 1.0);
    gl_FragColor = vec4(mix(color.rgb, warmTint, 0.15), color.a);
}"""
            return _to_crlf(src)
        # soft: 원색 65% 보존
        src = """#include "vertex.cmgl"

#type fragment
#version 330 core
precision mediump float;
uniform sampler2D uTextureUnit;
varying vec2 vTextureCoordinates;
const highp vec3 W = vec3(0.2125, 0.7154, 0.0721);

void main()
{
    vec4 color = texture2D(uTextureUnit, vTextureCoordinates);
    float grayValue = dot(color.rgb, W);
    gl_FragColor = vec4(mix(color.rgb, vec3(grayValue), 0.35), color.a);
}"""
        return _to_crlf(src)

    raise ValueError(f"알 수 없는 이펙트 셰이더입니다: {rel_name}")


# ---------------------------------------------------------------------------
# Backup & Apply / Restore
# ---------------------------------------------------------------------------


def _find_original_bitmap_bytes(
    steam_dir: Path,
    backup_dir: Path,
    extra_candidates: tuple[Path, ...] = (),
) -> tuple[bytes, bool]:
    """순정 254B `bitmap.cmgl` 원본 바이트를 확보합니다.

    반환: (original_254_bytes, was_v112_patched_in_steam)
    """
    cur_path = steam_dir / "Asset" / "shader" / "bitmap.cmgl"
    cur_bytes = cur_path.read_bytes() if _is_regular_nonlink(cur_path) else b""
    was_v112 = len(cur_bytes) == BITMAP_V112_SIZE and sha256_bytes(cur_bytes) == BITMAP_V112_SHA256

    if len(cur_bytes) == BITMAP_ORIGINAL_SIZE and sha256_bytes(cur_bytes) == BITMAP_ORIGINAL_SHA256:
        return cur_bytes, False

    candidates = [
        backup_dir / "original" / "shader" / "bitmap.cmgl",
        backup_dir / "original" / "bitmap.cmgl",
        backup_dir / "bitmap.cmgl",
        steam_dir / "bitmap.cmgl.touqi-ko.bak",
        *extra_candidates,
    ]
    for cand in candidates:
        if _is_regular_nonlink(cand):
            data = cand.read_bytes()
            if len(data) == BITMAP_ORIGINAL_SIZE and sha256_bytes(data) == BITMAP_ORIGINAL_SHA256:
                return data, was_v112

    # 표준 순정 254B 바이트 SHA-256 자체 검증 폴백
    if len(BITMAP_ORIGINAL_CANONICAL) == BITMAP_ORIGINAL_SIZE and sha256_bytes(BITMAP_ORIGINAL_CANONICAL) == BITMAP_ORIGINAL_SHA256:
        return BITMAP_ORIGINAL_CANONICAL, was_v112
    raise RuntimeError("bitmap.cmgl 순정 원본(254B)을 확보할 수 없습니다.")


def ensure_shader_backups(steam_dir: Path, backup_dir: Path) -> dict[str, Any]:
    """최초 1회 원본 셰이더를 `backup_dir/original/shader/`에 백업하고 SHA-256 매니페스트를 기록합니다."""
    shader_root = steam_dir / "Asset" / "shader"
    bk_shader_root = backup_dir / "original" / "shader"
    manifest_path = bk_shader_root / "manifest.json"

    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        # 기존 백업 무결성 재확인
        files_meta = manifest.get("files", {})
        all_ok = True
        for rel in MANAGED_SHADERS:
            bp = bk_shader_root / rel
            if rel not in files_meta or not _is_regular_nonlink(bp):
                all_ok = False
                break
            if sha256_file(bp) != files_meta[rel]["sha256"]:
                raise ValueError(f"백업 셰이더 SHA-256 손상 감지: {bp}")
        if all_ok:
            return manifest

    bk_shader_root.mkdir(parents=True, exist_ok=True)
    files_meta: dict[str, dict[str, Any]] = {}
    pre_had_v112_bitmap = False

    for rel in MANAGED_SHADERS:
        src = shader_root / rel
        dst = bk_shader_root / rel
        if not _is_regular_nonlink(src):
            raise FileNotFoundError(f"게임 셰이더 파일을 찾을 수 없습니다: {src}")

        if rel == "bitmap.cmgl":
            orig_bytes, was_v112 = _find_original_bitmap_bytes(steam_dir, backup_dir)
            pre_had_v112_bitmap = was_v112
            if not dst.is_file():
                _atomic_write_bytes(dst, orig_bytes)
            data = dst.read_bytes()
        else:
            if not dst.is_file():
                _atomic_write_bytes(dst, src.read_bytes())
            data = dst.read_bytes()

        files_meta[rel] = {
            "size": len(data),
            "sha256": sha256_bytes(data),
        }

    manifest = {
        "schema_version": 1,
        "pre_had_v112_bitmap": pre_had_v112_bitmap,
        "files": files_meta,
    }
    _atomic_write_bytes(manifest_path, (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return manifest


def apply_shaders(
    steam_dir: str | Path,
    backup_dir: str | Path,
    horror_calm: str = "off",
    text_outline: str = "standard",
) -> dict[str, Any]:
    """글자 외곽선, 공포 셰이더 완화를 `steam_dir/Asset/shader`에 적용합니다."""
    if horror_calm not in HORROR_CALM_LEVELS:
        raise ValueError(f"지원하지 않는 horror_calm 단계입니다: {horror_calm}")
    if text_outline not in TEXT_OUTLINE_MODES:
        raise ValueError(f"지원하지 않는 text_outline 모드입니다: {text_outline}")

    steam_path = Path(steam_dir)
    backup_path = Path(backup_dir)
    shader_root = steam_path / "Asset" / "shader"
    bk_shader_root = backup_path / "original" / "shader"

    _check_touqi_not_running()
    manifest = ensure_shader_backups(steam_path, backup_path)

    applied: dict[str, dict[str, Any]] = {}
    for rel in MANAGED_SHADERS:
        orig_bytes = (bk_shader_root / rel).read_bytes()
        if rel == "normal.cmgl":
            new_bytes = orig_bytes
        elif rel == "bitmap.cmgl":
            new_bytes = build_bitmap_shader(orig_bytes, text_outline)
        else:
            new_bytes = build_effect_shader(rel, orig_bytes, horror_calm)

        dst = shader_root / rel
        _atomic_write_bytes(dst, new_bytes)
        applied[rel] = {
            "size": len(new_bytes),
            "sha256": sha256_bytes(new_bytes),
            "modified": new_bytes != orig_bytes,
        }

    return {
        "horror_calm": horror_calm,
        "text_outline": text_outline,
        "backup_dir": str(bk_shader_root),
        "pre_had_v112_bitmap": manifest.get("pre_had_v112_bitmap", False),
        "shaders": applied,
    }


def restore_shaders(
    steam_dir: str | Path,
    backup_dir: str | Path,
    keep_v112_bitmap: bool = False,
) -> dict[str, Any]:
    """백업된 원본 셰이더를 100% 원복합니다(`keep_v112_bitmap=True` 시 한패 v1.1.2 외곽선 유지)."""
    steam_path = Path(steam_dir)
    backup_path = Path(backup_dir)
    shader_root = steam_path / "Asset" / "shader"
    bk_shader_root = backup_path / "original" / "shader"
    manifest_path = bk_shader_root / "manifest.json"

    if not manifest_path.is_file():
        raise FileNotFoundError(f"셰이더 원본 백업 매니페스트가 없습니다: {manifest_path}")

    _check_touqi_not_running()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    files_meta = manifest.get("files", {})

    restored: dict[str, dict[str, Any]] = {}
    for rel in MANAGED_SHADERS:
        bp = bk_shader_root / rel
        if not _is_regular_nonlink(bp):
            raise FileNotFoundError(f"백업 셰이더 파일이 누락되었습니다: {bp}")
        orig_bytes = bp.read_bytes()
        expected_sha = files_meta.get(rel, {}).get("sha256")
        if expected_sha and sha256_bytes(orig_bytes) != expected_sha:
            raise ValueError(f"백업 셰이더 SHA-256 불일치: {rel}")

        if rel == "bitmap.cmgl" and keep_v112_bitmap:
            out_bytes = build_v112_bitmap_shader(orig_bytes)
            mode = "v1.1.2"
        else:
            out_bytes = orig_bytes
            mode = "original"

        dst = shader_root / rel
        _atomic_write_bytes(dst, out_bytes)
        restored[rel] = {
            "mode": mode,
            "size": len(out_bytes),
            "sha256": sha256_bytes(out_bytes),
        }

    return {
        "keep_v112_bitmap": keep_v112_bitmap,
        "restored_count": len(restored),
        "shaders": restored,
    }


# ---------------------------------------------------------------------------
# shaderc_shared.dll GLSL 330 SPIR-V Compiler Verification
# ---------------------------------------------------------------------------


class _ShadercCompiler:
    """Steam 게임 내장 `shaderc_shared.dll` ctypes 래퍼."""

    SHADERC_GLSL_VERTEX_SHADER = 0
    SHADERC_GLSL_FRAGMENT_SHADER = 1
    SHADERC_TARGET_ENV_OPENGL = 1

    def __init__(self, dll_path: Path) -> None:
        if not dll_path.is_file():
            raise FileNotFoundError(f"shaderc_shared.dll을 찾을 수 없습니다: {dll_path}")
        self._lib = ctypes.CDLL(str(dll_path))
        self._lib.shaderc_compiler_initialize.restype = ctypes.c_void_p
        self._lib.shaderc_compiler_release.argtypes = [ctypes.c_void_p]
        self._lib.shaderc_compile_options_initialize.restype = ctypes.c_void_p
        self._lib.shaderc_compile_options_release.argtypes = [ctypes.c_void_p]
        self._lib.shaderc_compile_options_set_target_env.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_uint32,
        ]
        self._lib.shaderc_compile_options_set_auto_map_locations.argtypes = [ctypes.c_void_p, ctypes.c_bool]
        self._lib.shaderc_compile_options_set_auto_bind_uniforms.argtypes = [ctypes.c_void_p, ctypes.c_bool]
        self._lib.shaderc_compile_into_spv.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_size_t,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_void_p,
        ]
        self._lib.shaderc_compile_into_spv.restype = ctypes.c_void_p
        self._lib.shaderc_result_get_compilation_status.argtypes = [ctypes.c_void_p]
        self._lib.shaderc_result_get_compilation_status.restype = ctypes.c_int
        self._lib.shaderc_result_get_error_message.argtypes = [ctypes.c_void_p]
        self._lib.shaderc_result_get_error_message.restype = ctypes.c_char_p
        self._lib.shaderc_result_get_length.argtypes = [ctypes.c_void_p]
        self._lib.shaderc_result_get_length.restype = ctypes.c_size_t
        self._lib.shaderc_result_release.argtypes = [ctypes.c_void_p]

        self._compiler = self._lib.shaderc_compiler_initialize()
        self._opts = self._lib.shaderc_compile_options_initialize()
        self._lib.shaderc_compile_options_set_target_env(self._opts, self.SHADERC_TARGET_ENV_OPENGL, 0)
        self._lib.shaderc_compile_options_set_auto_map_locations(self._opts, True)
        self._lib.shaderc_compile_options_set_auto_bind_uniforms(self._opts, True)

    def close(self) -> None:
        if getattr(self, "_opts", None):
            self._lib.shaderc_compile_options_release(self._opts)
            self._opts = None
        if getattr(self, "_compiler", None):
            self._lib.shaderc_compiler_release(self._compiler)
            self._compiler = None

    def __enter__(self) -> "_ShadercCompiler":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def compile_cmgl_fragment(self, name: str, cmgl_bytes: bytes) -> tuple[bool, int, str]:
        text = cmgl_bytes.decode("utf-8", errors="strict")
        marker = "#type fragment"
        idx = text.find(marker)
        if idx < 0:
            return False, 0, "missing #type fragment marker"
        frag = text[idx + len(marker) :].lstrip()
        if "#version 330 core" not in frag:
            return False, 0, "missing #version 330 core directive"
        # 두칠 엔진의 OpenGL 330 호환 키워드(varying, texture2D, gl_FragColor)를 GLSL 330 core로 매핑해 문법/타입 검증
        shim = (
            "#version 330 core\n"
            "#define varying in\n"
            "#define texture2D texture\n"
            "out vec4 _cmgl_fragColor;\n"
            "#define gl_FragColor _cmgl_fragColor\n"
        )
        core_src = frag.replace("#version 330 core", shim, 1).encode("utf-8")
        res = self._lib.shaderc_compile_into_spv(
            self._compiler,
            core_src,
            len(core_src),
            self.SHADERC_GLSL_FRAGMENT_SHADER,
            name.encode("utf-8"),
            b"main",
            self._opts,
        )
        try:
            status = int(self._lib.shaderc_result_get_compilation_status(res))
            spv_len = int(self._lib.shaderc_result_get_length(res))
            err = self._lib.shaderc_result_get_error_message(res).decode("utf-8", errors="replace").strip()
            return status == 0 and spv_len > 0, spv_len, err
        finally:
            self._lib.shaderc_result_release(res)

    def compile_cmgl_vertex(self, name: str, cmgl_bytes: bytes) -> tuple[bool, int, str]:
        text = cmgl_bytes.decode("utf-8", errors="strict")
        marker = "#type vertex"
        idx = text.find(marker)
        if idx < 0:
            return False, 0, "missing #type vertex marker"
        vert = text[idx + len(marker) :].lstrip()
        shim = "#version 330 core\n#define varying out\n"
        core_src = vert.replace("#version 330 core", shim, 1).encode("utf-8")
        res = self._lib.shaderc_compile_into_spv(
            self._compiler,
            core_src,
            len(core_src),
            self.SHADERC_GLSL_VERTEX_SHADER,
            name.encode("utf-8"),
            b"main",
            self._opts,
        )
        try:
            status = int(self._lib.shaderc_result_get_compilation_status(res))
            spv_len = int(self._lib.shaderc_result_get_length(res))
            err = self._lib.shaderc_result_get_error_message(res).decode("utf-8", errors="replace").strip()
            return status == 0 and spv_len > 0, spv_len, err
        finally:
            self._lib.shaderc_result_release(res)


def verify_all_shader_variants(steam_dir: str | Path) -> dict[str, Any]:
    """외곽선 × 공포 완화 셰이더 조합을 `shaderc_shared.dll`로 GLSL 330 컴파일 검증합니다."""
    steam_path = Path(steam_dir)
    shader_root = steam_path / "Asset" / "shader"
    dll_path = steam_path / "shaderc_shared.dll"

    orig_normal = (shader_root / "normal.cmgl").read_bytes()
    orig_bitmap = BITMAP_ORIGINAL_CANONICAL
    orig_vertex = (shader_root / "vertex.cmgl").read_bytes()
    orig_effects = {rel: (shader_root / rel).read_bytes() for rel in EFFECT_SHADERS}

    details: list[dict[str, Any]] = []
    errors: list[str] = []

    with _ShadercCompiler(dll_path) as compiler:
        # 0) 공통 vertex.cmgl 검증
        ok, spv_len, err = compiler.compile_cmgl_vertex("vertex.cmgl", orig_vertex)
        details.append({"shader": "vertex.cmgl", "variant": "base", "ok": ok, "spv_bytes": spv_len, "error": err})
        if not ok:
            errors.append(f"vertex.cmgl: {err}")

        # 1) normal.cmgl
        ok, spv_len, err = compiler.compile_cmgl_fragment("normal", orig_normal)
        details.append({"shader": "normal.cmgl", "variant": "original", "ok": ok, "spv_bytes": spv_len, "error": err})
        if not ok:
            errors.append(f"normal.cmgl: {err}")

        # 2) bitmap.cmgl × 3 outline modes
        for outline in TEXT_OUTLINE_MODES:
            src = build_bitmap_shader(orig_bitmap, outline)
            ok, spv_len, err = compiler.compile_cmgl_fragment(f"bitmap[{outline}]", src)
            details.append({"shader": "bitmap.cmgl", "variant": outline, "ok": ok, "spv_bytes": spv_len, "error": err})
            if not ok:
                errors.append(f"bitmap.cmgl[{outline}]: {err}")

        # 3) effect/*.cmgl × 3 horror_calm levels
        for rel in EFFECT_SHADERS:
            for calm in HORROR_CALM_LEVELS:
                src = build_effect_shader(rel, orig_effects[rel], calm)
                ok, spv_len, err = compiler.compile_cmgl_fragment(f"{rel}[{calm}]", src)
                details.append({"shader": rel, "variant": calm, "ok": ok, "spv_bytes": spv_len, "error": err})
                if not ok:
                    errors.append(f"{rel}[{calm}]: {err}")

    passed = sum(1 for d in details if d["ok"])
    failed = len(details) - passed
    return {
        "ok": failed == 0,
        "total": len(details),
        "passed": passed,
        "failed": failed,
        "errors": errors,
        "details": details,
    }
