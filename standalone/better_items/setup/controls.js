var better = false;
    var modes = {"":"无", invert:"倒转", rotate:"轮转", weave:"编织", starhole:"星孔", custom:"自定义"};
    if (!document.getElementById("better-items-style")) {
      var styleBetter = document.createElement("style");
      styleBetter.id = "better-items-style";
      styleBetter.textContent = [
        ".better-items .il-dialog{width:min(1280px,100%);max-height:94dvh}",
        ".better-items .il-table{min-width:940px}",
        ".better-items .il-table td{vertical-align:middle}",
        ".better-items .bi-twin{display:flex;align-items:center;gap:4px;font-size:12px;font-weight:500;margin-top:5px;cursor:pointer}",
        ".better-items .il-table tbody tr:hover{background:rgba(95,140,145,.07)}",
        ".better-items [data-bi]:not([type=checkbox]){box-sizing:border-box;min-height:32px;width:82px;font:inherit;color:inherit;background:transparent;border:1px solid var(--il-rule);border-radius:6px;padding:4px 6px}",
        ".better-items [data-bi] option{color:CanvasText;background:Canvas}",
        ".better-items [data-bi]:focus-visible{outline:2px solid var(--il-accent);outline-offset:2px}",
        ".better-items .bi-help{font-size:12px;line-height:1.6;padding:7px 16px;background:rgba(95,140,145,.09);border-bottom:1px solid var(--il-rule)}",
        ".better-items .bi-stock{font-variant-numeric:tabular-nums}.better-items .bi-low{color:#bd611b;font-weight:600}",
        "@media(max-width:760px){.better-items.il-mask{padding:4px}.better-items .il-name{position:sticky;left:0;z-index:1;background:var(--fd-card,var(--ef-panel,#f7f7f4))}.better-items .il-type{display:none}.better-items .il-toolbar,.better-items .il-scopebar,.better-items .il-head,.better-items .il-foot{padding:6px;gap:5px}.better-items .il-master{gap:6px}.better-items .il-tab,.better-items .il-btn{padding:5px 7px}.better-items .bi-help{padding:5px 8px}.better-items .il-dialog{overflow:auto}.better-items .il-rows{min-height:125px}}"
      ].join("");
      document.head.appendChild(styleBetter);
    }

    function attrs(r, key, label) {
      return ' data-id="'+r.id+'" data-bi="'+key+'" aria-label="'+esc(r.name+" "+label)+'"';
    }
    function number(r, key, label, max) {
      return '<input type="number" min="0" step="1" max="'+max+'" inputmode="numeric" value="'+r.better[key]+'"'+attrs(r,key,label)+'>';
    }
    function twinOption(r) {
      if (!better || Number(r.id)!==48) return "";
      return '<label class="bi-twin" title="使用归元成功后，下一竿追加双生。遇双生冷却，等到期后补发一次。"><input type="checkbox"'+attrs(r,"twin","追加双生")+(r.better.twin?' checked':'')+'>追加双生</label>';
    }
    function columns(r) {
      if (!better) return "";
      var stock = scope === "account" && Number.isInteger(r.held) ? r.held : "—";
      var cells = '<td class="bi-stock'+(stock<=r.better.reserve?' bi-low':'')+'">'+stock+'</td>';
      if (r.category === "charm") return cells+'<td colspan="3">—</td>';
      var options = Object.keys(modes).map(function(k){
        return '<option value="'+k+'"'+(k===r.better.only?' selected':'')+'>'+modes[k]+'</option>';
      }).join("");
      var overflow = r.action === "restore_stamina" ? '<input type="checkbox"'+attrs(r,"overflow","允许溢出")+(r.better.overflow?' checked':'')+'>' : "—";
      return cells+'<td><select'+attrs(r,"only","模式限制")+'>'+options+'</select></td><td>'+number(r,"reserve","保留数量",99999)+'</td><td class="il-check">'+overflow+'</td>';
    }
    mask.addEventListener("input", function(e){
      var t=e.target, key=t.dataset.bi;
      if(!key || !better) return;
      var id=t.dataset.id, r=rows.find(x=>String(x.id)===id);
      if (!r) return;
      var value=t.type==="checkbox"?t.checked:key==="only"?t.value:Number(t.value);
      if(t.type==="number" && (!t.validity.valid || !Number.isSafeInteger(value))){
        t.value=r.better[key]; toast("请输入 0 到 "+t.max+" 之间的整数"); return;
      }
      r.better[key]=value;
      var patch=changed[id] || {};
      if(patch.mode==="inherit") patch.mode=r.mode;
      patch.better=r.better;
      changed[id]=patch;
      var tr=t.closest("tr");
      if(key==="reserve")tr.querySelector(".bi-stock").classList.toggle("bi-low",Number.isInteger(r.held)&&r.held<=value);
    });
    mask.addEventListener("focusout",function(e){
      if(e.target.dataset.bi && e.target.type==="number" && !e.target.value)e.target.value="0";
    });
