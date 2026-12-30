"use strict";
// 주문과 통신은 막고, 가상 오류에 대해 엔진이 실제로 띄운 안내와 숫자를 확인해요.
const assert = require("node:assert/strict");
const { buildReal } = require("./real_engine_harness.js");

module.exports = function testNotices() {
  let checked = 0;
  for (const client of [7, 3]) for (const cfg of [{}, { v: 3, textWide: 110, font: "notosans" }]) {
    const r = buildReal(cfg, {
      faces: true, have: ["fonts/engine", "fonts/faces"],
      edit: (source) => "var alerts = []; SAL_alert = function (text) { alerts.push(text); return 9; };\n" + source
    });
    r.start();
    r.tick();
    let blocked = 0;
    const stop = () => { blocked++; throw Error("통신이나 저장을 시도했어요"); };
    for (const k of ["SAL_request", "SAL_sendMessage", "SAL_Login", "SAL_payMoney", "SAL_recharge",
      "buyAction", "proceedCreateOrder", "SAL_setStorage", "SAL_openUrl", "SAL_callInput"]) r.ctx[k] = stop;
    r.ctx.clientType = client;
    r.run('gLoadAssets.isNeedLoad = function () { return true; }; hasFileItem = function () { return false; };' +
      'sLoading = { showMask: function () {}, hideMask: function () {} }; tv.data.System.SaveData = { fontSize: 18 };' +
      'tv.gameNameBin = { inputBoxNumList:[[]], viewport:{width:500,height:400}, spanRow:50, row:2, col:4, dictList:[] };' +
      'var statusCode = -1; serverAjax = {sendGetAjaxJSON: function (_, ok, fail) {' +
      '  if (statusCode < 0) fail(); else ok({status:statusCode, data:statusCode === 0 ? [] : {ori:[],replace:[]}});' +
      '}}; webConfig = {GET_FONT_BLACK_WORDS:"test:", GET_FONT_SKETCH:"test:"};' +
      'var rename = new SGameName(0,"x,x,x",1); rename.getAllInputStr = function () { return "abc"; };' +
      'var slots = new SSavefile(false,true);');
    const hint = (source, expected) => {
      r.run("hintMessage = new CHintMessage;" + source);
      const node = r.ctx.hintMessage.message;
      assert.equal(node.text, expected);
      assert.ok(node.textWidth + 30 < 960);
      checked++;
    };
    hint("tv.scene = {closeView:function(){}}; GloableData.getInstance().getMallAllItemsErrorCallBack()",
      "상점 정보를 불러오지 못했어요.");
    hint("statusCode=-1; rename.blackWords()", "연결이 끊겨 이름을 바꿀 수 없어요.");
    hint("statusCode=0; rename.blackWords()", "사용할 수 없는 표현이 있어요.");
    hint('statusCode=-1; rename.getNeedCreateFont=function(){return "x"}; rename.setAllInputStr()', "인터넷 연결을 확인해 주세요.");
    hint('statusCode=-1; slots.dirtyWords("abc",0,null)', "연결이 끊겨 이름을 바꿀 수 없어요.");
    hint('statusCode=0; slots.dirtyWords("abc",0,null)', "사용할 수 없는 표현이 있어요.");
    hint("offline=true; GloableData.getInstance().isLoginStatus=function(){return true}; slots.clickCloud()", "인터넷 연결을 확인해 주세요.");
    hint("offline=false; GloableData.getInstance().isLoginStatus=function(){return false}; slots.clickCloud()", "클라우드 저장은 로그인이 필요해요.");
    r.run('isM=false; statusCode=2; slots.dirtyWords("abc",0,null)');
    const dialog = r.ctx.slots.uiMessage;
    assert.equal(dialog.content.text, "금지된 말은 자동으로 바뀌어요.");
    assert.ok(dialog.content.textWidth <= 300 && dialog instanceof r.ctx.CommonMessage);
    checked++;

    // 결제 단추를 만들거나 누르지 않고 실패 안내만 표시해요.
    r.run('tv.scene={mallContainer:SALContainer(960,540)}; tv.gameNewMall={goodDetailPage:{}};' +
      'GloableData.getInstance().getItemPurchaseInfoById=function(){return null};' +
      'GloableData.getInstance().getEncryptionInt=function(v){return v};' +
      'createImage=function(){return new OBitmap("")}; createText=function(v){return new OText(v.text)};' +
      'var detail = new SGameNewMallBuyItem({itemId:1,itemType:1,itemPrice:1,itemDesc:"",' +
      'itemDescFontPro:{font:"",fontSize:18,fontColor:SALColor(0,0,0)}},false,0); detail.rechargeFail()');
    assert.equal(r.ctx.tv.scene.mallContainer.kids.at(-1).kids.find((k) => k.kind === "text").text, "충전하지 못했어요");
    checked++;
    r.run('tv.DataVer=0; DHeader=function(){}; DSystem=function(){}; DCharacter=function(){};' +
      'var empty = new DMain({},true); fileListFato=function(){return ""}');
    for (const id of [1, 54321]) {
      hint("empty.getStoryList([" + id + "],function(){})", "이야기 " + id + "번이 바뀌어 저장한 위치를 찾을 수 없어요.");
    }
    r.run("var splash=new SSplash(); splash.errNum=5; splash.getMapCallback(404,null)");
    assert.equal(r.ctx.alerts.pop(), "자료 목록을 불러오지 못했어요.");
    checked++;

    const queue = [];
    let reads = 0, done = 0;
    r.ctx.SAL_setTimeout = (fn, delay) => { assert.equal(delay, 2500); queue.push(fn); };
    r.ctx.SAL_request = (where, method, type, cb) => {
      assert.equal(where, "test-missing");
      reads++;
      queue.push(() => cb(404, null));
    };
    r.ctx.SAL_log = function () {};
    r.ctx.done = () => done++;
    r.run('errortimes=0; new ORead("test-missing",done)');
    for (let i = 0; i < 12 && queue.length; i++) queue.shift()();
    assert.deepEqual([reads, done, queue.length, blocked], [6, 1, 0, 0]);
    assert.deepEqual(Array.from(r.ctx.alerts), [1, 2, 3, 4, 5].map((n) => "자료를 읽지 못해 다시 시도해요 (" + n + "/5)"));
    checked += 5;
    assert.equal(r.ctx.SAL_alert("테스트 17"), 9);
    assert.equal(r.ctx.alerts.pop(), "테스트 17");
    hint('hintMessage.setHint("확인용 14", "", true, false)', "확인용 14");
    assert.ok(r.ctx.hintMessage.isStatic && !r.ctx.hintMessage.move);
    assert.equal(r.ctx.__TOUQI_MODS__.getStatus().errors.length, 0);
  }
  return checked;
};
