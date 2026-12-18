"""FishReport API 4 task. This file runs only in the background process."""
import hashlib
import time
import re
from datetime import datetime, timedelta
from pathlib import Path
from app.fish_stats import FishStatsStore, SHANGHAI_TZ, scheduled_report_end, instant_today_start


def names(profile, group):
    settings=profile["settings"]
    primary=settings["nickname"].strip() or profile["cards"].get(group) or profile["nickname"]
    return list(dict.fromkeys(a.strip() for a in [primary,*re.split("[，,]",settings["aliases"])] if a.strip()))


class SharedOcr:
    def __init__(self, v):
        self.v=v
        self.cache={}
        self.windows=v.WindowsOcr()
        self.engine=None

    def rapid(self, paths):
        if self.engine is None:
            from rapidocr_onnxruntime import RapidOCR
            self.engine=RapidOCR(intra_op_num_threads=1,inter_op_num_threads=1)
        v=self.v
        results=[]
        for path in paths:
            with v.Image.open(path) as im:
                w,h=im.size
            rows,_=self.engine(str(path),use_cls=False)
            lines=[]
            for box,text,_ in rows or []:
                xs,ys=zip(*box)
                word=v.OcrWord(text,min(xs),min(ys),max(xs)-min(xs),max(ys)-min(ys))
                lines.append(v.OcrLine(text,[word]))
            results.append(v.OcrResult("\n".join(l.text for l in lines),lines,w,h))
        return results

    def recognize_paths(self, paths):
        keyed=[(hashlib.sha256(Path(p).read_bytes()).digest(),p) for p in paths]
        need={k:p for k,p in keyed if k not in self.cache}
        if need:
            for attempt in range(3):
                try:
                    results=(self.windows.recognize_paths(need.values()) if self.windows.available()
                             else self.rapid(need.values()))
                    if len(results)!=len(need):
                        raise ValueError("incomplete OCR")
                    self.cache.update(zip(need,results))
                    break
                except Exception:
                    if attempt==2:raise
                    time.sleep(.3)
        return [self.cache[k] for k,_ in keyed]


def scan(c, home):
    import os
    # The isolated worker has a per-process address-space limit on Linux.
    for key in ("OPENBLAS_NUM_THREADS","OMP_NUM_THREADS","MKL_NUM_THREADS"):
        os.environ[key]="1"
    from app import fish_vision as v
    v.cv2.setNumThreads(1)
    d=c["data"]
    sha=d["sha256"]
    src=Path(c["image"])
    with v.Image.open(src) as im:
        if im.width*im.height>30000000 or im.height>12*im.width:
            raise ValueError("image dimensions")
        im.verify()
    when=datetime.fromtimestamp(d["timestamp"],SHANGHAI_TZ)
    aliases=Path(c["resources"])/"fish_data"
    candidates={}
    for uid,profile in c["profiles"].items():
        if d["group"] in profile["cards"] and profile["settings"]["auto_ocr"]:
            for n in names(profile,d["group"]):
                token=v.compact_nickname(n)
                if token:candidates.setdefault(token,{})[uid]=n
    # One shared page and nickname pass. Require a distinct name, never a substring.
    ocr=SharedOcr(v)
    cache=Path(c["image"]).parent
    image,_=v.canonicalize_image(src,cache,sha)
    lines,text=v.ocr_image_tiled(image,ocr,cache/"base")
    if v.is_non_result_screenshot(text):return "跳过非结算图"
    present={v.compact_nickname(l.text) for l in lines}
    if not present.intersection(candidates) or len(candidates)>1:
        present.update(v.compact_nickname(l.text) for l in
                       v.ocr_score_nickname_regions(image,lines,ocr,cache/"names"))
    def anywhere(n):
        return any(n in t for t in present)
    matched={}
    for key,owners in candidates.items():
        if len(owners)!=1 or key not in present:continue
        if any(key in other and other!=key and anywhere(other) for other in candidates):continue
        uid,name=next(iter(owners.items()))
        matched.setdefault(uid,name)
    if len(matched)!=1:return "昵称未精确匹配或多人同图，请核对游戏昵称"

    results=[]
    for uid,name in matched.items():
        if uid not in c["job"]["targets"]:
            return "该昵称不属于本次收竿的账号，已跳过"
        db=FishStatsStore(home/(uid+".sqlite3"))
        if db.image_status(sha)=="done":
            results.append(uid[-4:]+" 已统计")
            continue
        out=home/"crops"/uid
        analyzer=v.FishImageAnalyzer(out,ocr,aliases_root=aliases)
        result=analyzer.analyze(src,sha,name)
        (out/(sha+"_canonical.png")).unlink(missing_ok=True)
        if not result.target_found or result.ignored_reason:
            results.append(uid[-4:]+" 未找到可统计条目")
            continue
        db.register_image(sha,"",when,name)
        result.raw_text=""
        db.save_analysis(sha,result)
        results.append(uid[-4:]+" 鱼获 "+str(len(result.fish))+" 条")
    return "，".join(results)


def run(c):
    from poster_support import run_checked
    return run_checked(_run, c)


def _run(c):
    home=Path(c["storage"])
    kind=c["job"]["kind"]
    if kind=="image":
        try:
            msg=scan(c,home)
        except Exception as exc:
            detail=(" "+str(exc.name or "")[:50]) if isinstance(exc,ImportError) else ""
            msg="群 B 结算识别失败 · "+type(exc).__name__+detail
            if isinstance(exc,MemoryError):
                msg+=" · OCR 内存不足"
            return dict(panel=msg,log=msg)
        return dict(panel=msg,log=msg)
    now=datetime.fromtimestamp(c["time"],SHANGHAI_TZ)
    if kind=="daily":
        # Use the scheduled hour even if image tasks delayed the queue.
        now=datetime.fromtimestamp((c["job"]["hour"]-8)*3600, SHANGHAI_TZ)
    reports=home/"reports"
    reports.mkdir(exist_ok=True)
    cutoff=time.time()-86400*c["settings"]["keep_days"]
    for old in reports.glob("*.png"):
        if old.stat().st_mtime<cutoff:old.unlink(missing_ok=True)
    messages=[]
    deliver=[]
    for uid,p in c["profiles"].items():
        opt=p["settings"]
        if kind=="daily":
            if not opt["daily"] or now.hour!=opt["hour"]:continue
        elif uid!=c["uid"]:continue
        title={"daily":"鱼获日报","today":"今日鱼获","yesterday":"昨日鱼获","week":"鱼获周报"}[kind]
        name=opt["nickname"].strip() or p["nickname"] or uid[-4:]
        db=FishStatsStore(home/(uid+".sqlite3"))
        start,end=instant_today_start(now),now
        if kind=="daily":
            end=scheduled_report_end(now,opt["hour"])
            start=end-timedelta(days=1)
        elif kind=="week":start-=timedelta(days=6)
        elif kind=="yesterday":start,end=start-timedelta(days=1),start
        # Stored dates have second precision and the upper bound is exclusive.
        until=end.replace(microsecond=0)+timedelta(seconds=1) if kind in ("today","week") else end
        info=db.summary(start,until)
        reply=c["event"]=="on_command" and opt["reply_image"]
        if not info.has_records:
            messages.append(name+" · "+title+"暂无有效结算图")
            if reply:
                from poster_support import empty_report
                path=reports/f"{uid}_{kind}_{time.time_ns()}.png"
                empty_report(path,title,name,start,end,opt["auto_ocr"],c["job"].get("check_group"))
                deliver.append(dict(to="reply",image=path.name))
            continue
        from app.fish_report import render_poster_pages
        filename=f"{uid}_{kind}_{end:%Y%m%d_%H%M}.png" if kind=="daily" else f"{uid}_{kind}_{time.time_ns()}.png"
        path=reports/filename
        style=c["job"].get("style") or opt["style"]
        if style=="原版自动" or not info.fish:
            render_poster_pages(info,path,title=title+" · "+name[:10],account_name=name)
        elif style in ("原版长图","原版收藏宽图"):
            from app.fish_report import render_tall_report,render_collector_report,_save_compact_png
            caption=title+" · "+name[:10]
            poster=render_tall_report(info,caption) if style=="原版长图" else render_collector_report(info,caption,account_name=name)
            _save_compact_png(poster,path)
        else:
            from artwork import render
            from collections import Counter
            counts=Counter()
            for f in info.fish:
                counts[f.fish_name,f.rarity]+=f.count
            fish=[(n,r,k) for (n,r),k in counts.items() for _ in range(k)]
            render(path,style,title,name,start,end,fish,info.coins_earned,info.experience_earned)
        messages.append(f"{name} · {title} {info.fish_count} 条，金币 {info.coins_earned}")
        if reply:deliver.append(dict(to="reply",image=filename))
        if kind=="daily" and opt["push"] and db.get_state("last_push")!=filename:
            db.set_state("last_push",filename)
            deliver.append(dict(to="admins",uid=uid,image=filename))
    msg="\n".join(messages) or "暂时没有符合条件的账号"
    return dict(log=msg,panel=msg,deliver=deliver)

