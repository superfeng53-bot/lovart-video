#!/usr/bin/env python3
"""
Lovart Seedance 2.5 抗断线单次发包器（防双扣 + 断线续轮询 + 自动直出视频闸门）

解决官方 agent_skill.py chat 的两大痛点：
  1. 官方 chat 轮询中途遇 SSL: UNEXPECTED_EOF_WHILE_READING 会直接退出且不输出 thread_id，易丢失在跑任务；
  2. 本脚本采用「先 send 立刻把 thread_id 落盘到 ledger -> 抗瞬断循环轮询 -> 仅对视频工具自动 confirm -> 下载母片」，
     重跑同一 ledger 时自动续轮询原 thread_id，物理杜绝双扣。

用法示例：
  python3 tools/lovart_seedance_run.py \
    --account L7 \
    --job seedance-1201-alien-kitchen-v2 \
    --project-name "外星人厨房万把块-v2快节奏30s" \
    --prompt-file "项目/创意短剧/2026-11/1130-外星人厨房万把块翻新/02-生视频提示词/v2-外星人厨房万把块-快节奏强钩子-Seedance25-30秒.md" \
    --attachments URL1 URL2 ... URL9 \
    --out-dir "项目/创意短剧/2026-11/1130-外星人厨房万把块翻新/03-母片与验收" \
    --out-name "v2-L7-外星人厨房万把块-母片.mp4" \
    --ledger "项目/创意短剧/2026-11/1130-外星人厨房万把块翻新/03-母片与验收/生成记录/v2-L7-提交记录.json"
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

AUTHORITATIVE_LOVART_SCRIPTS = Path(
    "/Volumes/外接硬盘/短视频/旧房换新/.cursor/skills/lovart-旧房换新/scripts"
)
AUTHORITATIVE_AGENT_SKILL_DIR = Path(
    "/Volumes/外接硬盘/短视频/旧房换新/.cursor/skills/lovart-api/scripts"
)


def _resolve_lovart_dirs() -> tuple[Path, Path]:
    env_cli = os.environ.get("LOVART_CLI_DIR")
    env_api = os.environ.get("LOVART_API_DIR")
    cwd_cli = (Path.cwd() / "tools/lovart-cli").resolve()
    cli_dir = Path(env_cli).expanduser().resolve() if env_cli else (
        cwd_cli if cwd_cli.is_dir() else AUTHORITATIVE_LOVART_SCRIPTS
    )
    if env_api:
        api_dir = Path(env_api).expanduser().resolve()
    else:
        sibling_api = cli_dir.parent.parent / "lovart-api/scripts"
        api_dir = sibling_api if sibling_api.is_dir() else AUTHORITATIVE_AGENT_SKILL_DIR
    return cli_dir, api_dir


LOVART_SCRIPTS, AGENT_SKILL_DIR = _resolve_lovart_dirs()

sys.path.insert(0, str(LOVART_SCRIPTS))
sys.path.insert(0, str(AGENT_SKILL_DIR))

os.environ["LOVART_INSECURE_SSL"] = "1"
import lovart_netfix  # noqa: E402
from accounts import (  # noqa: E402
    account_home_dir,
    acquire_account_wait,
    find_held_by_job,
    mask_key,
    release_job,
)
from agent_skill import AgentSkill, LocalState  # noqa: E402


def normalize_acc_id(raw: str) -> str:
    m = re.match(r"^(?:acc|l|lovart-?)?(\d+)$", raw.strip(), re.I)
    return f"acc{int(m.group(1))}" if m else raw.strip()


def extract_prompt(
    prompt_path: Path,
    duration: int,
    *,
    ratio: str = "9:16",
    resolution: str = "1080p",
    audio_note: str = "开启原声（有声=必须带完整中文对白人声与真实环境拟音，NO BGM）",
    no_gate_header: bool = False,
) -> str:
    raw = prompt_path.read_text(encoding="utf-8")
    m = re.search(r"```text\n(.*?)\n```", raw, re.S)
    core = m.group(1).strip() if m else raw.strip()
    if no_gate_header or core.startswith("直接调用 generate_video_seedance_v2_5"):
        return core
    orient = "竖屏" if ratio == "9:16" else ("横屏" if ratio == "16:9" else "画幅")
    gate_header = (
        "直接调用 generate_video_seedance_v2_5 生成一条完整视频，严禁先出分镜、规划、首帧或任何静图。\n"
        f"规格锁定：模型 Seedance 2.5（generate_video_seedance_v2_5，禁止 Mini），画质 {resolution}，"
        f"时长 {duration} 秒，{orient} {ratio}，{audio_note}。\n"
        "附件严格按上传顺序对应（若含真人脸或角色定妆照均应先过审当前账号主体库）。"
        "请把以下完整导演指令与全部附件直接传入 generate_video_seedance_v2_5 执行生成：\n\n"
    )
    return gate_header + core


def save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="Lovart Seedance 2.5 抗断线单次发包器")
    ap.add_argument("--account", required=True, help="目标充值号（如 L7 / acc7 / L11）")
    ap.add_argument("--job", required=True, help="固定 job 名，用于单号粘死锁")
    ap.add_argument("--project-name", required=True, help="Lovart 新建项目中文名")
    ap.add_argument("--prompt-file", required=True, help="提示词 .md（自动提取 ```text 块）或 .txt")
    ap.add_argument("--attachments", nargs="*", default=[], help="按顺序排列的附件 URL 列表")
    ap.add_argument("--attachments-json", default="", help="或从 JSON 文件读取 attachments 字段")
    ap.add_argument("--allow-no-attachments", action="store_true", help="纯文生视频时允许不传附件")
    ap.add_argument("--duration", type=int, default=30, help="目标时长秒数（默认 30）")
    ap.add_argument("--ratio", default="9:16", help="画幅比例（默认 9:16）")
    ap.add_argument("--resolution", default="1080p", help="分辨率（默认 1080p）")
    ap.add_argument(
        "--audio-note",
        default="开启原声（有声=必须带完整中文对白人声与真实环境拟音，NO BGM）",
        help="覆盖默认音轨要求",
    )
    ap.add_argument("--no-gate-header", action="store_true", help="不自动拼接规格锁定头")
    ap.add_argument("--mode", default="fast", help="生成模式（默认 fast）")
    ap.add_argument("--out-dir", required=True, help="母片下载目录")
    ap.add_argument("--out-name", default="", help="可选：下载后复制为指定中文母片文件名")
    ap.add_argument("--ledger", required=True, help="防双扣提交记录 JSON 路径")
    ap.add_argument("--max-wait", type=int, default=900, help="最长轮询秒数（默认 900）")
    ap.add_argument("--release-on-finish", action="store_true", help="彻底完成后自动释放占号")
    args = ap.parse_args()

    acc_id = normalize_acc_id(args.account)
    host_map = lovart_netfix.install_runtime_patches()
    print(f"[seedance-run] netfix={host_map}", flush=True)

    # 占号或复用已有占号（严格粘死指定充值号）
    acc = find_held_by_job(args.job)
    if acc:
        if acc.get("id") != acc_id:
            raise RuntimeError(f"job={args.job} 当前持有 {acc.get('id')}，与指定 {acc_id} 不一致！")
    else:
        acc = acquire_account_wait(args.job, kind="recharge", target_id=acc_id, timeout=60)
    home = account_home_dir(int(acc["_index"]))
    os.environ["HOME"] = str(home)
    print(f"[seedance-run] account={acc_id} ak={mask_key(acc['access_key'])} home={home}", flush=True)

    attachments = list(args.attachments)
    if args.attachments_json:
        j = json.loads(Path(args.attachments_json).read_text(encoding="utf-8"))
        attachments = j.get("attachments", attachments)
    if not attachments and not args.allow_no_attachments:
        raise RuntimeError("请通过 --attachments 或 --attachments-json 提供参考附件 URL（纯文生加 --allow-no-attachments）")

    prompt_text = extract_prompt(
        Path(args.prompt_file),
        args.duration,
        ratio=args.ratio,
        resolution=args.resolution,
        audio_note=args.audio_note,
        no_gate_header=args.no_gate_header,
    )
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = Path(args.ledger)

    skill = AgentSkill(
        base_url=os.environ.get("LOVART_BASE_URL", "https://lgw.lovart.ai"),
        access_key=acc["access_key"],
        secret_key=acc["secret_key"],
        timeout=120,
    )
    state = LocalState()

    ledger = {}
    if ledger_path.exists():
        try:
            ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
        except Exception:
            ledger = {}

    tid = ledger.get("thread_id")
    project_id = ledger.get("project_id")

    if tid:
        print(f"[seedance-run] 检测到已有记录，仅恢复轮询原 thread_id={tid}（防双扣）", flush=True)
    else:
        print(f"[seedance-run] 新建专属项目: {args.project_name}", flush=True)
        project_id = skill.create_project()
        state.add_project(project_id, args.project_name)
        print(f"[seedance-run] 单次发送 chat (attachments={len(attachments)}, prompt_chars={len(prompt_text)})...", flush=True)
        tid = skill.send(
            prompt=prompt_text,
            project_id=project_id,
            attachments=attachments or None,
            prefer_models={"VIDEO": ["generate_video_seedance_v2_5"]},
            include_tools=["generate_video_seedance_v2_5"],
            mode=args.mode,
        )
        state.upsert_thread(tid, args.project_name)
        ledger = {
            "job_id": args.job,
            "account": acc_id,
            "project_name": args.project_name,
            "project_id": project_id,
            "thread_id": tid,
            "sent_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "status": "sent",
        }
        save_json(ledger_path, ledger)
        print(f"[seedance-run] 已落盘 thread_id={tid} project_id={project_id}", flush=True)

    # 抗断线轮询
    deadline = time.time() + args.max_wait
    confirmed_once = False
    final_status = "timeout"
    last_log = 0.0
    net_errs = 0

    try:
        while time.time() < deadline:
            try:
                st = skill.get_status(tid)
                net_errs = 0
                status = st.get("status", "running")
                now = time.time()
                elapsed = int(args.max_wait - (deadline - now))
                if now - last_log >= 25 or status != "running":
                    print(f"  [{elapsed}s] status={status}", flush=True)
                    last_log = now

                if status == "abort":
                    final_status = "abort"
                    break

                if status == "done":
                    time.sleep(5)
                    st2 = skill.get_status(tid)
                    if st2.get("status") in ("done", "abort"):
                        chk = skill.get_result(tid)
                        pc = chk.get("pending_confirmation")
                        if pc and not confirmed_once:
                            pc_s = json.dumps(pc, ensure_ascii=False)
                            print(f"  [pending_confirmation] {pc_s[:400]}", flush=True)
                            if "seedance" in pc_s.lower() or "video" in pc_s.lower():
                                skill.confirm(tid)
                                confirmed_once = True
                                time.sleep(5)
                                continue
                            final_status = "refused_non_video_pc"
                            break
                        final_status = st2.get("status")
                        break

                if not confirmed_once and elapsed >= 20 and int(now) % 15 < 5:
                    try:
                        chk = skill.get_result(tid)
                        pc = chk.get("pending_confirmation")
                        if pc:
                            pc_s = json.dumps(pc, ensure_ascii=False)
                            print(f"  [pending_confirmation] {pc_s[:400]}", flush=True)
                            if "seedance" in pc_s.lower() or "video" in pc_s.lower():
                                skill.confirm(tid)
                                confirmed_once = True
                            else:
                                final_status = "refused_non_video_pc"
                                break
                    except Exception:
                        pass
            except Exception as e:
                net_errs += 1
                print(f"  [poll net retry #{net_errs}] {str(e)[:180]}", flush=True)
                if net_errs >= 20:
                    raise
                time.sleep(min(15, 3 * net_errs))
                continue
            time.sleep(5)

        result = None
        for i in range(5):
            try:
                result = skill.get_result(tid)
                break
            except Exception as e:
                print(f"  [get_result retry #{i+1}] {e}", flush=True)
                time.sleep(4)
        if result is None:
            raise RuntimeError(f"无法拉取 thread_id={tid} 的最终结果")

        result["final_status"] = final_status
        result["project_id"] = project_id
        result["thread_id"] = tid
        dl = skill.download_artifacts(result, output_dir=str(out_dir))
        result["downloaded"] = dl

        named_path = None
        if args.out_name:
            for item in dl:
                if item.get("type") == "video" and item.get("local_path") and Path(item["local_path"]).exists():
                    dst = out_dir / args.out_name
                    shutil.move(item["local_path"], str(dst))
                    named_path = str(dst)
                    item["renamed_path"] = named_path
                    break

        ledger.update({
            "status": final_status,
            "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "downloaded": dl,
            "named_output": named_path,
        })
        save_json(ledger_path, ledger)
        save_json(ledger_path.with_name(ledger_path.stem + "-完整结果.json"), result)
        print(json.dumps(ledger, indent=2, ensure_ascii=False), flush=True)
        return 0 if final_status == "done" else 2
    finally:
        if args.release_on_finish:
            release_job(args.job)
            print(f"[seedance-run] 已释放占号 job={args.job}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
