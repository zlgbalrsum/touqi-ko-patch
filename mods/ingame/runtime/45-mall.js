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
