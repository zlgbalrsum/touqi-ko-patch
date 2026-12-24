# 「또렷하게」 스킨

자리와 꼴은 원작 그대로 두고, 그림과 글자만 큰 화면용으로 새로 그린 꼴이에요.

| 무엇 | 어디 |
|---|---|
| 글자 크기 · 줄 간격 · 자리 | `skin.json`(여기서 고쳐요) |
| 그림의 치수 | `bake.py`(고친 뒤 `python -B mods/skins/realga/bake.py` 로 다시 구우면 `skin.json` 의 `art` · `images` 와 `art/` 가 바뀌어요) |
| 색 | 여기에 없어요. 고른 색 스킨에서 받아요. 「원작」 색이 가장 잘 어울려요 |

바꾼 그림은 대화 창 네 장, 얼굴 틀, 선택지 세 크기(평소 · 가리킬 때), 남은 시간 표시예요. 모두 코드로 그렸고 원작 그림은 들어 있지 않아요.
생방송 대화 창과 생방송 선택지, 메뉴 단추, 대사 기록의 바탕은 원작 그림 그대로예요.

글꼴은 Noto Sans KR(본고딕)이에요. 출처는 [Google Fonts 공식 저장소](https://github.com/google/fonts/tree/main/ofl/notosanskr)이고 SIL OFL 1.1 이라 함께 나눠도 돼요.
구운 글꼴과 허가 글은 `mods/assets/fonts/notosanshd/` 에 있어요.
