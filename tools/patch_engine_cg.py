"""《두칠(頭七)》 Asset/script/engine.cg Δ=0 XOR-델타 UI 로컬라이제이션 패처.

원리:
  cipher_new = cipher_orig ^ (orig_utf8 ^ new_utf8)
  모든 치환의 바이트 길이 차이(Δ)가 0이므로 키나 원본 스크립트를 전혀 저장·참조하지 않고,
  원본 파일 SHA-256과 각 암호문 슬라이스 SHA-256을 선검증한 뒤 지정된 UI 문자열만 교체합니다.

개인 경로를 하드코딩하지 않으며, 기본 경로는 스크립트 위치 기준 작업 폴더입니다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

DEFAULT_ENGINE_REL = Path("Asset") / "script" / "engine.cg"


@dataclass(frozen=True)
class PatchEntry:
    entry_id: str
    offset: int
    length: int
    orig_slice_sha256: str
    delta: bytes
    ko_preview: str
    note: str


@dataclass(frozen=True)
class PatchSpec:
    expected_size: int
    expected_sha256: str
    patched_sha256: str
    patches: list[PatchEntry]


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
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def load_patch_spec(patch_path: Path) -> PatchSpec:
    raw = json.loads(patch_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("패치 파일 최상위 구조가 JSON 객체가 아닙니다.")

    expected_size = int(raw["expected_engine_size"])
    expected_sha = str(raw["expected_engine_sha256"]).lower()
    patched_sha = str(raw["patched_engine_sha256"]).lower()
    if expected_size <= 0:
        raise ValueError("expected_engine_size가 올바르지 않습니다.")
    if len(expected_sha) != 64 or len(patched_sha) != 64:
        raise ValueError("SHA-256 해시 길이가 올바르지 않습니다.")

    entries: list[PatchEntry] = []
    seen_ids: set[str] = set()
    for row in raw["patches"]:
        eid = str(row["id"])
        if eid in seen_ids:
            raise ValueError(f"중복 패치 id: {eid}")
        seen_ids.add(eid)
        off = int(row["offset"])
        length = int(row["length"])
        slice_sha = str(row["orig_slice_sha256"]).lower()
        delta = bytes.fromhex(str(row["delta_hex"]))
        if off < 0 or length <= 0 or off + length > expected_size:
            raise ValueError(f"[{eid}] 오프셋 범위 오류: offset={off}, length={length}")
        if len(delta) != length:
            raise ValueError(f"[{eid}] delta 길이 불일치: {len(delta)} != {length}")
        if len(slice_sha) != 64:
            raise ValueError(f"[{eid}] orig_slice_sha256 길이 오류")
        entries.append(
            PatchEntry(
                entry_id=eid,
                offset=off,
                length=length,
                orig_slice_sha256=slice_sha,
                delta=delta,
                ko_preview=str(row.get("ko_preview") or ""),
                note=str(row.get("note") or ""),
            )
        )

    # 오프셋 겹침 검사
    ordered = sorted(entries, key=lambda e: (e.offset, e.length))
    prev_end = -1
    prev_id = ""
    for e in ordered:
        if e.offset < prev_end:
            raise ValueError(f"패치 오프셋 겹침 감지: {prev_id} ↔ {e.entry_id} (0x{e.offset:x} < 0x{prev_end:x})")
        prev_end = e.offset + e.length
        prev_id = e.entry_id

    return PatchSpec(
        expected_size=expected_size,
        expected_sha256=expected_sha,
        patched_sha256=patched_sha,
        patches=ordered,
    )


def apply_deltas_in_memory(orig_data: bytes, spec: PatchSpec) -> bytes:
    if len(orig_data) != spec.expected_size:
        raise ValueError(f"크기 불일치: 실제 {len(orig_data):,} B != 예상 {spec.expected_size:,} B")
    actual_sha = sha256_bytes(orig_data)
    if actual_sha != spec.expected_sha256:
        raise ValueError(
            f"원본 SHA-256 불일치: 실제 {actual_sha[:16]}... != 예상 {spec.expected_sha256[:16]}..."
        )

    buf = bytearray(orig_data)
    for e in spec.patches:
        seg = orig_data[e.offset : e.offset + e.length]
        seg_sha = sha256_bytes(seg)
        if seg_sha != e.orig_slice_sha256:
            raise ValueError(
                f"[{e.entry_id}] 슬라이스 SHA-256 불일치 (offset=0x{e.offset:x}): "
                f"{seg_sha[:16]}... != {e.orig_slice_sha256[:16]}..."
            )
        buf[e.offset : e.offset + e.length] = bytes(a ^ b for a, b in zip(seg, e.delta))

    if len(buf) != spec.expected_size:
        raise RuntimeError(f"내부 오류: 결과 크기 변함 ({len(buf)} != {spec.expected_size})")
    out_bytes = bytes(buf)
    out_sha = sha256_bytes(out_bytes)
    if out_sha != spec.patched_sha256:
        raise ValueError(
            f"패치 후 SHA-256 불일치: 실제 {out_sha[:16]}... != 예상 {spec.patched_sha256[:16]}..."
        )
    return out_bytes


def verify_backup(backup_path: Path, spec: PatchSpec) -> None:
    if not backup_path.is_file():
        raise FileNotFoundError(f"원본 백업이 없습니다: {backup_path}")
    bsize = backup_path.stat().st_size
    if bsize != spec.expected_size:
        raise ValueError(f"백업 크기 불일치: {bsize:,} B != {spec.expected_size:,} B")
    bsha = sha256_file(backup_path)
    if bsha != spec.expected_sha256:
        raise ValueError(
            f"백업 SHA-256 불일치: {bsha[:16]}... != {spec.expected_sha256[:16]}..."
        )


def resolve_engine_path(args: argparse.Namespace) -> Path:
    if args.engine_path and args.game_dir:
        raise ValueError("--engine-path와 --game-dir는 동시에 지정할 수 없습니다.")
    if args.engine_path:
        return Path(args.engine_path)
    if args.game_dir:
        return Path(args.game_dir) / DEFAULT_ENGINE_REL
    raise ValueError("--engine-path 또는 --game-dir 중 하나를 지정해야 합니다.")


def main() -> int:
    work = default_work_dir()
    parser = argparse.ArgumentParser(description="頭七 engine.cg Δ=0 XOR-델타 UI 패처")
    parser.add_argument("--engine-path", type=str, default=None, help="대상 engine.cg 경로")
    parser.add_argument("--game-dir", type=str, default=None, help="게임 설치 폴더 (Asset/script/engine.cg)")
    parser.add_argument(
        "--patch-file",
        type=Path,
        default=work / "translations" / "engine-ui.json",
        help="XOR-델타 패치 정의 JSON 경로",
    )
    parser.add_argument(
        "--backup-path",
        type=Path,
        default=work / "backups" / "original" / "engine.cg",
        help="원본 백업 engine.cg 경로",
    )
    parser.add_argument("--out", type=Path, default=None, help="원본을 건드리지 않고 패치 결과를 쓸 별도 경로")
    parser.add_argument("--dry-run", action="store_true", help="파일을 쓰지 않고 메모리에서 검증만 수행")
    parser.add_argument("--apply", action="store_true", help="백업 선확인 후 대상 engine.cg에 패치 적용")
    parser.add_argument(
        "--create-backup",
        action="store_true",
        help="--apply 시 백업이 없으면 원본 SHA-256 검증 후 먼저 백업 생성",
    )
    parser.add_argument("--restore", action="store_true", help="검증된 백업에서 대상 engine.cg 복구")
    args = parser.parse_args()

    try:
        if args.apply and args.restore:
            raise ValueError("--apply와 --restore는 동시에 사용할 수 없습니다.")
        if args.out and (args.apply or args.restore):
            raise ValueError("--out은 --apply/--restore와 동시에 사용할 수 없습니다.")
        if args.dry_run and (args.apply or args.restore):
            raise ValueError("--dry-run은 --apply/--restore와 동시에 사용할 수 없습니다.")
        if not args.patch_file.is_file():
            raise FileNotFoundError(f"패치 파일이 없습니다: {args.patch_file}")

        spec = load_patch_spec(args.patch_file)
        engine_path = resolve_engine_path(args)

        if args.restore:
            _assert_distinct_paths(args.backup_path, engine_path, "engine.cg")
            verify_backup(args.backup_path, spec)
            if engine_path.is_file() and engine_path.stat().st_size == spec.expected_size:
                if sha256_file(engine_path) == spec.expected_sha256:
                    print(f"[SKIP] ALREADY ORIGINAL: {engine_path}")
                    return 0
            data = args.backup_path.read_bytes()
            _atomic_write_bytes(engine_path, data)
            if sha256_file(engine_path) != spec.expected_sha256:
                raise IOError("복구 후 SHA-256 검증 실패")
            print(f"[OK] RESTORED & VERIFIED: {engine_path} ({len(data):,} B)")
            return 0

        if not engine_path.is_file():
            raise FileNotFoundError(f"대상 engine.cg가 없습니다: {engine_path}")

        orig_data = engine_path.read_bytes()
        cur_sha = sha256_bytes(orig_data)

        if len(orig_data) == spec.expected_size and cur_sha == spec.patched_sha256:
            print(f"[SKIP] ALREADY PATCHED: {engine_path} (patches={len(spec.patches)}, sha256={cur_sha[:16]}...)")
            return 0

        patched_data = apply_deltas_in_memory(orig_data, spec)
        print(
            f"[OK] VERIFIED IN MEMORY: {len(spec.patches)}개 패치 적용 가능 "
            f"(size={len(patched_data):,} B, Δ=0, sha256={spec.patched_sha256[:16]}...)"
        )

        if args.out and not args.dry_run:
            _assert_distinct_paths(args.out, engine_path, "--out")
            _atomic_write_bytes(args.out, patched_data)
            if sha256_file(args.out) != spec.patched_sha256:
                raise IOError("출력 파일 SHA-256 검증 실패")
            print(f"[OK] WRITTEN: {args.out} ({len(patched_data):,} B)")
            return 0

        if args.apply:
            _assert_distinct_paths(args.backup_path, engine_path, "engine.cg")
            if args.backup_path.is_file():
                verify_backup(args.backup_path, spec)
                print(f"[OK] BACKUP VERIFIED: {args.backup_path}")
            elif args.create_backup:
                _atomic_write_bytes(args.backup_path, orig_data)
                verify_backup(args.backup_path, spec)
                print(f"[OK] BACKUP CREATED & VERIFIED: {args.backup_path}")
            else:
                raise FileNotFoundError(
                    f"원본 백업이 없어 적용을 중단합니다: {args.backup_path} "
                    "(먼저 백업하거나 --create-backup을 함께 지정하세요.)"
                )
            _atomic_write_bytes(engine_path, patched_data)
            if sha256_file(engine_path) != spec.patched_sha256:
                raise IOError("적용 후 SHA-256 검증 실패")
            print(f"[OK] APPLIED & VERIFIED: {engine_path} ({len(spec.patches)}개 패치)")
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
