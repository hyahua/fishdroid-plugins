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
        `@media(max-width:760px) {
          .better-items.il-mask{padding:4px;box-sizing:border-box}
          .better-items .il-dialog{width:100%;min-width:0;max-height:98vh;max-height:98dvh;box-sizing:border-box}
          .better-items .il-toolbar,.better-items .il-scopebar,.better-items .il-head,.better-items .il-foot{padding:6px 9px;gap:5px}
          .better-items .il-master{gap:6px;order:2;flex-basis:100%}
          .better-items .il-tab,.better-items .il-btn{padding:6px 8px;min-height:34px}
          .better-items .il-search{min-width:96px}
          .better-items .bi-help{padding:5px 9px;font-size:11px}
          .better-items .il-rows{min-height:110px;overscroll-behavior:contain}
          .better-items .il-table,.better-items .il-table tbody{display:block;min-width:0;width:100%}
          .better-items .il-table thead,.better-items .il-type,.better-items .bi-na{display:none}
          .better-items .il-table tr{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:5px 8px;padding:10px 12px;border-bottom:1px solid var(--il-rule);align-items:center}
          .better-items .il-table td{border:none;padding:0;min-width:0;width:auto;white-space:normal;overflow-wrap:anywhere}
          .better-items .il-table .il-id{grid-area:1/1}
          .better-items .il-table .il-name{grid-area:1/2;font-size:15px}
          .better-items .il-table .bi-stock{grid-area:1/3;text-align:right}
          .better-items .bi-stock:before{content:"库存 "}
          .better-items .il-table .il-check{display:flex;align-items:center;gap:4px;min-height:34px}
          .better-items .il-check input,.better-items .bi-twin input{width:20px;height:20px;margin:2px}
          .better-items .bi-disable{grid-area:2/1}
          .better-items .bi-discard{grid-area:2/2}
          .better-items .bi-overflow{grid-area:2/3;justify-content:flex-end}
          .better-items .bi-only{grid-area:3/1/4/3}
          .better-items .bi-reserve{grid-area:3/3}
          .better-items .bi-only,.better-items .bi-reserve{display:flex;flex-direction:column;gap:4px}
          .better-items [data-label]:before{content:attr(data-label);font-size:12px}
          .better-items [data-bi]:not([type=checkbox]){min-height:38px;font-size:16px;width:100%;min-width:0}
          .better-items .bi-reserve [data-bi]{width:92px}
          .better-items .il-table .il-effect,.better-items .il-empty{grid-column:1/-1;line-height:1.55;font-size:12px}
          .better-items .il-inherit{padding:6px;font-size:13px}
          .better-items .il-foot{padding-bottom:max(6px,env(safe-area-inset-bottom))}
          .better-items .il-foot button{flex:1}
        }
        @media(max-width:760px) and (max-height:520px){
          .better-items .il-dialog{overflow:auto}
          .better-items .bi-help{display:none}
          .better-items .il-rows{flex:none}
          .better-items .il-foot{position:sticky;bottom:0;background:var(--fd-card,var(--ef-panel,#f7f7f4))}
        }`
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
      if (better && Number(r.id)===20) return '<label class="bi-twin" title="需授权群 B。体力不足且其他体力道具均不可用时，等双生就绪，临近抛竿才用忘机，追加编织和双生。开启自动渎神时须达到门槛。"><input type="checkbox"'+attrs(r,"wangji","忘机追加")+(r.better.wangji?' checked':'')+'>追加</label>';
      if (!better || Number(r.id)!==48) return "";
      return '<label class="bi-twin" title="需授权群 B。使用归元成功后，下一竿追加双生。遇双生冷却，等到期后补发一次。"><input type="checkbox"'+attrs(r,"twin","追加双生")+(r.better.twin?' checked':'')+'>追加双生</label>';
    }
    function columns(r) {
      if (!better) return "";
      var stock = scope === "account" && Number.isInteger(r.held) ? r.held : "—";
      var cells = '<td class="bi-stock'+(stock<=r.better.reserve?' bi-low':'')+'">'+stock+'</td>';
      if (r.category === "charm") return cells+'<td class="bi-na" colspan="3">—</td>';
      var options = Object.keys(modes).map(function(k){
        return '<option value="'+k+'"'+(k===r.better.only?' selected':'')+'>'+modes[k]+'</option>';
      }).join("");
      var overflow = r.action === "restore_stamina" ? '<input type="checkbox"'+attrs(r,"overflow","允许溢出")+(r.better.overflow?' checked':'')+'>' : "—";
      return cells+'<td class="bi-only" data-label="模式限制"><select'+attrs(r,"only","模式限制")+'>'+options+'</select></td><td class="bi-reserve" data-label="保留数量">'+number(r,"reserve","保留数量",99999)+'</td><td '+(overflow==="—"?'class="bi-na"':'class="il-check bi-overflow" data-label="允许溢出"')+'>'+overflow+'</td>';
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
