// 即梦（火山方舟）出图 —— 替换豆包网页自动化
// 用法: node gen_ark.mjs <手照> <款式图> <提示词|文件> <输出> [超时秒]
// 需要环境变量 ARK_API_KEY，或 nail/config.json 里的 ark.apiKey
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const BASE = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const CONFIG = path.join(BASE, "config.json");
const sleep = ms => new Promise(r => setTimeout(r, ms));
const log = (...a) => console.log("[ark]", ...a);

const [handPath, refPath, promptArg, outPath, timeoutArg] = process.argv.slice(2);
if (!handPath || !refPath || !promptArg || !outPath) {
  console.error("usage: node gen_ark.mjs <hand> <ref> <prompt|file> <out> [timeoutSec]");
  process.exit(2);
}
const TIMEOUT = Number(timeoutArg || 180) * 1000;
const prompt = fs.existsSync(promptArg) ? fs.readFileSync(promptArg, "utf8").trim() : promptArg;

function loadCfg() {
  let cfg = {};
  if (fs.existsSync(CONFIG)) {
    try { cfg = JSON.parse(fs.readFileSync(CONFIG, "utf8")); } catch {}
  }
  const ark = cfg.ark || {};
  return {
    apiKey: process.env.ARK_API_KEY || ark.apiKey || "",
    baseUrl: process.env.ARK_BASE_URL || ark.baseUrl || "https://ark.cn-beijing.volces.com/api/v3",
    model: process.env.ARK_MODEL || ark.model || "doubao-seedream-4-0-250828",
    size: ark.size || "2K",
    watermark: ark.watermark === true,
  };
}

function toDataUrl(p) {
  const b = fs.readFileSync(p);
  const ext = path.extname(p).toLowerCase();
  const mime = ext === ".png" ? "image/png" : (ext === ".webp" ? "image/webp" : "image/jpeg");
  return `data:${mime};base64,${b.toString("base64")}`;
}

async function main() {
  const cfg = loadCfg();
  if (!cfg.apiKey) {
    throw new Error("没有 API Key。请在 nail/config.json 里填 ark.apiKey（或设置环境变量 ARK_API_KEY）");
  }
  log("模型=" + cfg.model + " 尺寸=" + cfg.size + " 水印=" + cfg.watermark);

  const body = {
    model: cfg.model,
    prompt,
    image: [toDataUrl(handPath), toDataUrl(refPath)],
    size: cfg.size,
    response_format: "url",
    watermark: cfg.watermark,
  };

  const t0 = Date.now();
  const r = await fetch(cfg.baseUrl + "/images/generations", {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: "Bearer " + cfg.apiKey },
    body: JSON.stringify(body),
  });
  const txt = await r.text();
  if (!r.ok) {
    if (/ModelNotOpen/.test(txt)) {
      const m = /model ([\w.-]+) has not activated/.exec(txt);
      throw new Error("模型未开通：" + (m ? m[1] : cfg.model) + "\n去火山方舟控制台 → 模型广场 → 搜索 Seedream → 开通，然后重试");
    }
    if (/InvalidEndpointOrModel/.test(txt)) throw new Error("模型不存在或无权限：" + cfg.model + "（换 config.json 里的 ark.model）");
    throw new Error("接口返回 " + r.status + ": " + txt.slice(0, 400));
  }

  let j;
  try { j = JSON.parse(txt); } catch { throw new Error("返回不是 JSON: " + txt.slice(0, 200)); }
  const item = (j.data || [])[0];
  if (!item) throw new Error("返回里没有图片: " + txt.slice(0, 300));

  let buf = null;
  if (item.b64_json) {
    buf = Buffer.from(item.b64_json, "base64");
  } else if (item.url) {
    const dl = await fetch(item.url);
    if (!dl.ok) throw new Error("下载失败 HTTP " + dl.status);
    buf = Buffer.from(await dl.arrayBuffer());
  }
  if (!buf || buf.length < 10000) throw new Error("图片数据异常");

  fs.mkdirSync(path.dirname(path.resolve(outPath)), { recursive: true });
  fs.writeFileSync(outPath, buf);
  const meta = { ok: true, model: cfg.model, out: outPath, bytes: buf.length, elapsedMs: Date.now() - t0, usage: j.usage || null };
  log("完成: " + outPath + " (" + (buf.length / 1024).toFixed(0) + "KB, " + ((Date.now() - t0) / 1000).toFixed(1) + "s)");
  console.log("META " + JSON.stringify(meta));
}

main().catch(e => { console.error("[ark] 失败:", e.message); process.exit(1); });
