<p align="center">
<picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/banner-dark.png"><img src="docs/readme/banner-light.png" alt="서봉잡지사 · 두칠 포럼 — 《두칠(頭七)》 비공식 한국어 패치. 간섭하지 않고, 처리하지 않고, 오직 원문만 그대로 옮겨 기록했습니다." width="100%"></picture>
</p>

<h1 align="center">《두칠(頭七)》 비공식 한국어 패치</h1>

Steam 정품 **《頭七》**(AppID `3686930` · 기준 빌드 `26153083`)을 한국어로 즐기게 해 주는 팬 패치입니다. 본편과 DLC 《頭七-樱桃小姐》(3장 하)를 한 번에 번역합니다. 화면을 화사하게 꾸미고 공포 연출을 줄이는 **모드팩**도 같은 파일에 들어 있습니다. 모드는 쓰고 싶을 때만 켜면 됩니다.

<p align="center">
<a href="https://github.com/zlgbalrsum/touqi-ko-patch/releases/latest"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/button-download-dark.png"><img src="docs/readme/button-download-light.png" alt="최신 패치 받기" width="156"></picture></a>
&nbsp;
<a href="docs/play-on-phone.md"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/button-phone-dark.png"><img src="docs/readme/button-phone-light.png" alt="폰으로 하기" width="136"></picture></a>
</p>

<p align="center">
<a href="https://github.com/zlgbalrsum/touqi-ko-patch/releases/latest"><img src="https://img.shields.io/github/v/release/zlgbalrsum/touqi-ko-patch?label=%EC%B5%9C%EC%8B%A0%20%ED%8C%90&style=flat-square&labelColor=3A1412&color=9B2A1F" alt="최신 판"></a>
<img src="https://img.shields.io/badge/Steam-3686930-9B2A1F?style=flat-square&labelColor=3A1412&color=9B2A1F" alt="Steam AppID 3686930">
<img src="https://img.shields.io/badge/Python-ZIP%EC%97%90%20%ED%8F%AC%ED%95%A8-9B2A1F?style=flat-square&labelColor=3A1412&color=9B2A1F" alt="Python 은 ZIP 에 포함">
</p>

<p align="center">
<a href="#01-개요"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/tab-01-dark.png"><img src="docs/readme/tab-01-light.png" alt="01 개요" width="102"></picture></a>
<a href="#02-설치"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/tab-02-dark.png"><img src="docs/readme/tab-02-light.png" alt="02 설치" width="102"></picture></a>
<a href="#03-모드"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/tab-03-dark.png"><img src="docs/readme/tab-03-light.png" alt="03 모드" width="102"></picture></a>
<a href="#04-갱신--원복"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/tab-04-dark.png"><img src="docs/readme/tab-04-light.png" alt="04 갱신 · 원복" width="102"></picture></a>
<a href="#05-수칙--qa"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/tab-05-dark.png"><img src="docs/readme/tab-05-light.png" alt="05 수칙 · Q&A" width="102"></picture></a>
<a href="#06-이용-안내"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/tab-06-dark.png"><img src="docs/readme/tab-06-light.png" alt="06 이용 안내" width="102"></picture></a>
</p>

- **받을 파일** — `Assets`에서 `touqi-ko-patch-v1.3.0.zip` 하나만 받아 주십시오. (`latest.json`은 자동 업데이트용입니다.)
- **폰으로 하기** — 무료 앱 Steam Link로 누워서 폰으로 합니다. 받는 곳과 누를 순서를 그림으로 정리했습니다. 패치 폴더의 <b>`폰으로-하기.bat`</b>을 누르면 인터넷 없이도 열립니다.

## 01 개요

| 텍스트 | 이미지 | 한글 폰트 | 시스템 창 |
|:---:|:---:|:---:|:---:|
| 53,285줄 · 100% | 955장 | 누락 0자 | 73곳 |

- **DLC** — 게임 데이터에 이미 들어 있는 잠금 해제형이라 이 패치 하나로 같이 번역됩니다. 구매·잠금·인증은 건드리지 않아서 정식으로 산 계정에서만 열립니다. 3장(하)은 연재 중이라 새 이야기가 추가되면 패치도 새로 필요합니다.
- **원작 그대로 둔 것** — 타이틀 로고(`頭七`)와 일부 배경 장식, 읽을 수 없는 벽 낙서 1장, 아주 작은 소품 2장, 헤더가 특이한 PNG 2장입니다.
- **실제 화면으로 확인한 곳** — 타이틀·메뉴·대사 기록·저장/불러오기·설정·상점, 포럼 홈·가입·이름 입력, 사원증, 쪽지, 두세 줄 대사창, 모드 설정 화면, 공주풍과 밤 판입니다.
- **아직 실제 화면으로 못 본 곳** — 네 줄 대사, 눈 편한 판 · 햇살 · 파스텔의 v1.3.0 그림, v1.2.2에서 고친 긴 해설과 초상 눈 그림, 두 줄에도 안 들어가는 아주 긴 해설 71개, 포럼 개별 글, 괴담·특전 하위 메뉴 일부, 후반부와 DLC 전체입니다. 이상한 곳을 보면 [깡통 글](https://kkangtong.xyz/posts/179876) 댓글로 알려 주십시오.

## 02 설치

**준비물** — Steam 정품 《頭七》뿐입니다. 파이썬은 ZIP 안에 함께 들어 있어서 따로 설치하지 않아도 됩니다.

1. 게임을 완전히 종료해 주십시오.
2. ZIP을 원하는 폴더에 **압축을 풀어 주십시오**. 압축 파일 안에서 바로 실행하지 마십시오.
3. <b>`install.bat`</b>을 더블클릭하고 인물 이름 표기를 골라 주십시오. (`모드-설정.bat`을 열어 **설치** 갈래에서 누르셔도 똑같습니다.)
4. 설치가 끝나면 Steam에서 게임을 켜시면 됩니다.

> 패치 폴더 안의 `backup/`에는 원본 파일이 들어 있습니다. 되돌리기와 업데이트에 쓰이니 지우지 마십시오.

### 인물 이름 표기

| 선택 | 예 | 설명 |
|---|---|---|
| 1. 한국 한자 독음 (기본) | 막승위 · 방빈아 | 한자를 한국식으로 읽습니다 |
| 2. 중국어 발음 | 모청웨이 · 팡핑얼 | 중국어 소리에 가깝게 적습니다 |

`install.bat`을 다시 실행하면 언제든 바꿀 수 있고, 자동 업데이트를 해도 고른 표기는 그대로입니다.

## 03 모드

한국어 패치를 설치한 뒤에 쓸 수 있습니다. 켜지 않으면 게임은 한국어 패치만 깐 상태 그대로입니다.

1. 게임을 완전히 끄고 <b>`모드-설정.bat`</b>을 더블클릭합니다.
2. 브라우저에 설정 화면이 열립니다. 처음 한 번은 맨 위의 **지금 받기**를 눌러 필요한 부품(약 70MB)을 받습니다.
3. 옵션을 고르고 **적용**을 누릅니다. 처음에는 그림을 내 PC에서 만드느라 몇 분 걸립니다.

<p align="center"><img src="docs/readme/screen-mods.webp" alt="모드 창의 스킨 고르기 화면. 스킨 여섯 가지를 카드로 고릅니다." width="100%"></p>
<p align="center"><sub><code>모드-설정.bat</code>을 켠 화면입니다. 카드 안 그림은 스킨 색을 보여 주는 견본입니다.</sub></p>

| 모드 | 하는 일 |
|---|---|
| 눈 편한 판 · 밤 판 | 쨍한 붉은 바탕과 점무늬를 가라앉히고 글자를 또렷하게 합니다. 밤 판은 더 어둡습니다 |
| 테마 3종 | 대화창·메뉴·포럼을 공주풍 · 햇살 · 파스텔로 바꿉니다 |
| 글꼴 · 글자 | 한글 글꼴 여덟 벌과 굵기 · 크기 · 글자 색 · 자간 · 줄 간격 · 그림자를 게임 안에서 고릅니다 |
| 화면 색 | 어둡게 · 노란 기 · 번쩍임 옅게 · 움직임 줄이기를 조절합니다 |
| 공포 완화 | 화면 흔들림 · 번쩍임 · 무서운 소리를 줄입니다 |
| 눈알을 스킨 색으로 | 눈알 그림의 모양과 깜빡임은 원작 그대로 두고 색만 고른 스킨에 맞춥니다. 원작 스킨은 원작 눈알 그대로입니다 |
| 편의 기능 | 제한 시간 늘리기 · 위험한 선택지 `[신중]` 표시 · 오장 퍼즐 이동 9회 · 본문 글꼴 4종(폰으로 볼 때 쓰는 굵고 큰 글꼴 포함) |

<details>
<summary><b>모드를 켜기 전에 알아 둘 것</b></summary>
<br>

눈 편한 판 · 밤 판의 그림은 배포 파일에 넣지 않고 내 PC에서 만듭니다. 처음 한 번 판마다 10~20초쯤 걸리고, 모드 그림을 다 합치면 디스크를 수백 MB 씁니다.

한국어 패치만 깔아도 게임 안 메뉴에 **`[모드 설정]`** 버튼이 생깁니다. 처음 값은 원작 그대로이고, 게임을 끄지 않고 대부분의 옵션을 바꿀 수 있습니다. 스킨처럼 그림이 필요한 것은 `모드-설정.bat`에서 적용을 한 번 해야 고를 수 있습니다. 버튼이 필요 없으면 `install.bat --no-mod-menu`로 설치합니다. 세이브 파일은 건드리지 않습니다.

v1.2.4까지 있던 리본 · 표정 스티커 · 마스코트 · 꽃잎은 뺐습니다. 켜 두고 쓰던 분도 `install.bat`을 다시 누르면 게임 폴더에 남은 그림까지 알아서 지우고 원작 그림으로 돌아옵니다. 공주풍 · 햇살 · 파스텔 스킨의 대화 창 리본도 뺐습니다 — 이 스킨을 쓰던 분은 `모드-설정.bat`에서 적용을 한 번 눌러 주십시오.

<b>`컴패니언-열기.bat`</b>을 더블클릭하면 포럼 글 · 스토리 분기 · 엔딩과 CG 도감 · 인물 이름을 브라우저에서 볼 수 있습니다. 내 PC 안에서만 열리고, 스포일러는 가려 둡니다. 인물 설명과 용어 풀이 148개는 스포일러가 있어서 처음에는 꺼 두었습니다. 보고 싶으면 `보기 설정`에서 켭니다.

</details>

> **예전 모드팩(`touqi-mods`)을 따로 받아 쓰던 분** — 그 폴더를 새 패치 폴더 **옆에 그대로 둔 채** `install.bat`을 실행해 주십시오. 원본 백업과 골라 둔 옵션을 이어받습니다. 그다음 `모드-설정.bat`에서 적용을 한 번 누르면 끝입니다. 옛 폴더는 그 뒤에 지워도 됩니다.

## 04 갱신 · 원복

| 하고 싶은 일 | 방법 |
|---|---|
| 업데이트를 확인하고 바로 게임 켜기 | **`play.bat`** 더블클릭 |
| 업데이트만 하기 | **`install.bat`** 다시 더블클릭 |
| 모드만 빼고 한국어 패치는 남기기 | **`원복.bat`** → `1` |
| 원본으로 되돌리기 | **`restore.bat`** 더블클릭 (모드도 같이 빠집니다) |

새 판은 SHA-256을 확인한 뒤에만 적용합니다. 인터넷이 없으면 업데이트 확인을 건너뛰고 지금 판으로 진행합니다. 새 판을 깔아도 게임 안에서 고른 모드 옵션은 이어집니다. `모드-설정.bat`에서 고른 글꼴은 적용을 다시 눌러야 돌아옵니다. Steam에서 `속성 → 설치된 파일 → 게임 파일 무결성 검사`를 해도 원본으로 돌아갑니다.

## 05 수칙 · Q&A

증상을 누르면 해결 방법이 펼쳐집니다.

<details>
<summary><b>Q1 · <code>Windows의 PC 보호</code> 창이 뜹니다</b></summary>
<br>

`추가 정보` → `실행`을 누릅니다

</details>

<details>
<summary><b>Q2 · 함께 든 파이썬을 열지 못했다고 나옵니다</b></summary>
<br>

`python` 폴더가 지워졌거나 백신이 막은 것입니다. ZIP을 새 폴더에 다시 풀고, 백신이 막았다면 그 폴더를 허용해 주십시오

</details>

<details>
<summary><b>Q3 · 게임 폴더를 못 찾습니다</b></summary>
<br>

아래 `--game-dir` 명령으로 폴더를 알려 줍니다

</details>

<details>
<summary><b>Q4 · 게임이 업데이트됐다며 멈춥니다</b></summary>
<br>

원본을 지키려고 멈춘 것입니다. 새 패치가 나온 뒤 Steam의 `게임 파일 무결성 검사`를 하고 `install.bat`을 다시 눌러 주십시오. 예전 백업은 `backup-빌드번호` 폴더로 알아서 옮깁니다

</details>

<details>
<summary><b>Q5 · 다른 작업이 진행 중이라고 나옵니다</b></summary>
<br>

설치 창이나 모드 설정 창이 하나 더 떠 있습니다. 그 일이 끝난 뒤 다시 실행해 주십시오

</details>

<details>
<summary><b>Q6 · 설치하다 창을 닫았거나 컴퓨터가 꺼졌습니다</b></summary>
<br>

`install.bat`이나 `play.bat`을 다시 누르면 끊긴 것을 알아채고 다시 설치합니다

</details>

<details>
<summary><b>Q7 · 되돌리기가 게임이 업데이트됐다며 멈춥니다</b></summary>
<br>

옛 파일로 새 게임을 덮지 않으려는 것입니다. Steam의 `게임 파일 무결성 검사`를 해 주십시오

</details>

<details>
<summary><b>Q8 · 모드 설정 화면에 부품이 없다고 나옵니다</b></summary>
<br>

화면 맨 위의 **지금 받기**를 눌러 주십시오(인터넷 연결 필요). 처음 한 번만 받으면 됩니다

</details>

<details>
<summary><b>Q9 · <code>updates</code> 폴더를 지웠습니다</b></summary>
<br>

되돌리기(`restore.bat`)는 그대로 됩니다. 모드까지 다시 쓰려면 `install.bat`을 눌러 주십시오. 같은 판을 다시 받습니다

</details>

<details>
<summary><b>Q10 · <code>data00.bin 이 원본이 아닌데</code>라며 멈춥니다</b></summary>
<br>

예전 모드팩(`touqi-mods`) 폴더를 패치 폴더 옆에 두고 다시 실행합니다. 이미 지웠다면 Steam의 `게임 파일 무결성 검사`를 한 뒤 다시 실행합니다

</details>

게임 폴더는 Steam의 `속성 → 설치된 파일 → 찾아보기`로 열 수 있습니다(`Touqi.exe`가 있는 폴더).

<details>
<summary><b>명령줄 옵션</b></summary>
<br>

압축을 푼 폴더의 주소창에 `cmd`를 치고 Enter를 누른 뒤 `install.bat` 뒤에 옵션을 붙여 실행합니다.

```bat
install.bat --game-dir "C:\Program Files (x86)\Steam\steamapps\common\頭七"
```

| 옵션 | 하는 일 |
|---|---|
| `--game-dir "폴더"` | 게임 폴더를 직접 지정합니다 |
| `--dry-run` | 파일을 바꾸지 않고 검사만 합니다 |
| `--no-update` | 업데이트 확인을 건너뜁니다 |
| `--update-only` | 업데이트가 필요할 때만 적용합니다 |
| `--restore` | 원본으로 되돌립니다 |
| `--force-version` | 엔진·글꼴·셰이더가 다를 때 그 부분만 빼고 설치합니다. 다른 게임 빌드의 백업은 이 옵션으로도 쓰지 않습니다 |

</details>

## 바뀐 점

**v1.3.0**
- 모드 창을 새로 만들었습니다. 설치 · 부품 받기 · 모드 · 되돌리기 · 컴패니언 열기를 한 창에서 합니다. 색은 주사 · 지전 금빛 · 이끼 초록과 낮밤 가운데 고릅니다.
- 파이썬을 ZIP에 함께 넣었습니다. 따로 설치하지 않아도 됩니다.
- 모드만 빼도 게임 안 `[모드 설정]`이 남습니다.
- 원작으로 되돌린 뒤 `play.bat`을 누르면 원작 그대로 켤지, 다시 깔지 먼저 묻습니다.
- 되돌리다 파일이 막히면 누르기 전 상태로 돌아갑니다. 도중에 끊기면 다음에 알려 주고 `고치기` 한 번으로 맞춥니다.
- 게임이 새 판으로 바뀌면 지금 상태와 할 일을 보여 줍니다.
- 컴패니언에 인물 설명과 용어 풀이 148개를 넣었습니다. 스포일러가 있어서 처음에는 꺼 두었고, 켤 때 한 번 더 묻습니다.
- 대사가 인물 그림에 가려 읽기 힘들던 자리를 옆 빈자리로 옮겼습니다. 대사 기록에서 줄이 바뀌던 자리의 띄어쓰기도 빠지지 않습니다.
- 저장 칸의 장소 이름이 한국어로 나옵니다.
- 스킨을 고쳤습니다. 저장 화면 제목의 얼룩, 공주풍 · 햇살 · 파스텔의 이름표 자리와 글자 견본, 게임을 켠 채 스킨을 바꿀 때 남던 옛 색입니다. 스킨을 쓰던 분은 `모드-설정.bat`에서 적용을 한 번 눌러 주십시오.
- 새 판을 덮어 깔아도 모드 창에 쓰던 모드가 켜진 채로 보입니다.

**v1.2.6**
- `무서운 눈알 바꾸기`가 `눈알을 스킨 색으로`로 바뀌었습니다. 장미 그림을 빼고, 원작 눈알의 모양과 깜빡임은 그대로 둔 채 색만 스킨에 맞춥니다. 눈 편한 판과 밤 판에도 먹고, 원작 스킨은 원작 눈알 그대로입니다.
- 전에 켜 둔 분은 켜진 채로 이어집니다. 새 그림은 `모드-설정.bat`에서 적용을 한 번 누르면 깔리고, 그전까지는 원작 눈알이 나옵니다. 옛 장미 그림은 저절로 지워집니다.
- 메뉴와 포럼 홈의 꽃 캐릭터, `내 정보`의 머리 그림 바탕도 스킨 색을 따라갑니다.
- 어두운 스킨에서 대화 창 머리 그림의 귀 · 눈 · 코 · 입이 바탕에 묻히던 것을 고쳤습니다.

<details>
<summary><b>이전 판 — v1.2.5부터 v1.0.1까지</b></summary>
<br>

**v1.2.5**
- 눈 편한 판과 밤 판을 더했습니다. 쨍한 붉은 바탕과 점무늬를 가라앉히고 글자를 또렷하게 합니다.
- 게임 안 `[모드 설정]` 창을 새로 짰습니다. 키보드와 게임패드로도 움직이고, 고른 모습을 `내 판` 세 칸에 담아 둡니다.
- 한글 글꼴 여덟 벌과 굵기 · 크기 · 글자 색 · 자간 · 줄 간격, 대화 창 진하기, 화면 어둡게 · 노란 기를 게임 안에서 고릅니다.
- 리본 · 표정 스티커 · 마스코트 · 꽃잎과 스킨 대화 창의 리본을 뺐습니다. 공주풍 · 햇살 · 파스텔 스킨을 쓰던 분은 `모드-설정.bat`에서 적용을 한 번 눌러 주십시오.
- 공주풍 · 햇살 · 파스텔 스킨이 저장 칸 · 저장과 상점의 쪽 넘김 화살표 · 쪽지 틀까지 바꿉니다. 게임 안에서 스킨을 바꾸면 대화 창의 얼굴 테두리도 바로 따라 바뀝니다.
- 도트 글꼴에 없던 기호 92자를 무료 글꼴로 다시 구웠습니다.
- `폰으로-하기.bat`을 넣었습니다. 폰으로 하는 방법을 그림으로 보여 줍니다.
- 설치 스크립트를 명령줄에서 바로 돌릴 때 한글 창에서 멈추던 것을 고쳤습니다.

**v1.2.4**
- 모드에 필요한 부품을 `모드-설정.bat`이 물어보고 알아서 받습니다. 터미널에 명령을 적지 않아도 됩니다.
- 자동 업데이트로 받은 `updates` 폴더를 지워도 `restore.bat`으로 되돌리고 `install.bat`으로 다시 받을 수 있습니다.
- 게임 업데이트가 일부 파일만 바꾼 뒤에도 원본으로 끝까지 되돌립니다.
- 모드 설정에서 고른 이름 표기가 자동 업데이트와 `원복.bat` 뒤에도 그대로입니다.
- `원복.bat` 1번이 게임 폴더에 풀어 둔 모드 그림(약 370MB)과 모드 설정도 같이 지웁니다.
- 설치나 모드 적용이 도중에 끊기며 남긴 임시 파일(한 번에 약 350MB)을 다음 실행 때 치웁니다.
- 압축을 안 풀고 실행했을 때와 설정 화면의 연결이 끊겼을 때 무엇을 하면 되는지 알려 줍니다.

**v1.2.3**
- 자동 업데이트로 올라온 폴더에서도 설치가 도중에 끊긴 뒤 `play.bat`을 누르면 알아채고 다시 설치합니다. v1.2.2에서는 ZIP을 새로 푼 폴더에서만 됐습니다.

**v1.2.2**
- 설치·모드 적용·되돌리기가 도중에 끊겨도 다음에 `play.bat`이나 `install.bat`을 누르면 알아채고 다시 설치합니다.
- 설치 창과 모드 창이 같이 떠도 게임 파일은 한 번에 하나만 바꿉니다.
- 게임이 업데이트되면 옛 백업을 옆으로 옮겨 두고 새로 백업합니다. 옛 게임의 파일로 새 게임을 덮지 않습니다.
- 되돌리기는 전부 되돌릴 수 있는지 먼저 확인하고, 모자란 것이 있으면 아무것도 바꾸지 않고 알려 줍니다.
- 긴 해설의 첫 줄이 검은 띠 밖으로 나가 배경과 겹치던 곳 2,558개를 두 줄로 맞췄습니다.
- 모드의 `공포 눈알 바꾸기`가 대화창 초상과 메뉴의 눈 그림에도 먹습니다.

**v1.2.1**
- 모드에 필요한 부품이 없으면 화면에 설치 방법을 알려 줍니다.
- 예전 모드팩 폴더의 이름을 바꿨거나 패치 폴더 안에 두었어도 찾아서 이어받습니다.
- 업데이트할 때마다 쌓이던 옛 판 폴더를 정리하고 최근 한 벌만 남깁니다.

**v1.2.0**
- 따로 받던 모드팩을 이 패치 안으로 합쳤습니다. 이제 파일 하나만 받으면 됩니다.
- 그림 속 인물 이름도 고른 표기(한자 독음 · 중국어 발음)를 따릅니다. 모드를 켜도 같습니다.
- 엔딩 이름 그림과 이름 오타, 대사 줄바꿈을 다듬었습니다.
- 게임이 업데이트된 뒤에는 옛 파일로 되돌리지 않고 멈춰서 알려 줍니다.
- 설치하다 실패해도 옛 파일과 새 파일이 섞이지 않습니다. 새 폴더에 풀어도 옆에 있는 예전 백업을 찾아 이어받습니다.

**v1.1.2**
- 밝은 26px 글자에 검정 외곽선을 넣는 셰이더를 기본으로 넣었습니다. 예전 선택 스크립트 [outline.py](./outline.py)는 v1.1.1 사용자를 위해 남겨 뒀습니다.
- 이미지 36장을 더 번역해 모두 955장이 됐습니다.
- 족보·주사위 경로 변수 93건, 문서 하단 잘림 4건, 한자 독음에 섞인 중국어 발음 306건을 고쳤습니다.

**v1.1.1**
- 설치 중 실패하면 되돌리고, 게임이 켜져 있으면 미리 알려 줍니다.
- 업데이트 파일 검사를 강화하고 한자 독음 조사 32줄을 더 고쳤습니다.

**v1.1.0**
- 인물 이름 표기(한자 독음·중국어 발음)를 고를 수 있습니다.

**v1.0.1**
- 긴 대사의 자동 줄바꿈과 위치를 고치고, `play.bat`을 넣었습니다.
- `괴담` 하위 메뉴의 `뒤로` 버튼이 다시 눌립니다.

</details>

<details>
<summary><b>직접 빌드하기</b></summary>
<br>

원작 파일은 저장소에 없으니 정품 게임에서 직접 추출해야 합니다. 판 번호는 `release.json` 한 곳에서 정합니다. 모드팩 코드는 [`mods/`](mods)에 있습니다. 파일 형식은 [docs/format.md](docs/format.md), 배포 순서는 [docs/github-release-guide.md](docs/github-release-guide.md)에 있습니다.

| 도구 | 하는 일 |
|---|---|
| `tools/check_batches.py` · `tools/audit_consistency.py` | 번역 누락·제어 코드·용어를 검사합니다 |
| `tools/build_hanja_delta.py` | 한자 독음판 차이 파일을 만듭니다 |
| `tools/render_images.py` | `translations/image-text.json`의 문구로 이미지 글자를 다시 그립니다 |
| `tools/build_release.py` | 배포 ZIP과 `latest.json`을 만듭니다 |
| `tools/sync_name.py` | `config/brand.json`의 이름을 화면과 문서에 맞춰 넣습니다 |
| `tools/sync_version.py` | `release.json`의 판 번호를 README와 안내 글에 맞춰 넣습니다 |
| `tools/e2e_install.py` · `tools/e2e_mods.py` · `tools/e2e_edge.py` | 가짜 게임 폴더에서 설치·모드·업데이트·복구와 끊김·겹침을 시험합니다 |
| `tools/verify.py` | 저장소에 원본 파일이나 빠진 것이 없는지 확인합니다 |

</details>

## 06 이용 안내

> **깡통 안에서만 써 줘! 깡통 안에서는 수정 · 공유 자유, 언급해 주면 나깡이 기뻐함!**

자세한 조건은 폴더마다 적어 뒀고, 둘 다 같습니다.

- **한국어 패치**(`mods/` 밖 전부 — 스크립트와 번역문): [LICENSE](LICENSE)
- **모드팩**(`mods/` 안 전부 — 코드 · 그림 · 효과음): [mods/LICENSE](mods/LICENSE)

## 원작 · 글꼴 표시

원작 《頭七》과 캐릭터·원본 리소스의 모든 권리는 원작사에 있고 이 조건에 포함되지 않습니다.

원작의 리소스 파일과 전체 대사 원문은 저장소와 배포 파일에 없습니다. 다만 번역 규칙과 도구에는 번역할 곳을 찾는 데 쓰는 인물 이름 · 버튼 문구 · 짧은 문장 몇 개가 중국어로 적혀 있습니다.

<details>
<summary><b>글꼴 라이선스</b></summary>
<br>

글꼴은 모두 SIL Open Font License 1.1이고, 전문은 배포 파일의 `licenses/`에 있습니다 — Fusion Pixel, Ark Pixel, BoutiqueBitmap9x9, Cubic 11, East Sea Dokdo, Galmuri, Noto Sans KR, Song Myung, Hahmlet. 도트 글꼴에 없는 기호 92자는 거의 다 Noto 글꼴로 구워 채웠습니다(`licenses/noto-symbols/`).

게임 안에서 고르는 글꼴도 모두 SIL Open Font License 1.1이고, 전문은 `mods/assets/fonts/` 의 글꼴 폴더마다 `LICENSE.txt`로 넣었습니다 — Noto Sans KR, Noto Serif KR, 프리젠테이션, 고운바탕, 고운돋움, 주아, 개구, 감자꽃.

시스템 창의 한글은 게임 폴더에 원래 들어 있는 `malgun.ttf`를 복사해 씁니다. 글꼴 파일은 배포하지 않습니다.

</details>
