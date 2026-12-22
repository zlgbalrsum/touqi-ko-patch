"""《두칠(頭七)》 Asset/shader/bitmap.cmgl 고휘도 $26 글자 외곽선 패처.

원리:
  원본 게임의 bitmap.cmgl 파일을 전혀 포함하지 않고, 사용자의 로컬 원본 파일
  SHA-256을 선검증한 뒤 main() 내부 출력 구문 한 줄만 8방향 1px 검정 외곽선
  GLSL 코드로 교체합니다.
  - 적용 대상: $26 비트맵 폰트 아틀라스(너비 1014, 높이 26의 배수) 중
    휘도(Rec.601 luma) >= 0.74인 밝은 글자(흰색·기본 연회색 192·밝은 노랑/금색)
  - 미적용 유지: $18 세이브/로드 폰트(1008x1008), 빨강·파랑·검정 등 저휘도 색상,
    알파 0 투명 글자, TTF(ttf.cmgl)

개인 경로를 하드코딩하지 않으며, 기본 경로는 스크립트 위치 기준 작업 폴더입니다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import os
import stat
import subprocess
import time
from pathlib import Path

DEFAULT_SHADER_REL = Path("Asset") / "shader" / "bitmap.cmgl"
LEGACY_OUTLINE_BACKUP_NAME = "bitmap.cmgl.touqi-ko.bak"

ORIGINAL_SIZE = 254
ORIGINAL_SHA256 = "9b7b66269121d131b39f7053b77ba1ca0898e38ab9f73270bf0e6d57459f6318"
PATCHED_SIZE = 1135
PATCHED_SHA256 = "a26a719f5ea45b462329dcc9c9ff6c1eee5c5fe06e7e9d6c22fec2a7600225f5"
LEGACY_OUTLINE_SHA256 = "26fd94d841147a3849bf88e970cb9fc64966cfafbe2168ec13ec0932e3e5226a"

OUTLINE_BODY = b"""\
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


def default_work_dir() -> Path:
    return Path(__file__).resolve().parent.parent


def sha256_bytes(data: bytes | bytearray | memoryview) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            buf = f.read(chunk_size)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def _is_regular_nonlink(path: Path, max_size: int = 65536) -> bool:
    try:
        st = path.lstat()
    except OSError:
        return False
    if not stat.S_ISREG(st.st_mode):
        return False
    attrs = getattr(st, "st_file_attributes", 0)
    reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    if reparse and (attrs & reparse):
        return False
    return 0 <= st.st_size <= max_size


def _assert_distinct_paths(a: Path, b: Path, label: str) -> None:
    na = os.path.normcase(os.path.realpath(a))
    nb = os.path.normcase(os.path.realpath(b))
    if na == nb or a.resolve() == b.resolve():
        raise ValueError(f"{label} 백업/출력 경로와 대상 경로가 같습니다(자기 덮어쓰기 차단).")


def _atomic_write_bytes(path: Path, data: bytes | bytearray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.tmp.{os.getpid()}.{time.time_ns()}"
    try:
        with tmp.open("wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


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
            raise RuntimeError("Touqi.exe가 현재 실행 중입니다. 게임을 완전히 종료한 뒤 다시 실행해 주세요.")
    except (OSError, subprocess.SubprocessError):
        pass


def apply_outline_in_memory(orig_data: bytes) -> bytes:
    """원본 bitmap.cmgl 바이트를 검증한 뒤 외곽선 패치 버전을 메모리에서 생성합니다."""
    if len(orig_data) != ORIGINAL_SIZE:
        raise ValueError(f"bitmap.cmgl 원본 크기 불일치: 실제 {len(orig_data):,} B != 예상 {ORIGINAL_SIZE:,} B")
    actual_sha = sha256_bytes(orig_data)
    if actual_sha != ORIGINAL_SHA256:
        raise ValueError(
            f"bitmap.cmgl 원본 SHA-256 불일치: 실제 {actual_sha[:16]}... != 예상 {ORIGINAL_SHA256[:16]}..."
        )
    lines = orig_data.splitlines(keepends=True)
    if len(lines) < 3 or not lines[-2].strip().startswith(b"gl_FragColor =") or lines[-1].strip() != b"}":
        raise ValueError("bitmap.cmgl 원본 구문 형식이 예상과 다릅니다.")
    lines[-2] = OUTLINE_BODY.replace(b"\n", b"\r\n")
    patched = b"".join(lines)
    if len(patched) != PATCHED_SIZE:
        raise RuntimeError(f"내부 오류: 패치 결과 크기 불일치 ({len(patched)} != {PATCHED_SIZE})")
    out_sha = sha256_bytes(patched)
    if out_sha != PATCHED_SHA256:
        raise ValueError(
            f"bitmap.cmgl 패치 후 SHA-256 불일치: 실제 {out_sha[:16]}... != 예상 {PATCHED_SHA256[:16]}..."
        )
    return patched


def verify_backup(backup_path: Path) -> None:
    """백업 bitmap.cmgl이 원본 크기·SHA-256과 일치하는지 검증합니다."""
    if not _is_regular_nonlink(backup_path):
        raise FileNotFoundError(f"유효한 bitmap.cmgl 원본 백업이 없습니다: {backup_path}")
    bsize = backup_path.stat().st_size
    if bsize != ORIGINAL_SIZE:
        raise ValueError(f"bitmap.cmgl 백업 크기 불일치: {bsize:,} B != {ORIGINAL_SIZE:,} B")
    bsha = sha256_file(backup_path)
    if bsha != ORIGINAL_SHA256:
        raise ValueError(
            f"bitmap.cmgl 백업 SHA-256 불일치: {bsha[:16]}... != {ORIGINAL_SHA256[:16]}..."
        )


def find_verified_original_backup(backup_dir: Path | None, game_dir: Path | None = None) -> Path | None:
    """검증된 원본 bitmap.cmgl 백업을 찾습니다(backup/original/bitmap.cmgl 우선, 레거시 .bak 폴백)."""
    candidates: list[Path] = []
    if backup_dir is not None:
        candidates.append(backup_dir / "original" / "bitmap.cmgl")
        candidates.append(backup_dir / "bitmap.cmgl")
    if game_dir is not None:
        candidates.append(game_dir / LEGACY_OUTLINE_BACKUP_NAME)
    for cand in candidates:
        if not _is_regular_nonlink(cand):
            continue
        try:
            if cand.stat().st_size == ORIGINAL_SIZE and sha256_file(cand) == ORIGINAL_SHA256:
                return cand
        except OSError:
            continue
    return None


def resolve_shader_path(args: argparse.Namespace) -> Path:
    if args.shader_path and args.game_dir:
        raise ValueError("--shader-path와 --game-dir는 동시에 지정할 수 없습니다.")
    if args.shader_path:
        return Path(args.shader_path)
    if args.game_dir:
        return Path(args.game_dir) / DEFAULT_SHADER_REL
    raise ValueError("--shader-path 또는 --game-dir 중 하나를 지정해야 합니다.")


def main() -> int:
    work = default_work_dir()
    parser = argparse.ArgumentParser(description="頭七 Asset/shader/bitmap.cmgl 밝은 글자 외곽선 패처")
    parser.add_argument("--shader-path", type=str, default=None, help="대상 bitmap.cmgl 경로")
    parser.add_argument("--game-dir", type=str, default=None, help="게임 설치 폴더 (Asset/shader/bitmap.cmgl)")
    parser.add_argument(
        "--backup-path",
        type=Path,
        default=work / "backups" / "original" / "bitmap.cmgl",
        help="원본 백업 bitmap.cmgl 경로",
    )
    parser.add_argument("--out", type=Path, default=None, help="원본을 건드리지 않고 패치 결과를 쓸 별도 경로")
    parser.add_argument("--dry-run", action="store_true", help="파일을 쓰지 않고 메모리에서 검증만 수행")
    parser.add_argument("--apply", action="store_true", help="백업 선확인 후 대상 bitmap.cmgl에 패치 적용")
    parser.add_argument(
        "--create-backup",
        action="store_true",
        help="--apply 시 백업이 없으면 원본 SHA-256 검증 후 먼저 백업 생성",
    )
    parser.add_argument("--restore", action="store_true", help="검증된 백업에서 대상 bitmap.cmgl 복구")
    args = parser.parse_args()

    try:
        if args.apply and args.restore:
            raise ValueError("--apply와 --restore는 동시에 사용할 수 없습니다.")
        if args.out and (args.apply or args.restore):
            raise ValueError("--out은 --apply/--restore와 동시에 사용할 수 없습니다.")
        if args.dry_run and (args.apply or args.restore):
            raise ValueError("--dry-run은 --apply/--restore와 동시에 사용할 수 없습니다.")

        shader_path = resolve_shader_path(args)
        game_dir = Path(args.game_dir) if args.game_dir else None

        if args.restore:
            _assert_distinct_paths(args.backup_path, shader_path, "bitmap.cmgl")
            verify_backup(args.backup_path)
            if _is_regular_nonlink(shader_path) and shader_path.stat().st_size == ORIGINAL_SIZE:
                if sha256_file(shader_path) == ORIGINAL_SHA256:
                    print(f"[SKIP] ALREADY ORIGINAL: {shader_path}")
                    return 0
            _check_touqi_not_running()
            data = args.backup_path.read_bytes()
            _atomic_write_bytes(shader_path, data)
            if sha256_file(shader_path) != ORIGINAL_SHA256:
                raise IOError("복구 후 SHA-256 검증 실패")
            print(f"[OK] RESTORED & VERIFIED: {shader_path} ({len(data):,} B)")
            return 0

        if not _is_regular_nonlink(shader_path):
            raise FileNotFoundError(f"대상 bitmap.cmgl이 없거나 올바른 일반 파일이 아닙니다: {shader_path}")

        cur_data = shader_path.read_bytes()
        cur_sha = sha256_bytes(cur_data)

        if len(cur_data) == PATCHED_SIZE and cur_sha == PATCHED_SHA256:
            print(f"[SKIP] ALREADY PATCHED: {shader_path} (size={len(cur_data):,} B, sha256={cur_sha[:16]}...)")
            return 0

        orig_data = cur_data
        from_backup = False
        if len(cur_data) != ORIGINAL_SIZE or cur_sha != ORIGINAL_SHA256:
            # 기존 백업 또는 레거시 .bak에서 검증된 원본이 있으면 안전하게 업그레이드
            fallback = None
            if _is_regular_nonlink(args.backup_path):
                try:
                    verify_backup(args.backup_path)
                    fallback = args.backup_path
                except ValueError:
                    fallback = None
            if fallback is None and game_dir is not None:
                fallback = find_verified_original_backup(None, game_dir)
            if fallback is not None:
                orig_data = fallback.read_bytes()
                from_backup = True
                if cur_sha == LEGACY_OUTLINE_SHA256:
                    print("[INFO] 기존 외곽선 셰이더(구버전) 감지 — 검증된 원본 백업 기준으로 최신 외곽선으로 업그레이드합니다.")

        patched_data = apply_outline_in_memory(orig_data)
        src_note = "원본 백업 기준" if from_backup else "현재 원본 기준"
        print(
            f"[OK] VERIFIED IN MEMORY ({src_note}): "
            f"size={len(patched_data):,} B, sha256={PATCHED_SHA256[:16]}..."
        )

        if args.out and not args.dry_run:
            _assert_distinct_paths(args.out, shader_path, "--out")
            _atomic_write_bytes(args.out, patched_data)
            if sha256_file(args.out) != PATCHED_SHA256:
                raise IOError("출력 파일 SHA-256 검증 실패")
            print(f"[OK] WRITTEN: {args.out} ({len(patched_data):,} B)")
            return 0

        if args.apply:
            _assert_distinct_paths(args.backup_path, shader_path, "bitmap.cmgl")
            _check_touqi_not_running()
            if args.backup_path.is_file():
                verify_backup(args.backup_path)
                print(f"[OK] BACKUP VERIFIED: {args.backup_path}")
            elif args.create_backup:
                _atomic_write_bytes(args.backup_path, orig_data)
                verify_backup(args.backup_path)
                print(f"[OK] BACKUP CREATED & VERIFIED: {args.backup_path}")
            else:
                raise FileNotFoundError(
                    f"원본 백업이 없어 적용을 중단합니다: {args.backup_path} "
                    "(먼저 백업하거나 --create-backup을 함께 지정하세요.)"
                )
            _atomic_write_bytes(shader_path, patched_data)
            if sha256_file(shader_path) != PATCHED_SHA256:
                raise IOError("적용 후 SHA-256 검증 실패")
            print(f"[OK] APPLIED & VERIFIED: {shader_path} ({len(patched_data):,} B)")
            return 0

        print("[DRY-RUN] 변경 없음. 별도 출력은 --out, 실제 적용은 --apply를 지정하세요.")
        return 0
    except PermissionError as exc:
        print(f"[ERROR] 파일 접근 거부(게임이 실행 중일 수 있음): {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
