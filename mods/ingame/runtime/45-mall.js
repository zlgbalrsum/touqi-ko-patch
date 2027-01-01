  // 상점 목록에서만 금액을 상품명과 같은 여백으로 오른쪽에 맞춰요.
  // 43-sharp-text가 장평을 반영하고 창 배율을 걷어 낸 논리 폭을 돌려줘요.
  function alignMallPrice(row) {
    var item = row.itemData;
    var name = row.itemNameText, price = row.itemPriceText;
    if (!item || !name || !price || !item.itemViewBGSize || !item.itemNamePos || !item.itemPricePos) return;
    if (root.mallUnit !== "위안" || item.itemDiscount > 0 || root.mallPriceType) {
      if (row._touqiPriced === price) {
        root.SAL_setElementScale(price, 1, 1);
        root.SAL_setPosition(price, item.itemPricePos.x, item.itemPricePos.y);
        row._touqiPriced = null;
      }
      return;
    }
    var margin = item.itemNamePos.x;
    var end = item.itemViewBGSize.w - margin;
    var nameSize = root.SAL_getTextSize(name), priceSize = root.SAL_getTextSize(price);
    if (!nameSize || !priceSize) return;
    var w = priceSize[0], room = Math.floor(end - margin - nameSize[0] - 12);
    if (!(w > 0 && nameSize[0] > 0 && room > 0) || !isFinite(w) || !isFinite(room)) return;
    // 큰 금액에서 작은 금액으로 돌아올 때는 가로 축소도 풀어요.
    root.SAL_setElementScale(price, Math.min(1, room / w), 1);
    root.SAL_setPosition(price, Math.floor(end - Math.min(room, w)), item.itemPricePos.y);
    row._touqiPriced = price;
  }

  function showMallPrice(row) {
    try { alignMallPrice(row); } catch (err) {
      if (hookErrors.length < 20) hookErrors.push("price: " + err.message);
    }
  }

  if (typeof root.SGameNewMallItem === "function" && typeof root.SAL_getTextSize === "function" &&
      typeof root.SAL_setPosition === "function" && typeof root.SAL_setElementScale === "function") {
    var OriginalMallItem = root.SGameNewMallItem;
    root.SGameNewMallItem = function () {
      OriginalMallItem.apply(this, arguments);
      var update = this.update;
      showMallPrice(this);
      if (typeof update === "function") this.update = function () {
        var result = update.apply(this, arguments);
        showMallPrice(this);
        return result;
      };
    };
    root.SGameNewMallItem.prototype = OriginalMallItem.prototype;
  }

  // ---- 칸을 정해 준 글(상점 설명 · 안내창 · 의상 설명)의 줄바꿈 ----
  // 엔진은 칸(SAL_setElementSize) 끝에서 글자 수대로 잘라 낱말 가운데나 쉼표 앞에서 줄이 바뀌어요. 띄어쓰기에서 먼저 나눠요
  function breakAtSpaces(text, width, measure) {
    return text.split("\n").map(function (line) {
      if (!/\S /.test(line) || !(measure(line) > width + 0.01)) return line;
      var lead = /^ */.exec(line)[0]; // 들여쓴 줄은 첫 낱말에 붙여 둬요
      var rows = [], now = "";
      var fits = line.slice(lead.length).replace(/ +$/, "").split(" ").every(function (word, n) {
        var next = n ? now + " " + word : lead + word;
        if (!n || measure(next) <= width - 1) {
          now = next;
        } else {
          rows.push(now);
          now = word;
        }
        return now !== word || measure(word) <= width; // 낱말 하나가 칸보다 길면 그 줄은 엔진에 맡겨요
      });
      return fits ? rows.concat(now).join("\n") : line;
    }).join("\n");
  }

  (function () {
    var need = ["SALText", "SAL_setElementSize", "SAL_setTextFontSize", "SAL_getTextSize", "SAL_resetElement"];
    if (!need.every(function (n) { return typeof root[n] === "function"; })) return;
    var make = root.SALText;
    var setBox = root.SAL_setElementSize;
    var setSize = root.SAL_setTextFontSize;
    var setFont = root.SAL_setTextFont;
    var reset = root.SAL_resetElement;
    var boxed = makeElementStore(); // 글 → { raw: 게임이 적은 글, shown: 줄을 나눈 글, font, size, width }

    function broken(el, st) {
      if (!(st.width > 0) || !/\S /.test(st.raw)) return st.raw;
      var sharp = sharpEls.get(el);
      try {
        return withFileFace(sharp && sharp.face, function () {
          return breakAtSpaces(st.raw, st.width, function (text) {
            var probe = make(text);
            try {
              if (st.font && typeof setFont === "function") setFont(probe, st.font);
              if (st.size) setSize(probe, st.size);
              return Number(root.SAL_getTextSize(probe)[0]);
            } finally {
              if (typeof root.SAL_destroyElement === "function") root.SAL_destroyElement(probe);
            }
          });
        });
      } catch (err) {
        if (hookErrors.length < 20) hookErrors.push("box text: " + err.message);
        return st.raw;
      }
    }
    function flow(el, st) {
      var next = st && st.width ? broken(el, st) : null;
      if (next !== null && next !== st.shown) reset(el, st.shown = next);
    }

    root.SALText = function (text, _font, useBitmap) {
      var el = make.apply(this, arguments);
      if (el && !useBitmap) boxed.set(el, { raw: String(text), shown: String(text) });
      return el;
    };
    if (typeof setFont === "function") {
      root.SAL_setTextFont = function (el, font) {
        var res = setFont.apply(this, arguments);
        var st = boxed.get(el);
        if (st) {
          st.font = font;
          flow(el, st);
        }
        return res;
      };
    }
    root.SAL_setTextFontSize = function (el, size) {
      var res = setSize.apply(this, arguments);
      var st = boxed.get(el);
      if (st) {
        st.size = size;
        flow(el, st);
      }
      return res;
    };
    root.SAL_setElementSize = function (el, width) {
      var res = setBox.apply(this, arguments);
      var st = boxed.get(el);
      if (st) {
        st.width = Number(width);
        flow(el, st);
      }
      return res;
    };
    root.SAL_resetElement = function (el, next) {
      var st = typeof next === "string" ? boxed.get(el) : null;
      if (!st) return reset.apply(this, arguments);
      st.raw = next;
      st.shown = st.width ? broken(el, st) : next;
      return reset.call(this, el, st.shown);
    };
  })();
