"""저장 칸에 나오는 장소 이름 시험. 원작 자료가 있으면 게임의 이름이 표에 다 있는지까지 봐요.

    python -B mods/tests/test_story_names.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "mods" / "tests"), str(ROOT / "tools")]

from apply_translations import apply_maps_to_orgdat, load_story_names, story_name_id  # noqa: E402
from make_batches import CJK_RE  # noqa: E402
from materials import use_main_checkout  # noqa: E402
from orgdat import OrgDat  # noqa: E402
from pack import GAME_BIN_PATH, extract_logical_file  # noqa: E402

use_main_checkout()
TRANSLATIONS = ROOT / "translations"
MODES = ("pinyin", "hanja")
SLOT_WIDTH = 11.0  # 저장 칸 하나에 들어가는 글자 수(전각 기준)


def _width(text: str) -> float:
    return sum(0.5 if ord(ch) < 0x80 else 1 for ch in text)


def test_table_is_clean_and_fits_the_slot() -> None:
    rows = json.loads((TRANSLATIONS / "story-names.json").read_text(encoding="utf-8"))["names"]
    assert len({r["key"] for r in rows}) == len(rows) > 300
    for mode in MODES:
        for key, name in load_story_names(TRANSLATIONS, mode).items():
            assert name.strip() == name and name and not CJK_RE.search(name), (key, name)
            assert _width(name) <= SLOT_WIDTH, (key, name)


def test_names_are_replaced_when_building() -> None:
    table = {story_name_id("旧名"): "옛 이름"}
    doc = SimpleNamespace(title="", story_title="", stories=[SimpleNamespace(name=n, events=[]) for n in ("旧名", "没有", "A-1")],
                          system=SimpleNamespace(chat_profiles=[], get_custom_ui_slice=lambda: b"", custom_ui_start=0, custom_ui_end=0, raw=b""))
    import apply_translations

    keep = apply_translations.apply_custom_ui_same_len, apply_translations.collect_path_t_var_ids
    apply_translations.apply_custom_ui_same_len = lambda *_a, **_k: {}
    apply_translations.collect_path_t_var_ids = lambda _doc: set()
    try:
        stats = apply_maps_to_orgdat(doc, {}, {}, {}, {}, story_names=table)
    finally:
        apply_translations.apply_custom_ui_same_len, apply_translations.collect_path_t_var_ids = keep
    assert [s.name for s in doc.stories] == ["옛 이름", "没有", "A-1"]
    assert (stats["story_name_applied"], stats["story_name_untranslated"]) == (1, 1)


def test_every_name_in_the_game_is_translated() -> None:
    orig = Path(os.environ.get("TOUQI_KO_DIR") or ROOT) / "backups" / "original"
    if not (orig / "filemap.bin").is_file():
        print("[SKIP] 원작 백업이 없어 게임 전체 대조는 건너뛰었어요")
        return
    raw, _, _ = extract_logical_file(GAME_BIN_PATH, orig)
    for mode in MODES:
        doc = OrgDat.from_bytes(raw)
        stats = apply_maps_to_orgdat(doc, {}, {}, {}, {}, name_mode=mode, story_names=load_story_names(TRANSLATIONS, mode))
        assert not stats.get("story_name_untranslated"), stats
        again = OrgDat.from_bytes(doc.to_bytes(), verify_crc=True)
        assert len(again.stories) == len(doc.stories) and not [s.name for s in again.stories if CJK_RE.search(s.name)]


def main() -> int:
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"[PASS] {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
