// 화면의 공통 값과 목록이 커질 때도 모든 탭의 단추를 확인해요.
const assert = require("node:assert/strict");
const { buildHarness, FULL_DISK, openTab } = require("./engine_harness.js");
const controls = require("../look/design-shared.json").values;
const tabs = ["스킨","글자","화면","화면목록","색·효과","밝기·색조","편의"];
let tests=0;
for (const [width,height] of [[960,540],[1280,720]]) {
  for (const tone of ["day","night"]) {
    const ctx=buildHarness({touqi_mod_cfg:JSON.stringify({modalTone:tone})},FULL_DISK,null,{
      before(c){c.gGameWidth=width;c.gGameHeight=height;}
    });
    const options=ctx.__TOUQI_MODS__.schema.options;
    for(const [key,count] of [["font",10],["theme",13],["partDialog",21]]){
      const opt=options.find(o=>o.key===key);
      for(let i=opt.values.filter(v=>v.ready!==false).length;i<count;i++){
        opt.values.push({text:"시험 "+i,value:"probe"+i});
      }
    }
    const ui=openTab(ctx);
    for(const tab of tabs){
      ui.press(tab==="화면목록"?"스킨 따라":tab);
      const list=ui.sys._touqiModal.childList.filter(b=>b._touqiLabel);
      assert.ok(list.length>=9, "단추 누락 "+tab);
      if(tab==="글자")assert.ok(list.length>=42);
      if(tab==="스킨")assert.ok(list.length>=41);
      if(tab==="화면목록")assert.ok(list.length>=31);
      for(const [i,b] of list.entries()){
        assert.ok(b.x>=0&&b.y>=0&&b.x+b.width<=width&&b.y+b.height<=height,tab+" 바깥 "+b._touqiLabel);
        for(const el of b.childList.filter(item=>item.text)){
          assert.ok(el.size>=controls["text.min"],"글자가 너무 작아요 "+el.text);
          assert.ok(el.x>=0&&el.x+el.textWidth<=b.width+1,"글자 넘침 "+el.text);
        }
        for(const c of list.slice(i+1)){
          assert.ok(b.x+b.width<=c.x||c.x+c.width<=b.x||b.y+b.height<=c.y||c.y+c.height<=b.y,
            tab+" 겹침 "+b._touqiLabel+" "+c._touqiLabel);
        }
      }
      tests++;
    }
    assert.equal(ctx.__TOUQI_MODS__.getStatus().errors.length,0);
  }
}
console.log(JSON.stringify({ok:true,tests}));
