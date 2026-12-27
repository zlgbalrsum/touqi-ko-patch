"""한패(한국어 패치) 자료가 어디 있는지 찾는 곳. 모드팩의 모든 모듈이 여기 함수만 써요.

읽을 수 있는 배치는 네 가지예요.
  1. 개발 저장소        `touqi/{tools,translations,images,backups}` + `touqi/mods`
  2. 배포 ZIP           `touqi-ko-patch/{scripts,patch-data,backup}` + `touqi-ko-patch/mods`
  3. 자동 업데이트 뒤    `touqi-ko-patch/updates/vX.Y.Z/{scripts,patch-data,mods}` + `touqi-ko-patch/backup`
  4. 옛 배치            모드팩을 한패 옆 폴더에 따로 둔 v1.0.x 방식, 또는 환경변수 `TOUQI_KO_DIR`

모드팩의 원본 백업과 적용 기록은 한패 백업 폴더 안 `mods/` 에 둬요. 판이 바뀌어도 자리가 안 바뀌어요.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

MODS_DIR = Path(__file__).resolve().parent
STEAM_VERIFY = "Steam 라이브러리 → 게임 우클릭 → 속성 → 설치된 파일 → 「게임 파일 무결성 검사」"


def env_path(name: str) -> Path | None:
    """경로 환경변수를 읽어요. `set X="D:/경로"`처럼 따옴표 · 공백이 섞여 들어온 값도 받아요."""
    raw = (os.environ.get(name) or "").strip().strip('"').strip("'").strip()
    return Path(raw) if raw else None


def _pick(root: Path, *rels: str) -> Path:
    """있는 첫 폴더. 하나도 없으면 첫 번째 이름을 돌려줘요(오류 안내에 쓰여요)."""
    cands = [root / rel for rel in rels]
    return next((c for c in cands if c.is_dir()), cands[0])


def tools_dir(touqi_dir: Path) -> Path:
    return _pick(Path(touqi_dir), "tools", "scripts")


def translations_dir(touqi_dir: Path) -> Path:
    return _pick(Path(touqi_dir), "translations", "patch-data")


def images_dir(touqi_dir: Path) -> Path:
    return _pick(Path(touqi_dir), "images/all", "patch-data/images")


def pixel_font_dir(touqi_dir: Path) -> Path:
    return _pick(Path(touqi_dir), "fonts/built-size24", "patch-data/fonts")


def hanja_image_manifest(touqi_dir: Path) -> dict[str, Path]:
    """이름을 한자 독음으로 적은 그림들(`{논리 경로 또는 주소: 파일}`). 없으면 빈 사전이에요."""
    root = Path(touqi_dir)
    folder = _pick(root, "images/hanja", "patch-data/images-hanja")
    # 개발 저장소에는 따로 목록이 없어서 전체 목록에서 같은 이름의 그림만 골라요
    for manifest in (folder / "manifest.json", images_dir(root) / "manifest.json"):
        if folder.is_dir() and manifest.is_file():
            items = json.loads(manifest.read_text(encoding="utf-8"))
            return {k: folder / v for k, v in items.items() if (folder / v).is_file()}
    return {}


def load_glossary(touqi_dir: Path) -> dict:
    """용어집. 배포 ZIP 의 간단한 꼴(`{원문: 한국어}`)도 저장소 꼴(`{원문: {ko, ...}}`)로 맞춰 돌려줘요."""
    raw = json.loads((translations_dir(touqi_dir) / "glossary.json").read_text(encoding="utf-8"))
    speakers = {zh: ({"ko": v} if isinstance(v, str) else v) for zh, v in (raw.get("speakers") or {}).items()}
    return {**raw, "speakers": speakers, "terms": raw.get("terms") or []}


def load_companion_notes(touqi_dir: Path) -> dict:
    """컴패니언의 인물 설명 · 용어 풀이. 없는 옛 한패면 빈 것을 돌려줘요."""
    fp = translations_dir(touqi_dir) / "companion-notes.json"
    obj = json.loads(fp.read_text(encoding="utf-8")) if fp.is_file() else {}
    return {"speakers": obj.get("speakers") or {}, "terms": obj.get("terms") or []}


def companion_source_sha(touqi_dir: Path) -> str:
    """컴패니언 자료를 만드는 한패 파일의 지문. 달라지면 자료를 새로 만들어요."""
    h = hashlib.sha256(b"companion-speakers-v2\0")  # 예전 배포판에서 만든 누락 명단도 갱신해요.
    for name in ("companion-notes.json", "glossary.json", "glossary-hanja.json", "translations-hanja-delta.json", "translations.json"):
        fp = translations_dir(touqi_dir) / name
        h.update(name.encode() + (fp.read_bytes() if fp.is_file() else b"-"))
    return h.hexdigest()


def install_root(touqi_dir: Path) -> Path:
    """`updates/vX.Y.Z` 안에서 실행 중이면 사용자가 압축을 푼 바깥 폴더를 돌려줘요."""
    d = Path(os.path.abspath(touqi_dir))
    return d.parent.parent if d.parent.name == "updates" else d


def backups_dir(touqi_dir: Path) -> Path:
    d = Path(touqi_dir)
    # 바깥 폴더의 백업이 먼저예요. updates/vX.Y.Z 안에 생긴 빈 backup 이 진짜 백업을 가리면 안 돼요
    places = [root / name for root in dict.fromkeys((install_root(d), d)) for name in ("backups", "backup")]
    for place in places:
        if (place / "manifest.json").is_file():
            return place
    for place in places:
        if place.is_dir():
            return place
    return install_root(d) / ("backup" if (d / "scripts").is_dir() else "backups")


def original_dir(touqi_dir: Path) -> Path:
    return backups_dir(touqi_dir) / "original"


def mod_state_dir(touqi_dir: Path) -> Path:
    return backups_dir(touqi_dir) / "mods"


def has_tools(touqi_dir: Path) -> bool:
    return (tools_dir(touqi_dir) / "pack.py").is_file()


def ensure_tools_on_path(touqi_dir: Path) -> None:
    path = str(tools_dir(touqi_dir).resolve())
    if path not in sys.path:
        sys.path.insert(0, path)


def discover_touqi_dir(mods_dir: Path = MODS_DIR) -> Path:
    """한패 폴더를 찾아요. 같은 저장소 · 같은 ZIP 이 먼저고, 없을 때만 옛 배치를 봐요."""
    own = Path(mods_dir).parent
    # 배포 ZIP 은 그대로 쓰고, 저장소 사본은 원본 백업까지 갖춘 작업 폴더일 때만 써요
    if has_tools(own) and ((own / "patch-data").is_dir() or (backups_dir(own) / "manifest.json").is_file()):
        return own
    env = env_path("TOUQI_KO_DIR")
    if env is not None and env.is_dir():
        return env
    if has_tools(own):
        return own
    for cand in (own / "touqi", own / "touqi-ko-patch", *sorted(own.glob("touqi-ko-patch*"), reverse=True)):
        if cand.is_dir() and has_tools(cand):
            return cand
    return own / "touqi-ko-patch"


def pack_version(touqi_dir: Path | None = None) -> str:
    """합친 판 번호. 저장소는 `release.json`, 배포 ZIP 은 `patch-data/meta.json` 이 원본이에요."""
    own = MODS_DIR.parent if touqi_dir is None else Path(touqi_dir)
    for rel, key in (("release.json", "version"), ("patch-data/meta.json", "patch_version")):
        try:
            return str(json.loads((own / rel).read_text(encoding="utf-8"))[key])
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return "알 수 없음"


# ---- ZIP 에 함께 든 파이썬(`python/`)
# 그 안에는 pip 와 부품이 없어요. 부품은 바깥 폴더의 `python-parts/` 에 한 번만 받아 두고 판이 바뀌어도 이어 써요


def bundled_python() -> bool:
    """지금 도는 파이썬이 ZIP 에 함께 든 것인지."""
    return (Path(sys.executable).parent / "touqi-python.txt").is_file()


def _parts_dir() -> Path:
    tag = f"cp{sys.version_info[0]}{sys.version_info[1]}"
    return install_root(MODS_DIR.parent) / "python-parts" / tag


def use_parts() -> None:
    """받아 둔 부품을 불러 쓸 수 있게 해요. 따로 깐 파이썬이면 아무 일도 안 해요."""
    path = str(_parts_dir())
    if bundled_python() and path not in sys.path and Path(path).is_dir():
        sys.path.append(path)


def pip_command() -> list[str]:
    if not bundled_python():
        return [sys.executable, "-m", "pip"]
    wheel = next(iter(sorted(Path(sys.executable).parent.glob("pip-*.whl"))), None)
    if wheel is None:
        raise RuntimeError("부품을 받는 도구(pip)가 python 폴더에 없어요. ZIP 을 새 폴더에 다시 풀어 주세요.")
    return [sys.executable, "-s", "-X", "utf8", str(wheel / "pip")]


def pip_target() -> list[str]:
    return ["--target", str(_parts_dir()), "--upgrade", "--no-warn-script-location"] if bundled_python() else []


use_parts()


def problem(touqi_dir: Path) -> str | None:
    """한패 폴더를 쓸 수 없으면 해결 방법이 담긴 안내문을, 괜찮으면 None 을 돌려줘요."""
    if has_tools(touqi_dir):
        return None
    return (
        f"한국어 패치 폴더를 찾지 못했어요: {touqi_dir}\n"
        "  - 릴리스 ZIP 을 새로 받아 압축을 모두 풀고 install.bat 을 먼저 실행해 주세요. "
        "모드팩(mods 폴더)은 한국어 패치 폴더 안에 그대로 두어야 해요.\n"
        "  - 다른 곳에 두었다면 환경변수 TOUQI_KO_DIR(한패 폴더) · TOUQI_STEAM_DIR(게임 폴더)로 알려 주세요."
    )
