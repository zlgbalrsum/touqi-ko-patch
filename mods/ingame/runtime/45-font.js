  // =========================================================================
  // 45. 글꼴 — 게임이 켜질 때 글꼴 파일을 고른 것으로 바꿔 읽어요
  //   재료는 tools/bake_fonts.py 가 구워요: fonts/<글꼴>/{26,18}.xfi 와 <굵기·크기>/ 그림,
  //   그리고 여러 글꼴이 같이 쓰는 셋째 장 fonts/shared/<sans|serif>/<굵기·크기>/26-3.png.
  //   한 벌에서 하나라도 없거나 깨졌으면 원래 도트 글꼴을 읽어요. 글꼴을 못 읽으면 게임이 켜지다 멈춰요
  // =========================================================================
  var FONT_LINE_STEP = 39; // 엔진이 정한 줄 간격(26 의 1.5배)
  var FONT_SERIF = { notoserif: true, gowunbatang: true }; // 메움 글자를 명조로 쓰는 글꼴
  var FONT_PATH = /^font\/fusion pixel monospaced\$(26|18)(?:\$([1-3]))?\.(xfi|png)$/;

  // 처음 글꼴을 읽을 때 정하고 이번 실행 동안 안 바꿔요. 그래야 저장 화면만 다른 글꼴이 되는 일이 없어요
  var fontPick = null;

  function fontVariant(c) {
    return (c.fontWeight === "bold" ? "bold" : "regular") + (c.fontSize === "large" ? "-large" : "");
  }

  function fontFiles(id, variant) {
    var base = "fonts/" + id + "/";
    return {
      "26": base + "26.xfi",
      "26-1": base + variant + "/26-1.png",
      "26-2": base + variant + "/26-2.png",
      "26-3": "fonts/shared/" + (FONT_SERIF[id] ? "serif" : "sans") + "/" + variant + "/26-3.png",
      "18": base + "18.xfi",
      "18-1": base + variant + "/18-1.png"
    };
  }

  function pickFont(c) {
    var pick = { font: c.font, fontWeight: c.fontWeight, fontSize: c.fontSize, files: null, unread: {} };
    if (c.font === "pixel") return pick;
    var want = fontFiles(c.font, fontVariant(c));
    var found = {};
    for (var k in want) {
      if (!hasOwn(want, k)) continue;
      found[k] = probeModFile(want[k]);
      if (!found[k]) {
        hookErrors.push("font: " + want[k] + " 이 없어서 도트 글꼴로 켰어요");
        return pick;
      }
    }
    pick.files = found;
    return pick;
  }

  addPathResolver(function (norm, c) {
    var m = FONT_PATH.exec(norm);
    if (!m) return "";
    if (!fontPick) fontPick = pickFont(c);
    if (!fontPick.files || fontPick.unread[m[1]]) return "";
    return fontPick.files[m[2] ? m[1] + "-" + m[2] : m[1]] || "";
  });

  // 글꼴은 첫 화면보다 먼저 읽혀요. 「다시 켜면 적용」 은 그때 읽은 값과 견줘요
  var fontStamped = false;
  onTick(function () {
    if (fontStamped || !fontPick || !bootCfg) return;
    fontStamped = true;
    ["font", "fontWeight", "fontSize"].forEach(function (k) { bootCfg[k] = fontPick[k]; });
  });

  // 머리 20바이트(가로 칸 · 세로 칸 · 칸 너비 · 칸 높이 · 글자 수) 뒤에 글자마다 14바이트예요
  function xfiLooksRight(buf, cell) {
    if (!buf || typeof buf.byteLength !== "number" || typeof DataView !== "function") return true; // 못 보면 엔진에 맡겨요
    if (buf.byteLength < 20) return false;
    var v = new DataView(buf);
    var perPage = v.getInt32(0, true) * v.getInt32(4, true);
    var count = v.getInt32(16, true);
    return v.getInt32(8, true) === cell && v.getInt32(12, true) === cell && count > 0 &&
      count <= perPage * (cell === 26 ? 3 : 1) && buf.byteLength === 20 + 14 * count;
  }

  if (typeof root.ORead === "function" && typeof root.SAL_request === "function") {
    var OrigORead = root.ORead;
    root.ORead = function (url, done) {
      var args = arguments;
      var cell = fontPick && fontPick.files ? (url === fontPick.files["26"] ? 26 : url === fontPick.files["18"] ? 18 : 0) : 0;
      if (!cell) return OrigORead.apply(this, args);
      var self = this;
      root.SAL_request(url, "get", "arraybuffer", function (status, buf) {
        var ok = false;
        try {
          ok = status === 200 && xfiLooksRight(buf, cell);
        } catch (_e) {}
        if (ok) {
          OrigORead.apply(self, args);
          return;
        }
        fontPick.unread[cell] = true;
        hookErrors.push("font: " + url + " 을 못 읽어서 도트 글꼴로 켰어요");
        OrigORead.call(self, root.fileListFato("font/Fusion Pixel monospaced$" + cell + ".xfi"), done);
      });
    };
    root.ORead.prototype = OrigORead.prototype;
  }
