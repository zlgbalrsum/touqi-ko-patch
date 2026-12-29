"""제품 이름이 `config/brand.json` 한 곳에서 나오는지 보는 시험. `python -B mods/tests/test_name.py`"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
import sync_name  # noqa: E402


def test_every_place_has_the_name() -> None:
    assert sync_name.problems() == []


def test_particles_follow_the_name() -> None:
    go = sync_name.rename
    assert go("두칠을 두칠은 두칠로 두칠다운 두칠에", "두칠", "초하루") == "초하루를 초하루는 초하루로 초하루다운 초하루에"
    assert go("「두칠」을 한국어로", "두칠", "초하루") == "「초하루」를 한국어로"
    assert go("두칠로 · 두칠의", "두칠", "삼칠밤") == "삼칠밤으로 · 삼칠밤의"
    assert go(go("두칠 · 두칠을", "두칠", "두칠새"), "두칠", "두칠새") == "두칠새 · 두칠새를", "두 번 돌려도 같아야 해요"


def test_gone_name_around_the_current_name_is_caught() -> None:
    """지금 이름을 품은 버린 이름(두칠괴담)과, 공용 이름 검사가 찾은 것까지 막아요."""
    with tempfile.TemporaryDirectory(prefix="touqi-gone-", ignore_cleanup_errors=True) as tmp:
        box = Path(tmp)
        for n in (sync_name.BRAND, sync_name.ALLOW, *sync_name.SHOWN):
            (box / n).parent.mkdir(parents=True, exist_ok=True)
            (box / n).write_bytes((ROOT / n).read_bytes())
        subprocess.run(["git", "init", "-q", str(box)], check=True)
        assert sync_name.problems(box) == []
        late = box / "docs/late.yml"
        late.write_bytes("두칠 한국어 패치\n두칠괴담 한국어 패치\n".encode("utf-8"))
        assert any("late.yml:2" in x for x in sync_name.problems(box))
        assert not any("late.yml:1:" in x for x in sync_name.problems(box))
        assert sync_name.rename("두칠괴담 · 두칠을", "두칠", "초하루", ("두칠괴담",)) == "두칠괴담 · 초하루를"
        late.unlink()
        # 공용 검사가 있으면 그쪽이 찾은 것도 어긋난 자리로 쳐요
        tool = box / "hub/tools/names/old-names.mjs"
        tool.parent.mkdir(parents=True)
        tool.write_text("console.log('late.md:1 · 남은 이름'); process.exitCode = 1;", encoding="utf-8")
        # Restoring the entire Windows environment can lose empty Git config values.
        with mock.patch.object(sync_name, "os", SimpleNamespace(environ={"WORK_HUB": str(box / "hub")})):
            assert sync_name.problems(box) == ["late.md:1 · 남은 이름"]


def test_redraw_preserves_existing_folder_and_incomplete_outputs() -> None:
    with tempfile.TemporaryDirectory(prefix="tq-") as tmp:
        home = Path(tmp)
        existing = home / ".cache" / "touqi-shot" / "keep.txt"
        existing.parent.mkdir(parents=True)
        existing.write_bytes(b"keep")
        output = home / sync_name.ART / "summary.png"
        output.parent.mkdir(parents=True)
        output.write_bytes(b"old")

        def incomplete(args, **kwargs):
            assert "--headless=new" in args and "--mute-audio" in args
            target = Path(next(x for x in args if x.startswith("--screenshot=")).split("=", 1)[1])
            assert not target.is_relative_to(existing.parent)
            target.write_bytes(b"\x89PNG\r\n\x1a\n")

        import build_phone_guide

        with (mock.patch.object(Path, "home", return_value=home),
              mock.patch.object(sync_name, "_browser", return_value="browser"),
              mock.patch.object(sync_name.subprocess, "run", side_effect=incomplete),
              mock.patch.object(sync_name.time, "sleep"),
              mock.patch.object(build_phone_guide, "picture", return_value=b'<svg viewBox="0 0 30 20"/>')):
            try:
                sync_name._redraw(home, ["summary"])
            except RuntimeError as exc:
                assert "summary" in str(exc)
            else:
                raise AssertionError("Incomplete screenshot replaced the previous image")
        assert existing.read_bytes() == b"keep"
        assert output.read_bytes() == b"old"


def test_one_change_reaches_everything() -> None:
    """원본의 이름 하나를 바꾸면 전부 따라오고, 되돌리면 처음과 같아요. 사본에서만 해요."""
    with tempfile.TemporaryDirectory(prefix="touqi-name-", ignore_cleanup_errors=True) as tmp:
        box = Path(tmp)
        names = subprocess.run(["git", "-c", "core.quotepath=off", "-C", str(ROOT), "ls-files", "-co", "--exclude-standard", "-z"], capture_output=True, check=True).stdout.decode("utf-8").split("\0")
        first = {n: (ROOT / n).read_bytes() for n in names if n and not n.startswith(("translations/", "mods/assets/raw/", "mods/assets/fonts/")) and (ROOT / n).is_file()}
        for n, raw in first.items():
            (box / n).parent.mkdir(parents=True, exist_ok=True)
            (box / n).write_bytes(raw)
        subprocess.run(["git", "init", "-q", str(box)], check=True)
        brand = json.loads(first[sync_name.BRAND])

        def switch(new: str, gone: list[str]) -> None:
            now = json.loads((box / sync_name.BRAND).read_bytes()) | {"nameKo": new, "short": new, "gone": gone}
            (box / sync_name.BRAND).write_bytes((json.dumps(now, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
            assert sync_name.problems(box), "안 맞춘 채로 통과하면 안 돼요"
            r = subprocess.run([sys.executable, "-B", "-X", "utf8", str(box / "tools" / "sync_name.py")], capture_output=True, text=True, encoding="utf-8")
            assert r.returncode == 0, r.stdout + r.stderr

        switch("초하루", [brand["nameKo"]])
        assert "초하루를 폰으로" in (box / "mods/assets/phone/guide.html").read_text(encoding="utf-8")
        for n in ("docs/head.svg", "docs/play-on-phone/summary.png"):
            assert (box / n).read_bytes() != first[n], f"{n} 이 안 따라왔어요"
        late = box / "docs/late.md"
        late.write_bytes(f"{brand['nameKo']} 한국어 패치\n".encode("utf-8"))
        assert any("late.md:1" in x for x in sync_name.problems(box)), "나중에 들어온 버린 이름을 못 잡았어요"
        late.unlink()
        switch(brand["nameKo"], brand["gone"])
        moved = [n for n, raw in first.items() if (box / n).read_bytes().replace(b"\r\n", b"\n") != raw.replace(b"\r\n", b"\n") and not n.endswith(".png")]
        assert not moved, f"되돌린 뒤 처음과 달라요: {moved}"


def main() -> int:
    bad = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn()
                print(f"[PASS] {name}")
            except Exception as exc:
                bad += 1
                print(f"[FAIL] {name}: {type(exc).__name__} {exc}")
    return bool(bad)


if __name__ == "__main__":
    raise SystemExit(main())
