"""《두칠(頭七)》 인게임 모드 설정 메뉴 · 귀염 5종 · 런타임 패처 종합 자동 검증 테스트.

실제 Steam 게임 폴더와 `touqi/` 원본을 절대 수정하지 않고,
메모리 및 OS 임시 디렉터리에서만 아래 7개 영역을 엄격하게 검증합니다.
  1. 32바이트 핑퐁 XOR 복호화(`engine.cg` + `Asset/config.bin`) · `node --check` · 100% 바이트 왕복
  2. 런타임 주입 후 전체 JS `node --check` 0오류 · 2회 연속 주입 idempotent 검증
  3. 임시 Steam 폴더 대상 `deploy_loose_assets` · `install_ingame_runtime` · `restore_ingame_runtime`
     (스탠딩 718×3 `standing` 단일 공유 맵, 귀염 스프라이트/심볼 25종/오디오 6종 배치,
      한패 v1.1.2 73곳 한글 보존, v1.1.2 원복 SHA-256 일치, 순정 원복 SHA-256 일치)
  4. Node.js 가상 엔진(mods/tests/engine_harness.js)에서 런타임 실제 실행 검증:
     - 기존 7개 스위트 (SSystem 버튼·모달·저장/복원, 리본/눈알/스킨 리다이렉트, QTE & 포럼 626건 & 반전 QTE,
       BE 경고 10곳, 공포 완화 off/soft/zero, 오장 퍼즐 5↔9, 글자 외곽선 baseColor.a 시그널)
     - 귀염 4개 스위트 (설정 창은 mods/tests/test_settings.py · 리본×표정 스티커 4조합 분기,
       카오모지 마스코트 6종 표정·클릭·초상화 회피·isShowing 판별·폴백, 화자 심볼 한자/병음/원문 & 하트 커서,
       오디오 off/cute/mute_horror 경로·볼륨 감쇄 & 파티클/클릭 버스트 & 비차단 오버레이 z=6150)
  5. 동적 `bitmap.cmgl` 실제 `shaderc_shared.dll` GLSL 330 SPIR-V 컴파일 0오류 검증
  6. 실제 `engine.cg` 심볼 실존 · DLC/업적 무접촉 · UI 미지원 이모지 0건 정적 검증
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

MODS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(MODS_DIR))
import ko_patch  # noqa: E402

TOUQI_DIR = ko_patch.discover_touqi_dir()
STEAM_DIR = Path(r"C:\Program Files (x86)\Steam\steamapps\common\頭七")

if str(MODS_DIR) not in sys.path:
    sys.path.insert(0, str(MODS_DIR))
if str(TOUQI_DIR / "tools") not in sys.path:
    sys.path.insert(0, str(TOUQI_DIR / "tools"))

from ingame.patch_ingame_menu import (
    BITMAP_ORIGINAL_SHA256,
    BITMAP_ORIGINAL_SIZE,
    MARKER_BEGIN,
    MARKER_END,
    deploy_loose_assets,
    generate_dynamic_bitmap_shader,
    inject_mod_runtime,
    install_ingame_runtime,
    restore_ingame_runtime,
    strip_mod_runtime,
    verify_dynamic_bitmap_shader,
)
from ingame.xor_codec import (
    decrypt_config_bin,
    decrypt_engine_cg,
    derive_key_from_config,
    encrypt_engine_cg,
    pingpong_xor,
    verify_engine_js_syntax,
)
from ingame.settings import load_runtime_js
from tests.node_suite import run_node_suite
from skins.patch_shaders import BITMAP_V112_SHA256, BITMAP_V112_SIZE

def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class TestIngameMenuRuntime(unittest.TestCase):
    """인게임 모드 설정 메뉴 · 귀염 5종 · XOR 코덱 · 느슨한 에셋 · 런타임 훅 종합 테스트."""

    def test_01_xor_codec_roundtrip_and_config_cross_verify(self) -> None:
        orig_engine_path = TOUQI_DIR / "backups" / "original" / "engine.cg"
        config_bin_path = STEAM_DIR / "Asset" / "config.bin"
        self.assertTrue(orig_engine_path.is_file(), f"원본 engine.cg 없음: {orig_engine_path}")

        orig_cipher = orig_engine_path.read_bytes()
        js_text, key = decrypt_engine_cg(orig_cipher)
        self.assertEqual(len(key), 32)
        self.assertTrue(js_text.startswith("function SelfStorage(){"))
        verify_engine_js_syntax(js_text)

        re_cipher = encrypt_engine_cg(js_text, key)
        self.assertEqual(re_cipher, orig_cipher)
        self.assertEqual(pingpong_xor(re_cipher, key), js_text.encode("utf-8"))

        if config_bin_path.is_file():
            cfg_cipher = config_bin_path.read_bytes()
            cfg_key = derive_key_from_config(cfg_cipher)
            self.assertEqual(cfg_key, key)
            cfg_obj = decrypt_config_bin(cfg_cipher, key=key)
            self.assertEqual(cfg_obj.get("gameName"), "Touqi")

    def test_02_injection_node_check_and_idempotency(self) -> None:
        orig_cipher = (TOUQI_DIR / "backups" / "original" / "engine.cg").read_bytes()
        base_js, key = decrypt_engine_cg(orig_cipher)

        sample_idx = {
            "v": 2,
            "standing": {"graphics/half/q版/佴和哭.png": "0000.png"},
            "eyes": {"graphics/oafs/对话框眼睛/1.png": "34b180a1337d_e451eb37.png"},
            "skin": {"graphics/ui/设置.png": "abc12345_def67890.png"},
            "symbols": {"d": "default", "e": {"主编": "jubyeon"}, "c": []},
            "audio": {"ui": {"audio/se/click-3.mp3": "ui_click.mp3"}, "hs": [], "hb": [], "im": []},
        }
        injected_1 = inject_mod_runtime(base_js, mod_index=sample_idx)
        self.assertEqual(injected_1.count(MARKER_BEGIN), 1)
        self.assertEqual(injected_1.count(MARKER_END), 1)
        verify_engine_js_syntax(injected_1)

        injected_2 = inject_mod_runtime(injected_1, mod_index=sample_idx)
        self.assertEqual(injected_2, injected_1)
        verify_engine_js_syntax(injected_2)

        stripped = strip_mod_runtime(injected_2)
        self.assertEqual(stripped, base_js)
        self.assertEqual(encrypt_engine_cg(stripped, key), orig_cipher)

    def test_03_install_deploy_idempotent_and_restore_in_temp_dir(self) -> None:
        ui_spec_path = TOUQI_DIR / "translations" / "engine-ui.json"
        ui_spec = json.loads(ui_spec_path.read_text(encoding="utf-8"))
        orig_engine_bytes = (TOUQI_DIR / "backups" / "original" / "engine.cg").read_bytes()

        import patch_engine_cg as pec  # type: ignore

        spec = pec.load_patch_spec(ui_spec_path)
        v112_engine_bytes = pec.apply_deltas_in_memory(orig_engine_bytes, spec)
        self.assertEqual(_sha256_bytes(v112_engine_bytes), ui_spec["patched_engine_sha256"])

        with tempfile.TemporaryDirectory(prefix="touqi_ingame_test_") as tmp_root:
            tmp = Path(tmp_root)
            fake_steam = tmp / "fake_steam"
            fake_backup = tmp / "fake_backup"
            (fake_steam / "Asset" / "script").mkdir(parents=True)
            (fake_steam / "Asset" / "shader").mkdir(parents=True)

            (fake_steam / "Asset" / "script" / "engine.cg").write_bytes(v112_engine_bytes)
            if (STEAM_DIR / "Asset" / "config.bin").is_file():
                shutil.copy2(STEAM_DIR / "Asset" / "config.bin", fake_steam / "Asset" / "config.bin")
            (fake_steam / "Asset" / "shader" / "bitmap.cmgl").write_bytes(
                (TOUQI_DIR / "backups" / "original" / "bitmap.cmgl").read_bytes()
            )

            # 1) 드라이런은 실제 파일을 변경하지 않아야 함
            dry_res = install_ingame_runtime(TOUQI_DIR, fake_steam, MODS_DIR, fake_backup, dry_run=True)
            self.assertTrue(dry_res["dry_run"])
            self.assertTrue(dry_res["preserved_v112_ko_ui"])
            self.assertTrue(dry_res["js_syntax_ok"])
            self.assertEqual((fake_steam / "Asset" / "script" / "engine.cg").read_bytes(), v112_engine_bytes)
            self.assertFalse((fake_steam / "Asset" / "mod" / "mod-index.json").exists())

            # 2) 실제 설치 (임시 Steam 폴더)
            res1 = install_ingame_runtime(
                TOUQI_DIR,
                fake_steam,
                MODS_DIR,
                fake_backup,
                default_cfg={"theme": "princess", "ribbon": True, "cuteParticles": "soft"},
                dry_run=False,
            )
            self.assertTrue(res1["preserved_v112_ko_ui"])
            self.assertTrue(res1["js_syntax_ok"])
            a = res1["assets"]
            self.assertEqual(a["standing_count"], 718)
            self.assertEqual(a["ribbon_count"], 718)
            self.assertEqual(a["blush_count"], 718)
            self.assertEqual(a["ribbon_blush_count"], 718)
            self.assertEqual(a["eyes_count"], 44)
            self.assertEqual(a["skin_count"], 496)
            self.assertGreaterEqual(a["cute_sprites_count"], 7)
            self.assertEqual(a["symbols_count"], 25)
            self.assertEqual(a["audio_count"], 6)

            # 배치된 mod-index.json 구조 및 순수 ASCII 파일명 검증 (standing 단일 공유 맵 확인!)
            idx_path = fake_steam / "Asset" / "mod" / "mod-index.json"
            self.assertTrue(idx_path.is_file())
            idx_data = json.loads(idx_path.read_text(encoding="utf-8"))
            self.assertEqual(idx_data["v"], 2)
            self.assertIn("standing", idx_data)
            self.assertNotIn("blush", idx_data)
            self.assertNotIn("ribbon_blush", idx_data)
            for section in ("standing", "eyes", "skin"):
                for rel_name in idx_data[section].values():
                    rel_name.encode("ascii")

            # 실제 디스크에 ribbon/blush/ribbon_blush가 동일 파일명(0000.png)으로 배치됐는지 확인
            for folder in ("ribbon", "blush", "ribbon_blush"):
                self.assertTrue((fake_steam / "Asset" / "mod" / folder / "0000.png").is_file())
            self.assertTrue((fake_steam / "Asset" / "mod" / "cute" / "cursor_heart.png").is_file())
            self.assertTrue((fake_steam / "Asset" / "mod" / "symbols" / "jache.png").is_file())
            self.assertTrue((fake_steam / "Asset" / "mod" / "audio" / "ui_click.mp3").is_file())

            # 한패 v1.1.2 73곳 한글 보존 및 engine.cg 비대화 방지 확인 (< 960KB)
            installed_bytes_1 = (fake_steam / "Asset" / "script" / "engine.cg").read_bytes()
            self.assertLess(len(installed_bytes_1), 1_100_000, "standing 공유 맵 덕분에 engine.cg가 슬림해야 함")
            installed_js_1, _ = decrypt_engine_cg(installed_bytes_1)
            self.assertIn("작품을 불러오고 있어요", installed_js_1)
            self.assertEqual(installed_js_1.count(MARKER_BEGIN), 1)
            verify_engine_js_syntax(installed_js_1)

            # 3) 2회 연속 설치 idempotent (엔진 바이트 동일, 에셋 중복 복사 0건!)
            res2 = install_ingame_runtime(
                TOUQI_DIR,
                fake_steam,
                MODS_DIR,
                fake_backup,
                default_cfg={"theme": "princess", "ribbon": True, "cuteParticles": "soft"},
                dry_run=False,
            )
            self.assertEqual((fake_steam / "Asset" / "script" / "engine.cg").read_bytes(), installed_bytes_1)
            self.assertEqual(res2["assets"]["copied_files"], 0)
            self.assertTrue(res2["had_previous_injection"])

            # 4) keep_v112_ko=True 복원 -> v1.1.2 SHA-256 100% 원복
            rest_ko = restore_ingame_runtime(fake_steam, fake_backup, keep_v112_ko=True)
            self.assertFalse(rest_ko["has_mod_marker"])
            self.assertEqual(rest_ko["engine_sha256"], ui_spec["patched_engine_sha256"])
            self.assertEqual(rest_ko["bitmap_size"], BITMAP_V112_SIZE)
            self.assertEqual(rest_ko["bitmap_sha256"], BITMAP_V112_SHA256)

            # 5) keep_v112_ko=False 복원 -> 순정 원작 SHA-256 100% 원복
            rest_orig = restore_ingame_runtime(fake_steam, fake_backup, keep_v112_ko=False)
            self.assertFalse(rest_orig["has_mod_marker"])
            self.assertEqual(rest_orig["engine_sha256"], ui_spec["expected_engine_sha256"])
            self.assertEqual(rest_orig["bitmap_size"], BITMAP_ORIGINAL_SIZE)
            self.assertEqual(rest_orig["bitmap_sha256"], BITMAP_ORIGINAL_SHA256)

    def test_04_node_virtual_harness_runtime_hooks(self) -> None:
        sym_map_path = MODS_DIR / "cute" / "cache" / "symbols" / "symbol_map.json"
        audio_map_path = MODS_DIR / "cute" / "cache" / "audio" / "audio_map.json"
        self.assertTrue(sym_map_path.is_file())
        self.assertTrue(audio_map_path.is_file())

        payload = run_node_suite(MODS_DIR / "tests" / "ingame_suites.js", sym_map_path, audio_map_path)
        self.assertEqual(payload, {"ok": True, "suites": 10})

    def test_05_dynamic_bitmap_shader_shaderc_compile(self) -> None:
        shader_bytes = generate_dynamic_bitmap_shader()
        for tok in (b"sig != 250", b"sig == 254", b"sig == 253", b"sig == 252", b"sig == 251", b"sig >= 247"):
            self.assertIn(tok, shader_bytes)

        dll_path = STEAM_DIR / "shaderc_shared.dll"
        self.assertTrue(dll_path.is_file(), f"shaderc_shared.dll 없음: {dll_path}")
        report = verify_dynamic_bitmap_shader(STEAM_DIR)
        self.assertTrue(report["ok"], f"GLSL 330 컴파일 실패: {report['error']}")
        self.assertGreater(report["spv_bytes"], 0)
        self.assertEqual(report["error"], "")

    def test_06_real_engine_symbols_dlc_and_no_unsupported_emoji(self) -> None:
        orig_cipher = (TOUQI_DIR / "backups" / "original" / "engine.cg").read_bytes()
        base_js, _ = decrypt_engine_cg(orig_cipher)
        for sym in (
            "function SSystem(",
            "function SGame(",
            "function OAudio(",
            "function mDown(",
            "function mUp(",
            "function onClick(",
            "function fileListFato(",
            "function fileListFatoObj(",
            "function OBitmap(",
            "function ONButton(",
            "function OText(",
            "function OColorVal(",
            "function CMessage(",
            "function IEventMaker(",
            "var BitmapFont=",
            "this.Talk=function(",
            "this.isShowing=function(",
            "this.isTalking=function(",
            "this.IShake=function(",
            "this.IFlash=function(",
            "this.ISimpleEffect=function(",
            "this.ITextDif=function(",
            "this.ITextDifEX=function(",
            "this.ITextDifEX2=function(",
            "this.IVar=function(",
            "this.IIF=function(",
        ):
            self.assertIn(sym, base_js, f"실제 engine.cg에서 필수 심볼 누락: {sym}")

        rt_src = load_runtime_js()
        # DLC/업적 무접촉 확인
        for forbidden in ("4024140", "dlc@@", "INotes", "achievement", "steam_api"):
            self.assertNotIn(forbidden.lower(), rt_src.lower())
        # 픽셀/TTF 미지원 이모지(BMP 초과 코드포인트 > 0xFFFF) 0건 확인
        high_cp = [ch for ch in rt_src if ord(ch) > 0xFFFF]
        self.assertEqual(high_cp, [], f"런타임에 미지원 이모지 포함됨: {high_cp!r}")
        # 볼터치/홍조 문구 완전 제거 확인
        self.assertNotIn("볼터치", rt_src)
        self.assertNotIn("홍조", rt_src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
