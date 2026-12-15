---
name: lovart-free-image
description: >-
  【出图路由硬门禁·最高优先级】任何出图需求（角色定妆/场景底图/封面/测试图/翻新/效果图）第一步必须先用 webhook 交给「出图 Bot」（Grok Bot 出图专员，见 §0 与 /Users/fengsuper/Desktop/出图/给其他Agent的出图说明.md），
  仅当 Bot 走不通（§0 第 7 条回退触发条件）时才用本 Skill 的本地免费账号池出图；用户说「走本地 Lovart Skill」不豁免本条。
  本 Skill 同时是本机共享 Lovart 免费账号池入口：自动轮询抢号出图（Seedream 5.5 默认，被拒回退 GPT Image 2.6 Flare Auto）、
  生成封面（cover_oneshot.py）、管理免费/充值号占用锁（accounts.py）及修复 fake-ip/SSL 网络（lovart_netfix.py）。
  当用户需要用 Lovart 免费账号出图、定妆照、场景底图、封面、查号池状态、重置额度或排查 Lovart 网关错误时使用。
  出图 Bot 的密钥与接力工具已做成 Skill 级自包含（chutu/ 下），四端软链共享同一份，任何 Agent 加载本 Skill 即自动获得密钥与完整流程，无需各自配置。
---

# Lovart 免费账号出图与共享号池入口

本 Skill 为跨项目、跨 Agent（Antigravity / Cursor / WorkBuddy / Claude Code）通用的 Lovart 生图与号池 CLI 入口；`scripts/` 与 `data/` 通过软链接直接指向本机唯一权威底盘：

- 权威脚本目录：`/Volumes/外接硬盘/短视频/旧房换新/.cursor/skills/lovart-旧房换新/scripts/`
- 权威账号数据：`/Volumes/外接硬盘/短视频/旧房换新/.cursor/skills/lovart-旧房换新/data/accounts.json`（含 `accounts.lock`、`runtime.json`、`homes/accN/`）
- 平台真余额快照：`/Volumes/外接硬盘/短视频/Lovart/余额快照/`

调用前与调用中所有门禁规则与 **`lovart-account-gates`** 保持完全一致。

## 0. 出图路由硬门禁：先交出图 Bot，本地 Lovart 兜底（2026-12-10 起最高优先，先读本节再读其他任何章节）

**任何出图需求（角色定妆 / 场景底图 / 封面 / 测试图 / 翻新 / 效果图 / 图生图）——第一优先是交给「出图 Bot」，不是直接本地 Lovart 出图。** 完整规范固定读 `/Users/fengsuper/Desktop/出图/给其他Agent的出图说明.md`，以该文件为准；下面是执行摘要。

> **⛔ 执行门禁（加载本 Skill 后第一动作，先于下方任何本地命令）**
> 1. 先跑 `python3 ~/.agents/skills/lovart-free-image/chutu/chutu_status.py doctor --agent <你的Agent名> --fix`，再 `pending --agent <你的Agent名>` 看待取通知；
> 2. 新需求走 `send --action submit --yes` 发单，然后轮询该单 `状态.json`；
> 3. **未完成以上步骤、且未命中第 7 条某一回退触发条件之前，禁止运行本文件「常用标准命令」里的任何 `lovart_run.py` / `cover_oneshot.py` / `accounts.py acquire` 本地出图命令。**
> 4. **不豁免声明**：用户说「走本地 Lovart Skill」「用本地免费号池」「本地出图」「用本地技能出图」**都不等于跳过出图 Bot**，仍先交出图 Bot；只有用户原话明确说「跳过出图 Bot / 别交出图 Bot / 就本地出、不用 Bot」才可直接走本地。不得以「本地号池现成 / 更快 / 模型已钉死」等理由跳过 Bot。2026-12-15 综合治理科事故即是模型把「指定走本地 Lovart Skill」当成豁免、直接占本地 acc10 出图，全程 0 次 webhook。

1. **默认走 Bot**：一次 webhook POST 到出图 Bot webhook，头带 `Authorization: Bearer <密钥>` + `Content-Type: application/json`。**密钥已作为 Skill 级共享配置内置**在 `chutu/config/webhook.json`（权限 600、已 gitignore、四端软链共享同一份）——任何 Agent 加载本 Skill 即自动读到，无需自己配、不要在聊天/其他文件里重复存储。首次若该文件不存在，让用户从出图 Bot 例行任务「接收出图需求」的 Webhook 栏复制密钥填入此文件即可，一次配置四端通用。用完 `python3 chutu/chutu_status.py config` 可脱敏确认密钥就绪。
2. **本端身份与目录**：`agent` 用自己所在 Agent 的名字（WorkBuddy 写 `WorkBuddy`、Cursor 写 `Cursor`，依此类推——本 Skill 四端共用同一份，不要写死）。一单一文件夹 `/Users/fengsuper/Desktop/出图/<agent>/<request_id>/`：`收需求/`（你放说明 + 参考图）、`交成品/`（Bot 放成品）、`状态.json`（进度，轮询只读它）、`查询回执.json`（查询答复）。另有一层级的 `/Users/fengsuper/Desktop/出图/<agent>/待取通知.json`——**会话下次打开时先读它**，再看具体单子；这是会话关掉后唯一的接力入口。**不要再使用旧的公共目录** `出图/收需求/`、`出图/交成品/`。
   - **密钥（Skill 级，四端共用一份）**：唯一权威是 `chutu/config/webhook.json`（本 Skill 目录内，权限 600、gitignore），旧的 `~/.workbuddy/private/chutu-webhook.json` 已改为指向它的软链、仅作兼容。不要再让各 Agent 各自配密钥；不要写进说明、聊天或共享文档。本机搜不到密钥不代表通道坏了，401 就是缺 `Authorization: Bearer <密钥>`。
3. **发单**：一份需求只发一次 webhook，不要把多张参考图拆成多次请求。参考图 ≤1 张且 ≤1 MB 随 `reference_images`；多图或单张 >1 MB 时先建好该单 `收需求/` 放齐，webhook 只带 `local_folder`（不写时默认该单 `收需求/`）。返工沿用同一个 `request_id`、`action: "submit"`。
4. **轮询（我方主动做）**：发单后每 2 分钟读一次该单 `状态.json`，不要更密、不要空转。按 `status` 分支：`已接收` / `出图中` → 看 `progress` 继续等；`已交付` → 去 `交成品/` 验收，停轮询；`审核未通过` / `失败` → 看 `note`，停轮询，走第 7 条回退本地。`heartbeat_at` 距今 ≤ `stale_after_minutes`（默认 30）说明进度新鲜，继续等、不要发查询。`status` 由 Bot 写「已接收 / 出图中 / 已交付 / 审核未通过 / 失败」，由你写「需返工 / 已验收」。返回 200 只表示叫醒发出去，不算收到。
5. **卡住与查询保底**：满足任一条件发一次 `action: "query"` + 新 `query_id` 的 webhook——等不及；`heartbeat_at` 超 30 分钟未更新且状态未终结；发单 15 分钟后 `状态.json` 还不存在。Bot 不重新出图，只写 `查询回执.json`（若该单文件夹已不在，写到 `/Users/fengsuper/Desktop/出图/<agent>/查询回执_<request_id>.json`）。发查询后等 15 分钟读回执：`query_id` 对得上且 `written_at` 晚于发出时间 → 以回执为准（继续等 / 验收 / 失败回退）；不存在或对不上 → 换新 `query_id`（如 q2）补发一次，再等 15 分钟仍读不到 → 判这一单失败，走第 7 条回退本地。同一单最多一查一补，不连发。
6. **会话关掉之后：先读待取通知**：出图 Bot 在某一单变 `已交付` / `失败` / `审核未通过` 时，会在 `/Users/fengsuper/Desktop/出图/<agent>/待取通知.json` 的 `items` 里加一条（含 `folder`、`deliverables`、`keep_until`）。**新会话开头先读这个文件**，有条目就先处理（取图 / 看 note），不用当时在线轮询。取走验收通过后，从 `items` 删掉这一条，再删单文件夹；不要删 `待取通知.json` 本身。
   - **两份文件非原子（Bot 已确认）**：`状态.json` 与 `待取通知.json` 是桌面两份独立文件，无跨文件事务，中途断可能只写一份。**兜底规则：会话打开时两份都看，若 `状态.json` 已是 `已交付`/`失败`/`审核未通过`，以它为准，不因待取通知里没这条就当成没交付**；单文件夹已被清理时才看待取通知，之后 query 找不到文件夹时回执 note 会带待取通知里留着的状态。
   - **其他 Agent 需各自实现**：Bot 已给 Cursor / Codex / Antigravity 都建了 `待取通知.json`，但没法替它们的会话执行"启动先读"。本 Skill 四端共用，读到本条即应把"会话启动先读待取通知"写进自己的启动顺序；若别家不读，跨 Agent 接力仍会断。
7. **回退本地本 Skill 的触发**：无密钥且用户无法提供 / webhook 不可达或鉴权失败且确认 Bot 侧不可用 / `审核未通过` / `失败` / 查询回执两次读不到判失败 / 任务明确不适用 Bot / **用户原话明确要求跳过出图 Bot**（如「跳过出图 Bot」「别交出图 Bot」「就本地出，不用 Bot」；仅说「走本地 Lovart Skill」「用本地免费号池」不算）。命中任一才按下方本地门禁与命令走 Lovart 免费号出图；切勿一上来就本地出图。若为回退，在任务日志/说明里写明命中的是哪一条触发条件。
8. **流程反馈**：有流程层面的问题或建议，发 `action: "feedback"` + `instruction`，Bot 不出图，只把答复写到 `/Users/fengsuper/Desktop/出图/<agent>/流程反馈回执_<request_id>.json`。不要拿反馈回执当成品。
9. **验收与清理**：`已交付` 后先把要留的成品复制到自己项目目录，再验收。验收通过删掉整个 `/Users/fengsuper/Desktop/出图/<agent>/<request_id>/` 并从 `待取通知.json` 去掉该条（别删 `<agent>/` 层、说明文件、待取通知本身和别的软件的文件夹）；删不了才发 `action: "accepted"` 请 Bot 代删。验收不通过把 `status` 改成 `需返工`、写好返工说明、同 `request_id` 重发 webhook。清理规则：`已交付` / `需返工` 且未验收的保留 **14 天**（看 `delivered_at`，无则 `updated_at`），其他状态建单超 3 天才删；已验收的每日清理会删。别拖到过期。
10. **适用边界**：本路由只针对"出图"；生视频仍走 `lovart-video-gen`，不受此规则影响。

### 接力工具（Skill 级自包含，已实测）

`chutu/chutu_status.py` 把整条流程固化成命令，**密钥与配置随 Skill 走**——脚本从自身目录 `chutu/config/webhook.json` 自读密钥，四端软链共享同一份，任何 Agent 加载本 Skill 即可用，无需任何私有配置。`--agent` 用自己所在 Agent 的名字，四端任意名字均可。

```bash
P=~/.agents/skills/lovart-free-image/chutu/chutu_status.py
A=<你的Agent名>   # WorkBuddy / Cursor / Codex / Antigravity / 其他，写自己的

# 【加载 Skill 后第一件事】自检：密钥/目录/待取通知是否就绪；缺目录自动补建
python3 "$P" doctor --agent "$A" --fix

# 脱敏确认密钥就绪（只显示前8后4位，不泄露完整密钥）
python3 "$P" config

# 会话启动：列待取通知里的条目
python3 "$P" pending --agent "$A"

# 发单（默认 dry-run 只打印载荷；确认无误加 --yes 真发）
python3 "$P" send --agent "$A" --request-id <request_id> --action submit --instruction-file <说明文件>
python3 "$P" send --agent "$A" --request-id <request_id> --action submit --instruction "..." --ref <单张小图>
python3 "$P" send --agent "$A" --request-id <request_id> --action query --query-id q1
python3 "$P" send --agent "$A" --request-id <request_id> --action feedback --instruction "..."
python3 "$P" send --agent "$A" --request-id <request_id> --action accepted --yes

# 读某一单当前状态（综合 状态.json / 查询回执 / 待取通知，含跨文件漏写兜底）
python3 "$P" status --agent "$A" --request-id <request_id>

# 持续轮询直到终态（已交付/失败/审核未通过）或超时，只读不发 webhook
python3 "$P" watch --agent "$A" --request-id <request_id> --interval 120 --max-wait 60
```

- **密钥零配置**：`send` 自己读 Skill 自带密钥，Agent 不用知道密钥值、不用配环境变量、不用碰私有目录。`config` 只回显脱敏串。
- **外部动作留确认关口**：`send` 默认 dry-run（只打印将发的载荷），`--yes` 才真发；真发后按第 4/5 条读本地文件确认，HTTP 200 只代表叫醒成功。
- 退出码：`status`/`watch` `0`=正常或已交付待验收、`2`=失败/审核未通过、`3`=未找到、`4`=watch 超时；`doctor` `0`=就绪、`3`=有缺失；`send` `0`=成功或 dry-run、`2`=参数/鉴权错、`3`=配置缺失。
- `watch` 只读，发现心跳超 30 分钟会提示按第 5 条发 `action: query`；**是否发 query / 是否回退本地出图仍由 Agent 按上面规则决策**，脚本不代替判断。
- `--root` 可改出图根目录（默认 `/Users/fengsuper/Desktop/出图`）。

### 端到端闭环（已用真实 webhook 验证）

2026-12-10 实测：POST `action: feedback` → HTTP 200 → 约 2 分钟后 `流程反馈回执_<request_id>.json` 落盘，回执 `received_via` 明确为"webhook 叫醒例行任务"。**200 只代表叫醒成功，回执文件落盘才算对方收到书面答复**。出图单的闭环同理：submit → `状态.json` 各节点刷新 `heartbeat_at` → 已交付落 `交成品/` + 写待取通知 → 我方用上面的 `status`/`watch` 读到终态 → 取图验收 → 清理。**整条链不依赖会话一直在线**：在线用 `watch`，离线靠下次会话开头 `pending` 接力。**且整条链对任何 Agent 自包含**：密钥在 Skill 内、工具在 Skill 内、规范摘要在 Skill 内，`doctor` 一键自检就绪、`send` 一键发单，新 Agent 加载即可跑完整流程。

**能力边界（诚实说明）**：Skill 是"说明书 + 工具"，不是常驻进程。它能保证"任何 Agent 加载后立刻读得到要求、密钥、工具，并能一键自检/发单/接力"；但"会话启动时主动去读待取通知、主动发起轮询"这一步仍取决于各家 Agent 是否把本段写进自己的启动顺序。本 Skill 已在 §0 与本节写明该动作——别家读到这里照做即可接力；Skill 无法替另一个进程执行动作，也无法叫醒已关闭的会话。

## 核心硬门禁

1. **免费号 = 只生图；充值号 = 禁生图**：所有普通生图、定妆照、场景底图、封面仅使用 `free` 池（`lovart_run.py` / `accounts.py acquire` 默认已跳过 `recharge`）。**严禁**传入 `--kind recharge` 去抢充值号出图；免费池全部耗尽时停下报给用户。
   - **哪些号是免费 / 充值 / 特殊充值，只认 `accounts.json` 的 `account_kind` + `pin_only` 字段**，不要用任何文档里写的账号清单（清单必然过期，历史上 L24 被误当充值号、L9 被漏掉都是这个原因）。
   - 查真值：`accounts.py credits`；从当日余额快照同步分类：`accounts.py sync-snapshot`（默认 dry-run，`--apply` 才写）；人工改：`accounts.py set-class --id accN --kind free|recharge [--pin-only|--no-pin-only]`。
   - 写 `accounts.json` 一律走 `accounts.py` 子命令（自带 `accounts.lock`），**严禁任何脚本直接 `json.dump` 覆盖**。可用：`set-note` / `set-profile` / `set-field` / `set-meta`。
   - 当前口径速查页：`~/.workbuddy/shared/lovart-accounts/当前号池真值.md`。
2. **模型钉死与单次回退**：
   - 生图默认 **Seedream 5.5**（`generate_image_seedream_v5_5`）。
   - Agent CLI 这一档已平台 TOOL_FAILED 时，改走本仓库 `bin/lovart-seedream-pure-image.sh`（默认 dry-run；真 create 须同时 `--no-dry-run --allow-create-once`）。不要去 `grok-bot-lovart`。
   - 仅当 Seedream 5.5 不可用、被拒或实际未命中时，降级切换一次 **GPT Image 2.6 Flare Auto**（`generate_image_gpt_image_2_6_flare`）；提示词中的模型名须同步修改。
   - **不得在 Seedream 5.5 被拒 / TOOL_FAILED / 未命中后直接接受平台默认模型出图并交付**（2026-12-15 事故：TOOL_FAILED 后没回退 GPT Flare，默认模型出图即交付）；要么按上一条走纯脚本重试 Seedream，要么按本条回退 GPT Image 2.6 Flare Auto 一次，并记录实际模型。
   - **锁脸、人物定妆照与封面严禁使用 Nano Banana 系**。
3. **chat 前先开无限队列 + 网关修复**：
   - 生图前先执行 `set-mode --unlimited`（或用已内置该步的 `cover_oneshot.py`），避免误烧额度。
   - 遇 `UNEXPECTED_EOF` / DNS 落在 `198.18.*`（Clash fake-ip）属网络问题，调用 `lovart_netfix.py`，**不要** `mark_exhausted`，更不要用切号试网。
4. **报错与池空判定**：
   - 单号报 `Insufficient credits` 不代表整个免费池没额度；由 `lovart_run.py` 自动 `mark_exhausted` 并切下一免费号。
   - 只有 JSON 返回 `pool_dead: true` 或 `acquire` 退出码 `2` 才向用户报免费池空；若用户提示「还有额度」，用 `accounts.py reset` 清状态后重试，禁手搓探活。
5. **同 job 粘号与独立 HOME**：多步任务（upload → project → chat）固定同一个 `--job <job_id>`，全部完成后再 `release`；每号使用隔离 `data/homes/accN/`，禁止共用 `~/.lovart/state.json`。

## 常用标准命令

> **⛔ 本地执行前置条件（硬门禁，回头再看 §0）**：运行本节任何 `lovart_run.py` / `cover_oneshot.py` / `accounts.py acquire` 之前，必须已完成 `chutu_status.py doctor` 与 `send --action submit --yes`（或已处理待取通知），并命中 §0 第 7 条某一回退触发条件。未经过 §0 直接跑本地命令 = 违规出图。用户说「走本地 Lovart Skill」不构成豁免。
>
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
