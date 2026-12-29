# 새 판 배포 안내

새 판을 GitHub 릴리스로 올리는 순서예요. 자동 업데이트는 공개 릴리스의 `latest.json`과 ZIP을 그대로 읽어요. 아래 `X.Y.Z`는 이번에 올릴 판 번호로 바꿔 주세요.

## 1. 만들기 전에 검사하기

먼저 `release.json`의 `version`과 `notes_ko`를 새 판에 맞게 고쳐요. 판 번호는 여기 한 곳에서만 정하고, README · 한자 독음 자료 · ZIP 이름 · `latest.json` · 모드팩 화면이 모두 이 값을 따라가요. 이미 나간 번호는 다시 쓸 수 없어요(빌드가 멈춰요).

화면과 문서에 보이는 이름은 `config/brand.json` 한 곳에서 정해요. 고친 뒤 `python tools/sync_name.py`를 돌리면 모드 창 · 컴패니언 · 폰 안내 · README · 머리 그림이 함께 따라와요.

그다음 저장소 폴더에서 차례로 실행해요. 하나라도 실패하면 멈추고 고쳐요.

```bat
set PYTHONUTF8=1
set PYTHONDONTWRITEBYTECODE=1
python tools/check_batches.py
python tools/audit_consistency.py
python tools/sync_version.py
python tools/sync_name.py
python tools/build_readme_art.py --check
python tools/build_hanja_delta.py --verify
python tools/build_companion_notes.py --check
python tools/check_glyphs.py
python tools/bake_fonts.py --check
python tools/build_faces.py --check
python tools/pixel_fill.py --check
python tools/verify.py
```

컴패니언의 인물 설명과 용어 풀이는 `tools/companion_notes.json`에 적어요. 번역하면서 적은 메모(`glossary.json`의 `note`)는 배포하지 않아요. 인물이나 용어를 더하거나 글을 고쳤으면 `python tools/build_companion_notes.py`를 돌려요.

`pixel_fill.py --check`는 `backups/original`이 있으면 모든 글자를 원작 글꼴과 견줘요. 없으면 채운 기호만 보니, 원본 백업이 있는 작업 폴더에서 돌려요.

창 크기·스크롤바·컴패니언 검색과 실시간 연결은 Windows에서 다음 순서로 확인해요. 창 시험은 사용자 게임을 실행하지 않아요. 브라우저 시험은 Edge와 Playwright를 사용하고, 모드 시험은 Node.js와 가상 게임을 사용해요.

```bat
python -B mods/tests/test_game_window.py
python -B mods/tests/test_window_size.py
python -B mods/tests/test_game_window_ui.py
python -B mods/tests/test_window_size_ui.py
python -B mods/tests/test_pixel_fields_ui.py
python -B mods/tests/test_scrollbars.py
python -B mods/tests/test_companion_search_ui.py
python -B mods/tests/test_live_settings.py
python -B mods/tests/test_live_runtime.py
python -B mods/tests/test_live_ui.py
python -B mods/tests/test_live_roundtrip.py
python -B mods/tests/test_dialogs.py
python -B mods/tests/test_slider_choice.py
python -B mods/tests/test_release_cards_ui.py
```

숫자 칸 검사는 여섯 칸의 1픽셀 증감과 범위, 고대비·터치·좁은 폭·키보드 이동을 확인해요. 실시간 연결 검사는 Edge에서 실제 설정 서버와 모드 코드를 연결하고 게임 쪽 입출력만 모의 처리해요. 두 창 승인, 드래그 중 반영, 저장 거절과 재시도, 편집 충돌과 취소를 대조해요. 실제 게임의 PC 연결과 클릭 위치를 대조하기 전에는 그 부분을 미확인으로 안내해요.

설정 불러오기가 늦을 때 원작과 테마 스킨 모두에서 연결을 확인해요. 게임 안에서는 마우스·키보드·게임패드로 같은 단추를 누를 수 있는지 확인해요. 마지막 검사는 소개 글을 PC와 휴대폰 너비로 열어 갱신 안내와 백업 경고가 잘리지 않는지, 이전 판 안내가 열리고 닫히는지 확인해요.

새로 내려받은 사본(`git clone` · `git worktree`)에는 원본 백업 · 식자 그림 · 용어집이 없어 시험 몇 개가 멈춰요. 글꼴 시험에는 번역에 쓴 글자 목록인 `build/used-chars.txt`도 필요해요. 재료를 갖춘 작업 폴더를 이렇게 알려 주세요.

```bat
set TOUQI_KO_DIR=재료를-갖춘-작업-폴더
python mods/skins/build_skins.py
python mods/skins/test_skins.py
python mods/tests/test_qol.py
python mods/companion/test_companion.py
```

`tools/e2e_*.py`는 `--work-dir 재료를-갖춘-작업-폴더`를 붙여요. `python mods/skins/build_skins.py`는 `test_skins.py`가 확인할 캐시를 만들어요.

README · 폰 안내 · 릴리스 글의 그림은 `tools/build_readme_art.py`가 그려요. 스킨 화면을 바꿔 끼울 때는 `skin-menu.png` · `skin-talk.png` · `skin-choice.png` · `skin-save.png` · `skin-config.png` · `skin-mods.png` 여섯 장(16:9)을 한 폴더에 두고 `python tools/build_readme_art.py --shots 폴더`를 돌려요. 진짜 게임에서 찍은 것만 넣어요(설명에 「게임 화면」이라고 적혀 있어요). 먹 번짐은 `--ink`로 다시 구워요.

이미지 문구를 바꿨다면 먼저 `tools/render_images.py`로 다시 그려 주세요.

## 2. 배포 파일 만들고 설치 시험하기

1. ZIP과 `latest.json`을 만들어요.

```bat
python tools/build_release.py
```

2. 새 ZIP을 가짜 게임 폴더에서 시험해요. 진짜 Steam 폴더는 건드리지 않아요.

```bat
python tools/e2e_install.py --zip 새.zip --old-zip 이전.zip --sandbox 빈폴더
python tools/e2e_mods.py --zip 새.zip --old-zip touqi-ko-patch-v1.2.4.zip --prev-zip touqi-ko-patch-v1.4.2.zip --old-mods 예전-모드팩-폴더 --sandbox 다른-빈폴더
python tools/e2e_edge.py --zip 새.zip --old-zip 이전.zip --legacy-zip touqi-ko-patch-v1.2.4.zip --sandbox 또-다른-빈폴더
```

- `e2e_install.py`와 `e2e_edge.py`의 `--old-zip`에는 바로 전 판을 넣어요. `e2e_edge.py`의 `--legacy-zip`은 옛 스킨 셰이더를 만드는 두 시험에만 쓰는 1.2.4예요.
- `e2e_mods.py`의 `--old-zip`에는 옛 꾸미기가 있는 1.2.4를 넣어요. `--prev-zip`에는 옛 스킨을 옮기는 시험이면 1.4.2를, 두칠 테마를 유지하는 시험이면 1.5.2를 넣어요.

`[ALL PASS]`가 나와야 올려요. 자동 시험은 실제 게임 화면을 대신하지 못하니, 바뀐 화면은 게임에서 직접 봐 주세요.

3. 시험을 마친 ZIP과 그 옆의 `latest.json`으로 소개 글의 용량·SHA-256을 맞춰요. 아래에서 X.Y.Z는 판 번호로 바꾸고 ZIP의 파일 이름은 그대로 둬요. ZIP을 다시 만들면 두 파일을 다시 대조해요.

```bat
python tools/sync_version.py --zip build/release/touqi-ko-patch-vX.Y.Z.zip
python tools/sync_version.py --check --zip build/release/touqi-ko-patch-vX.Y.Z.zip
```

4. 배포 태그를 붙이기 전에 소개 글과 README를 대조해요. 바뀐 스킨 그림은 개인 기록이 없는 시험 사본에서 찍고, README와 게시글 HTML의 내장 그림을 함께 확인해요. 저장 화면에 실제 플레이 기록이 보이면 내보내지 않아요.

## 3. 릴리스에 올리기

1. [새 릴리스](https://github.com/zlgbalrsum/touqi-ko-patch/releases/new)를 열어요.
2. `Choose a tag`에 `vX.Y.Z`를 적고 `Create new tag`를 눌러요. 제목도 `vX.Y.Z`로 적어요.
3. 설명 칸에 아래 글을 붙이고 `X.Y.Z` · 한 줄 요약 · 바뀐 점 · 확인한 것 · ZIP 크기 · SHA-256을 채워요. 이용 문구는 `LICENSE` 첫 두 줄과 맞는지 확인해요. 말투는 「~합니다 · ~해 주십시오」로 맞춰요. 그림은 새 태그의 `docs/readme/`를 보니, 게시하기 전 미리 보기에서는 안 떠요.
4. **`touqi-ko-patch-vX.Y.Z.zip`과 `latest.json` 두 파일을 함께** 끌어다 놓아요. 하나라도 빠지면 자동 업데이트가 안 돼요.
5. `Set as the latest release`가 켜져 있는지 보고 `Publish release`를 눌러요.

```markdown
<p align="center"><picture><source media="(max-width: 600px)" srcset="https://raw.githubusercontent.com/zlgbalrsum/touqi-ko-patch/vX.Y.Z/docs/readme/head-phone.svg"><img src="https://raw.githubusercontent.com/zlgbalrsum/touqi-ko-patch/vX.Y.Z/docs/head.svg" alt="두칠, 비공식 한국어 패치" width="100%"></picture></p>

<p align="center">
<a href="https://github.com/zlgbalrsum/touqi-ko-patch/releases/download/vX.Y.Z/touqi-ko-patch-vX.Y.Z.zip"><img src="https://raw.githubusercontent.com/zlgbalrsum/touqi-ko-patch/vX.Y.Z/docs/readme/button-zip.svg" alt="touqi-ko-patch-vX.Y.Z.zip 받기" width="300"></a>
</p>

<h2 align="center">《두칠(頭七)》<br>비공식 한국어 패치 vX.Y.Z</h2>

<p align="center">이번 판을 한 줄로 적습니다.</p>

`Assets`에서 <b>`touqi-ko-patch-vX.Y.Z.zip`</b> 하나만 받아 주십시오. 한국어 패치와 모드팩이 같이 들어 있습니다. (`latest.json`은 자동 업데이트용이므로 받지 않으셔도 됩니다.)

> **꼭 해야 할 일이 있으면 여기에 적습니다.** 없으면 이 줄을 지웁니다.

<h3><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/zlgbalrsum/touqi-ko-patch/vX.Y.Z/docs/readme/tag-change-dark.svg"><img src="https://raw.githubusercontent.com/zlgbalrsum/touqi-ko-patch/vX.Y.Z/docs/readme/tag-change-light.svg" alt="바뀐 점"></picture></h3>

- 

<details>
<summary><picture><img src="https://raw.githubusercontent.com/zlgbalrsum/touqi-ko-patch/vX.Y.Z/docs/readme/slip-star.svg" alt="펼치기" height="44" align="left"></picture><b>처음 설치하기</b><br clear="left"></summary>

1. 게임을 끄고 ZIP의 압축을 풀어 주십시오. 파이썬은 따로 설치하지 않으셔도 됩니다.
2. `install.bat`을 더블클릭해 주십시오.
3. 모드도 쓰시려면 `모드-설정.bat`을 열어 주십시오. 처음 한 번은 화면 맨 위의 `지금 받기`로 부품(약 70MB)을 받고, 옵션을 고른 뒤 `적용`을 누릅니다.

`Windows의 PC 보호` 창이 뜨면 실행을 멈추고 ZIP의 출처와 아래 SHA-256을 확인해 주십시오. 값이 다르거나 위험 경고가 계속 뜨면 실행하지 마십시오.

</details>

<details>
<summary><picture><img src="https://raw.githubusercontent.com/zlgbalrsum/touqi-ko-patch/vX.Y.Z/docs/readme/slip-star.svg" alt="펼치기" height="44" align="left"></picture><b>이미 쓰고 있다면</b><br clear="left"></summary>

- 쓰던 폴더의 `play.bat`이나 `install.bat`을 실행하시면 업데이트됩니다.
- 모드만 빼고 한국어 패치를 남기시려면 `원복.bat`을 실행하고 `1`을 고릅니다.
- 원본으로 돌아가시려면 `restore.bat`을 실행해 주십시오. 모드도 같이 빠집니다.
- 원본 복구와 업데이트에 쓰는 `backup` 폴더는 지우지 마십시오.

</details>

<h3><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/zlgbalrsum/touqi-ko-patch/vX.Y.Z/docs/readme/tag-check-dark.svg"><img src="https://raw.githubusercontent.com/zlgbalrsum/touqi-ko-patch/vX.Y.Z/docs/readme/tag-check-light.svg" alt="확인한 것과 못 한 것"></picture></h3>

- 확인한 것: 
- 못 한 것: 
- 이상한 곳이 있으면 [깡통 글](https://kkangtong.xyz/posts/179876) 댓글로 알려 주십시오.

| 항목 | 값 |
|---|---|
| Steam | `AppID 3686930` |
| ZIP 크기 | `ZIP의 크기` |
| 기준 빌드 | `26153083` |
| SHA-256 | `ZIP의 SHA-256` |

> 깡통 안에서만 써 줘! 깡통(kkangtong) 안에서는 두칠 한패 수정 · 공유 자유, 언급해 주면 나깡이 기뻐함!
>
> 「두칠 테마 스킨」 디자인은 두칠 테마 깡이 배포해 준 두칠 테마를 바탕으로 만들었음! 두칠 테마 깡 고마워! 혹시 스킨까지 들어 있는 전체 파일을 수정해서 공유할 거라면 두칠 테마 깡한테도 꼭 허락받아 줘!

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/zlgbalrsum/touqi-ko-patch/vX.Y.Z/docs/readme/foot-dark.svg"><img src="https://raw.githubusercontent.com/zlgbalrsum/touqi-ko-patch/vX.Y.Z/docs/readme/foot-light.svg" alt="향에서 피어오르는 연기" width="100%"></picture></p>
```

## 4. 올린 뒤 확인하기

- 릴리스에서 ZIP과 `latest.json`을 새 폴더에 다시 받아요. `python tools/sync_version.py --check --zip 받은폴더/touqi-ko-patch-vX.Y.Z.zip`으로 판 번호, 파일 이름, 용량, 주소, SHA-256과 게시글 표시를 대조해요. 받은 두 파일은 올리기 전 파일과 각각 같은지 확인해요.
- 이전 판 폴더에서 `play.bat`을 실행해 업데이트가 되는지 봐요.

## 주의사항

- **원본 게임 파일은 절대 올리지 마세요.** (`data00~05.bin`, `filemap.bin`, `Touqi.exe`, `config.bin`, `engine.cg`, `msyh.ttc`, `malgun.ttf` 등)
- **개인 작업 폴더나 백업 폴더(`backup/`)는 올리지 마세요.** 매번 `touqi-ko-patch-v*.zip`과 `latest.json` 2개 파일만 릴리스 첨부 파일로 올려요.
- **GitHub 비밀번호와 개인 액세스 토큰(PAT)은 어디에도 적거나 공유하지 마세요.**
