  // =========================================================================
  // 25. 그림 고르기: 부분별 판(partDialog · partName · partMenu · partChoice)과 배경 잔 격자무늬(softDots)
  //   「스킨 따라(auto)」 면 아무것도 하지 않아서 20-path.js 의 원래 순서를 따라요
  // =========================================================================
  var SKIN_PART_RULES = [
    ["partName", /^graphics\/ui\/姓名框\.png$/],
    ["partDialog", /^graphics\/(half\/(直播)?对话框\d|ui\/(对话框|气泡)|(half|other|oafs\/[耳鼻嘴眼]-90%)\/对话头像框)\.png$/],
    ["partChoice", /^graphics\/(button\/(短?选项框|直播选择框|番外按钮)|other\/限时条)[^\/]*\.png$/],
    ["partMenu", /^graphics\/(other\/(菜单|特典)|ui\/(设置|档案|回顾|商城|商品|已购|未上|滚动条)[^\/]*|half\/(贴心提示|我知道了)|button\/(菜单|操作说明|退出\d|设置|返回标题|档案|回顾|商城|商场|一键领取)[^\/]*)\.png$/]
  ];
  var SKIN_DOT_PATH = /^graphics\/background\/[12]\/[^\/]+\.jpg$/;
  var SKIN_DOT_SETS = { soft: "eyeease", strong: "night" };

  function skinFileOf(norm, themeId) {
    var idx = getModIndex();
    if (themeId !== "original" && idx.skin && hasOwn(idx.skin, norm)) {
      var hit = probeModFile("skin_" + themeId + "/" + idx.skin[norm]);
      if (hit) return hit;
    }
    // 고른 판에 없는 그림은 원작 그림이에요
    return typeof origFileListFato === "function" ? origFileListFato.call(root, norm) : "";
  }

  addPathResolver(function (norm, c) {
    if (norm.indexOf("graphics/") !== 0) return "";
    if (SKIN_DOT_PATH.test(norm)) {
      if (c.softDots === "off") return c.theme === "original" ? "" : skinFileOf(norm, "original");
      return hasOwn(SKIN_DOT_SETS, c.softDots) ? skinFileOf(norm, SKIN_DOT_SETS[c.softDots]) : "";
    }
    for (var i = 0; i < SKIN_PART_RULES.length; i++) {
      var picked = c[SKIN_PART_RULES[i][0]];
      if (picked && picked !== "auto" && picked !== c.theme && SKIN_PART_RULES[i][1].test(norm)) {
        return skinFileOf(norm, picked);
      }
    }
    return "";
  });
