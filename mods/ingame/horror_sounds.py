"""「공포음 무음」 이 건드리는 원작 소리 목록(소문자 경로). 파이썬 기본 기능만 써요.

`HORROR_SE` · `HORROR_BGS` 는 무음 파일로 바꾸고, `IMPACT_SE`(총성 · 유리 깨짐 같은 큰 충격음)는 소리를 4분의 1로 줄여요.
"""

from __future__ import annotations

# 비명 · 심전도 · 이명 · 잡음 · 절단음 · 아기 울음과 웃음
HORROR_SE: tuple[str, ...] = (
    "audio/se/尖叫.mp3",
    "audio/se/恐怖的一击.mp3",
    "audio/se/悬疑单音 - 2_爱给网_aigei_com.mp3",
    "audio/se/心脏检测1.mp3",
    "audio/se/心脏检测2.mp3",
    "audio/se/耳鸣5.mp3",
    "audio/se/电视雪花.mp3",
    "audio/se/稍长杂音.mp3",
    "audio/se/结束时 屏蔽脏话的节目没有信号.mp3",
    "audio/se/婴儿 哭 不舒服.mp3",
    "audio/se/婴儿笑.mp3",
    "audio/se/惊慌喘气 男性.mp3",
    "audio/se/人群 叫喊 恐惧 逃跑 混乱.mp3",
    "audio/se/物体 刀划 潮湿.mp3",
    "audio/se/物体 刀扎 来回 切割 潮湿.mp3",
    "audio/se/硬物 蔬菜 骨头 折断 快速.mp3",
    "audio/se/硬物 蔬菜 骨头 撕裂 潮湿.mp3",
    "audio/se/寒风呼啸.mp3",
    "audio/se/狗低吼.mp3",
    "audio/se/大钟.mp3",
)

# 반복되는 비명 · 심전도 · 심장 소리
HORROR_BGS: tuple[str, ...] = (
    "audio/bgs/尖叫.mp3",
    "audio/bgs/心脏检测1.mp3",
    "audio/bgs/心跳 (2).mp3",
)

# 총성 · 유리 깨짐 · 강한 충돌 · 철문 · 급브레이크 · 사이렌 · 폭죽
IMPACT_SE: tuple[str, ...] = (
    "audio/se/武器 枪 12码短枪单发射击室内靶场 03.mp3",
    "audio/se/武器 刀落下 01.mp3",
    "audio/se/战斗-刀剑碰撞(6).mp3",
    "audio/se/战斗-搏击拳脚(1).mp3",
    "audio/se/战斗-搏击拳脚(10).mp3",
    "audio/se/战斗-搏击拳脚(7).mp3",
    "audio/se/搏斗声.mp3",
    "audio/se/人体倒地.mp3",
    "audio/se/玻璃 打碎 破碎 掉落.mp3",
    "audio/se/碰撞 玻璃窗 粉碎 01.mp3",
    "audio/se/碰撞 岩石 砸破塑料电视机 03.mp3",
    "audio/se/碰撞 陶瓷 瓷砖砸水泥 01.mp3",
    "audio/se/碰撞 门 倒塌 01.mp3",
    "audio/se/碰撞 人 推撞 01.mp3",
    "audio/se/碰撞 身体 掌掴 01.mp3",
    "audio/se/碰撞 锤 打金属架.mp3",
    "audio/se/碰撞 手 用手拍木门 01.mp3",
    "audio/se/碰撞 手 用手拍门 一声 01.mp3",
    "audio/se/打棒球 击中墙面.mp3",
    "audio/se/金属物体 撞击 (13).mp3",
    "audio/se/厚重的门 关.mp3",
    "audio/se/敲铁门3.mp3",
    "audio/se/敲铁门4.mp3",
    "audio/se/敲铁门四声.mp3",
    "audio/se/断裂.mp3",
    "audio/se/撕.mp3",
    "audio/se/撕开布料.mp3",
    "audio/se/刹车.mp3",
    "audio/se/警笛声.mp3",
    "audio/se/火车鸣笛.mp3",
    "audio/se/烟花 烟火 炸裂 02.mp3",
    "audio/se/鞭炮.mp3",
    "audio/se/礼花砰.mp3",
    "audio/se/闹钟响.mp3",
    "audio/se/杜宾犬叫.mp3",
    "audio/se/人落水声.mp3",
)

# 게임에 끼워 넣는 꼴(`runtime/20-path.js` 가 읽어요)
INDEX: dict[str, list[str]] = {"hs": list(HORROR_SE), "hb": list(HORROR_BGS), "im": list(IMPACT_SE)}
