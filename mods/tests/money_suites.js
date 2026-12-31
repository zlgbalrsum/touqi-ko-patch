"use strict";
// 실제 상점 항목을 가짜 그림판에 올려요. 결제나 사용자 자료는 쓰지 않아요.
const assert = require("node:assert/strict");
process.env.REAL_ENGINE = process.env.PATCHED_ENGINE;
const { buildReal } = require("./real_engine_harness.js");
let checks = 0;
function shop(cfg, dpi, runtime, client = 7, faces = true) {
  const r = buildReal(cfg, { faces, have: ["fonts/engine"], runtime, edit: source => {
    const marker = "var sharpK = SHARP_GUESS;";
    assert.ok(source.includes(marker));
    return source.replace(marker, "var sharpK = " + dpi + ";");
  }});
  r.run(`
    clientType = ${client};
    mallUnit = "위안";
    tv.gameNewMall = { flowerPicUrl: "" };
    GloableData.getInstance().getItemPurchaseInfoById = function () { return null; };
    GloableData.getInstance().getEncryptionInt = function (n) { return n; };
    buyAction = function () { throw Error("구매하면 안 돼요"); };
    function font(size) { return {font:"", fontColor:SALColor(255,255,255), fontSize:size}; }
    var row = {
      itemId:1, itemStatus:0, itemType:1, itemName:"호감팩", itemNameFontPro:font(21), itemNamePos:{x:19, y:192},
      itemPoint:{x:350, y:150}, itemPrice:1, itemPriceFontPro:font(18), itemPricePos:{x:223,y:195},
      itemViewBg:"bg.png", itemViewBGSize:{w:273,h:281}, itemPic:"pic.png", itemPicPos:{x:0,y:24},
      itemPicSize:{w:160,h:160}, itemPicBg:"picbg.png", itemPicBgSize:{w:160,h:160}, itemPicBgPos:{x:0,y:24},
      itemDisabledPic:"no.png", itemEnablePic:"yes.png", itemCommityBtn:{index:0,x:56,y:246},
      itemDesc:"설명", itemDescSize:{x:0,y:19,width:245,height:24}, itemDescFontPro:font(18), itemPriceFlowerPos:{x:0,y:0}
    };
    var listing = new SGameNewMallItem(row,SALContainer());
  `);
  const map = faces && JSON.parse(require("node:fs").readFileSync(process.env.FACES,"utf8")).wide;
  const span = (node) => {
    // 폭을 맞춘 뒤의 왼쪽·오른쪽 끝을 실제 글꼴 표와 그리기 배율로 따로 재요.
    const units = faces ? node.text.split("").reduce((n,ch) => n + (map[ch] || 0.5), 0) : node.text.length;
    const width = node.sx * node.size * units;
    return {left:node.x, right:node.x+width, width};
  };
  return { r, span, listing: r.ctx.listing };
}
const before = shop({}, 2, false);
assert.ok(before.span(before.listing.itemPriceText).right > 266, "이전 판에서 오른쪽 금을 넘지 않아요");
for (const cfg of [{}, { sharpText:false }, {textWide:70}, {textWide:110,letterSpacing:6,fontWeight:"bold"}, {paused:true}]) {
  for (const client of [7,3]) for (const faces of [true,false]) for (const dpi of [1,1.5,2,3,4]) {
    const {r,span,listing} = shop(cfg, dpi, true, client, faces);
    const position = JSON.stringify(r.ctx.row);
    const start = span(listing.itemPriceText);
    const normal = listing.itemPriceText.sx;
    const name = span(listing.itemNameText);
    for (const price of [null,0,1,99,888,1234567,999999999,1]) {
      if (price !== null) r.run("row.itemPrice = " + price + "; listing.update();");
      const cost = listing.itemPriceText, result = span(cost);
      const hint = JSON.stringify({cfg, client, faces, dpi, price, result, name});
      assert.equal(cost.text, " " + (price ?? 1) + "위안", hint);
      assert.equal(cost.y, 195, hint);
      assert.ok(result.width > 0 && result.right <= 254.01 && result.right > 252, hint);
      assert.ok(result.left >= name.right + 11.99, hint);
      assert.ok(Math.abs(cost.sy * cost.size - 18) < 0.001, hint);
      if (price === 1) assert.deepEqual(result,start);
      checks++;
    }
    r.run("row.itemPrice = 1;");
    assert.equal(JSON.stringify(r.ctx.row), position);
    r.run("var savedSize=SAL_getTextSize; var failedSize=NaN; SAL_getTextSize=function(){return [failedSize, 18]; };");
    for (const bad of [0, -1, NaN, Infinity]) {
      r.ctx.failedSize = bad;
      r.run("listing.update()");
      assert.ok(Number.isFinite(listing.itemPriceText.x) && listing.itemPriceText.sx > 0);
    }
    r.run("SAL_getTextSize=savedSize; listing.update()");
    assert.deepEqual(span(listing.itemPriceText),start);
    r.run("row.itemPrice=999999999; listing.update()");
    const long = span(listing.itemPriceText);
    r.run("listing.update()");
    assert.deepEqual(span(listing.itemPriceText),long);
    r.run('mallUnit="개"; row.itemPrice=1; listing.update()');
    assert.equal(listing.itemPriceText.x, 223);
    assert.equal(listing.itemPriceText.sx, normal);
    assert.equal(listing.itemPriceText.text, " 1개");
    r.run('mallUnit="위안"; listing.update()');
    assert.deepEqual(span(listing.itemPriceText),start);
    r.run("row.itemDiscount=1; row.itemDiscountPrice=0; listing.update()");
    assert.equal(listing.itemPriceText.x,223);
    assert.equal(listing.itemPriceText.sx,normal);
    r.run("row.itemDiscount=0; listing.update()");
    assert.deepEqual(span(listing.itemPriceText),start);
    assert.deepEqual(Array.from(r.run("__TOUQI_MODS__.getStatus().errors")), []);
  }
}
// 상품 설명은 낱말 가운데나 쉼표 앞이 아니라 띄어쓰기에서만 줄이 바뀌어요.
const DESC = "친구끼리 어찌 속이나요 (1팩당 자유 2포인트, 호감도 스토리 무관, 【자료】 어록만 해금)";
for (const runtime of [false, true]) for (const cfg of [{}, { sharpText:false }, { textWide:110, fontWeight:"bold" }, { paused:true }]) for (const faces of [true, false]) {
  const { r } = shop(cfg, 2, runtime, 7, faces);
  r.ctx.desc = DESC;
  r.run("var spec = {text:desc, font:'', fontSize:18, fontColor:SALColor(255,255,255), pos:{x:5,y:6,width:200,height:200}}; var made = createText(spec); var short = createText({text:'짧은 말', fontSize:18, fontColor:SALColor(255,255,255), pos:{x:5,y:6,width:200,height:200}}); var name = createText({text:desc, fontSize:18, fontColor:SALColor(255,255,255), pos:{x:5,y:6}});");
  const lines = r.ctx.made.text.split("\n");
  assert.equal(lines.join(" "), DESC);
  assert.equal(r.ctx.spec.text, DESC);
  assert.equal(r.ctx.name.text, DESC);
  assert.equal(r.ctx.short.text, "짧은 말");
  if (runtime) {
    assert.ok(lines.length > 2, r.ctx.made.text);
    for (const line of lines) {
      r.ctx.line = line;
      assert.ok(r.run("SAL_getTextSize(createText({text:line, font:'', fontSize:18, fontColor:SALColor(255,255,255)}))[0]") <= 200, line);
    }
    assert.deepEqual(Array.from(r.run("__TOUQI_MODS__.getStatus().errors")), []);
    // 들여쓰기와 줄 끝 빈칸은 그대로 두고, 너무 긴 낱말이 있는 줄만 엔진에 맡겨요.
    const put = (text) => { r.ctx.desc = text; r.run("made = createText({text:desc, font:'', fontSize:18, fontColor:SALColor(255,255,255), pos:{x:5,y:6,width:200,height:200}})"); return r.ctx.made.text; };
    for (const same of ["  안내 문구", "가나다라마바사아자 ", "짧은 말", ""]) assert.equal(put(same), same);
    const mixed = put("━".repeat(40) + "\n" + DESC).split("\n");
    assert.equal(mixed[0], "━".repeat(40));
    assert.deepEqual(mixed.slice(1), lines);
    assert.ok(put("  " + DESC).startsWith("  친구끼리"));
  } else assert.equal(lines.length, 1);
  checks++;
}
// 주문은 만들지 않고 결과 안내창만 열어요.
for (const client of [7, 3]) {
  const {r} = shop({}, 2, true, client);
  const Result = r.ctx.PurchaseResultMessage;
  let calls = 0;
  for (const name of ["SAL_request", "SAL_sendMessage", "SAL_recharge", "SAL_payMoney", "SAL_setStorage", "proceedCreateOrder"]) {
    r.ctx[name] = () => { calls++; throw Error("통신이나 저장을 시도했어요"); };
  }
  r.run("gLoadAssets.isNeedLoad = function () { return true; }; tv.scene = new SGameNewMall(0);");
  assert.ok(r.run("tv.scene instanceof SGameNewMall"));
  for (const [args, message] of [[[1], "구매했어요"], [[0, 0], "구매하지 못했어요"],
      [[1, 1], "받았어요"], [[0, 1], "받지 못했어요"]]) {
    r.ctx.tv.scene.showStatusView(...args);
    const notice = r.ctx.tv.scene.mallContainer.kids.at(-1);
    assert.equal(notice.kids.find((e) => e.kind === "text").text, message);
    assert.equal(notice.kids.find((e) => e.kind === "button").text, "확인");
    assert.equal(r.ctx.PurchaseResultMessage, Result);
  }
  r.ctx.PurchaseResultMessage = function () { throw Error("안내창 중단"); };
  const interrupted = r.ctx.PurchaseResultMessage;
  assert.throws(() => r.ctx.tv.scene.showStatusView(1), /안내창 중단/);
  assert.equal(r.ctx.PurchaseResultMessage, interrupted);
  assert.equal(calls, 0);
}
const notices = require("./notice_suites.js")();
assert.equal(notices, 76);
console.log(JSON.stringify({ok:true, checks, notices}));
