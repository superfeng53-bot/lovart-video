#!/usr/bin/env node
/**
 * Lovart 主体库（Asset/Subject Library）全自动管理 CLI（零外部依赖，纯 Node 内置模块）
 *
 * 解决痛点：
 *   Seedance 2.5 提交真人脸/角色参考图时，OpenAPI CDN 直传会被人脸审核拦截；
 *   必须先把素材上传至目标充值账号的 Lovart 主体库（CHARACTER + applyToSeedance=true），
 *   通过 ARK_SD2 审核变为 ACTIVE，拿到官方 https://a.lovart.ai/artifacts/user/<id>.<ext> URL。
 *   本脚本把完整网页提交流程脚本化，彻底替代人工点浏览器上传。
 *
 * 子命令：
 *   balance  --account L11 [--all-recharge] [--json]
 *   list     --account L11 [--type CHARACTER|PRODUCT|CUSTOM|BRAND|ALL] [--json]
 *   upload   --account L11 (--name <角色名> | --asset-id <id>) <file1> [file2 ...]
 *              [--description <描述>] [--no-seedance] [--force-duplicate]
 *              [--timeout 180] [--out <jsonPath>] [--json]
 *   check    --account L11 (--asset-id <id> | --name <角色名>) [--wait] [--timeout 180] [--json]
 *   delete-media --account L11 --media-id <mediaAssetId>
 *   delete-asset --account L11 --asset-id <assetId>
 *
 * 公共鉴权参数：
 *   --account <L11|acc11|11>   自动按 shared/lovart/accounts.json 查找账号与 token
 *   --token-file <path>        手动指定 usertoken JWT 文件
 *   --refresh-token            强制从对应 Mac Chrome Profile Cookies 解密刷新 token
 *   env LOVART_TOKEN           直接通过环境变量传 usertoken JWT
 */
'use strict';

const fs = require('fs');
const path = require('path');
const os = require('os');
const crypto = require('crypto');
const dns = require('dns');
const { execFileSync } = require('child_process');

if (typeof dns.setDefaultResultOrder === 'function') {
  dns.setDefaultResultOrder('ipv4first');
}

const AUTHORITATIVE_ACCOUNTS_JSON =
  '/Volumes/外接硬盘/短视频/旧房换新/.cursor/skills/lovart-旧房换新/data/accounts.json';
const WORKSPACE_ROOT = path.resolve(__dirname, '..');
const ACCOUNTS_JSON = (() => {
  const candidates = [
    process.env.LOVART_ACCOUNTS_JSON,
    path.join(process.cwd(), 'shared/lovart/accounts.json'),
    path.join(WORKSPACE_ROOT, 'shared/lovart/accounts.json'),
    AUTHORITATIVE_ACCOUNTS_JSON,
  ].filter(Boolean);
  for (const p of candidates) {
    if (fs.existsSync(p)) return p;
  }
  return AUTHORITATIVE_ACCOUNTS_JSON;
})();
const DEFAULT_TOKEN_DIR =
  process.env.LOVART_TOKEN_DIR || '/Volumes/外接硬盘/短视频/.tmp/lovart-20261118';
const DEC_TOKEN_SCRIPT = '/Volumes/外接硬盘/短视频/scripts/dec-lovart-token.cjs';

const WWW_BASE = 'https://www.lovart.ai';
const UA =
  'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36';

const OSS_CONFIG = {
  ossRegion: 'oss-us-east-1',
  v4Region: 'us-east-1',
  ossBucket: 'models-online-persist-us',
  accelerateEndpoint: 'oss-accelerate.aliyuncs.com',
  cdnHost: 'https://assets-persist.lovart.ai',
};

const MIME_BY_EXT = {
  png: 'image/png',
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  webp: 'image/webp',
  bmp: 'image/bmp',
  gif: 'image/gif',
  mp3: 'audio/mpeg',
  wav: 'audio/wav',
  m4a: 'audio/x-m4a',
  ogg: 'audio/ogg',
  flac: 'audio/flac',
  mp4: 'video/mp4',
  mov: 'video/quicktime',
  webm: 'video/webm',
};

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

function logInfo(msg) {
  process.stderr.write(`[lovart-subject-lib] ${msg}\n`);
}

function parseCli(argv) {
  const cmd = argv[0] && !argv[0].startsWith('-') ? argv[0] : 'help';
  const start = cmd === 'help' && argv[0] && argv[0].startsWith('-') ? 0 : 1;
  const opts = {};
  const positional = [];
  const boolFlags = new Set([
    'json',
    'all-recharge',
    'refresh-token',
    'no-seedance',
    'force-duplicate',
    'wait',
    'help',
    'h',
  ]);
  for (let i = start; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--') {
      positional.push(...argv.slice(i + 1));
      break;
    }
    if (a.startsWith('--')) {
      const eq = a.indexOf('=');
      if (eq !== -1) {
        opts[a.slice(2, eq)] = a.slice(eq + 1);
      } else {
        const k = a.slice(2);
        if (boolFlags.has(k)) {
          opts[k] = true;
        } else if (i + 1 < argv.length && !argv[i + 1].startsWith('--')) {
          opts[k] = argv[++i];
        } else {
          opts[k] = true;
        }
      }
    } else if (a === '-h') {
      opts.help = true;
    } else {
      positional.push(a);
    }
  }
  return { cmd, opts, positional };
}

function printHelp() {
  console.log(`lovart_subject_lib.cjs — Lovart 主体库全自动上传、审核与查询工具

用法:
  node tools/lovart_subject_lib.cjs <子命令> [参数...]

子命令:
  balance   --account L11 [--all-recharge] [--json]
            查询账号实时积分余额（含月套餐 + 每日签到余额）

  list      --account L11 [--type CHARACTER|PRODUCT|CUSTOM|BRAND|ALL] [--json]
            列出账号主体库资产、ARK_SD2 过审状态与 artifacts/user URL

  upload    --account L11 (--name "强哥" | --asset-id <id>) <file1> [file2 ...]
            [--description "..."] [--no-seedance] [--force-duplicate]
            [--timeout 180] [--out result.json] [--json]
            自动执行: OSS 上传 -> uploadLinkArtifacts 铸造 user URL ->
            创建/复用角色主体并开启 applyToSeedance -> media/add 入库 ->
            轮询 ARK_SD2 人脸过审直至全部 ACTIVE

  check     --account L11 (--asset-id <id> | --name "强哥") [--wait] [--timeout 180] [--json]
            查询或持续等待指定角色主体的 ARK_SD2 审核状态

  delete-media --account L11 --media-id <mediaAssetId>
  delete-asset --account L11 --asset-id <assetId>

鉴权参数:
  --account <L11|acc11|11>   自动定位账号配置与 token（过期或缺失时自动从本机 Chrome 解密）
  --token-file <path>        指定 usertoken JWT 文件路径
  --refresh-token            强制从 Chrome Cookies 重新解密 usertoken
`);
}

function normalizeAccountNum(raw) {
  if (!raw) return null;
  const m = String(raw).trim().match(/^(?:acc|l|lovart-?)?(\d+)$/i);
  return m ? Number(m[1]) : null;
}

function loadAccountsDb() {
  if (!fs.existsSync(ACCOUNTS_JSON)) return [];
  const raw = JSON.parse(fs.readFileSync(ACCOUNTS_JSON, 'utf8'));
  return Array.isArray(raw.accounts) ? raw.accounts : [];
}

function findAccountEntry(accountSpec) {
  const num = normalizeAccountNum(accountSpec);
  const accounts = loadAccountsDb();
  if (num != null) {
    const id = `acc${num}`;
    const found = accounts.find((a) => a.id === id);
    if (found) return { num, id, label: `L${num}`, entry: found };
    return { num, id, label: `L${num}`, entry: null };
  }
  const byEmail = accounts.find((a) => a.email === accountSpec || a.lovart_profile === accountSpec);
  if (byEmail) {
    const n = normalizeAccountNum(byEmail.id);
    return { num: n, id: byEmail.id, label: n != null ? `L${n}` : byEmail.id, entry: byEmail };
  }
  return null;
}

function decodeJwtPayload(tok) {
  const parts = String(tok || '').trim().split('.');
  if (parts.length !== 3) throw new Error('Invalid JWT format for Lovart usertoken');
  return JSON.parse(Buffer.from(parts[1], 'base64url').toString('utf8'));
}

function resolveAuth(opts) {
  const accInfo = opts.account ? findAccountEntry(opts.account) : null;
  if (opts.account && !accInfo) {
    throw new Error(`未在账号池识别到账号: ${opts.account}`);
  }

  let token = '';
  let tokenFile = opts['token-file'] || '';

  if (process.env.LOVART_TOKEN && !opts['refresh-token'] && !tokenFile) {
    token = process.env.LOVART_TOKEN.trim();
  }

  if (!tokenFile && accInfo && accInfo.num != null) {
    tokenFile = path.join(DEFAULT_TOKEN_DIR, `token-l${accInfo.num}.txt`);
  }

  const needsRefresh = () => {
    if (opts['refresh-token']) return true;
    if (!token && tokenFile && fs.existsSync(tokenFile)) {
      token = fs.readFileSync(tokenFile, 'utf8').trim();
    }
    if (!token) return true;
    try {
      const p = decodeJwtPayload(token);
      if (p.exp && p.exp * 1000 < Date.now() + 5 * 60 * 1000) {
        logInfo(`现有 token 即将过期或已过期，尝试从 Chrome Cookies 自动刷新...`);
        return true;
      }
      return false;
    } catch {
      return true;
    }
  };

  if (needsRefresh()) {
    const profile = accInfo?.entry?.mac_chrome_profile;
    if (!profile) {
      if (!token) {
        throw new Error(
          `缺少可用 token（尝试路径: ${tokenFile || '无'}），且账号 ${opts.account || '未知'} 未配置 mac_chrome_profile，无法自动解密。`
        );
      }
    } else if (!fs.existsSync(DEC_TOKEN_SCRIPT)) {
      if (!token) throw new Error(`解密脚本不存在: ${DEC_TOKEN_SCRIPT}`);
    } else {
      const cookieDb = path.join(
        os.homedir(),
        'Library/Application Support/Google/Chrome',
        profile,
        'Cookies'
      );
      if (!fs.existsSync(cookieDb)) {
        throw new Error(`未找到 Chrome Cookies 数据库: ${cookieDb}`);
      }
      const outPath = tokenFile || path.join(os.tmpdir(), `lovart-token-${accInfo.id}.txt`);
      fs.mkdirSync(path.dirname(outPath), { recursive: true });
      const refreshOut = outPath.replace(/\.txt$/, '.refresh.txt');
      logInfo(`从 Chrome (${profile}) 解密刷新 ${accInfo.label} 登录态...`);
      execFileSync(process.execPath, [DEC_TOKEN_SCRIPT, cookieDb, outPath, refreshOut], {
        encoding: 'utf8',
        stdio: ['ignore', 'pipe', 'pipe'],
      });
      token = fs.readFileSync(outPath, 'utf8').trim();
    }
  }

  const payload = decodeJwtPayload(token);
  const userUuid = payload.uuid || payload.userUuid || payload.sub;
  if (!userUuid) throw new Error('JWT 中缺少用户 uuid 字段');

  return {
    token,
    userUuid,
    email: payload.email || accInfo?.entry?.email || null,
    exp: payload.exp ? new Date(payload.exp * 1000).toISOString() : null,
    account: accInfo,
    headers: {
      'Content-Type': 'application/json',
      token,
      'x-language': 'zh',
      Referer: 'https://www.lovart.ai/',
      Origin: 'https://www.lovart.ai',
      'User-Agent': UA,
    },
  };
}

async function apiJson(auth, method, endpoint, bodyObj, retry = 3) {
  const url = endpoint.startsWith('http') ? endpoint : `${WWW_BASE}${endpoint}`;
  let lastErr;
  for (let attempt = 1; attempt <= retry; attempt++) {
    try {
      const init = {
        method,
        headers: auth.headers,
      };
      if (bodyObj !== undefined) {
        init.body = JSON.stringify(bodyObj);
      }
      const res = await fetch(url, init);
      const text = await res.text();
      let json = null;
      try {
        json = JSON.parse(text);
      } catch {
        throw new Error(`HTTP ${res.status} 非 JSON 响应 (${endpoint}): ${text.slice(0, 240)}`);
      }
      if (!res.ok) {
        throw new Error(`HTTP ${res.status} (${endpoint}): ${text.slice(0, 240)}`);
      }
      return json;
    } catch (e) {
      lastErr = e;
      if (attempt < retry) {
        await sleep(700 * attempt);
      }
    }
  }
  throw lastErr;
}

function hmac(key, msg, algo = 'sha256') {
  return crypto.createHmac(algo, key).update(msg).digest();
}

function sha256Hex(data) {
  return crypto.createHash('sha256').update(data).digest('hex');
}

function sha1Hex(buf) {
  return crypto.createHash('sha1').update(buf).digest('hex');
}

function rfc3986EncodePath(key) {
  return key
    .split('/')
    .map((seg) =>
      encodeURIComponent(seg).replace(/[!'()*]/g, (c) => '%' + c.charCodeAt(0).toString(16).toUpperCase())
    )
    .join('/');
}

async function getOssStsCredentials(auth) {
  const res = await apiJson(auth, 'GET', '/gateway/common-server-api/common-service/api/sts/v2/0');
  if (res?.code !== 0 || !res?.data?.securityToken) {
    throw new Error(`获取 OSS STS 凭证失败: ${JSON.stringify(res).slice(0, 300)}`);
  }
  return res.data;
}

async function putToAliOss(sts, objectKey, buf, contentType) {
  const host = `${OSS_CONFIG.ossBucket}.${OSS_CONFIG.accelerateEndpoint}`;
  const encodedKey = rfc3986EncodePath(objectKey);
  const putUrl = `https://${host}/${encodedKey}`;

  // 优先 OSS V4 签名（与官方网页端 authorizationV4:true 完全一致）
  const now = new Date();
  const isoDate = now.toISOString().replace(/[-:]/g, '').replace(/\.\d{3}Z$/, 'Z'); // YYYYMMDDTHHMMSSZ
  const dateStamp = isoDate.slice(0, 8);
  const scope = `${dateStamp}/${OSS_CONFIG.v4Region}/oss/aliyun_v4_request`;

  const canonicalUri = `/${OSS_CONFIG.ossBucket}/${encodedKey}`;
  const canonicalHeaders =
    `content-type:${contentType}\n` +
    `x-oss-content-sha256:UNSIGNED-PAYLOAD\n` +
    `x-oss-date:${isoDate}\n` +
    `x-oss-security-token:${sts.securityToken}\n`;

  const canonicalRequest = [
    'PUT',
    canonicalUri,
    '',
    canonicalHeaders,
    '',
    'UNSIGNED-PAYLOAD',
  ].join('\n');

  const stringToSign = ['OSS4-HMAC-SHA256', isoDate, scope, sha256Hex(canonicalRequest)].join('\n');

  const kDate = hmac('aliyun_v4' + sts.accessKeySecret, dateStamp);
  const kRegion = hmac(kDate, OSS_CONFIG.v4Region);
  const kService = hmac(kRegion, 'oss');
  const kSigning = hmac(kService, 'aliyun_v4_request');
  const signature = hmac(kSigning, stringToSign).toString('hex');

  const authV4 = `OSS4-HMAC-SHA256 Credential=${sts.accessKeyId}/${scope},Signature=${signature}`;

  const rV4 = await fetch(putUrl, {
    method: 'PUT',
    headers: {
      'Content-Type': contentType,
      'x-oss-content-sha256': 'UNSIGNED-PAYLOAD',
      'x-oss-date': isoDate,
      'x-oss-security-token': sts.securityToken,
      Authorization: authV4,
    },
    body: buf,
  });

  if (rV4.ok) {
    return `${OSS_CONFIG.cdnHost}/${objectKey}`;
  }

  const errV4Text = await rV4.text();
  // 回退 OSS V1 HMAC-SHA1（以防区域/网关要求 V1）
  const gmtDate = new Date().toUTCString();
  const v1StringToSign = [
    'PUT',
    '',
    contentType,
    gmtDate,
    `x-oss-security-token:${sts.securityToken}`,
    `/${OSS_CONFIG.ossBucket}/${objectKey}`,
  ].join('\n');
  const v1Sig = hmac(sts.accessKeySecret, v1StringToSign, 'sha1').toString('base64');
  const rV1 = await fetch(putUrl, {
    method: 'PUT',
    headers: {
      Date: gmtDate,
      'Content-Type': contentType,
      'x-oss-security-token': sts.securityToken,
      Authorization: `OSS ${sts.accessKeyId}:${v1Sig}`,
    },
    body: buf,
  });

  if (rV1.ok) {
    return `${OSS_CONFIG.cdnHost}/${objectKey}`;
  }
  const errV1Text = await rV1.text();
  throw new Error(
    `OSS PUT 失败 (V4=${rV4.status}: ${errV4Text.slice(0, 180)} | V1=${rV1.status}: ${errV1Text.slice(0, 180)})`
  );
}

function detectFileMeta(filePath) {
  const ext = path.extname(filePath).replace(/^\./, '').toLowerCase();
  const mime = MIME_BY_EXT[ext];
  if (!mime) {
    throw new Error(`不支持的文件后缀 .${ext} (${filePath})`);
  }
  let artifactType = 'document';
  let contentType = 'IMAGE';
  if (mime.startsWith('image/')) {
    artifactType = 'image';
    contentType = 'IMAGE';
  } else if (mime.startsWith('audio/')) {
    artifactType = 'audio';
    contentType = 'AUDIO';
  } else if (mime.startsWith('video/')) {
    artifactType = 'video';
    contentType = 'VIDEO';
  }
  const baseName = path.basename(filePath);
  const stem = path.basename(filePath, path.extname(filePath));
  return { ext, mime, artifactType, contentType, baseName, stem };
}

async function uploadAndMintUserArtifact(auth, sts, filePath) {
  const meta = detectFileMeta(filePath);
  const buf = fs.readFileSync(filePath);
  const hash = sha1Hex(buf);
  const objectKey = `img/${auth.userUuid}/${hash}.${meta.ext}`;

  logInfo(`  [1/3] OSS 上传 ${meta.baseName} (${(buf.length / 1024).toFixed(1)} KB)...`);
  const cdnUrl = await putToAliOss(sts, objectKey, buf, meta.mime);

  logInfo(`  [2/3] 注册 user artifact (${meta.artifactType})...`);
  const linkRes = await apiJson(auth, 'POST', '/api/canva/agent/uploadLinkArtifacts', {
    artifact_type: meta.artifactType,
    artifact_content: cdnUrl,
  });

  const artifact = linkRes?.artifact || linkRes?.data?.artifact || {};
  const userUrl = artifact.artifact_content;
  const artifactId = artifact.artifact_id || null;

  if (!userUrl || typeof userUrl !== 'string') {
    throw new Error(`uploadLinkArtifacts 未返回 artifact_content: ${JSON.stringify(linkRes).slice(0, 300)}`);
  }

  // 注：国际站 www.lovart.ai (isChina=false) 前端默认不走 artifactAuditStatus（该路由仅国内站存在，国际站返回 404）；
  // 真人脸与 Seedance 合规审核统一由下方 media/add 后的 /asset/moderation/check (ARK_SD2) 承担。

  return {
    localPath: path.resolve(filePath),
    fileName: meta.baseName,
    stem: meta.stem,
    contentType: meta.contentType,
    artifactType: meta.artifactType,
    cdnUrl,
    artifactId,
    userUrl,
  };
}

async function listAssets(auth, assetTypes) {
  const results = [];
  for (const t of assetTypes) {
    const res = await apiJson(auth, 'POST', '/api/www/lovart/asset/library/list', {
      pageNum: 1,
      pageSize: 100,
      operatorUserUuid: auth.userUuid,
      assetTypes: [t],
    });
    const list = res?.data?.list || [];
    results.push(...list);
  }
  return results;
}

async function getAsset(auth, assetId) {
  const res = await apiJson(auth, 'POST', '/api/www/lovart/asset/library/get', {
    assetIds: [assetId],
    operatorUserUuid: auth.userUuid,
  });
  return res?.data?.[0] || null;
}

async function createCharacterAsset(auth, name, description, applyToSeedance = true) {
  const folders = [
    { id: crypto.randomUUID(), name: 'Character Images', contentType: 'IMAGE', order: 0, isPreset: true },
    { id: crypto.randomUUID(), name: 'Audio', contentType: 'AUDIO', order: 1, isPreset: true },
    { id: crypto.randomUUID(), name: 'Video', contentType: 'VIDEO', order: 2, isPreset: true },
  ];
  const res = await apiJson(auth, 'POST', '/api/www/lovart/asset/library/create', {
    assetType: 'CHARACTER',
    name,
    attributes: { folders },
    operatorUserUuid: auth.userUuid,
  });
  const created = res?.data;
  if (!created?.assetId) {
    throw new Error(`创建主体库角色失败: ${JSON.stringify(res).slice(0, 300)}`);
  }

  // 更新 applyToSeedance 与描述，与网页勾选“应用于 Seedance”完全对齐
  const updateBody = {
    assetId: created.assetId,
    assetType: 'CHARACTER',
    applyToSeedance: Boolean(applyToSeedance),
    operatorUserUuid: auth.userUuid,
  };
  if (description) updateBody.description = description;
  await apiJson(auth, 'POST', '/api/www/lovart/asset/library/update', updateBody);

  return (await getAsset(auth, created.assetId)) || created;
}

function getFolderIdForType(asset, contentType) {
  const folders = asset?.attributes?.folders || [];
  const exact = folders.find((f) => f.contentType === contentType);
  return exact ? exact.id : undefined;
}

async function pollArkModeration(auth, mediaItems, timeoutSec = 180) {
  // 只有 IMAGE / VIDEO 会走 ARK_SD2 人脸主体过审；AUDIO 通常直接无 ARK_SD2 或立即返回
  const ids = mediaItems.map((m) => m.assetId).filter(Boolean);
  if (!ids.length) return {};

  const deadline = Date.now() + timeoutSec * 1000;
  let latestMap = {};
  let round = 0;

  while (Date.now() < deadline) {
    round++;
    const res = await apiJson(auth, 'POST', '/api/www/lovart/asset/moderation/check', {
      assetIds: ids,
      channels: ['ARK_SD2'],
    });
    const items = res?.data?.items || [];
    latestMap = {};
    for (const it of items) {
      latestMap[it.assetId] = it;
    }

    // 检查所有 IMAGE / AUDIO / VIDEO 项是否均已到达 ARK_SD2 终态（实测 AUDIO 同样走 ARK_SD2 审核）
    let allSettled = true;
    const summaryParts = [];
    for (const m of mediaItems) {
      const mod = latestMap[m.assetId];
      const st = mod?.status || 'PENDING';
      summaryParts.push(`${m.name || m.assetId}:${st}`);
      if (!mod || !st || st === 'PENDING' || st === 'PROCESSING' || st === 'INIT') {
        allSettled = false;
      }
    }

    logInfo(`  [审核轮询 #${round}] ${summaryParts.join(' | ')}`);
    if (allSettled) return latestMap;
    await sleep(2500);
  }

  return latestMap;
}

function summarizeMediaItem(m, modOverride) {
  const arkItem =
    modOverride ||
    (Array.isArray(m.moderationItems) ? m.moderationItems.find((x) => x.channel === 'ARK_SD2') : null);
  const url = arkItem?.assetUrl || m.content || m.storageUrl || null;
  const cleanUrl = url ? url.split('?')[0] : null;
  const fileIdMatch = cleanUrl ? cleanUrl.match(/\/artifacts\/user\/([^/.]+)/) : null;
  return {
    mediaAssetId: m.assetId,
    name: m.name,
    contentType: m.contentType,
    status: arkItem?.status || m.modelReviews?.ARK_SD2 || m.moderationStatus || null,
    channelAssetId: arkItem?.channelAssetId || null,
    errorMessage: arkItem?.errorMessage || '',
    fileId: fileIdMatch ? fileIdMatch[1] : null,
    url: cleanUrl,
  };
}

async function fetchBalance(auth) {
  const [accRes, detailRes, freeRes] = await Promise.all([
    apiJson(auth, 'GET', '/api/www/lovart/member/account'),
    apiJson(auth, 'GET', '/api/www/lovart/member/power/detail'),
    apiJson(auth, 'GET', '/api/www/lovart/member/free/power'),
  ]);
  const d = accRes?.data || {};
  const buckets = Array.isArray(detailRes?.data) ? detailRes.data : [];
  const f = freeRes?.data || {};
  const bucketSum = buckets.reduce((acc, b) => acc + (Number(b?.amount) || 0), 0);
  const monthlyPower = buckets.filter((b) => b?.type === 1).reduce((a, b) => a + (Number(b?.amount) || 0), 0);
  const checkinPower = buckets.filter((b) => b?.type === 4).reduce((a, b) => a + (Number(b?.amount) || 0), 0);
  const usable = d.usablePower ?? d.power ?? (buckets.length ? bucketSum : null);
  return {
    account: auth.account?.label || 'custom',
    accountId: auth.account?.id || null,
    email: auth.email,
    userUuid: auth.userUuid,
    plan: d.memberType || d.planName || d.vipType || null,
    usablePower: usable,
    monthlyPower,
    checkinPower,
    usedPower: d.usedPower ?? null,
    totalPower: d.totalPower ?? null,
    powerBuckets: buckets,
    dailyCheckin: {
      allocatedToday: f.allocatedToday ?? null,
      allocatedExpect: f.allocatedExpect ?? null,
      doAllocate: f.doAllocate ?? null,
    },
    tokenExp: auth.exp,
  };
}

async function cmdBalance(opts) {
  if (opts['all-recharge']) {
    const accounts = loadAccountsDb().filter((a) => a.account_kind === 'recharge' && a.status === 'active');
    const out = [];
    for (const a of accounts) {
      try {
        const auth = resolveAuth({ ...opts, account: a.id });
        out.push(await fetchBalance(auth));
      } catch (e) {
        out.push({ account: a.id, email: a.email, error: e.message });
      }
    }
    if (opts.json) {
      console.log(JSON.stringify(out, null, 2));
    } else {
      for (const r of out) {
        if (r.error) {
          console.log(`${r.account} (${r.email}): ERROR - ${r.error}`);
        } else {
          console.log(
            `${r.account} (${r.email}): usable=${r.usablePower} (月套餐=${r.monthlyPower}, 签到=${r.checkinPower}, 今日已领=${r.dailyCheckin.allocatedToday})`
          );
        }
      }
    }
    return;
  }

  const auth = resolveAuth(opts);
  const info = await fetchBalance(auth);
  if (opts.json) {
    console.log(JSON.stringify(info, null, 2));
  } else {
    console.log(
      `${info.account} (${info.email}) | usable=${info.usablePower} (月套餐=${info.monthlyPower}, 签到=${info.checkinPower}) | 今日已领=${info.dailyCheckin.allocatedToday} | tokenExp=${info.tokenExp}`
    );
  }
}

async function cmdList(opts) {
  const auth = resolveAuth(opts);
  const typeArg = String(opts.type || 'CHARACTER').toUpperCase();
  const types = typeArg === 'ALL' ? ['CHARACTER', 'PRODUCT', 'CUSTOM', 'BRAND'] : [typeArg];
  const rawList = await listAssets(auth, types);

  // 对每个 CHARACTER 拉取一次完整 get，确保拿到准确 applyToSeedance 与 moderationItems
  const detailed = [];
  for (const item of rawList) {
    const full = (await getAsset(auth, item.assetId)) || item;
    detailed.push({
      assetId: full.assetId,
      assetType: full.assetType,
      name: full.name,
      description: full.description || null,
      applyToSeedance: Boolean(full.applyToSeedance),
      moderationStatus: full.moderationStatus || null,
      createTime: full.createTime,
      mediaItems: (full.mediaItems || []).map((m) => summarizeMediaItem(m)),
    });
  }

  if (opts.json) {
    console.log(JSON.stringify({ account: auth.account?.label || 'custom', userUuid: auth.userUuid, assets: detailed }, null, 2));
    return;
  }

  console.log(`账号 ${auth.account?.label || 'custom'} (${auth.email}) 主体库共 ${detailed.length} 个资产：`);
  for (const a of detailed) {
    console.log(`\n[${a.assetType}] ${a.name} (assetId=${a.assetId}, applyToSeedance=${a.applyToSeedance})`);
    if (a.description) console.log(`  描述: ${a.description}`);
    for (const m of a.mediaItems) {
      console.log(
        `  - ${m.contentType.padEnd(5)} | ${m.name} | status=${m.status || 'N/A'} | fileId=${m.fileId || '-'} | ${m.url}`
      );
      if (m.channelAssetId) console.log(`    channelAssetId=${m.channelAssetId}`);
      if (m.errorMessage) console.log(`    errorMessage=${m.errorMessage}`);
    }
  }
}

async function cmdUpload(opts, files) {
  if (!files.length) {
    throw new Error('请提供至少一个本地文件路径（支持 png/jpg/webp/mp3/wav/mp4 等）');
  }
  if (!opts.name && !opts['asset-id']) {
    throw new Error('请指定 --name <角色名> 或 --asset-id <已有资产ID>');
  }
  for (const f of files) {
    if (!fs.existsSync(f)) throw new Error(`本地文件不存在: ${f}`);
  }

  const auth = resolveAuth(opts);
  const wantSeedance = !opts['no-seedance'];
  const skipExisting = !opts['force-duplicate'];
  const timeoutSec = Number(opts.timeout || 180);

  // 1. 查找或新建 CHARACTER 主体
  let targetAsset = null;
  if (opts['asset-id']) {
    targetAsset = await getAsset(auth, opts['asset-id']);
    if (!targetAsset) throw new Error(`未找到指定资产 assetId=${opts['asset-id']}`);
  } else {
    const existingList = await listAssets(auth, ['CHARACTER']);
    const hit = existingList.find((x) => x.name === opts.name);
    if (hit) {
      targetAsset = await getAsset(auth, hit.assetId);
      logInfo(`复用已有主体库角色 "${targetAsset.name}" (assetId=${targetAsset.assetId})`);
    } else {
      logInfo(`创建新主体库角色 "${opts.name}" (applyToSeedance=${wantSeedance})...`);
      targetAsset = await createCharacterAsset(auth, opts.name, opts.description || '', wantSeedance);
      logInfo(`已创建角色 assetId=${targetAsset.assetId}`);
    }
  }

  // 确保 applyToSeedance 状态符合预期
  if (wantSeedance && !targetAsset.applyToSeedance) {
    logInfo(`为角色 ${targetAsset.assetId} 开启 applyToSeedance=true...`);
    await apiJson(auth, 'POST', '/api/www/lovart/asset/library/update', {
      assetId: targetAsset.assetId,
      assetType: targetAsset.assetType || 'CHARACTER',
      applyToSeedance: true,
      operatorUserUuid: auth.userUuid,
    });
    targetAsset = (await getAsset(auth, targetAsset.assetId)) || targetAsset;
  }

  // 2. 筛选待上传文件（默认跳过同名且已存在/ACTIVE 的素材，防重复堆垃圾）
  const existingByName = new Map();
  for (const m of targetAsset.mediaItems || []) {
    if (m.name) existingByName.set(m.name, m);
  }

  const toUpload = [];
  const skipped = [];
  for (const fp of files) {
    const meta = detectFileMeta(fp);
    const prev = existingByName.get(meta.stem);
    if (skipExisting && prev) {
      const s = summarizeMediaItem(prev);
      if (s.status !== 'NON_COMPLIANT') {
        logInfo(`跳过已存在素材 "${meta.stem}" (mediaAssetId=${prev.assetId}, status=${s.status || 'OK'})`);
        skipped.push(prev);
        continue;
      }
    }
    toUpload.push(fp);
  }

  // 3. 获取 OSS STS 并逐个上传 + 注册 user artifact + media/add
  let newlyAdded = [];
  if (toUpload.length) {
    const sts = await getOssStsCredentials(auth);
    const mediaPayload = [];
    for (const fp of toUpload) {
      const uploaded = await uploadAndMintUserArtifact(auth, sts, fp);
      const folderId = getFolderIdForType(targetAsset, uploaded.contentType);
      logInfo(`  [3/3] 准备加入主体库: ${uploaded.stem} -> ${uploaded.userUrl}`);
      mediaPayload.push({
        contentType: uploaded.contentType,
        content: uploaded.userUrl,
        name: uploaded.stem,
        attributes: folderId ? { folderId } : undefined,
      });
    }

    logInfo(`调用 asset/library/media/add 写入 ${mediaPayload.length} 条素材...`);
    const addRes = await apiJson(auth, 'POST', '/api/www/lovart/asset/library/media/add', {
      assetId: targetAsset.assetId,
      mediaItems: mediaPayload,
      operatorUserUuid: auth.userUuid,
    });
    if (!addRes?.success || !Array.isArray(addRes?.data)) {
      throw new Error(`media/add 失败: ${JSON.stringify(addRes).slice(0, 300)}`);
    }
    newlyAdded = addRes.data;
    logInfo(`media/add 成功，返回 ${newlyAdded.length} 条 mediaAssetId`);
  }

  // 4. 轮询 ARK_SD2 人脸过审
  const allToCheck = [...skipped, ...newlyAdded];
  let modMap = {};
  if (wantSeedance && allToCheck.length) {
    logInfo(`开始轮询 ARK_SD2 人脸/主体审核（超时 ${timeoutSec}s）...`);
    modMap = await pollArkModeration(auth, allToCheck, timeoutSec);
  }

  // 5. 拉取最终资产快照并输出结果
  const finalAsset = (await getAsset(auth, targetAsset.assetId)) || targetAsset;
  const finalItems = (finalAsset.mediaItems || []).map((m) => summarizeMediaItem(m, modMap[m.assetId]));

  const failedImages = finalItems.filter(
    (m) => m.contentType !== 'AUDIO' && wantSeedance && m.status !== 'ACTIVE'
  );

  const result = {
    ok: failedImages.length === 0,
    account: auth.account?.label || 'custom',
    accountId: auth.account?.id || null,
    email: auth.email,
    userUuid: auth.userUuid,
    assetId: finalAsset.assetId,
    name: finalAsset.name,
    applyToSeedance: Boolean(finalAsset.applyToSeedance),
    kit_id: 'artifacts/user',
    mediaItems: finalItems,
    failedItems: failedImages,
    checkedAt: new Date().toISOString(),
  };

  if (opts.out) {
    fs.mkdirSync(path.dirname(path.resolve(opts.out)), { recursive: true });
    fs.writeFileSync(opts.out, JSON.stringify(result, null, 2) + '\n', 'utf8');
  }

  if (opts.json) {
    console.log(JSON.stringify(result, null, 2));
  } else {
    console.log(
      `\n✅ 主体库同步完成 | 账号=${result.account} | 角色=${result.name} (assetId=${result.assetId}) | applyToSeedance=${result.applyToSeedance}`
    );
    for (const m of result.mediaItems) {
      const icon = m.status === 'ACTIVE' || m.contentType === 'AUDIO' ? '✅' : '⚠️';
      console.log(
        `  ${icon} ${m.contentType.padEnd(5)} | ${m.name} | status=${m.status || 'AUDIO_OK'} | fileId=${m.fileId} | ${m.url}`
      );
      if (m.channelAssetId) console.log(`       channelAssetId=${m.channelAssetId}`);
      if (m.errorMessage) console.log(`       error=${m.errorMessage}`);
    }
  }

  if (failedImages.length > 0) {
    process.exitCode = 4;
  }
}

async function cmdCheck(opts) {
  const auth = resolveAuth(opts);
  let targetAsset = null;
  if (opts['asset-id']) {
    targetAsset = await getAsset(auth, opts['asset-id']);
  } else if (opts.name) {
    const list = await listAssets(auth, ['CHARACTER']);
    const hit = list.find((x) => x.name === opts.name);
    if (hit) targetAsset = await getAsset(auth, hit.assetId);
  }
  if (!targetAsset) throw new Error('未找到目标主体库资产，请检查 --asset-id 或 --name');

  const items = targetAsset.mediaItems || [];
  let modMap = {};
  if (opts.wait) {
    modMap = await pollArkModeration(auth, items, Number(opts.timeout || 180));
  } else if (items.length) {
    const res = await apiJson(auth, 'POST', '/api/www/lovart/asset/moderation/check', {
      assetIds: items.map((m) => m.assetId),
      channels: ['ARK_SD2'],
    });
    for (const it of res?.data?.items || []) modMap[it.assetId] = it;
  }

  const out = {
    account: auth.account?.label || 'custom',
    assetId: targetAsset.assetId,
    name: targetAsset.name,
    applyToSeedance: Boolean(targetAsset.applyToSeedance),
    mediaItems: items.map((m) => summarizeMediaItem(m, modMap[m.assetId])),
  };

  if (opts.json) {
    console.log(JSON.stringify(out, null, 2));
  } else {
    console.log(`${out.account} | ${out.name} (${out.assetId}) | applyToSeedance=${out.applyToSeedance}`);
    for (const m of out.mediaItems) {
      console.log(`  - ${m.contentType.padEnd(5)} | ${m.name} | status=${m.status || 'N/A'} | ${m.url}`);
    }
  }
}

async function cmdDeleteMedia(opts) {
  if (!opts['media-id']) throw new Error('缺少 --media-id <mediaAssetId>');
  const auth = resolveAuth(opts);
  const res = await apiJson(auth, 'POST', '/api/www/lovart/asset/library/media/delete', {
    assetIds: [opts['media-id']],
    operatorUserUuid: auth.userUuid,
  });
  console.log(JSON.stringify(res, null, 2));
}

async function cmdDeleteAsset(opts) {
  if (!opts['asset-id']) throw new Error('缺少 --asset-id <assetId>');
  const auth = resolveAuth(opts);
  const res = await apiJson(auth, 'POST', '/api/www/lovart/asset/library/delete', {
    assetIds: [opts['asset-id']],
    operatorUserUuid: auth.userUuid,
  });
  console.log(JSON.stringify(res, null, 2));
}

async function main() {
  const { cmd, opts, positional } = parseCli(process.argv.slice(2));
  if (opts.help || opts.h || cmd === 'help') {
    printHelp();
    return;
  }
  switch (cmd) {
    case 'balance':
      await cmdBalance(opts);
      break;
    case 'list':
      await cmdList(opts);
      break;
    case 'upload':
      await cmdUpload(opts, positional);
      break;
    case 'check':
      await cmdCheck(opts);
      break;
    case 'delete-media':
      await cmdDeleteMedia(opts);
      break;
    case 'delete-asset':
      await cmdDeleteAsset(opts);
      break;
    default:
      throw new Error(`未知子命令: ${cmd}（运行 --help 查看帮助）`);
  }
}

main().catch((err) => {
  console.error(`[lovart-subject-lib] ERROR: ${err && err.message ? err.message : err}`);
  process.exit(1);
});
