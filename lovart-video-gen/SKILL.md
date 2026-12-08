---
name: lovart-video-gen
description: >-
  使用本机共享 Lovart 充值账号池执行 Seedance 2.5 抗断线防双扣生视频（lovart_seedance_run.py）、
  主体库人脸/角色图/音色全自动上传与 ARK_SD2 过审（lovart_subject_lib.cjs），以及路由画布 Wan 3.0 / MAGI-2。
  当用户需要用 Lovart 充值号出视频、上传角色图或参考音到 Lovart 主体库、查询实时充值号余额时使用。
---

# Lovart 生视频与主体库自动过审（全局通用版）

本 Skill 为全本机跨项目、跨 Agent 共用的 Lovart 生视频工具入口。执行前所有门禁须对齐 **`lovart-account-gates`**。

- 底层脚本目录：`~/.agents/skills/lovart-video-gen/scripts/`（真实位置 `/Volumes/外接硬盘/短视频/.agents/skills/lovart-video-gen/scripts/`）
- 共享账号真源：`/Volumes/外接硬盘/短视频/旧房换新/.cursor/skills/lovart-旧房换新/data/accounts.json`（自带 `accounts.lock` 并发锁）
- 平台真余额快照：`/Volumes/外接硬盘/短视频/Lovart/余额快照/`
- 画布 Wan 3.0 脚本：`/Volumes/外接硬盘/短视频/AI工具/grok-bot-lovart/bin/`
- 画布 MAGI-2 · 1080p 脚本：见 `lovart-account-gates`（`references/画布MAGI-2-1080p.md`）
- 公开 CLI 的 HappyWan-Prime 不走本技能，也不要另做一个 `happywan` 命令：用仓库根目录 `generate_video.py --model happywan-prime`（工具 `generate_video_wan_v4_prime`，Lovart Agent CLI，不是百炼 `bl`，也不是画布 Wan 3.0）

## 一、硬性资金与风控底线

1. **免费号只生图，充值号只生视频**：
   - 生视频（Seedance 2.5 / 画布 Wan 3.0 / 画布 MAGI-2）**仅用 `recharge` 池**（`--kind recharge`）；`pin_only` 账号（如 `acc9 / L9`）不进自动抢号，仅在用户点名且 `--account L9` / `acquire --id acc9` 时使用。
   - **严禁**把免费号池用于生视频，也**严禁**抢充值号生图。
2. **严格区分三种视频通路的积分规则**：
   - **CLI Seedance 2.5（`lovart_seedance_run.py` / `lovart_run.py`）**：先查当日余额快照（`08:00` 日切）或 `lovart_subject_lib.cjs balance --all-recharge`。线上实时余额 **`> 0`** 可按用户指令提交；**只有余额为 `0`、平台返回 `HTTP 402 / Insufficient` 或生成中途不足才停问用户**。现场余额 **`> 100`** 须用户已明确说「发送」后再提交；视频工具的 `pending_confirmation` 直接 `confirm`。
   - **画布 Wan 3.0（480p）**：走 `/Volumes/外接硬盘/短视频/AI工具/grok-bot-lovart/bin/lovart-wan-batch.sh`（须满足 `余额 >= 时长秒 * 4 + 2` 且 `现场报价 < 当前余额`，计费加 `--no-dry-run --allow-create-once`）。
   - **画布 MAGI-2 · 1080p**：每秒 **9** 积分，出完严格剩 **2 积分以上**，必传 `"watermark": false`，走 `lovart-account-gates` 的 `lovart-magi2-prep.cjs` → `lovart-magi2-submit-once.cjs` 单次提交。
3. **直出视频防生图闸门（Seedance 2.5 CLI 必带）**：
   - `lovart_seedance_run.py` 默认锁定 `generate_video_seedance_v2_5`、1080p、9:16（横屏可用 `--ratio 16:9`）与有声直出，并限制仅视频 `pending_confirmation` 才自动 `confirm`；若请求的是生图工具，脚本会拒绝并退出（`refused_non_video_pc`）。
4. **单次提交、防双扣、抗断线、同片粘号**：
   - Seedance 2.5 CLI **优先使用 `lovart_seedance_run.py`**：先 `send` 并**立刻将 `thread_id` 落盘到 `--ledger <提交记录.json>`**，随后抗 `SSL: UNEXPECTED_EOF_WHILE_READING` 循环轮询；断线或超时重跑同一 `--ledger` 只恢复原 `thread_id`，物理杜绝二次发包双扣。
   - **严禁静默换充值号**；本笔彻底结束才 `release`；所有状态写操作通过 `accounts.py`，严禁手改 `accounts.json`。

## 二、标准执行步骤

```bash
VG=~/.agents/skills/lovart-video-gen/scripts
CLI=~/.agents/skills/lovart-free-image/scripts
```

### Step 1：查充值号实时余额与主体库状态

```bash
# 实时查询全部充值号真实余额（自动兼容项目 shared/lovart 与全局权威 accounts.json）
node "$VG/lovart_subject_lib.cjs" balance --all-recharge

# 查看目标号主体库现有角色、ARK_SD2 状态与 artifacts/user URL
node "$VG/lovart_subject_lib.cjs" list --account L7
```

### Step 2：真人脸/角色图 + 音色全自动上传主体库过审（Seedance 2.5 含人物必做）

凡含真人脸、角色定妆照或专属参考音，严禁直接拿 OpenAPI CDN 裸传，使用 `lovart_subject_lib.cjs upload` 自动完成：Chrome Cookie 解密刷新 token（按需）→ OSS V4 STS 上传 → `uploadLinkArtifacts` 铸造 `https://a.lovart.ai/artifacts/user/<id>.<ext>` → 新建/复用角色并开启 `applyToSeedance=true` → `media/add` → 轮询 `ARK_SD2` 至全部 `ACTIVE`：

```bash
node "$VG/lovart_subject_lib.cjs" upload --account L7 --name "角色名" /abs/图1.png /abs/图2.png /abs/音频.mp3
```

- **严禁跨号串用** `artifacts/user` 编号（每个充值号各自维护自己的主体库与过审链接）。

### Step 3：执行生成

#### 路线 A：Seedance 2.5 CLI（推荐，抗断线防双扣）

```bash
# 1. 如需上传无真人脸的环境/道具底图，先同 job 占号上传拿 URL
python3 "$CLI/accounts.py" acquire --job "<job_id>" --kind recharge --id acc7 --wait --reuse
python3 "$CLI/lovart_run.py" --job "<job_id>" --no-acquire upload --file "/abs/环境底图.png"

# 2. 用抗断线单次发包器提交并下载（自动写 ledger 防双扣、抗 SSL EOF、仅视频 confirm）
python3 "$VG/lovart_seedance_run.py" \
  --account L7 --job "<job_id>" --project-name "<中文项目名>" \
  --duration 15 \
  --prompt-file "/abs/提示词.md" \
  --attachments <URL1> <URL2> ... \
  --out-dir "/abs/输出目录" \
  --out-name "<母片文件名>.mp4" \
  --ledger "/abs/提交记录.json" \
  --release-on-finish
```

> 可选参数：`--ratio 16:9`、`--resolution 720p`、`--audio-note "..."`、`--no-gate-header`、`--allow-no-attachments`（纯文生）。

#### 路线 B：画布 Wan 3.0（480p） / MAGI-2（1080p）

- **画布 Wan 3.0**：先跑 `/Volumes/外接硬盘/短视频/AI工具/grok-bot-lovart/bin/lovart-cli-pick-recharge.sh canvas <秒>`，再走 `lovart-wan-batch.sh`（默认 dry-run，计费须 `--no-dry-run --allow-create-once`）。
- **画布 MAGI-2 · 1080p**：严格按 `lovart-account-gates` 的 `references/画布MAGI-2-1080p.md` 走 `lovart-magi2-prep.cjs` → `lovart-magi2-submit-once.cjs` → `lovart-wan-poll-download.cjs` → `lovart-wan-ledger-close.cjs`。

### Step 4：落盘验收与项目归档兼容

1. 落盘后用 `ffprobe` + `ffmpeg volumedetect` 核验时长、分辨率、帧率与音轨，抽帧拼图目视确认锁脸与物理动作正确；
2. 若当前工作区有专属规则（如 `萌宠带货/GEMINI.md` 要求母片抽帧交付即停、未让剪绝不剪；或 `强哥旧改IP` 要求落盘 `03-母片与验收` 并回填 `shared/角色板/强哥/lovart-素材编号.json`），按所在工作区规则执行；
3. 扣费成功后同步回写当日 `/Volumes/外接硬盘/短视频/Lovart/余额快照/<信用日>.json` 与同日 `.md`「后续现场更新」。
