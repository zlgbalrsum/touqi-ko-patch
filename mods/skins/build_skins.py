"""두칠 테마 스킨의 색(`meok`)으로 칠한 원작 그림과, 점무늬를 누그러뜨린 배경 두 벌(`dotsoft` · `dotstrong`)을 만들어요.

그림은 사용자 PC 에 있는 게임에서 만들고 저장소나 배포 묶음에는 넣지 않아요. 칠하는 법은 `calm_skins.py` 예요.

핵심 원칙:
  1. 한글 UI 100% 보존: `touqi/images/all/manifest.json`에 한글 식자판이 있으면 반드시 한글판을 베이스로 사용합니다.
  2. 원본 크기·포맷 100% 일치: 모든 출력 이미지는 원본과 정확히 같은 (W, H) 해상도와 PNG/JPG 포맷을 유지합니다.
  3. Map.bin 해시 공유 무충돌: 같은 `hash_str`을 공유하는 논리 경로들은 동일한 캐시 파일을 가리키도록 통합합니다.
  4. 눈알 그림(`replace_eyes=True`)은 원작 모양 그대로 두고 스킨 색으로만 칠합니다(`eye_tint.py`).
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import hashlib
import io
import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ko_patch  # noqa: E402
import safe_io  # noqa: E402
from skins import calm_skins, eye_tint, shapes  # noqa: E402

DOT_PACKS = tuple(calm_skins.DOT_LEVELS)
THEMES = calm_skins.CALM_THEMES + DOT_PACKS
CACHE_SCHEMA_VERSION = 17  # 눈 색을 바꾸지 않아도 어긋난 달의 틈은 남아요. 포럼의 테와 사원증 바탕도 맞춰요(2026-12-27)

SAVE_SLOT_PATH = "Graphics/Button/档案按钮.png"
PAGE_ARROW_PATHS = tuple(f"Graphics/Button/{n}{side}翻页.png" for n in ("档案", "商城") for side in ("左", "右"))
DM_FRAME_PATH = "Graphics/Half/私聊/私聊.png"

# ---------------------------------------------------------------------------
# 눈알 · 머리 그림의 색
# ---------------------------------------------------------------------------

# 머리 그림 애니메이션 묶음마다 따로 들어 있는 테두리(대화창 테두리와 같은 그림)
AVATAR_FRAME_PATHS = ("Graphics/Half/对话头像框.png", "Graphics/Other/对话头像框.png") + tuple(
    f"Graphics/Oafs/{g}-90%/对话头像框.png" for g in ("耳", "鼻", "嘴", "眼")
)
# 정지 그림과 말하는 그림을 놓는 자리가 한 칸 달라요. 예비 그림에는 틀 크기만큼 여백이 들어 있어요.
FACE_LINES: dict[str, tuple[int, int]] = {}
for _face, _count in (("耳", 2), ("鼻", 2), ("嘴", 4), ("眼", 4)):
    FACE_LINES[f"Graphics/Half/头像/{_face}-90%.png"] = (5, 15)
    FACE_LINES[f"Graphics/Oafs/{_face}-90%_容错.png"] = (0, 0)
    for _i in range(1, _count + 1):
        FACE_LINES[f"Graphics/Oafs/{_face}-90%/{_i}.png"] = (4, 16)
# 이 색은 두칠 테마 스킨의 색이라, 틀도 그 스킨의 그림(어긋난 달)을 써요
FRAME_SHAPE = {"meok": ("maedan", "face")}
# 「내 정보」 의 머리 그림 뒤에 깔린 붉은 동그라미. 여섯 자리가 한 그림이에요
AVATAR_DISC_PATHS = (
    "Graphics/Half/我的头像遮挡.png",
    "Graphics/Other/头像详情/遮挡.png",
    *(f"Graphics/Oafs/{g}/我的头像遮挡.png" for g in ("耳", "鼻", "嘴", "眼")),
)
# 로그인한 뒤의 포럼 홈. 머리 그림 자리의 동그라미가 배경에 박혀 있어요(첫 장은 그 자리에 「로그인」 글이 있어서 빼요)
FORUM_FACE_PATHS = tuple(f"Graphics/Background/论坛主页{n}.jpg" for n in (2, 3, 4))
# 메뉴 · 포럼 홈의 꽃 캐릭터. 마우스를 올린 그림(B)에만 글자가 있어서 한글판 목록에는 B 만 있어요
FLOWER_PATHS = ("Graphics/Button/菜单小花A.png", "Graphics/Button/首页小花A.png")


# ---------------------------------------------------------------------------
# 대상 논리 경로 수집 및 통합 빌더 계약 함수
# ---------------------------------------------------------------------------


def _shape_frame(theme: str) -> Image.Image | None:
    """스킨이 따로 그린 머리 그림 틀을 원작 크기로. 말할 때 움직이는 머리 그림(oaf)은 엔진이 원작 크기만 읽어서 2배 그림을 못 써요."""
    shape_id, art = FRAME_SHAPE.get(theme, ("", ""))
    shape = shapes.load().get(shape_id)
    if shape is None or art not in shape["art"]:
        return None
    from ingame import settings

    palette = next(p for p in settings.palettes()["palettes"] if p["id"] == theme)
    big = shapes.render(shapes.HERE / shape_id, shape, art, shapes.colors(palette))
    return big.convert("RGBa").resize(tuple(shape["art"][art]["size"]), Image.Resampling.BOX).convert("RGBA")


def _split_frame(frame: Image.Image) -> tuple[Image.Image, np.ndarray]:
    """겹치는 두 틀이 틈을 메우지 않게 안쪽만 다듬고 바깥 곡선의 반투명은 살려요."""
    px = np.array(frame)
    alpha = px[..., 3]
    solid = alpha == 255
    inside = np.maximum.accumulate(solid, axis=1) & np.maximum.accumulate(solid[:, ::-1], axis=1)[:, ::-1]
    alpha[inside] = np.maximum(alpha[inside].astype(np.int16) * 2 - 255, 0)
    return Image.fromarray(px), np.where(inside, alpha, 255) / 255.0


def _cut_lines(face: Image.Image, keep: np.ndarray, offsets: set[tuple[int, int]]) -> Image.Image:
    """원본 파일 하나를 여러 자리에 쓰면 어느 쪽에서도 선이 틈을 가리지 않게 한 번만 잘라요."""
    px = np.array(face.convert("RGBA"))
    mask = np.ones(px.shape[:2])
    for x, y in offsets:
        part = keep[y:y + face.height, x:x + face.width]
        dest = mask[:part.shape[0], :part.shape[1]]
        np.minimum(dest, part, out=dest)
    px[..., 3] = np.rint(px[..., 3] * mask)
    return Image.fromarray(px)


def _import_pack_module(touqi_dir: Path):
    ko_patch.ensure_tools_on_path(touqi_dir)
    import pack  # type: ignore

    return pack


def _collect_target_paths(map_paths: set[str], ko_manifest: dict[str, str], replace_eyes: bool) -> list[str]:
    """스킨 교체 대상 논리 경로 목록을 수집합니다."""
    targets: set[str] = set()

    # 1) 주력 대화창·초상화·이름표·생방송·귀왕
    core_dialogs = [
        "Graphics/Half/对话框0.png",
        "Graphics/Half/对话框1.png",
        "Graphics/Half/对话框2.png",
        "Graphics/Half/对话框3.png",
        "Graphics/Half/鬼王立绘/对话框.png",
        "Graphics/Half/直播对话框0.png",
        "Graphics/Half/直播对话框1.png",
        "Graphics/Half/直播对话框2.png",
        "Graphics/UI/对话框.png",
        "Graphics/UI/姓名框.png",
        *AVATAR_FRAME_PATHS,
        *AVATAR_DISC_PATHS,
        "Graphics/UI/气泡.png",
    ]
    # 2) 선택지 버튼 & 타이머 바
    core_choices_timers = [
        "Graphics/Button/选项框A.png",
        "Graphics/Button/选项框B.png",
        "Graphics/Button/选项框2A.png",
        "Graphics/Button/选项框2B.png",
        "Graphics/Button/短选项框A.png",
        "Graphics/Button/短选项框B.png",
        "Graphics/Button/直播选择框A.png",
        "Graphics/Button/直播选择框B.png",
        "Graphics/Button/番外按钮A.png",
        "Graphics/Button/番外按钮B.png",
        "Graphics/Other/限时条A.png",
        "Graphics/Other/限时条B.png",
    ]
    # 3) 포럼·메뉴·시스템·레터박스 화면
    core_screens = [
        "Graphics/Background/论坛主页.jpg",
        "Graphics/Background/论坛主页2.jpg",
        "Graphics/Background/论坛主页3.jpg",
        "Graphics/Background/论坛主页4.jpg",
        "Graphics/Other/菜单.png",
        "Graphics/Half/帖子界面.png",
        "Graphics/Half/我的界面.png",
        "Graphics/Half/我的界面2.png",
        "Graphics/Half/我知道了.png",
        "Graphics/Half/贴心提示.png",
        "Graphics/Half/背景框.png",
        "Graphics/Background/背景框.png",
        "Graphics/Half/下背景框.png",
        "Graphics/Half/背景框下.png",
        "Graphics/Half/边框.png",
        "Graphics/Background/1/边框.png",
        "Graphics/Half/直播边框.png",
        "Graphics/Other/封面/开始.png",
        "Graphics/Other/封面/读档.png",
        "Graphics/Other/封面/商城.png",
        "Graphics/Other/封面/番外.png",
        SAVE_SLOT_PATH,
        *PAGE_ARROW_PATHS,
        DM_FRAME_PATH,
        *FLOWER_PATHS,
    ]
    targets.update(FACE_LINES.keys() & map_paths)
    for p in core_dialogs + core_choices_timers + core_screens:
        if p in map_paths:
            targets.add(p)

    # 4) Graphics/UI/ 시스템 UI 전체 (채팅 말풍선 기본 제외하고 UI 크롬 전부)
    skip_ui = {"Graphics/UI/左气泡框.png", "Graphics/UI/右气泡框.png", "Graphics/UI/中气泡框.png", "Graphics/UI/气泡式默认图片.png", "Graphics/UI/气泡2.png"}
    for p in map_paths:
        if p.startswith("Graphics/UI/") and p.endswith((".png", ".jpg")) and p not in skip_ui:
            targets.add(p)

    # 5) 한글 식자 포럼 게시글 35종 + 한글 식자 버튼 64종
    for lp in ko_manifest:
        if lp not in map_paths:
            continue
        if lp.startswith("Graphics/Other/帖子/") or lp.startswith("Graphics/Button/"):
            targets.add(lp)

    # 6) 눈알 애니메이션 4그룹 + 머리 그림의 눈 (replace_eyes=True)
    if replace_eyes:
        targets.update(p for p in map_paths if eye_tint.is_eye(p))

    return sorted(targets)


def _resolve_pack_search_dirs(touqi_path: Path, steam_path: Path, mods_root: Path) -> list[Path]:
    """원본 팩 파일 탐색 우선순위 목록을 반환합니다.

    1) 한패 원본 백업 (filemap.bin, data02~05.bin)
    2) 모드 원본 백업 (data00~01.bin — 게임 폴더의 data00 이 이미 바뀌어 있어도 안전해요)
    3) `steam/Asset/data` (최후 폴백)
    """
    return [
        ko_patch.original_dir(touqi_path),
        ko_patch.mod_state_dir(touqi_path) / "original",
        steam_path / "Asset" / "data",
    ]


def _read_pack_file_multi(pack, filename: str, search_dirs: list[Path]) -> Path:
    for d in search_dirs:
        cand = d / filename
        if cand.is_file():
            return cand
    raise FileNotFoundError(f"원본 팩 파일을 찾을 수 없습니다: {filename} (검색: {[str(d) for d in search_dirs]})")


def _read_entry_bytes_multi(pack, entry, search_dirs: list[Path]) -> bytes:
    path = _read_pack_file_multi(pack, pack.pack_filename(entry.pack_idx), search_dirs)
    with path.open("rb") as f:
        f.seek(entry.offset)
        data = f.read(entry.size)
    if len(data) != entry.size:
        raise IOError(f"읽기 길이 불일치: {path.name} +{entry.offset} ({len(data)}/{entry.size})")
    return data


def _load_index_and_map_multi(pack, search_dirs: list[Path]):
    fm_path = _read_pack_file_multi(pack, "filemap.bin", search_dirs)
    fm_entries = pack.parse_filemap(fm_path.read_bytes())
    map_idx = pack.find_map_bin_index(fm_entries)
    map_bytes = _read_entry_bytes_multi(pack, fm_entries[map_idx], search_dirs)
    map_entries = pack.parse_map_bin(map_bytes)
    return fm_entries, map_idx, map_entries


def game_reader(touqi_dir: str | Path, steam_dir: str | Path):
    """게임 그림을 이름으로 읽는 함수. 원본 백업을 먼저 봐요. 없거나 못 읽는 그림은 None 이에요."""
    touqi_path = Path(touqi_dir)
    try:
        pack = _import_pack_module(touqi_path)
        dirs = _resolve_pack_search_dirs(touqi_path, Path(steam_dir), Path(__file__).resolve().parent.parent)
        entries, _, mapped = _load_index_and_map_multi(pack, dirs)
    except (OSError, ValueError, ImportError):
        return lambda _path: None
    by_url, by_path = {e.url: e for e in entries}, {m.path: m for m in mapped}

    def read(path: str) -> bytes | None:
        try:
            return _read_entry_bytes_multi(pack, by_url[pack.shareres_url(by_path[path].hash_str)], dirs)
        except (OSError, KeyError, ValueError):
            return None

    return read


def _save_matching_format(img: Image.Image, out_path: Path, orig_ext: str, orig_size: tuple[int, int]) -> str:
    if img.size != orig_size:
        img = img.resize(orig_size, Image.LANCZOS)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ext = orig_ext.lower()
    data = io.BytesIO()
    if ext in (".jpg", ".jpeg"):
        img.convert("RGB").save(data, format="JPEG", quality=93, subsampling=0)
    else:
        img.convert("RGBA").save(data, format="PNG", optimize=True)
    raw = data.getvalue()
    safe_io.atomic_write_bytes(out_path, raw)
    return hashlib.sha256(raw).hexdigest()


def _intact_cached_image(path: Path, expected: str | None) -> bool:
    if path.is_symlink() or not path.is_file() or not path.stat().st_size:
        return False
    if expected:
        return hashlib.sha256(path.read_bytes()).hexdigest() == expected
    # 지문을 저장하지 않던 판은 그림의 형식과 잘린 부분을 확인해요.
    try:
        with Image.open(path) as image:
            if image.format not in ("PNG", "JPEG"):
                return False
            image.verify()
        return True
    except (OSError, ValueError, SyntaxError, EOFError, Image.DecompressionBombError):
        return False


def _resolve_ko_img_dir(touqi_path: Path) -> Path:
    return ko_patch.images_dir(touqi_path)


def _ko_source_fingerprint(ko_img_dir: Path) -> str:
    """한글 식자 그림 묶음의 지문. 한패가 그림을 고치면 스킨 캐시도 다시 만들게 해요.

    그림 수백 장을 매번 다 읽으면 느려서 목록 내용 + 파일마다 크기·고친 시각만 봐요.
    """
    h = hashlib.sha256()
    manifest_path = ko_img_dir / "manifest.json"
    try:
        raw = manifest_path.read_bytes()
        h.update(raw)
        names = sorted(set(str(v) for v in json.loads(raw.decode("utf-8")).values()))
    except (OSError, ValueError, AttributeError):
        return "none"
    for name in names:
        try:
            st = (ko_img_dir / name).stat()
            h.update(f"{name}|{st.st_size}|{st.st_mtime_ns}\n".encode("utf-8"))
        except OSError:
            h.update(f"{name}|missing\n".encode("utf-8"))
    return h.hexdigest()[:16]


def build_skin_overrides(
    theme: str,
    touqi_dir: str | Path,
    steam_dir: str | Path,
    cache_dir: str | Path,
    replace_eyes: bool = True,
    force: bool = False,
) -> dict[str, Path]:
    """선택한 테마(`THEMES` 중 하나)의 UI 스킨 오버라이드 파일 맵을 빌드·반환합니다.

    - `theme == "original"`이면 `{}` 반환.
    - 캐시가 유효하면 재사용하고, `force=True`로 강제 재생성합니다.
    - 스킨 그림은 `calm_skins.py` 가, 눈알은 `eye_tint.py` 가 그려요. 점무늬 묶음(`DOT_PACKS`)에는 배경 사본만 들어요.
    - 반환: `{logical_path: cached_file_path}` (`repack_entries`에 바로 전달 가능, 공유 해시 충돌 0건).
    """
    if theme == "original":
        return {}
    if theme not in THEMES:
        raise ValueError(f"지원하지 않는 테마입니다: {theme} (허용: original, {', '.join(THEMES)})")

    touqi_path = Path(touqi_dir)
    steam_path = Path(steam_dir)
    theme_cache = Path(cache_dir) / theme
    cache_manifest_path = theme_cache / "cache_manifest.json"
    mods_root = Path(__file__).resolve().parent.parent

    ko_img_dir = _resolve_ko_img_dir(touqi_path)
    src_fp = _ko_source_fingerprint(ko_img_dir)
    pack_search_dirs = _resolve_pack_search_dirs(touqi_path, steam_path, mods_root)
    pack_map = next((d / "filemap.bin" for d in pack_search_dirs if (d / "filemap.bin").is_file()), None)
    pack_fp = hashlib.sha256(pack_map.read_bytes()).hexdigest() if pack_map else None
    dots_only = theme in DOT_PACKS
    colors = {} if dots_only else calm_skins.eye_colors(theme)
    # 캐시 목록의 열쇠 이름(orn_fp)은 옛 판과 같게 둬요
    orn_fp = f"{calm_skins.cache_stamp(theme)}|" + json.dumps({k: v.tolist() for k, v in colors.items()}, sort_keys=True)

    frame = _shape_frame(theme)
    line_mask = None
    if frame is not None:
        frame, line_mask = _split_frame(frame)
        orn_fp += "|" + hashlib.sha256(frame.tobytes()).hexdigest()

    # 캐시 재사용 검사
    if not force and cache_manifest_path.is_file():
        try:
            meta = json.loads(cache_manifest_path.read_text(encoding="utf-8"))
            if (
                meta.get("schema_version") == CACHE_SCHEMA_VERSION
                and meta.get("theme") == theme
                and meta.get("replace_eyes") == bool(replace_eyes)
                and meta.get("orn_fp") == orn_fp
                and meta.get("src_fp") == src_fp
                and meta.get("pack_fp") == pack_fp
            ):
                overrides_rel: dict[str, str] = meta.get("overrides", {})
                resolved = {lp: theme_cache / rel for lp, rel in overrides_rel.items()}
                checks = meta.get("file_sha256", {})
                plain_eyes = meta.get("plain_eyes", {})
                expected = {lp for lp in resolved if lp in FACE_LINES and eye_tint.is_eye(lp)} if frame is not None else set()
                files = sorted(set(resolved.values()) | {theme_cache / name for name in plain_eyes.values()})
                if files and plain_eyes.keys() == expected and all(p.parent == theme_cache for p in files):
                    # 새로 만든 그림은 처음 여는 데 오래 걸려요. 그림마다 확인값을 대조하되 여덟 장씩 읽어요.
                    with ThreadPoolExecutor(max_workers=8) as pool:
                        if all(pool.map(lambda p: _intact_cached_image(p, checks.get(p.name)), files)):
                            return resolved
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            pass

    # Map.bin 및 한글 패치 manifest.json 로드 (읽기 전용)
    pack = _import_pack_module(touqi_path)
    fm_entries, _, map_entries = _load_index_and_map_multi(pack, pack_search_dirs)
    by_url = {e.url: e for e in fm_entries}
    me_by_path = {m.path: m for m in map_entries}
    map_paths = set(me_by_path.keys())

    ko_manifest: dict[str, str] = json.loads((ko_img_dir / "manifest.json").read_text(encoding="utf-8"))

    if dots_only:
        target_paths = calm_skins.dot_paths(map_paths)
    else:
        target_paths = calm_skins.target_paths(_collect_target_paths(map_paths, ko_manifest, replace_eyes=replace_eyes), map_paths)

    # 공유 해시 그룹화: 같은 hash_str을 쓰는 논리 경로들은 대표 1회만 렌더링해 동일 파일에 매핑
    hash_to_targets: dict[str, list[str]] = defaultdict(list)
    for lp in target_paths:
        hash_to_targets[me_by_path[lp].hash_str].append(lp)

    theme_cache.mkdir(parents=True, exist_ok=True)
    overrides_rel: dict[str, str] = {}
    plain_eyes: dict[str, str] = {}
    checks: dict[str, str] = {}
    stats = {"total_logical": len(target_paths), "unique_hashes": len(hash_to_targets), "ko_bases": 0, "pack_bases": 0}

    def render_group(item: tuple[str, list[str]]) -> tuple[str, list[str], bool, str, tuple[str, str] | None]:
        """그림, 묶음, 한글판 사용 여부, 확인값과 눈을 칠하기 전 그림이 있으면 그 이름·확인값도 돌려줘요."""
        h_str, group = item
        # 그룹 중 한글 식자판이 있는 경로를 최우선 대표로 선택
        rep = next((lp for lp in group if lp in ko_manifest and (ko_img_dir / ko_manifest[lp]).is_file()), group[0])
        from_ko = rep in ko_manifest and (ko_img_dir / ko_manifest[rep]).is_file()
        if from_ko:
            base_img = Image.open(ko_img_dir / ko_manifest[rep])
        else:
            fe = by_url[pack.shareres_url(h_str)]
            base_img = Image.open(io.BytesIO(_read_entry_bytes_multi(pack, fe, pack_search_dirs)))

        orig_size = base_img.size
        orig_ext = Path(rep).suffix.lower() or ".png"
        plain = None
        if dots_only:
            rendered = calm_skins.soften_dots(base_img, theme)
            if rendered is None:
                return "", group, from_ko, "", None
        elif rep in FACE_LINES:
            rendered = base_img
            if line_mask is not None:
                rendered = _cut_lines(rendered, line_mask, {FACE_LINES[p] for p in group if p in FACE_LINES})
                if eye_tint.is_eye(rep):
                    plain = rendered
            if replace_eyes and eye_tint.is_eye(rep):
                rendered = eye_tint.tint_eye(rendered, rep, colors)
        elif eye_tint.is_eye(rep):
            rendered = eye_tint.tint_eye(base_img, rep, colors)
        elif frame is not None and rep in AVATAR_FRAME_PATHS:
            rendered = frame
        elif rep in AVATAR_DISC_PATHS:  # 위에 얹는 귀 · 코 · 입이 검은 선이라 어두운 판에서도 강조 색이어야 보여요
            rendered = eye_tint.tint_disc(base_img, colors)
        else:
            rendered = calm_skins.render_calm_asset(rep, base_img, theme)
            if rep in AVATAR_FRAME_PATHS:
                rendered = eye_tint.tint_frame(rendered, base_img, colors)
            elif rep in FORUM_FACE_PATHS:
                rendered = eye_tint.tint_spot(rendered, colors)

        # 안전한 파일명: 해시 앞 12자 + 정규화 이름
        safe_slug = hashlib.sha1(rep.encode("utf-8")).hexdigest()[:8]
        rel_name = f"{h_str[:12]}_{safe_slug}{orig_ext}"
        digest = _save_matching_format(rendered, theme_cache / rel_name, orig_ext, orig_size)
        untinted = None
        if plain is not None:
            if replace_eyes:
                slug = hashlib.sha1(("plain:" + rep).encode("utf-8")).hexdigest()[:8]
                name = f"{h_str[:12]}_{slug}{orig_ext}"
                untinted = name, _save_matching_format(plain, theme_cache / name, orig_ext, orig_size)
            else:
                untinted = rel_name, digest
        return rel_name, group, from_ko, digest, untinted

    # 그림이 많아 여러 장을 한꺼번에 그려요
    with ThreadPoolExecutor(max_workers=8) as pool:
        for rel_name, group, from_ko, digest, untinted in pool.map(render_group, sorted(hash_to_targets.items())):
            if not rel_name:
                continue
            checks[rel_name] = digest
            if untinted is not None:
                name, plain_digest = untinted
                checks[name] = plain_digest
                plain_eyes.update(dict.fromkeys(group, name))
            stats["ko_bases" if from_ko else "pack_bases"] += 1
            for lp in group:
                overrides_rel[lp] = rel_name

    cache_manifest = {
        "schema_version": CACHE_SCHEMA_VERSION,
        "theme": theme,
        "replace_eyes": bool(replace_eyes),
        "orn_fp": orn_fp,
        "src_fp": src_fp,
        "pack_fp": pack_fp,
        "file_sha256": checks,
        "stats": stats,
        "overrides": overrides_rel,
        "plain_eyes": plain_eyes,
    }
    safe_io.atomic_write_bytes(cache_manifest_path, (json.dumps(cache_manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return {lp: theme_cache / rel for lp, rel in overrides_rel.items()}


if __name__ == "__main__":
    import argparse

    mods_dir = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="두칠 멀티 UI/UX 스킨 3종 빌더")
    parser.add_argument("--touqi-dir", type=Path, default=ko_patch.discover_touqi_dir())
    parser.add_argument("--steam-dir", type=Path, default=Path(r"C:\Program Files (x86)\Steam\steamapps\common\頭七"))
    parser.add_argument("--cache-dir", type=Path, default=mods_dir / "skins" / "cache")
    parser.add_argument("--theme", choices=["all", *THEMES], default="all")
    parser.add_argument("--no-eyes", action="store_true")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    target_themes = list(THEMES) if args.theme == "all" else [args.theme]
    built: dict[str, dict[str, Path]] = {}
    for t in target_themes:
        built[t] = build_skin_overrides(
            t,
            args.touqi_dir,
            args.steam_dir,
            args.cache_dir,
            replace_eyes=not args.no_eyes,
            force=args.force,
        )
        print(f"[OK] {t}: {len(built[t])}개 논리 경로 생성 완료")
