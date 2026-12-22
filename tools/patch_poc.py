"""한 줄 한글 출력 시험(PoC) 패치 생성/적용 도구.

기본 동작은 드라이런(--out-dir에만 생성)이며, --apply를 명시하지 않으면
스팀 원본 게임 폴더를 절대 건드리지 않습니다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import shutil
from pathlib import Path

from orgdat import OrgDat
from pack import (
    GAME_BIN_PATH,
    default_work_dir,
    extract_logical_file,
    rebuild_with_game_bin,
    sha256_file,
)

# 스포일러 없는 초반(타이틀 · 포럼 홈 진입 · 백업 안내 · 등록 선택 · 미로그인 HUD · 빈 게시판 안내) 대상
# 각 항목: (story_id, event_index, opcode, arg_index, orig, same_len_ko, grow_len_ko, desc)
EVENT_PATCHES: list[tuple[int, int, int, int, str, str, str, str]] = [
    (
        2,
        10,
        101,
        0,
        "跳转更新点",
        "최신점으로",
        "최신 업데이트 지점으로 이동하기",
        "포럼 홈 최초 선택지 #1",
    ),
    (
        2,
        10,
        101,
        1,
        "继续剧情",
        "계속하기",
        "스토리 처음부터 계속 진행하기",
        "포럼 홈 최초 선택지 #2",
    ),
    (
        2,
        16,
        100,
        2,
        "检测到您上周目的记忆备份——",
        "지난 회차 기억 백업 감지——  ",
        "지난 회차의 기억 백업 데이터가 감지되었습니다—— [한글 시험]",
        "백업 감지 시 첫 대사",
    ),
    (
        2,
        17,
        101,
        0,
        "读取备份",
        "백업로드",
        "저장된 백업 데이터 불러오기",
        "백업 감지 선택지 #1",
    ),
    (
        2,
        17,
        101,
        1,
        "重开剧情",
        "새로시작",
        "백업을 건너뛰고 새로 시작하기",
        "백업 감지 선택지 #2",
    ),
    (
        2,
        117,
        101,
        0,
        "输入法键入",
        "입력기사용",
        "입력기로 직접 이름 입력하기",
        "등록 방식 선택지 #1",
    ),
    (
        2,
        117,
        101,
        1,
        "全部使用默认名",
        "기본이름으로함",
        "모두 기본 이름으로 자동 설정하기",
        "등록 방식 선택지 #2",
    ),
    (
        5,
        282,
        100,
        2,
        "「暂时还没有想发的内容。」",
        "「아직은 올릴 내용이 없어」",
        "「아직 게시판에 올릴 만한 내용이 없습니다. [한글 시험]」",
        "포럼 홈 빈 글쓰기 대사",
    ),
    (
        5,
        307,
        100,
        2,
        "「暂时还没有要查看的内容。」",
        "「아직 확인할 내용이 없어요」",
        "「아직 게시판에서 확인할 만한 내용이 없습니다. [한글 시험]」",
        "포럼 홈 빈 확인 대사",
    ),
]

UNLOGGED_ORIG = "用户：未登录  UID：0000000"
UNLOGGED_SAME = "유저：미접속  UID：0000000"
UNLOGGED_GROW = "사용자：로그인되지 않음  UID：0000000 [시험]"

TITLE_ORIG = "頭七"
TITLE_SAME = "두칠"
TITLE_GROW = "두칠괴담 [PoC]"


def _verify_backup_manifest(backup_root: Path) -> None:
    manifest_path = backup_root / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"백업 manifest.json이 없습니다: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for entry in manifest["files"]:
        fp = backup_root / entry["backup_rel_path"]
        if not fp.is_file():
            raise FileNotFoundError(f"백업 파일 누락: {fp}")
        if fp.stat().st_size != entry["size"]:
            raise ValueError(f"백업 크기 불일치: {fp}")
        if sha256_file(fp) != entry["sha256"]:
            raise ValueError(f"백업 SHA-256 불일치: {fp}")


def build_poc(mode: str, backup_orig_dir: Path, out_dir: Path) -> dict:
    if mode not in ("same-len", "grow-len"):
        raise ValueError(f"알 수 없는 모드: {mode}")

    same_len = mode == "same-len"
    game_raw, _, _ = extract_logical_file(GAME_BIN_PATH, backup_orig_dir)
    doc = OrgDat.from_bytes(game_raw, verify_crc=True)
    old_crc = doc.stored_crc32

    records: list[dict] = []

    def check_len(orig: str, new: str, label: str) -> tuple[int, int]:
        ob = len(orig.encode("utf-8"))
        nb = len(new.encode("utf-8"))
        if same_len and ob != nb:
            raise ValueError(f"[same-len] {label} 바이트 길이 불일치: {orig!r}({ob}B) -> {new!r}({nb}B)")
        if not same_len and nb <= ob:
            raise ValueError(f"[grow-len] {label} 길이가 늘어나지 않았습니다: {ob}B -> {nb}B")
        return ob, nb

    # 1) 헤더 타이틀(항상 6B 고정 -> crc32 오프셋 0x4c 유지) & StoryBlock 타이틀
    if doc.title != TITLE_ORIG:
        raise ValueError(f"헤더 타이틀 예상 불일치: {doc.title!r}")
    h_ob = len(TITLE_ORIG.encode("utf-8"))
    h_nb = len(TITLE_SAME.encode("utf-8"))
    if h_ob != 6 or h_nb != 6:
        raise ValueError(f"헤더 타이틀은 6B 고정이 필요합니다: {h_ob}B -> {h_nb}B")
    doc.title = TITLE_SAME
    records.append(
        {
            "kind": "header_title",
            "desc": "ORGDAT 헤더 타이틀 (6B 고정, CRC32 오프셋 0x4c 유지)",
            "orig": TITLE_ORIG,
            "new": TITLE_SAME,
            "old_bytes": h_ob,
            "new_bytes": h_nb,
            "delta_bytes": 0,
        }
    )

    new_story_title = TITLE_SAME if same_len else TITLE_GROW
    if doc.story_title != TITLE_ORIG:
        raise ValueError(f"StoryBlock 타이틀 예상 불일치: {doc.story_title!r}")
    ob, nb = check_len(doc.story_title, new_story_title, "story_block.title")
    doc.story_title = new_story_title
    records.append(
        {
            "kind": "story_title",
            "desc": "StoryBlock 타이틀 (CRC32 범위 안)",
            "orig": TITLE_ORIG,
            "new": new_story_title,
            "old_bytes": ob,
            "new_bytes": nb,
            "delta_bytes": nb - ob,
        }
    )

    # 2) 지정 이벤트 문자열 치환
    for sid, ei, op, ai, orig, s_ko, g_ko, desc in EVENT_PATCHES:
        st = doc.get_story_by_id(sid)
        ev = st.events[ei]
        if ev.opcode != op:
            raise ValueError(f"sid={sid} ei={ei} opcode 불일치: {ev.opcode} != {op}")
        if ev.args[ai] != orig:
            raise ValueError(f"sid={sid} ei={ei} arg[{ai}] 원문 불일치: {ev.args[ai]!r} != {orig!r}")
        new_text = s_ko if same_len else g_ko
        ob, nb = check_len(orig, new_text, f"sid={sid}:ei={ei}:a{ai}")
        ev.args[ai] = new_text
        records.append(
            {
                "kind": "event_arg",
                "story_id": sid,
                "story_name": st.name,
                "event_index": ei,
                "opcode": op,
                "arg_index": ai,
                "desc": desc,
                "orig": orig,
                "new": new_text,
                "old_bytes": ob,
                "new_bytes": nb,
                "delta_bytes": nb - ob,
            }
        )

    # 3) 미로그인 HUD 문자열 전체 6곳 치환
    new_unlogged = UNLOGGED_SAME if same_len else UNLOGGED_GROW
    ob, nb = check_len(UNLOGGED_ORIG, new_unlogged, "unlogged_hud")
    unlogged_hits = 0
    for st in doc.stories:
        for ei, ev in enumerate(st.events):
            if ev.opcode == 215 and len(ev.args) > 1 and ev.args[1] == UNLOGGED_ORIG:
                ev.args[1] = new_unlogged
                unlogged_hits += 1
                records.append(
                    {
                        "kind": "event_arg",
                        "story_id": st.story_id,
                        "story_name": st.name,
                        "event_index": ei,
                        "opcode": 215,
                        "arg_index": 1,
                        "desc": f"미로그인 상단 HUD ({unlogged_hits}번째)",
                        "orig": UNLOGGED_ORIG,
                        "new": new_unlogged,
                        "old_bytes": ob,
                        "new_bytes": nb,
                        "delta_bytes": nb - ob,
                    }
                )
    if unlogged_hits != 6:
        raise ValueError(f"미로그인 HUD 출현 횟수 예상(6)과 다름: {unlogged_hits}")

    new_game_raw = doc.to_bytes()
    new_crc = doc.stored_crc32

    repack_info = rebuild_with_game_bin(
        src_dir=backup_orig_dir,
        out_dir=out_dir,
        new_game_bin=new_game_raw,
        same_len_only=same_len,
    )

    report = {
        "schema_version": 1,
        "mode": mode,
        "replacement_count": len(records),
        "total_delta_bytes": sum(r["delta_bytes"] for r in records),
        "old_game_bin_size": len(game_raw),
        "new_game_bin_size": len(new_game_raw),
        "old_crc32": f"0x{old_crc:08x}",
        "new_crc32": f"0x{new_crc:08x}",
        "repack": repack_info,
        "replacements": records,
    }
    with (out_dir / "poc-report.json").open("w", encoding="utf-8", newline="") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return report


def apply_poc(out_dir: Path, game_dir: Path, report: dict) -> None:
    asset_data = game_dir / "Asset" / "data"
    if not (asset_data / "filemap.bin").is_file():
        raise FileNotFoundError(f"유효한 게임 폴더가 아닙니다: {game_dir}")
    for fn in report["repack"]["written_files"]:
        src = out_dir / fn
        dst = asset_data / fn
        shutil.copyfile(src, dst)
        print(f"APPLIED: {fn} -> Asset/data/{fn}")


def main() -> int:
    work = default_work_dir()
    parser = argparse.ArgumentParser(description="頭七 한글 출력 시험(PoC) 패처")
    parser.add_argument("--mode", choices=["same-len", "grow-len"], required=True)
    parser.add_argument(
        "--backup-dir",
        type=Path,
        default=work / "backups" / "original",
        help="원본 백업 폴더 (기본: backups/original)",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="드라이런 출력 폴더 (기본: build/poc-<mode>)",
    )
    parser.add_argument(
        "--game-dir",
        type=Path,
        default=None,
        help="스팀 게임 폴더 (--apply 사용 시 필수)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="주의: 이 옵션을 켜야만 --game-dir에 실제로 복사합니다.",
    )
    args = parser.parse_args()

    out_dir = args.out_dir or (work / "build" / f"poc-{args.mode}")
    if args.apply and args.game_dir is None:
        parser.error("--apply 옵션에는 --game-dir가 필요합니다.")
    if args.apply:
        _verify_backup_manifest(args.backup_dir.parent)

    report = build_poc(args.mode, args.backup_dir, out_dir)
    print(
        f"[POC {args.mode}] replacements={report['replacement_count']} "
        f"game_bin={report['old_game_bin_size']}->{report['new_game_bin_size']} "
        f"(delta={report['total_delta_bytes']:+d}B) "
        f"crc={report['old_crc32']}->{report['new_crc32']} "
        f"files={report['repack']['written_files']}"
    )
    if args.apply:
        apply_poc(out_dir, args.game_dir, report)
    else:
        print(f"[DRY-RUN] 스팀 폴더는 수정하지 않았습니다. 출력: {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
