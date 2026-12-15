#!/usr/bin/env python3
"""出图 Bot 接力器 —— Skill 级自包含：密钥自读 + 自检 + 发单 + 本地状态读取。

任何 Agent 加载本 Skill 后即可用，不依赖任何私有配置。密钥随 Skill 走：
配置从脚本同目录 config/webhook.json 读取（四端软链共享同一份，权限600，gitignored）。

子命令：
  doctor   自检：密钥/目录/待取通知是否就绪；--fix 自动补建缺失的本端目录
  config   显示脱敏配置（url + token 状态 + 来源路径），不泄露密钥
  send     发 webhook（submit/query/feedback/accluded... 见下），默认 dry-run，--yes 才真发
  pending  会话启动先读：列待取通知里的条目
  status   读某一单当前状态（综合 状态.json / 查询回执.json / 待取通知.json，含跨文件漏写兜底）
  notice   打印待取通知原文
  watch    持续读一单状态直到终态或超时；只读，不发 webhook

退出码：
  status/watch: 0=正常(含已交付待验收), 2=失败/审核未通过, 3=未找到, 4=watch超时
  doctor:       0=全部就绪, 3=有缺失
  send:         0=成功或dry-run, 2=参数/鉴权错误, 3=配置缺失
"""
import argparse
import base64
import json
import mimetypes
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG_PATH = HERE / "config" / "webhook.json"
DEFAULT_ROOT = Path("/Users/fengsuper/Desktop/出图")


def jload(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return None


def load_config():
    """从 Skill 自带配置读密钥；四端软链指向同一份，任何 Agent 调用本脚本都能读到。"""
    cfg = jload(CONFIG_PATH)
    if not cfg or not cfg.get("url") or not cfg.get("token"):
        return None
    return cfg


def notice_path(root, agent):
    return Path(root) / agent / "待取通知.json"


def order_dir(root, agent, rid):
    return Path(root) / agent / rid


def parse_ts(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None


def resolve(root, agent, rid):
    """综合三处来源，返回 (source, effective_dict, 完整明细)。状态.json 优先。"""
    odir = order_dir(root, agent, rid)
    st = jload(odir / "状态.json")
    qr = jload(odir / "查询回执.json")
    if qr is None:
        qr = jload(Path(root) / agent / ("查询回执_%s.json" % rid))
    notice = jload(notice_path(root, agent)) or {}
    nitem = None
    for it in notice.get("items") or []:
        if it.get("request_id") == rid:
            nitem = it
            break

    # 跨文件漏写兜底：状态.json 已是终态就以它为准，不因待取通知漏写误判为没交付
    if st is not None:
        src, eff = "状态.json", st
    elif nitem is not None:
        src = "待取通知.json（单文件夹可能已清理）"
        eff = {"status": nitem.get("status"), "progress": nitem.get("progress"),
               "note": nitem.get("note"), "keep_until": nitem.get("keep_until")}
    elif qr is not None:
        src, eff = "查询回执.json", qr
    else:
        src, eff = "未找到", None

    detail = {
        "agent": agent, "request_id": rid, "source": src,
        "status": (eff or {}).get("status") if eff else "未找到",
        "progress": (eff or {}).get("progress") if eff else None,
        "note": (eff or {}).get("note") if eff else None,
        "heartbeat_at": (eff or {}).get("heartbeat_at") if eff else None,
        "folder_exists": odir.is_dir(),
        "deliverables": str(odir / "交成品") if (odir / "交成品").is_dir() else None,
        "状态.json": st, "查询回执.json": qr, "待取通知条目": nitem,
    }
    return src, eff, detail


def exit_code_for(status):
    if status in ("失败", "审核未通过", "审核不通过"):
        return 2
    if status == "未找到":
        return 3
    return 0


TERMINAL = {"已交付", "失败", "审核未通过", "审核不通过"}


def cmd_doctor(args, root):
    """自检：把'加载后能不能直接用'一次性回答清楚。"""
    report = {"skill_config": str(CONFIG_PATH), "root": str(root), "agent": args.agent,
              "checks": {}, "ok": True, "next": []}

    cfg = load_config()
    if cfg:
        report["checks"]["密钥"] = "就绪（Skill 自带，四端共享同一份）"
    else:
        report["checks"]["密钥"] = "缺失：config/webhook.json 无 url/token"
        report["ok"] = False
        report["next"].append("检查 %s 是否含 url/token" % CONFIG_PATH)

    adir = Path(root) / args.agent
    if adir.is_dir():
        report["checks"]["本端目录"] = "就绪 %s" % adir
    else:
        if args.fix:
            try:
                adir.mkdir(parents=True, exist_ok=True)
                report["checks"]["本端目录"] = "已自动补建 %s" % adir
            except OSError as e:
                report["checks"]["本端目录"] = "补建失败：%s" % e
                report["ok"] = False
        else:
            report["checks"]["本端目录"] = "缺失 %s（加 --fix 自动建）" % adir
            report["ok"] = False
            report["next"].append("doctor --fix 自动补建本端目录")

    np = notice_path(root, args.agent)
    nd = jload(np)
    if nd is None:
        report["checks"]["待取通知"] = "暂无（尚未有交付/失败条目，正常）"
    else:
        items = nd.get("items") or []
        report["checks"]["待取通知"] = "有 %d 条待处理 → 会话启动先读 pending" % len(items)
        if items:
            report["next"].append("python3 %s pending --agent %s" % (Path(__file__).name, args.agent))

    report["checks"]["权威规范"] = "/Users/fengsuper/Desktop/出图/给其他Agent的出图说明.md（完整协议以它为准）"
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 3


def cmd_config(args):
    cfg = load_config()
    if not cfg:
        print(json.dumps({"error": "Skill 级配置缺失", "path": str(CONFIG_PATH)}, ensure_ascii=False))
        return 3
    tok = cfg.get("token", "")
    print(json.dumps({
        "source": str(CONFIG_PATH),
        "url": cfg.get("url"),
        "token": (tok[:8] + "…" + tok[-4:]) if tok else "(空)",
        "token_ok": tok.startswith("crsr_"),
        "shared_via": "本 Skill 四端软链共享同一份 config/webhook.json",
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_send(args, root):
    """发 webhook。默认 dry-run 打印载荷，--yes 才真发（外部动作保留确认关口）。"""
    cfg = load_config()
    if not cfg:
        print("配置缺失：%s" % CONFIG_PATH, file=sys.stderr)
        return 3

    action = args.action
    payload = {"agent": args.agent, "request_id": args.rid, "action": action}

    if action in ("submit", "feedback"):
        instr = args.instruction
        if args.instruction_file:
            try:
                instr = Path(args.instruction_file).read_text(encoding="utf-8")
            except OSError as e:
                print("读说明文件失败：%s" % e, file=sys.stderr)
                return 2
        if not instr:
            print("%s 需要 --instruction 或 --instruction-file" % action, file=sys.stderr)
            return 2
        payload["instruction"] = instr

    if action == "submit":
        if args.local_folder:
            payload["local_folder"] = args.local_folder
        if args.ref:
            p = Path(args.ref)
            if not p.is_file():
                print("参考图不存在：%s" % args.ref, file=sys.stderr)
                return 2
            if p.stat().st_size > 1024 * 1024:
                print("参考图超过 1 MB，请放入收需求/ 并用 --local_folder，不要用 --ref", file=sys.stderr)
                return 2
            mime = mimetypes.guess_type(p.name)[0] or "image/png"
            payload["reference_images"] = [{
                "filename": p.name, "mime": mime,
                "data_base64": base64.b64encode(p.read_bytes()).decode("ascii"),
            }]

    if action == "query":
        payload["query_id"] = args.query_id or ("q" + datetime.now().strftime("%m%d%H%M%S"))

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    if not args.yes:
        preview = dict(payload)
        if "reference_images" in preview:
            preview["reference_images"] = [
                {"filename": i.get("filename"), "mime": i.get("mime"), "data_base64": "<已省略>"}
                for i in preview["reference_images"]
            ]
        print(json.dumps({
            "mode": "DRY-RUN（未真实发送）", "url": cfg["url"],
            "headers": {"Authorization": "Bearer " + cfg["token"][:8] + "…", "Content-Type": "application/json"},
            "payload": preview,
            "hint": "确认无误后加 --yes 真实发送；发送后以本地 状态.json / 查询回执.json / 待取通知.json 为准，HTTP 200 只代表叫醒成功。",
        }, ensure_ascii=False, indent=2))
        return 0

    req = urllib.request.Request(cfg["url"], data=body, method="POST", headers={
        "Content-Type": "application/json",
        "Authorization": "Bearer " + cfg["token"],
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print("HTTP:", r.status)
            print("body:", r.read().decode("utf-8", "replace"))
        return 0
    except urllib.error.HTTPError as e:
        print("HTTP:", e.code)
        print("body:", e.read().decode("utf-8", "replace"))
        return 2
    except Exception as e:
        print("ERROR:", type(e).__name__, str(e), file=sys.stderr)
        return 2


def main():
    p = argparse.ArgumentParser(description="出图 Bot 接力器（Skill 级自包含：密钥自读 + 自检 + 发单 + 只读状态）")
    p.add_argument("cmd", choices=["doctor", "config", "send", "pending", "status", "notice", "watch"])
    p.add_argument("--agent", default="WorkBuddy", help="发送方名=文件夹名，任意名字亦可")
    p.add_argument("--request-id", dest="rid")
    p.add_argument("--root", default=str(DEFAULT_ROOT))
    p.add_argument("--interval", type=int, default=120, help="watch 轮询间隔秒，默认120")
    p.add_argument("--max-wait", type=int, default=60, help="watch 最长等待分钟，默认60；超时退出码4")
    # doctor
    p.add_argument("--fix", action="store_true", help="doctor：自动补建缺失的本端目录")
    # send
    p.add_argument("--action", dest="action", choices=["submit", "query", "feedback", "accepted"],
                   help="send 的动作")
    p.add_argument("--instruction", help="submit/feedback 的出图要求文字")
    p.add_argument("--instruction-file", help="submit/feedback 的出图要求文件（UTF-8）")
    p.add_argument("--ref", help="submit：单张≤1MB参考图，自动 base64 随请求发")
    p.add_argument("--local_folder", help="submit：多图/大图时收需求文件夹绝对路径")
    p.add_argument("--query-id", help="query：本次查询编号，回执原样带回")
    p.add_argument("--yes", action="store_true", help="send：真实发送（默认仅 dry-run）")
    args = p.parse_args()
    root = Path(args.root)

    if args.cmd == "doctor":
        return cmd_doctor(args, root)
    if args.cmd == "config":
        return cmd_config(args)
    if args.cmd == "send":
        if not args.action:
            p.error("send 需要 --action submit|query|feedback|accepted")
        if not args.rid:
            p.error("send 需要 --request-id")
        return cmd_send(args, root)
    if args.cmd in ("status", "watch") and not args.rid:
        p.error("%s 需要 --request-id" % args.cmd)

    if args.cmd == "pending":
        data = jload(notice_path(root, args.agent)) or {}
        items = data.get("items") or []
        print(json.dumps({"agent": args.agent, "updated_at": data.get("updated_at"),
                          "count": len(items), "items": items}, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "notice":
        data = jload(notice_path(root, args.agent))
        print(json.dumps(data if data is not None else
                         {"error": "待取通知不存在", "path": str(notice_path(root, args.agent))},
                         ensure_ascii=False, indent=2))
        return 0 if data is not None else 3

    if args.cmd == "status":
        _, _, detail = resolve(root, args.agent, args.rid)
        print(json.dumps(detail, ensure_ascii=False, indent=2))
        return exit_code_for(detail["status"])

    # watch：持续轮询直到终态或超时
    deadline = time.time() + args.max_wait * 60
    last_status = None
    n = 0
    while time.time() < deadline:
        n += 1
        _, eff, detail = resolve(root, args.agent, args.rid)
        st = detail["status"]
        if st != last_status:
            print("[%s] 第%d次 | status=%s | progress=%s | source=%s" %
                  (datetime.now().strftime("%H:%M:%S"), n, st, detail["progress"], detail["source"]),
                  flush=True)
            last_status = st
        if st in TERMINAL:
            print(json.dumps({"result": "终态", "status": st, "deliverables": detail["deliverables"],
                              "note": detail["note"]}, ensure_ascii=False, indent=2), flush=True)
            return exit_code_for(st)
        hb = parse_ts(detail["heartbeat_at"])
        if hb and datetime.now(timezone.utc) - hb > timedelta(minutes=30):
            print("心跳超过30分钟未更新：按规则发一次 action=query（本脚本不自动发，需按 Skill 执行）", flush=True)
        time.sleep(args.interval)
    print(json.dumps({"result": "watch超时", "status": last_status,
                      "hint": "继续等，或按 Skill 发 action=query / 检查是否断线"},
                     ensure_ascii=False), flush=True)
    return 4


if __name__ == "__main__":
    sys.exit(main())
