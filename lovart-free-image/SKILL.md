---
name: lovart-free-image
description: >-
  使用本机共享 Lovart 免费账号池自动轮询抢号出图（Seedream 5.5 默认，被拒回退 GPT Image 2.6 Flare Auto）、
  生成封面（cover_oneshot.py）、管理免费/充值号占用锁（accounts.py）及修复 fake-ip/SSL 网络（lovart_netfix.py）。
  当用户需要用 Lovart 免费账号出图、定妆照、场景底图、封面、查号池状态、重置额度或排查 Lovart 网关错误时使用。
---

# Lovart 免费账号出图与共享号池入口

本 Skill 为跨项目、跨 Agent（Antigravity / Cursor / WorkBuddy / Claude Code）通用的 Lovart 生图与号池 CLI 入口；`scripts/` 与 `data/` 通过软链接直接指向本机唯一权威底盘：

- 权威脚本目录：`/Volumes/外接硬盘/短视频/旧房换新/.cursor/skills/lovart-旧房换新/scripts/`
- 权威账号数据：`/Volumes/外接硬盘/短视频/旧房换新/.cursor/skills/lovart-旧房换新/data/accounts.json`（含 `accounts.lock`、`runtime.json`、`homes/accN/`）
- 平台真余额快照：`/Volumes/外接硬盘/短视频/Lovart/余额快照/`

调用前与调用中所有门禁规则与 **`lovart-account-gates`** 保持完全一致。

## 核心硬门禁

1. **免费号 = 只生图；充值号 = 禁生图**：所有普通生图、定妆照、场景底图、封面仅使用 `free` 池（`lovart_run.py` / `accounts.py acquire` 默认已跳过 `recharge`）。**严禁**传入 `--kind recharge` 去抢充值号出图；免费池全部耗尽时停下报给用户。
2. **模型钉死与单次回退**：
   - 生图默认 **Seedream 5.5**（`generate_image_seedream_v5_5`）。
   - Agent CLI 这一档已平台 TOOL_FAILED 时，改走本仓库 `bin/lovart-seedream-pure-image.sh`（默认 dry-run；真 create 须同时 `--no-dry-run --allow-create-once`）。不要去 `grok-bot-lovart`。
   - 仅当 Seedream 5.5 不可用、被拒或实际未命中时，降级切换一次 **GPT Image 2.6 Flare Auto**（`generate_image_gpt_image_2_6_flare`）；提示词中的模型名须同步修改。
   - **锁脸、人物定妆照与封面严禁使用 Nano Banana 系**。
3. **chat 前先开无限队列 + 网关修复**：
   - 生图前先执行 `set-mode --unlimited`（或用已内置该步的 `cover_oneshot.py`），避免误烧额度。
   - 遇 `UNEXPECTED_EOF` / DNS 落在 `198.18.*`（Clash fake-ip）属网络问题，调用 `lovart_netfix.py`，**不要** `mark_exhausted`，更不要用切号试网。
4. **报错与池空判定**：
   - 单号报 `Insufficient credits` 不代表整个免费池没额度；由 `lovart_run.py` 自动 `mark_exhausted` 并切下一免费号。
   - 只有 JSON 返回 `pool_dead: true` 或 `acquire` 退出码 `2` 才向用户报免费池空；若用户提示「还有额度」，用 `accounts.py reset` 清状态后重试，禁手搓探活。
5. **同 job 粘号与独立 HOME**：多步任务（upload → project → chat）固定同一个 `--job <job_id>`，全部完成后再 `release`；每号使用隔离 `data/homes/accN/`，禁止共用 `~/.lovart/state.json`。

## 常用标准命令

> 以下路径在全局统一后，通过 `~/.agents/skills/lovart-free-image/scripts/...` 或各 Agent 对应 skills 目录均可直接执行，底层全部指向同一份脚本与 `data/`。

### 1. 通用单次/多步生图（自动抢号、遇额度错切号、下载）

```bash
S=~/.agents/skills/lovart-free-image/scripts

# 抢号并设置 unlimited，执行生图后释放（建议多步固定同一 --job）
export LOVART_JOB_ID="img-$(date +%m%d-%H%M%S)"
python3 "$S/lovart_run.py" --job "$LOVART_JOB_ID" set-mode --unlimited
python3 "$S/lovart_run.py" --job "$LOVART_JOB_ID" upload --file /abs/path/ref.png
python3 "$S/lovart_run.py" --job "$LOVART_JOB_ID" --release chat \
  --prefer-models '{"IMAGE":["generate_image_seedream_v5_5"]}' \
  --include-tools generate_image_seedream_v5_5 \
  --download --out /abs/path/out_dir \
  "你的生图提示词"
```

### 2. 一键封面出图（自带 unlimited、换 job 重试与回退）

```bash
python3 ~/.agents/skills/lovart-free-image/scripts/cover_oneshot.py \
  --job cover-demo \
  --person /abs/person.png \
  --scene /abs/scene.png \
  --prompt-file /abs/prompt.txt \
  --out /abs/cover.jpg \
  --json
```

### 3. 号池查询 / 占号 / 释放 / 重置 / 网关检测

```bash
A=~/.agents/skills/lovart-free-image/scripts/accounts.py

python3 "$A" list
python3 "$A" active
python3 "$A" credits
python3 "$A" release --job "<job_id>"
python3 "$A" clear-stale
python3 "$A" reset

# 检验 fake-ip / SSL 修复
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy
export LOVART_INSECURE_SSL=1
python3 ~/.agents/skills/lovart-free-image/scripts/lovart_netfix.py
```

## 账号写入规范

- 所有对 `accounts.json` 的状态更新必须通过 `accounts.py` 子命令执行（自带 `accounts.lock` 文件锁），严禁手改或直接 `json.dump` 覆盖，以免冲掉其他 Agent 的并发状态。
- 本 Skill 只负责通用免费生图与号池工具调用；「旧房翻新」专属业务流程仍保留在原项目 `旧房换新/.cursor/skills/lovart-旧房换新/` 中。
