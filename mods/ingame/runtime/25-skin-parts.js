  // =========================================================================
  // 25. 그림 고르기: 배경 잔 격자무늬(softDots). 흐린 배경 그림 두 벌은 skins/calm_skins.py 의 DOT_LEVELS 가 만들어요
  // =========================================================================
  var SKIN_DOT_PATH = /^graphics\/background\/[12]\/[^\/]+\.jpg$/;

  addPathResolver(function (norm, c) {
    if (c.softDots === "off" || !SKIN_DOT_PATH.test(norm)) return "";
    var names = getModIndex().skin;
    return names && hasOwn(names, norm) ? probeModFile("skin_dot" + c.softDots + "/" + names[norm]) : ""; // 점무늬가 거의 없는 그림은 원작 그대로예요
  });
