"""FishReport API 4 task. This file runs only in the background process."""
import hashlib
import os

# This runs in an isolated job process. Limit native thread stacks before
# importing numerical modules under the mobile worker's memory limit.
if os.name == "posix":
    for _key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[_key] = "1"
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


def pending_file(c,home):
    d=c["data"]
    key=(d["group"],d["sha256"],d["timestamp"],sorted(d["targets"]))
    return home/"pending_ocr"/(hashlib.sha256(repr(key).encode()).hexdigest()+".png")


MAX_PENDING_BYTES = 48 * 1024 * 1024
PENDING_TTL = 300


def sweep(home, reserve=0):
    folder=home/"pending_ocr"
    cutoff=time.time()-PENDING_TTL
    entries=[]
    for path in folder.glob("*.png"):
        stat=path.stat()
        if stat.st_mtime < cutoff:
            path.unlink(missing_ok=True)
        else:
            entries.append((stat.st_mtime,path,stat.st_size))
    # The host executes jobs in order. Discard oldest unmatched copies first.
    used=reserve+sum(size for _,_,size in entries)
    dropped=0
    for _,path,size in sorted(entries):
        if used<=MAX_PENDING_BYTES:
            break
        path.unlink(missing_ok=True)
        used-=size
        dropped+=1
    return dropped


def awaiting_result(home, uid, start, until):
    from PIL import Image
    for path in (home/"pending_ocr").glob("*.png"):
        try:
            if time.time()-path.stat().st_mtime > PENDING_TTL:
                continue
            with Image.open(path) as im:
                stamp=float(im.info["message_time"])
                if start<=stamp<until and uid in im.info["candidates"].split(","):
                    return True
        except (KeyError,ValueError,OSError):
            continue
    return False


def stage(c,home):
    from PIL import Image,PngImagePlugin
    path=pending_file(c,home)
    path.parent.mkdir(exist_ok=True)
    # Save in the host job's temporary directory first. A killed worker
    # must never leave a half-written file for a later OCR callback.
    temp=Path(c["image"]).with_name("normalized.png")
    with Image.open(c["image"]) as im:
        w,h=im.size
        if w*h>30000000 or h>12*w:
            raise ValueError("image dimensions")
        info=PngImagePlugin.PngInfo()
        info.add_text("source_width",str(w))
        info.add_text("message_time",str(c["data"]["timestamp"]))
        info.add_text("candidates",",".join(c["job"]["targets"]))
        im=im.convert("RGB").resize((600,max(1,round(h*600/w))),Image.Resampling.LANCZOS)
        im.save(temp,pnginfo=info,compress_level=1)
    dropped=sweep(home,temp.stat().st_size)
    temp.replace(path)
    if dropped:
        return dict(panel="共享 OCR 等待队列积压",log=f"暂存已满，已清理 {dropped} 张最早未匹配的结算副本")
    return dict(panel="群 B 已收图，等待本体共享 OCR")


def shared_lines(v, boxes, scale):
    lines=[]
    for b in boxes:
        text=b["text"].strip()
        if not text:
            continue
        x,y,r,bottom=(float(b[k])*scale for k in ("x0","y0","x1","y1"))
        if r>x and bottom>y:
            lines.append(v.OcrLine(text,[v.OcrWord(text,x,y,r-x,bottom-y)]))
    return v._merge_ocr_lines(lines)


def scan(c, home, staged=None):
    import os
    # The isolated worker has a per-process address-space limit on Linux.
    for key in ("OPENBLAS_NUM_THREADS","OMP_NUM_THREADS","MKL_NUM_THREADS"):
        os.environ[key]="1"
    from app import fish_vision as v
    v.cv2.setNumThreads(1)
    d=c["data"]
    sha=d["sha256"]
    src=staged or Path(c["image"])
    with v.Image.open(src) as im:
        if staged:
            scale=im.width/int(im.info["source_width"])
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
    if staged:
        ocr=None
        lines=shared_lines(v,d["boxes"],scale)
        text=d["text"]
    else:
        ocr=SharedOcr(v)
        cache=src.parent
        image,_=v.canonicalize_image(src,cache,sha)
        lines,text=v.ocr_image_tiled(image,ocr,cache/"base")
    if v.is_non_result_screenshot(text):return "跳过非结算图"
    present={v.compact_nickname(l.text) for l in lines}
    if not staged and (not present.intersection(candidates) or len(candidates)>1):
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
        try:
            result=analyzer.analyze(src,sha,name,shared=lines if staged else None)
        finally:
            (out/(sha+"_canonical.png")).unlink(missing_ok=True)
        if not result.target_found or result.ignored_reason:
            results.append(uid[-4:]+" 未找到可统计条目")
            continue
        db.register_image(sha,"",when,name)
        result.raw_text=""
        db.save_analysis(sha,result)
        c["_digest_changed"] = [uid]
        count=sum(f.status=="ok" for f in result.fish)
        summary=uid[-4:]+" 鱼获 "+str(count)+" 条"
        if result.needs_review:
            summary+=" · 待核对 "+str(result.needs_review)+" 项"
        results.append(summary)
    return "，".join(results)


def _original_run(c):
    if c["event"] == "on_start":
        note = backfill_today(c)
        if c["job"].get("invalid_groups"):
            note += " · 黑名单群号格式有误，已暂停群查询"
        return dict(panel=note, log=note)
    from poster_support import run_checked
    try:
        return run_checked(_run, c)
    except Exception as exc:
        if c["event"] != "on_panel":
            raise
        note = "本地海报生成失败（" + type(exc).__name__ + "），请检查可用空间及插件日志。"
        return dict(panel=note, log=note, ui={})


def panel_summary(info, title, name):
    # The host retains only the latest panel. Label it with its own period
    # and account even when a later group query changes the text log.
    values = [(title, name[:24]), ("鱼获", info.fish_count), ("金币", info.coins_earned),
              ("经验", info.experience_earned), ("精灵", info.spirit_encounters),
              ("幽影", info.shadow_encounters)]
    stats = [dict(label=k, value=str(v)[:48]) for k, v in values]
    chart = [dict(label=("稀有度 · " + rarity)[:40], value=count)
             for rarity, count in info.rarity_counts.items() if 0 < count <= 10**12]
    return dict(stats=stats, chart=chart[:16])


def offering_rows(c, uid, profile, start, until):
    # Only the host resolves sender, recipient and authorized groups. Never infer
    # a player from a nickname, shared room, settlement reward or prompt text.
    groups = profile.get("cards", {})
    kinds = {"fire": "精灵", "shade": "幽影"}
    lower, upper = start.timestamp(), until.timestamp()
    for group, ts, variant in c.get("report_encounters", {}).get(uid, ()):
        if group not in groups or variant not in kinds or not lower <= ts < upper:
            continue
        key = f"offering:{uid}:{group}:{variant}:{ts:.6f}"
        yield key, kinds[variant], uid, group, datetime.fromtimestamp(ts, SHANGHAI_TZ)


def backfill_today(c):
    if "report_encounters" not in c:
        return "今日献祭暂不可读，下次启动或查询时重试"
    now = datetime.fromtimestamp(c["time"], SHANGHAI_TZ)
    start = instant_today_start(now)
    until = now.replace(microsecond=0) + timedelta(seconds=1)
    added = {"精灵": 0, "幽影": 0}
    failed = 0
    for uid, profile in c["profiles"].items():
        db = None
        try:
            for row in offering_rows(c, uid, profile, start, until):
                if db is None:
                    db = FishStatsStore(Path(c["storage"]) / (uid + ".sqlite3"))
                if db.record_encounter(*row):
                    added[row[1]] += 1
        except Exception:
            failed += 1
    note = "今日献祭自动补录 · 精灵 {精灵} 次，幽影 {幽影} 次".format(**added)
    if failed:
        note += f"，{failed} 个账号未完成，下次启动或查询时重试"
    return note


def encounter_keys(c, uid, profile, db, start, until):
    groups = profile.get("cards", {})
    existing = {rec["source_key"] for rec in db.encounter_records_since(start)
                if rec["player_user_id"] == uid and rec["group_id"] in groups}
    for row in offering_rows(c, uid, profile, start, until):
        key = row[0]
        if key not in existing:
            db.record_encounter(*row)
            existing.add(key)
    return existing


def _run(c):
    home=Path(c["storage"])
    kind=c["job"]["kind"]
    if kind=="sweep":
        sweep(home)
        return {}
    if kind in ("image","stage","shared"):
        staged=pending_file(c,home) if kind=="shared" else None
        try:
            if kind=="stage":
                return stage(c,home)
            if staged and not c["data"].get("boxes"):
                msg="群 B 共享 OCR 未返回文字，请检查主程序 OCR 日志"
            elif staged and (not staged.is_file() or time.time()-staged.stat().st_mtime>PENDING_TTL):
                msg="群 B 图片暂存缺失或已过期，请检查后台队列和可用空间"
            else:
                msg=("共享 OCR · " if staged else "")+scan(c,home,staged)
        except Exception as exc:
            detail=(" "+str(exc.name or "")[:50]) if isinstance(exc,ImportError) else ""
            msg="群 B 结算识别失败 · "+type(exc).__name__+detail
            if isinstance(exc,MemoryError):
                msg+=" · OCR 内存不足"
        finally:
            if staged:
                staged.unlink(missing_ok=True)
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
    summaries=[]
    deliver=[]
    ui = {}
    for uid,p in c["profiles"].items():
        opt=p["settings"]
        if kind=="daily":
            if not opt["daily"] or now.hour!=opt["hour"]:continue
        elif uid!=c.get("report_target", c["uid"]):continue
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
        keys=encounter_keys(c,uid,p,db,start,until)
        info=db.summary(start,until,encounter_source_keys=keys)
        if kind == "yesterday":
            # Database uses a half-open day. Show yesterday's final minute on every poster.
            info.end_at=end=end-timedelta(seconds=1)
        reply=c["event"]=="on_command" and opt["reply_image"]
        if c["event"] == "on_panel":
            ui = panel_summary(info, title, name)
        as_text = (c["job"].get("poster_format") or opt.get("poster_format")) == "文字海报"
        pending = (not info.has_records and kind!="daily" and opt["auto_ocr"]
                   and awaiting_result(home,uid,start.timestamp(),until.timestamp()))
        summary = (f"{name} · {title} {info.fish_count} 条，金币 {info.coins_earned}，精灵 {info.spirit_encounters}，幽影 {info.shadow_encounters}"
                   if info.has_records else name+" · "+title+("等待共享识别" if pending else "暂无有效结算图"))
        summaries.append(summary)
        filename=f"{uid}_{kind}_{end:%Y%m%d_%H%M}.png" if kind=="daily" else f"{uid}_{kind}_{time.time_ns()}.png"
        path=reports/filename
        if as_text:
            from text_poster import poster
            text=poster(info,title,name,start,end,pending,opt["auto_ocr"])
            messages.append(text)
            payload=dict(text=text)
        else:
            messages.append(summary)
            if info.has_records:
                from app.fish_report import render_poster_pages
                render_poster_pages(info,path,title=title+" · "+name[:10],account_name=name)
            elif reply or c["event"]=="on_panel":
                from poster_support import empty_report
                empty_report(path,title,name,start,end,opt["auto_ocr"],pending)
            payload=dict(image=filename)
        if reply:
            deliver.append(dict(to="reply",**payload))
        # A format change must not deliver a second daily report for this period.
        if kind=="daily" and info.has_records and opt["push"] and db.get_state("last_push")!=filename:
            db.set_state("last_push",filename)
            deliver.append(dict(to="admins",uid=uid,**payload))
    msg="\n".join(messages) or "暂时没有符合条件的账号"
    result = dict(log="\n".join(summaries) or msg,panel=msg,deliver=deliver)
    if c["event"] == "on_panel":
        result["ui"] = ui
    return result


def _digest_counts(path, uid, days):
    from contextlib import closing
    from datetime import datetime, timedelta, timezone
    import sqlite3
    DAY = timedelta(days=1)
    CN = timezone(timedelta(hours=8))
    if not path.is_file():
        return {}
    start = datetime.combine(min(days), datetime.min.time()).timestamp()
    end = datetime.combine(max(days)+DAY, datetime.min.time()).timestamp()
    # Group locally by device day. Full stores ISO China time, Lite stores epoch seconds.
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=0.25)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        bounds = [datetime.fromtimestamp(t,CN).isoformat(timespec="seconds") for t in (start,end)]
        cursor = db.execute("""
            SELECT date(occurred_at,'localtime'), COUNT(*), SUM(CASE WHEN rarity='神话' THEN 1 ELSE 0 END)
            FROM fish_records WHERE status='ok' AND fish_name<>''
            AND occurred_at>=? AND occurred_at<? GROUP BY 1
        """, bounds)
        return {day:[total,myth] for day,total,myth in cursor}


def _export_digest(c, targets):
    """Publish only daily [fish, myth] totals, never raw cards or identities."""
    import json
    import os
    from datetime import date, timedelta
    home = Path(c["storage"])
    today = date.fromtimestamp(c["time"])
    days = [today-timedelta(days=i) for i in range(14)]
    failure = {}
    for uid in targets:
        if uid not in c["profiles"] or not re.fullmatch("[0-9]+", uid):
            continue
        try:
            source = home / (uid + ".sqlite3")
            totals = _digest_counts(source, uid, days)
            folder = home / "digest-v1"
            folder.mkdir(exist_ok=True)
            dest = folder / (uid + ".json")
            temp = dest.with_suffix(".tmp")
            payload = dict(version=1, updated=int(c["time"]), days=totals)
            temp.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf8")
            os.replace(temp, dest)
        except Exception as exc:
            # An optional export must not roll back a catch or suppress a poster.
            failure = {"log":"简报共享更新失败 " + type(exc).__name__}
    return failure


def run(c):
    sync = c["job"].get("kind") == "digest_sync"
    result = {} if sync else _original_run(c)
    if not c.get("debug"):
        targets = c["profiles"] if sync else c.get("_digest_changed", ())
        if targets:
            note = _export_digest(c, targets)
            if note:
                result["log"] = (result.get("log","") + " " + note["log"]).strip()
    return result
