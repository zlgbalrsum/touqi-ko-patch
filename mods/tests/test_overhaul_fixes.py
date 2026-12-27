"""《두칠(頭七)》 모드팩 견고성(overhaul) 회귀 시험.

주입 idempotent · 백업 오염 방지 · 롤백 · 경로/인코딩 · 컴패니언 서버 경계 처리를 검증합니다.

- 실제 Steam 게임 폴더와 세이브에는 단 1바이트도 쓰지 않습니다(전부 임시 폴더의 가짜 게임 폴더).
- 한글패치 폴더(`../touqi` 등)는 읽기 전용으로만 쓰고, 없으면 해당 시험은 SKIP 처리합니다(git 작업 사본에서는 원래 폴더를 스스로 찾아요).
- 임시 폴더 위치는 환경변수 `TOUQI_TEST_TMP`로 바꿀 수 있고, 지정하면 시험 뒤에도 지우지 않습니다.

실행: `python -B tests/test_overhaul_fixes.py`
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import atexit
import contextlib
import hashlib
import http.client
import io
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import traceback
import types
from pathlib import Path
from typing import Callable

MODS_DIR = Path(__file__).resolve().parent.parent
COMPANION_DIR = MODS_DIR / "companion"
for _p in (str(MODS_DIR), str(COMPANION_DIR), str(MODS_DIR / "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from materials import use_main_checkout  # noqa: E402

use_main_checkout()

import mod_manager as mm  # noqa: E402
from ingame import patch_ingame_menu as pim  # noqa: E402
from ingame import xor_codec as xc  # noqa: E402

TOUQI_DIR = mm.discover_touqi_dir()
HAS_TOUQI = (mm._touqi_tools_dir(TOUQI_DIR) / "pack.py").is_file() and (
    mm._touqi_backups_dir(TOUQI_DIR) / "manifest.json"
).is_file()

_KEEP_TMP = bool(os.environ.get("TOUQI_TEST_TMP"))
TMP_ROOT = Path(tempfile.mkdtemp(prefix="touqi_overhaul_", dir=os.environ.get("TOUQI_TEST_TMP") or None))
if not _KEEP_TMP:
    atexit.register(shutil.rmtree, TMP_ROOT, ignore_errors=True)  # 도중에 멈춰도 치워요
# 시험이 부르는 제품 코드 · 자식 프로세스의 임시 파일도 시험 상자 안에 둬요. 진짜 임시 폴더에 아무것도 안 남겨요
(TMP_ROOT / "temp").mkdir()
os.environ.update(TEMP=str(TMP_ROOT / "temp"), TMP=str(TMP_ROOT / "temp"), TMPDIR=str(TMP_ROOT / "temp"))
tempfile.tempdir = str(TMP_ROOT / "temp")


class Skip(Exception):
    pass

OLD_SKIN_SHADER = b"// normal.cmgl of a retired skin\r\n"  # 진짜 옛 셰이더는 이제 해시로만 알아봐요

def _tmp(name: str) -> Path:
    d = TMP_ROOT / name
    d.mkdir(parents=True, exist_ok=True)
    return d


def _need_touqi() -> None:
    if not HAS_TOUQI:
        raise Skip(f"한글패치 폴더가 없어 건너뜀: {TOUQI_DIR}")


def _raises(exc_type: type[BaseException] | tuple[type[BaseException], ...], fn: Callable[[], object]) -> BaseException:
    try:
        fn()
    except exc_type as exc:  # noqa: PERF203
        return exc
    except BaseException as exc:
        raise AssertionError(f"{exc_type} 예외를 기대했지만 {type(exc).__name__}: {exc}") from exc
    raise AssertionError(f"{exc_type} 예외를 기대했지만 예외가 나지 않았어요")


# ---------------------------------------------------------------------------
# 합성 engine.cg (원작 에셋 없이 앵커 64바이트 + 임의 JS, 임의 키)
# ---------------------------------------------------------------------------

_SYN_KEY = bytes((i * 37 + 11) % 256 for i in range(32))


def _syn_engine_js(tag: str) -> str:
    head = (xc.ENGINE_ANCHOR_0_32 + xc.ENGINE_ANCHOR_32_64).decode("ascii")
    return head + "ge(t,e,i)}}\nvar __base_tag__=" + json.dumps(tag) + ";\n"


def _make_fake_steam(root: Path, tag: str = "v1") -> Path:
    steam = root / "fake_steam"
    (steam / "Asset" / "script").mkdir(parents=True, exist_ok=True)
    (steam / "Asset" / "shader").mkdir(parents=True, exist_ok=True)
    (steam / "Asset" / "script" / "engine.cg").write_bytes(xc.encrypt_engine_cg(_syn_engine_js(tag), _SYN_KEY))
    (steam / "Asset" / "shader" / "bitmap.cmgl").write_bytes(pim.BITMAP_ORIGINAL_CANONICAL)
    return steam


def _install(root: Path, steam: Path, **kw: object) -> dict:
    return pim.install_ingame_runtime(root / "no_touqi", steam, root / "empty_mods", root / "fake_backup", **kw)


# ---------------------------------------------------------------------------
# 1. 주입 idempotent
# ---------------------------------------------------------------------------


def test_01_strip_recovers_half_injected_tail() -> None:
    base = _syn_engine_js("half")
    # 종료 표식 없이 잘린 블록(반쯤 주입): 블록은 항상 파일 끝에 붙으므로 시작 표식부터 잘라내면 원래 본문이에요
    half = base + pim.MARKER_BEGIN + "\n(function(){ var broken = "
    assert pim.strip_mod_runtime(half) == base
    # 시작 표식 없이 종료 표식만 남은 찌꺼기도 본문만 남겨요
    stray = base + pim.MARKER_END
    assert pim.strip_mod_runtime(stray) == base
    # 정상 블록 뒤에 잘린 블록이 또 붙은 경우
    both = base + pim.MARKER_BEGIN + "\nvar a=1;\n" + pim.MARKER_END + pim.MARKER_BEGIN + "\nvar b="
    assert pim.strip_mod_runtime(both) == base
    # 반쯤 주입된 본문 위에 새로 주입해도 블록은 정확히 하나
    out = pim.inject_mod_runtime(half, runtime_js="var ok=1;")
    assert out.count(pim.MARKER_BEGIN) == 1 and out.count(pim.MARKER_END) == 1
    assert out.endswith(pim.MARKER_END) and "broken" not in out


def test_02_inject_twice_thrice_and_replaces_old_runtime() -> None:
    base = _syn_engine_js("idem")
    one = pim.inject_mod_runtime(base, runtime_js="var RT=2;", default_cfg={"theme": "meok"})
    two = pim.inject_mod_runtime(one, runtime_js="var RT=2;", default_cfg={"theme": "meok"})
    three = pim.inject_mod_runtime(two, runtime_js="var RT=2;", default_cfg={"theme": "meok"})
    assert one == two == three
    old = pim.inject_mod_runtime(base, runtime_js="var RT_OLD=1;")
    new = pim.inject_mod_runtime(old, runtime_js="var RT=2;", default_cfg={"theme": "meok"})
    assert new == one, "이전 판 런타임 위에 새 판을 넣으면 처음부터 넣은 것과 같아야 해요"
    assert "RT_OLD" not in new and new.count(pim.MARKER_BEGIN) == 1
    assert pim.strip_mod_runtime(new) == base


def test_03_inject_rejects_marker_inside_runtime() -> None:
    base = _syn_engine_js("marker")
    for bad in ("var s='" + pim.MARKER_END + "';", "var s=1;" + pim.MARKER_BEGIN):
        _raises(ValueError, lambda bad=bad: pim.inject_mod_runtime(base, runtime_js=bad))
    # 인덱스 JSON 값에 표식이 섞여 들어와도 막아요(다음 번 제거가 중간에서 끊기는 것을 방지)
    _raises(
        ValueError,
        lambda: pim.inject_mod_runtime(
            base,
            runtime_js="var I=" + pim.INDEX_PLACEHOLDER + ";",
            mod_index={"v": 2, "standing": {"a": pim.MARKER_END}},
        ),
    )


def test_04_missing_node_is_a_named_error() -> None:
    assert hasattr(xc, "NodeUnavailableError"), "node 미설치를 구별하는 예외가 필요해요"
    exc = _raises(
        xc.NodeUnavailableError,
        lambda: xc.verify_engine_js_syntax(_syn_engine_js("node"), node_exe="touqi-no-such-node-exe"),
    )
    assert isinstance(exc, RuntimeError)


def test_05_install_without_node_skips_syntax_check() -> None:
    root = _tmp("t05")
    steam = _make_fake_steam(root)
    orig_verify = pim.verify_engine_js_syntax

    def no_node(js_text: str | bytes, node_exe: str = "node") -> None:
        raise xc.NodeUnavailableError("node 없음(시험)")

    pim.verify_engine_js_syntax = no_node  # type: ignore[assignment]
    try:
        res = _install(root, steam)
    finally:
        pim.verify_engine_js_syntax = orig_verify  # type: ignore[assignment]
    assert res["js_syntax_ok"] is None, res["js_syntax_ok"]
    js, _ = xc.decrypt_engine_cg((steam / "Asset" / "script" / "engine.cg").read_bytes())
    assert js.count(pim.MARKER_BEGIN) == 1 and pim.strip_mod_runtime(js) == _syn_engine_js("v1")


def test_06_install_rolls_back_engine_when_bitmap_write_fails() -> None:
    root = _tmp("t06")
    steam = _make_fake_steam(root)
    engine = steam / "Asset" / "script" / "engine.cg"
    before = engine.read_bytes()
    bitmap = steam / "Asset" / "shader" / "bitmap.cmgl"
    bitmap.unlink()
    bitmap.mkdir()  # 파일 자리에 폴더 -> 원자적 교체가 실패해요
    _raises(OSError, lambda: _install(root, steam))
    assert engine.read_bytes() == before, "bitmap.cmgl 기록이 실패하면 engine.cg도 주입 전으로 돌아가야 해요"


def test_07_install_over_half_injected_engine_file() -> None:
    root = _tmp("t07")
    steam = _make_fake_steam(root)
    engine = steam / "Asset" / "script" / "engine.cg"
    half = _syn_engine_js("v1") + pim.MARKER_BEGIN + "\n(function(){ var broken = "
    engine.write_bytes(xc.encrypt_engine_cg(half, _SYN_KEY))
    res = _install(root, steam)
    assert res["had_previous_injection"] is True
    js, _ = xc.decrypt_engine_cg(engine.read_bytes())
    assert js.count(pim.MARKER_BEGIN) == 1 and "broken" not in js
    first = engine.read_bytes()
    _install(root, steam)
    _install(root, steam)
    assert engine.read_bytes() == first, "두 번·세 번 주입해도 바이트가 같아야 해요"
    # 주입 전 백업에는 깨진 블록이 섞이면 안 돼요
    pre_js, _ = xc.decrypt_engine_cg((root / "fake_backup" / "ingame" / "engine.pre_ingame.cg").read_bytes())
    assert pre_js == _syn_engine_js("v1")


def test_08_restore_keeps_current_base_not_stale_backup() -> None:
    root = _tmp("t08")
    steam = _make_fake_steam(root, "v1")
    engine = steam / "Asset" / "script" / "engine.cg"
    _install(root, steam)
    # 한글패치가 갱신되어 본문이 v2로 바뀐 뒤 다시 주입(주입 전 백업은 v1 그대로 남아 있음)
    engine.write_bytes(xc.encrypt_engine_cg(_syn_engine_js("v2"), _SYN_KEY))
    _install(root, steam)
    orig_build = pim._build_v112_bitmap_bytes
    pim._build_v112_bitmap_bytes = lambda orig_254: bytes(orig_254)  # type: ignore[assignment]
    try:
        res = pim.restore_ingame_runtime(steam, root / "fake_backup", keep_v112_ko=True)
    finally:
        pim._build_v112_bitmap_bytes = orig_build  # type: ignore[assignment]
    js, _ = xc.decrypt_engine_cg(engine.read_bytes())
    assert js == _syn_engine_js("v2"), "원복은 지금 깔린 본문(v2)을 남겨야 해요. 옛 백업(v1)으로 되돌리면 안 돼요"
    assert res["has_mod_marker"] is False


# ---------------------------------------------------------------------------
# 2. 백업·복구
# ---------------------------------------------------------------------------


def _fake_game_with_packs(root: Path, *, sizes: dict[str, int]) -> Path:
    game = root / "game"
    (game / "Asset" / "data").mkdir(parents=True, exist_ok=True)
    (game / "Asset" / "shader" / "effect").mkdir(parents=True, exist_ok=True)
    for name, size in sizes.items():
        with (game / "Asset" / "data" / name).open("wb") as f:
            f.truncate(size)
    return game


def _orig_pack_sizes() -> dict[str, int]:
    mm._ensure_import_paths(TOUQI_DIR)
    from pack import parse_filemap  # type: ignore

    fm = parse_filemap((mm._touqi_backups_dir(TOUQI_DIR) / "original" / "filemap.bin").read_bytes())
    out: dict[str, int] = {}
    for idx in (0, 1):
        out[f"data{idx:02d}.bin"] = sum(e.size for e in fm if e.pack_idx == idx)
    return out


def test_09_backup_refuses_modded_data_pack() -> None:
    _need_touqi()
    root = _tmp("t09")
    sizes = _orig_pack_sizes()
    bad = dict(sizes)
    bad["data00.bin"] = sizes["data00.bin"] + 4096  # 모드가 다시 구운 팩(크기가 원본 색인과 다름)
    game = _fake_game_with_packs(root, sizes=bad)
    bk = root / "mod_backups"
    exc = _raises(RuntimeError, lambda: mm.ensure_mod_backups(game, touqi_dir=TOUQI_DIR, mod_backups_dir=bk))
    assert "data00.bin" in str(exc), exc
    assert not (bk / "original" / "data00.bin").exists(), "오염된 팩을 「원본」으로 저장하면 안 돼요"
    assert not (bk / "manifest.json").exists()


def test_10_backup_refuses_modded_shaders_and_accepts_clean() -> None:
    _need_touqi()
    try:
        import skins.patch_shaders as ps  # type: ignore
    except ImportError as exc:
        raise Skip(f"skins.patch_shaders 를 불러올 수 없어 건너뜀: {exc}") from exc
    root = _tmp("t10")
    game = _fake_game_with_packs(root, sizes=_orig_pack_sizes())
    shader = game / "Asset" / "shader"
    clean_normal = b'#include "vertex.cmgl"\r\n// plain original-like shader\r\n'
    (shader / "vertex.cmgl").write_bytes(b"// vertex\r\n")
    ps.OLD_NORMAL_SHA256[ps.sha256_bytes(OLD_SKIN_SHADER)] = "시험"
    (shader / "normal.cmgl").write_bytes(OLD_SKIN_SHADER)
    (shader / "effect" / "shake.cmgl").write_bytes(b"// shake original-like\r\n")
    (shader / "bitmap.cmgl").write_bytes(pim.generate_dynamic_bitmap_shader())
    bk = root / "mod_backups"

    exc = _raises(RuntimeError, lambda: mm.ensure_mod_backups(game, touqi_dir=TOUQI_DIR, mod_backups_dir=bk))
    assert "normal.cmgl" in str(exc), exc
    assert not (bk / "manifest.json").exists(), "오염이 하나라도 있으면 아무것도 등록하지 않아야 해요"

    (shader / "normal.cmgl").write_bytes(clean_normal)
    (shader / "effect" / "shake.cmgl").write_bytes(ps.build_effect_shader("effect/shake.cmgl", b"x", "zero"))
    exc = _raises(RuntimeError, lambda: mm.ensure_mod_backups(game, touqi_dir=TOUQI_DIR, mod_backups_dir=bk))
    assert "effect/shake.cmgl" in str(exc), exc

    # 깨끗한 상태: 백업이 만들어지고, 모드가 바꾼 bitmap.cmgl 대신 검증된 원본 254B가 들어가요
    (shader / "effect" / "shake.cmgl").write_bytes(b"// shake original-like\r\n")
    info = mm.ensure_mod_backups(game, touqi_dir=TOUQI_DIR, mod_backups_dir=bk)
    assert "Asset/data/data00.bin" in info["added"] and "Asset/shader/normal.cmgl" in info["added"]
    bmp_bk = bk / "original" / "Asset" / "shader" / "bitmap.cmgl"
    assert bmp_bk.read_bytes() == pim.BITMAP_ORIGINAL_CANONICAL
    again = mm.ensure_mod_backups(game, touqi_dir=TOUQI_DIR, mod_backups_dir=bk)
    assert again["added"] == [], again["added"]


def test_11_corrupt_manifest_and_active_mods() -> None:
    root = _tmp("t11")
    (root / "manifest.json").write_text("{ this is not json", encoding="utf-8")
    exc = _raises(RuntimeError, lambda: mm._verify_mod_manifest(root))
    assert "manifest.json" in str(exc), exc
    (root / "manifest.json").write_text('{"files": [{"name": "x"}]}', encoding="utf-8")
    exc = _raises(RuntimeError, lambda: mm._verify_mod_manifest(root))
    assert "manifest.json" in str(exc), exc
    (root / "manifest.json").write_text("[1, 2, 3]", encoding="utf-8")
    _raises(RuntimeError, lambda: mm._verify_mod_manifest(root))

    (root / "active-mods.json").write_text("[1, 2]", encoding="utf-8")
    assert mm._read_active_mods(root) is None, "객체가 아닌 active-mods.json 은 「기록 없음」으로 봐야 해요"
    (root / "active-mods.json").write_text("{broken", encoding="utf-8")
    assert mm._read_active_mods(root) is None
    (root / "active-mods.json").write_bytes(b"\xef\xbb\xbf" + b'{"mode": "modded"}')
    assert (mm._read_active_mods(root) or {}).get("mode") == "modded", "BOM 이 붙어 있어도 읽혀야 해요"


def test_12_pack_swap_restores_previous_state_not_originals() -> None:
    root = _tmp("t12")
    live = root / "live"
    new = root / "new"
    live.mkdir(exist_ok=True)
    new.mkdir(exist_ok=True)
    names = ("filemap.bin", "data02.bin", "data03.bin")
    for n in names:
        (live / n).write_bytes(f"PREV-{n}".encode())
        (new / n).write_bytes(f"NEW-{n}".encode())

    # (가) 준비 단계 실패(세 번째 원본이 없음): 살아 있는 파일은 하나도 바뀌지 않아요
    plan = [(new / "filemap.bin", live / "filemap.bin"), (new / "data02.bin", live / "data02.bin"),
            (new / "missing.bin", live / "data03.bin")]
    swap = mm._PackSwap()
    _raises(OSError, lambda: swap.stage(plan))
    swap.rollback()
    for n in names:
        assert (live / n).read_bytes() == f"PREV-{n}".encode(), n

    # (나) 교체까지 끝난 뒤 뒤 단계가 실패: 「이전 상태」로 정확히 되돌아가요(원본 백업이 아님)
    plan = [(new / n, live / n) for n in names]
    swap = mm._PackSwap()
    swap.stage(plan)
    swap.swap()
    for n in names:
        assert (live / n).read_bytes() == f"NEW-{n}".encode(), n
    swap.rollback()
    for n in names:
        assert (live / n).read_bytes() == f"PREV-{n}".encode(), n

    # (다) 확정하면 새 파일만 남고 임시 파일은 없어요
    swap = mm._PackSwap()
    swap.stage(plan)
    swap.swap()
    swap.commit()
    for n in names:
        assert (live / n).read_bytes() == f"NEW-{n}".encode(), n
    leftovers = sorted(p.name for p in live.iterdir() if p.name not in names)
    assert leftovers == [], leftovers


def test_13_engine_step_reports_rollback_even_when_it_fails() -> None:
    _need_touqi()
    mm._ensure_import_paths(TOUQI_DIR)
    patch_file = mm._touqi_translations_dir(TOUQI_DIR) / "engine-ui.json"
    orig_engine = mm._touqi_backups_dir(TOUQI_DIR) / "original" / "engine.cg"
    if not (patch_file.is_file() and orig_engine.is_file()):
        raise Skip("engine-ui.json 또는 원본 engine.cg 백업이 없어 건너뜀")
    root = _tmp("t13")
    game = root / "game"
    (game / "Asset" / "script").mkdir(parents=True, exist_ok=True)
    (game / "Asset" / "font").mkdir(parents=True, exist_ok=True)
    engine = game / "Asset" / "script" / "engine.cg"
    shutil.copyfile(orig_engine, engine)
    before = engine.read_bytes()
    (game / "Asset" / "font" / "msyh.ttc").write_bytes(b"MSYH-ORIG")
    (game / "Asset" / "font" / "malgun.ttf").write_bytes(b"MALGUN")

    real_copy = mm._atomic_copy2

    def failing_copy(src: Path, dst: Path) -> None:
        if Path(dst).name == "msyh.ttc":
            raise OSError("디스크 가득 참(시험)")
        real_copy(src, dst)

    snapshots: list[tuple[Path, bytes]] = []
    mm._atomic_copy2 = failing_copy  # type: ignore[assignment]
    try:
        _raises(
            OSError,
            lambda: mm._prepare_and_apply_engine_and_msyh(
                game, TOUQI_DIR, dry_run=False, log=lambda _m: None, rollback=snapshots
            ),
        )
    finally:
        mm._atomic_copy2 = real_copy  # type: ignore[assignment]
    assert engine.read_bytes() != before, "전제: engine.cg 는 이미 바뀐 상태"
    assert any(p == engine and data == before for p, data in snapshots), (
        "중간에 실패해도 이미 바꾼 engine.cg 의 되돌리기 정보가 호출자에게 남아야 해요"
    )


def test_14_game_write_lock_blocks_second_writer() -> None:
    root = _tmp("t14")
    result: dict[str, object] = {}
    with mm._game_write_lock(root):
        with mm._game_write_lock(root):  # 같은 스레드의 겹침(원복 -> 적용)은 허용
            pass

        def other() -> None:
            try:
                with mm._game_write_lock(root):
                    result["entered"] = True
            except RuntimeError as exc:
                result["error"] = str(exc)

        t = threading.Thread(target=other)
        t.start()
        t.join(10)
    assert "entered" not in result and "error" in result, result
    with mm._game_write_lock(root):  # 풀린 뒤에는 다시 잡혀요
        pass


def test_15_steam_build_mismatch_is_detected() -> None:
    root = _tmp("t15")
    game = root / "steamapps" / "common" / mm.GAME_FOLDER_NAME
    game.mkdir(parents=True, exist_ok=True)
    acf = root / "steamapps" / "appmanifest_3686930.acf"
    acf.write_text('"AppState"\n{\n\t"appid"\t\t"3686930"\n\t"buildid"\t\t"99999999"\n}\n', encoding="utf-8")
    touqi = root / "touqi"
    (touqi / "backups").mkdir(parents=True, exist_ok=True)
    (touqi / "backups" / "manifest.json").write_text(
        json.dumps({"steam_appid": 3686930, "buildid": "26153083", "files": []}), encoding="utf-8"
    )
    assert mm.read_steam_buildid(game) == "99999999"
    ok, backup_build, game_build = mm.check_steam_build(game, touqi)
    assert ok is False and backup_build == "26153083" and game_build == "99999999"
    acf.write_text('"AppState"\n{\n\t"buildid"\t\t"26153083"\n}\n', encoding="utf-8")
    assert mm.check_steam_build(game, touqi)[0] is True
    acf.unlink()
    assert mm.check_steam_build(game, touqi)[0] is None, "확인할 수 없으면 None(막지 않음)"


# ---------------------------------------------------------------------------
# 3. 경로
# ---------------------------------------------------------------------------


def test_16_missing_korean_patch_dir_gives_actionable_error() -> None:
    root = _tmp("t16")
    game = root / "game"
    (game / "Asset" / "data").mkdir(parents=True, exist_ok=True)
    (game / "Asset" / "data" / "filemap.bin").write_bytes(b"x")
    missing = root / "한글 패치 없음 頭七"
    for call in (
        lambda: mm.apply_mods(game_dir=game, touqi_dir=missing, dry_run=True, log=lambda _m: None),
        lambda: mm.restore_mods(target="ko", game_dir=game, touqi_dir=missing, dry_run=True, log=lambda _m: None),
        lambda: mm.restore_mods(target="original", game_dir=game, touqi_dir=missing, dry_run=True, log=lambda _m: None),
    ):
        exc = _raises(FileNotFoundError, call)
        assert "TOUQI_KO_DIR" in str(exc), exc


def test_17_env_dirs_tolerate_quotes_and_unicode() -> None:
    import build_data  # type: ignore
    import server  # type: ignore

    root = _tmp("t17")
    ko = root / "한글 패치 (頭七) 폴더"
    ko.mkdir(exist_ok=True)
    steam = root / "스팀 라이브러리" / mm.GAME_FOLDER_NAME
    (steam / "Asset" / "data").mkdir(parents=True, exist_ok=True)
    (steam / "Asset" / "data" / "filemap.bin").write_bytes(b"x")
    saved = {k: os.environ.get(k) for k in ("TOUQI_KO_DIR", "TOUQI_STEAM_DIR")}
    try:
        os.environ["TOUQI_KO_DIR"] = f'  "{ko}"  '  # `set TOUQI_KO_DIR="D:\...경로"` 실수
        alone = root / "touqi-mods"  # 한패와 따로 둔 옛 배치
        for find in (mm.discover_touqi_dir, server._discover_default_touqi_dir, build_data._discover_default_touqi_dir):
            assert find(alone) == ko
        # 한패 ZIP 안에 든 모드팩은 옛 환경변수가 남아 있어도 자기 한패를 써요
        own = root / "touqi-ko-patch-새판"
        _write(own / "scripts" / "pack.py", b"")
        (own / "patch-data").mkdir(exist_ok=True)
        assert mm.discover_touqi_dir(own / "mods") == own
        os.environ["TOUQI_STEAM_DIR"] = f'"{steam}"'
        assert mm.discover_steam_game_dir() == steam, "mod_manager 도 TOUQI_STEAM_DIR 을 따라야 해요"
        assert server.detect_steam_data_dir() == steam / "Asset" / "data"
        os.environ["TOUQI_STEAM_DIR"] = str(steam / "Asset" / "data")
        assert mm.discover_steam_game_dir() == steam, "Asset/data 를 가리켜도 게임 폴더로 맞춰 줘요"
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# ---------------------------------------------------------------------------
# 4. 인코딩
# ---------------------------------------------------------------------------


def test_18_cli_survives_cp949_pipe() -> None:
    root = _tmp("t18")
    odd = root / "对话框眼睛 😀"  # cp949 로 못 적는 글자(간체자·이모지)
    odd.mkdir(exist_ok=True)
    env = dict(os.environ)
    env.pop("PYTHONUTF8", None)
    env["PYTHONIOENCODING"] = "cp949"
    proc = subprocess.run(
        [sys.executable, "-B", str(MODS_DIR / "mod_manager.py"), "status", "--game-dir", str(odd)],
        capture_output=True,
        env=env,
        timeout=300,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    out = proc.stdout.decode("cp949", errors="replace")
    err = proc.stderr.decode("cp949", errors="replace")
    assert proc.returncode == 0, f"rc={proc.returncode}\n{out}\n{err}"
    assert "게임 폴더" in out and "codec" not in err, f"{out}\n{err}"

    # 설치기를 bat 없이 바로 돌려도 글자 때문에 멈추지 않아요(빈 게임 폴더라 까닭을 말하고 끝나요)
    (odd / "Asset" / "data").mkdir(parents=True, exist_ok=True)
    (odd / "Touqi.exe").touch()
    (odd / "Asset" / "data" / "filemap.bin").touch()
    proc = subprocess.run(
        [sys.executable, "-B", str(MODS_DIR.parent / "tools" / "install.py"), "--dry-run", "--no-update",
         "--game-dir", str(odd), "--backup-dir", str(root / "backup")],
        capture_output=True,
        env=env,
        timeout=300,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    said = (proc.stdout + proc.stderr).decode("cp949", errors="replace")
    assert proc.returncode != 0 and "\\u5bf9" in said and "Traceback" not in said and "codec" not in said, said


def test_19_bat_files_are_crlf_without_bom() -> None:
    for name in ("모드-설정.bat", "원복.bat", "컴패니언-열기.bat"):
        raw = (MODS_DIR / name).read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf"), f"{name}: BOM 이 있으면 첫 줄이 깨져요"
        assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b""), (
            f"{name}: 줄바꿈이 CRLF 가 아니에요(cmd 가 LF 전용 배치에서 레이블·한글 줄을 놓칠 수 있어요)"
        )
        text = raw.decode("utf-8")
        assert text.lower().startswith("@echo off\r\nchcp 65001"), name
        for line in text.split("\r\n"):
            assert len(line.encode("utf-8")) < 500, f"{name}: 한 줄이 너무 길어요"


def test_20_non_finite_timeout_is_rejected_clearly() -> None:
    for bad in (float("inf"), float("nan")):
        exc = _raises(
            ValueError,
            lambda bad=bad: mm.build_ingame_default_cfg(
                theme="original", replace_eyes=False, horror_calm="off",
                timeout_mult=bad, caution_hints=False, puzzle_moves=False, text_outline_mode="standard",
            ),
        )
        assert "timeout_mult" in str(exc), exc


# ---------------------------------------------------------------------------
# 5. 컴패니언 서버 · 데이터 빌더 · 폰트 캐시
# ---------------------------------------------------------------------------


def test_21_companion_port_in_use_falls_back() -> None:
    _need_touqi()
    import server  # type: ignore

    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    busy = blocker.getsockname()[1]
    if busy in (8790, 8791, 8792):
        blocker.close()
        raise Skip("예약된 포트 근처라 건너뜀")
    srv = None
    try:
        srv = server.create_server(port=busy, touqi_dir=TOUQI_DIR, auto_fallback_port=True)
        got = srv.server_address[1]
        assert got != busy, f"이미 쓰이는 포트 {busy} 에 겹쳐서 열렸어요(Windows SO_REUSEADDR)"
        assert getattr(srv, "requested_port", None) == busy
    finally:
        if srv is not None:
            srv.server_close()
        blocker.close()


def test_21b_companion_port_boundary_uses_system_allocation() -> None:
    """마지막 번호를 다른 앱이 쓰고 있어도 빈 포트로 열려요. 범위 밖은 자료를 읽기 전에 거절해요."""
    import server
    from unittest.mock import Mock, patch

    made = Mock()
    with patch.object(server, "AssetResolver") as resolve, patch.object(
        server, "CompanionHTTPServer", side_effect=[OSError("사용 중"), made]
    ) as bind:
        for invalid in (-1, 65536):
            _raises(ValueError, lambda: server.create_server(port=invalid))
        resolve.assert_not_called()
        srv = server.create_server(port=65535)
        assert srv is made and srv.requested_port == 65535
        assert [call.args[0] for call in bind.call_args_list] == [("127.0.0.1", 65535), ("127.0.0.1", 0)]


def test_22_companion_truncated_slice_closes_connection() -> None:
    _need_touqi()
    import server  # type: ignore

    root = _tmp("t22")
    blob = root / "short.bin"
    blob.write_bytes(b"A" * 100)
    srv = server.create_server(port=0, touqi_dir=TOUQI_DIR, auto_fallback_port=False)
    srv.resolver.pack_map["Graphics/zz_overhaul_trunc.png"] = server.PackSlice(blob, 0, 5000, "deadbeef")
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    saved_quiet = os.environ.get("COMPANION_QUIET")
    os.environ["COMPANION_QUIET"] = "1"
    try:
        conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
        conn.request("GET", "/api/asset?path=Graphics/zz_overhaul_trunc.png&orig=1")
        resp = conn.getresponse()
        # 색인이 가리키는 범위가 실제 파일을 넘으면 보낼 수 있는 만큼만 약속해요(멈춤·잘림 없이 끝남)
        body = resp.read()
        assert resp.status == 200 and body == b"A" * 100, (resp.status, len(body))
        assert int(resp.getheader("Content-Length") or -1) == 100
        conn.close()

        conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
        conn.request("GET", "/api/asset?path=Graphics/zz_overhaul_trunc.png&orig=1", headers={"Range": "bytes=50-4999"})
        resp = conn.getresponse()
        body = resp.read()
        assert resp.status == 206 and body == b"A" * 50, (resp.status, len(body))
        assert resp.getheader("Content-Range") == "bytes 50-99/100", resp.getheader("Content-Range")
        conn.close()

        conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
        conn.request("GET", "/api/asset?path=Graphics/zz_overhaul_trunc.png&orig=1", headers={"Range": "bytes=100-"})
        resp = conn.getresponse()
        resp.read()
        assert resp.status == 416, resp.status
        conn.close()
    finally:
        if saved_quiet is None:
            os.environ.pop("COMPANION_QUIET", None)
        else:
            os.environ["COMPANION_QUIET"] = saved_quiet
        srv.shutdown()
        srv.server_close()


def test_23_companion_path_traversal_matrix() -> None:
    import server  # type: ignore

    bad = [
        "", "../x", "Graphics/../../x", "Graphics/..", "/Graphics/a.png", "\\Graphics\\a.png",
        "C:/Windows/win.ini", "Graphics/C:/x", "Graphics\\..\\..\\x", "Graphics//a.png", "Graphics/./a.png",
        "~/a", "Data/Game.bin", "graphics/a.png", "Graphics/a.png\x00.txt", "Graphics/a\r\nX: y",
        "%2e%2e/x", "Graphics/a.png::$DATA",
        "Graphics/x/..", "Graphics/ ../x", "Graphics/.. /x", "Graphics/.../x", "Graphics/a.png.", "Graphics/a.png ",
    ]
    for raw in bad:
        norm, code, _msg = server.validate_logical_asset_path(raw)
        assert norm is None and code in (400, 403), f"차단되어야 하는 경로가 통과했어요: {raw!r} -> {norm!r}"
    for good in ("Graphics/a.png", "Audio/BGM/x y.mp3", "Graphics\\立绘\\人物.png", "Font/a$26.xfi"):
        norm, code, _msg = server.validate_logical_asset_path(good)
        assert norm is not None and code == 200, good
    # 쿼리는 서버가 한 번만 풀어요. 두 번 인코딩된 `%2e%2e`는 글자 그대로의 이름일 뿐이라
    # 검증은 통과하지만(탐색 아님) 색인 조회에서 「없음」으로 끝나요.
    norm, code, _msg = server.validate_logical_asset_path("Graphics/%2e%2e/%2e%2e/x")
    assert norm == "Graphics/%2e%2e/%2e%2e/x" and ".." not in norm.split("/")

    rng = server._parse_range_header
    assert rng(None, 10) == (0, 9, False)
    assert rng("bytes=0-0", 10) == (0, 0, True)
    assert rng("bytes=9-", 10) == (9, 9, True)
    assert rng("bytes=5-999999999999999999999", 10) == (5, 9, True)
    assert rng("bytes=-3", 10) == (7, 9, True)
    assert rng("bytes=-999", 10) == (0, 9, True)
    for unsat in ("bytes=10-", "bytes=10-20", "bytes=-0", "bytes=5-2"):
        assert rng(unsat, 10) is None, unsat
    assert rng("bytes=0-", 0) is None


def test_24_companion_first_run_errors_are_friendly() -> None:
    root = _tmp("t24")
    missing = root / "no-ko-patch"
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("TOUQI_KO_DIR", None)
    for script, extra in (
        ("server.py", ["--port", "0"]),
        ("build_data.py", ["--out-dir", str(root / "out")]),
    ):
        proc = subprocess.run(
            [sys.executable, "-B", str(COMPANION_DIR / script), "--touqi-dir", str(missing), *extra],
            capture_output=True,
            env=env,
            timeout=120,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        text = proc.stdout.decode("utf-8", "replace") + proc.stderr.decode("utf-8", "replace")
        assert proc.returncode == 1, f"{script}: rc={proc.returncode}\n{text}"
        assert "Traceback" not in text, f"{script}: 첫 실행 안내 대신 트레이스백이 나왔어요\n{text}"
        assert "TOUQI_KO_DIR" in text, f"{script}: 해결 방법 안내가 없어요\n{text}"


def test_25_build_data_writes_json_atomically() -> None:
    import build_data  # type: ignore

    root = _tmp("t25")
    target = root / "forum.json"
    target.write_text('{"old": true}', encoding="utf-8")
    real_replace = os.replace

    def boom(src: object, dst: object) -> None:
        raise OSError("교체 실패(시험)")

    os.replace = boom  # type: ignore[assignment]
    try:
        _raises(OSError, lambda: build_data._write_json(target, {"new": "값"}))
    finally:
        os.replace = real_replace  # type: ignore[assignment]
    assert json.loads(target.read_text(encoding="utf-8")) == {"old": True}, "실패하면 옛 파일이 그대로 남아야 해요"
    assert [p.name for p in root.iterdir()] == ["forum.json"], "임시 파일이 남으면 안 돼요"
    size = build_data._write_json(target, {"new": "값"})
    assert json.loads(target.read_text(encoding="utf-8")) == {"new": "값"} and size == target.stat().st_size


def test_26_font_cache_is_invalidated_before_rebuild() -> None:
    from qol import font_preset as fp

    root = _tmp("t26")
    ttf = root / "fake.ttf"
    ttf.write_bytes(b"0" * 10)
    cache = root / "gothic"
    cache.mkdir(exist_ok=True)
    for fn in fp.BITMAP_FONT_FILES:
        (cache / fn).write_bytes(b"x")
    fp._atomic_write_json(
        cache / "meta.json",
        {"builder_version": fp.BUILDER_VERSION, "preset": "gothic", "ttf_name": ttf.name, "ttf_size": 10, "verified": True,
         "files": [{"name": n, "bytes": 1, "sha256": hashlib.sha256(b"x").hexdigest()} for n in fp.BITMAP_FONT_FILES]},
    )
    assert fp._is_cache_valid(cache, "gothic", ttf)
    # 다시 굽기 시작하면(아틀라스 파일을 덮어쓰기 전) 옛 「검증됨」 표시를 먼저 내려야 해요
    fp._invalidate_cache_meta(cache)
    assert not fp._is_cache_valid(cache, "gothic", ttf)
    fp._invalidate_cache_meta(root / "does-not-exist")  # 없어도 조용히 통과


def _gui_server():
    import mod_gui

    server, url = mod_gui.create_server(port=0)
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    return mod_gui, server, th, int(server.server_address[1])


def _gui_request(port: int, method: str, path: str, headers: dict[str, str] | None = None, body: bytes | None = None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


def test_27_gui_rejects_cross_origin_and_foreign_host_posts() -> None:
    """다른 웹페이지가 fetch 로 적용·원작 복구를 걸 수 없어야 해요(작업은 시작되면 안 돼요)."""
    mod_gui, server, th, port = _gui_server()
    try:
        bad_target = json.dumps({"target": "nope"}).encode("utf-8")
        # 교차 출처
        st, _ = _gui_request(port, "POST", "/api/restore", {"Content-Type": "application/json", "Origin": "http://evil.example"}, bad_target)
        assert st == 403, st
        # DNS 리바인딩(Host 가 다른 이름)
        st, _ = _gui_request(port, "POST", "/api/restore", {"Content-Type": "application/json", "Host": f"evil.example:{port}"}, bad_target)
        assert st == 403, st
        # 폼 전송(프리플라이트 없이 보낼 수 있는 형식)
        st, _ = _gui_request(port, "POST", "/api/restore", {"Content-Type": "text/plain"}, bad_target)
        assert st == 415, st
        # 같은 화면에서 온 요청은 검사 단계까지 가요(대상이 틀려 400 — 작업은 시작하지 않아요)
        st, _ = _gui_request(
            port, "POST", "/api/restore", {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"}, bad_target
        )
        assert st == 400, st
        st, raw = _gui_request(port, "GET", "/api/job")
        assert st == 200 and json.loads(raw.decode("utf-8"))["status"] == "idle", raw
    finally:
        server.shutdown()
        server.server_close()
        th.join(timeout=2)


def test_28_gui_static_only_serves_preview_file_types() -> None:
    """`/files/` 로 파이썬 소스나 캐시 색인이 새지 않아야 해요."""
    mod_gui, server, th, port = _gui_server()
    try:
        assert mod_gui._safe_resolve_static("skins/build_skins.py") is None
        assert mod_gui._safe_resolve_static("ingame/options/50-ease.json") is None
        assert mod_gui._safe_resolve_static("../mod_manager.py") is None
        assert mod_gui._safe_resolve_static("skins/..%2f..%2fmod_manager.py") is None
        st, _ = _gui_request(port, "GET", "/files/skins/build_skins.py")
        assert st == 404, st
        raws = sorted((MODS_DIR / "assets" / "raw").glob("*.jpg"))
        if raws:
            st, _ = _gui_request(port, "GET", "/files/assets/raw/" + raws[0].name)
            assert st == 200, st
    finally:
        server.shutdown()
        server.server_close()
        th.join(timeout=2)


def test_29_gui_error_text_names_empty_exceptions() -> None:
    """글이 빈 예외도 화면에 무엇이 났는지 보여야 해요."""
    import mod_gui

    assert mod_gui._describe_error(AssertionError()) == "AssertionError"
    assert mod_gui._describe_error(KeyError("theme")).startswith("KeyError")
    assert mod_gui._describe_error(RuntimeError("게임이 실행 중이에요")) == "게임이 실행 중이에요"


def test_30_gui_does_not_share_a_busy_port_on_windows() -> None:
    """Windows 에서 이미 쓰이는 포트에 겹쳐 열리면 안 돼요."""
    if sys.platform != "win32":
        raise Skip("Windows 에서만 재현돼요")
    import mod_gui

    first, _url = mod_gui.create_server(port=0)
    port = int(first.server_address[1])
    try:
        try:
            second, _ = mod_gui.create_server(port=port)
        except OSError:
            return
        second.server_close()
        raise AssertionError("쓰이는 포트에 두 번째 서버가 열렸어요")
    finally:
        first.server_close()


def test_31_gui_status_is_cached_briefly() -> None:
    """상태 조회가 연달아 와도 백업 해시를 매번 다시 읽지 않아야 해요."""
    import mod_gui

    calls = {"n": 0}
    orig = mod_gui.mod_manager.get_status

    def fake(game_dir=None):  # noqa: ANN001
        calls["n"] += 1
        return {"n": calls["n"]}

    mod_gui.mod_manager.get_status = fake
    try:
        cache = mod_gui._StatusCache(None)
        assert cache.get()["n"] == 1
        assert cache.get()["n"] == 1
        assert cache.get(fresh=True)["n"] == 2
    finally:
        mod_gui.mod_manager.get_status = orig


# ---------------------------------------------------------------------------
# 7. 2차 검수 지적(기존 캐시 갱신 · 팩 교체 중단 복구 · 원작 복구 안전)
# ---------------------------------------------------------------------------

_PACKS = ("data00.bin", "data01.bin", "data02.bin", "data03.bin", "data04.bin", "data05.bin")
_FILEMAP_REL = "Asset/data/filemap.bin"


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _snapshot(game: Path) -> dict[str, bytes]:
    return {p.relative_to(game).as_posix(): p.read_bytes() for p in sorted(game.rglob("*")) if p.is_file()}


class _World:
    """정적 모드가 적용된 가짜 게임 + 가짜 한패 폴더 + 가짜 모드 백업(전부 임시 폴더 · 지어낸 바이트)."""

    def __init__(self, name: str, *, mod_manifest: bool = True, font_backup: str | None = "msyh.ttc") -> None:
        _need_touqi()
        mm._ensure_import_paths(TOUQI_DIR)
        from pack import FileMapEntry, serialize_filemap  # type: ignore

        import patch_bitmap_shader  # type: ignore  # noqa: F401 - 진짜 도구를 먼저 올려 둬요
        import patch_engine_cg  # type: ignore  # noqa: F401
        import restore  # type: ignore  # noqa: F401

        root = _tmp(name)
        self.library = root / "steamapps"
        self.game = self.library / "common" / mm.GAME_FOLDER_NAME
        self.ko = root / "ko"
        self.bk = root / "mod_backups"
        for tool in ("pack.py", "restore.py", "patch_bitmap_shader.py", "patch_engine_cg.py"):
            _write(self.ko / "tools" / tool, (mm._touqi_tools_dir(TOUQI_DIR) / tool).read_bytes())

        self.orig: dict[str, bytes] = {}
        entries = []
        for idx, pack_name in enumerate(_PACKS):
            data = f"ORIG-{pack_name}-".encode() * (20 + idx)
            entries.append(FileMapEntry(url=f"https://x/{idx}", ext="", pack_idx=idx, offset=0, size=len(data), flag=0))
            self.orig[f"Asset/data/{pack_name}"] = data
        self.orig[_FILEMAP_REL] = serialize_filemap(entries)
        self.orig["Asset/shader/bitmap.cmgl"] = pim.BITMAP_ORIGINAL_CANONICAL
        self.orig["Asset/shader/normal.cmgl"] = b"// normal original-like\r\n"
        self.orig["Asset/shader/effect/shake.cmgl"] = b"// shake original-like\r\n"
        self.orig["Asset/script/engine.cg"] = xc.encrypt_engine_cg(_syn_engine_js("orig"), _SYN_KEY)
        self.orig["Asset/font/msyh.ttc"] = b"MSYH-ORIG" * 9

        for rel, data in self.orig.items():
            _write(self.game / rel, data + b"-MODDED")
        _write(self.game / "Asset" / "save" / "save1", b"USER SAVE")

        ko_files = [_FILEMAP_REL, *(f"Asset/data/{p}" for p in _PACKS[2:]), "Asset/shader/bitmap.cmgl"]
        files = []
        for rel in ko_files:
            _write(self.ko / "backups" / "original" / Path(rel).name, self.orig[rel])
            files.append(self._entry(rel, f"original/{Path(rel).name}"))
        _write(
            self.ko / "backups" / "manifest.json",
            json.dumps({"steam_appid": 3686930, "buildid": "100", "files": files}).encode(),
        )
        engine = self.orig["Asset/script/engine.cg"]
        _write(self.ko / "backups" / "original" / "engine.cg", engine)
        sha = hashlib.sha256(engine).hexdigest()
        _write(
            self.ko / "translations" / "engine-ui.json",
            json.dumps(
                {
                    "expected_engine_size": len(engine),
                    "expected_engine_sha256": sha,
                    "patched_engine_sha256": sha,
                    "patches": [],
                }
            ).encode(),
        )
        if font_backup:
            _write(self.ko / "backups" / font_backup, self.orig["Asset/font/msyh.ttc"])

        if mod_manifest:
            files = []
            for rel in ("Asset/data/data00.bin", "Asset/data/data01.bin", "Asset/shader/normal.cmgl",
                        "Asset/shader/effect/shake.cmgl", "Asset/shader/bitmap.cmgl"):
                b_rel = f"original/{Path(rel).name}" if rel.startswith("Asset/data/") else f"original/{rel}"
                _write(self.bk / b_rel, self.orig[rel])
                files.append(self._entry(rel, b_rel))
            _write(self.bk / "manifest.json", json.dumps({"schema_version": 1, "files": files}).encode())
        _write(self.bk / "ingame" / "engine.original.cg", engine)
        self.set_build("100")
        self.logs: list[str] = []

    def _entry(self, rel: str, b_rel: str) -> dict[str, object]:
        data = self.orig[rel]
        return {
            "name": Path(rel).name, "game_rel_path": rel, "backup_rel_path": b_rel,
            "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
        }

    def set_build(self, build: str) -> None:
        _write(self.library / "appmanifest_3686930.acf", f'"AppState"\n{{\n\t"buildid"\t\t"{build}"\n}}\n'.encode())

    def restore(self, target: str = "original", **kw: object) -> dict:
        saved = (mm.check_touqi_running, mm.EXPECTED_MSYH_SHA256, pim._check_touqi_not_running)
        mm.check_touqi_running = lambda *_a, **_k: False  # type: ignore[assignment]
        pim._check_touqi_not_running = lambda: None  # type: ignore[assignment]
        mm.EXPECTED_MSYH_SHA256 = hashlib.sha256(self.orig["Asset/font/msyh.ttc"]).hexdigest()
        try:
            return mm.restore_mods(
                target=target, game_dir=self.game, touqi_dir=self.ko, mod_backups_dir=self.bk,
                log=self.logs.append, **kw,  # type: ignore[arg-type]
            )
        finally:
            mm.check_touqi_running, mm.EXPECTED_MSYH_SHA256, pim._check_touqi_not_running = saved  # type: ignore

    @property
    def said_done(self) -> bool:
        return any("[완료]" in line for line in self.logs)


def test_32_existing_skin_caches_are_checked_every_time() -> None:
    """캐시 파일이 「있기만」 해도 넘어가면 새 스킨 그림이 기존 사용자에게 안 닿아요."""
    root = _tmp("t32")
    skins = root / "skins" / "cache"
    for theme in ("meok", "dotsoft"):
        _write(skins / theme / "cache_manifest.json", b'{"schema_version": 1}')
    skin_calls: list[tuple[str, bool]] = []

    class FakeSkins:
        THEMES = ("meok", "dotsoft", "dotstrong")

        @staticmethod
        def build_skin_overrides(theme, _touqi, _steam, _cache, replace_eyes=False, force=False):  # noqa: ANN001
            skin_calls.append((theme, replace_eyes))
            return {}

    fakes = {"skins.build_skins": FakeSkins}
    saved = (mm._optional_import, mm.MODS_DIR)
    mm._optional_import = lambda name: fakes.get(name)  # type: ignore[assignment]
    mm.MODS_DIR = root  # type: ignore[assignment]
    try:
        mm._ensure_ingame_loose_caches(touqi_dir=root, resolved_game=root, skins_cache_dir=skins, log=lambda _m: None)
        assert skin_calls == [(t, True) for t in ("meok", "dotsoft", "dotstrong")], skin_calls
    finally:
        mm._optional_import, mm.MODS_DIR = saved  # type: ignore[assignment]


def _swap_plan(root: Path) -> tuple[Path, list[tuple[Path, Path]]]:
    """가짜 게임 폴더(옛 팩)와 새 팩 교체 계획. `mm.ALL_DATA_PACKS` 순서 그대로예요."""
    game = root / "game"
    plan = []
    for n in mm.ALL_DATA_PACKS:
        _write(game / "Asset" / "data" / n, f"PREV-{n}".encode())
        _write(root / "new" / n, f"NEW-{n}!".encode())
        plan.append((root / "new" / n, game / "Asset" / "data" / n))
    return game, plan


def _pack_state(game: Path) -> set[str]:
    out = set()
    for n in mm.ALL_DATA_PACKS:
        fp = game / "Asset" / "data" / n
        out.add(fp.read_bytes().decode().split("-")[0] if fp.is_file() else "없음")
    return out


def _leftovers(game: Path) -> list[str]:
    return sorted(p.name for p in game.rglob("*") if p.is_file() and p.name.startswith("."))


def test_34_rollback_continues_past_a_locked_file() -> None:
    if sys.platform != "win32":
        raise Skip("열린 파일이 교체를 막는 것은 Windows 에서만 재현돼요")
    game, plan = _swap_plan(_tmp("t34"))
    swap = mm._PackSwap(game)
    swap.stage(plan)
    swap.swap()
    data = game / "Asset" / "data"
    with (data / "data03.bin").open("rb"):
        restored = swap.rollback()
    assert "data03.bin" not in restored and len(restored) == 6, restored
    for n in mm.ALL_DATA_PACKS:
        want = "NEW" if n == "data03.bin" else "PREV"
        assert (data / n).read_bytes().startswith(want.encode()), f"{n}: 잠긴 파일 하나 말고는 모두 돌아와야 해요"
    assert [dst.name for dst, _why in swap.failed] == ["data03.bin"], swap.failed
    # 잠금이 풀린 뒤 다음 실행이 마저 되돌려요
    mm.recover_interrupted_swap(game, lambda _m: None)
    assert _pack_state(game) == {"PREV"} and _leftovers(game) == [], (_pack_state(game), _leftovers(game))


def test_35_killed_swap_never_loses_filemap_and_is_recovered() -> None:
    """교체 도중 어느 순간에 꺼져도 다음 실행이 이전 팩 한 벌로 되돌려야 해요."""

    class Killed(BaseException):
        pass

    real_replace = os.replace
    total = 2 * len(mm.ALL_DATA_PACKS) + 1  # 기록 파일 1번 + 파일마다 2번
    for stop_at in range(1, total + 1):
        game, plan = _swap_plan(_tmp(f"t35/{stop_at}"))
        order: list[str] = []

        def killing(src: object, dst: object) -> None:
            if len(order) >= stop_at:
                raise Killed()
            order.append(Path(str(src)).name)
            real_replace(src, dst)  # type: ignore[arg-type]

        swap = mm._PackSwap(game)
        swap.stage(plan)
        os.replace = killing  # type: ignore[assignment]
        try:
            swap.swap()
        except Killed:
            pass
        finally:
            os.replace = real_replace  # type: ignore[assignment]
        # `filemap.bin` 은 맨 마지막에 바꾸므로 마지막 두 번의 이름 바꾸기 전까지는 늘 제자리에 있어요
        if stop_at < total - 1:
            assert (game / "Asset" / "data" / "filemap.bin").is_file(), f"{stop_at}번째에서 꺼지니 filemap.bin 이 없어요"
        assert mm.discover_steam_game_dir(game) == game
        logs: list[str] = []
        mm.recover_interrupted_swap(game, logs.append)
        assert _pack_state(game) == {"PREV"}, (stop_at, _pack_state(game))
        assert _leftovers(game) == [], (stop_at, _leftovers(game))
        assert logs, "되돌렸으면 알려 줘야 해요"


def test_36_recovery_leaves_finished_swaps_and_steam_repairs_alone() -> None:
    # (가) 교체가 확정된 뒤 이전 팩만 못 지운 경우: 새 팩을 옛 팩으로 되돌리면 안 돼요
    game, plan = _swap_plan(_tmp("t36a"))
    swap = mm._PackSwap(game)
    swap.stage(plan)
    swap.swap()
    prev = [p for _dst, p in swap._swapped if p is not None][0]
    keep = prev.read_bytes()
    swap.commit()
    prev.write_bytes(keep)
    mm.recover_interrupted_swap(game, lambda _m: None)
    assert _pack_state(game) == {"NEW"} and _leftovers(game) == [], (_pack_state(game), _leftovers(game))

    # (나) 끊긴 뒤 Steam 무결성 검사가 팩을 다시 받은 경우: 그 위에 옛 팩을 덮으면 안 돼요
    game, plan = _swap_plan(_tmp("t36b"))
    swap = mm._PackSwap(game)
    swap.stage(plan)
    swap.swap()  # 확정하지 않고 꺼진 상태
    for n in mm.ALL_DATA_PACKS:
        (game / "Asset" / "data" / n).write_bytes(b"STEAM-" + n.encode() * 3)
    mm.recover_interrupted_swap(game, lambda _m: None)
    assert _pack_state(game) == {"STEAM"} and _leftovers(game) == [], (_pack_state(game), _leftovers(game))

    # (다) 준비만 하다 꺼진 경우: 새 파일 찌꺼기만 지워요
    game, plan = _swap_plan(_tmp("t36c"))
    mm._PackSwap(game).stage(plan)
    assert len(_leftovers(game)) == 7
    mm.recover_interrupted_swap(game, lambda _m: None)
    assert _pack_state(game) == {"PREV"} and _leftovers(game) == []


def test_37_original_restore_brings_everything_back() -> None:
    w = _World("t37")
    res = w.restore()
    for rel, data in w.orig.items():
        assert (w.game / rel).read_bytes() == data, rel
    assert (w.game / "Asset" / "save" / "save1").read_bytes() == b"USER SAVE"
    assert res["mode"] == "original" and w.said_done and _leftovers(w.game) == []


def test_38_original_restore_refuses_when_mod_backup_list_is_missing() -> None:
    w = _World("t38", mod_manifest=False)
    before = _snapshot(w.game)
    exc = _raises(RuntimeError, w.restore)
    assert "무결성 검사" in str(exc) and "data00.bin" in str(exc), exc
    assert _snapshot(w.game) == before, "되돌릴 수 없는 파일이 있으면 아무것도 바꾸지 않아야 해요"
    assert not w.said_done, w.logs

    # 목록이 없어도 나머지 파일이 이미 원본이면(인게임 모드만 쓴 경우) 끝까지 되돌려요
    for rel in ("Asset/data/data00.bin", "Asset/data/data01.bin", "Asset/shader/normal.cmgl", "Asset/shader/effect/shake.cmgl"):
        (w.game / rel).write_bytes(w.orig[rel])
    w.restore()
    for rel, data in w.orig.items():
        assert (w.game / rel).read_bytes() == data, rel
    assert w.said_done


def test_39_original_restore_refuses_known_mod_shader_without_backup() -> None:
    import skins.patch_shaders as ps

    w = _World("t39", mod_manifest=False)
    for rel in ("Asset/data/data00.bin", "Asset/data/data01.bin", "Asset/shader/effect/shake.cmgl"):
        (w.game / rel).write_bytes(w.orig[rel])
    ps.OLD_NORMAL_SHA256[ps.sha256_bytes(OLD_SKIN_SHADER)] = "시험"
    (w.game / "Asset/shader/normal.cmgl").write_bytes(OLD_SKIN_SHADER)
    before = _snapshot(w.game)
    exc = _raises(RuntimeError, w.restore)
    assert "normal.cmgl" in str(exc) and _snapshot(w.game) == before, exc


def test_40_original_restore_checks_backups_before_touching_the_game() -> None:
    w = _World("t40")
    (w.bk / "manifest.json").write_text("{broken", encoding="utf-8")
    before = _snapshot(w.game)
    _raises(RuntimeError, w.restore)
    assert _snapshot(w.game) == before, "백업 검증에 실패하면 engine.cg 도 그대로여야 해요"
    # 한패 백업의 engine.cg 가 손상된 경우
    w = _World("t40b")
    (w.ko / "backups" / "original" / "engine.cg").write_bytes(b"broken")
    (w.bk / "ingame" / "engine.original.cg").write_bytes(b"broken too")
    before = _snapshot(w.game)
    exc = _raises(RuntimeError, w.restore)
    assert "engine.cg" in str(exc) and _snapshot(w.game) == before, exc


def test_41_original_restore_is_all_or_nothing() -> None:
    if sys.platform != "win32":
        raise Skip("열린 파일이 교체를 막는 것은 Windows 에서만 재현돼요")
    for locked in (_FILEMAP_REL, "Asset/data/data03.bin", "Asset/font/msyh.ttc"):
        w = _World("t41/" + Path(locked).stem)
        before = _snapshot(w.game)
        with (w.game / locked).open("rb"):
            _raises(OSError, w.restore)
        assert _snapshot(w.game) == before, f"{locked} 이 잠기면 전부 이전 그대로여야 해요"
        assert not w.said_done


def test_42_restore_stops_when_steam_build_differs() -> None:
    for target in ("original", "ko"):
        w = _World(f"t42/{target}")
        w.set_build("200")
        before = _snapshot(w.game)
        exc = _raises(RuntimeError, lambda: w.restore(target))
        assert "무결성 검사" in str(exc) and "200" in str(exc), exc
        assert _snapshot(w.game) == before, f"{target}: 빌드가 다르면 아무것도 바꾸면 안 돼요"
        assert not w.said_done
    # 짧은 상대 경로로 줘도 빌드 검사가 꺼지면 안 돼요
    cwd = os.getcwd()
    os.chdir(w.game)
    try:
        found = mm.discover_steam_game_dir(".")
        assert found is not None and mm.read_steam_buildid(found) == "200", found
    finally:
        os.chdir(cwd)


def test_43_original_restore_finds_font_backup_or_says_it_did_not() -> None:
    for rel in ("msyh.ttc", "original/msyh.ttc"):
        w = _World("t43/" + rel.replace("/", "_"), font_backup=rel)
        w.restore()
        assert (w.game / "Asset/font/msyh.ttc").read_bytes() == w.orig["Asset/font/msyh.ttc"], rel
    w = _World("t43/none", font_backup=None)
    exc = _raises(RuntimeError, w.restore)
    assert "msyh.ttc" in str(exc) and "무결성 검사" in str(exc), exc
    assert not w.said_done, "글꼴을 못 되돌렸으면 「완료」라고 하면 안 돼요"
    assert (w.game / _FILEMAP_REL).read_bytes() == w.orig[_FILEMAP_REL], "나머지는 되돌려요"


def test_44_old_backup_holding_mod_shader_is_not_used_as_original() -> None:
    import skins.patch_shaders as ps

    modded = OLD_SKIN_SHADER
    ps.OLD_NORMAL_SHA256[ps.sha256_bytes(modded)] = "시험"
    rel = "Asset/shader/normal.cmgl"

    def poison(w: _World) -> None:
        w.orig[rel] = modded
        _write(w.bk / "original" / rel, modded)
        mf = json.loads((w.bk / "manifest.json").read_text(encoding="utf-8"))
        # 이 시험은 같은 판의 셰이더 손상만 봐요. 판 미확인은 별도 보존 시험에서 막아요.
        mf["steam_buildid"] = mm.read_steam_buildid(w.game)
        mf["files"] = [f for f in mf["files"] if f["game_rel_path"] != rel] + [w._entry(rel, f"original/{rel}")]
        (w.bk / "manifest.json").write_text(json.dumps(mf), encoding="utf-8")

    # (가) 게임 파일도 모드 셰이더: 원본이 어디에도 없으니 멈추고 안내해요
    w = _World("t44a")
    poison(w)
    (w.game / rel).write_bytes(modded)
    for n in ("data00.bin", "data01.bin"):
        (w.game / "Asset/data" / n).write_bytes(w.orig[f"Asset/data/{n}"])
    exc = _raises(RuntimeError, lambda: mm.ensure_mod_backups(w.game, touqi_dir=w.ko, mod_backups_dir=w.bk))
    assert "normal.cmgl" in str(exc) and "무결성 검사" in str(exc), exc
    before = _snapshot(w.game)
    exc = _raises(RuntimeError, w.restore)
    assert "normal.cmgl" in str(exc) and _snapshot(w.game) == before, exc

    # (나) 무결성 검사로 게임 파일이 깨끗해졌으면 그 파일로 백업을 바로잡아요
    clean = b"// normal original-like\r\n"
    (w.game / rel).write_bytes(clean)
    _write(w.bk / "original" / "shader" / "normal.cmgl", modded)
    _write(w.bk / "original" / "shader" / "manifest.json", b"{}")
    info = mm.ensure_mod_backups(w.game, touqi_dir=w.ko, mod_backups_dir=w.bk)
    assert rel in info["added"] and (w.bk / "original" / rel).read_bytes() == clean
    assert mm._verify_mod_manifest(w.bk)[rel]["sha256"] == hashlib.sha256(clean).hexdigest()
    assert not (w.bk / "original" / "shader" / "normal.cmgl").exists(), "정적 모드용 사본에도 모드 셰이더가 남으면 안 돼요"
    assert not (w.bk / "original" / "shader" / "manifest.json").exists()
    assert mm.ensure_mod_backups(w.game, touqi_dir=w.ko, mod_backups_dir=w.bk)["added"] == []


def test_45_read_only_files_do_not_block_or_leave_junk() -> None:
    import stat as st

    import skins.patch_shaders as ps

    game, plan = _swap_plan(_tmp("t45"))
    for src, dst in plan:
        os.chmod(src, st.S_IREAD)
        os.chmod(dst, st.S_IREAD)
    try:
        for _ in range(2):
            swap = mm._PackSwap(game)
            swap.stage(plan)
            swap.swap()
            swap.commit()
            assert _pack_state(game) == {"NEW"} and _leftovers(game) == [], _leftovers(game)
        for write in (mm._atomic_write_bytes, ps._atomic_write_bytes, pim._atomic_write_bytes):
            fp = game / "Asset" / "shader" / "normal.cmgl"
            _write(fp, b"old") if not fp.exists() else None
            os.chmod(fp, st.S_IREAD)
            write(fp, b"new")
            assert fp.read_bytes() == b"new", write
        for _ in range(2):
            mm._atomic_copy2(plan[0][0], game / "copy.bin")
    finally:
        for src, _dst in plan:
            os.chmod(src, st.S_IREAD | st.S_IWRITE)
    if sys.platform == "win32":
        with fp.open("rb"):
            exc = _raises(OSError, lambda: ps._atomic_write_bytes(fp, b"x"))
        assert "normal.cmgl" in str(exc) and "다른 프로그램" in str(exc), exc


def test_46_servers_reject_foreign_host_on_get() -> None:
    """DNS 리바인딩 페이지가 읽기 요청으로 설치 경로나 대사를 가져가지 못해야 해요."""
    mod_gui, gui, th, port = _gui_server()
    try:
        for path in ("/", "/api/status", "/api/job", "/files/skins/preview.html"):
            st, raw = _gui_request(port, "GET", path, {"Host": f"evil.example:{port}"})
            assert st == 403, (path, st)
        for host in (f"127.0.0.1:{port}", f"localhost:{port}"):
            assert _gui_request(port, "GET", "/api/job", {"Host": host})[0] == 200, host
        assert mod_gui._is_local_request({"Host": "127.0.0.1", "Origin": "http://127.0.0.1"}, 80), "80 포트는 Host 에 포트가 안 붙어요"
        assert not mod_gui._is_local_request({"Host": "127.0.0.1"}, port)
    finally:
        gui.shutdown()
        gui.server_close()
        th.join(timeout=2)

    import server  # type: ignore

    srv = server.create_server(port=0, touqi_dir=_tmp("t46"), auto_fallback_port=False)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    saved_quiet = os.environ.get("COMPANION_QUIET")
    os.environ["COMPANION_QUIET"] = "1"
    try:
        port = int(srv.server_address[1])
        for method in ("GET", "HEAD"):
            for path in ("/", "/api/health", "/api/asset?path=Graphics/a.png"):
                assert _gui_request(port, method, path, {"Host": f"evil.example:{port}"})[0] == 403, (method, path)
        assert _gui_request(port, "GET", "/api/health")[0] == 200
        assert _gui_request(port, "GET", "/", {"Host": f"localhost:{port}"})[0] == 200
    finally:
        if saved_quiet is None:
            os.environ.pop("COMPANION_QUIET", None)
        else:
            os.environ["COMPANION_QUIET"] = saved_quiet
        srv.shutdown()
        srv.server_close()


def test_47_gui_null_byte_path_is_404() -> None:
    _mod_gui, gui, th, port = _gui_server()
    try:
        for path in ("/files/skins/%00a.png", "/files/skins/a%00.png", "/files/skins/a%3Cb.png"):
            assert _gui_request(port, "GET", path)[0] == 404, path
    finally:
        gui.shutdown()
        gui.server_close()
        th.join(timeout=2)


def test_48_gui_ctrl_c_waits_for_rollback() -> None:
    """적용 도중 Ctrl+C 를 눌러도 작업 스레드가 되돌리기를 끝낸 뒤 닫혀야 해요."""
    import mod_gui

    events: list[str] = []
    started = threading.Event()

    def fake_apply(*, log, **_kw):  # noqa: ANN001, ANN003, ANN202
        try:
            log("[6/6] 적용 중")
            started.set()
            for _ in range(200):
                time.sleep(0.02)
                log("  -> 적용됨")
            events.append("applied")
        except BaseException:
            log("[경고] 롤백합니다")  # 되돌리는 동안의 기록은 막히면 안 돼요
            time.sleep(0.3)
            log("  -> 롤백됨")
            events.append("rolled_back")
            raise

    def interrupted_serve(self, poll_interval: float = 0.5) -> None:  # noqa: ANN001
        th = threading.Thread(target=lambda: real_serve(self, 0.05), daemon=True)
        th.start()
        port = int(self.server_address[1])
        body = json.dumps({"dry_run": False}).encode()
        assert _gui_request(port, "POST", "/api/apply", {"Content-Type": "application/json"}, body)[0] == 202
        assert started.wait(10)
        self.shutdown()
        raise KeyboardInterrupt

    real_serve = mod_gui._GuiServer.serve_forever
    saved_apply = mod_gui.mod_manager.apply_mods
    mod_gui.mod_manager.apply_mods = fake_apply
    mod_gui._GuiServer.serve_forever = interrupted_serve
    try:
        rc = mod_gui.main(["--no-browser", "--port", "0"])
    finally:
        mod_gui._GuiServer.serve_forever = real_serve
        mod_gui.mod_manager.apply_mods = saved_apply
    assert rc == 0 and events == ["rolled_back"], events


def test_49_first_run_without_caches_calls_real_builder_signatures() -> None:
    """캐시가 하나도 없는 새 사용자 길이에요. 만드는 함수가 안 받는 인자를 넘기면 첫 적용이 통째로 실패해요."""
    import inspect

    root = _tmp("t49")
    called: list[str] = []
    # 진짜 함수의 서명으로 호출을 맞춰 보기만 하고 그림은 만들지 않아요
    targets = {
        "skins.build_skins": "build_skin_overrides",
    }
    real_import = mm._optional_import

    def checked(name: str):  # noqa: ANN202
        real = real_import(name)
        if name not in targets:
            return real
        assert real is not None, f"{name} 을 불러오지 못했어요"
        fn_name = targets[name]
        sig = inspect.signature(getattr(real, fn_name))

        def stub(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
            sig.bind(*args, **kwargs)
            called.append(name)
            return {}

        return types.SimpleNamespace(**{fn_name: stub})

    saved = mm.MODS_DIR
    mm._optional_import, mm.MODS_DIR = checked, root  # type: ignore[assignment]
    try:
        mm._ensure_ingame_loose_caches(
            touqi_dir=root, resolved_game=root, skins_cache_dir=root / "skins", log=lambda _m: None,
        )
    finally:
        mm._optional_import, mm.MODS_DIR = real_import, saved  # type: ignore[assignment]
    assert set(called) == set(targets), called


def test_51_missing_packages_are_explained_on_screen() -> None:
    """부품을 안 깔고 적용을 누르면 `ModuleNotFoundError` 대신 설치 방법이 화면에 나와야 해요."""
    import mod_manager

    old = mod_manager.REQUIRED_PACKAGES
    mod_manager.REQUIRED_PACKAGES = {"no_such_package_here": "없는부품"}
    _gui, server, th, port = _gui_server()
    try:
        assert "없는부품" in json.loads(_gui_request(port, "GET", "/api/status")[1])["missing_packages_help"]
        st, _ = _gui_request(port, "POST", "/api/apply", {"Content-Type": "application/json"}, b"{}")
        assert st == 202, st
        for _ in range(200):
            job = json.loads(_gui_request(port, "GET", "/api/job")[1])
            if not job["running"]:
                break
            time.sleep(0.05)
        text = "\n".join(job["logs"])
        assert job["status"] == "error", job
        assert "없는부품" in text and "모드-설정.bat" in text and "pip" not in text, text
        assert "ModuleNotFoundError" not in text, text
    finally:
        mod_manager.REQUIRED_PACKAGES = old
        server.shutdown()
        server.server_close()
        th.join(timeout=2)
    assert mod_manager.missing_packages_help() is None


def test_53_finished_swap_is_not_undone_when_journal_stays() -> None:
    """교체는 끝났는데 기록 파일만 못 지웠을 때, 다음 실행이 끝난 교체를 되돌리면 안 돼요."""
    game, plan = _swap_plan(_tmp("t53"))
    swap = mm._PackSwap(game)
    swap.stage(plan)
    swap.swap()
    real, mm.remove_file = mm.remove_file, lambda _p: False
    try:
        swap.commit()
    finally:
        mm.remove_file = real
    mm.recover_interrupted_swap(game, lambda _m: None)
    assert _pack_state(game) == {"NEW"} and _leftovers(game) == [], (_pack_state(game), _leftovers(game))


def test_54_font_without_backup_is_saved_first_or_left_alone() -> None:
    root = _tmp("t54")
    ko, game = root / "ko", root / "game"
    (ko / "backup").mkdir(parents=True)
    font = game / "Asset" / "font"
    _write(font / "malgun.ttf", b"malgun")
    _write(font / "msyh.ttc", b"original font")
    old = mm.EXPECTED_MSYH_SHA256

    def apply() -> None:
        mm._prepare_and_apply_engine_and_msyh(game, ko, dry_run=False, log=lambda _m: None)

    real, mm._ensure_import_paths = mm._ensure_import_paths, lambda *_a: None
    real(TOUQI_DIR)
    try:
        apply()
        assert (font / "msyh.ttc").read_bytes() == b"original font", "모르는 글꼴은 백업 없이 덮으면 안 돼요"
        mm.EXPECTED_MSYH_SHA256 = hashlib.sha256(b"original font").hexdigest()
        apply()
        assert (font / "msyh.ttc").read_bytes() == b"malgun"
        assert (ko / "backup" / "msyh.ttc").read_bytes() == b"original font", "바꾸기 전에 원본을 백업해야 해요"
    finally:
        mm.EXPECTED_MSYH_SHA256, mm._ensure_import_paths = old, real


def test_55_avatar_eye_lists_match() -> None:
    """그림을 만드는 쪽과 게임 안 모드가 아는 「눈 그림」 목록이 같아야 옵션이 먹어요."""
    from skins import eye_tint

    assert {p.lower() for p in eye_tint.AVATAR_EYE_PATHS} == set(pim.AVATAR_EYE_PATHS)
    assert "graphics/oafs/眼-90%/1.png" in pim.AVATAR_EYE_PATHS
    assert all(pim._is_eye_logical_path(p) for p in eye_tint.AVATAR_EYE_PATHS)


def test_56_wide_narration_fits_the_black_band() -> None:
    """두 줄짜리 검은 띠 해설이 번역으로 세 줄이 되면, 첫 줄이 배경 위로 나가지 않게 넓은 두 줄로 적어요."""
    if not HAS_TOUQI:
        raise Skip("한글패치 폴더가 없어요")
    mm._ensure_import_paths(TOUQI_DIR)
    import apply_translations as at  # type: ignore

    ko = "아주 긴 해설이라 예전 너비로는 세 줄이 되던 글이에요 그래서 첫 줄이 검은 띠 위로 올라가 배경과 겹쳐 보였어요 이제는 두 줄로 들어가요"
    out = at._op100_two_wide_lines([ko])
    assert out is not None and len(out) == 2 and " ".join(out) == ko, out
    assert all(at._op100_line_width(ln) <= at._OP100_BAND_MAX_W for ln in out), out
    assert at._op100_two_wide_lines([" ".join([ko] * 2)]) is None, "넓은 두 줄에도 안 들어가는 글은 건드리지 않아요"


def test_52_raw_images_have_no_hidden_metadata() -> None:
    """배포하는 JPG 에는 그림을 그리는 데 필요한 칸만 있어야 해요."""
    for fp in sorted((MODS_DIR / "assets").rglob("*.jpg")):
        if not fp.relative_to(MODS_DIR).parts[1].startswith("raw"):
            continue
        raw, i = fp.read_bytes(), 2
        while raw[i + 1] != 0xDA:
            marker = raw[i + 1]
            assert marker == 0xE0 or not (0xE1 <= marker <= 0xEF or marker == 0xFE), f"{fp.name}: 0x{marker:02x}"
            i += 2 + int.from_bytes(raw[i + 2 : i + 4], "big")


def _commit_with_stuck_journal(game: Path, plan: list) -> mm._PackSwap:
    """기록 파일을 지우지도 고쳐 쓰지도 못하는 채로 교체를 확정해요(백신이 쥐고 있을 때)."""
    swap = mm._PackSwap(game)
    swap.stage(plan)
    swap.swap()
    real_rm, real_json = mm.remove_file, mm._atomic_write_json

    def stuck(*_a: object) -> None:
        raise PermissionError("기록 파일이 잠겨 있어요(시험)")

    mm.remove_file = lambda p: False if Path(p) == swap._journal else real_rm(p)  # type: ignore[assignment]
    mm._atomic_write_json = stuck  # type: ignore[assignment]
    try:
        swap.commit()
    finally:
        mm.remove_file, mm._atomic_write_json = real_rm, real_json  # type: ignore[assignment]
    return swap


def test_57_finished_swap_survives_when_done_cannot_be_written() -> None:
    game, plan = _swap_plan(_tmp("t57"))
    swap = _commit_with_stuck_journal(game, plan)
    assert swap._journal is not None and swap._journal.is_file(), "전제: 기록이 남아 있어야 해요"
    mm.recover_interrupted_swap(game, lambda _m: None)
    assert _pack_state(game) == {"NEW"} and _leftovers(game) == [], (_pack_state(game), _leftovers(game))


def test_57b_partly_deleted_previous_files_do_not_mix_packs() -> None:
    """기록을 못 고친 채 이전 파일도 몇 개만 지워졌을 때, 남은 것만 되돌리면 팩이 섞여요."""
    game, plan = _swap_plan(_tmp("t57b"))
    swap = mm._PackSwap(game)
    swap.stage(plan)
    swap.swap()
    prevs = [p for _dst, p in swap._swapped if p is not None]
    for p in prevs[:3]:
        p.unlink()
    mm.recover_interrupted_swap(game, lambda _m: None)
    assert _pack_state(game) == {"NEW"} and _leftovers(game) == [], (_pack_state(game), _leftovers(game))


def test_58_recovery_does_not_put_old_packs_under_a_new_filemap() -> None:
    """팩 몇 개만 바꾸고 꺼진 뒤 다른 것이 위치표를 새로 깔았으면, 옛 팩을 덮지 않아요."""
    game, plan = _swap_plan(_tmp("t58"))
    swap = mm._PackSwap(game)
    swap.stage(plan)
    real, count = mm.replace_file, [0]

    class Killed(BaseException):
        pass

    def killing(src: Path, dst: Path) -> None:
        if count[0] == 2:
            raise Killed()
        real(src, dst)
        if Path(dst).parent.name == "data" and Path(dst).name in mm.ALL_DATA_PACKS:
            count[0] += 1

    mm.replace_file = killing  # type: ignore[assignment]
    try:
        swap.swap()
    except Killed:
        pass
    finally:
        mm.replace_file = real  # type: ignore[assignment]
    assert _pack_state(game) == {"NEW", "PREV"}, _pack_state(game)
    (game / "Asset" / "data" / "filemap.bin").write_bytes(b"STEAM-filemap")
    mm.recover_interrupted_swap(game, lambda _m: None)
    left = {n: (game / "Asset" / "data" / n).read_bytes()[:3] for n in mm.ALL_DATA_PACKS}
    assert sum(v == b"NEW" for v in left.values()) == 2 and _leftovers(game) == [], (left, _leftovers(game))


def test_59_lock_works_without_shared_tool() -> None:
    """한패의 공용 도구가 없는 옛 배치에서도 다른 프로세스와 겹치지 않아요."""
    root = _tmp("t59")
    real, mm._mods_link = mm._mods_link, lambda: None  # type: ignore[assignment]
    code = ("import sys; sys.path.insert(0, sys.argv[1]); import safe_io; from pathlib import Path\n"
            "try:\n    safe_io.lock_folders(Path(sys.argv[2])).__enter__(); print('entered')\n"
            "except RuntimeError: print('busy')")

    def other() -> str:
        return subprocess.run([sys.executable, "-B", "-c", code, str(MODS_DIR), str(root)], capture_output=True, text=True,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()

    try:
        with mm._game_write_lock(root):
            assert other() == "busy"
        assert other() == "entered"
    finally:
        mm._mods_link = real  # type: ignore[assignment]


def _link():  # noqa: ANN202
    _need_touqi()
    mm._ensure_import_paths(TOUQI_DIR)
    import mods_link  # type: ignore

    return mods_link


def test_60_old_manager_lock_is_held_until_the_end() -> None:
    link = _link()
    root = _tmp("t60")
    (root / ".write.lock").write_bytes(b"")
    code = ("import msvcrt, sys\nfh = open(sys.argv[1], 'a+b'); fh.seek(0)\n"
            "try:\n    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1); print('entered')\nexcept OSError: print('busy')")
    if sys.platform != "win32":
        raise Skip("옛 모드 매니저는 Windows 에서만 돌아요")

    def old_manager() -> str:
        return subprocess.run([sys.executable, "-B", "-c", code, str(root / ".write.lock")], capture_output=True, text=True,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()

    with link.write_lock(root):
        assert old_manager() == "busy", "작업하는 동안 옛 모드 매니저가 끼어들면 안 돼요"
    assert old_manager() == "entered"


def test_61_leftover_work_folders_are_swept_but_live_ones_stay() -> None:
    link = _link()
    temp = Path(tempfile.gettempdir())
    dead, old, fresh, other = (temp / n for n in ("touqi-ko-aaaaaaa1", "touqi-mods-stage-aaaaaaa2", "touqi-ko-aaaaaaa3", "touqi-ko-my-folder"))
    for d in (dead, old, fresh, other):
        _write(d / "work" / "data00.bin", b"x")
    (dead / ".alive").write_bytes(b"")
    os.utime(old, (time.time() - 2 * 86400,) * 2)
    with link.work_dir("touqi-ko-") as live:
        assert not dead.exists() and not old.exists(), "끊긴 폴더는 치워야 해요"
        assert fresh.exists() and other.exists(), "쓰는 중일지 모르는 것과 우리 것이 아닌 것은 둬요"
        code = "import sys; sys.path.insert(0, sys.argv[1]); import mods_link; print(mods_link.sweep_work_dirs())"
        out = subprocess.run([sys.executable, "-B", "-c", code, str(mm._touqi_tools_dir(TOUQI_DIR))], capture_output=True, text=True,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()
        assert out == "0" and live.is_dir(), "다른 창이 쓰는 폴더는 지우면 안 돼요"
    assert not live.parent.exists()


def test_62_interrupted_mark_is_adopted_with_the_backup() -> None:
    link = _link()
    root = _tmp("t62")
    _write(root / "old" / "manifest.json", b"{}")
    link.begin(root / "old", "install")
    link.copy_tree_atomically(root / "old", root / "new")
    assert link.unfinished(root / "new", root / "game"), "끊긴 게임이라는 표시도 이어받아야 해요"


def test_63_name_mode_is_written_to_the_install_record() -> None:
    root = _tmp("t63")
    record = root / "backup" / "installed-version.json"
    mm._save_ko_name_mode(root, "pinyin")
    assert not record.exists(), "설치 기록이 없으면 만들지 않아요"
    _write(record, b'{"version": "1.2.3", "name_mode": "hanja"}')
    mm._save_ko_name_mode(root, "pinyin")
    assert json.loads(record.read_text(encoding="utf-8")) == {"version": "1.2.3", "name_mode": "pinyin"}
    assert mm._read_installed_ko_name_mode(root) == "pinyin"
    real, logs = mm._atomic_write_json, []

    def locked(*_a: object) -> None:
        raise PermissionError("잠김(시험)")

    mm._atomic_write_json = locked  # type: ignore[assignment]
    try:
        mm._save_ko_name_mode(root, "hanja", logs.append)
    finally:
        mm._atomic_write_json = real  # type: ignore[assignment]
    assert len(logs) == 1 and "적지 못했어요" in logs[0], logs


def test_64_packages_are_offered_and_installed_with_this_python() -> None:
    import builtins

    class Pip:
        code, line = 0, b"Collecting numpy\r\n"

        def __init__(self, cmd: list[str], **_kw: object) -> None:
            calls.append(cmd)
            self.stdout = io.BytesIO(self.line)
            if self.code == 0:
                mm.REQUIRED_PACKAGES = {}  # 받았으니 이제 있어요

        def wait(self) -> int:
            return self.code

        poll = wait

    saved = (mm.REQUIRED_PACKAGES, mm.subprocess.Popen, builtins.input)
    calls: list[list[str]] = []
    mm.REQUIRED_PACKAGES = {"no_such_package_here": "없는부품"}
    mm.subprocess.Popen = Pip  # type: ignore[assignment,misc]
    try:
        builtins.input = lambda _p="": "n"
        assert mm.offer_packages() is False and not calls
        builtins.input = lambda _p="": ""
        assert mm.offer_packages() is True
        assert calls[0][:4] == [sys.executable, "-m", "pip", "install"] and calls[0][-1].endswith("requirements.txt"), calls
        mm.REQUIRED_PACKAGES, Pip.code = {"no_such_package_here": "없는부품"}, 1
        assert mm.offer_packages() is False, "못 받았으면 받았다고 하면 안 돼요"
        # 모드 창의 「지금 받기」도 같은 길이에요. 받은 줄은 진행 기록에 보여요
        for code, want in ((1, "error"), (0, "done")):
            mm.REQUIRED_PACKAGES, Pip.code = {"no_such_package_here": "없는부품"}, code
            _gui, server, th, port = _gui_server()
            try:
                assert _gui_request(port, "POST", "/api/packages", {"Content-Type": "application/json"}, b"{}")[0] == 202
                for _ in range(200):
                    job = json.loads(_gui_request(port, "GET", "/api/job")[1])
                    if not job["running"]:
                        break
                    time.sleep(0.05)
            finally:
                server.shutdown()
                server.server_close()
                th.join(timeout=2)
            assert job["status"] == want and "Collecting numpy" in job["logs"], job
    finally:
        mm.REQUIRED_PACKAGES, mm.subprocess.Popen, builtins.input = saved  # type: ignore[assignment,misc]
    assert mm.offer_packages() is True
    # 받다가 끊겨 빈 폴더만 남은 부품은 「있어요」가 아니에요
    root = _tmp("t64")
    (root / "touqi_half_part").mkdir()
    sys.path.append(str(root))
    mm.REQUIRED_PACKAGES = {"touqi_half_part": "반쪽부품"}
    try:
        assert mm._missing_packages() == ["반쪽부품"]
    finally:
        mm.REQUIRED_PACKAGES = saved[0]
        sys.path.remove(str(root))


def test_65_cli_passes_the_game_folder_when_adopting() -> None:
    root = _tmp("t65")
    seen: list[object] = []
    real, mm.adopt_old_state = mm.adopt_old_state, lambda log=print, game_dir=None: seen.append(game_dir)  # type: ignore[assignment]
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            mm.main(["status", "--game-dir", str(root)])
    finally:
        mm.adopt_old_state = real  # type: ignore[assignment]
    assert seen == [root], seen


def test_66_bats_alone_explain_themselves() -> None:
    """ZIP 안에서 바로 열면 윈도우가 그 bat 하나만 풀어요. 파이썬 오류 대신 할 일을 알려 줘야 해요."""
    if sys.platform != "win32":
        raise Skip("bat 은 Windows 에서만 돌아요")
    root = _tmp("t66")
    for name in ("모드-설정.bat", "원복.bat", "컴패니언-열기.bat"):
        shutil.copyfile(MODS_DIR / name, root / name)
        r = subprocess.run(["cmd", "/d", "/c", str(root / name)], capture_output=True, stdin=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out = (r.stdout + r.stderr).decode("utf-8", "replace")
        assert r.returncode == 1 and "압축을 한 폴더에" in out and "can't open file" not in out, (name, r.returncode, out)


def test_67_gui_has_no_dead_ends() -> None:
    """화면에 쓸모없는 단추 · 개발자용 글이 없어야 해요."""
    _gui, server, th, port = _gui_server()
    try:
        page = _gui_request(port, "GET", "/")[1]
        page = page.decode("utf-8") if isinstance(page, bytes) else page
    finally:
        server.shutdown()
        server.server_close()
        th.join(timeout=2)
    assert "touqi/backups" not in page and "서버와 통신하지 못했어요" not in page
    assert re.search(r'id="link-skins" style="display:none"', page)
    # 처음 고른 스킨은 게임 안처럼 원작이고, 카드는 고를 수 있는 스킨과 같아요
    import mod_manager

    assert 'theme: "original"' in page and mod_manager.DEFAULT_THEME == "original" and "__" not in re.sub(r"__TOUQI\w*", "", page)
    assert set(re.findall(r'data-theme="(\w+)"', page)) == set(mod_manager.VALID_THEMES)


def test_68_phone_set_only_uses_values_the_manager_accepts() -> None:
    """폰용 묶음의 글꼴이 화면 · 명령줄 · 글꼴 만들기 세 곳에 모두 있고, 고른 테마는 건드리지 않아야 해요."""
    import mod_manager
    from qol import font_preset as fp

    assert tuple(fp.FONT_PRESETS) == tuple(mod_manager.VALID_FONT_PRESETS)
    assert set(fp.RENDER_PX) == set(fp.FONT_PRESETS) - {"pixel"}
    assert all(p18 <= 18 and p26 <= 26 for p18, p26 in fp.RENDER_PX.values()), "글자가 칸보다 크면 안 돼요"
    page = "".join((MODS_DIR / "gui" / n).read_text(encoding="utf-8") for n in ("index.html", "gui.js"))
    assert set(re.findall(r'data-font="(\w+)"', page)) == set(fp.FONT_PRESETS)
    handler = re.search(r'getElementById\("btn-phone-set"\)\.addEventListener\("click", \(\) => \{(.*?)\n\}\);', page, re.S)
    assert handler, "폰용 단추가 이어져 있어야 해요"
    assert 'state.font_preset = "phone"' in handler[1]
    assert set(re.findall(r"state\.(\w+) = ", handler[1])) == {"font_preset", "timeout_mult", "caution_hints", "puzzle_moves"}


TESTS: list[Callable[[], None]] = [
    test_01_strip_recovers_half_injected_tail,
    test_02_inject_twice_thrice_and_replaces_old_runtime,
    test_03_inject_rejects_marker_inside_runtime,
    test_04_missing_node_is_a_named_error,
    test_05_install_without_node_skips_syntax_check,
    test_06_install_rolls_back_engine_when_bitmap_write_fails,
    test_07_install_over_half_injected_engine_file,
    test_08_restore_keeps_current_base_not_stale_backup,
    test_09_backup_refuses_modded_data_pack,
    test_10_backup_refuses_modded_shaders_and_accepts_clean,
    test_11_corrupt_manifest_and_active_mods,
    test_12_pack_swap_restores_previous_state_not_originals,
    test_13_engine_step_reports_rollback_even_when_it_fails,
    test_14_game_write_lock_blocks_second_writer,
    test_15_steam_build_mismatch_is_detected,
    test_16_missing_korean_patch_dir_gives_actionable_error,
    test_17_env_dirs_tolerate_quotes_and_unicode,
    test_18_cli_survives_cp949_pipe,
    test_19_bat_files_are_crlf_without_bom,
    test_20_non_finite_timeout_is_rejected_clearly,
    test_21_companion_port_in_use_falls_back,
    test_21b_companion_port_boundary_uses_system_allocation,
    test_22_companion_truncated_slice_closes_connection,
    test_23_companion_path_traversal_matrix,
    test_24_companion_first_run_errors_are_friendly,
    test_25_build_data_writes_json_atomically,
    test_26_font_cache_is_invalidated_before_rebuild,
    test_27_gui_rejects_cross_origin_and_foreign_host_posts,
    test_28_gui_static_only_serves_preview_file_types,
    test_29_gui_error_text_names_empty_exceptions,
    test_30_gui_does_not_share_a_busy_port_on_windows,
    test_31_gui_status_is_cached_briefly,
    test_32_existing_skin_caches_are_checked_every_time,
    test_34_rollback_continues_past_a_locked_file,
    test_35_killed_swap_never_loses_filemap_and_is_recovered,
    test_36_recovery_leaves_finished_swaps_and_steam_repairs_alone,
    test_37_original_restore_brings_everything_back,
    test_38_original_restore_refuses_when_mod_backup_list_is_missing,
    test_39_original_restore_refuses_known_mod_shader_without_backup,
    test_40_original_restore_checks_backups_before_touching_the_game,
    test_41_original_restore_is_all_or_nothing,
    test_42_restore_stops_when_steam_build_differs,
    test_43_original_restore_finds_font_backup_or_says_it_did_not,
    test_44_old_backup_holding_mod_shader_is_not_used_as_original,
    test_45_read_only_files_do_not_block_or_leave_junk,
    test_46_servers_reject_foreign_host_on_get,
    test_47_gui_null_byte_path_is_404,
    test_48_gui_ctrl_c_waits_for_rollback,
    test_49_first_run_without_caches_calls_real_builder_signatures,
    test_51_missing_packages_are_explained_on_screen,
    test_52_raw_images_have_no_hidden_metadata,
    test_53_finished_swap_is_not_undone_when_journal_stays,
    test_54_font_without_backup_is_saved_first_or_left_alone,
    test_55_avatar_eye_lists_match,
    test_56_wide_narration_fits_the_black_band,
    test_57_finished_swap_survives_when_done_cannot_be_written,
    test_57b_partly_deleted_previous_files_do_not_mix_packs,
    test_58_recovery_does_not_put_old_packs_under_a_new_filemap,
    test_59_lock_works_without_shared_tool,
    test_60_old_manager_lock_is_held_until_the_end,
    test_61_leftover_work_folders_are_swept_but_live_ones_stay,
    test_62_interrupted_mark_is_adopted_with_the_backup,
    test_63_name_mode_is_written_to_the_install_record,
    test_64_packages_are_offered_and_installed_with_this_python,
    test_65_cli_passes_the_game_folder_when_adopting,
    test_66_bats_alone_explain_themselves,
    test_67_gui_has_no_dead_ends,
    test_68_phone_set_only_uses_values_the_manager_accepts,
]


def main(argv: list[str] | None = None) -> int:
    only = set((argv if argv is not None else sys.argv[1:]))
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="backslashreplace")  # type: ignore[union-attr]
        except Exception:
            pass
    passed = failed = skipped = 0
    for fn in TESTS:
        if only and not any(tok in fn.__name__ for tok in only):
            continue
        try:
            fn()
        except Skip as exc:
            skipped += 1
            print(f"[SKIP] {fn.__name__}: {exc}")
        except BaseException as exc:  # noqa: BLE001 - 시험 러너는 모든 실패를 세야 해요
            if isinstance(exc, KeyboardInterrupt):
                raise
            failed += 1
            print(f"[FAIL] {fn.__name__}: {type(exc).__name__}: {exc}")
            tb = traceback.format_exc().rstrip().splitlines()
            print("       " + "\n       ".join(tb[-6:]))
        else:
            passed += 1
            print(f"[PASS] {fn.__name__}")
    if not _KEEP_TMP:
        shutil.rmtree(TMP_ROOT, ignore_errors=True)
    total = passed + failed + skipped
    print(f"\n=== overhaul fixes: 통과 {passed} / 실패 {failed} / 건너뜀 {skipped} (총 {total}) ===")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
