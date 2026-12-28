<p align="center"><picture><source media="(max-width: 600px)" srcset="docs/readme/head-phone.svg"><img src="docs/head.svg" alt="주홍 별 앞에 향 그림이 다섯 조각으로 걸려 있고, 붉은 실에 매달린 종이에 번역한 양이 적혀 있습니다. 두칠, 비공식 한국어 패치. 텍스트 53,285줄, 이미지 955장, 한글 폰트 누락 0자, 시스템 창 73곳." width="100%"></picture></p>

<p align="center">
<a href="https://github.com/zlgbalrsum/touqi-ko-patch/releases/latest"><img src="docs/readme/button-download.svg" alt="최신 패치 받기" width="300"></a>
<a href="docs/play-on-phone.md"><img src="docs/readme/button-phone.svg" alt="폰으로 하기" width="300"></a>
</p>

<h1 align="center">《두칠(頭七)》<br>비공식 한국어 패치</h1>

Steam 정품 **《頭七》**(AppID `3686930` · 기준 빌드 `26153083`)의 본편과 구매한 DLC 《頭七-樱桃小姐》(3장 하)를 한 번에 한국어로 번역합니다. **한글 패치만 설치해도 대사와 선택지가 한글로 나옵니다.**

게임 화면은 처음에 원작 그대로입니다. 같은 ZIP에 든 **두칠 테마 스킨**을 켜면 대화창, 선택지, 대화방과 메뉴에 먹빛 종이와 붉은 실이 드리웁니다. 글꼴과 공포 연출도 따로 조절할 수 있습니다.

- **받을 파일** — `Assets`에서 `touqi-ko-patch-v1.5.2.zip` 하나만 받아 주십시오. (`latest.json`은 자동 업데이트용입니다.)
- **폰으로 하기** — 무료 앱 Steam Link로 누워서 폰으로 합니다. 받는 곳과 누를 순서를 그림으로 정리했습니다. 패치 폴더의 <b>`폰으로-하기.bat`</b>을 누르면 인터넷 없이도 열립니다.

<p align="center"><a href="#01-개요"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/tab-01-dark.svg"><img src="docs/readme/tab-01-light.svg" alt="01 개요" width="48"></picture></a><a href="#02-설치"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/tab-02-dark.svg"><img src="docs/readme/tab-02-light.svg" alt="02 설치" width="48"></picture></a><a href="#03-모드"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/tab-03-dark.svg"><img src="docs/readme/tab-03-light.svg" alt="03 모드" width="48"></picture></a><a href="#04-갱신--원복"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/tab-04-dark.svg"><img src="docs/readme/tab-04-light.svg" alt="04 갱신 · 원복" width="48"></picture></a><a href="#05-수칙--qa"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/tab-05-dark.svg"><img src="docs/readme/tab-05-light.svg" alt="05 수칙 · Q&amp;A" width="48"></picture></a><a href="#06-이용-안내"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/tab-06-dark.svg"><img src="docs/readme/tab-06-light.svg" alt="06 이용 안내" width="48"></picture></a></p>

<h3 id="01-개요"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/chapter-01-dark.svg"><img src="docs/readme/chapter-01-light.svg" alt="01 개요" width="100%"></picture></h3>

| 항목 | 내용 |
|---|---|
| 텍스트 | 53,285줄 · 100% |
| 이미지 | 955장 |
| 한글 폰트 | 누락 0자 |
| 시스템 창 | 73곳 |

- **DLC** — 게임 데이터에 이미 들어 있는 잠금 해제형이라 이 패치 하나로 같이 번역됩니다. 구매·잠금·인증은 건드리지 않아서 정식으로 산 계정에서만 열립니다. 3장(하)은 연재 중이라 새 이야기가 추가되면 패치도 새로 필요합니다.
- **원작 그대로 둔 것** — 타이틀 로고(`頭七`)와 일부 배경 장식, 읽을 수 없는 벽 낙서 1장, 아주 작은 소품 2장, 헤더가 특이한 PNG 2장입니다.
- **이전 판에서 실제 화면으로 확인한 곳** — 타이틀·메뉴·대사 기록·저장/불러오기·설정·상점, 포럼 홈·가입·이름 입력, 사원증, 쪽지, 두세 줄 대사창, 모드 설정 화면입니다.
- **이전 판에서도 실제 화면으로 확인하지 못한 곳** — 네 줄 대사, v1.2.2에서 고친 긴 해설과 초상 눈 그림, 두 줄에도 안 들어가는 아주 긴 해설 71개, 포럼 개별 글, 괴담·특전 하위 메뉴 일부, 후반부와 DLC 전체입니다. 이상한 곳을 보면 [깡통 글](https://kkangtong.xyz/posts/179876) 댓글로 알려 주십시오.

<h3 id="02-설치"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/chapter-02-dark.svg"><img src="docs/readme/chapter-02-light.svg" alt="02 설치" width="100%"></picture></h3>

**준비물** — Steam 정품 《頭七》뿐입니다. 파이썬은 ZIP 안에 함께 들어 있어서 따로 설치하지 않아도 됩니다.

1. 게임을 완전히 종료해 주십시오.
2. 원하는 폴더에 ZIP의 **압축을 풀어 주십시오**. 압축 파일 안에서 바로 실행하지 마십시오.
3. <b>`install.bat`</b>을 더블클릭하고 인물 이름 표기를 골라 주십시오. (`모드-설정.bat`을 열어 **설치** 갈래에서 누르셔도 똑같습니다.)
4. 한글만 쓰시려면 설치가 끝난 뒤 Steam에서 게임을 켭니다. 게임 스킨도 쓰시려면 실행 전에 아래 **모드** 순서까지 진행합니다.

> 패치 폴더 안의 `backup/`에는 원본 파일이 들어 있습니다. 되돌리기와 업데이트에 쓰이니 지우지 마십시오.

<h4 id="인물-이름-표기"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/tag-names-dark.svg"><img src="docs/readme/tag-names-light.svg" alt="인물 이름 표기"></picture></h4>

1. **한국 한자 독음 (기본)** — 한자를 한국식으로 읽습니다. 예: 막승위 · 방빈아
2. **중국어 발음** — 중국어 소리에 가깝게 적습니다. 예: 모청웨이 · 팡핑얼

`install.bat`을 다시 실행하면 언제든 바꿀 수 있고, 자동 업데이트를 해도 고른 표기는 그대로입니다.

<p align="center"><img src="docs/readme/skin-menu.webp" alt="설치 탭에서 인물 이름 표기를 고르는 모습" width="100%"><br><sub>시험용 이름과 자료를 넣어 찍은 패치 설정 창입니다. 실제로는 자동으로 열린 창을 그대로 사용하시면 됩니다. 설치를 마친 뒤에도 이 화면에서 이름 표기를 바꿀 수 있습니다.</sub></p>

<h3 id="03-모드"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/chapter-03-dark.svg"><img src="docs/readme/chapter-03-light.svg" alt="03 모드" width="100%"></picture></h3>

### 두칠 테마 스킨 켜기

한국어 패치를 설치한 후 선택할 수 있습니다. 게임 안에서 스킨을 고르려면 먼저 PC에서 스킨 그림을 한 번 만들어야 합니다.

1. 게임을 완전히 끄고 <b>`모드-설정.bat`</b>을 더블클릭합니다.
2. 브라우저에 설정 창이 열리면 **모드** 탭으로 갑니다. 부품이 없는 경우에만 **지금 받기**가 나타납니다. 한 번 눌러 필요한 부품(약 70MB)을 받습니다.
3. **두칠 테마 스킨**을 선택하거나 **더 고르기**에서 옵션을 바꾼 뒤 **적용**을 누릅니다. 처음에는 그림을 PC에서 만드느라 몇 분 걸립니다.

<p align="center"><a href="https://kkangtong.xyz/posts/183981"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/thanks-dark.svg"><img src="docs/readme/thanks-light.svg" alt="고마운 깡. 디자인 허락해 준 두칠 테마 깡에게 정말 고마워!!! 깡싸에 두칠붐 와라!" width="100%"></picture></a></p>
<p align="center"><b>디자인 원작: 두칠 테마 깡</b><br>깡통 글 <a href="https://kkangtong.xyz/posts/183981">183981</a> · <a href="https://kkangtong.xyz/posts/183837">183837</a></p>

<p align="center">
<picture>
<source media="(max-width: 350px)" srcset="docs/readme/screen-mods-320.webp">
<source media="(max-width: 475px)" srcset="docs/readme/screen-mods-phone.webp">
<source media="(max-width: 720px)" srcset="docs/readme/screen-mods-595.webp">
<source media="(max-width: 1090px)" srcset="docs/readme/screen-mods-960.webp">
<img src="docs/readme/screen-mods.webp" alt="모드 탭에서 두칠 테마 스킨을 고른 모습과 화면 미리보기" width="100%">
</picture><br><sub>두칠 테마 스킨을 적용한 예시입니다. 처음 설치하면 원작에 도장이 찍힙니다. 풍경과 이름은 미리보기용 예시입니다.</sub>
</p>

항목 옆 **물음표 부적**을 누르면 기능 설명이 열립니다. 마우스를 올리거나 키보드로 이동해도 설명을 읽을 수 있습니다. `Esc`를 눌러 닫습니다.

<details>
<summary><picture><img src="docs/readme/slip-star.svg" alt="펼치기" height="44" align="left"></picture><b>물음표 부적과 더 고르기 펼쳐 보기</b><br clear="left"></summary>

<p align="center"><img src="docs/readme/skin-save.webp" alt="물음표 부적으로 눈알 색상 설명을 연 모습" width="100%"></p>
<p align="center"><img src="docs/readme/screen-toggles.webp" alt="더 고르기를 열어 글꼴과 편의 옵션을 선택하는 화면" width="100%"></p>

</details>

- **두칠 테마 스킨** — **디자인 원작: 두칠 테마 깡.** 어긋나게 잘린 그림 조각과 큰 주홍 별 · 붉은 실 · 먹 쪽지로 대화 · 선택지 · 대화방 · 메뉴 · 저장 · 설정 · 대사 기록 · `[모드 설정]` 창까지 한 벌로 바꿉니다. 원작에서 이 스킨을 직접 고르면 기본 화면 글꼴도 `조선굴림`으로 바뀝니다. 직접 넣은 글꼴은 유지됩니다.
- **글꼴 · 글자** — `[모드 설정] → 글자 → 기본 → 글꼴`에서 도트 · 조선굴림과 한글 글꼴 아홉 벌을 고릅니다. `스킨 따라`를 고르면 원작에서는 도트, 두칠 테마 스킨에서는 조선굴림이 나옵니다. 굵기 · 크기 · 글자 색 · 자간 · 장평 · 줄 간격 · 그림자도 조절할 수 있습니다. 화면 글꼴(맑은 고딕 · 조선굴림 · 내 글꼴 파일)은 `모드-설정.bat` → `모드` → `더 고르기`에서 고릅니다.
- **글자 → 배치**에서 대사 크기와 정렬, 좌우 여백, 낱말 사이와 문단 간격을 조절합니다. 문단 간격은 원래 문단 사이에만 적용됩니다. 긴 대사가 창 안에서 자동으로 접히는 줄에는 줄 간격이 적용됩니다.
- **글자 → 먹선**에서 외곽선의 색·두께·농도와 그림자의 색·위치·농도를 조절합니다. 외곽선 세부 조절은 파일 글꼴에 밝은 글자와 보통 굵기를 조합했을 때 적용됩니다. 도트는 기존 외곽선 세 단계를 사용합니다.
- **화면 색** — 어둡게 · 노란 기 · 번쩍임 옅게 · 움직임 줄이기를 조절합니다.
- **공포 완화** — 화면 흔들림 · 번쩍임 · 무서운 소리를 줄입니다.
- **눈알을 스킨 색으로** — 눈알 그림의 모양과 깜빡임은 원작 그대로 두고 색만 스킨에 맞춥니다. 원작 스킨은 원작 눈알 그대로입니다.
- **편의 기능** — 제한 시간 늘리기 · 위험한 선택지 `[신중]` 표시 · 오장 퍼즐 이동 9회 · 본문 글꼴 4종(폰으로 볼 때 쓰는 굵고 큰 글꼴 포함)

<details>
<summary><picture><img src="docs/readme/slip-star.svg" alt="펼치기" height="44" align="left"></picture><b>모드를 켜기 전에 알아 둘 것</b><br clear="left"></summary>

스킨 그림은 배포 파일에 넣지 않고 내 PC에서 만듭니다. 처음 한 번은 1분쯤 걸리고, 모드 그림을 다 합치면 디스크를 100MB 넘게 씁니다.

예전에 다른 스킨(눈 편한 판 · 주사 · 공주풍 · 또렷하게 등)을 쓰던 분은 `두칠 테마 스킨`이 미리 선택됩니다. 스킨을 쓰지 않으려면 먼저 **원작**을 고르십시오. `모드-설정.bat`의 **모드** 탭에서 **지금 받기**가 보이면 부품을 받습니다. **적용**을 누르면 지금 고른 스킨으로 바뀝니다. 예를 들어 1.4.3에서 주사 스킨과 맑은 고딕을 쓰셨다면 새 스킨에서도 맑은 고딕이 유지됩니다. 원작 그대로 쓰던 분은 원작 그대로입니다.

한국어 패치만 깔아도 게임 안 메뉴에 **`[모드 설정]`** 버튼이 생깁니다. 처음 설치한 분의 기본값은 원작 그대로입니다. 대부분의 옵션은 게임을 끄지 않고 바꿀 수 있습니다. 스킨처럼 그림이 필요한 것은 `모드-설정.bat`에서 적용을 한 번 해야 고를 수 있습니다. 버튼이 필요 없으면 `install.bat --no-mod-menu`로 설치합니다. 세이브 파일은 건드리지 않습니다.

v1.2.4까지 있던 리본 · 표정 스티커 · 마스코트 · 꽃잎은 뺐습니다. 켜 두고 쓰던 분도 `install.bat`을 다시 누르면 게임 폴더에 남은 그림까지 알아서 지우고 원작 그림으로 돌아옵니다.

</details>

### 플레이 중 설정 바꾸기

이 판의 모드 메뉴를 한 번 설치한 뒤에는 설정을 바꿀 때마다 게임을 다시 켤 필요가 없습니다. 새 스킨 그림이나 글꼴 파일을 설치하거나 이름 표기를 바꾸는 작업은 게임을 끈 뒤 진행해 주십시오.

1. 게임의 **[모드 설정]**에서 옵션을 고릅니다. 슬라이더를 끄는 동안에도 미리보기가 따라옵니다.
2. **게임 보기**를 누르면 설정 창 뒤의 장면을 확인할 수 있습니다. **설정으로**를 누르면 고르던 화면으로, **변경 취소**를 누르면 저장해 둔 값으로 돌아갑니다.
3. **적용**을 누르면 저장합니다. 저장에 실패하면 이전 저장값은 유지됩니다. 다시 시도하거나 변경을 취소해 주십시오. 저장하지 않은 변경이 있을 때는 **닫기**를 한 번 더 누르면 변경을 버립니다.

무서운 소리 조절은 저장할 때 반영합니다. **또렷한 글자**는 해당 화면을 다시 열 때, **제한 시간**·**위험한 선택지**·**퍼즐 여유**는 새로 시작하는 선택지나 퍼즐에서 반영합니다. 이미 진행 중인 시간과 퍼즐은 바꾸지 않습니다.

#### 같은 PC의 설정 창에서 조절하기

1. `모드-설정.bat`을 열고 **모드 → 게임에 바로 적용**을 누릅니다.
2. 게임에서 **[모드 설정] → PC 연결 → 연결 요청**을 누릅니다. 두 창의 마지막 여섯 글자가 같을 때만 PC에서 **이 창 허용**, 게임에서 **연결 확인**을 누릅니다.
3. 게임에서 **설정으로 → 닫기**를 눌러 게임 안 설정 창을 닫습니다. PC에서 값을 조절한 뒤 **게임에 저장** 또는 **변경 취소**를 누릅니다. 게임 안 설정 창을 다시 열면 그쪽에서 먼저 편집합니다.

연결이 끊기면 저장하지 않은 미리보기를 취소합니다. 연결은 같은 PC의 로컬 주소만 사용합니다. 게임 엔진에서 연결을 허용하지 않거나 다른 설정 창이 사용 중이라면 게임 안 **[모드 설정]**에서 직접 조절해 주십시오. 모의 게임에 실제 설정 창과 모드 코드를 연결해 시험했으며, 실제 게임의 로컬 연결은 아직 확인하지 못했습니다.

### 컴패니언으로 읽기

<b>`컴패니언-열기.bat`</b>을 더블클릭하거나 패치 설정 창에서 **컴패니언**을 선택합니다. 내 PC의 브라우저에서 포럼과 분기, 엔딩과 그림, 인물과 음악을 찾아볼 수 있습니다.

<p align="center"><picture><source media="(max-width: 650px)" srcset="docs/readme/companion-narrow.webp"><img src="docs/readme/skin-talk.webp" alt="컴패니언의 포럼에서 예시 글 목록과 본문을 읽는 모습" width="100%"></picture><br><sub>시험용 자료를 넣어 찍은 컴패니언입니다. 글과 분기, 엔딩은 모두 예시입니다.</sub></p>

- **포럼**에서 제목과 본문을 검색합니다. 좁은 창에서는 목록에서 글을 선택해 읽고 뒤로 돌아올 수 있습니다.
- **분기**에서 선택지와 조건을 살핍니다. 포럼 글과 관련된 분기가 있으면 **분기에서 보기**로 이동할 수 있습니다.
- **엔딩 · 그림**에서 가려 둔 엔딩을 하나씩 열어 봅니다. 열면 결말이 보이니 주의해 주십시오. 인물 설명과 용어 풀이 148개는 스포일러 때문에 처음에는 꺼져 있습니다.
- **보기 설정**에서 글자 크기와 인물 이름 표기, 뒤쪽 이야기 가리기를 바꿉니다.
- **검색** 중에는 칸 오른쪽의 × 또는 Esc로 찾는 말만 지웁니다. 보고 있던 장과 분류를 유지한 채 같은 칸에 다시 입력할 수 있습니다.

### 게임 창 크기

두칠을 **창 모드**로 연 다음 `모드-설정.bat` → **설치** → **게임 창 크기**에서 **크기 조절**을 누릅니다.

- **원래 비율 유지**를 켜고 **화면에 맞춤**을 고르면 작업표시줄과 창틀을 뺀 공간에 16:9로 맞춥니다. 직접 입력할 때는 16 × 9 단위로 맞춥니다. 가로와 세로를 따로 정하려면 비율 유지를 끕니다.
- **게임 창에 적용**은 지금 열린 게임 창만 조절합니다. 처음 크기로 되돌리려면 같은 설정 창에서 **처음 크기로 되돌리기**를 누릅니다. 전체 화면·최대화·최소화 상태라면 먼저 일반 창으로 돌려 주십시오.
- 모의 화면과 Windows 시험 창에서 확인했습니다. 실제 두칠에서 그림과 클릭 위치가 함께 맞는지, 새 글자 설정이 게임 화면에서 어떻게 보이는지는 아직 확인하지 못했습니다.

### 설정 창과 컴패니언의 크기 · 색 · 버튼 소리

오른쪽 위 **붓 모양**을 누르면 패치 설정 창에서는 **「색과 낮밤」**, 컴패니언에서는 **「보기 설정」**이 열립니다.

- **색**에서 주사 · 지전 금빛 · 이끼 초록 중 하나를 고릅니다. 선택한 산길 그림에 七 도장이 찍힙니다.
- **낮과 밤**에서 PC 설정 따라 · 낮 · 밤을 고릅니다. 색과 낮밤은 두 창에 함께 적용됩니다. 게임 안의 모습은 **모드** 탭에서 스킨을 골라 바꿉니다.
- **버튼 소리**를 끄면 두 창에서 누르기·탭 이동·적용·돌아가기 조작음 네 가지가 꺼집니다. 게임 소리와 음악 재생기 음량은 바뀌지 않습니다.
- **설정 창 크기** 또는 **컴패니언 창 크기**에서 크기를 골라 **전용 창 열기**를 누릅니다. 두 창은 테두리를 포함한 크기를 따로 기억합니다. **창 크기 고정**을 켜면 직접 크기를 바꿔도 잠시 뒤 선택한 크기로 돌아갑니다. 일반 탭은 그대로이며 브라우저의 팝업 차단이나 최소 크기에 영향을 받을 수 있습니다.

<p align="center">
<img src="docs/readme/screen-appearance.webp" alt="패치 설정 창에서 색과 낮밤을 열어 버튼 소리를 끈 모습" width="380">
<img src="docs/readme/skin-config.webp" alt="컴패니언에서 보기 설정을 열어 버튼 소리를 끈 모습" width="380">
<br><sub>패치 설정 창의 <b>색과 낮밤</b>과 컴패니언의 <b>보기 설정</b>입니다. 두 그림 모두 버튼 소리는 꺼짐입니다.</sub>
</p>

<details>
<summary><picture><img src="docs/readme/slip-star.svg" alt="펼치기" height="44" align="left"></picture><b>분기와 엔딩 화면 펼치기</b><br clear="left"></summary>

<p align="center"><img src="docs/readme/skin-choice.webp" alt="예시 분기에서 선택지와 조건을 확인하는 모습" width="100%"></p>
<p align="center"><img src="docs/readme/skin-mods.webp" alt="내용이 가려진 예시 엔딩 목록" width="100%"></p>

</details>

> **예전 모드팩(`touqi-mods`)을 따로 받아 쓰던 분** — 그 폴더를 새 패치 폴더 **옆에 그대로 둔 채** `install.bat`을 실행해 주십시오. 원본 백업과 골라 둔 옵션을 이어받습니다. 그다음 `모드-설정.bat`에서 적용을 한 번 누르면 끝입니다. 옛 폴더는 그 뒤에 지워도 됩니다.

<h3 id="04-갱신--원복"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/chapter-04-dark.svg"><img src="docs/readme/chapter-04-light.svg" alt="04 갱신 · 원복" width="100%"></picture></h3>

- **업데이트를 확인하고 바로 게임 켜기** — **`play.bat`** 더블클릭
- **업데이트만 하기** — **`install.bat`** 다시 더블클릭
- **모드만 빼고 한국어 패치는 남기기** — **`원복.bat`** → `1`
- **원본으로 되돌리기** — **`restore.bat`** 더블클릭 (모드도 같이 빠집니다)

새 판은 SHA-256을 확인한 뒤에만 적용합니다. 인터넷이 없으면 업데이트 확인을 건너뛰고 지금 판으로 진행합니다. 새 판을 깔아도 게임 안에서 고른 모드 옵션은 이어집니다.

> **스킨이나 화면 글꼴을 쓰던 분**은 업데이트나 재설치 후 게임을 끄고 `모드-설정.bat`을 여십시오. 구판의 다른 스킨은 두칠 테마 스킨으로 이어집니다. 스킨을 쓰지 않으려면 먼저 **원작**을 고르십시오. **지금 받기**가 보이면 부품을 받은 뒤 **적용**을 누릅니다.

Steam에서 `속성 → 설치된 파일 → 게임 파일 무결성 검사`를 해도 원본으로 돌아갑니다.

<h3 id="05-수칙--qa"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/chapter-05-dark.svg"><img src="docs/readme/chapter-05-light.svg" alt="05 수칙 · Q&amp;A" width="100%"></picture></h3>

증상을 누르면 해결 방법이 펼쳐집니다.

<details>
<summary><picture><img src="docs/readme/slip-1.svg" alt="Q1" height="44" align="left"></picture><b><code>Windows의 PC 보호</code> 창이 뜹니다</b><br clear="left"></summary>

실행을 멈추고 내려받은 곳과 판 번호를 확인해 주십시오. 배포 글에 적힌 SHA-256과 받은 ZIP의 값이 다르거나 위험 경고가 계속 뜨면 실행하지 말고 [깡통 글](https://kkangtong.xyz/posts/179876) 댓글로 알려 주십시오.

</details>

<details>
<summary><picture><img src="docs/readme/slip-2.svg" alt="Q2" height="44" align="left"></picture><b>함께 든 파이썬을 열지 못했다고 나옵니다</b><br clear="left"></summary>

ZIP을 새 폴더에 모두 풀고 `python` 폴더가 있는지 확인해 주십시오. 백신이 막았다면 예외를 추가하지 말고 경고 문구를 댓글로 알려 주십시오.

</details>

<details>
<summary><picture><img src="docs/readme/slip-3.svg" alt="Q3" height="44" align="left"></picture><b>게임 폴더를 못 찾습니다</b><br clear="left"></summary>

아래 `--game-dir` 명령으로 폴더를 알려 줍니다

</details>

<details>
<summary><picture><img src="docs/readme/slip-4.svg" alt="Q4" height="44" align="left"></picture><b>게임이 업데이트됐다며 멈춥니다</b><br clear="left"></summary>

원본을 지키려고 멈춘 것입니다. 새 패치가 나온 뒤 Steam의 `게임 파일 무결성 검사`를 하고 `install.bat`을 다시 눌러 주십시오. 예전 백업은 `backup-빌드번호` 폴더로 알아서 옮깁니다

</details>

<details>
<summary><picture><img src="docs/readme/slip-5.svg" alt="Q5" height="44" align="left"></picture><b>다른 작업이 진행 중이라고 나옵니다</b><br clear="left"></summary>

설치 창이나 모드 설정 창이 하나 더 떠 있습니다. 그 일이 끝난 뒤 다시 실행해 주십시오

</details>

<details>
<summary><picture><img src="docs/readme/slip-6.svg" alt="Q6" height="44" align="left"></picture><b>설치하다 창을 닫았거나 컴퓨터가 꺼졌습니다</b><br clear="left"></summary>

`install.bat`이나 `play.bat`을 다시 누르면 끊긴 것을 알아채고 다시 설치합니다

</details>

<details>
<summary><picture><img src="docs/readme/slip-7.svg" alt="Q7" height="44" align="left"></picture><b>되돌리기가 게임이 업데이트됐다며 멈춥니다</b><br clear="left"></summary>

옛 파일로 새 게임을 덮지 않으려는 것입니다. Steam의 `게임 파일 무결성 검사`를 해 주십시오

</details>

<details>
<summary><picture><img src="docs/readme/slip-8.svg" alt="Q8" height="44" align="left"></picture><b>모드 설정 화면에 부품이 없다고 나옵니다</b><br clear="left"></summary>

화면 맨 위의 **지금 받기**를 눌러 주십시오(인터넷 연결 필요). 처음 한 번만 받으면 됩니다

</details>

<details>
<summary><picture><img src="docs/readme/slip-9.svg" alt="Q9" height="44" align="left"></picture><b><code>updates</code> 폴더를 지웠습니다</b><br clear="left"></summary>

되돌리기(`restore.bat`)는 그대로 됩니다. 모드까지 다시 쓰려면 `install.bat`을 눌러 주십시오. 같은 판을 다시 받습니다

</details>

<details>
<summary><picture><img src="docs/readme/slip-10.svg" alt="Q10" height="44" align="left"></picture><b><code>data00.bin 이 원본이 아닌데</code>라며 멈춥니다</b><br clear="left"></summary>

예전 모드팩(`touqi-mods`) 폴더를 패치 폴더 옆에 두고 다시 실행합니다. 이미 지웠다면 Steam의 `게임 파일 무결성 검사`를 한 뒤 다시 실행합니다

</details>

게임 폴더는 Steam의 `속성 → 설치된 파일 → 찾아보기`로 열 수 있습니다(`Touqi.exe`가 있는 폴더).

<details>
<summary><picture><img src="docs/readme/slip-star.svg" alt="펼치기" height="44" align="left"></picture><b>명령줄 옵션</b><br clear="left"></summary>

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

<h3 id="바뀐-점"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/chapter-news-dark.svg"><img src="docs/readme/chapter-news-light.svg" alt="바뀐 점" width="100%"></picture></h3>

**v1.5.2**
- 게임을 켜 둔 채 설정을 미리 보고 취소하거나 저장할 수 있습니다. 같은 PC의 모드 설정 창과 선택적으로 연결할 수 있습니다.
- 글자 설정을 기본·배치·먹선으로 나누고, 대사와 글자 효과를 조절하는 항목 12개를 더했습니다. 기존 아홉 항목의 기본값은 유지했습니다.
- 게임 창을 16:9로 맞추거나 가로와 세로를 직접 정하고 처음 크기로 되돌릴 수 있습니다.
- 패치 설정과 컴패니언에서 전용 창을 열고 크기를 따로 지정하거나 고정할 수 있습니다.
- 설정 창과 컴패니언에서 스크롤바가 주사·지전 금빛·이끼 초록에 맞춰 바뀝니다. 고대비 모드에서는 시스템 스크롤바를 사용합니다.
- 컴패니언의 다섯 탭에서 검색어를 지워도 필터와 재생 목록을 유지합니다.

**v1.5.1**
- 설정 창을 좁히거나 글자를 키워도 긴 공지와 설정 단추가 겹치지 않도록 배치를 고쳤습니다.
- 컴패니언에서 개인 쪽지와 편지의 분류 이름과 글 개수가 겹치지 않도록 고쳤습니다. 검색 안내와 재생 중인 곡의 긴 제목도 창 너비에 맞춥니다.
- 인물 정보와 그림을 열었다가 닫을 때 제목과 닫기 단추가 가려지던 문제를 고쳤습니다.

**v1.5.0**
- 한글 패치의 대사와 선택지 문구를 다듬었습니다.
- `두칠 테마 스킨`을 더했습니다. 디자인 원작: 두칠 테마 깡. 대화 · 선택지 · 대화방 · 메뉴 · 저장 · 설정 · 대사 기록 · `[모드 설정]` 창이 한 벌로 바뀝니다. 처음 설치한 분의 기본값은 원작 그대로입니다. 얼굴 테두리 「어긋난 달」은 조각 사이로 뒤 장면이 비치도록 만들었습니다.
- 스킨은 이제 `원작 그대로`와 `두칠 테마 스킨` 둘입니다. 전에 있던 스킨은 뺐습니다. 다른 스킨을 쓰던 분은 두칠 테마 스킨으로 이어지며, 그림은 `모드-설정.bat`에서 적용을 한 번 누르면 깔립니다.
- 글꼴 목록에 조선굴림 · 함렛 · 내 글꼴 파일을 더했고, 글자를 길쭉하게 만드는 `장평` 막대를 넣었습니다. 대화방의 이름 목록 · 제목 · 말풍선도 고른 글꼴 · 장평 · 자간을 따라갑니다.
- 추가 한글 글꼴 아홉 벌을 창 크기에 맞춰 또렷하게 그리고, 글자 사이를 그 글꼴 본래 폭으로 맞췄습니다. 글꼴 · 굵기 · 크기는 게임을 다시 켜지 않아도 바로 바뀝니다. 도트는 그대로입니다. 전에 깔아 둔 분은 `install.bat`이나 `모드-설정.bat`의 적용을 한 번 눌러야 들어갑니다.
- 대화방과 설정 창의 글자도 창 크기에 맞춰 그립니다. `[모드 설정]` → 화면 → `또렷한 글자`에서 끌 수 있습니다.
- 대화방을 연 채 스킨을 바꾸면 말풍선 글이 잘리던 문제와, 전체 화면에서 글자가 겹치던 문제를 고쳤습니다.
- 설정 창과 컴패니언을 등롱과 종이띠로 새로 꾸몄습니다. 컴패니언의 목록은 방향키로 옮겨 다닐 수 있고, 가려 둔 엔딩은 하나씩 열어 볼 수 있습니다.
- 컴패니언의 「보기 설정」이나 패치 설정 창의 「색과 낮밤」에서 「버튼 소리」를 끄면 두 창의 조작음 네 가지가 함께 꺼집니다. 게임과 음악의 음량은 유지됩니다.

<details>
<summary><picture><img src="docs/readme/slip-star.svg" alt="펼치기" height="44" align="left"></picture><b>v1.4.3부터 v1.2.6까지</b><br clear="left"></summary>

**v1.4.3**
- 설치와 복구 중 파일이 잠기거나 작업이 끊겼을 때 기존 파일과 백업을 확인하는 절차를 보강했습니다. 모드를 빼더라도 직접 추가한 파일이 함께 지워지지 않도록 했습니다.
- 모드 설정에서 한 탭을 초기화하거나 아직 적용하지 않은 변경을 버릴 때 한 번 더 묻습니다. 설정 단추와 견본도 다듬었습니다.
- 스킨 하나가 깨져도 다른 스킨은 불러옵니다. 색을 바꾸다가 실패하면 이전 그림으로 되돌립니다.
- 긴 대사가 화면 아래로 잘리던 문제를 고쳤습니다. 자간을 바꿀 때 제한 시간 막대가 처음으로 돌아가던 문제도 고쳤습니다.
- 컴패니언은 브라우저가 저장을 막아도 열립니다. 이때 저장하지 못한 보기 설정은 현재 창에서만 유지됩니다. 결말을 다시 가리면 개별로 열어 본 카드도 가려집니다.
- 이번 판의 변경은 모의 자료와 브라우저에서 확인했습니다. 실제 게임의 전체 장면과 조작은 아직 확인하지 못했습니다.

**v1.4.2**
- 게임 안 `[모드 설정]` 창에서 굵기 · 크기 · 편의 옵션의 재시작 필요 · 재료 필요 안내를 복원했습니다.
- 슬라이더 손잡이 대비(전 테마 3:1 이상)와 글꼴 탭 견본(2줄 고정 · 미리보기 예외 격리 · 고정 글자색 대비 보정)을 개선했습니다.
- 도트 글꼴 음수 자간 겹침 방지(외곽선 비접촉 `-3` 한계 · 게임/견본 공용 환산)와 대사 가로 넘침 방지를 반영했습니다.
- 꼴 스킨 캐시 굽기를 임시 폴더 완성 후 원자적 교체 · 꼴별 격리로 바꿔 안정성을 보강했습니다.

**v1.4.1**
- 게임 안 `[모드 설정]` 창을 상하 와이드 실시간 견본(안 B)으로 개편해 바꾼 스킨 · 꼴 · 글자 설정을 바로 크게 보면서 고를 수 있습니다.
- 꼴 스킨 4종(원작 · 또렷하게 · 종이와 패 · 자막 띠)에 맞춘 설정 진입 버튼으로 개편했습니다.
- 자간과 줄 간격을 바꾸면 게임 대사에 바로 반영되고 줄바꿈도 다시 계산되며, 견본 글자 색이 덮이던 문제를 고쳤습니다.

**v1.4.0**
- 꼴 스킨 3종(`또렷하게` · `종이와 패` · `자막 띠`)을 더했습니다. 대화 · 선택지 · 메뉴 · 저장 · 설정 · 대사 기록의 창과 단추 모양을 바꿉니다. 게임 안 `[모드 설정]` → `스킨` → `꼴`에서 색 스킨과 따로 고르며, 처음 값은 원작입니다. 도감과 상점은 원작 그대로입니다.
- 게임 안 `[모드 설정]` 창을 `모드-설정.bat`의 창과 같은 모습으로 새로 꾸몄습니다. 이중 테두리와 七 도장, 두칠 아이콘이 들어갔습니다. 스킨 갈래에서 창 색과 낮밤을 고릅니다.
- 색 스킨 `주사` · `지전 금빛` · `이끼 초록`을 더했습니다. 새 스킨은 `모드-설정.bat`에서 적용을 한 번 누르면 고를 수 있습니다.
- 글자 자간과 줄 간격을 더 넓게 고를 수 있으며, 창을 넘으면 저절로 줄입니다.
- 쓰던 스킨과 설정은 바뀌지 않습니다. 모드 창에서 처음 골라져 있는 스킨은 `눈 편한 판`에서 `원작`으로 바꿨습니다.
- `모드 잠깐 끄기`의 `켜짐` · `꺼짐`을 `모드`의 `쓰기` · `잠깐 끄기`로 바꿨습니다.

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

</details>

<details>
<summary><picture><img src="docs/readme/slip-star.svg" alt="펼치기" height="44" align="left"></picture><b>v1.2.5부터 v1.0.1까지</b><br clear="left"></summary>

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
<summary><picture><img src="docs/readme/slip-star.svg" alt="펼치기" height="44" align="left"></picture><b>직접 빌드하기</b><br clear="left"></summary>

원작 파일은 저장소에 없으니 정품 게임에서 직접 추출해야 합니다. 판 번호는 `release.json` 한 곳에서 정합니다. 모드팩 코드는 [`mods/`](mods)에 있습니다. 파일 형식은 [docs/format.md](docs/format.md), 배포 순서는 [docs/github-release-guide.md](docs/github-release-guide.md)에 있습니다.

| 도구 | 하는 일 |
|---|---|
| `tools/check_batches.py` · `tools/audit_consistency.py` | 번역 누락·제어 코드·용어를 검사합니다 |
| `tools/build_hanja_delta.py` | 한자 독음판 차이 파일을 만듭니다 |
| `tools/render_images.py` | `translations/image-text.json`의 문구로 이미지 글자를 다시 그립니다 |
| `tools/build_release.py` | 배포 ZIP과 `latest.json`을 만듭니다 |
| `tools/build_readme_art.py` | 이 글의 그림을 다시 그립니다 |
| `tools/sync_name.py` | `config/brand.json`의 이름을 화면과 문서에 맞춰 넣습니다 |
| `tools/sync_version.py` | `release.json`의 판 번호를 README와 안내 글에 맞춰 넣습니다 |
| `tools/e2e_install.py` · `tools/e2e_mods.py` · `tools/e2e_edge.py` | 가짜 게임 폴더에서 설치·모드·업데이트·복구와 끊김·겹침을 시험합니다 |
| `tools/verify.py` | 저장소에 원본 파일이나 빠진 것이 없는지 확인합니다 |

</details>

<h3 id="06-이용-안내"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/chapter-06-dark.svg"><img src="docs/readme/chapter-06-light.svg" alt="06 이용 안내" width="100%"></picture></h3>

> **깡통 안에서만 써 줘! 깡통(kkangtong) 안에서는 두칠 한패 수정 · 공유 자유, 언급해 주면 나깡이 기뻐함!**
>
> **「두칠 테마 스킨」 디자인은 두칠 테마 깡이 배포해 준 두칠 테마를 바탕으로 만들었음! 두칠 테마 깡 고마워! 혹시 스킨까지 들어 있는 전체 파일을 수정해서 공유할 거라면 두칠 테마 깡한테도 꼭 허락받아 줘!**

자세한 조건은 폴더마다 적어 뒀고, 둘 다 같습니다.

- **한국어 패치**(`mods/` 밖 전부 — 스크립트와 번역문): [LICENSE](LICENSE)
- **모드팩**(`mods/` 안 전부 — 코드 · 그림 · 효과음): [mods/LICENSE](mods/LICENSE)

<h3 id="원작--글꼴-표시"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/chapter-credit-dark.svg"><img src="docs/readme/chapter-credit-light.svg" alt="원작 · 글꼴 표시" width="100%"></picture></h3>

원작 《頭七》과 캐릭터·원본 리소스의 모든 권리는 원작사에 있고 이 조건에 포함되지 않습니다.

원작의 리소스 파일과 전체 대사 원문은 저장소와 배포 파일에 없습니다. 다만 번역 규칙과 도구에는 번역할 곳을 찾는 데 쓰는 인물 이름 · 버튼 문구 · 짧은 문장 몇 개가 중국어로 적혀 있습니다.

<details>
<summary><picture><img src="docs/readme/slip-star.svg" alt="펼치기" height="44" align="left"></picture><b>글꼴 라이선스</b><br clear="left"></summary>

한글 패치에 사용한 비트맵 글꼴은 SIL Open Font License 1.1이며, 전문은 배포 파일의 `licenses/`에 있습니다 — Fusion Pixel, Ark Pixel, BoutiqueBitmap9x9, Cubic 11, East Sea Dokdo, Galmuri, Noto Sans KR, Song Myung, Hahmlet. 도트 글꼴에 없는 기호 92자는 거의 다 Noto 글꼴로 구워 채웠습니다(`licenses/noto-symbols/`).

아래 한글 글꼴 아홉 벌도 모두 SIL Open Font License 1.1입니다 — Noto Sans KR, Noto Serif KR, 프리젠테이션, 함렛, 고운바탕, 고운돋움, 주아, 개구, 감자꽃. 게임이 쓰는 글자만 골라 한 파일(`mods/assets/screen-fonts/faces/faces.ttf`)로 모았고, 저작권 표시와 전문은 그 옆의 `LICENSE.txt`에 있습니다. 이 파일은 게임의 `Asset/font/msyi.ttf`(이 문자 글꼴) 자리에 들어가며, 원본은 따로 챙겨 두었다가 되돌릴 때 돌려놓습니다. 두칠 테마 스킨의 큰 제목과 숫자는 기랑해랑(SIL Open Font License 1.1)을 그림으로 구운 것이고, 전문은 `mods/skins/maedan/LICENSE-KirangHaerang.txt`에 있습니다. 구워 넣는 본문 글꼴의 전문은 `mods/assets/fonts/`의 폴더마다 있습니다.

이 글의 그림 속 글자는 기랑해랑 · 고운바탕 · Noto Serif KR로 그렸습니다. 모두 SIL Open Font License 1.1이고 전문은 `tools/readme-art/`에 있습니다.

화면 글꼴 `조선굴림`은 조선일보 전용서체 `조선굴림체`이고 지적재산권은 (주)조선일보사에 있습니다. 배포된 형태 그대로 넣었고, 사용권 전문과 출처는 `mods/assets/screen-fonts/chosungu/LICENSE.txt`에 있습니다. 대가를 요구하거나 고쳐서 판매할 수 없습니다.

시스템 창의 한글은 게임 폴더에 원래 들어 있는 `malgun.ttf`를 복사해 씁니다. `malgun.ttf`는 배포하지 않습니다.

</details>

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/foot-dark.svg"><img src="docs/readme/foot-light.svg" alt="향에서 피어오르는 연기" width="100%"></picture></p>
