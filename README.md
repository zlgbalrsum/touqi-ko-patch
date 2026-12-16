# 《두칠(頭七)》 비공식 한국어 팬 패치

Steam 정품 **《頭七》**(`AppID: 3686930`, 기준 빌드: `buildid 26153083`)용 비공식 한국어 팬 패치입니다.  
이 저장소와 배포 파일에는 원작 게임의 원본 리소스 파일이나 원문 대사가 포함되어 있지 않습니다.

## 다운로드

최신 버전은 아래 Releases 페이지에서 내려받을 수 있습니다.

- 최신 릴리스: https://github.com/zlgbalrsum/touqi-ko-patch/releases/latest
- `Assets` 항목에서 **`touqi-ko-patch-v1.0.0.zip`**을 내려받아 주세요.
  - 함께 올라가 있는 `latest.json`은 자동 업데이트 확인용 파일이므로 직접 내려받지 않아도 됩니다.

## 포함 내용

- **전체 텍스트 번역 (380/380 배치, 100.00%)**
  - 고유 줄 `53,285/53,285`, 한자 `925,964/925,964`
  - **본편 및 권한 해제형 DLC 《頭七-樱桃小姐》(3장 하)** 포함
  - 해당 DLC는 Steam 속성 -> DLC 탭에서 별도 다운로드 없이 본편 `buildid 26153083` 데이터에 함께 포함된 형태이며, 단일 패치 ZIP으로 함께 적용됩니다.
  - 본 패치는 Steam DLC 구매·잠금·인증 확인을 일절 변경하지 않으며, DLC를 정식 구매한 계정에서만 해금됩니다.
  - 3장(하)은 연재 중이므로 추후 Steam 업데이트로 새 에피소드가 추가되면 패치 업데이트가 필요합니다.
- **이미지 한글화 918장 (매니페스트 920건)**
  - UI·추리·단서·엔딩 이미지 한글화
  - 생성형 AI 이미지 **0장**, 전부 무료 재배포 가능 오픈소스 폰트(`SIL OFL 1.1`)로 제작·식자했습니다.
- **한국어 비트맵 폰트**
  - 본편·화자 사용 문자 기준 누락 **0자** (`$26`, `$18` 픽셀 폰트)
- **엔진 공용 시스템 UI 73곳 한글화**
  - 이어보기·확인·취소·저장완료·상점 등 공용 팝업 및 안내 문구를 원본 파일·키 미포함 동일 바이트 델타 방식으로 적용합니다.
  - 팝업 본문 한글 표시를 위해 로컬 게임 폴더에 기본 설치된 `Asset/font/malgun.ttf`를 복제해 `Asset/font/msyh.ttc`에 적용합니다(배포 ZIP에 폰트 파일 미포함, 백업·원복 포함).
- **자동 업데이트 및 안전 원복**
  - `install.bat` 재실행 시 최신 버전을 확인하고 SHA-256 무결성을 검증한 뒤 업데이트합니다.

## 사전 준비

- Steam **《頭七》** 정품 구매 및 설치 (`buildid 26153083`)
- Windows용 **Python 3.10 이상** (https://www.python.org/downloads/)
  - 설치 시 `Add python.exe to PATH` 옵션을 체크하는 것을 권장합니다.
- 패치를 설치하거나 복구하기 전에 게임(`Touqi.exe`)을 완전히 종료해 주세요.

## 설치 방법

1. `touqi-ko-patch-v1.0.0.zip`을 원하는 폴더에 압축 해제합니다.
2. 압축을 푼 폴더에서 **`install.bat`**을 더블클릭합니다.
   - 터미널에서 직접 실행할 수도 있습니다: `python -B scripts/install.py`
   - 최초 실행 시 패치 폴더 안의 `backup/` 폴더에 원본 파일이 자동 백업됩니다.
   - 패치 폴더의 `backup/`은 원복과 추후 업데이트에 사용되므로 임의로 삭제하지 마세요.
3. Steam 설치 경로를 자동으로 찾지 못하면 터미널에서 `--game-dir` 옵션으로 게임 폴더를 직접 지정하세요.
   ```bat
   python -B scripts/install.py --game-dir "C:\Program Files (x86)\Steam\steamapps\common\頭七"
   ```
4. 실제 파일을 바꾸기 전에 검사만 먼저 실행하려면 터미널에서 `--dry-run` 옵션을 붙이세요.

## 자동 업데이트 방법

- 새 버전이 공개되면 기존 패치 폴더의 **`install.bat`**을 다시 더블클릭하세요.
- `https://github.com/zlgbalrsum/touqi-ko-patch`에서 최신 `latest.json`을 확인하고, 새 ZIP의 `SHA-256` 무결성을 검증한 뒤 `updates/` 아래에 내려받아 적용합니다.
- 인터넷에 연결되지 않은 환경에서는 업데이트 확인을 자동으로 건너뛰고 현재 로컬 버전으로 진행합니다.
- 업데이트 확인을 건너뛰려면 아래 명령을 실행하세요.
  ```bat
  install.bat --no-update
  ```
- 기존 `backup/` 폴더의 원본 파일은 업데이트 후에도 그대로 유지됩니다.

## 원본 복구(원복) 방법

- 패치 폴더의 **`restore.bat`**을 더블클릭합니다.
  - 터미널 실행: `python -B scripts/install.py --restore`
- 또는 Steam 라이브러리에서 게임 우클릭 -> `속성` -> `설치된 파일` -> `게임 파일 무결성 검사`로도 원본으로 되돌릴 수 있습니다.

## 주의사항 및 원작 보존·미확인 항목

- 게임 업데이트로 원본 파일의 `SHA-256`이 달라지면 안전을 위해 설치가 자동으로 중단됩니다.
- 엔진 UI(`engine.cg`) 버전이 다른 경우에도 안전하게 중단되며, `--force-version` 사용 시 엔진 UI 패치만 건너뛰고 설치할 수 있습니다.
- **원작 그대로 유지되는 항목**
  - 판독 불가한 반전 벽면 낙서 1장(`handwritten_wall`), 초소형 탐색 소품 2장, 비표준 파일 헤더 원본 PNG 2장
  - 타이틀 원작 로고(`頭七`) 및 일부 배경 장식
- **실게임 화면 확인 완료 항목**
  - 하얀 이어보기 팝업(본문·버튼), 표지·메뉴·대사기록(`EastSeaDokdo` 붓글씨)
  - 저장/불러오기(`$18`·`뒤로` 버튼), 설정, 상점(`보유`·`0원`·`1원`) 및 상품 상세 팝업(`가격 :`·2줄 설명)
  - 시작 선택지, 포럼 홈·회원가입, 이름·별명 입력 창, 사원증(동적 텍스트·한글 도장)
  - 쪽지(`뒤로`·`답장`) 및 2~4줄 채팅 말풍선·스크롤, 2줄 픽셀 대사창(`$26`), `engine.log` 오류 0건
- **실게임 화면 미확인 항목**
  - 하단 테두리 대사창(`TalkWin`) 3줄 이상 세로 여백·장문 자동 줄바꿈
  - 포럼 개별 게시글 내부, 괴담·특전 등 하위 메뉴 일부
  - `Dress.bin`·`Welfare.bin` 보조 템플릿
  - 후반부 및 DLC 구간 전수 실제 화면 확인

## 라이선스 및 저작권

- 본 패치는 비공식 팬 패치이며, 원작 게임의 모든 권리는 원저작자 및 유통사에 있습니다.
- 이 배포본에는 원작 게임의 원본 리소스 파일이나 원문 대사가 포함되어 있지 않습니다.
- 본 패치에 사용된 폰트는 **SIL Open Font License 1.1 (`SIL OFL 1.1`)** 기반 오픈소스 폰트입니다. 각 폰트의 전문 라이선스 8종은 압축 파일 안의 `licenses/` 폴더에 함께 포함되어 있습니다.
  - `licenses/fusion-pixel/OFL.txt` (Fusion Pixel)
  - `licenses/ark-pixel/OFL.txt` (Ark Pixel)
  - `licenses/boutique-bitmap-9x9/OFL.txt` (BoutiqueBitmap9x9)
  - `licenses/cubic-11/OFL.txt` (Cubic 11)
  - `licenses/east-sea-dokdo/OFL.txt` (East Sea Dokdo)
  - `licenses/galmuri/LICENSE.txt` (Galmuri)
  - `licenses/noto-sans-kr/OFL.txt` (Noto Sans KR)
  - `licenses/song-myung/OFL.txt` (Song Myung)
