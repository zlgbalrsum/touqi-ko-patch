"""백업 · ORGDAT 왕복 · PoC 드라이런 산출물 자동 무결성 검증 도구."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import os
import re
import struct
from pathlib import Path

from orgdat import OrgDat
from pack import (
    GAME_BIN_PATH,
    check_pack_contiguity,
    default_work_dir,
    extract_logical_file,
    load_index_and_map,
    resolve_data_file,
    sha256_file,
    shareres_url,
)

DIR_NAME_RE = re.compile(r"^[a-z0-9-]+$")


def _check_dir_names(work_dir: Path) -> None:
    bad: list[str] = []
    # 저장소 속(.git) · 내려받은 판(updates) · 개인 작업 폴더(build 안의 release 밖 전부)는 배포와 무관해 보지 않아요
    for root, dirs, _ in os.walk(work_dir):
        dirs[:] = [d for d in dirs if d != ".git" and (Path(root) != work_dir / "build" or d == "release")]
        # 모드팩과 모드 상태(backups/mods)는 게임 폴더 이름(Asset 등)을 그대로 써요
        if Path(root) in (work_dir, work_dir / "backups"):
            dirs[:] = [d for d in dirs if d not in ("mods", "updates")]
        bad.extend(str((Path(root) / d).relative_to(work_dir)) for d in dirs if not DIR_NAME_RE.match(d))
    if bad:
        raise ValueError(f"허용되지 않은 하위 폴더 이름 발견: {bad}")
    print("[PASS] 폴더 이름 규칙([a-z0-9-]) 통과 (__pycache__ 없음)")


def _check_backups(work_dir: Path, game_dir: Path | None) -> None:
    bk_root = work_dir / "backups"
    manifest = json.loads((bk_root / "manifest.json").read_text(encoding="utf-8"))
    for entry in manifest["files"]:
        bk_file = bk_root / entry["backup_rel_path"]
        assert bk_file.is_file(), f"백업 누락: {bk_file}"
        assert bk_file.stat().st_size == entry["size"], f"백업 크기 불일치: {entry['name']}"
        bk_sha = sha256_file(bk_file)
        assert bk_sha == entry["sha256"], f"백업 SHA-256 불일치: {entry['name']}"
        if game_dir is not None:
            orig_file = game_dir / Path(entry["game_rel_path"])
            assert orig_file.is_file(), f"스팀 원본 누락: {orig_file}"
            assert orig_file.stat().st_size == entry["size"], f"스팀 원본 크기 불일치: {entry['name']}"
            assert sha256_file(orig_file) == bk_sha, f"스팀 원본 SHA-256 불일치: {entry['name']}"
    suffix = " (스팀 원본과 100% 일치)" if game_dir is not None else " (manifest 일치)"
    print(f"[PASS] 백업 무결성 검증 통과: {len(manifest['files'])}개 파일{suffix}")


def _check_orgdat_roundtrip(work_dir: Path) -> None:
    bk_orig = work_dir / "backups" / "original"
    raw, _, _ = extract_logical_file(GAME_BIN_PATH, bk_orig)
    doc = OrgDat.from_bytes(raw, verify_crc=True)
    rebuilt = doc.to_bytes()
    assert len(rebuilt) == len(raw), f"길이 불일치: {len(raw)} vs {len(rebuilt)}"
    assert hashlib.sha256(raw).digest() == hashlib.sha256(rebuilt).digest(), "SHA-256 불일치"
    assert len(doc.stories) == 512, f"스토리 수 불일치: {len(doc.stories)}"
    assert doc.total_events() == 462425, f"이벤트 수 불일치: {doc.total_events()}"
    assert len(doc.system.chat_profiles) == 9999, f"ChatProfiles 수 불일치: {len(doc.system.chat_profiles)}"
    print(
        f"[PASS] ORGDAT 왕복 검증 통과: {len(raw):,}B, "
        f"stories=512, events=462,425, profiles=9,999, crc=0x{doc.stored_crc32:08x}, SHA-256 일치"
    )


def _check_poc_build(work_dir: Path, mode: str) -> None:
    bk_orig = work_dir / "backups" / "original"
    out_dir = work_dir / "build" / f"poc-{mode}"
    if not (out_dir / "poc-report.json").is_file():
        print(f"[SKIP] {out_dir.name}: 첫 시험판 산출물이 없어 건너뛰어요(다시 보려면 patch_poc.py 로 만들어요)")
        return
    report = json.loads((out_dir / "poc-report.json").read_text(encoding="utf-8"))
    assert report["mode"] == mode

    if mode == "same-len":
        assert report["total_delta_bytes"] == 0
        assert not (out_dir / "filemap.bin").exists(), "same-len에서는 filemap.bin을 만들지 않아야 합니다."
        assert not (out_dir / "data05.bin").exists(), "same-len에서는 data05.bin을 만들지 않아야 합니다."
        assert (out_dir / "data04.bin").is_file()
    else:
        assert report["total_delta_bytes"] > 0
        for fn in ("data04.bin", "data05.bin", "filemap.bin"):
            assert (out_dir / fn).is_file(), f"grow-len 산출물 누락: {fn}"

    fm_entries, _, map_entries = load_index_and_map(out_dir, fallback_dir=bk_orig)
    assert len(fm_entries) == 4838, f"filemap 엔트리 수 불일치: {len(fm_entries)}"
    assert all(e.flag == 0 for e in fm_entries), "filemap flag != 0 발견"
    keys = [(e.pack_idx, e.offset) for e in fm_entries]
    assert keys == sorted(keys), "filemap (pack_idx, offset) 정렬 깨짐"

    d4_path = resolve_data_file("data04.bin", out_dir, bk_orig)
    d5_path = resolve_data_file("data05.bin", out_dir, bk_orig)
    check_pack_contiguity(fm_entries, 4, d4_path.stat().st_size)
    check_pack_contiguity(fm_entries, 5, d5_path.stat().st_size)

    assert len(map_entries) == 5617, f"Map.bin 엔트리 수 불일치: {len(map_entries)}"
    by_url = {e.url: e for e in fm_entries}
    for me in map_entries:
        url = shareres_url(me.hash_str)
        assert url in by_url, f"Map.bin URL 누락: {me.path}"
        assert by_url[url].size == me.size, f"Map.bin 크기 불일치: {me.path}"

    gb_bytes, gb_fe, gb_me = extract_logical_file(GAME_BIN_PATH, out_dir, fallback_dir=bk_orig)
    assert len(gb_bytes) == report["new_game_bin_size"] == gb_fe.size == gb_me.size
    doc = OrgDat.from_bytes(gb_bytes, verify_crc=True)
    assert f"0x{doc.stored_crc32:08x}" == report["new_crc32"]
    # 헤더 타이틀 6B 고정 및 CRC32 오프셋 0x4c 유지 확인
    assert len(doc.title.encode("utf-8")) == 6, f"헤더 타이틀이 6B가 아닙니다: {doc.title!r}"
    assert gb_bytes[0x42:0x48] == "두칠".encode("utf-8"), "0x42 헤더 타이틀 바이트 불일치"
    crc_at_4c = struct.unpack_from("<I", gb_bytes, 0x4C)[0]
    assert crc_at_4c == doc.stored_crc32, (
        f"CRC32 오프셋 0x4c 불일치: @0x4c=0x{crc_at_4c:08x}, expected=0x{doc.stored_crc32:08x}"
    )
    assert len(doc.stories) == 512 and doc.total_events() == 462425

    for rec in report["replacements"]:
        if rec["kind"] == "header_title":
            assert doc.title == rec["new"]
        elif rec["kind"] == "story_title":
            assert doc.story_title == rec["new"]
        else:
            st = doc.get_story_by_id(rec["story_id"])
            ev = st.events[rec["event_index"]]
            assert ev.opcode == rec["opcode"]
            assert ev.args[rec["arg_index"]] == rec["new"]

    # 미로그인 HUD 잔여 원문 0건 확인
    leftover = sum(
        1
        for st in doc.stories
        for ev in st.events
        if ev.opcode == 215 and len(ev.args) > 1 and ev.args[1] == "用户：未登录  UID：0000000"
    )
    assert leftover == 0, f"미로그인 HUD 잔여 원문 발견: {leftover}"

    print(
        f"[PASS] PoC({mode}) 검증 통과: "
        f"Game.bin={len(gb_bytes):,}B ({report['total_delta_bytes']:+d}B), "
        f"data04={d4_path.stat().st_size:,}B, data05={d5_path.stat().st_size:,}B, "
        f"crc@0x4c={report['new_crc32']}, 치환 {len(report['replacements'])}건 일치"
    )


def _check_extract(work_dir: Path) -> None:
    ex_dir = work_dir / "extract"
    required = [
        "stories.json",
        "speakers.json",
        "choices.json",
        "dynamic-strings.json",
        "image-inventory.json",
        "strings.jsonl",
    ]
    for fn in required:
        assert (ex_dir / fn).is_file(), f"추출 파일 누락: extract/{fn}"
    stories = json.loads((ex_dir / "stories.json").read_text(encoding="utf-8"))
    for fn in ("speakers.json", "choices.json", "dynamic-strings.json", "image-inventory.json"):
        json.loads((ex_dir / fn).read_text(encoding="utf-8"))
    with (ex_dir / "strings.jsonl").open("r", encoding="utf-8") as f:
        line_cnt = sum(1 for _ in f)
    expected = stories["summary"]["emitted_rows"]
    assert line_cnt == expected, f"strings.jsonl 줄 수 불일치: {line_cnt} != {expected}"
    print(f"[PASS] extract/ 검증 통과: 6개 파일 정상, strings.jsonl={line_cnt:,}행")


def _check_bitmap_shader(work_dir: Path) -> None:
    import patch_bitmap_shader as pbs

    bk_shader = work_dir / "backups" / "original" / "bitmap.cmgl"
    pbs.verify_backup(bk_shader)
    orig = bk_shader.read_bytes()
    patched = pbs.apply_outline_in_memory(orig)
    assert len(patched) == pbs.PATCHED_SIZE, f"패치 셰이더 크기 불일치: {len(patched)}"
    assert pbs.sha256_bytes(patched) == pbs.PATCHED_SHA256, "패치 셰이더 SHA-256 불일치"
    assert patched.count(b"\n") == patched.count(b"\r\n"), "패치 셰이더 CRLF 줄바꿈 불일치"
    print(
        f"[PASS] bitmap.cmgl 셰이더 검증 통과: 원본 {len(orig)}B -> 패치 {len(patched)}B "
        f"(sha256={pbs.PATCHED_SHA256[:16]}...)"
    )


def _check_images_and_path_vars(work_dir: Path) -> None:
    from apply_translations import collect_image_overrides, collect_path_t_var_ids

    img_dir = work_dir / "images" / "all"
    logical, urls = collect_image_overrides(img_dir)
    bk_orig = work_dir / "backups" / "original"
    _, _, map_entries = load_index_and_map(bk_orig)
    valid_paths = {me.path for me in map_entries}
    missing_in_map = sorted(p for p in logical if p not in valid_paths)
    hanja_dir = work_dir / "images" / "hanja"
    if hanja_dir.is_dir():
        names = {p.name for p in img_dir.iterdir()}
        odd = sorted(p.name for p in hanja_dir.iterdir() if p.name not in names)
        assert not odd, f"images/hanja에 images/all에 없는 파일 발견: {odd[:5]}"
    assert not missing_in_map, f"images/all/manifest.json에 Map.bin 미존재 경로 발견: {missing_in_map[:5]}"
    for req in (
        "Graphics/Other/探索/1/5/刘的诗1.png",
        "Graphics/Half/奉言村/刘的诗1.png",
        "Graphics/Other/探索/1/5/刘的诗2.png",
        "Graphics/Half/奉言村/刘的诗2.png",
    ):
        assert req in logical, f"필수 번역 이미지 누락: {req}"

    raw, _, _ = extract_logical_file(GAME_BIN_PATH, bk_orig)
    doc = OrgDat.from_bytes(raw, verify_crc=False)
    protected = collect_path_t_var_ids(doc)
    assert {"51", "64", "124", "179"}.issubset(protected), f"경로 보간 보호 변수 누락: {protected}"
    print(
        f"[PASS] 이미지 매니페스트·경로 변수 보호 검증 통과: "
        f"images={len(logical)}개(URL {len(urls)}개), protected_dyn_vars={sorted(protected, key=int)}"
    )


def main() -> int:
    work = default_work_dir()
    parser = argparse.ArgumentParser(description="頭七 패치 도구 및 산출물 무결성 검증")
    parser.add_argument("--work-dir", type=Path, default=work, help="작업 폴더 (기본: touqi/)")
    parser.add_argument("--game-dir", type=Path, default=None, help="스팀 원본 폴더 (지정 시 백업과 대조)")
    args = parser.parse_args()

    if sys.flags.optimize:
        parser.error("검사가 assert를 쓰므로 -O 옵션 없이 실행해 주세요.")
    _check_dir_names(args.work_dir)
    _check_backups(args.work_dir, args.game_dir)
    _check_bitmap_shader(args.work_dir)
    _check_images_and_path_vars(args.work_dir)
    _check_orgdat_roundtrip(args.work_dir)
    _check_extract(args.work_dir)
    _check_poc_build(args.work_dir, "same-len")
    _check_poc_build(args.work_dir, "grow-len")
    print("[ALL PASS] 모든 무결성 검증을 통과했습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
