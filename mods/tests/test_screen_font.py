"""화면 글꼴(조선굴림 · 내 글꼴) 고르기와 게임에 넘기는 값을 확인해요. 게임은 안 켜요."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "mods"), str(ROOT / "tools"), str(Path(__file__).resolve().parent)]
import mods_link  # noqa: E402  (mod_manager 가 원래 폴더의 도구를 앞에 두기 전에 이 폴더 것을 읽어요)
import mod_manager  # noqa: E402
from ingame import screen_font as sf  # noqa: E402
from node_suite import run_node_suite  # noqa: E402


def test_bundled_font_is_untouched() -> None:
    assert sf.source("chosungu", Path(".")) == sf.CHOSUNGU, "받은 그대로여야 해요(지문 대조)"
    note = (sf.CHOSUNGU.parent / "LICENSE.txt").read_text(encoding="utf-8")
    assert "배포된 형태 그대로 사용해야 합니다" in note and "event.chosun.com" in note
    entry = sf.index_entry("chosungu", Path("."))
    assert entry["label"] == "조선굴림" and 0.2 < entry["space"] < 0.4
    assert "—" in entry["lacks"] and "가" not in entry["lacks"] and "?" not in entry["lacks"]


def test_every_dialogue_letter_shows_in_the_first_look() -> None:
    """맑은 고딕에도 게임의 다른 글꼴에도 없는 글자는 빠짐없이 도트로 메워요. 윈도우의 같은 글꼴로 봐요."""
    from unittest import SkipTest

    from apply_translations import load_all_done

    fonts = Path("C:/Windows/Fonts")
    if not (fonts / "malgun.ttf").is_file():
        raise SkipTest("맑은 고딕이 없어요")
    said = set("".join(t for part in load_all_done(ROOT / "translations/done")[:3] for t in part.values()))
    said = {ch for ch in said if ord(ch) > 32}
    for faces in (True, False):
        gaps = set(sf.gaps(fonts, faces))
        shown = set().union(*(sf.characters(p.read_bytes()) for n in sf.GAME_FONTS if n not in ("msyh.ttc", "msyi.ttf") and (p := fonts / n).is_file()))
        shown |= sf.characters((sf.FACES / "faces.ttf" if faces else fonts / "msyi.ttf").read_bytes())
        lost = {ch for ch in said if ord(ch) not in shown and ch not in gaps}
        assert not lost, sorted(hex(ord(c)) for c in lost)
        assert set("\uff9f\uff70\u309c\uff89") <= gaps and "가" not in gaps
    assert sf.gaps(fonts / "없는폴더", True) == "", "글꼴을 못 읽으면 엉뚱한 글자를 도트로 바꾸지 않아요"


def test_own_font_is_checked_and_kept() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        state = Path(tmp)
        for bad in (b"MZ" + b"\0" * 5000, b"\x00\x01\x00\x00" + b"\0" * 5000, b""):
            try:
                sf.save_own(state, bad, "x.ttf")
            except ValueError:
                continue
            raise AssertionError("글꼴이 아닌 파일을 받았어요")
        try:
            sf.source("own", state)
        except ValueError as exc:
            assert "먼저 넣어" in str(exc)
        else:
            raise AssertionError("넣지 않은 글꼴을 골랐는데 지나갔어요")
        data = sf.CHOSUNGU.read_bytes()
        assert sf.save_own(state, data, "나의 글꼴.ttf")["name"] == "나의 글꼴"
        assert sf.source("own", state).read_bytes() == data
        assert sf.index_entry("own", state)["label"] == "나의 글꼴"


def test_file_goes_in_as_is_and_comes_back() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        game, touqi = Path(tmp) / "game", Path(tmp) / "touqi"
        (game / "Asset/font").mkdir(parents=True)
        (touqi / "backups/original").mkdir(parents=True)
        slot, malgun = game / "Asset/font/msyh.ttc", game / "Asset/font/malgun.ttf"
        malgun.write_bytes(b"malgun")
        slot.write_bytes(b"malgun")
        (touqi / "backups/msyh.ttc").write_bytes(b"yahei")
        for src, want in ((sf.CHOSUNGU, sf.CHOSUNGU.read_bytes()), (None, b"malgun")):
            mod_manager._prepare_and_apply_engine_and_msyh(game, touqi, dry_run=False, log=lambda _m: None, font_src=src)
            assert slot.read_bytes() == want
        assert malgun.read_bytes() == b"malgun" and (touqi / "backups/msyh.ttc").read_bytes() == b"yahei"


def _game(tmp: str) -> Path:
    game = Path(tmp) / "game"
    (game / "Asset/font").mkdir(parents=True)
    (game / "Asset/mod").mkdir()
    (game / "Asset/font/msyi.ttf").write_bytes(b"yi font")
    (game / "Asset/mod/mod-index.json").write_text('{"v": 2, "installed_files": {}}', encoding="utf-8")
    return game


def test_collected_fonts_go_in_and_the_game_file_comes_back() -> None:
    """몇 번을 다시 깔아도 원본을 잃지 않고, 빼면 한 바이트도 다르지 않아요."""
    faces = sf.FACES / "faces.ttf"
    with tempfile.TemporaryDirectory() as tmp:
        game = _game(tmp)
        slot, keep = game / "Asset/font/msyi.ttf", game / "Asset/mod/msyi.original.ttf"
        assert mods_link.faces_fit(game) and not mods_link.is_faces(slot)
        assert mods_link.place_faces(game, faces) and slot.read_bytes() == faces.read_bytes() and keep.read_bytes() == b"yi font"
        assert not mods_link.place_faces(game, faces), "이미 들어 있으면 다시 안 써요"
        older = Path(tmp) / "older.ttf"  # 옛 판의 모음이 들어 있어도 우리 것으로 알아보고 원본은 그대로 둬요
        older.write_bytes(faces.read_bytes() + b"old")
        mods_link.place_faces(game, older)
        assert mods_link.place_faces(game, faces) and keep.read_bytes() == b"yi font"
        (keep.parent / "mod-index.json").write_text('{"v":2,"faces":{"probe":["x",1]}}', encoding="utf-8")
        slot.write_bytes(b"new yi font")  # Steam 이 새 판의 원본으로 되돌려 놓은 뒤
        assert mods_link.place_faces(game, faces) and keep.read_bytes() == b"new yi font"
        mods_link.remove_assets(game, settings=True)
        assert slot.read_bytes() == b"new yi font" and not (game / "Asset/mod").exists()


def test_collected_fonts_leave_when_the_original_is_gone() -> None:
    """원본을 못 찾으면 모음을 그대로 두고 알려요. 원래 게임 파일만 있을 때는 손대지 않아요."""
    with tempfile.TemporaryDirectory() as tmp:
        game = _game(tmp)
        slot = game / "Asset/font/msyi.ttf"
        assert not mods_link.restore_faces(game) and slot.read_bytes() == b"yi font"
        mods_link.place_faces(game, sf.FACES / "faces.ttf")
        (game / "Asset/mod/msyi.original.ttf").rename(Path(tmp) / "lost.ttf")
        assert not mods_link.restore_faces(game) and mods_link.is_faces(slot)
        slot.write_bytes(b"yi font")  # 무결성 검사로 원본이 돌아온 뒤에는 그대로 둬요
        assert not mods_link.restore_faces(game) and slot.read_bytes() == b"yi font"


def test_lost_or_linked_font_does_not_cost_the_backup() -> None:
    """글꼴 자리가 사라지거나 바로 가기가 돼도 보관본을 버리지 않아요."""
    from unittest.mock import patch

    with tempfile.TemporaryDirectory() as tmp:
        game = _game(tmp)
        slot = game / mods_link.FACE_SLOT
        keep = game / "Asset/mod" / mods_link.FACE_KEEP
        faces = sf.FACES / "faces.ttf"
        mods_link.place_faces(game, faces)
        for linked in (slot, slot.parent, slot.parent.parent, keep, keep.parent):
            with patch.object(mods_link, "_is_link", side_effect=lambda path: path == linked):
                assert not mods_link.restore_faces(game)
                assert not mods_link.faces_fit(game)
                assert keep.read_bytes() == b"yi font" and mods_link.is_faces(slot)
        (keep.parent / "mod-index.json").write_text('{"v":2,"faces":{"probe":["x",1]}}', encoding="utf-8")
        slot.rename(Path(tmp) / "lost-slot.ttf")
        assert mods_link.restore_faces(game)
        assert slot.read_bytes() == b"yi font" and not keep.exists()


def test_unrelated_backup_is_not_removed() -> None:
    """글꼴 모음을 넣은 적 없이 이름만 같은 파일이 있어도 손대지 않아요."""
    with tempfile.TemporaryDirectory() as tmp:
        game = _game(tmp)
        keep = game / "Asset/mod" / mods_link.FACE_KEEP
        keep.write_bytes(b"unrelated")
        assert not mods_link.restore_faces(game)
        assert keep.read_bytes() == b"unrelated"
        assert not mods_link.faces_fit(game)
        keep.write_bytes(b"yi font")
        assert not mods_link.restore_faces(game) and keep.read_bytes() == b"yi font"


def test_deploy_with_a_clashing_font_leaves_the_slot_alone() -> None:
    """처음부터 내 글꼴과 자리 충돌이 있으면 고를 수 없는 모음을 게임에 설치하지 않아요."""
    from ingame import patch_ingame_menu as menu

    with tempfile.TemporaryDirectory() as tmp:
        root, game = Path(tmp), _game(tmp)
        slot, keep = game / mods_link.FACE_SLOT, game / "Asset/mod" / mods_link.FACE_KEEP
        result = menu.deploy_loose_assets(root, game, ROOT / "mods", skins=False, screen={"engineFont": {"clash": True}})
        assert "fonts/faces" not in result["compact_index"]["have"]
        assert slot.read_bytes() == b"yi font" and not keep.exists()
        result = menu.deploy_loose_assets(root, game, ROOT / "mods", skins=False)
        assert "fonts/faces" in result["compact_index"]["have"]
        assert mods_link.is_faces(slot) and keep.read_bytes() == b"yi font"
        assert mods_link.restore_faces(game) and slot.read_bytes() == b"yi font"


def test_table_reaches_the_game_and_clashing_own_font_is_told() -> None:
    info = sf.faces_table()
    assert info and set(info["map"]) == {"notosans", "presentation", "notoserif", "hahmlet", "gowunbatang", "gowundodum", "jua", "gaegu", "gamjaflower"}
    assert not sf._clashes(sf.characters(sf.CHOSUNGU.read_bytes()))
    assert sf._clashes({ord(info["map"]["jua"][info["chars"].index("가")])})


def test_steam_replacement_then_restore_and_install_again() -> None:
    """Steam이 원본을 바꾼 뒤 원복해도 새 원본이 남고, 다시 설치하면 새 원본을 챙겨요."""
    from ingame import patch_ingame_menu as menu

    with tempfile.TemporaryDirectory() as tmp:
        root, game = Path(tmp), _game(tmp)
        slot, keep = game / mods_link.FACE_SLOT, game / "Asset/mod" / mods_link.FACE_KEEP
        menu.deploy_loose_assets(root, game, ROOT / "mods", skins=False)
        slot.write_bytes(b"new yi font")
        mods_link.remove_assets(game, settings=False)
        assert not keep.exists() and slot.read_bytes() == b"new yi font"
        result = menu.deploy_loose_assets(root, game, ROOT / "mods", skins=False)
        assert "fonts/faces" in result["compact_index"]["have"] and mods_link.is_faces(slot)
        assert keep.read_bytes() == b"new yi font"
        mods_link.remove_assets(game, settings=False)
        assert slot.read_bytes() == b"new yi font"


def test_unexpected_backup_after_index_write_is_kept() -> None:
    """설치 전부터 둔 파일과 설치 목록을 쓴 직후 생긴 파일을 모두 지켜요."""
    from unittest.mock import patch
    from ingame import patch_ingame_menu as menu

    for late in (False, True):
        with tempfile.TemporaryDirectory() as tmp:
            root, game = Path(tmp), _game(tmp)
            slot, keep = game / mods_link.FACE_SLOT, game / "Asset/mod" / mods_link.FACE_KEEP
            if late:
                original = mods_link.place_faces

                def insert(*args, **kwargs):
                    keep.write_bytes(b"own")
                    return original(*args, **kwargs)

                with patch.object(mods_link, "place_faces", insert):
                    try:
                        menu.deploy_loose_assets(root, game, ROOT / "mods", skins=False)
                    except OSError:
                        pass
                    else:
                        raise AssertionError("설치 중에 생긴 보관본을 덮어썼어요")
            else:
                keep.write_bytes(b"own")
            retry = menu.deploy_loose_assets(root, game, ROOT / "mods", skins=False)
            assert "fonts/faces" not in retry["compact_index"]["have"]
            mods_link.remove_assets(game, settings=False)
            assert keep.read_bytes() == b"own" and slot.read_bytes() == b"yi font"


def test_interrupted_backup_upgrade_retries_and_preserves_edits() -> None:
    """원본 교체 전후에 끊겨도 다시 설치하고, 직접 바꾼 보관본은 지워지지 않아요."""
    from ingame import patch_ingame_menu as menu

    for phase in ("keep", "slot"):
        with tempfile.TemporaryDirectory() as tmp:
            root, game = Path(tmp), _game(tmp)
            slot, keep = game / mods_link.FACE_SLOT, game / "Asset/mod" / mods_link.FACE_KEEP
            menu.deploy_loose_assets(root, game, ROOT / "mods", skins=False)
            slot.write_bytes(b"new yi font")

            def interrupt(path):
                if path == (keep if phase == "keep" else slot):
                    raise InterruptedError

            try:
                menu.deploy_loose_assets(root, game, ROOT / "mods", skins=False, before_replace=interrupt)
            except InterruptedError:
                pass
            else:
                raise AssertionError("중단할 자리를 지나갔어요")
            menu.deploy_loose_assets(root, game, ROOT / "mods", skins=False)
            assert mods_link.is_faces(slot) and keep.read_bytes() == b"new yi font"
            keep.write_bytes(b"own")
            slot.write_bytes(b"newer yi font")
            menu.deploy_loose_assets(root, game, ROOT / "mods", skins=False)
            mods_link.remove_assets(game, settings=False)
            assert keep.read_bytes() == b"own" and slot.read_bytes() == b"newer yi font"


def test_sharp_text_in_fake_engine() -> None:
    result = run_node_suite(Path(__file__).with_name("sharp_text_suites.js"))
    assert result["ok"] and result["tests"] > 0, result
    print(f'선명한 글자 {result["tests"]}건을 통과했어요.')


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"[PASS] {name}")
