"""두칠 한국어 패치의 밝은 26픽셀 글자에 검은 외곽선을 더해요. Windows, Python 3.10 이상."""

import argparse
import csv
import hashlib
import os
import re
import stat
import subprocess
import tempfile
from pathlib import Path

ORIGINAL = "9b7b66269121d131b39f7053b77ba1ca0898e38ab9f73270bf0e6d57459f6318"
BODY = b"""\
    vec2 uv = vTextureCoordinates;
    float ink = texture(tex, uv).a;
    float coverage = ink;
    ivec2 atlasSize = textureSize(tex, 0);
    float low = min(baseColor.r, min(baseColor.g, baseColor.b));
    float high = max(baseColor.r, max(baseColor.g, baseColor.b));
    if (atlasSize == ivec2(1014) && low >= 0.75 && high - low <= 0.02 && ink < 1.0)
    {
        vec2 pixel = uv * vec2(atlasSize);
        vec2 cell = floor(pixel / 26.0) * 26.0;
        float edge = 0.0;
        for (int y = -1; y <= 1; ++y)
        for (int x = -1; x <= 1; ++x)
        {
            if (x == 0 && y == 0) continue;
            vec2 tap = clamp(pixel + vec2(x, y), cell + 0.5, cell + 25.5);
            edge = max(edge, textureLod(tex, tap / vec2(atlasSize), 0.0).a);
        }
        coverage += (1.0 - ink) * edge * 0.88;
    }
    float weight = coverage > ink ? ink / coverage : 1.0;
    gl_FragColor = vec4(baseColor.rgb * weight, baseColor.a * coverage);
"""


def check_file(path, limit):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or info.st_size > limit):
        raise ValueError(f"{path.name} 파일의 연결 또는 크기를 확인해 주세요.")


def read_file(path, limit=8192):
    check_file(path, limit)
    return path.read_bytes()


def check_game(game):
    shader = game / "Asset/shader/bitmap.cmgl"
    for folder in shader.parents:
        if folder.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("폴더에 링크 또는 정션이 있어요.")
    if game.parent.name.lower() != "common":
        raise ValueError("Steam에서 두칠의 설치 폴더를 선택해 주세요.")
    check_file(game / "Touqi.exe", 64 * 1024 * 1024)
    manifest = game.parent.parent / "appmanifest_3686930.acf"
    text = read_file(manifest, 1024 * 1024).decode("utf-8-sig")
    for key, value in (("appid", "3686930"), ("buildid", "26153083"), ("installdir", game.name)):
        if re.findall(rf'(?mi)^\s*"{key}"\s+"([^"]+)"\s*$', text) != [value]:
            raise ValueError("두칠의 Steam 설치 정보 또는 빌드가 일치하지 않아요.")
    return shader


def check_idle():
    tasklist = Path(os.environ["SystemRoot"]) / "System32/tasklist.exe"
    data = subprocess.check_output([str(tasklist), "/fo", "csv", "/nh"],
                                   creationflags=subprocess.CREATE_NO_WINDOW, timeout=20)
    rows = csv.reader(data.decode("latin1").splitlines())
    names = {row[0].lower() for row in rows if len(row) >= 2 and row[1].isdigit()}
    if not names or "touqi.exe" in names:
        raise ValueError("두칠을 종료하고 실행 상태를 확인해 주세요.")


def write_checked(path, data, expected=None):
    out = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(out.name)
    try:
        with out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        if read_file(temp) != data:
            raise ValueError("임시 파일 검증에 실패했어요.")
        if expected is None:
            temp.rename(path)  # Windows에서는 기존 백업을 덮어쓰지 않아요.
        else:
            if read_file(path) != expected:
                raise ValueError("검사 중 파일이 바뀌었어요.")
            temp.replace(path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
    if read_file(path) != data:
        raise ValueError("최종 파일 검증에 실패했어요. 백업을 확인해 주세요.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-dir", required=True, type=Path, help="Steam의 두칠 설치 폴더")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="백업 후 외곽선을 적용해요.")
    mode.add_argument("--restore", action="store_true", help="외곽선만 원상복구해요.")
    args = parser.parse_args()
    if os.name != "nt":
        raise ValueError("Windows에서 실행해 주세요.")
    game = args.game_dir.absolute()
    shader = check_game(game)
    backup = game / "bitmap.cmgl.touqi-ko.bak"
    current = read_file(shader)
    try:
        original = read_file(backup)
        saved = True
    except FileNotFoundError:
        original = current
        saved = False
    if hashlib.sha256(original).hexdigest() != ORIGINAL:
        raise ValueError("원본 또는 백업의 내용이 다르거나 백업이 없어요.")
    lines = original.splitlines(keepends=True)
    # 확인한 빌드의 마지막 닫는 괄호 바로 앞에 있는 출력식 한 줄만 바꿔요.
    lines[-2] = BODY.replace(b"\n", b"\r\n")
    patched = b"".join(lines)
    if current not in (original, patched):
        raise ValueError("글자 표시 파일에 다른 수정이 있어요. 그대로 보존해요.")
    if args.apply or args.restore:
        target = patched if args.apply else original
        if current != target:
            check_idle()
            if not saved:
                write_checked(backup, original)
            if read_file(backup) != original:
                raise ValueError("원본 백업이 바뀌었어요.")
            write_checked(shader, target, current)
            current = target
    print("두칠 글자 외곽선이 적용된 상태예요." if current == patched else "두칠 글자 표시가 원본 상태예요.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(f"중단했어요. {error}") from None
