const {JSDOM}=require("jsdom");
const fs=require("fs"),assert=require("node:assert/strict");
const dom=new JSDOM("<html><head></head><body></body></html>",{runScripts:"outside-only"});
const w=dom.window,d=w.document,data=JSON.parse(fs.readFileSync(0,"utf8"));
let post, errors=[],conflict=false,reads=0;
w.confirm=()=>true;
w.fetch=async (url,opts)=>{
 if(opts.method==="POST"){
   post=JSON.parse(opts.body);
   if(conflict)return {status:409,json:async()=>({error:"changed"})};
 }else reads++;
 return {json:async()=>JSON.parse(JSON.stringify(data))};
};
w.eval(fs.readFileSync(process.argv[2],"utf8"));
const q=s=>d.querySelector(s);
function edit(id,k,val){
 const el=q('[data-id="'+id+'"][data-bi="'+k+'"]');
 if(el.type==="checkbox")el.click();
 else{el.value=val;el.dispatchEvent(new w.Event("input",{bubbles:true}));el.dispatchEvent(new w.Event("change",{bubbles:true}));}
}
w.ItemListUI.open({uin:"11",toast:s=>errors.push(s)});
setImmediate(()=>{
 assert(q(".il-title"),errors.join());
 assert(q(".better-items .bi-reserve[data-label=保留数量]"));
 assert(q(".better-items .bi-only[data-label=模式限制]"));
 assert(q(".better-items .bi-overflow[data-label=允许溢出]"));
 assert(q(".better-items .bi-disable[data-label=禁用]"));
 assert(q(".better-items .bi-discard[data-label=丢弃]"));
 assert(!d.body.textContent.includes("更多限制"));
 assert.equal(d.querySelectorAll(".il-table details").length,0);
 assert.equal(d.querySelectorAll('[data-bi="overflow"]').length,6);
 assert.equal(d.querySelectorAll('[data-bi="twin"]').length,1);
 assert.equal(q('[data-id="48"][data-bi="twin"]').checked,false);
 edit(48,"twin");
 assert.equal(d.querySelectorAll('[data-bi="wangji"]').length,1);
 assert.equal(q('[data-id="20"][data-bi="wangji"]').checked,false);
 edit(20,"wangji");
 assert.equal(q('[data-bi="overflow"][data-id="16"]').checked,true);
 const openModes=()=>q('[data-modes="1"]').click();
 const box=k=>q('.bi-picker input[value="'+k+'"]');
 const visible=k=>w.getComputedStyle(box(k).closest(".bi-sub")).display!=="none";
 const action=label=>[...d.querySelectorAll(".bi-actions button")].find(btn=>btn.textContent===label).click();
 openModes();
 assert(!visible("weave_first") && !visible("starhole_rotate"));
 box("invert").click();
 box("weave").click();
 assert(visible("weave_first") && !visible("starhole_rotate"));
 assert(box("weave_first").checked && box("weave_drain").checked);
 box("weave_drain").click();
 assert(box("weave").indeterminate);
 box("starhole").click();
 assert(visible("starhole_rotate") && visible("weave_first"));
 box("starhole_invert").click();
 action("确定");
 openModes();
 assert(visible("weave_first") && visible("starhole_rotate"));
 assert(box("invert").checked && box("weave_first").checked && box("starhole_rotate").checked);
 box("weave").click();
 assert(!visible("weave_first") && !box("weave_first").checked && visible("starhole_rotate"));
 action("清空");
 assert(!visible("weave_first") && !visible("starhole_rotate"));
 assert.equal(d.querySelectorAll(".bi-picker input:checked").length,0);
 action("取消");
 assert(q('[data-modes="1"]').textContent.includes("星孔轮转"));
 edit(1,"reserve","8");edit(1,"overflow");
 q('[data-cat="consumable"]').click(); q("[data-sort]").click();
 assert.equal(q('[data-id="1"][data-bi="reserve"]').value,"8");
 q('[data-role="disable"][data-id="1"]').click();
 q('[data-role="inherit"][data-id="16"]').click();
 q("[data-save]").click();
 assert.equal(post.items[1].mode,"off");
 assert.deepEqual(post.items[1].better.only,["invert","weave_first","starhole_rotate"]);
 assert.equal(post.items[1].better.reserve,8);
 assert.equal(d.querySelectorAll("[data-bi=daily]").length,0);
 assert.equal(post.items[1].better.overflow,true);
 assert.equal(post.items[48].better.twin,true);
 assert.equal(post.items[20].better.wangji,true);
 assert.equal(post.items[20].mode,undefined);
 assert.equal(post.items[48].mode,undefined);
 assert.equal(post.items[16].mode,"inherit");
 setImmediate(()=>{
   conflict=true;
   w.ItemListUI.open({uin:"11",toast:s=>errors.push(s)});
   setImmediate(()=>{
     edit(1,"reserve","12");
     const before=reads;
     q("[data-save]").click();
     setImmediate(()=>{
       assert.equal(reads,before+1);
       assert(errors.some(x=>x.includes("重新编辑")));
       assert.notEqual(q('[data-id="1"][data-bi="reserve"]').value,"12");
       console.log("DOM controls, sorting, save, inheritance and 409 reload OK");
     });
   });
 });
});
