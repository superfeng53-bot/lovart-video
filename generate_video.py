#!/usr/bin/env python3
"""用 Lovart 官方客户端生成一条视频并下载到本地。

账号只从本目录 .env 或 accounts.json 读取，不写进命令历史以外的仓库文件。
首次运行会把官方客户端克隆到 vendor/（不提交）。

默认最佳实践（可显式关掉）：
- 账号设为 fast（扣积分、不排队）
- Agent 推理 --mode fast
- Seedance 2.5 / 1080p / 9:16
- 提示词强制「只要视频、必须有音轨」
- 落盘后用 ffprobe 验收是否有音轨

--model happywan-prime（同义 happywan-v4-prime、wan-v4-prime）改走
Lovart Agent CLI 的 HappyWan-Prime（generate_video_wan_v4_prime）。
未写 --seconds 时规格为 1080P、45 秒、9:16、有声。这不是百炼 bl，
也没有单独的 happywan 命令。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
time = __import__("time")
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OFFICIAL_REPO = "https://github.com/lovartai/lovart-skill.git"
CLI_REL = Path("vendor/lovart-skill/skills/lovart-skill/scripts/agent_skill.py")
PLACEHOLDERS = {
    "",
    "ak_xxx",
    "sk_xxx",
    "ak_yyy",
    "sk_yyy",
    "your_access_key",
    "your_secret_key",
}
# Lovart Agent CLI 的 HappyWan-Prime。不是百炼 bl，也不是
# generate_video_wan_v4（非 Prime）或 generate_video_wan_v3_prime。
# 画布名 wan/wan-4-0-prime 只用于画布 API。
HAPPYWAN_PRIME_TOOL = "generate_video_wan_v4_prime"
HAPPYWAN_PRIME_LABEL = "HappyWan-Prime"
HAPPYWAN_PRIME_MIN_SECONDS = 2
HAPPYWAN_PRIME_MAX_SECONDS = 45
HAPPYWAN_PRIME_SECONDS = HAPPYWAN_PRIME_MAX_SECONDS
HAPPYWAN_PRIME_RESOLUTION = "1080P"
HAPPYWAN_RESOLUTIONS = ("480P", "720P", "1080P")
MODELS = {
    "seedance2.5": "generate_video_seedance_v2_5",
    "seedance2.0": "generate_video_seedance_v2_0",
    "seedance2.0-fast": "generate_video_seedance_v2_0_fast",
    "mini": "generate_video_seedance_v2_0_mini",
    "happywan-prime": HAPPYWAN_PRIME_TOOL,
    "happywan-v4-prime": HAPPYWAN_PRIME_TOOL,
    "wan-v4-prime": HAPPYWAN_PRIME_TOOL,
}
MODEL_LABELS = {
    "seedance2.5": "Seedance 2.5",
    "seedance2.0": "Seedance 2.0",
    "seedance2.0-fast": "Seedance 2.0 Fast",
    "mini": "Seedance 2.0 Mini",
    "happywan-prime": HAPPYWAN_PRIME_LABEL,
    "happywan-v4-prime": HAPPYWAN_PRIME_LABEL,
    "wan-v4-prime": HAPPYWAN_PRIME_LABEL,
}
DEFAULT_RESOLUTION = "1080p"
DEFAULT_ASPECT = "9:16"


def die(message: str, code: int = 1) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(code)


def load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def load_account_file(account_id: str | None) -> None:
    path = ROOT / "accounts.json"
    if account_id and not path.is_file():
        die("指定了 --account，但还没有 accounts.json。请复制 accounts.example.json 再填写。")
    if not path.is_file():
        return
    if not account_id and os.environ.get("LOVART_ACCESS_KEY") and os.environ.get("LOVART_SECRET_KEY"):
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    accounts = data.get("accounts") or []
    if not accounts:
        die(f"{path} 里没有 accounts。")
    if account_id:
        chosen = next((item for item in accounts if str(item.get("id")) == account_id), None)
        if chosen is None:
            ids = ", ".join(str(item.get("id")) for item in accounts)
            die(f"accounts.json 里没有 id={account_id}。现有：{ids}")
    else:
        index = int(data.get("active_index") or 0)
        if index < 0 or index >= len(accounts):
            die(f"active_index={index} 超出账号列表。")
        chosen = accounts[index]
    os.environ["LOVART_ACCESS_KEY"] = str(chosen.get("access_key") or "")
    os.environ["LOVART_SECRET_KEY"] = str(chosen.get("secret_key") or "")


def require_keys() -> None:
    load_dotenv(ROOT / ".env")
    access = os.environ.get("LOVART_ACCESS_KEY", "").strip()
    secret = os.environ.get("LOVART_SECRET_KEY", "").strip()
    if access in PLACEHOLDERS or secret in PLACEHOLDERS:
        die(
            "还没有可用的 Lovart 账号。\n"
            "  1. 复制 .env.example 为 .env\n"
            "  2. 填入 LOVART_ACCESS_KEY 和 LOVART_SECRET_KEY\n"
            "     （Lovart 网页 → 头像菜单 → AK/SK 管理）\n"
            "多账号可改用 accounts.json（见 accounts.example.json），再用 --account 选择。"
        )


def ensure_cli() -> Path:
    cli = ROOT / CLI_REL
    if cli.is_file():
        return cli
    dest = ROOT / "vendor" / "lovart-skill"
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    print("首次运行，正在下载官方客户端 https://github.com/lovartai/lovart-skill …", flush=True)
    subprocess.run(["git", "clone", "--depth", "1", OFFICIAL_REPO, str(dest)], check=True)
    if not cli.is_file():
        die(f"官方仓库已下载，但没有找到 {cli}")
    return cli


def parse_json(text: str) -> dict:
    decoder = json.JSONDecoder()
    start = text.find("{")
    if start < 0:
        die(text.strip() or "命令没有返回 JSON")
    try:
        obj, _ = decoder.raw_decode(text[start:])
    except json.JSONDecodeError as exc:
        die(f"无法解析返回 JSON：{exc}\n{text[:1000]}")
    if not isinstance(obj, dict):
        die("返回的不是 JSON 对象")
    return obj


def run_cli(cli: Path, args: list[str], *, heartbeat: str = "", allow_fail: bool = False) -> dict:
    cmd = [sys.executable, str(cli), *args]
    stop = threading.Event()

    def beat() -> None:
        started = time.time()
        while not stop.wait(30):
            elapsed = int(time.time() - started)
            print(f"…{heartbeat}已等待 {elapsed} 秒（仍是同一条，没有重新提交）", flush=True)

    worker = None
    if heartbeat:
        worker = threading.Thread(target=beat, daemon=True)
        worker.start()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    finally:
        stop.set()
    if proc.stderr.strip():
        print(proc.stderr, file=sys.stderr, end="" if proc.stderr.endswith("\n") else "\n")
    if proc.returncode != 0:
        if allow_fail:
            return {"ok": False, "returncode": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}
        if proc.stdout.strip():
            print(proc.stdout, file=sys.stderr)
        raise SystemExit(proc.returncode)
    if not proc.stdout.strip():
        return {"ok": True}
    return parse_json(proc.stdout)


def ensure_account_fast(cli: Path, *, force: bool) -> None:
    """把账号切到 fast（扣积分、不排队）。封面生图才用 unlimited。"""
    if not force:
        return
    print("账号模式：set-mode --fast（扣积分、不排队）", flush=True)
    payload = run_cli(cli, ["set-mode", "--fast"], allow_fail=True)
    if payload.get("ok") is False:
        print(
            "警告：set-mode --fast 失败，仍会用 --mode fast 提交。"
            "请手动执行：python3 generate_video.py set-fast",
            file=sys.stderr,
        )
        return
    if payload and payload.get("ok") is not False:
        print(json.dumps(payload, ensure_ascii=False), flush=True)


def save_last(out_dir: Path, payload: dict) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "last-run.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def local_files(payload: dict) -> list[str]:
    found = []
    for item in payload.get("downloaded") or []:
        path = item.get("local_path")
        if path:
            found.append(path)
    return found


def has_audio_stream(path: str) -> bool | None:
    """True=有音轨，False=无音轨，None=无法检测。"""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    try:
        proc = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-select_streams",
                "a",
                "-show_entries",
                "stream=codec_type",
                "-of",
                "csv=p=0",
                path,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    return "audio" in (proc.stdout or "").lower()


def verify_videos(payload: dict, *, require_audio: bool, allow_silent: bool) -> None:
    files = local_files(payload)
    videos = [path for path in files if path.lower().endswith((".mp4", ".mov", ".webm"))]
    if not videos:
        return
    missing = []
    unknown = []
    for path in videos:
        result = has_audio_stream(path)
        if result is True:
            print(f"音轨验收：{path} → 有音轨", flush=True)
        elif result is False:
            print(f"音轨验收：{path} → 无音轨", flush=True)
            missing.append(path)
        else:
            print(f"音轨验收：{path} → 未安装 ffprobe，跳过检测", flush=True)
            unknown.append(path)
    if missing and require_audio and not allow_silent:
        die(
            "落盘视频没有音轨。这通常是因为提示词没写「有声=…」。\n"
            "不要立刻重新提交同一条（会再扣费）。先看 GOTCHAS.md，确认提示词后再开新任务。\n"
            "若你本来就要无声片：加 --silent 或 --allow-silent-output。\n"
            "无声文件：\n  - " + "\n  - ".join(missing),
            code=4,
        )


def report(payload: dict, out_dir: Path, *, require_audio: bool = True, allow_silent: bool = False) -> None:
    save_last(out_dir, payload)
    status = payload.get("final_status") or payload.get("status") or ""
    thread_id = payload.get("thread_id") or ""
    project_id = payload.get("project_id") or ""
    print(f"状态: {status or '未知'}")
    if thread_id:
        print(f"线程: {thread_id}")
    if project_id:
        print(f"项目: {project_id}")
        print(f"画布: https://www.lovart.ai/canvas?projectId={project_id}")
    files = local_files(payload)
    if files:
        print("文件:")
        for path in files:
            print(f"  {path}")
    videos = [path for path in files if path.lower().endswith((".mp4", ".mov", ".webm"))]
    if status == "done" and not videos:
        print("这次没有下载到视频文件。请看上面的返回；若只有图片，改提示词明确只要视频。")
    print(f"记录: {out_dir / 'last-run.json'}")
    if status in {"done", ""} or videos:
        verify_videos(payload, require_audio=require_audio, allow_silent=allow_silent)


def cost_text(pending: dict) -> str:
    if not isinstance(pending, dict):
        return ""
    for key in ("estimated_cost", "estimatedCost", "cost", "credits"):
        if pending.get(key) not in (None, ""):
            return f"预估消耗约 {pending[key]} 积分。"
    return "返回里没有单独的预估积分字段，完整确认信息如下。"


def is_happywan_prime(args: argparse.Namespace) -> bool:
    tool = str(getattr(args, "tool", "") or "").strip()
    if tool:
        return tool == HAPPYWAN_PRIME_TOOL
    return MODELS.get(str(getattr(args, "model", "") or "")) == HAPPYWAN_PRIME_TOOL


def model_label(args: argparse.Namespace) -> str:
    if is_happywan_prime(args):
        return HAPPYWAN_PRIME_LABEL
    if args.tool:
        return args.tool
    return MODEL_LABELS.get(args.model, args.model)


def resolution_spec(args: argparse.Namespace) -> str:
    resolution = str(getattr(args, "resolution", "") or "").strip()
    if not is_happywan_prime(args):
        return resolution
    if not resolution:
        return ""
    canonical = resolution.upper()
    if canonical not in HAPPYWAN_RESOLUTIONS:
        allowed = "、".join(HAPPYWAN_RESOLUTIONS)
        die(
            f"HappyWan-Prime 的分辨率只能是 {allowed}，默认 {HAPPYWAN_PRIME_RESOLUTION}。"
            f"收到 {resolution}。"
        )
    return canonical


def duration_spec(args: argparse.Namespace) -> int:
    """写入提示词的秒数。Seedance 返回 0 表示不写时长。"""
    if not is_happywan_prime(args):
        return int(args.seconds or 0)
    seconds = int(args.seconds or HAPPYWAN_PRIME_SECONDS)
    if seconds < HAPPYWAN_PRIME_MIN_SECONDS or seconds > HAPPYWAN_PRIME_MAX_SECONDS:
        die(
            "HappyWan-Prime 的时长只能是 "
            f"{HAPPYWAN_PRIME_MIN_SECONDS}–{HAPPYWAN_PRIME_MAX_SECONDS} 秒。"
            f"未写 --seconds 时默认 {HAPPYWAN_PRIME_SECONDS} 秒；更短请传 --seconds。"
            f"收到 {seconds}。"
        )
    return seconds


def prepare_generation_specs(args: argparse.Namespace) -> None:
    """校验模型规格。非法的 HappyWan-Prime 参数会直接退出，不访问账号。"""
    resolution_spec(args)
    duration_spec(args)


def audio_spec(args: argparse.Namespace) -> str:
    if args.silent:
        return ""
    if args.spoken:
        return "有声=必须带口播人声音轨（开口同步出声，禁止只出无声画面）"
    return "有声=必须带可听见的音轨（环境声/动作声/人声均可，禁止只出无声画面）"


def build_prompt(args: argparse.Namespace) -> str:
    if args.prompt_file:
        prompt = Path(args.prompt_file).read_text(encoding="utf-8").strip()
    else:
        prompt = (args.prompt or "").strip()
    if not prompt:
        die("请用 --prompt 或 --prompt-file 提供提示词。")

    resolution = resolution_spec(args) or (
        HAPPYWAN_PRIME_RESOLUTION if is_happywan_prime(args) else DEFAULT_RESOLUTION
    )
    aspect = args.aspect or DEFAULT_ASPECT
    specs = [resolution, aspect]
    seconds = duration_spec(args)
    if seconds:
        specs.append(f"时长 {seconds} 秒")
    audio = audio_spec(args)
    if audio:
        specs.append(audio)

    if not args.no_direct:
        kind = "口播视频" if args.spoken else "视频"
        label = model_label(args)
        prefix = (
            f"用 {label} 直接生成一条{kind}，规格："
            + "，".join(specs)
            + "。严格按下面提示词执行"
            + ("，一字不改台词" if args.spoken else "")
            + "。禁止先生成分镜图、规划图、首帧图或任何静图；"
            "禁止视觉规划子代理；只调用视频工具出视频，不要先出图。\n"
        )
        prompt = prefix + prompt
    else:
        prompt = prompt.rstrip() + "\n规格：" + "，".join(specs) + "。"
    return prompt


def tool_name(args: argparse.Namespace) -> str:
    if args.tool:
        return args.tool
    if args.model not in MODELS:
        die(f"未知模型 {args.model}。可选：{', '.join(MODELS)}")
    return MODELS[args.model]


def locked_video_flags(tool: str) -> list[str]:
    """只允许这一个视频工具，禁止 Agent 改去别的模型或先出静图。"""
    return [
        "--prefer-models",
        json.dumps({"VIDEO": [tool]}, ensure_ascii=False),
        "--include-tools",
        tool,
    ]


def upload_files(cli: Path, files: list[str]) -> list[str]:
    urls = []
    for file_name in files:
        path = Path(file_name).expanduser().resolve()
        if not path.is_file():
            die(f"找不到参考文件: {path}")
        print(f"上传 {path.name} …", flush=True)
        payload = run_cli(cli, ["upload", "--file", str(path)])
        url = payload.get("url")
        if not url:
            die(f"上传没有返回 URL：{json.dumps(payload, ensure_ascii=False)}")
        print(url)
        urls.append(url)
    return urls


def confirm(cli: Path, thread_id: str, out_dir: Path, timeout: int) -> dict:
    print("正在确认这条视频并等待完成…", flush=True)
    return run_cli(
        cli,
        [
            "--timeout",
            str(timeout),
            "confirm",
            "--thread-id",
            thread_id,
            "--json",
            "--download",
            "--output-dir",
            str(out_dir),
        ],
        heartbeat="确认后仍在生成，",
    )


def fetch_result(cli: Path, thread_id: str, out_dir: Path, *, download: bool) -> dict:
    args = ["result", "--thread-id", thread_id]
    if download:
        args.extend(["--download", "--output-dir", str(out_dir)])
    return run_cli(cli, args)


def resume(cli: Path, thread_id: str, out_dir: Path, timeout: int) -> dict:
    """盯住已经提交的线程直到完成、放弃或再次待确认。不会重新发送提示词。"""
    print(f"继续等待原线程 {thread_id}，不会重新提交。", flush=True)
    deadline = time.time() + timeout
    started = time.time()
    while time.time() < deadline:
        status_payload = run_cli(cli, ["status", "--thread-id", thread_id])
        status = str(status_payload.get("status") or "")
        elapsed = int(time.time() - started)
        print(f"…原线程状态 {status or '未知'}，已等待 {elapsed} 秒", flush=True)
        if status == "done":
            time.sleep(5)
            status_payload = run_cli(cli, ["status", "--thread-id", thread_id])
            status = str(status_payload.get("status") or status)
        if status in {"done", "abort"}:
            payload = fetch_result(cli, thread_id, out_dir, download=True)
            payload["thread_id"] = payload.get("thread_id") or thread_id
            payload["final_status"] = status
            return payload
        try:
            peeked = fetch_result(cli, thread_id, out_dir, download=False)
        except SystemExit:
            peeked = {}
        if peeked.get("pending_confirmation"):
            peeked["thread_id"] = peeked.get("thread_id") or thread_id
            peeked["final_status"] = "pending_confirmation"
            return peeked
        time.sleep(15)
    die(
        "等待超时，生成可能还在进行。不要重新提交。过一会儿再执行：\n"
        f"  python3 generate_video.py resume --thread-id {thread_id} --out {out_dir}",
        code=3,
    )
    return {}


def generate(cli: Path, args: argparse.Namespace, out_dir: Path) -> dict:
    prepare_generation_specs(args)
    ensure_account_fast(cli, force=not args.no_set_fast)
    prompt = build_prompt(args)
    tool = tool_name(args)
    attachments = list(args.attachment or [])
    if args.file:
        attachments.extend(upload_files(cli, args.file))
    cmd = [
        "--timeout",
        str(args.timeout),
        "chat",
        "--prompt",
        prompt,
        "--json",
        "--download",
        "--output-dir",
        str(out_dir),
        "--mode",
        args.mode,
        *locked_video_flags(tool),
    ]
    if args.project_id:
        cmd.extend(["--project-id", args.project_id])
    if args.thread_id:
        cmd.extend(["--thread-id", args.thread_id])
    if attachments:
        cmd.append("--attachments")
        cmd.extend(attachments)
    print(
        f"提交一条视频（模型 {tool}，mode={args.mode}，"
        f"{'要求有声' if not args.silent else '允许无声'}）。"
        "高价操作会先停在确认，不会自动扣费。",
        flush=True,
    )
    if args.show_prompt:
        print("--- 实际提交提示词 ---")
        print(prompt)
        print("----------------------")
    payload = run_cli(cli, cmd, heartbeat="正在生成，")
    status = payload.get("final_status")
    thread_id = str(payload.get("thread_id") or "")
    project_id = payload.get("project_id")
    if status == "timeout" and thread_id:
        print("等待超时。继续盯同一条，不重新提交。", flush=True)
        payload = resume(cli, thread_id, out_dir, args.timeout)
        payload.setdefault("project_id", project_id)
        status = payload.get("final_status")
        thread_id = str(payload.get("thread_id") or thread_id)
    if status == "pending_confirmation":
        payload = stop_or_confirm(cli, payload, out_dir, args.yes, args.timeout)
    return payload


def stop_or_confirm(cli: Path, payload: dict, out_dir: Path, auto_yes: bool, timeout: int) -> dict:
    thread_id = str(payload.get("thread_id") or "")
    pending = payload.get("pending_confirmation") or {}
    print(cost_text(pending))
    print(json.dumps(pending, ensure_ascii=False, indent=2))
    if not auto_yes:
        print(
            "还没有扣费。看过价钱后执行：\n"
            f"  python3 generate_video.py confirm --thread-id {thread_id} --out {out_dir}"
        )
        save_last(out_dir, payload)
        raise SystemExit(2)
    confirmed = confirm(cli, thread_id, out_dir, timeout)
    confirmed.setdefault("thread_id", thread_id)
    confirmed.setdefault("project_id", payload.get("project_id"))
    if confirmed.get("final_status") == "timeout":
        confirmed = resume(cli, thread_id, out_dir, timeout)
        confirmed.setdefault("project_id", payload.get("project_id"))
    return confirmed


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--account",
        default="",
        help="accounts.json 里的 id。不填则用 .env，或文件里的 active_index",
    )
    parser = argparse.ArgumentParser(
        description="填好 Lovart AK/SK 后生成并下载一条视频。直接写 --prompt 时等价于 generate。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "默认会：账号 set-mode --fast、Agent --mode fast、1080p、9:16、提示词强制有声、"
            "落盘后 ffprobe 验音轨。详见 GOTCHAS.md。\n"
            "HappyWan-Prime：--model happywan-prime（同义 happywan-v4-prime、wan-v4-prime）\n"
            "  锁定 generate_video_wan_v4_prime。这是 Lovart Agent CLI，不是百炼 bl。\n"
            "  未写 --seconds 时默认 1080P、45 秒、9:16、有声。更短才传 --seconds（2–45）。\n"
            "示例：\n"
            "  python3 generate_video.py check\n"
            "  python3 generate_video.py --prompt \"雨夜街道\" --seconds 5\n"
            "  python3 generate_video.py --model happywan-prime --prompt \"雨夜街道\"\n"
            "  python3 generate_video.py --spoken --prompt-file examples/prompt-spoken.txt\n"
            "  python3 generate_video.py confirm --thread-id 线程号\n"
            "  python3 generate_video.py resume --thread-id 线程号"
        ),
    )
    sub = parser.add_subparsers(dest="command")

    gen = sub.add_parser("generate", parents=[common], help="生成一条视频（默认命令）")
    gen.add_argument("--prompt", default="", help="提示词原文")
    gen.add_argument("--prompt-file", default="", help="从文件读提示词")
    gen.add_argument("--out", default=str(ROOT / "output"), help="下载目录")
    gen.add_argument("--timeout", type=int, default=1200, help="单次等待秒数，默认 1200")
    gen.add_argument(
        "--model",
        default="seedance2.5",
        choices=sorted(MODELS),
        help=(
            "默认 seedance2.5。"
            "happywan-prime、happywan-v4-prime、wan-v4-prime 都是 Lovart HappyWan-Prime"
            f"（{HAPPYWAN_PRIME_TOOL}）；未写 --seconds 时为 1080P、45 秒、9:16、有声"
        ),
    )
    gen.add_argument("--tool", default="", help="直接指定工具名，覆盖 --model")
    gen.add_argument(
        "--seconds",
        type=int,
        default=0,
        help=(
            "写入提示词的时长。Seedance 省略或 0 表示不追加。"
            f"HappyWan-Prime 省略时默认 {HAPPYWAN_PRIME_SECONDS} 秒"
            f"（允许 {HAPPYWAN_PRIME_MIN_SECONDS}–{HAPPYWAN_PRIME_MAX_SECONDS}）"
        ),
    )
    gen.add_argument(
        "--resolution",
        default=DEFAULT_RESOLUTION,
        help=(
            f"默认 {DEFAULT_RESOLUTION}。传空字符串可去掉。"
            "HappyWan-Prime 默认写成 1080P，可选 480P/720P/1080P"
        ),
    )
    gen.add_argument(
        "--aspect",
        default=DEFAULT_ASPECT,
        help=f"默认 {DEFAULT_ASPECT}。传空字符串可去掉",
    )
    gen.add_argument("--file", action="append", default=[], help="本地参考图或音频，可重复")
    gen.add_argument("--attachment", action="append", default=[], help="已经上传好的 URL，可重复")
    gen.add_argument("--project-id", default="", help="复用已有项目")
    gen.add_argument("--thread-id", default="", help="在同一对话里继续改")
    gen.add_argument(
        "--mode",
        choices=["fast", "thinking"],
        default="fast",
        help="Agent 推理模式，默认 fast。thinking 更慢且容易先规划出图",
    )
    gen.add_argument(
        "--no-set-fast",
        action="store_true",
        help="不要调用账号 set-mode --fast（默认会切到 fast）",
    )
    gen.add_argument(
        "--spoken",
        action="store_true",
        help="口播片：提示词改用「必须带口播人声音轨」",
    )
    gen.add_argument(
        "--silent",
        action="store_true",
        help="明确要无声片：不写有声约束，也不因无音轨失败",
    )
    gen.add_argument(
        "--allow-silent-output",
        action="store_true",
        help="仍写有声约束，但落盘无音轨时只警告、不退出失败",
    )
    gen.add_argument("--show-prompt", action="store_true", help="打印实际提交给 Lovart 的完整提示词")
    gen.add_argument("--yes", action="store_true", help="确认页出现后直接同意扣费")
    gen.add_argument("--no-direct", action="store_true", help="不自动加「只出视频/必须有声」前缀")

    chk = sub.add_parser("check", parents=[common], help="只用账号查当前生成模式，不生视频")
    chk.add_argument("--timeout", type=int, default=60)

    fast = sub.add_parser("set-fast", parents=[common], help="把账号切到 fast（扣积分、不排队）")
    unl = sub.add_parser(
        "set-unlimited",
        parents=[common],
        help="把账号切到 unlimited（免费队列；本仓库生视频默认不用）",
    )

    up = sub.add_parser("upload", parents=[common], help="上传本地文件，打印 CDN URL")
    up.add_argument("--file", required=True)

    con = sub.add_parser("confirm", parents=[common], help="同意一条已经报价的视频并下载")
    con.add_argument("--thread-id", required=True)
    con.add_argument("--out", default=str(ROOT / "output"))
    con.add_argument("--timeout", type=int, default=1200)
    con.add_argument("--silent", action="store_true")
    con.add_argument("--allow-silent-output", action="store_true")

    res = sub.add_parser("resume", parents=[common], help="超时或断线后继续等原来那一条并下载")
    res.add_argument("--thread-id", required=True)
    res.add_argument("--out", default=str(ROOT / "output"))
    res.add_argument("--timeout", type=int, default=1200)
    res.add_argument("--silent", action="store_true")
    res.add_argument("--allow-silent-output", action="store_true")
    return parser


def main() -> None:
    argv = sys.argv[1:]
    known = {
        "check",
        "upload",
        "confirm",
        "resume",
        "generate",
        "set-fast",
        "set-unlimited",
        "-h",
        "--help",
    }
    if not argv:
        argv = ["-h"]
    elif argv[0] not in known:
        argv = ["generate", *argv]
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "generate":
        prepare_generation_specs(args)
    load_dotenv(ROOT / ".env")
    load_account_file(args.account or None)
    require_keys()
    cli = ensure_cli()

    if args.command == "check":
        payload = run_cli(cli, ["query-mode"])
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    if args.command == "set-fast":
        ensure_account_fast(cli, force=True)
        return

    if args.command == "set-unlimited":
        print("账号模式：set-mode --unlimited（免费队列）", flush=True)
        payload = run_cli(cli, ["set-mode", "--unlimited"])
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    if args.command == "upload":
        urls = upload_files(cli, [args.file])
        print(json.dumps({"url": urls[0]}, ensure_ascii=False))
        return

    out_dir = Path(args.out).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    require_audio = not getattr(args, "silent", False)
    allow_silent = bool(getattr(args, "allow_silent_output", False) or getattr(args, "silent", False))

    if args.command == "confirm":
        payload = confirm(cli, args.thread_id, out_dir, args.timeout)
        if payload.get("final_status") == "timeout":
            payload = resume(cli, args.thread_id, out_dir, args.timeout)
        if payload.get("final_status") == "pending_confirmation":
            payload = stop_or_confirm(cli, payload, out_dir, False, args.timeout)
        report(payload, out_dir, require_audio=require_audio, allow_silent=allow_silent)
        return

    if args.command == "resume":
        payload = resume(cli, args.thread_id, out_dir, args.timeout)
        if payload.get("final_status") == "pending_confirmation":
            payload = stop_or_confirm(cli, payload, out_dir, False, args.timeout)
        report(payload, out_dir, require_audio=require_audio, allow_silent=allow_silent)
        return

    payload = generate(cli, args, out_dir)
    report(
        payload,
        out_dir,
        require_audio=not args.silent,
        allow_silent=args.allow_silent_output or args.silent,
    )


if __name__ == "__main__":
    main()
