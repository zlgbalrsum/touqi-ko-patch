  // =========================================================================
  // 50. 귀염 꾸미기 실시간 시스템 (파티클 · 클릭 버스트 · 마스코트 · 화자 심볼 · 하트 커서 · 오디오)
  // =========================================================================
  var MASCOT_SURPRISED_KW = ["?!", "!", "비명", "피", "죽", "무서", "도망", "경고", "[신중]"];
  var MASCOT_HAPPY_KW = ["하하", "히히", "좋아", "고마", "귀여", "웃", "다행", "사랑", "ㅎㅎ", "ㅋㅋ"];
  var MASCOT_SHY_KW = ["...", "……", "미안", "부끄", "졸려", "조용"];

  var cuteOverlay = null;      // 비차단 오버레이 (z=6150, mouseEnable=false)
  var mascotLayer = null;      // 클릭 가능 마스코트 전용 소형 컨테이너 (z=6155)
  var mascotSprite = null;
  var mascotUrlApplied = "";

  var cursorSprite = null;
  var cursorUrlApplied = "";

  var symbolSprite = null;
  var symbolUrlApplied = "";

  var ambientPool = [];
  var burstPool = [];
  var MAX_AMBIENT = 16;
  var MAX_BURST = 12;

  var cuteTick = 0;
  var lastBurstMs = 0;
  var prevOnTouchDown = false;
  var mascotClickGuardFrames = 0;

  var mascotState = {
    expr: "normal",
    holdFrames: 0,
    idleFrames: 0,
    nextWinkFrames: 240,
    jumpPhase: 0,
    clickToggle: false,
    x: 760,
    y: 282,
    w: 96,
    h: 104,
    visible: false
  };

  function consumeMascotTouch() {
    mascotClickGuardFrames = 3;
    try {
      root.onTouchClick = false;
      root.onTouchDown = false;
      root.onTouchUp = false;
      root.onTouchImageClick = false;
    } catch (_e) {}
  }

  function isPointInVisibleMascot(clientX, clientY) {
    if (!mascotState.visible || cfg.miniMascot === "off" || activeModModal) {
      return false;
    }
    var gx = typeof root.gGameX === "number" ? root.gGameX : 0;
    var lx = clientX - gx;
    var ly = clientY;
    return (
      lx >= mascotState.x &&
      lx <= mascotState.x + mascotState.w &&
      ly >= mascotState.y &&
      ly <= mascotState.y + mascotState.h
    );
  }

  function setMascotLayerActive(visible) {
    if (!mascotLayer) return;
    var flag = Boolean(visible);
    setNodeVisible(mascotLayer, flag);
    // ODisplayObject.setBlockTouch는 SAL_addClick을 덮어쓸 수 있으므로 네이티브 플래그만 직접 갱신
    mascotLayer.block = flag;
    try {
      if (mascotLayer.element && typeof root.SAL_setElementBlockTouch === "function") {
        root.SAL_setElementBlockTouch(mascotLayer.element, flag);
      }
    } catch (_e) {}
  }

  function getActiveDialogueMessage() {
    try {
      if (activeModModal) return null;
      var tvObj = root.tv;
      if (!tvObj || !tvObj.scene) return null;
      if (typeof root.SGame === "function" && !(tvObj.scene instanceof root.SGame)) {
        return null;
      }
      var msgs = tvObj.canvas && tvObj.canvas.message;
      if (!Array.isArray(msgs) || msgs.length === 0) return null;
      var idx = typeof tvObj.canvas.msgIndex === "number" ? tvObj.canvas.msgIndex : 0;
      var cm = msgs[idx] || msgs[0];
      if (!cm || !cm.view || !cm.view.visible) return null;
      if (typeof cm.isShowing !== "function" || !cm.isShowing()) return null;
      return cm;
    } catch (_e) {
      return null;
    }
  }

  function setNodeVisible(node, flag) {
    if (!node) return;
    try {
      if (typeof node.setVisible === "function") {
        node.setVisible(Boolean(flag));
      } else {
        node.visible = Boolean(flag);
        if (node.element && typeof root.SAL_setElementVisible === "function") {
          root.SAL_setElementVisible(node.element, Boolean(flag));
        }
      }
    } catch (_e) {}
  }

  function setNodeAlpha(node, alpha) {
    if (!node) return;
    try {
      if (typeof node.setAlpha === "function") {
        node.setAlpha(alpha);
      } else {
        node.alpha = alpha;
        if (node.element && typeof root.SAL_setElementOpacity === "function") {
          root.SAL_setElementOpacity(node.element, alpha);
        }
      }
    } catch (_e) {}
  }

  function setNodeScale(node, sx, sy) {
    if (!node) return;
    try {
      if (typeof node.setScale === "function") {
        node.setScale(sx, sy);
      } else {
        node.scale_x = sx;
        node.scale_y = sy;
      }
    } catch (_e) {}
  }

  function setNodeRotation(node, deg) {
    if (!node) return;
    try {
      if (typeof node.setRotation === "function") {
        node.setRotation(deg);
      } else {
        node.rotation = deg;
      }
    } catch (_e) {}
  }

  function setSpriteDirectPath(bmp, path) {
    if (!bmp || !path) return;
    try {
      if (bmp.imageUrl !== path) {
        bmp.url = path;
        bmp.imageUrl = path;
        if (typeof root.SAL_resetElement === "function") {
          root.SAL_resetElement(bmp.element, path);
        }
      }
    } catch (_e) {}
  }

  function ensureCuteOverlay() {
    try {
      if (cuteOverlay && cuteOverlay.element && !cuteOverlay.element.disposed) {
        return cuteOverlay;
      }
      if (typeof root.OContainer !== "function" || typeof root.OBitmap !== "function") {
        return null;
      }
      var gw = typeof root.gGameWidth === "number" && root.gGameWidth > 0 ? root.gGameWidth : 960;
      var gh = typeof root.gGameHeight === "number" && root.gGameHeight > 0 ? root.gGameHeight : 540;
      var gx = typeof root.gGameX === "number" ? root.gGameX : 0;

      cuteOverlay = new root.OContainer(gw, gh);
      cuteOverlay.setPosition(gx, 0);
      if (typeof cuteOverlay.setBlockTouch === "function") {
        cuteOverlay.setBlockTouch(false);
      }
      if (typeof cuteOverlay.setMouseEnable === "function") {
        cuteOverlay.setMouseEnable(false);
      }
      if (typeof root.SAL_setElementIndex === "function" && typeof root.g !== "undefined") {
        root.SAL_setElementIndex(root.g, cuteOverlay.element, 6150);
      }

      ambientPool = [];
      burstPool = [];
      cursorSprite = null;
      cursorUrlApplied = "";
      symbolSprite = null;
      symbolUrlApplied = "";
      return cuteOverlay;
    } catch (_e) {
      return null;
    }
  }

  function ensureMascotLayer() {
    try {
      if (mascotLayer && mascotLayer.element && !mascotLayer.element.disposed && mascotSprite) {
        return mascotLayer;
      }
      if (typeof root.OContainer !== "function" || typeof root.OBitmap !== "function") {
        return null;
      }
      // 마스코트 크기(96x104) 소형 컨테이너 + blockTouch=true로 아래 대화창 터치 통과 차단
      mascotLayer = new root.OContainer(mascotState.w, mascotState.h);
      mascotLayer.setPosition(mascotState.x, mascotState.y);
      if (typeof mascotLayer.setBlockTouch === "function") {
        mascotLayer.setBlockTouch(true);
      }
      if (typeof root.SAL_setElementIndex === "function" && typeof root.g !== "undefined") {
        root.SAL_setElementIndex(root.g, mascotLayer.element, 6155);
      }
      mascotSprite = new root.OBitmap("");
      mascotSprite.setPosition(0, 0);
      mascotLayer.addChild(mascotSprite);
      mascotUrlApplied = "";

      var touchGuard = function () {
        consumeMascotTouch();
      };
      var clickHandler = function () {
        consumeMascotTouch();
        handleMascotClick();
      };
      if (typeof root.SAL_addTouchDown === "function") {
        root.SAL_addTouchDown(mascotLayer.element, touchGuard);
      }
      if (typeof root.SAL_addTouchUp === "function") {
        root.SAL_addTouchUp(mascotLayer.element, touchGuard);
      }
      if (typeof root.SAL_addClick === "function") {
        root.SAL_addClick(mascotLayer.element, clickHandler);
      }
      mascotLayer._touqiTouchGuard = touchGuard;
      mascotLayer._touqiClick = clickHandler;
      setMascotLayerActive(false);
      return mascotLayer;
    } catch (_e) {
      return null;
    }
  }

  function resolveMascotSpritePath(kind, expr) {
    if (!kind || kind === "off") return "";
    var p1 = probeModFile("cute/mascot_" + kind + "_" + expr + ".png");
    if (p1) return p1;
    if (expr !== "normal") {
      var p2 = probeModFile("cute/mascot_" + kind + "_normal.png");
      if (p2) return p2;
    }
    return probeModFile("cute/mascot_" + kind + ".png");
  }

  function setMascotExpr(expr, holdFrames) {
    mascotState.expr = expr || "normal";
    mascotState.holdFrames = Math.max(0, Number(holdFrames) || 0);
    if (expr !== "shy") {
      mascotState.idleFrames = 0;
    }
  }

  function triggerMascotSurprised() {
    if (cfg.miniMascot === "off") return;
    setMascotExpr("surprised", 132);
    mascotState.jumpPhase = Math.max(mascotState.jumpPhase, 0.75);
  }

  function spawnHeartFloatAboveMascot() {
    try {
      var ov = ensureCuteOverlay();
      if (!ov) return;
      var heartPath = probeModFile("cute/pop_heart.png");
      if (!heartPath) return;
      ensureBurstPool(ov);
      var spawned = 0;
      for (var i = 0; i < burstPool.length && spawned < 3; i++) {
        var b = burstPool[i];
        if (!b.active) {
          b.active = true;
          b.x = mascotState.x + 28 + (spawned - 1) * 18;
          b.y = mascotState.y + 8;
          b.vx = (spawned - 1) * 0.65;
          b.vy = -1.6 - spawned * 0.25;
          b.gravity = 0.015;
          b.life = 0;
          b.maxLife = 42;
          b.scale = 0.85;
          setSpriteDirectPath(b.bmp, heartPath);
          b.bmp.setPosition(Math.round(b.x), Math.round(b.y));
          setNodeScale(b.bmp, b.scale, b.scale);
          setNodeAlpha(b.bmp, 0.95);
          setNodeVisible(b.bmp, true);
          spawned++;
        }
      }
    } catch (_e) {}
  }

  function handleMascotClick() {
    try {
      if (cfg.miniMascot === "off") return;
      consumeMascotTouch();
      mascotState.clickToggle = !mascotState.clickToggle;
      setMascotExpr(mascotState.clickToggle ? "love" : "happy", 96);
      mascotState.jumpPhase = 1.0;
      spawnHeartFloatAboveMascot();
      if (cfg.cuteAudio !== "off" && root.oaudio && typeof root.oaudio.playSE === "function") {
        var boopPath = probeModFile("audio/mascot_boop.mp3");
        if (boopPath) {
          root.oaudio.playSE(boopPath, 75);
        }
      }
    } catch (_e) {}
  }

  function detectDialogueEmotion(text) {
    if (!text || typeof text !== "string") return "";
    for (var i = 0; i < MASCOT_SURPRISED_KW.length; i++) {
      if (text.indexOf(MASCOT_SURPRISED_KW[i]) !== -1) return "surprised";
    }
    for (var j = 0; j < MASCOT_HAPPY_KW.length; j++) {
      if (text.indexOf(MASCOT_HAPPY_KW[j]) !== -1) return "happy";
    }
    for (var k = 0; k < MASCOT_SHY_KW.length; k++) {
      if (text.indexOf(MASCOT_SHY_KW[k]) !== -1) return "shy";
    }
    return "";
  }

  function onDialogueTalk(cm, talkArgs) {
    try {
      if (cm) {
        cm._touqiSpeakerRaw = talkArgs && typeof talkArgs[0] === "string" ? talkArgs[0] : "";
        cm._touqiSpeakerText = cm.nameText && typeof cm.nameText.text === "string" ? cm.nameText.text : "";
      }
      if (cfg.miniMascot !== "off") {
        mascotState.idleFrames = 0;
        mascotState.jumpPhase = 0.65;
        var bodyText = talkArgs && typeof talkArgs[2] === "string" ? talkArgs[2] : "";
        var emo = detectDialogueEmotion(bodyText);
        if (emo === "surprised") {
          setMascotExpr("surprised", 132);
        } else if (emo === "happy") {
          setMascotExpr("happy", 120);
        } else if (emo === "shy") {
          setMascotExpr("shy", 120);
        } else if (mascotState.expr === "shy" && mascotState.holdFrames <= 0) {
          mascotState.expr = "normal";
        }
      }
    } catch (_e) {}
  }

  function cleanSpeakerName(s) {
    if (!s || typeof s !== "string") return "";
    return s.replace(/\\c\[[^\]]*\]/gi, "").replace(/^\s+|\s+$/g, "");
  }

  function resolveSpeakerSymbolKey(displayName, rawName) {
    try {
      var d = cleanSpeakerName(displayName);
      var r = cleanSpeakerName(rawName);
      if (!d && !r) return "";
      var idx = getModIndex();
      var sym = idx.symbols;
      if (!sym || typeof sym !== "object") {
        return "default";
      }
      var exact = sym.e || sym.exact || {};
      var contains = sym.c || sym.contains || [];
      var defKey = sym.d || sym.default_symbol || "default";

      var cands = [];
      if (d) cands.push(d);
      if (r && r !== d) cands.push(r);

      for (var i = 0; i < cands.length; i++) {
        var c = cands[i];
        if (Object.prototype.hasOwnProperty.call(exact, c)) {
          return exact[c];
        }
      }
      for (var j = 0; j < cands.length; j++) {
        var c2 = cands[j];
        for (var k = 0; k < contains.length; k++) {
          var pair = contains[k];
          if (pair && pair[0] && c2.indexOf(pair[0]) !== -1) {
            return pair[1];
          }
        }
      }
      return defKey;
    } catch (_e) {
      return "";
    }
  }

  function ensureAmbientPool(ov) {
    if (ambientPool.length >= MAX_AMBIENT) return;
    var gw = typeof root.gGameWidth === "number" && root.gGameWidth > 0 ? root.gGameWidth : 960;
    var gh = typeof root.gGameHeight === "number" && root.gGameHeight > 0 ? root.gGameHeight : 540;
    while (ambientPool.length < MAX_AMBIENT) {
      var bmp = new root.OBitmap("");
      setNodeVisible(bmp, false);
      ov.addChild(bmp);
      var idx = ambientPool.length;
      ambientPool.push({
        bmp: bmp,
        isSparkle: idx % 3 === 0,
        x: Math.random() * gw,
        y: Math.random() * gh,
        vy: 0.45 + Math.random() * 0.55,
        phase: Math.random() * Math.PI * 2,
        sway: 0.35 + Math.random() * 0.55,
        rot: Math.random() * 360,
        vrot: (Math.random() - 0.5) * 1.4,
        scale: 0.65 + Math.random() * 0.35,
        baseAlpha: 0.55 + Math.random() * 0.3
      });
    }
  }

  function ensureBurstPool(ov) {
    if (burstPool.length >= MAX_BURST) return;
    while (burstPool.length < MAX_BURST) {
      var bmp = new root.OBitmap("");
      setNodeVisible(bmp, false);
      ov.addChild(bmp);
      burstPool.push({
        bmp: bmp,
        active: false,
        x: 0,
        y: 0,
        vx: 0,
        vy: 0,
        gravity: 0.08,
        life: 0,
        maxLife: 28,
        scale: 0.8
      });
    }
  }

  function spawnClickBurst(x, y) {
    try {
      if (cfg.cuteParticles === "off") return;
      var now = Date.now();
      if (now - lastBurstMs < 40) return;
      lastBurstMs = now;

      var ov = ensureCuteOverlay();
      if (!ov) return;
      var heartPath = probeModFile("cute/pop_heart.png");
      var starPath = probeModFile("cute/sparkle_stars.png");
      if (!heartPath && !starPath) return;

      ensureBurstPool(ov);
      var count = cfg.cuteParticles === "sparkle" ? 5 : 3;
      var spawned = 0;
      for (var i = 0; i < burstPool.length && spawned < count; i++) {
        var b = burstPool[i];
        if (!b.active) {
          var angle = (Math.PI * 2 * spawned) / count - Math.PI / 2 + (Math.random() - 0.5) * 0.4;
          var speed = 1.6 + Math.random() * 1.4;
          var chosen = spawned % 2 === 0 ? (heartPath || starPath) : (starPath || heartPath);
          b.active = true;
          b.x = x - 11;
          b.y = y - 11;
          b.vx = Math.cos(angle) * speed;
          b.vy = Math.sin(angle) * speed - 0.9;
          b.gravity = 0.07;
          b.life = 0;
          b.maxLife = 26 + Math.floor(Math.random() * 8);
          b.scale = 0.75 + Math.random() * 0.35;
          setSpriteDirectPath(b.bmp, chosen);
          b.bmp.setPosition(Math.round(b.x), Math.round(b.y));
          setNodeScale(b.bmp, b.scale, b.scale);
          setNodeAlpha(b.bmp, 0.95);
          setNodeVisible(b.bmp, true);
          spawned++;
        }
      }
    } catch (_e) {}
  }

  function updateAmbientParticles() {
    if (cfg.cuteParticles === "off") {
      for (var i = 0; i < ambientPool.length; i++) {
        setNodeVisible(ambientPool[i].bmp, false);
      }
      return;
    }
    var ov = ensureCuteOverlay();
    if (!ov) return;
    var petalPath = probeModFile("cute/petal_sakura.png");
    var starPath = probeModFile("cute/sparkle_stars.png");
    if (!petalPath && !starPath) return;

    ensureAmbientPool(ov);
    var gw = typeof root.gGameWidth === "number" && root.gGameWidth > 0 ? root.gGameWidth : 960;
    var gh = typeof root.gGameHeight === "number" && root.gGameHeight > 0 ? root.gGameHeight : 540;
    var activeCount = cfg.cuteParticles === "sparkle" ? 16 : 8;
    var speedMul = cfg.cuteParticles === "sparkle" ? 1.2 : 0.85;

    for (var j = 0; j < ambientPool.length; j++) {
      var p = ambientPool[j];
      if (j >= activeCount) {
        setNodeVisible(p.bmp, false);
        continue;
      }
      var useStar = cfg.cuteParticles === "sparkle" ? (j % 2 === 1) : p.isSparkle;
      var spritePath = useStar ? (starPath || petalPath) : (petalPath || starPath);
      setSpriteDirectPath(p.bmp, spritePath);

      p.phase += 0.035;
      p.x += Math.sin(p.phase) * p.sway * speedMul;
      p.y += p.vy * speedMul;
      p.rot = (p.rot + p.vrot) % 360;
      if (p.y > gh + 24) {
        p.y = -24;
        p.x = Math.random() * gw;
      }
      if (p.x < -28) p.x = gw + 24;
      if (p.x > gw + 28) p.x = -24;

      var alpha = useStar
        ? p.baseAlpha * (0.55 + 0.45 * Math.sin(cuteTick * 0.1 + j))
        : p.baseAlpha;
      p.bmp.setPosition(Math.round(p.x), Math.round(p.y));
      setNodeScale(p.bmp, p.scale, p.scale);
      setNodeRotation(p.bmp, p.rot);
      setNodeAlpha(p.bmp, Math.max(0.15, Math.min(1, alpha)));
      setNodeVisible(p.bmp, true);
    }
  }

  function updateBurstParticles() {
    for (var i = 0; i < burstPool.length; i++) {
      var b = burstPool[i];
      if (!b.active) continue;
      b.life += 1;
      if (b.life >= b.maxLife) {
        b.active = false;
        setNodeVisible(b.bmp, false);
        continue;
      }
      b.x += b.vx;
      b.y += b.vy;
      b.vy += b.gravity;
      var ratio = 1 - b.life / b.maxLife;
      b.bmp.setPosition(Math.round(b.x), Math.round(b.y));
      setNodeAlpha(b.bmp, Math.max(0, ratio));
      setNodeScale(b.bmp, b.scale * (0.85 + 0.25 * (1 - ratio)), b.scale * (0.85 + 0.25 * (1 - ratio)));
    }
  }

  function computeMascotBaseX(activeCm) {
    // 1) 화자 이름표 X 좌표로 좌/우 화자 모드 우선 판별
    //    - nameText.x < 420: 좌측 이름표 + 우측 스탠딩(예: 女主 x≈664..855) + 좌측 원형 아이콘(x≈110..256)
    //      -> 중앙 리본(x≈454..506)과 우측 스탠딩(664+) 사이 빈 자리 x=538 (양쪽 30px+ 여백, 겹침 0px!)
    //    - nameText.x >= 420: 우측 이름표 + 좌측 스탠딩 -> 우측 상단 기본 자리 x=760
    var hasVisibleName = false;
    var nameX = -1;
    try {
      if (
        activeCm &&
        activeCm.nameText &&
        activeCm.nameText.visible !== false &&
        typeof activeCm.nameText.text === "string" &&
        activeCm.nameText.text.length > 0 &&
        typeof activeCm.nameText.x === "number"
      ) {
        hasVisibleName = true;
        nameX = activeCm.nameText.x;
      }
    } catch (_e) {}

    if (hasVisibleName && nameX < 420) {
      return 538;
    }

    // 2) GamePictrue 전체 슬롯 스캔(2인 씬 또는 이름표 없는 내레이션에서 우측 스탠딩 회피)
    try {
      var pics = root.tv && root.tv.canvas && root.tv.canvas.GamePictrue;
      if (Array.isArray(pics)) {
        for (var i = 1; i < pics.length; i++) {
          var p = pics[i];
          if (!p || p.visible === false || !(p.imageUrl || p.url)) continue;
          if (typeof p.x === "number" && p.x >= 400) {
            return p.x >= 620 ? 538 : 122;
          }
        }
      }
    } catch (_e) {}

    return 760;
  }

  function updateMascot(activeCm) {
    if (cfg.miniMascot === "off" || !activeCm) {
      mascotState.visible = false;
      setMascotLayerActive(false);
      return;
    }
    var layer = ensureMascotLayer();
    if (!layer || !mascotSprite) return;

    // 6종 카오모지 표정 상태 갱신
    if (mascotState.holdFrames > 0) {
      mascotState.holdFrames -= 1;
      if (mascotState.holdFrames <= 0) {
        mascotState.expr = "normal";
      }
    } else {
      mascotState.idleFrames += 1;
      if (mascotState.idleFrames >= 600) {
        mascotState.expr = "shy";
      } else {
        mascotState.nextWinkFrames -= 1;
        if (mascotState.nextWinkFrames <= 0) {
          mascotState.expr = "wink";
          mascotState.holdFrames = 42;
          mascotState.nextWinkFrames = 210 + Math.floor(Math.random() * 90);
        }
      }
    }

    // 좌/우 화자 이름표 + GamePictrue 전체 슬롯 기반 겹침 0px 좌표 결정
    var baseX = computeMascotBaseX(activeCm);
    var baseY = 282;

    // 부드러운 호흡 바운스 + 점프 아크
    var bobOffset = Math.sin(cuteTick * 0.08) * 2.5;
    var jumpOffset = 0;
    if (mascotState.jumpPhase > 0) {
      jumpOffset = -Math.sin(mascotState.jumpPhase * Math.PI) * 18;
      mascotState.jumpPhase = Math.max(0, mascotState.jumpPhase - 1 / 18);
    }

    var gx = typeof root.gGameX === "number" ? root.gGameX : 0;
    mascotState.x = baseX;
    mascotState.y = Math.round(baseY + bobOffset + jumpOffset);
    mascotState.visible = true;

    var spPath = resolveMascotSpritePath(cfg.miniMascot, mascotState.expr);
    if (spPath) {
      if (spPath !== mascotUrlApplied) {
        mascotUrlApplied = spPath;
        setSpriteDirectPath(mascotSprite, spPath);
      }
      layer.setPosition(gx + mascotState.x, mascotState.y);
      setMascotLayerActive(true);
    } else {
      mascotState.visible = false;
      setMascotLayerActive(false);
    }
  }

  function updateSpeakerSymbolAndCursor(activeCm) {
    var ov = null;
    if (!cfg.speakerSymbol || !activeCm) {
      if (symbolSprite) setNodeVisible(symbolSprite, false);
      if (cursorSprite) setNodeVisible(cursorSprite, false);
      return;
    }
    ov = ensureCuteOverlay();
    if (!ov) return;

    // 1) 화자 미니 심볼 (24x24, 이름표 좌측 (nameX - 28, nameY + 2))
    var dispName = activeCm.nameText && typeof activeCm.nameText.text === "string"
      ? activeCm.nameText.text
      : (activeCm._touqiSpeakerText || "");
    var rawName = activeCm._touqiSpeakerRaw || "";
    var nameVisible = !activeCm.nameText || activeCm.nameText.visible !== false;
    var symKey = nameVisible ? resolveSpeakerSymbolKey(dispName, rawName) : "";

    if (symKey) {
      var symPath = probeModFile("symbols/" + symKey + ".png") || probeModFile("symbols/default.png");
      if (symPath) {
        if (!symbolSprite) {
          symbolSprite = new root.OBitmap("");
          ov.addChild(symbolSprite);
        }
        if (symPath !== symbolUrlApplied) {
          symbolUrlApplied = symPath;
          setSpriteDirectPath(symbolSprite, symPath);
        }
        var nx = activeCm.nameText && typeof activeCm.nameText.x === "number" ? activeCm.nameText.x : 130;
        var ny = activeCm.nameText && typeof activeCm.nameText.y === "number" ? activeCm.nameText.y : 376;
        symbolSprite.setPosition(Math.max(4, Math.round(nx - 28)), Math.max(4, Math.round(ny + 2)));
        setNodeVisible(symbolSprite, true);
      } else if (symbolSprite) {
        setNodeVisible(symbolSprite, false);
      }
    } else if (symbolSprite) {
      setNodeVisible(symbolSprite, false);
    }

    // 2) 하트 다음 대사 커서 (타이핑 완료·클릭 대기 상태일 때만 (805, 506) 바운스)
    var isWaitingClick = typeof activeCm.isTalking === "function" && !activeCm.isTalking();
    if (isWaitingClick) {
      var curPath = probeModFile("cute/cursor_heart.png");
      if (curPath) {
        if (!cursorSprite) {
          cursorSprite = new root.OBitmap("");
          ov.addChild(cursorSprite);
        }
        if (curPath !== cursorUrlApplied) {
          cursorUrlApplied = curPath;
          setSpriteDirectPath(cursorSprite, curPath);
        }
        var bounceY = Math.round(506 + Math.sin(cuteTick * 0.14) * 4);
        cursorSprite.setPosition(805, bounceY);
        setNodeVisible(cursorSprite, true);
      } else if (cursorSprite) {
        setNodeVisible(cursorSprite, false);
      }
    } else if (cursorSprite) {
      setNodeVisible(cursorSprite, false);
    }
  }

  function tickCuteSystems() {
    try {
      if (typeof root.gameState !== "undefined" && root.gameState === 2) {
        return;
      }
      cuteTick += 1;

      if (mascotClickGuardFrames > 0) {
        mascotClickGuardFrames -= 1;
        try {
          root.onTouchClick = false;
        } catch (_e) {}
      }

      // 폴백 클릭 감지 (전역 onTouchDown 상승 에지)
      var curDown = Boolean(root.onTouchDown);
      if (curDown && !prevOnTouchDown && cfg.cuteParticles !== "off" && mascotClickGuardFrames <= 0) {
        if (typeof root.onTouchX === "number" && typeof root.onTouchY === "number") {
          spawnClickBurst(root.onTouchX, root.onTouchY);
        }
      }
      prevOnTouchDown = curDown;

      updateAmbientParticles();
      updateBurstParticles();

      var activeCm = getActiveDialogueMessage();
      updateMascot(activeCm);
      updateSpeakerSymbolAndCursor(activeCm);
    } catch (_e) {}
  }

  // 마스코트 클릭 시 전역 mDown/mUp/onClick이 대화창 대사를 넘기지 못하도록 이중 방어
  try {
    if (typeof root.mDown === "function") {
      var origMDown = root.mDown;
      root.mDown = function (t) {
        try {
          if (t && typeof t.x === "number" && typeof t.y === "number" && isPointInVisibleMascot(t.x, t.y)) {
            consumeMascotTouch();
            return;
          }
        } catch (_e) {}
        return origMDown.apply(this, arguments);
      };
    }
    if (typeof root.mUp === "function") {
      var origMUp = root.mUp;
      root.mUp = function (t) {
        try {
          if (
            mascotClickGuardFrames > 0 ||
            (t && typeof t.x === "number" && typeof t.y === "number" && isPointInVisibleMascot(t.x, t.y))
          ) {
            consumeMascotTouch();
            return;
          }
        } catch (_e) {}
        return origMUp.apply(this, arguments);
      };
    }
    if (typeof root.onClick === "function") {
      var origOnClick = root.onClick;
      root.onClick = function () {
        if (mascotClickGuardFrames > 0) {
          return false;
        }
        return origOnClick.apply(this, arguments);
      };
    }
  } catch (_e) {}

  // 클릭 좌표 캡처 (`SAL_addTouchDown` / `SAL_addClick` 양쪽 래핑)
  function wrapClickRegistration(fnName) {
    try {
      if (typeof root[fnName] !== "function") return;
      var origFn = root[fnName];
      root[fnName] = function (el, cb, a, b) {
        if (typeof cb === "function") {
          var wrappedCb = function (evt) {
            try {
              if (cfg.cuteParticles !== "off" && evt && typeof evt.x === "number" && typeof evt.y === "number") {
                var gx = typeof root.gGameX === "number" ? root.gGameX : 0;
                spawnClickBurst(evt.x - gx, evt.y);
              }
            } catch (_e) {}
            return cb.apply(this, arguments);
          };
          return origFn.call(this, el, wrappedCb, a, b);
        }
        return origFn.apply(this, arguments);
      };
    } catch (_e) {}
  }
  wrapClickRegistration("SAL_addTouchDown");
  wrapClickRegistration("SAL_addClick");

  onTick(function () { tickCuteSystems(); });
