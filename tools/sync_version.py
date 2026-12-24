"""판 번호를 `release.json` 한 곳에서 읽어 README 와 게시글 HTML 에 맞춰 넣어요.

  python tools/sync_version.py                 # 파일 이름의 판 번호 맞추기
  python tools/sync_version.py --zip 새.zip    # 만든 ZIP 의 용량 · SHA-256 까지 맞추기
  python tools/sync_version.py --check         # 바꾸지 않고, 어긋난 곳이 있으면 실패

한자 독음 자료의 판 번호는 `build_hanja_delta.py` 가, ZIP 과 latest.json 은 `build_release.py` 가 같은 파일에서 읽어요.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import re
from pathlib import Path

from pack import default_work_dir, sha256_file

ZIP_NAME_RE = re.compile(r"touqi-ko-patch-v\d+\.\d+\.\d+\.zip")


def load_release(work_dir: Path) -> dict:
    info = json.loads((work_dir / "release.json").read_text(encoding="utf-8"))
    if not re.fullmatch(r"\d+\.\d+\.\d+", str(info.get("version") or "")):
        raise ValueError("release.json 의 version 은 1.2.3 꼴이어야 해요.")
    return info


def zip_name(version: str) -> str:
    return f"touqi-ko-patch-v{version}.zip"


def sync(work_dir: Path, *, check: bool = False, zip_path: Path | None = None) -> list[str]:
    """고친(또는 고쳐야 할) 파일 이름들을 돌려줘요."""
    version = load_release(work_dir)["version"]
    name = zip_name(version)
    touched = []
    for fp in [work_dir / "README.md", *sorted((work_dir / "docs").glob("*.html"))]:
        old = fp.read_bytes().decode("utf-8")
        new = ZIP_NAME_RE.sub(name, old)
        new = re.sub(r'(최신 패치 받기 \(v|class="tq-ver"[^>]*>v)\d+\.\d+\.\d+', rf"\g<1>{version}", new)  # 받기 단추 · 머리의 판 표시
        if zip_path is not None:
            new = re.sub(r"SHA-256: [0-9a-f]{64}", f"SHA-256: {sha256_file(zip_path)}", new)
            new = re.sub(r"\d+\.\d\d MB", f"{zip_path.stat().st_size / 1048576:.2f} MB", new)
        if new != old:
            touched.append(fp.name)
            if not check:
                fp.write_bytes(new.encode("utf-8"))
    return touched


def main() -> int:
    ap = argparse.ArgumentParser(description="판 번호 맞추기")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--zip", type=Path, default=None)
    args = ap.parse_args()
    touched = sync(default_work_dir(), check=args.check, zip_path=args.zip)
    print(f"{'어긋난' if args.check else '고친'} 파일: {touched or '없음'}")
    return 1 if args.check and touched else 0


if __name__ == "__main__":
    raise SystemExit(main())
