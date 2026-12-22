# 頭七 (Steam AppID 3686930) 리소스 포맷 노트

- 대상 런타임: 청광(橙光, `cgyouxi.com` / `66rpg`) 자체 64비트 C++ 엔진 `CMEngine` + 내장 V8(`12.2.281.28`) + `hfplayer v3`
- 기준 빌드: `buildid 26153083` (`Touqi.exe`, x64, `Asset/data/`)
- 비고: 이 문서는 비암호화 리소스만 다룹니다. `Asset/config.bin`과 `Asset/script/engine.cg`는 경량 난독화가 적용되어 있어 다루지 않습니다.

---

## 1. 팩 구조 (`Asset/data/`)

모든 정수는 **Little-Endian**, 문자열은 `[u32 byte_len][UTF-8]` 형식입니다.

### 1.1 `filemap.bin`
- 비암호화·비압축 인덱스(총 `4,838`개 엔트리, `(pack_idx, offset)` 오름차순 정렬).
- 엔트리 반복 구조:
  - `u32 url_len` + `utf8 url` (고유 URL)
  - `u32 ext_len` + `utf8 ext`
  - `u16 pack_idx` (`0..5` → `data00.bin`..`data05.bin`)
  - `u32 offset`
  - `u32 size`
  - `u8 flag` (전부 `0`)

### 1.2 `data00.bin` ~ `data05.bin`
- `filemap.bin`이 가리키는 원본 파일이 패딩 없이 연속으로 이어붙여져 있습니다(`sum(size) == max_end == actual_size`).
- 구성:
  - 게임 고유 리소스 `4,259`개: `https://dlcdn1.cgyouxi.com/shareres/<해시앞2자리>/<해시>`
  - 공용 `hfplayer/v3` 리소스 `578`개: `https://c1.cgyouxi.com/website/hfplayer/v3/bin/res/...`
  - 최상위 `Map.bin` `1`개 (`data05.bin` 12번째 엔트리, `offset=55,795,552`, `size=458,290`)

### 1.3 `Map.bin`
- 논리 경로(`Data/Game.bin`, `Graphics/...` 등)와 CDN 해시 URL을 연결하는 인덱스(`5,617`개 엔트리, 고유 해시 `4,259`개).
- 구조:
  - `u32 count`
  - 반복: `u32 path_len` + `utf8 path` + `u32 size` + `u32 hash_len` + `utf8 hash`
- `hash`는 실제 파일 바이트의 순수 MD5와 다르며, `filemap.bin`의 `shareres/<hash[:2]>/<hash>` URL 조회 키로 매칭됩니다. (런타임이 별도 무결성 검증을 하는지는 미확인.)

---

## 2. `Data/Game.bin` (`ORGDAT` v108)

`data04.bin` 594번째 엔트리(`offset=9,531,367`, `size=48,282,666`). 뒤에 보조 `.bin` 5개(`345,297 B`)만 이어집니다.

### 2.1 최상위 레이아웃
| 오프셋 | 크기 | 필드 | 설명 |
|---|---:|---|---|
| `0x00` | 6 B | `magic` | `"ORGDAT"` |
| `0x06` | 4 B | `version` | `108` (`0x6c`) |
| `0x0a` | 8 B | `width, height` | `960 × 540` |
| `0x12` | 8 B | `flag1, flag2` | `0, 0` |
| `0x1a` | 가변 | `guid` | 32바이트 프로젝트 식별자 |
| `0x3e` | 가변 | `title` | 게임 제목 (`頭七`, `CRC32` 범위 밖) |
| `0x48` | 가변 | `author` | 빈 문자열 |
| `0x4c` | 4 B | **`crc32`** | `zlib.crc32(data[0x50 : 0x54 + main_len])` |
| `0x50` | 4 B | `main_len` | `4 + sys_len + 4 + story_block_len` |
| `0x54` | 가변 | `SystemBlock` | `[u32 sys_len][payload]` (`3,037,038 B`) |
| `0x2e57c6` | 가변 | `StoryBlock` | `[u32 story_block_len][payload]` (`45,241,385 B`) |
| `0x2e0abf3` | `4,151 B` | `TailBlock` | HUD 오버레이 12개 (`CRC32` 범위 밖, 원형 보존) |

### 2.2 `SystemBlock`
- 기본 폰트(`0x58`, `"Fusion Pixel monospaced"`, `size=26`), 색/그림자 색, 플래그 16B, 아이콘 청크, 패딩 20B.
- 설정 청크 12개(`0xf2..0x6da`, 각 `[u32 len][payload]`). 이 중 8번(0-based, `0x407`) 끝에 세이브/로드 폰트(`"Fusion Pixel monospaced"`, `size=18`)가 위치.
- 버튼 목록 `212`개 → `u32 0` → `CustomUI` 슬롯 `10,032`개(유효 39개, 빈 슬롯 9,993개) → `u32 0`.
- `ChatProfiles` `9,999`개:
  - `[u32 profile_id][str name][str avatar][12 B][str bubble][4 B][str sound][str offset_str][44 B][str font][28 B]`
  - 9,999개 전부 기본 `font = "微软雅黑"`.
- 끝 `u32 0`.

### 2.3 `StoryBlock`
- `[str story_title][u32 story_cnt]` (`512`개 스토리, 총 `462,425`개 이벤트).
- `Story`: `[u32 story_len][str name][i32 story_id (1..512)][u32 event_cnt][Event...]`
- `Event`: `[u32 event_len][i32 opcode][i32 indent][u32 argc][str arg_0 ... arg_{argc-1}]`
- 절대 오프셋 테이블이 없으므로, 문자열 길이가 `Δ`바이트 변하면 다음만 갱신하면 됩니다:
  `str_len` → `event_len` → `story_len` → `story_block_len` → `main_len` → **`crc32(0x4c)`**.

### 2.4 `Data/Project.bin` (`ORGPRO`)
- `data05.bin` 0번째 엔트리(`54,795,624 B`).
- `StoryBlock`은 `story_cnt` 앞 `u32` 1개, 스토리당 `12 B`, 이벤트당 `12 B`의 에디터 메타데이터만 추가되며, **512개 스토리 · 462,425개 이벤트의 opcode·인자 문자열은 `Game.bin`과 100% 동일**합니다. (런타임 참조 여부는 미확인.)

---

## 3. 번역 대상 opcode 및 주의사항

- **주요 번역 대상**:
  - `op=100`: `arg[0]` 화자 이름, `arg[2]` 대사/내레이션 본문
  - `op=221`: `arg[4]` 채팅 발신자, `arg[6]` 채팅 본문(이미지 경로 제외)
  - `op=101`: `arg[0..]` 일반 선택지
  - `op=1010`: `arg[9], arg[11], ...` (홀수 인자) 고급 선택지 *(짝수 인자는 조건식/설명)*
  - `op=1011`: `arg[7..]` 이미지 선택지 중 텍스트 항목
  - `op=215`: `arg[1]` 동적 문자열 변수(파일 경로 제외)
- **제외/보존 항목**:
  - `ORGTIMEOVER|结束项` (타임아웃 마커, 총 822회: `op=1011` 816회 + `op=1010` 6회) — **절대 번역 금지**.
  - 제어코드(`\n`, `\c[...]`, `\t[...]`, `\v[...]`, `\n[...]`) — 원형 그대로 유지.
  - 에디터 주석/조건식 설명(`op=200 arg[5]`, `op=211`, `op=217 arg[2]`, `&&` 뒤 등) 및 파일 경로(`op=400`, `op=402`, `op=4062`, `op=215` 경로).
  - `CustomUI` 내부 `op=215` 1글자 한자 목록은 게임 내 자체 병음 입력기 데이터이므로 일반 대사와 분리.

---

## 4. 폰트 및 비트맵 폰트 (`.xfi`)

- `Font/font.list` (`35 B`): `[u32 count=1][str "Fusion Pixel monospaced"][u32 size=26]`
- `Font/saveload.list` (`35 B`): `[u32 count=1][str "Fusion Pixel monospaced"][u32 size=18]`
- `Font/Fusion Pixel monospaced$18.xfi` / `$26.xfi`:
  - 헤더 20 B: `u32 cols, u32 rows, u32 cell_w, u32 cell_h, u32 count`
  - 글리프 레코드(14 B × `count`): `u32 idx, u32 glyph_w, u32 glyph_h, u16 utf16le_code`
  - 18px `449`자, 26px `4,488`자이며 **한글 글리프는 0자**입니다.
- 외부 `Asset/font/`에 `malgun.ttf`(`맑은 고딕`, `13.46 MB`)가 이미 동봉되어 있으며, 비트맵 폰트 누락 글리프의 TTF 자동 폴백 여부는 PoC 실행 시 확인합니다.

---

## 5. 안전한 리패킹 규칙

1. **동일 바이트 길이(`same-len`)**: `data04.bin`의 `Data/Game.bin` 구간만 덮어쓰고 `CRC32(0x4c)`를 갱신합니다. `filemap.bin`과 `data05.bin`은 건드리지 않습니다.
2. **가변 바이트 길이(`grow-len`)**:
   - `data04.bin`에서 `Data/Game.bin` 뒤의 5개 파일(`345,297 B`)을 `Δ`만큼 시프트.
   - `filemap.bin`에서 `Data/Game.bin`의 `size`와 뒤 5개 파일의 `offset` 갱신(엔트리 정렬 `(pack_idx, offset)` 유지).
   - `data05.bin` 내 `Map.bin`의 `Data/Game.bin` `size` `u32` 4바이트만 제자리에서 갱신(`Map.bin` 전체 길이 불변).
3. 새 팩 `data06.bin` 추가는 엔진의 동적 스캔 여부가 미확인이므로 사용하지 않습니다.
