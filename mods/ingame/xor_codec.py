"""《두칠(頭七)》 `engine.cg` / `config.bin` 32바이트 핑퐁 XOR 코덱.

Touqi.exe 스크립트 암호화 방식:
  - 32바이트 키 `K[0..31]`를 정방향(`0..31`) + 역방향(`31..0`)으로 이어 붙인
    64바이트 핑퐁 주기로 입력 바이트를 XOR합니다.
  - 암호화와 복호화는 완전히 동일한 대칭(자기 역함수) 연산입니다.
  - 보안을 위해 원시 키 문자열을 소스 코드에 하드코딩하지 않고, 로컬 `engine.cg`
    또는 `Asset/config.bin`의 알려진 앞부분 평문 앵커에서 런타임에 유도한 뒤
    역방향 32바이트 블록까지 교차 검증합니다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

PINGPONG_KEY_LEN = 32
PINGPONG_CYCLE_LEN = 64

# engine.cg 선두 64바이트의 고정된 공개 엔진 부트스트랩 평문 앵커
# (원본 및 한패 모두 0x1648d 이후만 치환하므로 0..63 바이트는 항상 불변)
ENGINE_ANCHOR_0_32 = b"function SelfStorage(){this.setI"
ENGINE_ANCHOR_32_64 = b"tem=function(t,e,i){SAL_setStora"

# Asset/config.bin 선두 32바이트 후보 앵커 (LF / CRLF)
CONFIG_ANCHOR_LF_0_32 = b'{\n  "gameName": "Touqi",\n  "debu'
CONFIG_ANCHOR_CRLF_0_32 = b'{\r\n  "gameName": "Touqi",\r\n  "de'

assert len(ENGINE_ANCHOR_0_32) == PINGPONG_KEY_LEN
assert len(ENGINE_ANCHOR_32_64) == PINGPONG_KEY_LEN
assert len(CONFIG_ANCHOR_LF_0_32) == PINGPONG_KEY_LEN
assert len(CONFIG_ANCHOR_CRLF_0_32) == PINGPONG_KEY_LEN


def pingpong_xor(data: bytes | bytearray | memoryview, key: bytes) -> bytes:
    """32바이트 키로 64바이트 핑퐁 주기(0..31 -> 31..0) XOR을 고속 수행합니다."""
    if not isinstance(key, (bytes, bytearray)) or len(key) != PINGPONG_KEY_LEN:
        raise ValueError(f"핑퐁 XOR 키는 정확히 {PINGPONG_KEY_LEN}바이트여야 합니다.")

    mv = memoryview(data)
    total = len(mv)
    if total == 0:
        return b""

    cycle = bytes(key) + bytes(key)[::-1]  # 64 bytes
    # 64KB (64의 배수) 청크 단위 정수 XOR로 800KB engine.cg를 수 ms 내 처리
    chunk_len = 65536
    block_key = cycle * (chunk_len // PINGPONG_CYCLE_LEN)
    block_key_int = int.from_bytes(block_key, "little")

    out = bytearray(total)
    pos = 0
    while pos + chunk_len <= total:
        chunk_int = int.from_bytes(mv[pos : pos + chunk_len], "little")
        out[pos : pos + chunk_len] = (chunk_int ^ block_key_int).to_bytes(chunk_len, "little")
        pos += chunk_len

    rem = total - pos
    if rem:
        reps = (rem + PINGPONG_CYCLE_LEN - 1) // PINGPONG_CYCLE_LEN
        rem_key = (cycle * reps)[:rem]
        rem_int = int.from_bytes(mv[pos:], "little")
        out[pos:] = (rem_int ^ int.from_bytes(rem_key, "little")).to_bytes(rem, "little")

    return bytes(out)


def derive_key_from_engine(cipher: bytes | bytearray | memoryview) -> bytes:
    """암호화된 `engine.cg` 바이트의 0..63 핑퐁 앵커에서 32바이트 키를 유도·검증합니다."""
    if len(cipher) < PINGPONG_CYCLE_LEN:
        raise ValueError(f"engine.cg 크기가 너무 작습니다: {len(cipher)} B (최소 {PINGPONG_CYCLE_LEN} B)")

    key = bytes(cipher[i] ^ ENGINE_ANCHOR_0_32[i] for i in range(PINGPONG_KEY_LEN))
    # 역방향 32..63 블록이 정확히 ENGINE_ANCHOR_32_64로 복호화되는지 교차 검증
    check_rev = bytes(cipher[PINGPONG_KEY_LEN + i] ^ key[PINGPONG_KEY_LEN - 1 - i] for i in range(PINGPONG_KEY_LEN))
    if check_rev != ENGINE_ANCHOR_32_64:
        raise ValueError(
            "engine.cg 핑퐁 XOR 역방향 검증에 실패했습니다(손상되었거나 지원하지 않는 형식의 engine.cg)."
        )
    return key


def derive_key_from_config(cipher: bytes | bytearray | memoryview) -> bytes:
    """암호화된 `Asset/config.bin`에서 32바이트 키를 유도하고 JSON 파싱으로 검증합니다."""
    if len(cipher) < PINGPONG_CYCLE_LEN:
        raise ValueError(f"config.bin 크기가 너무 작습니다: {len(cipher)} B")

    last_err: Exception | None = None
    for anchor in (CONFIG_ANCHOR_LF_0_32, CONFIG_ANCHOR_CRLF_0_32):
        cand = bytes(cipher[i] ^ anchor[i] for i in range(PINGPONG_KEY_LEN))
        try:
            plain = pingpong_xor(cipher, cand).decode("utf-8", errors="strict")
            obj = json.loads(plain)
            if isinstance(obj, dict) and obj.get("gameName") == "Touqi":
                return cand
        except Exception as exc:
            last_err = exc
    raise ValueError(f"config.bin에서 유효한 핑퐁 XOR 키를 유도하지 못했습니다: {last_err}")


def derive_key_from_paths(
    engine_path: str | Path | None = None,
    config_path: str | Path | None = None,
) -> bytes:
    """로컬 `engine.cg` 및/또는 `Asset/config.bin` 경로에서 키를 유도하고 교차 검증합니다."""
    key_from_engine: bytes | None = None
    key_from_config: bytes | None = None

    if engine_path is not None:
        ep = Path(engine_path)
        if ep.is_file():
            key_from_engine = derive_key_from_engine(ep.read_bytes())

    if config_path is not None:
        cp = Path(config_path)
        if cp.is_file():
            key_from_config = derive_key_from_config(cp.read_bytes())

    if key_from_engine is not None and key_from_config is not None:
        if key_from_engine != key_from_config:
            raise ValueError("engine.cg와 config.bin에서 유도한 핑퐁 XOR 키가 서로 일치하지 않습니다.")
        return key_from_engine
    if key_from_engine is not None:
        return key_from_engine
    if key_from_config is not None:
        return key_from_config

    raise FileNotFoundError("키를 유도할 수 있는 engine.cg 또는 config.bin 파일이 없습니다.")


def decrypt_engine_cg(cipher: bytes | bytearray | memoryview, key: bytes | None = None) -> tuple[str, bytes]:
    """암호화된 `engine.cg` 바이트를 UTF-8 JS 문자열로 복호화하고 `(js_text, key)`를 반환합니다."""
    resolved_key = derive_key_from_engine(cipher) if key is None else key
    plain_bytes = pingpong_xor(cipher, resolved_key)
    try:
        js_text = plain_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise ValueError(f"engine.cg 복호화 결과가 유효한 UTF-8이 아닙니다: {exc}") from exc

    if not js_text.startswith("function SelfStorage(){"):
        raise ValueError("engine.cg 복호화 선두 시그니처가 일치하지 않습니다.")
    return js_text, resolved_key


def encrypt_engine_cg(js_text: str | bytes, key: bytes) -> bytes:
    """UTF-8 JS 문자열(또는 바이트)을 32바이트 핑퐁 XOR로 재암호화합니다."""
    raw = js_text.encode("utf-8") if isinstance(js_text, str) else bytes(js_text)
    if not raw.startswith(ENGINE_ANCHOR_0_32):
        raise ValueError("재암호화할 engine.cg JS 선두 시그니처가 손상되었습니다.")
    return pingpong_xor(raw, key)


def decrypt_config_bin(cipher: bytes | bytearray | memoryview, key: bytes | None = None) -> dict[str, Any]:
    """암호화된 `Asset/config.bin`을 복호화해 JSON dict로 반환합니다."""
    resolved_key = derive_key_from_config(cipher) if key is None else key
    plain = pingpong_xor(cipher, resolved_key).decode("utf-8", errors="strict")
    obj = json.loads(plain)
    if not isinstance(obj, dict):
        raise ValueError("config.bin 최상위 JSON이 객체가 아닙니다.")
    return obj


class NodeUnavailableError(RuntimeError):
    """`node` 실행 파일이 없거나 실행할 수 없어 JS 구문 검사를 할 수 없을 때 발생합니다.

    구문 오류(`SyntaxError`)와 구별해, 호출자가 「검사 생략」으로 안전하게 이어 갈 수 있게 합니다.
    """


def verify_engine_js_syntax(js_text: str | bytes, node_exe: str = "node") -> None:
    """`node --check`로 JS 구문 오류 0건을 검증합니다.

    Node.js가 설치되지 않은 PC에서는 `NodeUnavailableError`를, 구문 오류가 있으면 `SyntaxError`를 발생시킵니다.
    """
    raw = js_text.encode("utf-8") if isinstance(js_text, str) else bytes(js_text)
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", suffix=".js", prefix="touqi_engine_chk_", delete=False) as tf:
            tf.write(raw)
            tmp_path = tf.name
        try:
            proc = subprocess.run(
                [node_exe, "--check", tmp_path],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            # FileNotFoundError(미설치) · PermissionError(실행 차단) · 시간 초과 모두 「검사 불가」예요
            raise NodeUnavailableError(f"node 를 실행할 수 없어 JS 구문 검사를 하지 못했습니다({node_exe}): {exc}") from exc
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()
            raise SyntaxError(f"node --check 구문 검사 실패 (rc={proc.returncode}): {err}")
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
