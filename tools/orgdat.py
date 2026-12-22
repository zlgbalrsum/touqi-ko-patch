"""Data/Game.bin (ORGDAT) 완전 파서 및 무손실 재직렬화 모듈.

청광(橙光) ORGDAT v108 포맷을 파싱하고, 문자열·폰트·채팅 프로필을 수정한 뒤
모든 중첩 u32 길이 필드와 헤더 0x4c의 CRC32를 자동으로 갱신해 재직렬화합니다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path

MAGIC = b"ORGDAT"
SUPPORTED_VERSION = 108


def _read_u32(buf: bytes, pos: int) -> tuple[int, int]:
    if pos + 4 > len(buf):
        raise ValueError(f"u32 읽기 범위 초과: 0x{pos:x}")
    return struct.unpack_from("<I", buf, pos)[0], pos + 4


def _read_i32(buf: bytes, pos: int) -> tuple[int, int]:
    if pos + 4 > len(buf):
        raise ValueError(f"i32 읽기 범위 초과: 0x{pos:x}")
    return struct.unpack_from("<i", buf, pos)[0], pos + 4


def _read_str(buf: bytes, pos: int) -> tuple[str, int]:
    length, pos = _read_u32(buf, pos)
    end = pos + length
    if end > len(buf):
        raise ValueError(f"문자열 읽기 범위 초과: 0x{pos - 4:x} (len={length})")
    return buf[pos:end].decode("utf-8", errors="strict"), end


def _pack_u32(val: int) -> bytes:
    if not (0 <= val <= 0xFFFFFFFF):
        raise ValueError(f"u32 범위 초과: {val}")
    return struct.pack("<I", val)


def _pack_str(text: str) -> bytes:
    raw = text.encode("utf-8")
    return _pack_u32(len(raw)) + raw


def _pack_chunk(payload: bytes) -> bytes:
    return _pack_u32(len(payload)) + payload


@dataclass
class Event:
    opcode: int
    indent: int
    args: list[str]

    def to_bytes(self) -> bytes:
        parts = [struct.pack("<iiI", self.opcode, self.indent, len(self.args))]
        parts.extend(_pack_str(a) for a in self.args)
        return _pack_chunk(b"".join(parts))


@dataclass
class Story:
    name: str
    story_id: int
    events: list[Event]

    def to_bytes(self) -> bytes:
        parts = [_pack_str(self.name), struct.pack("<iI", self.story_id, len(self.events))]
        parts.extend(ev.to_bytes() for ev in self.events)
        return _pack_chunk(b"".join(parts))


@dataclass
class ChatProfile:
    profile_id: int
    name: str
    avatar: str
    mid_12: bytes
    bubble: str
    mid_4: bytes
    sound: str
    offset_str: str
    mid_44: bytes
    font: str
    tail_28: bytes

    @classmethod
    def from_payload(cls, rec: bytes) -> ChatProfile:
        x = 0
        profile_id, x = _read_u32(rec, x)
        name, x = _read_str(rec, x)
        avatar, x = _read_str(rec, x)
        mid_12 = rec[x : x + 12]
        x += 12
        bubble, x = _read_str(rec, x)
        mid_4 = rec[x : x + 4]
        x += 4
        sound, x = _read_str(rec, x)
        offset_str, x = _read_str(rec, x)
        mid_44 = rec[x : x + 44]
        x += 44
        font, x = _read_str(rec, x)
        tail_28 = rec[x : x + 28]
        x += 28
        if x != len(rec):
            raise ValueError(f"ChatProfile 길이 불일치: parsed={x}, actual={len(rec)}")
        return cls(
            profile_id=profile_id,
            name=name,
            avatar=avatar,
            mid_12=mid_12,
            bubble=bubble,
            mid_4=mid_4,
            sound=sound,
            offset_str=offset_str,
            mid_44=mid_44,
            font=font,
            tail_28=tail_28,
        )

    def to_bytes(self) -> bytes:
        payload = b"".join(
            [
                _pack_u32(self.profile_id),
                _pack_str(self.name),
                _pack_str(self.avatar),
                self.mid_12,
                _pack_str(self.bubble),
                self.mid_4,
                _pack_str(self.sound),
                _pack_str(self.offset_str),
                self.mid_44,
                _pack_str(self.font),
                self.tail_28,
            ]
        )
        return _pack_chunk(payload)


@dataclass
class SystemBlock:
    default_font: str
    default_font_size: int
    font_color: str
    shadow_color: str
    header_flags_16: bytes
    icon_chunk: bytes
    header_pad_20: bytes
    config_blocks_before_8: list[bytes]
    saveload_block_prefix: bytes
    saveload_font: str
    saveload_font_size: int
    config_blocks_after_8: list[bytes]
    buttons_and_custom_ui_raw: bytes
    custom_ui_range: tuple[int, int]  # SystemBlock 내부 원본 기준 [start, end)
    chat_profiles: list[ChatProfile]
    trailing_raw: bytes

    @classmethod
    def from_bytes(cls, buf: bytes) -> SystemBlock:
        pos = 0
        default_font, pos = _read_str(buf, pos)
        default_font_size, pos = _read_u32(buf, pos)
        font_color, pos = _read_str(buf, pos)
        shadow_color, pos = _read_str(buf, pos)
        header_flags_16 = buf[pos : pos + 16]
        pos += 16
        icon_len, pos = _read_u32(buf, pos)
        icon_chunk = buf[pos : pos + icon_len]
        pos += icon_len
        header_pad_20 = buf[pos : pos + 20]
        pos += 20

        blocks: list[bytes] = []
        for _ in range(12):
            blen, pos = _read_u32(buf, pos)
            if pos + blen > len(buf):
                raise ValueError(f"SystemBlock 설정 청크 범위 초과: 0x{pos - 4:x}")
            blocks.append(buf[pos : pos + blen])
            pos += blen

        # 설정 블록 #8 (세이브/로드): 끝부분 [u32 flen][font][u32 size]
        blk8 = blocks[8]
        saveload_font_size = struct.unpack_from("<I", blk8, len(blk8) - 4)[0]
        saveload_font = ""
        saveload_prefix = blk8
        found_sl = False
        for flen in range(1, min(128, len(blk8) - 8)):
            foff = len(blk8) - 4 - flen - 4
            if struct.unpack_from("<I", blk8, foff)[0] == flen:
                try:
                    cand = blk8[foff + 4 : foff + 4 + flen].decode("utf-8", errors="strict")
                except UnicodeDecodeError:
                    continue
                if cand and all(c.isprintable() for c in cand):
                    saveload_font = cand
                    saveload_prefix = blk8[:foff]
                    found_sl = True
                    break
        if not found_sl:
            raise ValueError("SystemBlock 설정 블록 #8에서 세이브/로드 폰트를 찾지 못했습니다.")

        mid_start = pos
        # 버튼 목록 건너뛰기
        btn_cnt, pos = _read_u32(buf, pos)
        for _ in range(btn_cnt):
            blen, pos = _read_u32(buf, pos)
            pos += blen

        # 예약 u32 (0)
        pad_zero, pos = _read_u32(buf, pos)
        if pad_zero != 0:
            raise ValueError(f"CustomUI 앞 예약 필드가 0이 아닙니다: {pad_zero}")

        # CustomUI 슬롯 목록
        cu_cnt, pos = _read_u32(buf, pos)
        cu_start = pos - mid_start
        for _ in range(cu_cnt):
            clen, pos = _read_u32(buf, pos)
            pos += clen
        cu_end = pos - mid_start

        # 예약 u32 (0)
        pad_zero2, pos = _read_u32(buf, pos)
        if pad_zero2 != 0:
            raise ValueError(f"ChatProfiles 앞 예약 필드가 0이 아닙니다: {pad_zero2}")

        buttons_and_custom_ui_raw = buf[mid_start:pos]

        # ChatProfiles
        prof_cnt, pos = _read_u32(buf, pos)
        profiles: list[ChatProfile] = []
        for _ in range(prof_cnt):
            rlen, pos = _read_u32(buf, pos)
            if pos + rlen > len(buf):
                raise ValueError(f"ChatProfile 범위 초과: 0x{pos - 4:x}")
            profiles.append(ChatProfile.from_payload(buf[pos : pos + rlen]))
            pos += rlen

        trailing_raw = buf[pos:]
        return cls(
            default_font=default_font,
            default_font_size=default_font_size,
            font_color=font_color,
            shadow_color=shadow_color,
            header_flags_16=header_flags_16,
            icon_chunk=icon_chunk,
            header_pad_20=header_pad_20,
            config_blocks_before_8=blocks[:8],
            saveload_block_prefix=saveload_prefix,
            saveload_font=saveload_font,
            saveload_font_size=saveload_font_size,
            config_blocks_after_8=blocks[9:],
            buttons_and_custom_ui_raw=buttons_and_custom_ui_raw,
            custom_ui_range=(cu_start, cu_end),
            chat_profiles=profiles,
            trailing_raw=trailing_raw,
        )

    def get_custom_ui_slice(self) -> bytes:
        s, e = self.custom_ui_range
        return self.buttons_and_custom_ui_raw[s:e]

    def to_bytes(self) -> bytes:
        blk8 = (
            self.saveload_block_prefix
            + _pack_str(self.saveload_font)
            + _pack_u32(self.saveload_font_size)
        )
        parts = [
            _pack_str(self.default_font),
            _pack_u32(self.default_font_size),
            _pack_str(self.font_color),
            _pack_str(self.shadow_color),
            self.header_flags_16,
            _pack_chunk(self.icon_chunk),
            self.header_pad_20,
        ]
        for blk in self.config_blocks_before_8:
            parts.append(_pack_chunk(blk))
        parts.append(_pack_chunk(blk8))
        for blk in self.config_blocks_after_8:
            parts.append(_pack_chunk(blk))
        parts.append(self.buttons_and_custom_ui_raw)
        parts.append(_pack_u32(len(self.chat_profiles)))
        parts.extend(prof.to_bytes() for prof in self.chat_profiles)
        parts.append(self.trailing_raw)
        return b"".join(parts)


@dataclass
class OrgDat:
    version: int
    width: int
    height: int
    flag1: int
    flag2: int
    guid: str
    title: str
    author: str
    stored_crc32: int
    system: SystemBlock
    story_title: str
    stories: list[Story]
    tail_bytes: bytes = field(repr=False)

    @classmethod
    def from_bytes(cls, data: bytes, verify_crc: bool = True) -> OrgDat:
        if data[:6] != MAGIC:
            raise ValueError(f"ORGDAT 매직 불일치: {data[:6]!r}")
        pos = 6
        version, pos = _read_u32(data, pos)
        if version != SUPPORTED_VERSION:
            raise ValueError(f"지원하지 않는 ORGDAT 버전: {version} (예상: {SUPPORTED_VERSION})")
        width, pos = _read_u32(data, pos)
        height, pos = _read_u32(data, pos)
        flag1, pos = _read_u32(data, pos)
        flag2, pos = _read_u32(data, pos)
        guid, pos = _read_str(data, pos)
        title, pos = _read_str(data, pos)
        author, pos = _read_str(data, pos)
        stored_crc32, pos = _read_u32(data, pos)

        crc_start = pos
        main_len, pos = _read_u32(data, pos)
        main_end = pos + main_len
        if main_end > len(data):
            raise ValueError(f"main_len 범위 초과: main_end=0x{main_end:x}, len=0x{len(data):x}")

        if verify_crc:
            actual_crc = zlib.crc32(data[crc_start:main_end]) & 0xFFFFFFFF
            if actual_crc != stored_crc32:
                raise ValueError(
                    f"CRC32 불일치: stored=0x{stored_crc32:08x}, actual=0x{actual_crc:08x}"
                )

        sys_len, pos = _read_u32(data, pos)
        sys_end = pos + sys_len
        if sys_end > main_end:
            raise ValueError("SystemBlock 범위 초과")
        system = SystemBlock.from_bytes(data[pos:sys_end])
        pos = sys_end

        sb_len, pos = _read_u32(data, pos)
        sb_end = pos + sb_len
        if sb_end != main_end:
            raise ValueError(f"StoryBlock 끝(0x{sb_end:x}) != main_end(0x{main_end:x})")

        story_title, pos = _read_str(data, pos)
        story_cnt, pos = _read_u32(data, pos)
        stories: list[Story] = []
        for si in range(story_cnt):
            slen, pos = _read_u32(data, pos)
            send = pos + slen
            if send > sb_end:
                raise ValueError(f"Story[{si}] 범위 초과")
            sname, pos = _read_str(data, pos)
            story_id, pos = _read_i32(data, pos)
            ecnt, pos = _read_u32(data, pos)
            events: list[Event] = []
            for ei in range(ecnt):
                elen, pos = _read_u32(data, pos)
                eend = pos + elen
                if eend > send:
                    raise ValueError(f"Story[{si}].Event[{ei}] 범위 초과")
                opcode, pos = _read_i32(data, pos)
                indent, pos = _read_i32(data, pos)
                argc, pos = _read_u32(data, pos)
                args: list[str] = []
                for _ in range(argc):
                    arg, pos = _read_str(data, pos)
                    args.append(arg)
                if pos != eend:
                    raise ValueError(
                        f"Story[{si}].Event[{ei}] 잔여 바이트: pos=0x{pos:x}, end=0x{eend:x}"
                    )
                events.append(Event(opcode=opcode, indent=indent, args=args))
            if pos != send:
                raise ValueError(f"Story[{si}] 잔여 바이트: pos=0x{pos:x}, end=0x{send:x}")
            stories.append(Story(name=sname, story_id=story_id, events=events))

        if pos != sb_end:
            raise ValueError(f"StoryBlock 잔여 바이트: pos=0x{pos:x}, end=0x{sb_end:x}")

        tail_bytes = data[main_end:]
        return cls(
            version=version,
            width=width,
            height=height,
            flag1=flag1,
            flag2=flag2,
            guid=guid,
            title=title,
            author=author,
            stored_crc32=stored_crc32,
            system=system,
            story_title=story_title,
            stories=stories,
            tail_bytes=tail_bytes,
        )

    def get_story_by_id(self, story_id: int) -> Story:
        for st in self.stories:
            if st.story_id == story_id:
                return st
        raise KeyError(f"story_id={story_id}를 찾을 수 없습니다.")

    def to_bytes(self) -> bytes:
        sys_bytes = self.system.to_bytes()
        sb_parts = [_pack_str(self.story_title), _pack_u32(len(self.stories))]
        sb_parts.extend(st.to_bytes() for st in self.stories)
        sb_bytes = b"".join(sb_parts)

        main_payload = _pack_chunk(sys_bytes) + _pack_chunk(sb_bytes)
        main_with_len = _pack_chunk(main_payload)
        crc = zlib.crc32(main_with_len) & 0xFFFFFFFF
        self.stored_crc32 = crc

        header = b"".join(
            [
                MAGIC,
                struct.pack("<IIIII", self.version, self.width, self.height, self.flag1, self.flag2),
                _pack_str(self.guid),
                _pack_str(self.title),
                _pack_str(self.author),
                _pack_u32(crc),
            ]
        )
        return header + main_with_len + self.tail_bytes

    def total_events(self) -> int:
        return sum(len(s.events) for s in self.stories)


def main() -> int:
    parser = argparse.ArgumentParser(description="ORGDAT (Data/Game.bin) 파싱 및 왕복 검증")
    parser.add_argument("--roundtrip", type=Path, required=True, help="검증할 Game.bin 경로")
    args = parser.parse_args()

    raw = args.roundtrip.read_bytes()
    doc = OrgDat.from_bytes(raw, verify_crc=True)
    rebuilt = doc.to_bytes()
    h1 = hashlib.sha256(raw).hexdigest()
    h2 = hashlib.sha256(rebuilt).hexdigest()
    print(
        f"stories={len(doc.stories)} events={doc.total_events()} "
        f"profiles={len(doc.system.chat_profiles)} crc=0x{doc.stored_crc32:08x} "
        f"len={len(raw)}->{len(rebuilt)} sha256_match={h1 == h2}"
    )
    return 0 if h1 == h2 else 1


if __name__ == "__main__":
    raise SystemExit(main())
