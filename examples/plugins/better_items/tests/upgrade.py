"""在临时副本模拟保留旧补丁的云更新。只读取固定摘要的 1.2.3 包。"""
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path


def overlay(source,root,old,archive,update):
    assert root.name=="core" and root.parent.name.startswith("bi-test-")
    package=hashlib.sha256(archive.read_bytes()).hexdigest()
    assert package=="4aeebacff7e00bf5b58488411e705830e37b1cac499466ac3c48df18ed444899"
    prev=root.parent/"previous"
    prev.mkdir()
    sys.path[:0]=[str(root.parent),str(Path(__file__).resolve().parents[1]/"resources")]
    with zipfile.ZipFile(archive) as z:
        for name in ("install.py","controls.js","twin.py","lifecycle.py"):
            (prev/name).write_bytes(z.read("resources/host/"+name))
        code=z.read("main.py")+b"\n\n"+z.read("resources/host/twin.py")
    from previous import install as previous
    from host import install, lifecycle as lc
    for name in (*previous.changes(old),"app/main.py"):
        shutil.copyfile(old/name,root/name)
    ops,_=previous.plan(root,code,package)
    lc.commit(root,ops)
    (root/"plugins"/(package+".zip")).write_bytes(archive.read_bytes())
    row=dict(enabled=False,priority=50,order=0,accounts=["11"],settings={},overrides={},
             groups={},mode="takeover",sha256=package)
    (root/lc.INDEX).write_text(json.dumps({lc.NAME:row}))
    with zipfile.ZipFile(update) as z:
        replaced={n.removeprefix("fish-new/") for n in z.namelist()}
    for name in (*previous.changes(old),"app/main.py"):
        if name in replaced:
            shutil.copyfile(source/name,root/name)
    new=Path(__file__).resolve().parents[1].with_suffix(".zip")
    with zipfile.ZipFile(new) as z:
        code=z.read("main.py")+b"\n\n"+z.read("resources/host/twin.py")
    digest=lc.sha(new.read_bytes())
    for name in (lc.HELPER,lc.MODULE,lc.BACKUP+"/app/loop.py","app/records.py"):
        path=root/name
        data=path.read_bytes()
        path.write_bytes(data+b"\n# external change")
        try:
            install.plan(root,code,digest)
            raise AssertionError("undetected conflict: "+name)
        except ValueError:
            pass
        finally:
            path.write_bytes(data)
    ops,_=install.plan(root,code,digest)
    put=lc.put
    def fail(path,value):
        if path==root/"app/plugins_6_1_2.py":
            raise OSError("test migration rollback")
        put(path,value)
    try:
        lc.put=fail
        lc.commit(root,ops)
        raise AssertionError("expected migration failure")
    except OSError:
        assert all(lc.content(root/n)==v[0] for n,v in ops.items())
    finally:
        lc.put=put
    print("OK migration conflict and rollback",old.name,source.name,flush=True)
