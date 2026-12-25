"use strict";
// 꼴 스킨 미리보기의 앞 절반. 진짜 엔진 대본 위에서 장면을 열고, 화면에 놓인 조각을 차례대로 적어요. 게임은 켜지 않아요.
// tools/preview_shapes.py 가 이 표를 받아 그려요.  JOBS = [{ id, cfg, scenes: [장면 이름] }], OUT = 적을 파일
const fs = require("fs");
const { buildReal } = require("./real_engine_harness.js");

const jobs = JSON.parse(fs.readFileSync(process.env.JOBS, "utf8"));

function flat(roots, hover) {
  const out = [];
  const walk = (e, ox, oy, kx, ky, up) => {
    if (!e || e.visible === false || e.dead) return;
    const go = (e.actions || []).filter((q) => q.type === "moveTo").pop();
    const x = ox + (go ? Number(go.targetX) : e.x) * kx, y = oy + (go ? Number(go.targetY) : e.y) * ky;
    const sx = kx * e.sx, sy = ky * e.sy, a = up * (e.alpha === undefined ? 1 : e.alpha);
    if ((e.kind === "sprite" || e.kind === "button") && e.url) {
      const url = Array.isArray(e.url) ? e.url[hover && e === hover ? 1 : 0] : e.url;
      if (url) out.push({ k: "img", url: String(url), x, y, sx, sy, w: e.w, h: e.h, clip: e.clip || null, a, label: e.kind === "button" ? e.text || "" : "" });
    }
    if (e.kind === "graphic" && e.rect && e.color) {
      out.push({ k: "graphic", shape: e.shape || 0, x: x + e.rect[0] * sx, y: y + e.rect[1] * sy, w: e.rect[2] * sx, h: e.rect[3] * sy, r: e.shape === 4 ? (e.rect[4] || 0) : 0, c: e.color, a });
    }
    if (e.kind === "text" && e.text) out.push({ k: "text", text: e.text, x, y, sx, sy, face: e.font && e.font.glyphs ? String(e.font.pages[0]) : "", size: e.size, c: e.color || { r: 255, g: 255, b: 255, a: 255 }, a });
    [...(e.kids || [])].map((v, i) => [v, i]).sort((p, q) => (p[0].z || 0) - (q[0].z || 0) || p[1] - q[1]).forEach(([v]) => walk(v, x, y, sx, sy, a));
  };
  roots.forEach((e) => walk(e, 0, 0, 1, 1, 1));
  return out;
}

const place = (x0, y0, nx) => `0,0|1,${x0 - 260},${y0 - 55}|0,0,0|0,1,0|0,|${nx ? `1,${nx},365` : "0,0,0"}`;
const say = (win, name, text, x0 = 260, y0 = 450, at = [0, 360]) => (r) => {
  r.run(`__pic(10,"Half/${win}.png",${at[0]},${at[1]})`);
  r.say(name, text, place(x0, y0, name ? (/2/.test(win) ? 550 : 195) : 0));
  return { parts: flat([r.ctx.tv.canvas.GamePictrue[10].element, r.msg().view.element]) };
};
const pick = (list, hover, left) => (r) => {
  r.ctx.__list = list.map((text, index) => ({ text, index }));
  r.run("tv.canvas.TextChoice.setupChoice(__list)");
  if (left !== undefined) r.run(`tv.canvas.TextChoice.setupTimeBar("限时条A.png","限时条B.png",100,100,338,504);tv.canvas.TextChoice.updateTimeBar(100,${left})`);
  const tc = r.ctx.tv.canvas.TextChoice;
  const b = tc.usedList[hover].btn;
  return { parts: flat([tc.sp.element], (b.btn || b).element) };
};

// 아래 자리 값은 게임 자료(Game.bin)에서 읽은 그대로예요
const MENU = [["菜单存档", 92, 129], ["菜单读档", 335, 158], ["菜单回顾", 600, 142], ["菜单资料", 66, 246], ["菜单设置", 320, 262], ["操作说明", 583, 244], ["菜单特典", 80, 341], ["菜单商城", 331, 358], ["退出", 595, 351]];
const SAVE = `tv.data.System.SaveData={showMapName:true,showDate:true,backimage:__name("档案.png"),max:96,column:3,spanRow:205,spanCol:245,showMinPic:true,nameX:5,nameY:119,dateX:40,dateY:145,picX:2,picY:1,zoom:21,
  viewport:{x:35,y:100,width:700,height:410},backButton:{index:3,x:0,y:0},closeButton:{index:19,x:740,y:240},turnPageSwitch:1,previousPageBtn:{index:4,x:760,y:135},nextPageBtn:{index:5,x:865,y:135},pageNumberTextPos:{x:805,y:146},fontName:"",fontSize:18};
  tv.data.System.Title={titleImagle:""}; gLoadAssets.isNeedLoad=function(){return false}; operationFrame={loadShot:function(){}}; localProjectPath="x"; hasFileItem=function(){return false}; timerPublish=false;
  GloableData.getInstance().isCloud=0; GloableData.getInstance().isFreeLimit=false; tv.DataVer=108;`;
const SETTING = `tv.data.System.Setting={backimage:__name("设置.png"),barNone:__name("滚动条A.png"),barMove:__name("滚动条B.png"),BgmX:225,BgmY:89,SeX:225,SeY:188,VoiceX:225,VoiceY:285,ShowFull:true,SHowAuto:true,ShowBGM:true,ShowSE:true,ShowVoice:true,ShowTitle:true,
  closeButton:{index:7,x:735,y:70},fullButton:{index:9,x:610,y:65},winButton:{index:9,x:610,y:131},AutoOn:{index:9,x:610,y:295},AutoOff:{index:9,x:610,y:230},TitleButton:{index:8,x:685,y:170},BgmV:50,SeV:50,VoiceV:50};`;
const BUTTONS = `(function(){var B=tv.data.System.Buttons,p=function(i,a,b){B[i]={image1:__name(a+".png"),image2:__name((b||a)+".png")}};
  p(3,"档案按钮");p(4,"档案左翻页");p(5,"档案右翻页");p(7,"设置返回");p(8,"返回标题");p(9,"设置选中A","设置选中B");p(19,"档案返回A","档案返回B");})();`;

const TALK = "어젯밤에 복도 끝에서 발소리가 들렸다고 \\n했잖아. 문틈으로 붉은 종이가 들어온 것도 \\n그때야? 왜 이제야 말하는 거야.";
const SCENES = {
  short: say("对话框1", "나", "변한 그 사람, 진짜 바보 맞아요?"),
  three: say("对话框2", "장첩첩", TALK, 345, 423),
  four: say("对话框2", "멍위안옌", "(쭈그려 앉아 온몸을 떠는 \\n멍위안옌을 고개 갸웃하며 본다) \\n그 사람이 네게 이 바늘을 주었고, \\n넌 그 바늘을 나에게 줬지.", 345, 395),
  fourwide: say("对话框2", "수위안", "(천천히 손을 들어 오른쪽 \\n눈을 가린다) 그런 것 같아요? \\n형의 모습이 이미 제 눈 속에 \\n들어와 사는 것 같아요.", 370, 395),
  name12: say("对话框1", "원숭이 조련사(원숭이)", "늦은 밤에는 아무 문이나 열어 주면 안 돼. \\n이름을 불러도 세 번은 기다렸다가 대답해."),
  name8: say("对话框2", "수위안의 어머니", "문 열지 마. \\n오늘은 이레째 밤이잖아.", 210, 450),
  farleft: say("对话框1", "나", "2층도 극장인데, 1층보다 훨씬 작네요……", 40, 445),
  wide: say("对话框2", "", "체커 선생은 금세 당신 일행을 모두 찾아냈다. 숨바꼭질에 흥미가 없는 \\n것을 보자 강요하지 않고, 마지막으로 들킨 스자오잉 앞에 허리를 숙였다.", 50, 450),
  narrow: say("对话框0", "", "방 안의 불이 한 번 깜빡였어요.", 140, 450),
  live: say("直播对话框1", "나", "여러분, 지금 문밖에서 소리가 났어요. \\n들렸어요?", 260, 445, [-1, 380]),
  ghost: say("鬼王立绘/对话框", "", "백령: 이건 그냥 선택지를 하나 드리는 거예요! \\n마음에 안 드시면 다른 것도 있어요!", 140, 405, [0, 0]),
  choice2: pick(["문을 연다", "숨을 죽이고 기다린다"], 1, 50),
  choice4: pick(["장첩첩에게 묻기", "남의 둥지를 차지해 인삼 동자를 대신한 신선", "어린 시절 소녀 게시글에 얽힌 사술 묻기", "그만두기"], 0),
  log(r) {
    r.run('tv.data.System.Replay.closeButton={index:1,x:165,y:40};tv.data.System.Buttons[1]={image1:__name("回顾返回.png"),image2:__name("回顾返回.png")};tv.data.System.Replay.viewport={x:265,y:58,width:330,height:420};');
    r.ctx.__log = ["자거\n틀림없어!", "자거\n에이, 멀쩡하던 애가 큰 병을 앓고 제때 치료를 못 받아서 바보가 되는 일, 흔하잖아.", "나\n변한 그 사람, 진짜 바보 맞아요?", "장첩첩\n어젯밤에 복도 끝에서 발소리가 들렸다고 했잖아. 문틈으로 붉은 종이가 들어온 것도 그때야?"].flatMap((s) => [...s.split("\n"), ""]);
    r.run("tv.system.replay.replay=__log; __s=new SReplay(0); if(!__s.opView)__s.init();");
    const s = r.run("__s");
    s.element.alpha = 1;
    return { parts: flat([s.element]), view: [s.opView.x, s.opView.y, s.opView.width, s.opView.height] };
  },
  menu(r) {
    const el = [r.run('__m=new OBitmap("Graphics/Other/菜单.png"); __m.element')];
    let hover = null;
    for (const [n, x, y] of MENU) {
      const [a, b] = n === "退出" ? ["退出1", "退出2"] : [n + "A", n + "B"];
      const e = r.run(`__b=new ONButton("Graphics/Button/${a}.png","Graphics/Button/${b}.png",""); __b.setPosition(${x},${y}); __b.element`);
      if (n === "菜单设置") hover = e;
      el.push(e);
    }
    el.push(r.run('__b=new ONButton("Graphics/Button/菜单返回.png","Graphics/Button/菜单返回.png",""); __b.setPosition(805,65); __b.element'));
    return { parts: flat(el, hover) };
  },
  save(r) {
    r.run(BUTTONS + SAVE);
    const names = ["첫째 날 밤 복도", "첫째 날 밤 침실", "둘째 날 낮 마당"];
    r.ctx.__heads = names.map((n, i) => [`2026/12/2${4 + i} 22:1${i}`, n, "__shot", 0, 0, 0]);
    r.run("tv.system.rwFile={buttonState:[],loadHeadData:function(n,cb){cb(__heads[n-1]||null)}}; __s=new SSavefile(false,true); if(!__s.childList.length)__s.init();");
    const s = r.run("__s");
    s.element.alpha = 1;
    return { parts: flat([s.element]) };
  },
  setting(r) {
    r.run(BUTTONS + SETTING + "isM=false; tv.system.autoRun=false; tv.system.recorder=false; oaudio.bgmV=33; oaudio.seV=33; oaudio.voiceV=33;");
    const s = r.run("__s=new SSystem(false); if(!__s.container.childList.length)__s.init(); __s");
    s.container.element.alpha = 1;
    return { parts: flat([s.container.element]) };
  },
};

const out = {};
for (const job of jobs) {
  const cfg = { reduceMotion: true, ...job.cfg };
  const have = cfg.shape ? ["shape_" + cfg.shape, "fonts/notosanshd", "fonts/notoserifhd"] : [];
  out[job.id] = {};
  for (const name of job.scenes || Object.keys(SCENES)) {
    const r = buildReal(cfg, { have });
    r.start();
    r.tick();
    r.tick();
    const got = SCENES[name](r);
    out[job.id][name] = { ...got, errors: Array.from(r.ctx.__TOUQI_MODS__.getStatus().errors || []) };
  }
}
fs.writeFileSync(process.env.OUT, JSON.stringify(out));
