// 用豆包视觉理解给参考图分类：拆成 底色 / 装饰 / 材质 三个维度
// 用法: node classify_vision.mjs <图片> <modelId>
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const BASE = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const CONFIG = path.join(BASE, "config.json");

const [imgPath, modelArg] = process.argv.slice(2);
if (!imgPath) { console.error("usage: node classify_vision.mjs <image> <model>"); process.exit(2); }

const cfg = JSON.parse(fs.readFileSync(CONFIG, "utf8"));
const ark = cfg.ark || {};
const key = process.env.ARK_API_KEY || ark.apiKey;
const baseUrl = process.env.ARK_BASE_URL || ark.baseUrl || "https://ark.cn-beijing.volces.com/api/v3";
const model = modelArg || ark.visionModel;
if (!key || !model) { console.log(JSON.stringify({ ok: false, error: "缺少 apiKey 或 visionModel" })); process.exit(0); }

const b = fs.readFileSync(imgPath);
const mime = /\.png$/i.test(imgPath) ? "image/png" : "image/jpeg";
const dataUrl = `data:${mime};base64,${b.toString("base64")}`;

const prompt = `你是美甲款式分类器。看这张美甲参考图，只输出一个 JSON，不要解释、不要 markdown。

分别判断三件事：

1) base —— 甲面的底色与工艺，只能选一个：
   solid    单一颜色、不透明
   jelly    半透明、能透出甲床的粉，或裸透色
   gradient 同一片甲上有颜色深浅/色相渐变
   marble   多种颜色不规则云雾状交融
   french   甲尖有一条明显的对比色边（微笑线）
   cateye   有明确的一条会移动的猫眼光带（不是普通反光）
   chrome   整片像镜子/金属，能映出环境
   glitter  表面是密集颗粒亮片
   handpaint 有手绘图案（线条、花朵、涂鸦）

2) decor —— 甲面上有没有附加的装饰物，只能选一个：
   none  没有装饰
   drill 贴钻、珍珠、金属片等小颗粒装饰
   art3d 立体装饰（雪花、蝴蝶结、立体花朵等有厚度的物件）

3) finish —— 表面光泽，只能选一个：
   gloss 亮面（能看到集中的镜面高光或白色亮条）
   matte 磨砂（没有镜面高光，反光柔和散开）

注意：不要一看到反光就判 cateye，普通亮面高光不算猫眼。不确定时 base 选 jelly 或 solid。

输出格式（严格 JSON）：
{"base":"...","decor":"...","finish":"...","confidence":0.0到1.0,"reason":"不超过20字"}`;

(async () => {
  try {
    const r = await fetch(baseUrl + "/chat/completions", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: "Bearer " + key },
      body: JSON.stringify({
        model,
        messages: [{ role: "user", content: [
          { type: "image_url", image_url: { url: dataUrl } },
          { type: "text", text: prompt },
        ]}],
        max_tokens: 200,
        temperature: 0,
      }),
    });
    const txt = await r.text();
    if (!r.ok) { console.log(JSON.stringify({ ok: false, error: "接口 " + r.status + ": " + txt.slice(0, 200) })); return; }
    const j = JSON.parse(txt);
    const content = j.choices?.[0]?.message?.content || "";
    const m = content.match(/\{[\s\S]*\}/);
    if (!m) { console.log(JSON.stringify({ ok: false, error: "模型没返回 JSON: " + content.slice(0, 120) })); return; }
    const p = JSON.parse(m[0]);
    const BASES = ["solid","jelly","gradient","marble","french","cateye","chrome","glitter","handpaint"];
    const DECORS = ["none","drill","art3d"];
    if (!BASES.includes(p.base)) p.base = "jelly";
    if (!DECORS.includes(p.decor)) p.decor = "none";
    if (!["gloss","matte"].includes(p.finish)) p.finish = "gloss";
    console.log(JSON.stringify({ ok: true, vision: true, type: p.base, decor: p.decor, finish: p.finish,
      confidence: p.confidence ?? null, reason: p.reason || "" }));
  } catch (e) {
    console.log(JSON.stringify({ ok: false, error: String(e.message || e) }));
  }
})();
