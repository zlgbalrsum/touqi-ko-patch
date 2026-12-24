  // =========================================================================
  // 64. 저장 칸의 장소 이름
  //   엔진은 저장할 때 그때의 이름을 세이브에 적어요. 그래서 한국어 패치 전에 저장한 칸은 계속 중국어로 나와요.
  //   세이브는 고치지 않고, 보여 줄 때만 이야기 번호로 지금 이름을 찾아 바꿔요. 직접 바꾼 이름은 그대로 둬요
  // =========================================================================
  var storyNames = {}; // 이야기 번호 → 지금 이름

  function storyNameOf(id) {
    if (hasOwn(storyNames, id)) return storyNames[id];
    var data = root.tv && root.tv.data;
    var read = data && data.storyRead;
    if (!read || !Array.isArray(data.storyMap)) return "";
    var at = data.storyMap.filter(function (s) { return s && String(s.id) === String(id); })[0];
    if (!at) return "";
    var cursor = read.cursor;
    try {
      read.cursor = at.cursor; // 이야기 자료의 맨 앞이 이름이에요
      storyNames[id] = String(read.readString() || "");
    } finally {
      read.cursor = cursor;
    }
    return storyNames[id];
  }

  if (typeof root.saveFile === "function") {
    var OrigSaveFile = root.saveFile;
    root.saveFile = function () {
      OrigSaveFile.apply(this, arguments);
      var orig = this.loadHeadCloudData;
      if (typeof orig !== "function") return;
      this.loadHeadCloudData = function (save) {
        var res = orig.apply(this, arguments);
        try {
          var head = save && save.Header;
          if (Array.isArray(res) && head && !Number(head.isNameChanged) && res[1] === head.StoryName) res[1] = storyNameOf(head.StoryID) || res[1];
        } catch (_e) {}
        return res;
      };
    };
    root.saveFile.prototype = OrigSaveFile.prototype;
  }
