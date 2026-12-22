"""《두칠(頭七)》 귀염 모드팩 100% 오리지널 오르골·마림바·방울 효과음 합성기 (`build_audio.py`).

Python `math` + `wave`로 100% 저작권 없는 오리지널 효과음 6종을 44.1kHz stereo PCM으로 합성하고,
`ffmpeg`(libmp3lame, 44.1kHz stereo 128kbps)로 원작 호환 `.mp3`로 인코딩합니다
(ffmpeg가 없을 때만 `.wav` 폴백).

생성 효과음 6종 (`cute/cache/audio/`):
1. `ui_click.mp3`       (~92ms)  포근한 마림바/물방울 "톡~" 클릭음
2. `ui_hover.mp3`       (~55ms)  가볍고 부드러운 작은 오르골 "팅" 호버음
3. `chat_ping.mp3`      (~220ms) 상큼한 2음 실로폰/방울 "딩동~" 알림음
4. `mascot_boop.mp3`    (~240ms) 마스코트 클릭 시 올라가는 3음 오르골 "띠리링~"
5. `horror_soft_chime.mp3` (~320ms) 공포 SE 순화용 아주 잔잔하고 포근한 낮은 하프/오르골 화음
6. `silence.mp3`        (~100ms) 공포음 무음 모드용 무음 MP3

동시에 `cute/cache/audio/audio_map.json`(공포 SE 20종 + 공포 BGS 3종 + UI SE 6종 + 강충격 SE 36종)을 생성합니다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import io
import math
import os
import shutil
import struct
import subprocess
import wave
from pathlib import Path
from typing import Any

try:
    from .audio_map import AUDIO_KEYS, DEFAULT_AUDIO_DIR, DEFAULT_AUDIO_MAP_PATH, write_audio_map_json
except ImportError:
    from audio_map import AUDIO_KEYS, DEFAULT_AUDIO_DIR, DEFAULT_AUDIO_MAP_PATH, write_audio_map_json

MODS_ROOT = Path(__file__).resolve().parent.parent
PREBUILT_AUDIO_DIR = MODS_ROOT / "assets" / "audio"

SAMPLE_RATE = 44100
CHANNELS = 2
BITRATE = "128k"


def find_ffmpeg() -> str | None:
    """시스템 PATH 및 WinGet 기본 경로에서 ffmpeg 실행 파일을 찾습니다."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    candidates: list[Path] = []
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        candidates.append(Path(local_app) / "Microsoft" / "WinGet" / "Links" / "ffmpeg.exe")
    candidates.extend(
        [
            Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Links" / "ffmpeg.exe",
            Path(r"C:\ffmpeg\bin\ffmpeg.exe"),
            Path(r"C:\Program Files\ffmpeg\bin\ffmpeg.exe"),
        ]
    )
    for c in candidates:
        if c.is_file():
            return str(c)
    try:
        import imageio_ffmpeg  # type: ignore

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).is_file():
            return exe
    except Exception:
        pass
    return None


def _smooth_env(t: float, dur: float, attack: float, decay_tau: float) -> float:
    """클릭 잡음 없는 부드러운 어택(raised cosine) + 지수 감쇠 + 끝부분 페이드아웃."""
    if t < 0.0 or t >= dur:
        return 0.0
    if attack > 0.0 and t < attack:
        att = 0.5 * (1.0 - math.cos(math.pi * t / attack))
    else:
        att = 1.0
    rel_window = min(0.014, dur * 0.25)
    rem = dur - t
    if rem < rel_window:
        tail = 0.5 * (1.0 - math.cos(math.pi * rem / rel_window))
    else:
        tail = 1.0
    dec = math.exp(-max(0.0, t - attack * 0.5) / max(1e-5, decay_tau))
    return att * dec * tail


def _make_stereo_pcm(dur_sec: float, sample_fn) -> bytes:
    """(left, right) float [-1, 1] 샘플 함수를 44.1kHz 16-bit stereo WAV 바이트로 직렬화합니다."""
    n = max(1, int(round(dur_sec * SAMPLE_RATE)))
    buf = bytearray(n * 4)
    for i in range(n):
        t = i / SAMPLE_RATE
        lv, rv = sample_fn(t, dur_sec)
        li = max(-32767, min(32767, int(round(lv * 32767.0))))
        ri = max(-32767, min(32767, int(round(rv * 32767.0))))
        struct.pack_into("<hh", buf, i * 4, li, ri)

    bio = io.BytesIO()
    with wave.open(bio, "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(bytes(buf))
    return bio.getvalue()


def _synth_ui_click() -> bytes:
    """~92ms: 포근하고 동글동글한 마림바/물방울 '톡~' 클릭음."""
    dur = 0.092

    def sample(t: float, d: float) -> tuple[float, float]:
        env = _smooth_env(t, d, attack=0.0025, decay_tau=0.022)
        # 부드러운 물방울 피치 글라이드 (540Hz -> 720Hz)
        f0 = 720.0
        phase = 2.0 * math.pi * (f0 * t - 180.0 * 0.011 * (1.0 - math.exp(-t / 0.011)))
        # 마림바 배음(4차 목재 바 배음은 10ms 만에 빠르게 사라져 둥근 느낌)
        wood_env = math.exp(-t / 0.010)
        body = math.sin(phase) + 0.16 * math.sin(2.0 * phase) * math.exp(-t / 0.018)
        wood = 0.14 * math.sin(3.98 * phase) * wood_env
        val = 0.58 * env * (body + wood)
        # 미세한 스테레오 폭
        val_r = 0.58 * env * (math.sin(phase + 0.06) + 0.16 * math.sin(2.0 * phase + 0.10) * math.exp(-t / 0.018) + wood)
        return val, val_r

    return _make_stereo_pcm(dur, sample)


def _synth_ui_hover() -> bytes:
    """~55ms: 아주 가볍고 부드러운 작은 오르골 '팅' 호버음."""
    dur = 0.055

    def sample(t: float, d: float) -> tuple[float, float]:
        env = _smooth_env(t, d, attack=0.003, decay_tau=0.014)
        f1 = 1046.50  # C6
        w1 = 2.0 * math.pi * f1 * t
        s_l = math.sin(w1) + 0.18 * math.sin(2.0 * w1) * math.exp(-t / 0.012)
        s_r = math.sin(w1 + 0.05) + 0.18 * math.sin(2.0 * w1 + 0.09) * math.exp(-t / 0.012)
        gain = 0.30 * env
        return gain * s_l, gain * s_r

    return _make_stereo_pcm(dur, sample)


def _musicbox_note(t: float, start: float, dur: float, freq: float, tau: float, detune: float = 0.0) -> float:
    lt = t - start
    if lt < 0.0 or lt >= dur:
        return 0.0
    env = _smooth_env(lt, dur, attack=0.0025, decay_tau=tau)
    w = 2.0 * math.pi * (freq + detune) * lt
    # 오르골/실로폰 특유의 맑고 영롱한 배음 구성
    tone = (
        1.00 * math.sin(w)
        + 0.24 * math.sin(2.0 * w) * math.exp(-lt / (tau * 0.55))
        + 0.09 * math.sin(3.0 * w) * math.exp(-lt / (tau * 0.32))
        + 0.04 * math.sin(4.0 * w) * math.exp(-lt / (tau * 0.18))
    )
    return env * tone


def _synth_chat_ping() -> bytes:
    """~220ms: 상큼한 2음 실로폰/방울 '딩동~' 알림음 (G5 -> C6)."""
    dur = 0.220

    def sample(t: float, d: float) -> tuple[float, float]:
        n1_l = _musicbox_note(t, 0.000, 0.140, 783.99, tau=0.048, detune=-0.4)   # G5
        n1_r = _musicbox_note(t, 0.000, 0.140, 783.99, tau=0.048, detune=+0.4)
        n2_l = _musicbox_note(t, 0.072, 0.148, 1046.50, tau=0.062, detune=-0.5)  # C6
        n2_r = _musicbox_note(t, 0.072, 0.148, 1046.50, tau=0.062, detune=+0.5)
        return 0.42 * (0.85 * n1_l + 1.0 * n2_l), 0.42 * (0.85 * n1_r + 1.0 * n2_r)

    return _make_stereo_pcm(dur, sample)


def _synth_mascot_boop() -> bytes:
    """~240ms: 마스코트 클릭 시 귀엽게 올라가는 3음 오르골 '띠리링~' (C6 -> E6 -> G6)."""
    dur = 0.240
    notes = (
        (0.000, 0.120, 1046.50, 0.042, 0.78),  # C6
        (0.055, 0.130, 1318.51, 0.046, 0.88),  # E6
        (0.110, 0.130, 1567.98, 0.058, 1.00),  # G6
    )

    def sample(t: float, d: float) -> tuple[float, float]:
        sl = 0.0
        sr = 0.0
        for st, nd, fr, tau, amp in notes:
            sl += amp * _musicbox_note(t, st, nd, fr, tau=tau, detune=-0.6)
            sr += amp * _musicbox_note(t, st, nd, fr, tau=tau, detune=+0.6)
        return 0.34 * sl, 0.34 * sr

    return _make_stereo_pcm(dur, sample)


def _synth_horror_soft_chime() -> bytes:
    """~320ms: 공포 점프스케어/비명/심박 SE를 순화 대체하는 잔잔하고 포근한 낮은 하프/오르골 화음."""
    dur = 0.320
    # 아주 포근한 Cmaj7/F 느낌 저역 하프 아르페지오 (느린 14ms 어택으로 깜짝 놀람 0!)
    chord = (
        (0.000, 0.320, 261.63, 0.130, 0.36),  # C4
        (0.022, 0.298, 392.00, 0.120, 0.30),  # G4
        (0.044, 0.276, 493.88, 0.115, 0.24),  # B4
        (0.068, 0.252, 659.25, 0.110, 0.18),  # E5
    )

    def sample(t: float, d: float) -> tuple[float, float]:
        sl = 0.0
        sr = 0.0
        for idx, (st, nd, fr, tau, amp) in enumerate(chord):
            lt = t - st
            if lt < 0.0 or lt >= nd:
                continue
            env = _smooth_env(lt, nd, attack=0.016, decay_tau=tau)
            w_l = 2.0 * math.pi * (fr - 0.3) * lt
            w_r = 2.0 * math.pi * (fr + 0.3) * lt
            # 따뜻한 하프 톤 (고역 배음 억제)
            tl = math.sin(w_l) + 0.14 * math.sin(2.0 * w_l) * math.exp(-lt / 0.060)
            tr = math.sin(w_r) + 0.14 * math.sin(2.0 * w_r) * math.exp(-lt / 0.060)
            pan = 0.42 + 0.06 * idx  # 은은한 좌->우 아르페지오 패닝
            sl += amp * env * tl * (1.0 - pan * 0.25)
            sr += amp * env * tr * (0.75 + pan * 0.25)
        return 0.48 * sl, 0.48 * sr

    return _make_stereo_pcm(dur, sample)


def _synth_silence() -> bytes:
    """~100ms: 공포음 무음 모드용 무음 PCM."""
    return _make_stereo_pcm(0.100, lambda t, d: (0.0, 0.0))


SYNTH_BUILDERS = {
    "ui_click": _synth_ui_click,
    "ui_hover": _synth_ui_hover,
    "chat_ping": _synth_chat_ping,
    "mascot_boop": _synth_mascot_boop,
    "horror_soft_chime": _synth_horror_soft_chime,
    "silence": _synth_silence,
}


def _encode_wav_to_mp3(wav_bytes: bytes, out_mp3: Path, ffmpeg_exe: str) -> None:
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_exe,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "wav",
        "-i",
        "pipe:0",
        "-codec:a",
        "libmp3lame",
        "-ar",
        str(SAMPLE_RATE),
        "-ac",
        str(CHANNELS),
        "-b:a",
        BITRATE,
        "-write_xing",
        "1",
        str(out_mp3),
    ]
    proc = subprocess.run(cmd, input=wav_bytes, capture_output=True, check=False)
    if proc.returncode != 0 or not out_mp3.is_file() or out_mp3.stat().st_size == 0:
        err = proc.stderr.decode("utf-8", errors="ignore").strip()
        raise RuntimeError(f"ffmpeg MP3 인코딩 실패 ({out_mp3.name}): {err}")


def build_all_audio(
    out_dir: Path = DEFAULT_AUDIO_DIR,
    force: bool = False,
    prebuilt_dir: Path | None = PREBUILT_AUDIO_DIR,
) -> dict[str, Any]:
    """6종 오리지널 귀염 효과음 + `audio_map.json`을 생성합니다.

    `ffmpeg`가 없는 환경에서도 `assets/audio/*.mp3`에 포함된 오리지널 합성 MP3를
    즉시 재사용해 100% 원작 호환 `.mp3`로 준비합니다.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = find_ffmpeg()
    has_prebuilt_mp3 = bool(
        prebuilt_dir is not None
        and prebuilt_dir.is_dir()
        and all(
            (prebuilt_dir / f"{k}.mp3").is_file() and (prebuilt_dir / f"{k}.mp3").stat().st_size > 0
            for k in AUDIO_KEYS
        )
    )
    ext = ".mp3" if (ffmpeg_exe or has_prebuilt_mp3) else ".wav"

    generated: dict[str, Path] = {}
    sizes: dict[str, int] = {}
    source_tag = "existing"

    for key in AUDIO_KEYS:
        out_path = out_dir / f"{key}{ext}"
        prebuilt_mp3 = (prebuilt_dir / f"{key}.mp3") if prebuilt_dir is not None else None
        if force or not out_path.is_file() or out_path.stat().st_size == 0:
            if (not ffmpeg_exe or not force) and has_prebuilt_mp3 and prebuilt_mp3 is not None:
                if out_path.resolve() != prebuilt_mp3.resolve():
                    shutil.copy2(prebuilt_mp3, out_path)
                source_tag = "prebuilt_mp3"
            elif ffmpeg_exe:
                wav_bytes = SYNTH_BUILDERS[key]()
                _encode_wav_to_mp3(wav_bytes, out_path, ffmpeg_exe)
                source_tag = "ffmpeg"
            else:
                wav_bytes = SYNTH_BUILDERS[key]()
                out_path.write_bytes(wav_bytes)
                source_tag = "wav_fallback"
        generated[key] = out_path
        sizes[key] = out_path.stat().st_size

    map_path = out_dir / "audio_map.json"
    audio_map_payload = write_audio_map_json(out_path=map_path, audio_ext=ext)

    return {
        "format": ext.lstrip("."),
        "ffmpeg": ffmpeg_exe,
        "source": source_tag,
        "files": generated,
        "sizes": sizes,
        "audio_map_path": map_path,
        "counts": audio_map_payload["counts"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="귀염 모드팩 오리지널 효과음 6종 + audio_map.json 생성")
    parser.add_argument("--force", action="store_true", help="기존 오디오를 덮어쓰고 재생성")
    args = parser.parse_args()

    res = build_all_audio(force=args.force)
    src_note = res["ffmpeg"] or ("assets/audio MP3 재사용" if res["format"] == "mp3" else "없음/WAV 폴백")
    print(f"[audio] 포맷: {res['format'].upper()} (소스={src_note})")
    for k, p in res["files"].items():
        print(f"  - {p.name}: {res['sizes'][k]:,} bytes")
    print(f"[audio_map] {res['audio_map_path']} (분류: {res['counts']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
