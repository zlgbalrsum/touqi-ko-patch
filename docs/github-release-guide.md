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
python tools/build_hanja_delta.py --verify
python tools/build_companion_notes.py --check
python tools/check_glyphs.py
python tools/bake_fonts.py --check
python tools/pixel_fill.py --check
python tools/verify.py
```

컴패니언의 인물 설명과 용어 풀이는 `tools/companion_notes.json`에 적어요. 번역하면서 적은 메모(`glossary.json`의 `note`)는 배포하지 않아요. 인물이나 용어를 더하거나 글을 고쳤으면 `python tools/build_companion_notes.py`를 돌려요.

`pixel_fill.py --check`는 `backups/original`이 있으면 모든 글자를 원작 글꼴과 견줘요. 없으면 채운 기호만 보니, 원본 백업이 있는 작업 폴더에서 돌려요.

새로 내려받은 사본(`git clone` · `git worktree`)에는 원본 백업 · 식자 그림 · 용어집이 없어 시험 몇 개가 멈춰요. 재료를 갖춘 작업 폴더를 이렇게 알려 주세요.

```bat
set TOUQI_KO_DIR=재료를-갖춘-작업-폴더
python mods/skins/build_skins.py --qa
python mods/skins/test_skins.py
python mods/tests/test_qol.py
python mods/companion/test_companion.py
```

`tools/e2e_*.py`는 `--work-dir 재료를-갖춘-작업-폴더`를 붙여요. `python mods/skins/build_skins.py --qa`는 `test_skins.py`가 보는 견본 그림을 만들어요.

이미지 문구를 바꿨다면 먼저 `tools/render_images.py`로 다시 그려 주세요.

## 2. 배포 파일 만들고 설치 시험하기

1. ZIP과 `latest.json`을 만들어요.

```bat
python tools/build_release.py
```

2. 새 ZIP을 가짜 게임 폴더에서 시험해요. 진짜 Steam 폴더는 건드리지 않아요.

```bat
python tools/e2e_install.py --zip 새.zip --old-zip 이전.zip --sandbox 빈폴더
python tools/e2e_mods.py --zip 새.zip --old-zip touqi-ko-patch-v1.2.4.zip --old-mods 예전-모드팩-폴더 --sandbox 다른-빈폴더
python tools/e2e_edge.py --zip 새.zip --old-zip 이전.zip --sandbox 또-다른-빈폴더
```

`[ALL PASS]`가 나와야 올려요. 자동 시험은 실제 게임 화면을 대신하지 못하니, 바뀐 화면은 게임에서 직접 봐 주세요.

## 3. 릴리스에 올리기

1. [새 릴리스](https://github.com/zlgbalrsum/touqi-ko-patch/releases/new)를 열어요.
2. `Choose a tag`에 `vX.Y.Z`를 적고 `Create new tag`를 눌러요. 제목도 `vX.Y.Z`로 적어요.
3. 설명 칸에 아래 글을 붙이고 바뀐 점을 채워요.
4. **`touqi-ko-patch-vX.Y.Z.zip`과 `latest.json` 두 파일을 함께** 끌어다 놓아요. 하나라도 빠지면 자동 업데이트가 안 돼요.
5. `Set as the latest release`가 켜져 있는지 보고 `Publish release`를 눌러요.

```markdown
## 《두칠(頭七)》 비공식 한국어 패치 vX.Y.Z

Steam 정품 《頭七》(기준 빌드 `26153083`)용이에요. 원작 파일과 전체 대사 원문은 들어 있지 않아요.

### 바뀐 점
- 

### 설치
1. 게임을 끄고 `touqi-ko-patch-vX.Y.Z.zip`의 압축을 풀어요. (`latest.json`은 받지 않아도 돼요.)
2. `install.bat`을 더블클릭해요. 파이썬은 따로 깔지 않아도 돼요.

이미 쓰고 있다면 기존 폴더의 `install.bat`이나 `play.bat`을 실행하면 업데이트돼요. 원본으로 돌아가려면 `restore.bat`을 실행해요.
```

## 4. 올린 뒤 확인하기

- `python tools/sync_version.py --zip 올린.zip`으로 `docs/`의 게시글 HTML에 용량·SHA-256을 맞춰 넣고, 이미지 장수가 바뀌었으면 README와 함께 고쳐요.
- 이전 판 폴더에서 `play.bat`을 실행해 업데이트가 되는지 봐요.

## 주의사항

- **원본 게임 파일은 절대 올리지 마세요.** (`data00~05.bin`, `filemap.bin`, `Touqi.exe`, `config.bin`, `engine.cg`, `msyh.ttc`, `malgun.ttf` 등)
- **개인 작업 폴더나 백업 폴더(`backup/`)는 올리지 마세요.** 매번 `touqi-ko-patch-v*.zip`과 `latest.json` 2개 파일만 릴리스 첨부 파일로 올려요.
- **GitHub 비밀번호와 개인 액세스 토큰(PAT)은 어디에도 적거나 공유하지 마세요.**
