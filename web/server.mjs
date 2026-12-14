// 美甲试甲工作台 · 本地服务
// 前端上传两张图 → 豆包出图 → 皮肤调色 → 返回结果
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import crypto from "node:crypto";
import { spawn } from "node:child_process";

const PORT = Number(process.env.WB_PORT || 8787);
const ROOT = path.dirname(fileURLToPath(import.meta.url));
const JOBS = path.join(ROOT, "jobs");
const SCRIPTS = path.join(ROOT, "..", "scripts");
// Python 解释器：优先环境变量 PYTHON_BIN，其次 PATH 里的 python / python3
const PY = process.env.PYTHON_BIN || (process.platform === "win32" ? "python" : "python3");
const NODE = process.execPath;

fs.mkdirSync(JOBS, { recursive: true });

const jobs = new Map();

// 读取配置：有即梦（火山方舟）Key 就用 API，没有才退回豆包网页自动化
const CONFIG_FILE = path.join(ROOT, "..", "config.json");
function loadConfig() {
  let cfg = {};
  if (fs.existsSync(CONFIG_FILE)) {
    try { cfg = JSON.parse(fs.readFileSync(CONFIG_FILE, "utf8")); } catch {}
  }
  const ark = cfg.ark || {};
  return {
    raw: cfg,
    arkKey: process.env.ARK_API_KEY || ark.apiKey || "",
    arkModel: process.env.ARK_MODEL || ark.model || "doubao-seedream-4-0-250828",
    ark: {
      apiKey: process.env.ARK_API_KEY || ark.apiKey || "",
      visionModel: process.env.ARK_VISION_MODEL || ark.visionModel || "",
    },
  };
}

function send(res, code, body, type = "application/json") {
  res.writeHead(code, { "Content-Type": type, "Cache-Control": "no-store", "Access-Control-Allow-Origin": "*" });
  res.end(body);
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let size = 0;
    req.on("data", c => { size += c.length; if (size > 40 * 1024 * 1024) reject(new Error("too large")); chunks.push(c); });
    req.on("end", () => resolve(Buffer.concat(chunks)));
    req.on("error", reject);
  });
}

function saveDataUrl(dataUrl, file) {
  const m = /^data:image\/(png|jpe?g|webp);base64,(.+)$/i.exec(dataUrl || "");
  if (!m) throw new Error("图片格式不对");
  fs.writeFileSync(file, Buffer.from(m[2], "base64"));
}

function run(cmd, args, logFile, extraEnv = null) {
  return new Promise((resolve, reject) => {
    const env = extraEnv ? { ...process.env, ...extraEnv } : process.env;
    const p = spawn(cmd, args, { cwd: SCRIPTS, env });
    let out = "";
    const log = s => { out += s; if (logFile) fs.appendFileSync(logFile, s); };
    p.stdout.on("data", d => log(d.toString()));
    p.stderr.on("data", d => log(d.toString()));
    p.on("close", code => code === 0 ? resolve(out) : reject(new Error("命令失败(" + code + "): " + out.slice(-400))));
    p.on("error", reject);
  });
}

async function pipeline(id, handFile, refFile, prompt, opts = {}) {
  const dir = path.join(JOBS, id);
  const logFile = path.join(dir, "log.txt");
  const genFile = path.join(dir, "gen.png");
  const finalFile = path.join(dir, "final.png");
  const promptFile = path.join(dir, "prompt.txt");
  fs.writeFileSync(promptFile, prompt);

  const set = (state, msg) => { const j = jobs.get(id); if (j) { j.state = state; j.msg = msg; j.updated = Date.now(); } };

  try {
    const cfg = loadConfig();
    const mpEnv = { PYTHONPATH: path.join(ROOT, "..", "pylibs_mp"), GLOG_minloglevel: "2" };
    let engine = "ark";
    const aspect = Number(opts.aspect || 1.6);
    const holeMode = opts.mode !== "direct";   // 首页=直出；手动页=挖洞合成

    // 直出模式：用 prompts/direct.txt，不受界面影响
    if (!holeMode) {
      const dp = path.join(ROOT, "..", "prompts", "direct.txt");
      if (fs.existsSync(dp)) fs.writeFileSync(promptFile, fs.readFileSync(dp, "utf8").trim());
    }

    // 挖洞：模型只能在洞里画，长度由洞决定
    let genInput = handFile;
    let holeFile = null;
    if (holeMode) {
      set("generating", "正在定位指甲…");
      holeFile = path.join(dir, "hole.png");
      try {
        await run(PY, [path.join(SCRIPTS, "punch_holes_ext.py"), handFile, holeFile, String(aspect), "1.05"], logFile, mpEnv);
      } catch (e) {
        holeFile = null;   // 检测不到手，退回直出
      }
      if (holeFile && fs.existsSync(holeFile)) genInput = holeFile;
      else { holeFile = null; set("generating", "没检测到手，改用直出…"); }
    }

    if (cfg.arkKey) {
      set("generating", holeFile ? "正在生成（约 15~30 秒）" : "正在生成（约 15 秒）");
      if (holeFile) {
        // 三图：完整手 + 挖洞图 + 参考
        await run(NODE, [path.join(SCRIPTS, "gen_hole_ref3.mjs"), handFile, holeFile, refFile, dir], logFile, mpEnv);
        await run(PY, ["-c", `import shutil;shutil.copyfile(r"${path.join(dir, "gen3.png")}", r"${genFile}")`], logFile);
      } else {
        await run(NODE, [path.join(SCRIPTS, "gen_ark.mjs"), genInput, refFile, promptFile, genFile, "180"], logFile, mpEnv);
      }
    } else {
      throw new Error("没有配置火山方舟 API Key：请把 config.example.json 复制成 config.json，填上 ark.apiKey");
    }

    const ok = fs.existsSync(genFile) && fs.statSync(genFile).size > 1000;
    if (!ok) throw new Error("生成失败");

    if (holeFile) {
      // 引导滤波：只把洞内像素贴回原图，洞外保持原样
      set("composing", "正在贴回甲面…");
      await run(PY, [path.join(SCRIPTS, "composite_guided.py"), handFile, genFile, holeFile, finalFile], logFile, mpEnv);
      if (!fs.existsSync(finalFile)) throw new Error("合成失败");
      set("done", "完成（只改指甲，手和背景原样）");
    } else {
      // 直出：调肤色 → 纹理回填 → 成品
      await run(PY, ["-c",
        `from PIL import Image;Image.open(r"${genFile}").convert("RGB").save(r"${path.join(dir, "gen_rgb.png")}")`], logFile);
      const genRgb = path.join(dir, "gen_rgb.png");

      set("colormatching", "正在还原肤色…");
      const cmOut = path.join(dir, "cm.png");
      let step = genRgb;
      try {
        const out = await run(PY, [path.join(SCRIPTS, "colormatch.py"),
          "--orig", handFile, "--gen", genRgb, "--out", cmOut], logFile);
        if (fs.existsSync(cmOut)) step = cmOut;
        const m = /ΔL\s*(-?[\d.]+)[\s\S]*?ΔS\s*(-?[\d.]+)/.exec(out || "");
        if (m) { const j = jobs.get(id); if (j) j.colormatch = { dL: +m[1], dS: +m[2] }; }
      } catch (e) { /* 调色失败就跳过 */ }

      set("colormatching", "正在回填皮肤纹理…");
      const txOut = path.join(dir, "tx.png");
      try {
        await run(PY, [path.join(SCRIPTS, "restore_texture.py"),
          "--orig", handFile, "--gen", step, "--out", txOut], logFile);
        if (fs.existsSync(txOut)) step = txOut;
      } catch (e) { /* 回填失败就跳过 */ }

      fs.copyFileSync(step, finalFile);
      set("done", "完成（直出 + 还原肤色 + 回填纹理）");
    }
    const j = jobs.get(id); if (j) { j.engine = engine; j.composed = !!holeFile; j.done = Date.now(); }
  } catch (e) {
    set("error", e.message);
  }
}

// 真实模式：人工遮罩 → 挖洞 → 生成 → 只贴遮罩内
async function pipelineManual(id, handFile, refFile, maskFile, dir, opts = {}) {
  const logFile = path.join(dir, "log.txt");
  const holeFile = path.join(dir, "hole.png");
  const finalFile = path.join(dir, "final.png");
  const set = (state, msg) => { const j = jobs.get(id); if (j) { j.state = state; j.msg = msg; j.updated = Date.now(); } };

  try {
    set("generating", "正在按你的标注挖洞…");
    const K = Number(opts.k || 0);
    if (Array.isArray(opts.nails) && opts.nails.length && K > 0) {
      const np = path.join(dir, "nails.json");
      fs.writeFileSync(np, JSON.stringify(opts.nails));
      await run(PY, [path.join(SCRIPTS, "nails_to_hole.py"), handFile, np, holeFile, String(K), "2"], logFile);
    } else {
      await run(PY, [path.join(SCRIPTS, "mask_to_hole.py"), handFile, maskFile, holeFile, "2", String(K)], logFile);
    }

    set("generating", "正在生成（约 15~30 秒）");
    // 三图：完整手 + 你标注出的洞 + 参考。有完整手模型才知道每片甲该怎么装饰
    await run(NODE, [path.join(SCRIPTS, "gen_hole_ref3.mjs"), handFile, holeFile, refFile, dir], logFile);

    const genFile = path.join(dir, "gen3.png");
    if (!fs.existsSync(genFile)) throw new Error("生成失败");

    set("colormatching", "正在按你的标注贴回甲面…");
    await run(PY, [path.join(SCRIPTS, "composite_guided.py"), handFile, genFile, maskFile, finalFile], logFile);
    if (!fs.existsSync(finalFile)) throw new Error("合成失败");

    set("done", "完成（真实模式：只贴你标注的甲面）");
    const j = jobs.get(id); if (j) { j.composed = true; j.mode = "manual"; j.done = Date.now(); }
  } catch (e) {
    set("error", e.message);
  }
}

const server = http.createServer(async (req, res) => {  const u = new URL(req.url, "http://x");
  try {
    // PWA：主屏幕图标与清单
    if (req.method === "GET" && u.pathname === "/sw.js") {
      const f = path.join(ROOT, "sw.js");
      return send(res, 200, fs.readFileSync(f), "application/javascript; charset=utf-8");
    }
    if (req.method === "GET" && u.pathname === "/manifest.webmanifest") {
      const f = path.join(ROOT, "manifest.webmanifest");
      return send(res, 200, fs.readFileSync(f), "application/manifest+json; charset=utf-8");
    }
    if (req.method === "GET" && /^\/(icon-192|icon-512|apple-touch-icon)\.png$/.test(u.pathname)) {
      const f = path.join(ROOT, u.pathname.slice(1));
      if (!fs.existsSync(f)) return send(res, 404, "no icon");
      return send(res, 200, fs.readFileSync(f), "image/png");
    }

    // 第一页 = 手动点选；第二页 = 自动出图（直出）
    if (req.method === "GET" && (u.pathname === "/" || u.pathname === "/manual" || u.pathname === "/index.html")) {
      const html = fs.readFileSync(path.join(ROOT, "manual.html"));
      return send(res, 200, html, "text/html; charset=utf-8");
    }

    if (req.method === "GET" && (u.pathname === "/direct" || u.pathname === "/auto")) {
      const html = fs.readFileSync(path.join(ROOT, "index.html"));
      return send(res, 200, html, "text/html; charset=utf-8");
    }

    if (u.pathname === "/api/sample-ref") {
      const f = path.join(ROOT, "..", "testset", "ref_03_dot_bow.jpg");
      if (!fs.existsSync(f)) return send(res, 404, "no sample");
      return send(res, 200, fs.readFileSync(f), "image/jpeg");
    }

    if (u.pathname === "/api/sample") {
      const f = path.join(ROOT, "..", "testset", "cust_03_wall.jpg");
      if (!fs.existsSync(f)) return send(res, 404, "no sample");
      return send(res, 200, fs.readFileSync(f), "image/jpeg");
    }

    if (req.method === "GET" && u.pathname === "/legacy") {
      const html = fs.readFileSync(path.join(ROOT, "legacy.html"));
      return send(res, 200, html, "text/html; charset=utf-8");
    }

    // 手动点选：保存手照 + 遮罩，作为分割模型的训练数据
    if (req.method === "POST" && u.pathname === "/api/label") {
      const body = JSON.parse((await readBody(req)).toString("utf8") || "{}");
      if (!body.hand || !body.mask) return send(res, 400, JSON.stringify({ ok: false, error: "缺少数据" }));

      const stamp = new Date();
      const pad = n => String(n).padStart(2, "0");
      const name = `h${stamp.getFullYear()}${pad(stamp.getMonth() + 1)}${pad(stamp.getDate())}_${pad(stamp.getHours())}${pad(stamp.getMinutes())}${pad(stamp.getSeconds())}`;

      const RAW = path.join(ROOT, "..", "dataset", "raw");
      const LAB = path.join(ROOT, "..", "dataset", "labels");
      fs.mkdirSync(RAW, { recursive: true });
      fs.mkdirSync(LAB, { recursive: true });

      const dec = d => Buffer.from(d.replace(/^data:image\/\w+;base64,/, ""), "base64");
      const handP = path.join(RAW, name + ".jpg");
      const maskP = path.join(LAB, name + ".png");
      fs.writeFileSync(handP, dec(body.hand));
      fs.writeFileSync(maskP, dec(body.mask));

      if (body.n) fs.writeFileSync(path.join(LAB, name + ".txt"), String(body.n), "utf8");

      return send(res, 200, JSON.stringify({ ok: true, name, hand: handP, mask: maskP }), "application/json");
    }

    // 参考图自动分类：有视觉模型就用模型，否则退回本地特征
    if (req.method === "POST" && u.pathname === "/api/classify") {
      const body = JSON.parse((await readBody(req)).toString("utf8") || "{}");
      if (!body.ref) return send(res, 400, JSON.stringify({ ok: false, error: "缺少款式图" }));
      const id = crypto.randomBytes(5).toString("hex");
      const dir = path.join(JOBS, "_cls_" + id);
      fs.mkdirSync(dir, { recursive: true });
      const f = path.join(dir, "ref.jpg");
      saveDataUrl(body.ref, f);

      const cfg = loadConfig();
      const vision = cfg.ark && cfg.ark.visionModel;
      if (vision) {
        try {
          const out = await run(NODE, [path.join(SCRIPTS, "classify_vision.mjs"), f, String(vision)], path.join(dir, "log.txt"));
          const line = out.trim().split("\n").filter(l => l.trim().startsWith("{")).pop() || "{}";
          return send(res, 200, line, "application/json");
        } catch (e) {
          // 落到本地兜底
        }
      }
      try {
        const out = await run(PY, [path.join(SCRIPTS, "auto_classify.py"), f], path.join(dir, "log.txt"));
        const line = out.trim().split("\n").filter(l => l.trim().startsWith("{")).pop() || "{}";
        const json = JSON.parse(line);
        json.vision = false;
        json.note = vision ? "视觉模型调用失败，已用本地特征" : "未配置视觉模型（config.ark.visionModel）";
        return send(res, 200, JSON.stringify(json), "application/json");
      } catch (e) {
        return send(res, 200, JSON.stringify({ ok: false, error: String(e.message || e), vision: false }), "application/json");
      }
    }

    // 手动点选 → 估算指甲位置/大小（MediaPipe）
    if (req.method === "POST" && u.pathname === "/api/estimate") {
      const body = JSON.parse((await readBody(req)).toString("utf8") || "{}");
      if (!body.hand) return send(res, 400, JSON.stringify({ ok: false, error: "缺少图片" }));
      const id = crypto.randomBytes(5).toString("hex");
      const dir = path.join(JOBS, "_est_" + id);
      fs.mkdirSync(dir, { recursive: true });
      const f = path.join(dir, "hand.png");
      saveDataUrl(body.hand, f);
      try {
        const out = await run(PY, [path.join(SCRIPTS, "estimate_nails.py"), f], path.join(dir, "log.txt"));
        const line = out.trim().split("\n").filter(l => l.trim().startsWith("{")).pop() || "{}";
        const json = JSON.parse(line);
        return send(res, 200, JSON.stringify(json), "application/json");
      } catch (e) {
        return send(res, 200, JSON.stringify({ ok: false, error: String(e.message || e) }), "application/json");
      }
    }

    // 手动点选 → 用人工遮罩挖洞 → 生成 → 只贴遮罩内（真实模式）
    if (req.method === "POST" && u.pathname === "/api/generate-manual") {
      const body = JSON.parse((await readBody(req)).toString("utf8") || "{}");
      if (!body.hand || !body.ref || !body.mask) {
        return send(res, 400, JSON.stringify({ ok: false, error: "缺少手照/款式/遮罩" }));
      }
      const id = crypto.randomBytes(6).toString("hex");
      const dir = path.join(JOBS, id);
      fs.mkdirSync(dir, { recursive: true });
      const handFile = path.join(dir, "hand.jpg");
      const refFile = path.join(dir, "ref.jpg");
      const maskFile = path.join(dir, "mask.png");
      saveDataUrl(body.hand, handFile);
      saveDataUrl(body.ref, refFile);
      saveDataUrl(body.mask, maskFile);
      jobs.set(id, { state: "queued", msg: "排队中", created: Date.now() });
      pipelineManual(id, handFile, refFile, maskFile, dir, { k: body.k, nails: body.nails });
      return send(res, 200, JSON.stringify({ ok: true, id }));
    }

    if (req.method === "POST" && u.pathname === "/api/generate") {
      const body = JSON.parse((await readBody(req)).toString("utf8") || "{}");
      if (!body.hand || !body.ref) return send(res, 400, JSON.stringify({ ok: false, error: "缺少图片" }));
      const id = crypto.randomBytes(6).toString("hex");
      const dir = path.join(JOBS, id);
      fs.mkdirSync(dir, { recursive: true });
      const handFile = path.join(dir, "hand.jpg");
      const refFile = path.join(dir, "ref.jpg");
      saveDataUrl(body.hand, handFile);
      saveDataUrl(body.ref, refFile);
      const prompt = (body.prompt || "").trim();
      if (!prompt) return send(res, 400, JSON.stringify({ ok: false, error: "缺少提示词" }));
      jobs.set(id, { state: "queued", msg: "排队中", created: Date.now() });
      pipeline(id, handFile, refFile, prompt, { aspect: body.aspect || 1, mode: body.mode || "direct" });
      return send(res, 200, JSON.stringify({ ok: true, id }));
    }

    // 手动模式：已有豆包出图，只做调色
    if (req.method === "POST" && u.pathname === "/api/match") {
      const body = JSON.parse((await readBody(req)).toString("utf8") || "{}");
      if (!body.hand || !body.gen) return send(res, 400, JSON.stringify({ ok: false, error: "缺少图片" }));
      const id = crypto.randomBytes(6).toString("hex");
      const dir = path.join(JOBS, id);
      fs.mkdirSync(dir, { recursive: true });
      const handFile = path.join(dir, "hand.jpg");
      const genFile = path.join(dir, "gen.png");
      const finalFile = path.join(dir, "final.png");
      saveDataUrl(body.hand, handFile);
      saveDataUrl(body.gen, genFile);
      jobs.set(id, { state: "colormatching", msg: "正在调色", created: Date.now() });
      (async () => {
        const logFile = path.join(dir, "log.txt");
        try {
          const out = await run(PY, [path.join(SCRIPTS, "colormatch.py"), "--orig", handFile, "--gen", genFile, "--out", finalFile], logFile);
          let report = null;
          try { report = JSON.parse(out.trim().split("\n").pop()); } catch {}
          const j = jobs.get(id); if (j) { j.state = "done"; j.msg = "完成"; j.report = report; j.done = Date.now(); }
        } catch (e) {
          const j = jobs.get(id); if (j) { j.state = "error"; j.msg = e.message; }
        }
      })();
      return send(res, 200, JSON.stringify({ ok: true, id }));
    }

    if (u.pathname === "/api/status") {
      const j = jobs.get(u.searchParams.get("id"));
      if (!j) return send(res, 404, JSON.stringify({ ok: false, error: "任务不存在" }));
      return send(res, 200, JSON.stringify({ ok: true, state: j.state, msg: j.msg, report: j.report || null, texture: j.texture || null, engine: j.engine || null, composed: !!j.composed, colormatch: j.colormatch || null }));
    }

    // 前端查询当前用哪个引擎
    // 真实发出去的提示词（供界面显示，避免界面与实际不一致）
    if (u.pathname === "/api/prompt") {
      const f3 = path.join(ROOT, "..", "prompts", "hole3.txt");
      const f2 = path.join(ROOT, "..", "prompts", "hole2.txt");
      const fd = path.join(ROOT, "..", "prompts", "direct.txt");
      const rd = f => fs.existsSync(f) ? fs.readFileSync(f, "utf8").trim() : "";
      return send(res, 200, JSON.stringify({ ok: true, hole3: rd(f3), hole2: rd(f2), direct: rd(fd) }), "application/json");
    }

    if (u.pathname === "/api/config") {
      const cfg = loadConfig();
      if (req.method === "POST") {
        const body = JSON.parse((await readBody(req)).toString("utf8") || "{}");
        let cur = {};
        if (fs.existsSync(CONFIG_FILE)) { try { cur = JSON.parse(fs.readFileSync(CONFIG_FILE, "utf8")); } catch {} }
        cur.ark = cur.ark || {};
        if (typeof body.apiKey === "string") cur.ark.apiKey = body.apiKey.trim();
        if (typeof body.model === "string" && body.model.trim()) cur.ark.model = body.model.trim();
        fs.writeFileSync(CONFIG_FILE, JSON.stringify(cur, null, 2), "utf8");
        const cfg2 = loadConfig();
        return send(res, 200, JSON.stringify({ ok: true, hasKey: !!cfg2.arkKey, model: cfg2.arkModel }));
      }
      return send(res, 200, JSON.stringify({
        ok: true,
        engine: cfg.arkKey ? "ark" : "doubao",
        model: cfg.arkKey ? cfg.arkModel : "豆包网页自动化",
        hasKey: !!cfg.arkKey,
      }));
    }

    if (u.pathname === "/api/img") {
      const id = u.searchParams.get("id");
      const name = u.searchParams.get("name");
      if (!/^[a-f0-9]+$/.test(id || "") || !/^(hand|ref|gen|final)\.(jpg|png)$/.test(name || "")) {
        return send(res, 400, "bad request");
      }
      const f = path.join(JOBS, id, name);
      if (!fs.existsSync(f)) return send(res, 404, "not found");
      const buf = fs.readFileSync(f);
      return send(res, 200, buf, name.endsWith(".png") ? "image/png" : "image/jpeg");
    }

    if (u.pathname === "/api/log") {
      const id = u.searchParams.get("id");
      const f = path.join(JOBS, id || "", "log.txt");
      if (!fs.existsSync(f)) return send(res, 404, "no log");
      return send(res, 200, fs.readFileSync(f, "utf8"), "text/plain; charset=utf-8");
    }

    send(res, 404, "not found");
  } catch (e) {
    send(res, 500, JSON.stringify({ ok: false, error: e.message }));
  }
});

server.listen(PORT, "0.0.0.0", () => {
  console.log(`美甲试甲工作台已启动: http://127.0.0.1:${PORT}`);
});
