# 宿主侧扩展，不在插件工作进程中调用。
import re
from copy import deepcopy

TWIN_KEY = "better_guiyuan_twin"
# 被明确拒绝的抛竿不消耗本地计数。仅回滚本次抛竿写入且未再次变化的字段。
CAST_TRACK = ("karma", "karma_changed_ts", "item_uses", "free_cast", "free_cast_item_id",
              "free_cast_scope", "free_cast_exhausted_ts", "free_try_ts",
              "last_cast_group", "last_cast_ts", "cast_started_ts", "last_harvest_send_ts",
              "rotate_harvests_since_record", "harvest_ready_until", "harvest_bag_pending",
              "harvest_bag_ts", "weave_last_cast_ts", "weave_phase", "next_weave_at",
              "casts", "casts_since_refresh")


def validate_rows(items):
    plain = {}
    for key, entry in items.items():
        r = entry.get("better") if isinstance(entry, dict) else None
        if isinstance(r, dict) and "twin" in r:
            if str(key) != "48" or type(r["twin"]) is not bool:
                raise ValueError("仅归元可以设置追加双生")
            entry = dict(entry, better={k:v for k,v in r.items() if k!="twin"})
        plain[key] = entry
    validate(plain)


def twin_on(p):
    from .item_policy import get_item_policy
    if not enabled(p):
        return False
    uid = p._current_uin()
    return (rule(get_item_policy(p),uid,48).get("twin") is True
            and bool(p.group_b) and p.plugins.permitted(NAME, uid, str(p.group_b)))


def arm_twin(p):
    if p.dry_run or not twin_on(p):
        return
    p._state[TWIN_KEY] = dict(stage="armed",uid=p._current_uin(),group=str(p.group_b))
    p._apply_cooldown_skip(7200)
    p._log_event("[归元] 使用成功，下一次抛竿追加双生")
    p._save_state()


def twin_job(p):
    state = p._state
    job = state.get(TWIN_KEY)
    if not job:
        return None
    if (not twin_on(p) or job["uid"] != p._current_uin() or job["group"] != str(p.group_b)
            or (job["stage"] in ("sent","sending") and time.time()-job["ts"]>60)
            or (job["stage"]=="retry" and job["mode"]!=p.fishing_mode())):
        state.pop(TWIN_KEY,None)
        p._save_state()

        return None
    return job


def twin_wait(p):
    job = twin_job(p)
    if not job or job["stage"] != "retry":
        return False
    now = time.time()
    ready = job["ready"]
    if ready > now:
        if (p._state.get("next_cast_at") or 0) < ready:
            p._state["next_cast_at"] = ready
        return True
    return False


def twin_before(p, cmd, act, reason):
    job = twin_job(p)
    if not job or p.dry_run or not cmd.startswith("抛竿"):
        return cmd, None
    if job["stage"]=="sending" or twin_wait(p):
        return "", None
    if job["stage"]=="sent":
        p._state.pop(TWIN_KEY,None)
        return cmd, None
    retry = job["stage"]=="retry"
    if retry:
        if job["act"] != act or ("渎神" in job["cmd"] and not p._can_pay_blasphemy()):
            p._state.pop(TWIN_KEY,None)
            p._log_event("[归元] 动作改变或业力不足，取消双生补发")
            return cmd, None
        cmd = job["cmd"]
    elif "双生" not in cmd:
        cmd = cmd.rstrip()+" 双生"
    job.update(stage="sending",retry=retry,mode=p.fishing_mode(),act=act,cmd=cmd,
               ts=time.time(),auto=reason=="auto.cast",
               before={k:deepcopy(p._state[k]) for k in CAST_TRACK if k in p._state})
    return cmd, job


def twin_sent(p, job, ok):
    if not job or job is not p._state.get(TWIN_KEY):
        return
    if not ok:
        job["stage"]="retry" if job["retry"] else "armed"
        job.pop("early",None)
        job.pop("before",None)
        return
    job["stage"]="sent"
    job["after"]={k:deepcopy(p._state.get(k)) for k in CAST_TRACK}
    job["last"]=p._state.get("last_cast_ts")
    if "early" in job:
        reject_twin(p, job, job.pop("early"))
    p._save_state()


def twin_seconds(text):
    text = text.translate(str.maketrans("０１２３４５６７８９：","0123456789:"))
    # 从技能名本身开始解析，避免把丰收剩余时间当成双生。
    for hit in re.finditer(r"双生([^丰编双\n]{0,80})",text):
        part = hit[1]
        if not re.search(r"冷却|CD|剩余|等待|秒后",part,re.I):
            continue
        clock = re.search(r"(?<!\d)(?:(\d{1,2}):)?([0-5]?\d):([0-5]\d)(?!\d)",part)
        if clock:
            h,m,s = (int(x or 0) for x in clock.groups())
            return max(1,h*3600+m*60+s)
        units = re.findall(r"(\d{1,6})\s*(小时|时|分(?:钟)?|秒|[hms])",part,re.I)
        if units:
            return max(1,sum(int(n)*(3600 if u.lower() in ("时","小时","h") else
                                   60 if u.startswith("分") or u.lower()=="m" else 1) for n,u in units))
        if re.search(r"冷却中|CD中|尚未冷却|(?:仍|还)?在\s*(?:冷却|CD)|未就绪",part,re.I):
            return 0
    return None


def twin_reply(p,event,group,sender,text):
    if "双生" not in text or sender != p.game_bot or group != p.group_b or p.dry_run:
        return False
    job = twin_job(p)
    if not job or job["stage"] not in ("sending","sent"):
        return False
    if (p._all_mentioned(event) != [p._current_uin()] or
            not int(job["ts"]) <= p._rare_time(event) <= time.time()+5):
        return False
    if job["stage"] == "sent" and (job["last"] != p._state.get("last_cast_ts")
            or (p._state.get("cast_started_ts") or 0) >= job["last"]
            or (p._state.get("last_reel_ts") or 0) >= job["last"]):
        return False
    from . import parser
    if parser.is_cast_notice(text):
        return False
    secs=twin_seconds(text)
    if secs is None:
        return False
    now=time.time()
    ready=now+secs+2 if secs else float((p._state.get("cd_ready") or {}).get("双生") or 0)
    if ready<=now:
        # 没有秒数时请求背包校准，避免轮询式重复发竿。
        ready=now+7202
        p._state["harvest_bag_pending"]=True
        job["need_bag"]=True
    if job["stage"]=="sending":
        job["early"]=ready
    else:
        reject_twin(p,job,ready)
    return True


def reject_twin(p,job,ready):
    state=p._state
    for key, value in job["after"].items():
        if state.get(key)==value:
            if key in job["before"]:
                state[key]=job["before"][key]
            else:
                state.pop(key,None)
    state.setdefault("cd_ready",{})["双生"]=ready
    state.update(phase="cooldown",cast_pending=True,next_cast_at=ready)
    if job.get("need_bag"):
        state["harvest_bag_pending"]=True
    if job["retry"]:
        state.pop(TWIN_KEY,None)
        p._log_event("[归元] 补发仍遇双生冷却，不再追加重试")
    else:
        job.update(stage="retry",ready=ready)
        for key in ("before","after","last"):
            job.pop(key,None)
        p._log_event(f"[归元] 双生冷却，等待 {max(1,int(ready-time.time()))} 秒后补发一次")
    p._save_state()


def twin_bag(p,cds):
    job=p._state.get(TWIN_KEY)
    if job and job["stage"]=="retry" and job.get("need_bag") and "双生" in cds:
        job["ready"]=time.time()+max(0,cds["双生"])+2
        job.pop("need_bag",None)
        p._state["next_cast_at"]=job["ready"]
        p._save_state()


def twin_counted(p):
    job=p._state.get(TWIN_KEY)
    if job and job["stage"]=="sent" and job["auto"] and job["last"]==p._state.get("last_cast_ts"):
        for key in ("casts","casts_since_refresh","harvest_ready_until","weave_last_cast_ts"):
            job["after"][key]=p._state.get(key)


def guiyuan_needed(p):
    job=twin_job(p)
    if job and job["stage"] in ("armed","sending","retry"):
        return False
    return p._cooldown_skip_needed() or (p.effective_mode()=="rotate" and
        (p._state.get("harvest_ready_until") or 0)-time.time() >= 600)
