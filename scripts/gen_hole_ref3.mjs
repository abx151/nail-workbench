// 三张图输入：完整手 + 挖洞图 + 参考
// 用法: node gen_hole_ref3.mjs <完整手> <洞图> <参考> <输出目录>
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

// 仓库根目录 = 本文件上一级（scripts/ 的父目录），配置放在根目录
const BASE = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const cfg = JSON.parse(fs.readFileSync(path.join(BASE, "config.json"), "utf8").replace(/^\uFEFF/, ""));
const KEY = cfg.ark.apiKey;
const MODEL = process.env.ARK_MODEL || "doubao-seedream-5-5-261028";

const [handP, holeP, refP, outDir] = process.argv.slice(2);
fs.mkdirSync(outDir, { recursive: true });

const b64 = (p) => {
  const mime = /\.png$/i.test(p) ? "image/png" : "image/jpeg";
  return "data:" + mime + ";base64," + fs.readFileSync(p).toString("base64");
};

const PROMPT_FILE3 = process.env.HOLE_PROMPT_FILE || path.join(BASE, "prompts", "hole3.txt");
const prompt = fs.existsSync(PROMPT_FILE3)
  ? fs.readFileSync(PROMPT_FILE3, "utf8").trim()
  : `【图1 手部原图】
顾客本人的手，是身份依据：手指数量、长短粗细、关节、手纹、肤色、手势、拍摄角度、背景全部保持不变，不要换成参考图里模特的手。

【图2 挖洞图】
同一只手，五片指甲位置挖成了透明区。只能在这五块透明区内作画，透明区以外的像素一律不动，五块都要填满。

【图3 参考款式】
只用于美甲：提取甲型、长度、底色、渐变、亮片、饰品、光泽。不复制图3 的人物、皮肤、手指和背景。

【甲型与长度】
以图3 为准：图3 是长甲就画长、是尖甲就画尖、是方甲就画方。透明区只是位置框，按图3 的甲型比例在框内画满，不要沿用图1 原本的短甲形状。

【装饰】
图3 一片甲上有几个装饰、在甲面的什么位置（靠甲根、居中、靠甲尖）、朝哪个方向，就照原样画；图3 一共几片甲有装饰，就只画那几片。图3 没有的装饰不要加。

【质感】
像真实甲油：甲缘有自然过渡，甲面有正常光泽；不要塑料感、不要大面积白色反光。

直接输出图片。`;

const t0 = Date.now();
const r = await fetch("https://ark.cn-beijing.volces.com/api/v3/images/generations", {
  method: "POST",
  headers: { "Content-Type": "application/json", Authorization: "Bearer " + KEY },
  body: JSON.stringify({
    model: MODEL,
    prompt,
    image: [b64(handP), b64(holeP), b64(refP)],
    size: "2K",
    response_format: "url",
    watermark: false,
  }),
});
const txt = await r.text();
console.log("状态:", r.status, "耗时:", ((Date.now() - t0) / 1000).toFixed(1) + "s");
if (!r.ok) { console.log(txt.slice(0, 500)); process.exit(1); }
const j = JSON.parse(txt);
const dl = await fetch(j.data[0].url);
const out = path.join(outDir, "gen3.png");
fs.writeFileSync(out, Buffer.from(await dl.arrayBuffer()));
console.log("保存:", out);
fs.writeFileSync(path.join(outDir, "prompt3.txt"), prompt, "utf8");
