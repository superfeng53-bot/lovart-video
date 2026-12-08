#!/usr/bin/env node
/**
 * MAGI-2 (sandai/magi-2) Canvas prep script:
 *   1. Ensure Lovart canvas project_id (create via saveProject if missing)
 *   2. Read-only pricing + balance gate: balance >= duration * 9 + 3 && (balance - price) > 2
 *   3. Presign-temp + PUT upload reference images and optional reference audios
 *   4. Build create-body.json strictly matching SandAI MAGI-2 OpenAPI + original_unit_data
 *
 * NEVER POSTs /v1/generator/tasks (billable creation must go through lovart-wan-create-once.cjs).
 */
'use strict';

const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const dns = require('dns');
const { spawnSync, execSync } = require('child_process');

if (typeof dns.setDefaultResultOrder === 'function') {
  dns.setDefaultResultOrder('ipv4first');
}

function firstExisting(cands) {
  for (const p of cands) {
    if (p && fs.existsSync(p)) return p;
  }
  return '';
}

function resolveBotBin() {
  if (
    process.env.LOVART_BOT_BIN &&
    fs.existsSync(path.join(process.env.LOVART_BOT_BIN, 'lovart-wan-sign-headers.cjs'))
  ) {
    return process.env.LOVART_BOT_BIN;
  }
  const repoBin = path.resolve(__dirname, '../../bin');
  if (fs.existsSync(path.join(repoBin, 'lovart-wan-sign-headers.cjs'))) return repoBin;
  return firstExisting(['/workspace/lovart-bot/bin', '/home/box/bin']) || repoBin;
}

const SIGN_SCRIPT = path.join(resolveBotBin(), 'lovart-wan-sign-headers.cjs');
const DEFAULT_WASM =
  firstExisting([
    process.env.LOVART_WASM,
    '/tmp/lovart-wasm/sign.wasm',
    '/Volumes/外接硬盘/短视频/.tmp/lovart-20261118/wasm/sign.wasm',
  ]) || process.env.LOVART_WASM || '/tmp/lovart-wasm/sign.wasm';

function arg(name, def) {
  const i = process.argv.indexOf(name);
  return i >= 0 ? process.argv[i + 1] : def;
}

function fail(msg, code = 1) {
  console.error('ERROR:', msg);
  process.exit(code);
}

function signHeaders(wasmPath) {
  const env = { ...process.env };
  for (const k of Object.keys(env)) {
    if (/proxy/i.test(k) && !/no_proxy/i.test(k)) delete env[k];
  }
  env.NO_PROXY = '*';
  env.no_proxy = '*';
  const r = spawnSync(process.execPath, [SIGN_SCRIPT, '--wasm', wasmPath], {
    encoding: 'utf8',
    env,
    timeout: 30000,
  });
  if (r.status !== 0) {
    fail('sign failed: ' + (r.stderr || r.stdout || ''), 1);
  }
  return JSON.parse(r.stdout.trim());
}

function baseHeaders(token, extra = {}) {
  return {
    token,
    Accept: 'application/json',
    'Content-Type': 'application/json',
    'accept-language': 'zh-CN',
    Referer: 'https://www.lovart.ai/',
    Origin: 'https://www.lovart.ai',
    'User-Agent':
      'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
    ...extra,
  };
}

function probeImage(file) {
  try {
    const out = execSync(
      `ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=p=0:s=x ${JSON.stringify(file)}`,
      { encoding: 'utf8' }
    ).trim();
    const [w, h] = out.split('x').map(Number);
    if (w && h) return { width: w, height: h };
  } catch (_) {}
  try {
    const buf = fs.readFileSync(file);
    if (buf[0] === 0x89 && buf[1] === 0x50) {
      return { width: buf.readUInt32BE(16), height: buf.readUInt32BE(20) };
    }
    if (buf[0] === 0xff && buf[1] === 0xd8) {
      let i = 2;
      while (i < buf.length - 9) {
        if (buf[i] !== 0xff) {
          i++;
          continue;
        }
        const marker = buf[i + 1];
        if (marker === 0xd8 || marker === 0xd9) {
          i += 2;
          continue;
        }
        const len = buf.readUInt16BE(i + 2);
        if (marker >= 0xc0 && marker <= 0xc3) {
          return { height: buf.readUInt16BE(i + 5), width: buf.readUInt16BE(i + 7) };
        }
        i += 2 + len;
      }
    }
  } catch (_) {}
  return { width: 1408, height: 768 };
}

function probeAudioDuration(file) {
  try {
    const out = execSync(
      `ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 ${JSON.stringify(file)}`,
      { encoding: 'utf8' }
    ).trim();
    const d = Math.round(Number(out));
    return Number.isFinite(d) && d > 0 ? d : 3;
  } catch (_) {
    return 3;
  }
}

function mimeFor(file) {
  const ext = path.extname(file).toLowerCase().replace('.', '');
  if (ext === 'png') return 'image/png';
  if (ext === 'jpg' || ext === 'jpeg') return 'image/jpeg';
  if (ext === 'webp') return 'image/webp';
  if (ext === 'mp3') return 'audio/mpeg';
  if (ext === 'wav') return 'audio/wav';
  if (ext === 'm4a') return 'audio/mp4';
  return 'application/octet-stream';
}

function mkRefId() {
  return `ref_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
}

async function ensureProjectId(projectJsonPath, projectName, token, wasmPath) {
  if (fs.existsSync(projectJsonPath)) {
    try {
      const prev = JSON.parse(fs.readFileSync(projectJsonPath, 'utf8'));
      const pid = prev.project_id || prev.projectId;
      if (pid) return String(pid);
    } catch (_) {}
  }
  const sig = signHeaders(wasmPath);
  const res = await fetch('https://www.lovart.ai/api/canva/project/saveProject', {
    method: 'POST',
    headers: baseHeaders(token, sig),
    body: JSON.stringify({ projectName, projectType: 3 }),
  });
  const txt = await res.text();
  let j;
  try {
    j = JSON.parse(txt);
  } catch {
    fail(`saveProject non-JSON (${res.status}): ${txt.slice(0, 200)}`);
  }
  const data = j && j.data;
  const pid = data && typeof data === 'object' ? data.projectId || data.project_id || data.id : data;
  if (!pid) fail(`saveProject failed (${res.status}): ${txt.slice(0, 250)}`);
  fs.mkdirSync(path.dirname(projectJsonPath), { recursive: true });
  fs.writeFileSync(
    projectJsonPath,
    JSON.stringify(
      {
        project_id: String(pid),
        projectName,
        canvas_url: `https://www.lovart.ai/canvas?projectId=${pid}`,
        created_at: new Date().toISOString(),
      },
      null,
      2
    )
  );
  return String(pid);
}

async function checkPricingGate(token, plainPrompt, ratio, duration) {
  const priceBody = {
    generator_name: 'sandai/magi-2',
    input_args: {
      prompt: plainPrompt.slice(0, 200),
      ratio,
      duration,
      resolution: '1080p',
      total_duration: duration,
      has_ref_video: '0',
    },
  };
  const r = await fetch('https://lgw.lovart.ai/v1/generator/pricing', {
    method: 'POST',
    headers: baseHeaders(token),
    body: JSON.stringify(priceBody),
  });
  const txt = await r.text();
  let j;
  try {
    j = JSON.parse(txt);
  } catch {
    fail(`pricing non-JSON (${r.status}): ${txt.slice(0, 200)}`, 3);
  }
  const balanceBefore = j?.data?.balance;
  const price = j?.data?.price ?? j?.data?.credit ?? j?.data?.cost ?? j?.data?.price_detail?.total_price;
  const minBal = duration * 9 + 3;
  const remainingAfter = balanceBefore != null && price != null ? Number(balanceBefore) - Number(price) : null;
  if (
    balanceBefore == null ||
    price == null ||
    Number(balanceBefore) < minBal ||
    !(remainingAfter > 2)
  ) {
    fail(
      `GATE_FAIL: balance=${balanceBefore}, price=${price}, minBal=${minBal}, remainingAfter=${remainingAfter}, raw=${txt.slice(0, 300)}`,
      3
    );
  }
  return { balanceBefore: Number(balanceBefore), price: Number(price), minBal, remainingAfter };
}

async function uploadMedia(filePath, idx, kind, token) {
  if (!fs.existsSync(filePath)) fail(`missing ${kind} file: ${filePath}`, 2);
  const filename = path.basename(filePath);
  const mime = mimeFor(filePath);
  const buf = fs.readFileSync(filePath);
  const tries = [
    { filename, content_type: mime },
    { file_name: filename, content_type: mime },
    { name: filename, contentType: mime },
  ];
  let preJson = null;
  let preStatus = 0;
  let preTxt = '';
  for (const body of tries) {
    const rr = await fetch('https://lgw.lovart.ai/v1/kit/presign-temp', {
      method: 'POST',
      headers: baseHeaders(token),
      body: JSON.stringify(body),
    });
    preStatus = rr.status;
    preTxt = await rr.text();
    try {
      preJson = JSON.parse(preTxt);
    } catch {
      preJson = null;
    }
    if (preJson && (preJson.code === 'SUCCESS' || preJson.code === 0)) break;
  }
  if (!preJson || (preJson.code !== 'SUCCESS' && preJson.code !== 0)) {
    fail(`presign failed for ${filename} (${preStatus}): ${preTxt.slice(0, 300)}`);
  }
  const data = preJson.data || {};
  const uploadUrl = data.upload_url || data.uploadUrl;
  const fileUrl = data.file_url || data.fileUrl || data.url;
  if (!uploadUrl || !fileUrl) {
    fail(`presign missing upload_url/file_url for ${filename}`);
  }
  const putRes = await fetch(uploadUrl, {
    method: 'PUT',
    headers: { 'Content-Type': mime },
    body: buf,
  });
  if (putRes.status !== 200) {
    fail(`PUT failed for ${filename}: HTTP ${putRes.status}`);
  }
  if (kind === 'image') {
    const dims = probeImage(filePath);
    return {
      index: idx + 1,
      kind: 'image',
      file: filePath,
      name: filename,
      mime,
      url: fileUrl,
      putStatus: putRes.status,
      refId: mkRefId(),
      label: `图片 ${idx + 1}`,
      width: dims.width,
      height: dims.height,
    };
  }
  const duration = probeAudioDuration(filePath);
  return {
    index: idx + 1,
    kind: 'audio',
    file: filePath,
    name: filename,
    mime,
    url: fileUrl,
    putStatus: putRes.status,
    refId: mkRefId(),
    label: `音频 ${idx + 1}`,
    duration,
  };
}

function buildChipPrompt(plainPrompt, uploadedImages, uploadedAudios) {
  let chipPrompt = plainPrompt;
  for (const img of uploadedImages) {
    const bare = `[图片${img.index}]`;
    if (!chipPrompt.includes(bare)) {
      fail(`prompt missing token ${bare}`, 2);
    }
    const chip = `[@image:${img.refId}:${img.label}:${img.url}]`;
    chipPrompt = chipPrompt.split(bare).join(chip);
  }
  for (const aud of uploadedAudios) {
    const bare = `[音频${aud.index}]`;
    if (!chipPrompt.includes(bare)) {
      fail(`prompt missing token ${bare}`, 2);
    }
    const chip = `[@audio:${aud.refId}:${aud.label}:${aud.url}]`;
    chipPrompt = chipPrompt.split(bare).join(chip);
  }
  if (
    /\[图片\d+\]/.test(chipPrompt) ||
    /@图片\d+/.test(chipPrompt) ||
    /\[音频\d+\]/.test(chipPrompt) ||
    /@音频\d+/.test(chipPrompt)
  ) {
    fail('leftover bare [图片N] or [音频N] token in chipPrompt', 2);
  }
  return chipPrompt;
}

async function main() {
  const tokenFile = arg('--token-file');
  const wasmPath = arg('--wasm', DEFAULT_WASM);
  const projectJsonPath = arg('--project-json');
  const projectName = arg('--project-name', 'MAGI-2画布项目');
  const promptFile = arg('--prompt-file');
  const imagesArg = arg('--images');
  const audiosArg = arg('--audios', '');
  const duration = Number(arg('--duration', '10'));
  const ratio = arg('--ratio', '16:9');
  const outDir = arg('--out-dir');

  if (!tokenFile || !projectJsonPath || !promptFile || !imagesArg || !outDir) {
    fail(
      'Usage: lovart-magi2-prep.cjs --token-file P --project-json P --project-name N --prompt-file P --images img1,img2 [--audios a1,a2] --duration 10 --ratio 16:9 --out-dir D',
      2
    );
  }
  if (!fs.existsSync(tokenFile)) fail(`missing token-file: ${tokenFile}`, 2);
  if (!fs.existsSync(wasmPath)) fail(`missing wasm: ${wasmPath}`, 2);
  if (!fs.existsSync(promptFile)) fail(`missing prompt-file: ${promptFile}`, 2);

  const token = fs.readFileSync(tokenFile, 'utf8').trim();
  const plainPrompt = fs.readFileSync(promptFile, 'utf8').trim();
  const imagePaths = imagesArg
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean);
  const audioPaths = audiosArg
    ? audiosArg
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean)
    : [];
  if (imagePaths.length === 0) fail('no images supplied', 2);

  fs.mkdirSync(outDir, { recursive: true });

  const projectId = await ensureProjectId(projectJsonPath, projectName, token, wasmPath);
  const gate = await checkPricingGate(token, plainPrompt, ratio, duration);

  const uploadedImages = [];
  for (let i = 0; i < imagePaths.length; i++) {
    uploadedImages.push(await uploadMedia(imagePaths[i], i, 'image', token));
  }
  const uploadedAudios = [];
  for (let i = 0; i < audioPaths.length; i++) {
    uploadedAudios.push(await uploadMedia(audioPaths[i], i, 'audio', token));
  }

  const urlsPath = path.join(outDir, 'uploaded-urls.json');
  fs.writeFileSync(
    urlsPath,
    JSON.stringify(
      {
        project_id: projectId,
        ...gate,
        duration,
        ratio,
        uploaded: uploadedImages,
        uploaded_audios: uploadedAudios,
        at: new Date().toISOString(),
      },
      null,
      2
    )
  );

  const chipPrompt = buildChipPrompt(plainPrompt, uploadedImages, uploadedAudios);
  const image_list = uploadedImages.map((u) => ({
    role: 'reference_image',
    type: 'image_url',
    image_url: { url: u.url },
  }));
  const audio_list = uploadedAudios.map((a) => ({
    role: 'reference_audio',
    type: 'audio_url',
    audio_url: { url: a.url },
  }));

  const [dimW, dimH] = ratio === '16:9' ? [1920, 1080] : [1080, 1920];
  const original_unit_data = {
    generator_name: 'sandai/magi-2',
    generator_type: 'video',
    count: 1,
    ratio,
    width: dimW,
    height: dimH,
    resolution: '1080p',
    duration,
    generate_audio: true,
    enhance_prompt: false,
    watermark: false,
    referenceMode: 'multiImage',
    prompt: chipPrompt,
    image: uploadedImages.map((u) => ({
      url: u.url,
      type: 'image',
      refId: u.refId,
      width: u.width,
      height: u.height,
    })),
    audio_list: uploadedAudios.map((a) => ({
      url: a.url,
      type: 'audio',
      refId: a.refId,
      duration: a.duration,
    })),
    video_list: [],
    paramsText: `多图参考 · ${ratio} · ${duration}s · 1080p`,
    isAdaptiveSize: false,
  };

  const inputArgs = {
    prompt: plainPrompt,
    ratio,
    duration,
    resolution: '1080p',
    image_list,
    ...(audio_list.length > 0 ? { audio_list } : {}),
    generate_audio: true,
    enhance_prompt: false,
    watermark: false,
    original_unit_data,
  };

  const createBody = {
    cid: crypto.randomUUID(),
    project_id: projectId,
    generator_name: 'sandai/magi-2',
    input_args: inputArgs,
  };

  const bodyPath = path.join(outDir, 'create-body.json');
  fs.writeFileSync(bodyPath, JSON.stringify(createBody, null, 2));

  console.log(
    JSON.stringify(
      {
        ok: true,
        project_id: projectId,
        canvas_url: `https://www.lovart.ai/canvas?projectId=${projectId}`,
        ...gate,
        duration,
        ratio,
        body_path: bodyPath,
        urls_path: urlsPath,
        uploaded_images: uploadedImages.length,
        uploaded_audios: uploadedAudios.length,
      },
      null,
      2
    )
  );
}

main().catch((e) => {
  console.error('FATAL:', e);
  process.exit(1);
});
