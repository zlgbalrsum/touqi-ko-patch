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

  // 엔진은 상품 설명을 글자 수대로 잘라 낱말 가운데나 쉼표 앞에서 줄이 바뀌어요. 칸 폭에 맞춰 띄어쓰기에서 먼저 나눠요.
  function mallLines(spec, width) {
    var sizes = {};
    function measure(word) {
      if (hasOwn(sizes, word)) return sizes[word];
      var el = root.SALText(word);
      try {
        if (spec.font) root.SAL_setTextFont(el, spec.font);
        if (spec.fontSize) root.SAL_setTextFontSize(el, spec.fontSize);
        var size = root.SAL_getTextSize(el);
        return (sizes[word] = size ? Number(size[0]) : NaN);
      } finally {
        if (typeof root.SAL_destroyElement === "function") root.SAL_destroyElement(el);
      }
    }
    // 빈칸만으로는 폭을 못 재는 엔진도 있어서 글자 사이에 넣어 재요
    var gap = measure("가 가") - 2 * measure("가");
    if (!(gap >= 0) || !isFinite(gap)) return spec.text;
    return spec.text.split("\n").map(function (line) {
      if (!/\S /.test(line)) return line;
      var lead = /^ */.exec(line)[0]; // 들여쓴 줄은 첫 낱말에 붙여 둬요
      var rows = [], now = "", used = 0, failed = false;
      line.slice(lead.length).replace(/ +$/, "").split(" ").forEach(function (word) {
        var w = word ? measure(word) : 0;
        if (!now && !rows.length) {
          word = lead + word;
          w += gap * lead.length;
        }
        if (!isFinite(w) || w > width) failed = true; // 낱말 하나가 칸보다 길면 그 줄은 엔진에 맡겨요
        if (now && used + gap + w > width) {
          rows.push(now);
          now = word;
          used = w;
        } else {
          used += now ? gap + w : w;
          now = now ? now + " " + word : word;
        }
      });
      rows.push(now);
      return failed || rows.length < 2 ? line : rows.join("\n");
    }).join("\n");
  }

  if (typeof root.createText === "function" && ["SALText", "SAL_setTextFont", "SAL_setTextFontSize", "SAL_getTextSize"].every(function (n) {
    return typeof root[n] === "function";
  })) {
    var createMallText = root.createText;
    root.createText = function (spec) {
      var width = spec && spec.pos ? Number(spec.pos.width) : 0;
      if (!(width > 0) || typeof spec.text !== "string" || !/ /.test(spec.text)) return createMallText.apply(this, arguments);
      var was = spec.text;
      try { spec.text = mallLines(spec, width - 2); } catch (err) {
        if (hookErrors.length < 20) hookErrors.push("mall text: " + err.message);
      }
      try { return createMallText.apply(this, arguments); } finally { spec.text = was; }
    };
  }
