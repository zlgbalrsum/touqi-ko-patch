"use strict";
// 두칠 모드가 소유한 설정만 써요. 실제 네트워크와 게임 파일을 열지 않아요.
const assert = require("node:assert/strict");
const { buildHarness, FULL_DISK, openTab, plain } = require("./engine_harness.js");
const CFG = "touqi_mod_cfg";
const tests = {};
function stage() {
  let now=1000, writes=0, fail=false;
  const storage = {[CFG]:JSON.stringify({v:3,textColor:"cool",userExtension:{inside:"only_here"},looks:{"2":{textColor:"mint"}}})};
  const ctx=buildHarness(storage,FULL_DISK,null,{before(c){
    c.SAL_addTouchMove=(el,fn)=>{(el.touchMoves ||= []).push(fn);};
    c.Date=class extends Date{static now(){return now}};
    const put=c.SAL_setStorage;
    c.SAL_setStorage=(k,v)=>{if(k===CFG){if(fail)return false;writes++}return put(k,v)};
  }});
  ctx.tick=(ms=150)=>{now+=ms;ctx.oaudio.update()};
  ctx.writes=()=>writes;
  ctx.breakSave=(state)=>{fail=state};
  ctx.tick();
  return ctx;
}
function linkMock(ctx) {
  const server="b".repeat(24);
  const status = { sent:0,urls:new Set(),states:[],acks:[],pending:null, approved:false, pause:false, reply:null,
    samples:[], light:0, complete:0 };
  ctx.SAL_request=(address,method,type,cb)=>{
    if(!address.startsWith("http://127.0.0.1:28768/touqi-live/v1/")) return cb(404,null);
    status.sent++;
    // 같은 요청을 다시 받으면 같은 답(ack)을 또 보낼 수 있어요. 묻는 요청만 주소가 늘 달라야 해요.
    if (!address.includes("/ack?")) assert.ok(!status.urls.has(address), "같은 주소를 다시 쓰면 엔진이 앞선 답을 돌려줘요: " + address.slice(0, 90));
    status.urls.add(address);
    const url=new URL(address);
    const q=url.searchParams,route=url.pathname.split("/").at(-1);
    const response={v:1,server,session:q.get("session")};
    if(route==="hello") response.approved=status.approved;
    if(route==="poll"){
      status.samples.push(address.length);
      if(q.has("compact")){
        const [revision,view,values,masks]=JSON.parse(q.get("compact"));
        const available=Object.keys(values).sort().filter((_,i)=>masks[i]);
        status.states.push({revision,view,values,available});
        status.complete++;
      }else{
        assert.ok(Number(q.get("n"))>status.light);
        status.light=Number(q.get("n"));
        status.states.push(status.states.at(-1));
      }
      Object.assign(response,status.pending || {id:0});
      status.pending=null;
    }
    if(route==="ack")status.acks.push([Number(q.get("id")),q.get("result")]);
    if(route==="bye")status.ended=true;
    const answer=()=>cb(200,Uint8Array.from(Buffer.from(JSON.stringify(response))).buffer);
    if(status.pause)status.reply=answer;
    else answer();
  };
  status.connect=()=>{
    const ui=openTab(ctx);
    ui.press("PC 연결");
    ctx.tick();
    assert.equal(status.sent,0);
    ui.press("연결 요청");
    ctx.tick();
    assert.equal(status.states.length,0);
    status.approved=true;
    ctx.tick(820);ctx.tick();
    assert.equal(status.states.length,0);
    ui.press("연결 확인");
    ctx.tick();
    assert.equal(status.states.at(-1).view,"editing");
    ui.press("설정으로").press("닫기");
    ctx.tick(400);
    assert.equal(status.states.at(-1).view,"ready");
  };
  status.send=(id,action,patch={},revision=status.states.at(-1).revision)=>{
    status.pending={id,action,patch,revision};
    ctx.tick(400);ctx.tick();
    return status.acks.at(-1)?.[1];
  };
  return status;
}
tests["편집을 시작하면 게임 화면만 바뀌고 취소와 강제 종료에 원래대로 돌아와요"]=()=>{
  const ctx=stage(), api=ctx.__TOUQI_MODS__;
  const ui=openTab(ctx,"글자").press("연분홍");
  assert.equal(api.getActiveCfg().textColor,"pink");
  assert.equal(api.getCfg().textColor,"cool");
  assert.equal(ctx.writes(),0);
  ui.press("게임 보기");
  assert.equal(ui.sys.container.visible,false);
  ui.press("변경 취소");
  assert.equal(ui.sys.container.visible,true);
  assert.equal(api.getActiveCfg().textColor,"cool");
  ui.press("연분홍").press("게임 보기");
  ui.sys._touqiCloseModal();
  assert.equal(ui.sys.container.visible,true);
  assert.equal(api.getActiveCfg().textColor,"cool");
  assert.equal(ctx.writes(),0);
};
tests["한 프레임의 끌기는 마지막 값만 쓰고 적용 한 번으로 저장해요"]=()=>{
  const ctx=stage(),api=ctx.__TOUQI_MODS__;
  const ui=openTab(ctx,"색·효과").press("밝기·색조");
  const modal=ui.sys._touqiModal;
  const row=modal.childList.find(c=>c.text==="배경 채도 줄이기");
  const bar=modal.childList.find(c=>c.rect && c.rect[0]<450 && Math.abs(c.rect[1]-row.y)<20 && c.rect[2]>140 && c.rect[2]<260 && c.rect[3]>=26).rect;
  const point=n=>({x:bar[0]+n*bar[2],y:row.y+10});
  modal.element.touchDowns.forEach(f=>f(point(.25)));
  for(let i=1;i<=40;i++)modal.element.touchMoves.forEach(f=>f(point(i/40)));
  assert.equal(api.getActiveCfg().desat,0);
  ctx.tick();
  assert.equal(api.getActiveCfg().desat,30);
  assert.equal(api.getCfg().desat,0);
  assert.equal(ctx.writes(),0);
  modal.element.touchUps.forEach(f=>f(point(1)));
  ui.press("적용").press("닫기");
  assert.equal(ctx.writes(),1);
  assert.equal(JSON.parse(ctx.__storage[CFG]).desat,30);
  assert.deepEqual(plain(api.getCfg().userExtension),{inside:"only_here"});
};
tests["아직 저장하지 않은 상태에서 PC에 보내지 않고 범위와 중복을 확인해요"]=()=>{
  const ctx=stage(),api=ctx.__TOUQI_MODS__,link=linkMock(ctx);
  link.connect();
  const first=link.states.at(-1);
  assert.equal(Object.keys(first.values).length,43);
  assert.ok(!JSON.stringify(first).includes("only_here"));
  assert.ok(!first.available.includes("theme")&&!first.available.includes("paused"));
  assert.equal(link.send(1,"preview",{textColor:"pink",dim:5}),"ok");
  assert.equal(api.getActiveCfg().textColor,"pink");
  assert.equal(api.getCfg().textColor,"cool");
  assert.equal(link.states.at(-1).view,"preview");
  assert.equal(link.send(2,"preview",{dim:10}),"ok");
  assert.equal(api.getActiveCfg().textColor,"cool");
  assert.equal(link.send(3,"cancel"),"ok");
  assert.equal(api.getActiveCfg().dim,first.values.dim);
  assert.equal(link.send(4,"commit",{dim:200}),"invalid");
  assert.equal(link.send(5,"preview",{theme:"meok"}),"invalid");
  assert.equal(link.send(6,"commit",{userExtension:1}),"invalid");
  assert.equal(ctx.writes(),0);
  assert.equal(link.send(7,"commit",{dim:5}),"ok");
  assert.equal(link.send(7,"commit",{dim:10}),"ok");
  assert.equal(api.getCfg().dim,5);
  assert.equal(ctx.writes(),1);
  assert.equal(link.send(8,"commit",{dim:10},first.revision),"stale");
  assert.deepEqual(plain(api.getCfg().userExtension),{inside:"only_here"});
  assert.equal(link.send(9,"disconnect"),"ok");
};
tests["PC 편집 중 게임 설정을 열면 게임이 우선이며 다른 창에서 저장할 수 없어요"]=()=>{
  const ctx=stage(),api=ctx.__TOUQI_MODS__,link=linkMock(ctx);
  link.connect();
  assert.equal(link.send(1,"preview",{textColor:"pink"}),"ok");
  const ui=openTab(ctx,"글자");
  assert.equal(api.getActiveCfg().textColor,"cool");
  assert.equal(link.send(2,"commit",{textColor:"warm"}),"busy");
  ui.press("따뜻한 흰색").press("적용").press("닫기");
  ctx.tick();
  assert.equal(link.states.at(-1).values.textColor,"warm");
  assert.equal(ctx.writes(),1);
};
tests["PC 저장 거절·연결 만료·늦게 도착한 요청은 이전 설정을 보존해요"]=()=>{
  const ctx=stage(),api=ctx.__TOUQI_MODS__,link=linkMock(ctx);
  link.connect();
  assert.equal(link.send(1,"preview",{textColor:"warm"}),"ok");
  ctx.breakSave(true);
  assert.equal(link.send(2,"commit",{textColor:"warm"}),"failed");
  assert.equal(api.getCfg().textColor,"cool");
  ctx.breakSave(false);
  link.pause=true;
  link.pending={id:3,action:"commit",patch:{textColor:"pink"},revision:0};
  ctx.tick(400);ctx.tick(5100);
  assert.equal(api.getActiveCfg().textColor,"cool");
  const count=link.sent;
  link.reply();
  ctx.tick();
  assert.equal(link.sent,count);
  assert.equal(ctx.writes(),0);
};
tests["PC 연결을 켜지 않으면 호출하지 않고 지원하지 않는 환경도 알려요"]=()=>{
  const ctx=stage(),link=linkMock(ctx);
  for(let n=0;n<100;n++)ctx.tick();
  assert.equal(link.sent,0);
  ctx.SAL_request=undefined;
  const ui=openTab(ctx).press("PC 연결").press("연결 요청");
  assert.ok(ui.texts().some(t=>t.includes("환경에서")));
  ui.press("설정으로").press("닫기");
  assert.equal(link.sent,0);
};
tests["소리 재생과 진행 조건은 취소할 수 있도록 저장 전까지 유지해요"]=()=>{
  const ctx=stage(),api=ctx.__TOUQI_MODS__,link=linkMock(ctx);
  link.connect();
  const changes={cuteAudio:"mute_horror", qteMult:3, puzzleMoves:true, dim:10};
  assert.equal(link.send(1,"preview",changes),"ok");
  const current=api.getActiveCfg();
  assert.deepEqual([current.cuteAudio,current.qteMult,current.puzzleMoves,current.dim],["off",1,false,10]);
  assert.equal(link.send(2,"cancel"),"ok");
  assert.equal(api.getActiveCfg().dim,0);
  assert.equal(link.send(3,"commit",changes),"ok");
  const after=api.getActiveCfg();
  assert.deepEqual([after.cuteAudio,after.qteMult,after.puzzleMoves,after.dim],["mute_horror",3,true,10]);
};
tests["마지막 확인 없이 설정을 닫으면 연결 허용을 나중에 받아도 설정값을 보내지 않아요"]=()=>{
  const ctx=stage(),link=linkMock(ctx);
  const ui=openTab(ctx).press("PC 연결").press("연결 요청");
  ctx.tick();
  ui.press("설정으로").press("닫기");
  assert.equal(link.ended,true);
  link.approved=true;
  ctx.tick(500);ctx.tick(800);
  assert.equal(link.states.length,0);
};
tests["연결 유휴 10초에는 값과 전체 선택지를 다시 보내지 않아요"]=()=>{
  const ctx=stage(),link=linkMock(ctx);
  link.connect();
  const initial=link.complete;
  const n=link.samples.length;
  for(let i=0;i<500;i++)ctx.tick(20);
  assert.equal(link.complete,initial);
  assert.ok(Math.max(...link.samples)<=1800,link.samples.join(","));
  assert.ok(link.samples.length-n<=29);
  assert.ok(link.samples.slice(n).every(size=>size<180));
};
tests["전체 상태 응답 유실 시 끊고, 다시 확인해야 첫 상태를 보내요"]=()=>{
  const ctx=stage(),link=linkMock(ctx);
  const ui=openTab(ctx).press("PC 연결").press("연결 요청");
  link.approved=true;
  ctx.tick();ctx.tick();
  link.pause=true;
  ui.press("연결 확인");
  ctx.tick();ctx.tick(4100);
  assert.equal(link.complete,1);
  assert.equal(link.light,0);
  link.reply();
  ctx.tick(1000);
  assert.equal(link.light,0);
  link.pause=false;
  ui.press("연결 요청");
  ctx.tick();ctx.tick();
  ui.press("연결 확인");
  ctx.tick();
  assert.equal(link.complete,2);
  assert.equal(ctx.writes(),0);
};
tests["PC 승인 뒤 여섯 초 동안 사람의 연결 확인을 기다려요"]=()=>{
  const ctx=stage(),link=linkMock(ctx);
  const ui=openTab(ctx).press("PC 연결").press("연결 요청");
  link.approved=true;
  ctx.tick();ctx.tick(6300);
  assert.equal(link.complete,0);
  ui.press("연결 확인");
  ctx.tick();
  assert.equal(link.complete,1);
  assert.equal(link.states.at(-1).view,"editing");
};
tests["게임 쪽 편집 알림이 끊겨도 늦은 응답을 버리고 새 연결은 전체값부터 보내요"]=()=>{
  const ctx=stage(),link=linkMock(ctx);
  link.connect();
  assert.equal(link.send(1,"preview",{textColor:"pink"}),"ok");
  link.pause=true;
  const ui=openTab(ctx);
  ctx.tick(400);
  assert.equal(link.states.at(-1).view,"editing");
  const calls=link.sent, snapshots=link.complete;
  ctx.tick(4100);
  link.reply();
  ctx.tick(2000);
  assert.equal(link.sent,calls);
  assert.equal(ctx.__TOUQI_MODS__.getActiveCfg().textColor,"cool");
  assert.equal(ctx.writes(),0);
  link.pause=false;
  ui.press("PC 연결").press("연결 요청");
  ctx.tick();ctx.tick();
  ui.press("연결 확인");ctx.tick();
  assert.equal(link.complete,snapshots+1);
  assert.equal(link.states.at(-1).view,"editing");
  assert.equal(link.states.at(-1).values.textColor,"cool");
};
tests["조합 중 화면 오류는 그 프레임에 알려요. 저장하지 않고 닫을 수 있어요"]=()=>{
  const ctx=stage();
  const ui=openTab(ctx,"색·효과").press("밝기·색조");
  const overlay=ui.sys._touqiModal;
  const row=overlay.childList.find(c=>c.text==="화면 어둡게");
  const bar=overlay.childList.find(c=>c.rect&&c.rect[0]<450&&Math.abs(c.rect[1]-row.y)<20&&c.rect[2]>140&&c.rect[2]<260&&c.rect[3]>=26).rect;
  const point=n=>({x:bar[0]+n*bar[2],y:row.y+10});
  overlay.element.touchDowns.forEach(f=>f(point(.2)));
  ctx.tick();
  const original=ctx.SAL_setElementOpacity;
  let thrown=0;
  ctx.SAL_setElementOpacity=(node,amount)=>{
    if(!thrown&&amount===.1){thrown++;throw new Error("가상 투명도 실패");}
    return original(node,amount);
  };
  overlay.element.touchMoves.forEach(f=>f(point(.33)));
  ctx.tick();
  assert.equal(thrown,1);
  assert.ok(ui.texts().some(t=>t.includes("표시하지 못했어요")),ui.texts().join("|"));
  assert.equal(ctx.writes(),0);
  overlay.element.touchUps.forEach(f=>f(point(.33)));
  ui.press("적용");
  assert.equal(ctx.writes(),1);
  assert.equal(ctx.__TOUQI_MODS__.getCfg().dim,10);
};
let failed=0;
for(const [name,run] of Object.entries(tests)){
  try{run()}catch(e){failed++;console.error("[FAIL]",name,e.stack);}
}
if(failed)process.exit(1);
console.log(JSON.stringify({ok:true,tests:Object.keys(tests).length}));
