  // =========================================================================
  // 47. 대사 자리 셈 — 자간 · 줄 간격 · 글자 폭이 바뀌어도 창을 안 넘게 줄을 다시 나눠요
  //   엔진은 글자를 하나 찍을 때마다 「지금까지 폭」 만큼 옆에 놓아요. 여기서는 대사가 시작될 때 모든 글자의 자리를 미리 정해 두고,
  //   46-dialog-text.js 가 글자를 놓는 순간 그 자리로 바꿔요. 글자가 예상과 다르면 그 대사는 엔진 자리를 그대로 써요.
  //   원문의 줄바꿈은 지켜요. 넘칠 때만 띄어쓰기에서 나누고, 그래도 넘치면 줄 간격 → 자간 → (꼴의 창 안이면) 글자 크기 순서로 저절로 줄여요
  // =========================================================================
  var PLAN_RIGHT = 806; // 원작 창 안쪽 오른쪽 끝(tools/apply_translations.py 의 _OP100_BOX_RIGHT 와 같아요)
  var PLAN_TOP = 405; // 창 안의 첫 줄이 이보다 위로 가면 이름표에 닿아요
  var PLAN_BOTTOM = 534;
  var BOX_BOTTOM = 530; // 꼴의 창 그림 안에서 글자가 내려갈 수 있는 끝
  var PLAN_SMALLEST = 20; // 꼴의 창 안에서는 글자가 이 크기까지만 저절로 작아져요
  var LINE_AIR = 3; // 줄을 붙여도 글자 크기보다 이만큼은 벌려요
  var PORTRAIT_FALLBACK = [330, 0]; // 표에 없는 인물 그림의 왼쪽 · 오른쪽 끝
  var PORTRAIT_GAP = 8; // 원작도 왼쪽 인물의 옷자락 끝과 글 첫 자를 이만큼은 겹쳐 놓아요(tools/apply_translations.py 의 _OP100_PORTRAIT_GAP 와 같아요)

  function sha1Hex(text) {
    var bytes = unescape(encodeURIComponent(text)).split("").map(function (c) { return c.charCodeAt(0); });
    var bits = bytes.length * 8;
    bytes.push(128);
    while (bytes.length % 64 !== 56) bytes.push(0);
    [0, 0, 0, 0, bits >>> 24, bits >>> 16, bits >>> 8, bits].forEach(function (b) { bytes.push(b & 255); });
    var h = [0x67452301, 0xefcdab89, 0x98badcfe, 0x10325476, 0xc3d2e1f0];
    function rol(v, n) { return (v << n) | (v >>> (32 - n)); }
    for (var at = 0; at < bytes.length; at += 64) {
      var w = [];
      var s = h.slice();
      for (var i = 0; i < 80; i++) {
        var p = at + i * 4;
        w[i] = i < 16 ? (bytes[p] << 24) | (bytes[p + 1] << 16) | (bytes[p + 2] << 8) | bytes[p + 3] : rol(w[i - 3] ^ w[i - 8] ^ w[i - 14] ^ w[i - 16], 1);
        var f = i < 20 ? (s[1] & s[2]) | (~s[1] & s[3]) : i < 40 || i >= 60 ? s[1] ^ s[2] ^ s[3] : (s[1] & s[2]) | (s[1] & s[3]) | (s[2] & s[3]);
        var t = (rol(s[0], 5) + f + s[4] + [0x5a827999, 0x6ed9eba1, 0x8f1bbcdc, 0xca62c1d6][Math.floor(i / 20)] + w[i]) | 0;
        s = [t, s[0], rol(s[1], 30), s[2], s[3]];
      }
      h = h.map(function (v, k) { return (v + s[k]) | 0; });
    }
    return h.map(function (v) { return ("0000000" + (v >>> 0).toString(16)).slice(-8); }).join("");
  }

  var portraitEdges = {};
  function portraitEdge(path) {
    var name = path.split("/").pop();
    if (!hasOwn(portraitEdges, name)) {
      var key = sha1Hex(name).slice(0, 8);
      portraitEdges[name] = hasOwn(SHAPE_SRC.edges, key) ? SHAPE_SRC.edges[key] : PORTRAIT_FALLBACK;
    }
    return portraitEdges[name];
  }

  function shownPictures() {
    var pics = (root.tv && root.tv.canvas && root.tv.canvas.GamePictrue) || [];
    var out = [];
    for (var k in pics) {
      var pic = hasOwn(pics, k) ? pics[k] : null;
      if (!pic || pic.visible === false || pic.alpha === 0) continue;
      var path = normLogicalPath(pic._touqiLogicalUrl || pic.url);
      if (path) out.push({ pic: pic, path: path });
    }
    return out;
  }

  // 왼쪽 인물의 오른쪽 끝(없으면 0)과, 오른쪽 인물이나 머리 그림 틀의 왼쪽 끝(없으면 화면 끝). tools/apply_translations.py 의 PortraitStage.free 와 같은 셈이에요
  function portraitLimits() {
    var left = 0;
    var right = 960;
    shownPictures().forEach(function (p) {
      var x = Number(p.pic.x) || 0;
      if (p.path.indexOf("对话头像框") !== -1) {
        if (x >= 500) right = Math.min(right, x);
      } else if (x && p.path.indexOf("立绘") !== -1) {
        var edge = portraitEdge(p.path);
        var scale = Number(p.pic.scale_x) || 1;
        if (x > 0) right = Math.min(right, x + edge[0] * scale);
        else if (edge[1]) left = Math.max(left, x + edge[1] * scale);
      }
    });
    return { left: left, right: right };
  }

  // 영상 속 자막: 원래 글이 화면을 다 채우지 않는 그림 안에 통째로 놓였으면 그 그림의 칸을 돌려줘요. 글자를 키워도 여기를 지켜요
  function captionFrame(x0, y0, wide) {
    var found = null;
    shownPictures().forEach(function (p) {
      if (p.path.indexOf("graphics/half/") === -1 || p.path.indexOf("立绘") !== -1) return;
      var x = Number(p.pic.x) || 0;
      var y = Number(p.pic.y) || 0;
      var w = (Number(p.pic.width) || 0) * (Number(p.pic.scale_x) || 1);
      var h = (Number(p.pic.height) || 0) * (Number(p.pic.scale_y) || 1);
      if (w < 200 || w >= 900 || x0 < x || x0 + wide > x + w || y0 < y || y0 >= y + h) return;
      if (!found || x + w < found.right) found = { top: y, right: x + w };
    });
    return found;
  }

  // 엔진이 읽는 순서 그대로 글자를 펼쳐요. 빈칸도 한 자로 세요(bitMapFontArr 와 같은 번호). 모르는 표시가 있으면 null
  function readDialog(text) {
    var utils = root.utils;
    var left = utils.TextAnalysis(text);
    var lines = [[]];
    var index = 0;
    for (var guard = 0; left.length && guard < 4000; guard++) {
      var ch = left.charAt(0);
      var code = ch.charCodeAt(0);
      left = left.slice(1);
      if (code === 200) {
        lines.push([]);
      } else if (code >= 201 && code <= 211) {
        if (code === 211 || code === 206) return null;
        if (code >= 204 && code <= 207) continue;
        var m = /^\[([0-9, ]+)\]/.exec(left);
        if (!m) return null;
        left = left.slice(m[0].length);
        var n = parseInt(m[1], 10) - 1;
        if (code === 208) left = root.tv.system.vars.getVar(n) + left;
        else if (code === 209) left = root.tv.system.varsEx.getVar(n) + left;
        else if (code === 210) left = utils.madeString(root.tv.system.string.getVar(n), 0, 210) + left;
      } else {
        lines[lines.length - 1].push({ ch: ch, i: index++ });
      }
    }
    return index ? lines : null;
  }

  function lineWidth(line, look) {
    var end = line.length;
    while (end && line[end - 1].ch === " ") end--;
    var sum = 0;
    for (var i = 0; i < end; i++) {
      // 뒤에 글자가 없는 마지막 한 칸은 자간이 아닌 실제 글자 폭만 써요.
      var last = i === end - 1 && look.spacing;
      sum += glyphAdvance(line[i].ch, last ? { face: look.face, size: look.size, spacing: 0, wide: look.wide } : look);
    }
    return sum;
  }

  // 한 줄을 room 에 맞게 띄어쓰기에서 나눠요. 낱말 하나가 room 보다 길면 글자에서 나눠요
  function wrapLine(line, look, room) {
    if (lineWidth(line, look) <= room) return [line];
    var out = [];
    var now = [];
    line.forEach(function (g) {
      now.push(g);
      while (lineWidth(now, look) > room && now.length > 1) {
        var cut = -1;
        for (var i = now.length - 2; i > 0; i--) if (now[i].ch === " ") { cut = i; break; }
        var tail = cut > 0 ? now.slice(cut + 1) : now.slice(-1);
        out.push(cut > 0 ? now.slice(0, cut + 1) : now.slice(0, -1));
        now = tail;
      }
    });
    if (now.length) out.push(now);
    return out;
  }

  // 26칸 글자에 맞춰 나눴던 줄을 이어 붙여요. 다음 낱말이 안 들어가서 넘긴 줄만 잇고, 문장이 끝난 줄은 그대로 둬요
  function joinSoftLines(lines, all) {
    var plain = { face: null, size: GAME_CELL, spacing: 0 };
    var widest = Math.max.apply(null, lines.map(function (l) { return lineWidth(l, plain); }));
    var out = [];
    var joined = false;
    lines.forEach(function (line, k) {
      var prev = out[out.length - 1];
      var before = prev ? lines[k - 1] : null;
      var tail = before ? before.map(function (g) { return g.ch; }).join("").replace(/ +$/, "") : "";
      var word = [];
      for (var i = 0; i < line.length && line[i].ch !== " "; i++) word.push(line[i]);
      var head = word.map(function (g) { return g.ch; }).join("");
      var soft = tail && word.length && before[before.length - 1].ch === " " && !/^[-*·•※「『“"]/.test(line[0].ch) && !/^\d+[.)]$|:$/.test(head) && (all || !/[.!?…”」』:]$/.test(tail)) &&
        (all || joined || lineWidth(before, plain) + 9 + lineWidth(word, plain) > widest); // 앞줄을 이미 이었으면 그 문장이 끝날 때까지 이어요. 안 그러면 낱말 하나만 남은 줄이 생겨요
      joined = Boolean(soft);
      if (soft) out[out.length - 1] = prev.concat(line);
      else out.push(line);
    });
    return out;
  }

  // o = { x, y: 첫 글자 자리, look: { face, size, spacing }, step: 바라는 줄 간격, right, top, bottom, limit: 인물 앞, reflow, boxed: 꼴의 창 안인지, back: 꼴의 창 안에서 왼쪽으로 물러날 수 있는 끝(원작 자리) }
  // 돌려주는 값 = { at: [[x, y], …], chars, spacing, step, lines }
  function alignOffset(align, room, used) {
    var left = Math.max(0, room - used);
    return align === "right" ? left : align === "center" ? left / 2 : 0;
  }

  function planDialog(text, o) {
    var lines = readDialog(text);
    if (!lines) return null;
    while (lines.length > 1 && !lines[lines.length - 1].length) lines.pop();
    var custom = o.inset || o.paragraphGap || o.look.wordGap || (o.align && o.align !== "left") ||
      (o.originalSize && o.originalSize !== o.look.size);
    if (custom) {
      var tuned = solveDialog(lines, o, true);
      if (tuned) return tuned;
      // 여백과 간격을 먼저 양보해요. 그래도 넘치는 대사에서만 원래 크기로 돌아가요.
      var base = {};
      for (var k in o) if (hasOwn(o, k)) base[k] = o[k];
      base.inset = base.paragraphGap = 0;
      // 문단 간격은 아래 attempt에서 남는 높이만 써서 별도 재시도가 필요 없어요.
      if (o.inset || o.look.wordGap) {
        base.look = { face: o.look.face, spacing: o.look.spacing, size: o.look.size, wide: o.look.wide };
        var roomy = solveDialog(lines, base, true);
        if (roomy) return roomy;
      }
      base.look = { face: o.look.face, spacing: o.look.spacing, size: o.originalSize || o.look.size, wide: o.look.wide };
      return solveDialog(lines, base, false);
    }
    return solveDialog(lines, o, false);
  }

  function solveDialog(lines, o, custom) {
    var inset = custom ? o.inset || 0 : 0;
    var plain = { face: null, size: GAME_CELL, spacing: 0 };
    var wasWide = Math.max.apply(null, lines.map(function (l) { return lineWidth(l, plain); }));
    var wasBottom = o.y0 + (lines.length - 1) * FONT_LINE_STEP + GAME_CELL;
    // 원작이 쓰던 자리까지는 늘 써도 돼요. 그보다 넓힐 때만 창 끝과 인물 앞에서 멈춰요
    // 꼴의 창 안에서는 꼴의 끝을 지켜요. 원작 창 끝과 꼴의 창 끝이 다르기 때문이에요
    var x = o.x;
    var room = 0;
    var bottom = 0;
    var base = o.reflow && lines.length > 1 ? joinSoftLines(lines) : lines;

    function attempt(spacing, size, tight) {
      var look = { face: o.look.face, size: size, spacing: spacing, wide: o.look.wide };
      if (o.look.wordGap) look.wordGap = o.look.wordGap;
      var firstStep = custom ? Math.max(Math.ceil(size) + 1, o.step) : o.step;
      var least = Math.min(firstStep, look.face ? size + LINE_AIR : tight ? size : Math.max(size, 30));
      var rows = [];
      var paragraph = [];
      base.forEach(function (l, index) {
        (l.length ? wrapLine(l, look, room) : [l]).forEach(function (line) {
          rows.push(line);
          paragraph.push(index);
        });
      });
      var n = rows.length - 1;
      var wide = Math.max.apply(null, rows.map(function (l) { return lineWidth(l, look); }));
      for (var step = firstStep; step >= least; step--) {
        var total = n * step + size;
        var space = bottom - Math.min(o.top, o.y) - total;
        if (space < 0) continue;
        // 원래 문단 사이에만 남는 높이만큼 벌려요. 자동으로 접힌 줄은 같은 문단이에요.
        var gap = custom && paragraph[n] ? Math.min(o.paragraphGap || 0, Math.floor(space / paragraph[n])) : 0;
        var extra = gap * paragraph[n];
        var up = Math.max(0, o.y + total + extra - bottom);
        return { rows: rows, look: look, step: step, y: o.y - up, fits: wide <= room + 0.5,
          paragraph: paragraph, gap: gap, extra: extra };
      }
      return null;
    }

    var want = o.look.spacing;
    // 첫 글자를 start 에 놓고 들어가는 모습을 찾아요. 자간 · 줄 간격 · 글자 크기 차례로 줄여 봐요
    function solve(start, all, small) {
      x = start;
      room = Math.max(o.boxed ? Math.min(o.x0 + wasWide, o.right) : o.x0 + wasWide, Math.min(o.right, o.limit)) - x;
      if (custom) {
        // 인물 앞까지 남은 폭이 더 좁아도 원래 대사가 차지하던 자리는 창 안에서 지켜요.
        room = Math.min(room, o.right - start) - 2 * inset;
        x += inset;
        if (room < o.look.size) return null;
      }
      bottom = o.boxed ? o.bottom : Math.max(o.bottom, Math.min(540, wasBottom));
      var got = null;
      if (o.look.face) {
        var originalRows = base;
        if (all) base = joinSoftLines(lines, true);
        var tight = Math.min(want, FACE_TIGHTEST);
        for (var size = o.look.size; !got && size >= Math.min(o.look.size, PLAN_SMALLEST); size--) {
          for (var t = want; !got; t = Math.max(tight, t - 1)) {
            got = attempt(t, size);
            if (got && !got.fits && (t > tight || size > PLAN_SMALLEST)) got = null;
            if (t <= tight) break;
          }
        }
        base = originalRows;
        return got;
      }
      var cell = small || o.look.size;
      got = narrow(cell);
      // 꼴의 창에 네 줄이 안 들어가면, 다음 낱말이 안 들어가서 넘긴 줄을 이어요(all 이면 문장이 끝난 줄도).
      // 그래도 안 되면 줄을 글자 높이까지 붙여요. 안 그러면 첫 줄이 이름표를 덮어요
      if ((!got || !got.fits) && o.boxed) {
        bottom = Math.max(bottom, BOX_BOTTOM);
        var given = base;
        base = joinSoftLines(lines, all);
        if (base.length < given.length) got = narrow(cell);
        if (!got || !got.fits) {
          got = narrow(cell, true);
          if (got) got.tight = got.step < got.look.size + LINE_AIR;
        }
        base = given;
      }
      return got;
    }

    // 자간을 조금씩 좁혀 가며 줄을 붙이지 않고 들어가는 모습을 찾아요
    function narrow(size, tight) {
      var got = null;
      var floor = Math.min(tight ? -4 : -2, want);
      for (var sp = want; !got; sp--) {
        got = attempt(sp, size, tight);
        if (got && !got.fits && sp > floor) got = null;
        if (!got && sp <= floor) break;
      }
      return got;
    }

    // 자리를 옮겨 다시 풀어요. 나아지지 않으면 시작 자리와 폭도 앞의 답에 맞게 되돌려요
    function retry(start, all, small) {
      var was = [x, room, bottom];
      var next = solve(start, all, small);
      var air = function (g) { return g.step - g.look.size; };
      // 줄 사이 여유가 충분하면 글자 크기부터 지켜요. 똑같으면 처음 자리에 남아요.
      var wider = next && got && (Math.min(air(next), LINE_AIR) - Math.min(air(got), LINE_AIR) ||
        next.look.size - got.look.size || next.look.spacing - got.look.spacing || next.step - got.step) > 0;
      if (next && (!got || (next.fits && (!got.fits || wider)))) got = next;
      else {
        x = was[0];
        room = was[1];
        bottom = was[2];
      }
    }

    // 원작 창은 왼쪽 인물의 옷자락과 여덟 칸까지 겹쳐요. 글꼴 파일로 그리는 대사는 획이 닿지 않게
    // 인물 바깥에 놓아요. 도트 · 스킨과 원래부터 인물 위에 뜨는 해설은 그대로 둬요.
    var start = o.x;
    if (!o.boxed && o.look.face && o.look.face.engine && o.left && o.y0 >= 340 && start >= o.left - PORTRAIT_GAP) {
      start = Math.max(start, o.left + 3);
    }
    var got = solve(start);
    if (start !== o.x && (!got || !got.fits)) got = solve(o.x);
    if (o.boxed) {
      // 이름 줄에 맞춰 들여 놓은 글이 그대로 안 들어가거나 줄을 붙여야 하면 원작 자리(back)까지만 물러나요.
      // 그보다 왼쪽은 창 안이어도 인물이 서 있거나 이름표와 떨어져요. 그래도 줄을 붙여야 하면 문장이 끝난 줄까지 이어요
      var well = function () { return got && got.fits && !got.tight; };
      var asked = function () { return well() && got.look.size === o.look.size && got.look.spacing === want; };
      if (o.back < o.x && !asked()) retry(o.back);
      if (!well()) {
        retry(o.x, true);
        if (o.back < o.x && !asked()) retry(o.back, true);
        // 원작 자리 안에 정말 안 들어가는 긴 글이에요. 글자를 조금씩 줄여서 줄 사이를 벌려요
        for (var small = o.look.size - 1; !o.look.face && !well() && small >= PLAN_SMALLEST; small--) {
          retry(o.x, true, small);
          if (o.back < o.x && (!well() || got.look.spacing < want)) retry(o.back, true, small);
        }
      }
      // 강제로 나눈 다섯 줄이 최소 크기로도 안 들어갈 때만 아래쪽 여백까지 써요.
      if (!got && o.look.face) {
        bottom = 540;
        for (var pass = 0; !got && pass < 2; pass++) {
          if (pass) {
            if (!(o.back + inset < x)) break;
            room += x - o.back - inset;
            x = o.back + inset;
          }
          for (var gap = want; !got && gap >= Math.min(want, FACE_TIGHTEST); gap--) {
            got = attempt(gap, Math.min(o.look.size, PLAN_SMALLEST));
            if (got && !got.fits) got = null;
          }
        }
      }
      if (!got) x = Math.max(o.back, Math.min(x, o.right - wasWide));
    }
    if (custom && (!got || !got.fits)) return null;
    if (!got) {
      // 그래도 안 되면 원문 줄 그대로, 원작 간격으로 놓아요
      got = { rows: lines, look: { face: o.look.face, size: o.look.size, spacing: 0, wide: o.look.wide }, step: Math.min(o.step, FONT_LINE_STEP), y: o.y };
      got.y = Math.min(got.y, Math.max(o.y0, bottom - (lines.length - 1) * got.step - o.look.size));
    }
    // 한 줄이 넓어져 줄 수가 줄면, 줄어든 만큼의 절반을 내려서 창 가운데에 둬요
    var fewer = lines.length - got.rows.length;
    if (o.boxed && fewer > 0) got.y = Math.max(got.y, Math.min(got.y + fewer * got.step / 2, bottom - (got.rows.length - 1) * got.step - got.look.size - (got.extra || 0)));
    var plan = { at: [], chars: [], spacing: got.look.spacing, step: got.step, lines: got.rows.length, look: got.look, dead: false };
    var snap = o.look.face || (o.look.wide || 1) !== 1 || got.look.size !== GAME_CELL ? 2 : 1; // 반 칸까지 써요(52칸 글자의 한 점)
    got.rows.forEach(function (row, n) {
      var left = x + (custom ? alignOffset(o.align, room, lineWidth(row, got.look)) : 0);
      var top = got.y + n * got.step + (got.gap ? got.gap * got.paragraph[n] : 0);
      row.forEach(function (g) {
        plan.at[g.i] = [Math.round(left * snap) / snap, Math.round(top)];
        plan.chars[g.i] = g.ch;
        left += glyphAdvance(g.ch, got.look);
      });
    });
    return plan;
  }
