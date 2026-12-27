"""두칠 색 원본(`mods/look/look.json`)을 바꾼 뒤 한 번 돌려요. 파일로 굳혀 둔 그림과 폰 안내를 다시 만들어요.

  python -B tools/build_look.py          # docs/head.svg · docs/readme/*.svg · mods/assets/phone/guide.html
  python -B tools/build_look.py --check  # 바꾸지 않고, 색 원본과 어긋났으면 실패

모드 창과 컴패니언은 켤 때마다 원본을 읽어서 따로 할 일이 없어요. README 그림은 `build_readme_art.py` 가 그려요(fonttools · brotli 필요).
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
from pathlib import Path

import build_phone_guide
import build_readme_art
from mods_link import write_atomic
from restore import SwapTxn

ROOT = Path(__file__).resolve().parent.parent


def write_outputs(files: dict[Path, bytes]) -> None:
    """재료가 모두 갖춰진 뒤에만 쓰고, 하나라도 실패하면 이번 묶음을 되돌려요."""
    txn = SwapTxn()
    try:
        for fp, raw in files.items():
            previous = fp.with_name(fp.name + txn.SUFFIX)
            if fp.is_symlink() or previous.exists() or previous.is_symlink():
                raise ValueError(f"{fp.name}에 바로 가기나 이전 복구 사본이 있어요. 먼저 확인해 주세요.")
            fp.parent.mkdir(parents=True, exist_ok=True)
            txn.protect(fp)
            write_atomic(fp, raw)
    except BaseException:
        failed = txn.rollback()
        if failed:
            raise RuntimeError(f"복구하지 못한 파일이 있어요. 이전 사본을 확인해 주세요. {', '.join(failed)}")
        raise
    txn.commit()


def main() -> int:
    ap = argparse.ArgumentParser(description="색 원본에서 머리 그림과 폰 안내 다시 만들기")
    ap.add_argument("--check", action="store_true", help="바꾸지 않고 색 원본과 같은지만 봐요")
    check = ap.parse_args().check
    try:
        files = {ROOT / rel: svg.encode("utf-8") for rel, svg in build_readme_art.every().items()} | {build_phone_guide.OUT: build_phone_guide.render_html().encode("utf-8")}
        if not check:
            write_outputs(files)
        bad = False
        for fp, data in files.items():
            same = fp.is_file() and fp.read_bytes().replace(b"\r\n", b"\n") == data
            bad |= not same
            print(f"{'같아요' if same else '달라요 — python -B tools/build_look.py 를 돌려 주세요'}: {fp.relative_to(ROOT).as_posix()}")
        return int(bad)
    except (OSError, ValueError, KeyError, TypeError, ImportError, RuntimeError) as exc:
        print(f"머리 그림과 폰 안내를 확인하지 못했어요. 색 원본과 글꼴·그림을 확인해 주세요. {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
