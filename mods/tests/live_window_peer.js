"use strict";
// 실제 모드 스크립트의 파일 읽기 콜백을 가상 게임과 같은 PC의 시험 포트에만 연결해요.
const http = require("node:http");
const { buildHarness, openTab, FULL_DISK } = require("./engine_harness.js");
const port = Number(process.argv[2]);
if (!Number.isInteger(port) || port <= 0 || port > 65535) throw new Error("시험 포트");
const key = "touqi_mod_cfg";
const ctx = buildHarness({[key]: JSON.stringify({v:3, textColor:"cool", extra:{keep:true}})},FULL_DISK);
const api = ctx.__TOUQI_MODS__;
let writes = 0, reject = false, fault = 0, ui;
const write = ctx.SAL_setStorage;
ctx.SAL_setStorage=(k,v)=>{
  if(k===key){ if(reject)return false; writes++; }
  return write(k,v);
};
ctx.SAL_request = (url,method,format,done) => {
  if (!url.startsWith("http://127.0.0.1:28768/touqi-live/v1/") || method !== "get" || format!=="arraybuffer") return done(404,null);
  const source = new URL(url);
  const req = http.get({hostname:"127.0.0.1",port,path:source.pathname+source.search,agent:false}, res=>{
    const parts=[];
    res.on("data", b=>parts.push(b));
    res.on("end",()=>{
      if (res.statusCode !== 200) fault=res.statusCode;
      done(res.statusCode,Uint8Array.from(Buffer.concat(parts)).buffer);
    });
  });
  req.on("error",()=>{fault=-1;done(0,null);});
};
const loop=setInterval(()=>ctx.oaudio.update(),25);
const input = require("node:readline").createInterface({input:process.stdin});
input.on("line", line=>{
  try{
    if(line==="start") ui=openTab(ctx).press("PC 연결").press("연결 요청");
    if(line==="confirm") ui.press("연결 확인");
    if(line==="close") ui.press("설정으로").press("닫기");
    if(line==="local") ui=openTab(ctx,"글자").press("연분홍");
    if(line==="localSave")ui.press("적용").press("닫기");
    if(line==="reject") reject=true;
    if(line==="accept") reject=false;
    const c=api.getActiveCfg(), saved=api.getCfg(), actually=JSON.parse(ctx.__storage[key]);
    console.log(JSON.stringify({
      confirmed:!!ui?.btn("연결 확인"),fault,writes,errors:api.getStatus().errors.length,
      opacity:c.dialogOpacity, spacing:c.letterSpacing, color:c.textColor, qte:c.qteMult,
      saved:saved.textColor, savedSpacing:actually.letterSpacing||0,
      stored:actually.textColor, extra:actually.extra?.keep===true
    }));
  }catch(err){ console.log(JSON.stringify({failed:line})); }
});
input.on("close",()=>{clearInterval(loop);process.exit(0);});
