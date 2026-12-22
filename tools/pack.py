"""청광(橙光) 팩(filemap.bin / Map.bin / data00~05.bin) 파서 및 리빌더.

사용자 개인 경로를 코드에 하드코딩하지 않으며, 모든 경로는 인자 또는
스크립트 상대 경로(Path(__file__).resolve().parent.parent)로 결정합니다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import os
import shutil
import struct
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

SHARERES_PREFIX = "https://dlcdn1.cgyouxi.com/shareres/"
MAP_BIN_SUFFIX = "/Map.bin"
GAME_BIN_PATH = "Data/Game.bin"
U32_MAX = 0xFFFFFFFF


def default_work_dir() -> Path:
    """스크립트 기준 프로젝트 작업 폴더(touqi/)를 반환합니다."""
    return Path(__file__).resolve().parent.parent


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            buf = f.read(chunk_size)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


@dataclass
class FileMapEntry:
    url: str
    ext: str
    pack_idx: int
    offset: int
    size: int
    flag: int


@dataclass
class MapEntry:
    path: str
    size: int
    hash_str: str


def _read_u32(buf: bytes, pos: int) -> tuple[int, int]:
    if pos + 4 > len(buf):
        raise ValueError(f"u32 범위 초과: 0x{pos:x}")
    return struct.unpack_from("<I", buf, pos)[0], pos + 4


def parse_filemap(data: bytes) -> list[FileMapEntry]:
    pos = 0
    total = len(data)
    entries: list[FileMapEntry] = []
    while pos < total:
        nlen, pos = _read_u32(data, pos)
        url = data[pos : pos + nlen].decode("utf-8", errors="strict")
        pos += nlen
        elen, pos = _read_u32(data, pos)
        ext = data[pos : pos + elen].decode("utf-8", errors="strict")
        pos += elen
        if pos + 11 > total:
            raise ValueError(f"filemap 엔트리 잘림: 0x{pos:x}")
        pack_idx, offset, size, flag = struct.unpack_from("<HIIB", data, pos)
        pos += 11
        entries.append(FileMapEntry(url=url, ext=ext, pack_idx=pack_idx, offset=offset, size=size, flag=flag))
    if pos != total:
        raise ValueError(f"filemap 잔여 바이트: {total - pos}")
    return entries


def serialize_filemap(entries: list[FileMapEntry]) -> bytes:
    parts: list[bytes] = []
    for e in entries:
        ub = e.url.encode("utf-8")
        eb = e.ext.encode("utf-8")
        parts.append(struct.pack("<I", len(ub)))
        parts.append(ub)
        parts.append(struct.pack("<I", len(eb)))
        parts.append(eb)
        parts.append(struct.pack("<HIIB", e.pack_idx, e.offset, e.size, e.flag))
    return b"".join(parts)


def parse_map_bin(data: bytes) -> list[MapEntry]:
    count, pos = _read_u32(data, 0)
    entries: list[MapEntry] = []
    for _ in range(count):
        plen, pos = _read_u32(data, pos)
        path = data[pos : pos + plen].decode("utf-8", errors="strict")
        pos += plen
        size, pos = _read_u32(data, pos)
        hlen, pos = _read_u32(data, pos)
        hash_str = data[pos : pos + hlen].decode("utf-8", errors="strict")
        pos += hlen
        entries.append(MapEntry(path=path, size=size, hash_str=hash_str))
    if pos != len(data):
        raise ValueError(f"Map.bin 잔여 바이트: {len(data) - pos}")
    return entries


def serialize_map_bin(entries: list[MapEntry]) -> bytes:
    parts = [struct.pack("<I", len(entries))]
    for e in entries:
        pb = e.path.encode("utf-8")
        hb = e.hash_str.encode("utf-8")
        parts.append(struct.pack("<I", len(pb)))
        parts.append(pb)
        parts.append(struct.pack("<II", e.size, len(hb)))
        parts.append(hb)
    return b"".join(parts)


def shareres_url(hash_str: str) -> str:
    return f"{SHARERES_PREFIX}{hash_str[:2]}/{hash_str}"


def pack_filename(pack_idx: int) -> str:
    return f"data{pack_idx:02d}.bin"


def resolve_data_file(filename: str, primary_dir: Path, fallback_dir: Path | None = None) -> Path:
    cand = primary_dir / filename
    if cand.is_file():
        return cand
    if fallback_dir is not None:
        fb = fallback_dir / filename
        if fb.is_file():
            return fb
    raise FileNotFoundError(f"팩 파일을 찾을 수 없습니다: {filename}")


def read_entry_bytes(entry: FileMapEntry, primary_dir: Path, fallback_dir: Path | None = None) -> bytes:
    path = resolve_data_file(pack_filename(entry.pack_idx), primary_dir, fallback_dir)
    with path.open("rb") as f:
        f.seek(entry.offset)
        data = f.read(entry.size)
    if len(data) != entry.size:
        raise IOError(f"읽기 길이 불일치: {path.name} +{entry.offset} ({len(data)}/{entry.size})")
    return data


def find_map_bin_index(entries: list[FileMapEntry]) -> int:
    for i, e in enumerate(entries):
        if e.url.endswith(MAP_BIN_SUFFIX):
            return i
    raise KeyError("filemap.bin에서 최상위 Map.bin을 찾을 수 없습니다.")


def load_index_and_map(
    primary_dir: Path, fallback_dir: Path | None = None
) -> tuple[list[FileMapEntry], int, list[MapEntry]]:
    fm_path = resolve_data_file("filemap.bin", primary_dir, fallback_dir)
    fm_entries = parse_filemap(fm_path.read_bytes())
    map_idx = find_map_bin_index(fm_entries)
    map_bytes = read_entry_bytes(fm_entries[map_idx], primary_dir, fallback_dir)
    map_entries = parse_map_bin(map_bytes)
    return fm_entries, map_idx, map_entries


def extract_logical_file(
    logical_path: str, primary_dir: Path, fallback_dir: Path | None = None
) -> tuple[bytes, FileMapEntry, MapEntry]:
    fm_entries, _, map_entries = load_index_and_map(primary_dir, fallback_dir)
    by_url = {e.url: e for e in fm_entries}
    for me in map_entries:
        if me.path == logical_path:
            url = shareres_url(me.hash_str)
            fe = by_url[url]
            return read_entry_bytes(fe, primary_dir, fallback_dir), fe, me
    raise KeyError(f"Map.bin에서 논리 경로를 찾을 수 없습니다: {logical_path}")


def _copy_range(src_f, dst_f, length: int, chunk_size: int = 1024 * 1024) -> None:
    rem = length
    while rem > 0:
        buf = src_f.read(min(rem, chunk_size))
        if not buf:
            raise IOError(f"원본 파일 조기 종료 (남은 바이트={rem})")
        dst_f.write(buf)
        rem -= len(buf)


def rebuild_with_game_bin(
    src_dir: Path,
    out_dir: Path,
    new_game_bin: bytes,
    same_len_only: bool = False,
) -> dict:
    """Data/Game.bin을 교체한 새 팩 파일을 out_dir에 생성합니다.

    - 바이트 길이가 동일하면 data04.bin만 최소 갱신합니다.
    - 길이가 달라지면 data04.bin(뒤 엔트리 시프트), filemap.bin, data05.bin(Map.bin 4바이트 size)을 갱신합니다.
    - src_dir은 절대 수정하지 않습니다.
    """
    if src_dir.resolve() == out_dir.resolve():
        raise ValueError("안전상 src_dir과 out_dir은 달라야 합니다.")

    out_dir.mkdir(parents=True, exist_ok=True)
    fm_raw = (src_dir / "filemap.bin").read_bytes()
    fm_entries = parse_filemap(fm_raw)
    map_fm_idx = find_map_bin_index(fm_entries)
    map_fe = fm_entries[map_fm_idx]
    map_raw = read_entry_bytes(map_fe, src_dir)
    map_entries = parse_map_bin(map_raw)

    target_me_idx = -1
    for i, me in enumerate(map_entries):
        if me.path == GAME_BIN_PATH:
            target_me_idx = i
            break
    if target_me_idx < 0:
        raise KeyError(f"Map.bin에 {GAME_BIN_PATH}가 없습니다.")

    target_url = shareres_url(map_entries[target_me_idx].hash_str)
    target_fm_idx = -1
    for i, fe in enumerate(fm_entries):
        if fe.url == target_url:
            target_fm_idx = i
            break
    if target_fm_idx < 0:
        raise KeyError(f"filemap.bin에 {target_url}이 없습니다.")

    target_fe = fm_entries[target_fm_idx]
    old_size = target_fe.size
    new_size = len(new_game_bin)
    delta = new_size - old_size
    if same_len_only and delta != 0:
        raise ValueError(f"same-len 모드에서 길이가 달라졌습니다: old={old_size}, new={new_size}, delta={delta}")

    target_pack_name = pack_filename(target_fe.pack_idx)
    src_pack = src_dir / target_pack_name
    out_pack = out_dir / target_pack_name
    old_pack_size = src_pack.stat().st_size
    new_pack_size = old_pack_size + delta
    if new_pack_size > U32_MAX:
        raise ValueError(f"팩 크기가 u32 한계를 초과합니다: {new_pack_size}")

    # 대상 팩 기록 (앞 구간 복사 + 새 Game.bin + 뒤 구간 복사)
    with src_pack.open("rb") as sf, out_pack.open("wb") as df:
        _copy_range(sf, df, target_fe.offset)
        df.write(new_game_bin)
        sf.seek(target_fe.offset + old_size)
        _copy_range(sf, df, old_pack_size - (target_fe.offset + old_size))

    written_files = [target_pack_name]
    shifted_entries = 0

    if delta != 0:
        # 1) filemap.bin 갱신 (같은 팩의 뒤 엔트리 offset 시프트)
        for fe in fm_entries:
            if fe.pack_idx == target_fe.pack_idx and fe.offset > target_fe.offset:
                fe.offset += delta
                shifted_entries += 1
        target_fe.size = new_size
        new_fm_raw = serialize_filemap(fm_entries)
        if len(new_fm_raw) != len(fm_raw):
            raise ValueError("filemap.bin 직렬화 길이가 예상과 다릅니다.")
        (out_dir / "filemap.bin").write_bytes(new_fm_raw)
        written_files.append("filemap.bin")

        # 2) Map.bin 내부 size u32(4바이트) 갱신 후 data05.bin에 반영 (Map.bin 전체 길이 불변)
        map_entries[target_me_idx].size = new_size
        new_map_raw = serialize_map_bin(map_entries)
        if len(new_map_raw) != len(map_raw):
            raise ValueError("Map.bin 직렬화 길이가 예상과 다릅니다.")
        if map_fe.pack_idx == target_fe.pack_idx:
            raise ValueError("예상 외: Map.bin과 Data/Game.bin이 같은 팩에 있습니다.")

        map_pack_name = pack_filename(map_fe.pack_idx)
        src_map_pack = src_dir / map_pack_name
        out_map_pack = out_dir / map_pack_name
        shutil.copyfile(src_map_pack, out_map_pack)
        with out_map_pack.open("r+b") as mf:
            mf.seek(map_fe.offset)
            mf.write(new_map_raw)
        written_files.append(map_pack_name)

    return {
        "target_path": GAME_BIN_PATH,
        "target_pack": target_pack_name,
        "target_offset": target_fe.offset,
        "old_size": old_size,
        "new_size": new_size,
        "delta_bytes": delta,
        "old_pack_size": old_pack_size,
        "new_pack_size": new_pack_size,
        "shifted_entries": shifted_entries,
        "written_files": written_files,
        "filemap_updated": delta != 0,
        "map_bin_updated": delta != 0,
    }


def check_pack_contiguity(entries: list[FileMapEntry], pack_idx: int, actual_size: int) -> dict:
    """특정 팩의 엔트리들이 빈틈·겹침 없이 실제 파일 크기와 일치하는지 검사합니다."""
    items = sorted((e for e in entries if e.pack_idx == pack_idx), key=lambda x: x.offset)
    cursor = 0
    for e in items:
        if e.offset != cursor:
            raise ValueError(
                f"{pack_filename(pack_idx)} 불연속: expected=0x{cursor:x}, actual=0x{e.offset:x} ({e.url})"
            )
        cursor += e.size
    if cursor != actual_size:
        raise ValueError(
            f"{pack_filename(pack_idx)} 끝 크기 불일치: sum={cursor}, actual={actual_size}"
        )
    return {"pack": pack_filename(pack_idx), "entries": len(items), "bytes": actual_size}


def _resolve_in_dirs(filename: str, dirs: list[Path | None]) -> Path:
    for d in dirs:
        if d is not None:
            cand = d / filename
            if cand.is_file():
                return cand
    raise FileNotFoundError(f"팩 파일을 찾을 수 없습니다: {filename}")


def _read_entry_in_dirs(entry: FileMapEntry, dirs: list[Path | None]) -> bytes:
    path = _resolve_in_dirs(pack_filename(entry.pack_idx), dirs)
    with path.open("rb") as f:
        f.seek(entry.offset)
        data = f.read(entry.size)
    if len(data) != entry.size:
        raise IOError(f"읽기 길이 불일치: {path.name} +{entry.offset} ({len(data)}/{entry.size})")
    return data


def _extract_shareres_hash(url: str) -> str | None:
    if not url.startswith(SHARERES_PREFIX):
        return None
    tail = url[len(SHARERES_PREFIX) :]
    parts = tail.split("/")
    if len(parts) == 2 and parts[1]:
        return parts[1]
    return None


def _normalize_logical_path(path: str) -> str:
    return path.replace("\\", "/").lstrip("/")


def repack_entries(
    src_dir: Path,
    out_dir: Path,
    logical_overrides: dict[str, bytes] | None = None,
    url_overrides: dict[str, bytes] | None = None,
    fallback_src_dir: Path | None = None,
    verify_after: bool = True,
) -> dict:
    """임의의 논리 경로(Map.bin) 및 직접 URL 오버라이드를 반영해 멀티팩을 재조립합니다.

    - 같은 URL 해시를 공유하는 Map.bin의 모든 논리 경로 size u32를 일괄 갱신합니다.
    - Map.bin이 바뀌면 url_overrides에 자동 등록하고, 앞쪽 엔트리 크기 변화에 따른
      Map.bin 자체의 data05.bin 오프셋 시프트도 filemap.bin에 함께 반영합니다.
    - 실제로 바이트가 바뀐 팩(data00~05.bin 중 해당 팩만)만 out_dir에 기록합니다.
    - src_dir / fallback_src_dir은 절대 수정하지 않습니다.
    """
    out_resolved = out_dir.resolve()
    if src_dir.resolve() == out_resolved:
        raise ValueError("안전상 src_dir과 out_dir은 달라야 합니다.")
    if fallback_src_dir is not None and fallback_src_dir.resolve() == out_resolved:
        raise ValueError("안전상 fallback_src_dir과 out_dir은 달라야 합니다.")

    read_dirs: list[Path | None] = [src_dir, fallback_src_dir]
    fm_raw = _resolve_in_dirs("filemap.bin", read_dirs).read_bytes()
    fm_entries = parse_filemap(fm_raw)
    orig_fm_count = len(fm_entries)
    by_url = {e.url: i for i, e in enumerate(fm_entries)}

    map_fm_idx = find_map_bin_index(fm_entries)
    map_fe = fm_entries[map_fm_idx]
    map_url = map_fe.url
    map_old_offset = map_fe.offset
    map_raw = _read_entry_in_dirs(map_fe, read_dirs)
    map_entries = parse_map_bin(map_raw)
    orig_map_count = len(map_entries)

    exact_path_to_hash: dict[str, str] = {}
    lower_path_to_hashes: dict[str, set[str]] = defaultdict(set)
    hash_to_map_indices: dict[str, list[int]] = defaultdict(list)
    for mi, me in enumerate(map_entries):
        exact_path_to_hash[me.path] = me.hash_str
        lower_path_to_hashes[me.path.lower()].add(me.hash_str)
        hash_to_map_indices[me.hash_str].append(mi)

    merged_url_overrides: dict[str, bytes] = {}
    url_sources: dict[str, list[str]] = defaultdict(list)
    touched_hashes: set[str] = set()

    def register_override(url: str, payload: bytes, label: str) -> None:
        if not isinstance(payload, (bytes, bytearray, memoryview)):
            raise TypeError(f"오버라이드 값은 바이트여야 합니다: {label}")
        raw = bytes(payload)
        if len(raw) == 0:
            raise ValueError(f"크기 0 오버라이드는 허용되지 않습니다: {label}")
        if url == map_url:
            raise ValueError("최상위 Map.bin은 자동 생성되므로 직접 오버라이드할 수 없습니다.")
        if url not in by_url:
            raise KeyError(f"filemap.bin에 없는 URL입니다: {url} ({label})")
        if url in merged_url_overrides and merged_url_overrides[url] != raw:
            raise ValueError(
                f"URL 해시 충돌: {url}에 서로 다른 바이트가 지정되었습니다 "
                f"(기존={url_sources[url]}, 신규={label})"
            )
        merged_url_overrides[url] = raw
        url_sources[url].append(label)
        h = _extract_shareres_hash(url)
        if h is not None:
            touched_hashes.add(h)

    logical_count = 0
    if logical_overrides:
        for lpath, payload in logical_overrides.items():
            norm = _normalize_logical_path(lpath)
            if norm in exact_path_to_hash:
                h = exact_path_to_hash[norm]
            else:
                cands = lower_path_to_hashes.get(norm.lower(), set())
                if len(cands) == 1:
                    h = next(iter(cands))
                elif len(cands) > 1:
                    raise ValueError(f"대소문자 구분 시 논리 경로가 모호합니다: {lpath}")
                else:
                    raise KeyError(f"Map.bin에서 논리 경로를 찾을 수 없습니다: {lpath}")
            register_override(shareres_url(h), payload, f"logical:{norm}")
            logical_count += 1

    if url_overrides:
        for url, payload in url_overrides.items():
            register_override(url, payload, f"url:{url}")

    if not merged_url_overrides:
        return {
            "written_files": [],
            "dirty_packs": [],
            "pack_changes": {},
            "filemap_updated": False,
            "map_bin_updated": False,
            "map_size_updates": 0,
            "map_bin_old_offset": map_old_offset,
            "map_bin_new_offset": map_old_offset,
            "overridden_logical_count": 0,
            "overridden_url_count": 0,
            "shared_hash_aliases": [],
        }

    # 실제로 바이트가 달라진 엔트리만 선별
    active_overrides: dict[str, bytes] = {}
    for url, payload in merged_url_overrides.items():
        fe = fm_entries[by_url[url]]
        if len(payload) == fe.size:
            old_bytes = _read_entry_in_dirs(fe, read_dirs)
            if old_bytes == payload:
                continue
        active_overrides[url] = payload

    # 같은 URL 해시를 공유하는 Map.bin의 모든 논리 경로 size u32 일괄 갱신
    map_dirty = False
    map_size_updates = 0
    shared_hash_aliases: list[dict] = []
    for h in sorted(touched_hashes):
        url = shareres_url(h)
        if url not in active_overrides:
            continue
        new_sz = len(active_overrides[url])
        indices = hash_to_map_indices.get(h, [])
        if len(indices) > 1:
            shared_hash_aliases.append({"hash": h, "logical_count": len(indices), "new_size": new_sz})
        for mi in indices:
            if map_entries[mi].size != new_sz:
                map_entries[mi].size = new_sz
                map_size_updates += 1
                map_dirty = True

    if map_dirty:
        new_map_raw = serialize_map_bin(map_entries)
        if len(new_map_raw) != len(map_raw):
            raise ValueError(
                f"Map.bin 전체 길이가 변했습니다: old={len(map_raw)}, new={len(new_map_raw)}"
            )
        active_overrides[map_url] = new_map_raw

    if not active_overrides:
        return {
            "written_files": [],
            "dirty_packs": [],
            "pack_changes": {},
            "filemap_updated": False,
            "map_bin_updated": False,
            "map_size_updates": 0,
            "map_bin_old_offset": map_old_offset,
            "map_bin_new_offset": map_old_offset,
            "overridden_logical_count": logical_count,
            "overridden_url_count": 0,
            "shared_hash_aliases": [],
        }

    dirty_packs = sorted({fm_entries[by_url[u]].pack_idx for u in active_overrides})
    out_dir.mkdir(parents=True, exist_ok=True)
    written_files: list[str] = []
    pack_changes: dict[str, dict] = {}
    filemap_dirty = False

    for pidx in dirty_packs:
        pname = pack_filename(pidx)
        src_pack = _resolve_in_dirs(pname, read_dirs)
        out_pack = out_dir / pname
        old_pack_size = src_pack.stat().st_size
        pack_indices = sorted(
            (i for i, e in enumerate(fm_entries) if e.pack_idx == pidx),
            key=lambda i: fm_entries[i].offset,
        )
        cursor = 0
        with src_pack.open("rb") as sf, out_pack.open("wb") as df:
            for fi in pack_indices:
                fe = fm_entries[fi]
                old_off, old_sz = fe.offset, fe.size
                if fe.url in active_overrides:
                    payload = active_overrides[fe.url]
                    df.write(payload)
                    new_sz = len(payload)
                else:
                    sf.seek(old_off)
                    _copy_range(sf, df, old_sz)
                    new_sz = old_sz
                if cursor + new_sz > U32_MAX:
                    raise ValueError(f"{pname} 크기가 u32 한계를 초과합니다: {cursor + new_sz}")
                if cursor != old_off or new_sz != old_sz:
                    filemap_dirty = True
                fe.offset = cursor
                fe.size = new_sz
                cursor += new_sz
        written_files.append(pname)
        pack_changes[pname] = {
            "old_size": old_pack_size,
            "new_size": cursor,
            "delta_bytes": cursor - old_pack_size,
        }

    if filemap_dirty:
        new_fm_raw = serialize_filemap(fm_entries)
        if len(new_fm_raw) != len(fm_raw):
            raise ValueError("filemap.bin 직렬화 길이가 예상과 다릅니다.")
        (out_dir / "filemap.bin").write_bytes(new_fm_raw)
        written_files.append("filemap.bin")

    map_new_offset = fm_entries[map_fm_idx].offset

    if verify_after:
        verify_dirs: list[Path | None] = [out_dir, src_dir, fallback_src_dir]
        v_fm = parse_filemap(_resolve_in_dirs("filemap.bin", verify_dirs).read_bytes())
        if len(v_fm) != orig_fm_count:
            raise AssertionError(f"재검증 filemap 수 불일치: {len(v_fm)} != {orig_fm_count}")
        if any(e.flag != 0 for e in v_fm):
            raise AssertionError("재검증 filemap flag != 0")
        keys = [(e.pack_idx, e.offset) for e in v_fm]
        if keys != sorted(keys):
            raise AssertionError("재검증 filemap (pack_idx, offset) 정렬 깨짐")
        for pidx in dirty_packs:
            p_path = out_dir / pack_filename(pidx)
            check_pack_contiguity(v_fm, pidx, p_path.stat().st_size)
        v_map_idx = find_map_bin_index(v_fm)
        if v_fm[v_map_idx].offset != map_new_offset:
            raise AssertionError("재검증 Map.bin 오프셋 불일치")
        v_map = parse_map_bin(_read_entry_in_dirs(v_fm[v_map_idx], verify_dirs))
        if len(v_map) != orig_map_count:
            raise AssertionError(f"재검증 Map.bin 수 불일치: {len(v_map)} != {orig_map_count}")
        v_by_url = {e.url: e for e in v_fm}
        for me in v_map:
            u = shareres_url(me.hash_str)
            if u not in v_by_url or v_by_url[u].size != me.size:
                raise AssertionError(f"재검증 Map.bin 크기 불일치: {me.path}")

    return {
        "written_files": written_files,
        "dirty_packs": [pack_filename(p) for p in dirty_packs],
        "pack_changes": pack_changes,
        "filemap_updated": filemap_dirty,
        "map_bin_updated": map_dirty,
        "map_size_updates": map_size_updates,
        "map_bin_old_offset": map_old_offset,
        "map_bin_new_offset": map_new_offset,
        "overridden_logical_count": logical_count,
        "overridden_url_count": len(active_overrides) - (1 if map_dirty else 0),
        "shared_hash_aliases": shared_hash_aliases,
    }


def ensure_backup(backup_root: Path, game_dir: Path, pack_names: list[str]) -> list[str]:
    """아직 backups/original/에 없는 dataXX.bin을 스팀 폴더에서 백업하고 manifest.json에 추가합니다.

    이미 존재하는 백업 파일은 절대 덮어쓰지 않습니다.
    """
    manifest_path = backup_root / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"manifest.json을 찾을 수 없습니다: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    existing_names = {entry["name"] for entry in manifest["files"]}
    orig_dir = backup_root / "original"
    orig_dir.mkdir(parents=True, exist_ok=True)

    added: list[str] = []
    for pname in pack_names:
        if pname in existing_names:
            continue
        dst = orig_dir / pname
        if dst.is_symlink():
            raise ValueError(f"백업 경로에 심볼릭 링크가 있습니다: {pname}")
        if dst.is_file():
            dst_sha = sha256_file(dst)
            print(f"  [WARN] 이미 존재하는 백업 파일을 manifest.json에 등록합니다: {pname}")
        elif dst.exists():
            raise ValueError(f"백업 경로가 일반 파일이 아닙니다: {pname}")
        else:
            src = game_dir / "Asset" / "data" / pname
            if not src.is_file():
                raise FileNotFoundError(f"스팀 원본 파일이 없습니다: {src}")
            if os.path.normcase(os.path.realpath(src)) == os.path.normcase(os.path.realpath(dst)):
                raise ValueError(f"백업 경로와 원본 경로가 같습니다: {pname}")
            src_sha = sha256_file(src)
            tmp_dst = orig_dir / f".{pname}.tmp.{os.getpid()}.{time.time_ns()}"
            try:
                shutil.copyfile(src, tmp_dst)
                dst_sha = sha256_file(tmp_dst)
                if dst_sha != src_sha:
                    raise IOError(f"백업 복사 후 SHA-256 불일치: {pname}")
                os.replace(tmp_dst, dst)
            except BaseException:
                tmp_dst.unlink(missing_ok=True)
                raise
        manifest["files"].append(
            {
                "name": pname,
                "game_rel_path": f"Asset/data/{pname}",
                "backup_rel_path": f"original/{pname}",
                "size": dst.stat().st_size,
                "sha256": dst_sha,
            }
        )
        existing_names.add(pname)
        added.append(pname)

    if added:
        tmp_mf = manifest_path.parent / f".{manifest_path.name}.tmp.{os.getpid()}.{time.time_ns()}"
        try:
            with tmp_mf.open("w", encoding="utf-8", newline="") as f:
                json.dump(manifest, f, ensure_ascii=False, indent=2)
                f.write("\n")
            os.replace(tmp_mf, manifest_path)
        except BaseException:
            tmp_mf.unlink(missing_ok=True)
            raise
    return added


def main() -> int:
    work = default_work_dir()
    parser = argparse.ArgumentParser(description="頭七 팩 백업 보조 CLI")
    parser.add_argument(
        "--ensure-backup",
        nargs="+",
        metavar="FILE",
        help="아직 백업되지 않은 dataXX.bin을 스팀 폴더에서 추가 백업 (예: data00.bin data01.bin)",
    )
    parser.add_argument("--backup-dir", type=Path, default=work / "backups")
    parser.add_argument("--game-dir", type=Path, default=None)
    args = parser.parse_args()
    if args.ensure_backup:
        if args.game_dir is None:
            parser.error("--ensure-backup에는 --game-dir가 필요합니다.")
        added = ensure_backup(args.backup_dir, args.game_dir, args.ensure_backup)
        print(f"added={added}")
    else:
        parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
