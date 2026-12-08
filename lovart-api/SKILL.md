---
name: lovart-api
description: >-
  按 Lovart 官方命令生图、生视频或管项目线程。用户点名 Lovart API，或
  lovart-account-gates 要求发 chat 时用。命令表在 references/官方命令.md。
user-invocable: true
version: 1.0.12
author: Lovart (lovartai)
license: MIT
homepage: https://github.com/lovartai/lovart-skill
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags:
      - image-generation
      - video-generation
      - design
      - poster
    related_skills: []
  openclaw:
    emoji: 🎨
    requires:
      bins: [python3]
      env: [LOVART_ACCESS_KEY, LOVART_SECRET_KEY]
    primaryEnv: LOVART_ACCESS_KEY
prerequisites:
  commands: [python3]
  env: [LOVART_ACCESS_KEY, LOVART_SECRET_KEY]
  python: []
---

# 本仓怎么用 Lovart CLI

官方命令、模型目录和参数在 `references/官方命令.md`（skill 1.0.12，生图默认 Seedream 5.5）。和本页冲突时，以本页和 `lovart-account-gates` 为准。

## 本仓覆盖

1. 不生 Lovart 音频、BGM、TTS。口播走火山 seed-audio-1.0，垫乐走 `背景音乐素材库/manifest.json`。
2. 本 skill 只包 CLI。画布 Wan、画布 Seedream 纯请求和选号在本仓库 `bin/`（`LOVART_BOT_BIN`）。不要再去 `grok-bot-lovart`。
3. 用户已经说「出」并且积分闸通过：`pending_confirmation` 直接 `confirm`。没说「出」不生成。现场余额 >100 还要用户说过「发送」。
4. timeout 只 `watch` 原来的 thread（`lovart-account-gates` §D）。不循环 `result`，不换号。
5. 每号 HOME 在 `data/homes/accN`。不要共用 `~/.lovart/state.json`。封面和翻新每次新建项目，不复用旧 thread。
6. 提示词用本仓模板和前缀。交付只认本地路径。不发 IM、不推微信，不把画布 URL 当交付。
7. 生图默认 Seedream 5.5（`generate_image_seedream_v5_5`）。这一档被拒、工具不存在，或实际工具名不是它时，只改一次 GPT Image 2.6 Flare Auto（`generate_image_gpt_image_2_6_flare`）。封面和锁脸禁止 Nano Banana。视频默认 Seedance 2.5。用户点名 HappyWan-Prime 时用 `generate_video_wan_v4_prime`（根目录 `generate_video.py --model happywan-prime`，不是百炼 `bl`）。无人景补片用 Seedance 2.0 Mini（`generate_video_seedance_v2_0_mini`，认 `seedance-broll-fill`）。被拒时不改去 Midjourney 或 Nano Banana。跑完读 `generation_succeeded`、`warning`、有则读 `failures`，以及实际工具名。`--include-tools` 只是强提示。

## 何时打开命令表

发 `chat`、`upload`、`confirm`、`watch`、`set-mode` 时读 `references/官方命令.md`。不要按官方旧规则去生音频、停下来等确认，或复用 `~/.lovart` 里的项目。
