  // =========================================================================
  // 54. `CMessage` 후킹: 대화창 추적 + `Talk(t, e)` 래핑(화자명·대사 키워드·마스코트 반응)
  // =========================================================================
  if (typeof root.CMessage === "function") {
    var OrigCMessage = root.CMessage;
    var WrappedCMessage = function () {
      OrigCMessage.apply(this, arguments);
      try {
        trackActiveMessage(this);
        var cmSelf = this;
        if (typeof this.Talk === "function") {
          var origTalk = this.Talk;
          this.Talk = function (t, e) {
            var res = origTalk.apply(this, arguments);
            onDialogueTalk(cmSelf, t);
            return res;
          };
        }
      } catch (_e) {}
    };
    WrappedCMessage.prototype = OrigCMessage.prototype;
    root.CMessage = WrappedCMessage;
  }

  function paintDialogGlyph(el, ink) {
    paintingDialog(function () { root.SAL_setTextColor(el, ink); });
  }

  function refreshContainerTree(container) {
    try {
      if (!container || !Array.isArray(container.childList)) return;
      for (var i = 0; i < container.childList.length; i++) {
        var child = container.childList[i];
        if (!child) continue;
        if (typeof child._touqiReload === "function") {
          child._touqiReload();
        } else if (child.url && child.element) {
          reloadBitmapInstance(child);
        }
        if (Array.isArray(child.childList)) {
          refreshContainerTree(child);
        }
      }
    } catch (_e) {}
  }

  function refreshLiveScene(activeSSystem) {
    try {
      var tvObj = root.tv;
      if (tvObj && tvObj.canvas) {
        var pics = tvObj.canvas.GamePictrue;
        if (Array.isArray(pics)) {
          for (var i = 0; i < pics.length; i++) {
            var pic = pics[i];
            if (!pic) continue;
            if (typeof pic._touqiReload === "function") {
              pic._touqiReload();
            } else {
              reloadBitmapInstance(pic);
            }
          }
        }
        var msgs = tvObj.canvas.message;
        if (Array.isArray(msgs)) {
          for (var m = 0; m < msgs.length; m++) {
            trackActiveMessage(msgs[m]);
          }
        }
        if (tvObj.canvas.TextChoice) {
          var tc = tvObj.canvas.TextChoice;
          if (tc.bg) reloadBitmapInstance(tc.bg);
          if (Array.isArray(tc.usedList)) {
            for (var u = 0; u < tc.usedList.length; u++) {
              var item = tc.usedList[u];
              if (item && item.btn && typeof item.btn._touqiReload === "function") {
                item.btn._touqiReload();
              }
            }
          }
        }
      }

      for (var k = 0; k < activeMessages.length; k++) {
        var cm = activeMessages[k];
        if (!cm) continue;
        if (cm.view) {
          refreshContainerTree(cm.view);
        }
        if (cm.nameText && cm.nameText._touqiRawColor && typeof cm.nameText.setColor === "function") {
          cm.nameText.setColor(cm.nameText._touqiRawColor);
        }
        if (Array.isArray(cm.bitMapFontArr) && typeof root.SAL_setTextColor === "function") {
          var fallbackCol =
            root.tv && root.tv.data && root.tv.data.System && root.tv.data.System.FontTalkColor
              ? root.tv.data.System.FontTalkColor
              : null;
          for (var gIdx = 0; gIdx < cm.bitMapFontArr.length; gIdx++) {
            var el = cm.bitMapFontArr[gIdx];
            if (!el) continue;
            var meta = glyphColorMeta && (typeof el === "object" || typeof el === "function")
              ? glyphColorMeta.get(el)
              : null;
            var ink = meta && meta.a >= 253 ? makeSALColor(meta.r, meta.g, meta.b, getTextOutlineAlphaByte())
              : fallbackCol ? encodeOpaqueTextColor(fallbackCol) : null;
            if (ink) paintDialogGlyph(el, ink);
          }
        }
      }

      var sysScene = activeSSystem || (tvObj && tvObj.scene && tvObj.scene._touqiIsSSystem ? tvObj.scene : null);
      if (sysScene) {
        if (sysScene.container) {
          refreshContainerTree(sysScene.container);
        }
        if (typeof sysScene._touqiRefreshModBtn === "function") {
          sysScene._touqiRefreshModBtn();
        }
      }

      // 귀염 꾸미기 오버레이 즉시 갱신 (끄면 바로 숨김, 켜면 바로 표시)
      mascotUrlApplied = "";
      symbolUrlApplied = "";
      cursorUrlApplied = "";
      tickCuteSystems();
    } catch (_e) {}
  }
