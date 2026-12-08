---
name: lovart-account-gates
description: Lovart：免费号生图、充值号生视频；积分以 2026-11-01 为准。切号走脚本。母片落盘即交付。生视频只发一次chat，断线/超时watch重连。画布 Wan、Seedream 纯请求和选号在本仓库 bin/；画布 MAGI-2 · 1080p（9积分/秒）见 references/画布MAGI-2-1080p.md。
agent_created: true
---

# Lovart · 账号用途

## 适用场景

- 任何 Lovart 调用（生图、封面、Seedance 生视频、切号、抢号）。
- Seedance 母片下载落盘后：交出路径即停。

号池与全本机各 Agent（Antigravity / Cursor / WorkBuddy / Claude Code）及各项目共用同一份权威 `data/`（`/Volumes/外接硬盘/短视频/旧房换新/.cursor/skills/lovart-旧房换新/data/accounts.json`、当日额度、占用、各号 HOME）。抢号、标耗尽、改账号都写进这一份。

> **跨工作区全局路径速查**：
> - 免费生图 / 轮询 CLI：`~/.agents/skills/lovart-free-image/scripts/`（软链自 `/Volumes/外接硬盘/短视频/旧房换新/.cursor/skills/lovart-旧房换新/scripts/`：`lovart_run.py`、`accounts.py`、`cover_oneshot.py`、`lovart_netfix.py`）
> - 官方 CLI：`~/.agents/skills/lovart-api/scripts/agent_skill.py`
> - 主体库过审与 Seedance 抗断线发包：`~/.agents/skills/lovart-video-gen/scripts/`（`lovart_subject_lib.cjs`、`lovart_seedance_run.py`）
> - 画布 Wan 3.0、画布 Seedream 5.5 纯请求、选号、防 cookie：本仓库 `bin/`（`LOVART_BOT_BIN` 指向这里）。不要再去 `grok-bot-lovart` 拉脚本。
> - 每日积分检查：本仓库 `lovart-auto/`
> - 画布 MAGI-2 · 1080p：本 skill `scripts/`（`lovart-magi2-*.cjs`），计费 create 调本仓库 `bin/lovart-wan-create-once.cjs`

在用、弃用、免费、充值和现场积分只从 `/Volumes/外接硬盘/短视频/Lovart/余额快照/` 最新一日 JSON 同步进 `accounts.json`。不从 9 月导出或 agent-pack 回写。细则在该目录 `数据字段与生成约定.md`。

画布 Wan 批量、防双扣、选号积分门闩、画布 Seedream 纯请求和日检的可执行脚本都在本仓库（`bin/`、`lovart-auto/`，不含密钥）。本机 CLI 仍走 `lovart_run.py`。规则以本仓库 2026-11-01 积分闸为准。`grok-bot-lovart` 不再接收新的脚本更新。

## 核心约束

### A. 账号用途硬门禁

1. **免费号 = 生图**：旧房翻新/封面/任意 `chat` 出图，只用 `free`（默认 `acquire` 已跳过 recharge）。生图先 **Seedream 5.5**；这一档调不到时只改一次 **GPT Image 2.6 Flare Auto** → `lovart-api`。
2. **充值号 = 生视频**（直接 `acquire --kind recharge`，不必每次再口头「用充值号」）。`accounts.json` 若某号标 `pin_only` 则不进抢号、仅 `acquire --id` 点名（2026-12-02 起 pin_only 是 acc9 / L9，现场 2000，用完或用户说改回时恢复弃用；充值抢号是 acc7 / L7、acc11 / L11，2026-12-03 起 acc24 / L24 已降级为免费号，acc1 / L1 已是免费号）：
   - 大类 II 纯 AI 生成提示词 / Path A（强哥出镜母片等）→ CLI **Seedance 2.5**
   - 画布 **Wan 3.0** → 本仓库 `bin/`，不走 CLI
   - 画布 **MAGI-2 · 1080p**（`sandai/magi-2`，带参考图 + 参考音的分段剧情 / 科普）→ 本 skill `scripts/lovart-magi2-*.cjs`，细则 [references/画布MAGI-2-1080p.md](references/画布MAGI-2-1080p.md)
   - 无人景 Mini → 仅 `seedance-broll-fill` 点名时走充值 CLI，积分闸与 §A.11 相同
   - 结尾 CTA、用户口头点名的生视频 → 充值号；有人脸走 Seedance 2.5
3. **仍禁止充值号**：生图、封面、试跑、测消耗；免费池耗尽时禁止改抢充值号出图。
4. **切号走脚本，禁止手搓**：
   - 单命令/封面多步：`lovart_run.py`（**免费池**配额错 → `mark_exhausted` → 换号重试）
   - **充值号 Seedance 同片粘号**：见下 §A.11（禁 `--no-acquire` 漂 `get_active`）
   - 封面：`cover_oneshot.py`（chat 前 `set-mode --unlimited`；单号 Insufficient 换新 `--job` 整条重跑，默认最多 8 次）
   - 批量翻新：`parallel_renovate.py`（只抢 free）
   - 禁止：见 `Insufficient credits` 后手动 `acquire --kind recharge` 续跑生图
   - 禁止：第一次 Insufficient 就向用户报「今天免费号没额度」
5. **SSL / fake-ip ≠ 积分不足**：`UNEXPECTED_EOF` / DNS=`198.18.*` → `lovart_netfix`，不要 mark_exhausted，更不要换号试网。
6. **用户说「有积分了」**（针对生图）：先清免费号本地 `exhausted`/`set-credits`，再只从免费池续跑。
7. 默认 `acquire` 仍跳过 recharge——**进入生视频工位时必须显式 `--kind recharge`**；进入生图工位禁止传该旗标。提交前不以本地账本拦刀。
8. 大类 I 默认不烧 Seedance；「AI 补 B-roll」仍须用户点名才开那条工位，开了再用充值号。
9. **本地账本 ≠ 平台余额**：`accounts.py credits` 的 `credits_remaining` / `usable_count` 只是日预算记账（常显示 100）。封面模型标 unlimited，**Agent 推理步仍要真余额**。acc1 报 Insufficient 不代表 acc4 也空。
10. **只有 JSON `pool_dead: true` 或 acquire 退出码 2** 才报免费池空；在此之前继续 `cover_oneshot`（脚本会换 job）。用户说「有些号还有额度」→ `accounts.py reset` 后再跑 oneshot，勿手搓探活脚本。
11. **同片粘号 / 积分才停号**（充值号 · 2026-11-01，对齐 Grok bot）：
    | 场景 | 要 | 不要 |
    | --- | --- | --- |
    | **同一片夹 / 同一 `LOVART_JOB_ID`**（timeout、断线、敏感、无片） | 钉死本号：timeout/断线只 `watch` 原 thread；**本笔结束才 `release`**；`max_rotations=1` | 自动切号；`chat --release` 提前放号；timeout 丢弃原 thread；`--no-acquire` 漂 `get_active` |
    | **换新片 / 开新项目** | 跑 `lovart-cli-pick-recharge.sh` 按积分选号（新 job + 换该号 kit） | 因「今天已出一条 / 连续两条」换号；本地日账看起来不够就先问 |
    | 同片已启动过 1 次后 Insufficient | `release`；**不换号**；用已落盘的（全无声才 TTS） | 静默切号把另一号也搭进去 |
    | 首次 `chat` 都没启动就 Insufficient / 余额 0 / 画布门闩不过 | **停问**，把选号脚本的下一号报出来；用户确认后才换号 + **新 job** | 脚本静默切号；按条数换号；提交前因「看起来不够」先问 |
    | **两片同一充值号** | 片 A **本笔结束才 `release`**；片 B `acquire --wait` 排队 | 两 Task 并行 `chat --release` 或同时钉同一 acc |

    **积分闸（2026-11-01）：** 成功落盘 **不** `mark-exhausted`，也不按「连续两条」停号或换号。`recharge-video-done --apply` 不再因规格标耗尽。新片选号只跑本仓库 `bin/lovart-cli-pick-recharge.sh`。平台 Insufficient、余额 0、生成中途不足、画布门闩不过：停问，不静默换号。

    | 路径 | 选号与提交 |
    | --- | --- |
    | **CLI Seedance 2.5** | `bin/lovart-cli-pick-recharge.sh cli`。余额 **>0** 直接交。跳过本日 Insufficient。优先余额 <100、越小越先。禁止因本地日账或「看起来不够」先问 |
    | **画布 Wan 3.0 · 480p** | `bin/lovart-cli-pick-recharge.sh canvas <秒>`。余额 **≥ 时长秒×4+2**，且现场报价 **< 当前余额**。同一号过了门闩就可以再出。入口 `bin/lovart-wan-batch.sh`（默认 dry-run；计费要同时 `--no-dry-run --allow-create-once`）。`lovart-wan-mac-noaudio-batch.cjs` 没有公开副本，留在本机 |
    | **画布 MAGI-2 · 1080p** | 每秒 **9** 积分，4–30 整数秒。余额 **≥ 时长秒×9+3**，且 **余额 − 现场报价 > 2**（每号出完严格剩 2 积分以上）。必传 `"watermark": false`。先 `lovart-account-gates/scripts/lovart-magi2-prep.cjs`（查价、过门闩、上传、生成请求体，不计费），再 `lovart-magi2-submit-once.cjs`（同进程签名 + 本仓库 `bin/lovart-wan-create-once.cjs`，禁重试）；收片和闭账复用 `bin/lovart-wan-poll-download.cjs` / `bin/lovart-wan-ledger-close.cjs`。分段片第 1 段前先锁全套参考图和参考音 |
    | **画布 Seedream 5.5 出图** | 免费号。入口 `bin/lovart-seedream-pure-image.sh`（默认 dry-run；真 create 须 `--no-dry-run --allow-create-once`）。计费仍只走 `bin/lovart-wan-create-once.cjs` |
    | **现场余额 >100** | 出视频前用户须已说「发送」（manifest `user_said_send` 或 `--user-said-send`）。没有则不 create |
    | **正式锁脸** | 画布 @芯片，三视图全套（正面+斜面+侧面）。裸 `reference_image` 不当正式母片 |

    画布优先级：纯请求（真芯片）→ CDP → computerUse。create 只走本仓库 `bin/lovart-wan-create-once.cjs`，解析认 `generator_task_id`，禁止二发。余额快照、画布账本、角色素材是本机目录，不入库。`/workspace`、`/home/box` 只在那台机器上这些目录还在时才用。Chrome 扫号仍留在原机器。

    **为何粘号：** 同片不换号，避免失败时把下一号也搭进去。换片不看出过几条，只跑选号脚本看积分。细则 §D 与 `recharge-seedance.md`。

### B. 母片落盘即交付

口播母片下载并拷进片夹后，把 mp4 路径告诉用户，本步结束。不跑烧录字检查，不派复查，不在落盘时查音轨。

### C. 音轨

下载截断（体积过小 / CLI `local_path: null`）切网再下。用户点名片里没声，再补 TTS（§E）。

### D. 一次生成 + 断线重连（硬）

生视频：`acquire` 后发 **一次** `chat --no-acquire --download`（不带 `--release`）。

**断线 / 超时：** CLI timeout、会话断开、thread 仍 `running` → 对原 `thread_id` `watch` 收回（同一笔，不二次扣）。下载失败（体积过小 / `local_path: null`）→ 切网再下。

**已验证（路口追车改稿7）：** timeout 且 thread `running` → 同 `thread_id` `watch` 得片 = 同一笔。

**粘号：** 同片钉死本号；watch 期间不带 `--release`。本笔（含 watch）结束后 `release`。已启动后 Insufficient → 不换号，用已落盘的。首次 `chat` 都没启动就 Insufficient → 停问换号。

**落盘后：** 拷进片夹，本笔结束 `release`，把路径交给用户。

```text
acquire --job $JOB --kind recharge --wait --reuse
chat … --job $JOB --no-acquire --download
timeout 且 thread running → watch 原 thread
落盘 → release → 把 mp4 路径交给用户
```

**Allow：** 仅该账号该片第一次 `chat` 可申请一次 `all`；`watch` / Mini / ffprobe / ASR / 封面 / render / mux **不另申请**（失败也禁 `all` 重试）。见跑法「弹 Allow 根因」。

### E. 无声母片 + 火山 TTS 拼轨后人复检（硬 · 2026-09-09）

本笔生成结束、口播母片仍无 audio stream、已用火山 `vo.wav` 灌进画面之后：

1. 落盘 `母片/<片名>-tts.mp4`（画面 `-c:v copy` + TTS 音轨；无声原片仍留）。
2. **立刻停人**：对话写清无声原片路径、`vo.wav`、`*-tts.mp4`；**禁止**同回合硬切 / HF / render / 封面续作 / S6。
3. 用户说「过 / 继续 / 做成片」才下游。未点头 **Goal 不 complete**。

本闸 **只**覆盖「Seedance 口播无声 → 火山补轨」；Path B 正常 TTS、有原声 Mode A、无人景 B-roll **不停**。

timeout 只 `watch` 原 thread；watch 中不带 `--release`；不自动切下一充值号。下一片靠 `acquire --wait` 排队。

## 工作流程

1. 开工位前先定：这是生图工位（免费号）还是生视频工位（`--kind recharge`）。画布 Wan / Seedream 走本仓库 `bin/`，画布 MAGI-2 走本 skill `scripts/`（见 `references/画布MAGI-2-1080p.md`），CLI 走 `lovart_run.py`。日检走 `lovart-auto/`。
2. **换新片**：信用日是东八区 08:00 日切（00:00–07:59 仍属前一日）。先读当日 `Lovart/余额快照/<信用日>.json`（08:00 后还没有当日文件就停，退出 3，不沿用昨日）。选号看各号 `today_remaining`；同日 md 的晨检行只作对照，有「后续现场更新」时以回写后的 `today_remaining` 为准。再定 CLI 还是画布，跑本仓库 `bin/lovart-cli-pick-recharge.sh cli` 或 `canvas <秒>`。脚本没号（退出 3）或平台 Insufficient 就停问，不按条数换号。现场余额 >100 须用户已说「发送」。**同片**：钉死本号，**本笔（含 watch）结束才 `release`**，禁漂号（§A.11）。
3. 调脚本抢号；报错先分辨：积分不足 → 免费池可切号 / 充值号停问不静默换号；SSL/fake-ip → `lovart_netfix`。
4. 发一次 `chat`（不带 `--release`）。timeout/断线 → `watch` 原 thread。
5. 落盘 → `release --job` → 把 mp4 路径交给用户。扣费成功后回写当日快照：该号 `today_remaining` 改成现场余额，原值留在 `morning_today_remaining`（只留第一次晨检值）；当日 `余额快照-YYYY-MM-DD.md` 追加「后续现场更新」（时间、号、扣前、扣后），晨检表那一行不改。

## 验证清单

- [ ] 生图/封面用的免费号；Seedance 工位显式 `--kind recharge`
- [ ] 免费池耗尽时未抢充值号出图
- [ ] 切号全部走 `lovart_run.py` / `cover_oneshot.py` / `parallel_renovate.py`，未手搓
- [ ] 未凭 `credits` 账本或单号 Insufficient 宣布「今天没免费额度」
- [ ] SSL/198.18.* 走了 `lovart_netfix`，未误 mark_exhausted
- [ ] 母片已落盘并交出路径；未再跑烧录字或音轨检查
- [ ] 生视频发一次 `chat`；timeout/断线只 `watch`；本笔结束才 release
- [ ] 出视频前读了当日余额快照；扣费落盘后已把该号 `today_remaining` 改成现场余额，并在当日 md 追加后续现场更新
- [ ] 新片选号走了本仓库 `bin/lovart-cli-pick-recharge.sh`（CLI 与画布参数不同）；未按连续条数换号；余额 >100 已有用户「发送」
- [ ] 下载失败已切网再下
- [ ] `chat` 未带 `--release`
