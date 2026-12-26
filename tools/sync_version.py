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
from html.parser import HTMLParser
import json
import re
import zipfile
from pathlib import Path

from pack import default_work_dir, sha256_file

ZIP_NAME_RE = re.compile(r"touqi-ko-patch-v\d+\.\d+\.\d+\.zip")


def load_release(work_dir: Path) -> dict:
    info = json.loads((work_dir / "release.json").read_text(encoding="utf-8"))
    if not isinstance(info, dict) or not re.fullmatch(r"\d+\.\d+\.\d+", str(info.get("version") or "")):
        raise ValueError("release.json 의 version 은 1.2.3 꼴이어야 해요.")
    return info


def zip_name(version: str) -> str:
    return f"touqi-ko-patch-v{version}.zip"


class _ReleaseLinks(HTMLParser):
    """화면의 실제 받기 단추만 확인해요. 안내 안에 적어 둔 URL은 근거가 아니에요."""

    def __init__(self):
        super().__init__()
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        item = dict(attrs)
        if {"tq-pri", "tqs-btn1"}.intersection((item.get("class") or "").split()):
            self.hrefs.append(item.get("href"))


def _bundle_details(info: dict, path: Path, latest: Path | None) -> tuple[str, str]:
    version = info["version"]
    name = zip_name(version)
    if path.name != name:
        raise ValueError(f"이번 판 이름은 {name}이어야 해요.")
    latest = latest or path.with_name("latest.json")
    if not latest.is_file():
        raise ValueError("자동 갱신 공지가 없어요. ZIP 옆의 latest.json이나 --latest 경로를 확인해 주세요.")
    manifest = json.loads(latest.read_text(encoding="utf-8-sig"))
    if not isinstance(manifest, dict):
        raise ValueError("자동 갱신 공지 형식이 잘못됐어요.")
    with zipfile.ZipFile(path) as archive:
        if len(archive.namelist()) != len(set(archive.namelist())) or archive.testzip() is not None:
            raise ValueError("묶음 안에서 이름이 겹치거나 읽지 못한 파일이 있어요.")
        meta = json.loads(archive.read("patch-data/meta.json"))
    if not isinstance(meta, dict) or meta.get("patch_version") != version or meta.get("github_repo") != info["github_repo"]:
        raise ValueError("묶음의 판 번호·저장소가 release.json과 달라요.")
    size = path.stat().st_size
    digest = sha256_file(path)
    expected = {
        "version": version, "asset_name": name, "size_bytes": size, "sha256": digest, "notes_ko": info["notes_ko"],
        "download_url": f"https://github.com/{info['github_repo']}/releases/download/v{version}/{name}",
        "steam_buildid": meta.get("steam_buildid"),
    }
    if not expected["steam_buildid"] or any(manifest.get(key) != value for key, value in expected.items()):
        raise ValueError("자동 갱신 공지와 ZIP의 판·이름·크기·확인값·주소·설명이 맞지 않아요.")
    return digest, f"{size / 1048576:.2f} MB ({size:,} B)"


def sync(work_dir: Path, *, check: bool = False, zip_path: Path | None = None, latest: Path | None = None) -> list[str]:
    """빌드 전에는 표시를, --zip이 있으면 묶음과 공지·안내문을 대조해요."""
    info = load_release(work_dir)
    version = info["version"]
    name = zip_name(version)
    if latest is not None and zip_path is None:
        raise ValueError("--latest는 --zip과 함께 써 주세요.")
    if zip_path is not None:
        digest, size_text = _bundle_details(info, zip_path, latest)
    docs = work_dir / "docs"
    targets = {work_dir / "README.md": 0, docs / "kkangtong-post-tabs.html": 2, docs / "kkangtong-post-swipe.html": 1}
    changes = {}
    for fp, slots in targets.items():
        old = fp.read_bytes().decode("utf-8")
        lines = []
        for line in old.splitlines(keepends=True):
            if "**받을 파일**" in line or re.search(r'class="(?:tq|tqs)-hint"', line):
                line = ZIP_NAME_RE.sub(name, line)
            line = re.sub(r'(최신 패치 받기 \(v|class="(?:tq-ver|tqs-bv)"[^>]*>v)\d+\.\d+\.\d+', rf"\g<1>{version}", line)
            if zip_path is not None and slots and re.search(r'class="(?:tq|tqs)-(?:sha|ml)"', line):
                line = re.sub(r"SHA-256:\s*(?:[0-9a-fA-F]{64}|확인 중)", f"SHA-256: {digest}", line)
                line = re.sub(r"\d+\.\d+ MB(?: \([\d,]+ B\))?|묶음 크기 확인 중", size_text, line)
            lines.append(line)
        new = "".join(lines)
        if zip_path is not None:
            if name not in new or f"https://github.com/{info['github_repo']}/releases/latest" not in new:
                raise ValueError(f"{fp.name}의 받기 링크나 파일 이름을 확인해 주세요.")
            if slots:
                links = _ReleaseLinks()
                links.feed(new)
                links.close()
                if links.hrefs != [f"https://github.com/{info['github_repo']}/releases/latest"]:
                    raise ValueError(f"{fp.name}에서 실제 받기 단추가 이번 저장소를 가리키는지 확인해 주세요.")
            if slots and (new.count(f"SHA-256: {digest}") != slots or new.count(size_text) != slots
                          or "확인 중" in new or f"v{version}:" not in new or f"최신 패치 받기 (v{version})" not in new):
                raise ValueError(f"{fp.name}에 빠지거나 남은 판 안내가 있어요.")
            if not slots and f"**v{version}**" not in new:
                raise ValueError("README에 이번 판의 변경 안내가 없어요.")
        if new != old:
            changes[fp] = new.encode("utf-8")
    if changes and not check:
        from build_look import write_outputs
        write_outputs(changes)
    return [fp.name for fp in changes]


def main() -> int:
    ap = argparse.ArgumentParser(description="판 번호 맞추기")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--zip", type=Path, default=None)
    ap.add_argument("--latest", type=Path, default=None, help="ZIP과 따로 둔 자동 갱신 공지")
    args = ap.parse_args()
    try:
        touched = sync(default_work_dir(), check=args.check, zip_path=args.zip, latest=args.latest)
    except (OSError, ValueError, RuntimeError, KeyError, zipfile.BadZipFile) as exc:
        print(f"판 안내를 맞추지 못했어요. {exc}", file=sys.stderr)
        return 1
    print(f"{'어긋난' if args.check else '고친'} 파일: {touched or '없음'}")
    return 1 if args.check and touched else 0


if __name__ == "__main__":
    raise SystemExit(main())
