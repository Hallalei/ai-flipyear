# `year-book.json` 故事字段契约

本文件是故事字段结构、视觉字数上限与资产 ID 的唯一出处；洞察挖矿、口吻与语义脱敏见 [`story-craft.md`](story-craft.md)。

**边界**：构建时传 `--digest scan-digest.json`，`scripts/build.py` 会自动补齐全部统计数、日历、Token 拆解、月色板、`en_name` / `zh_name`、`status`、`crew`、空白月文案及缺失的 `harnesses_journey` / `models_journey`（含精确会话数与月份）。下例**只列模型需要写的故事字段**；所有字段手写优先、缺省安全降级。

**字数口径**：汉字与全角标点计 `1`，ASCII 字符计 `0.5`。`build.py --check` 会自动按此口径核对超字与合法 ID。

## 最小故事 JSON 骨架

```json
{
  "schema_version": "3.0",
  "year": 2026,
  "author": { "display_name": "2026 的我" },
  "cover": {
    "title": "2026 AI 搭档年鉴",
    "subtitle": "我和 AI 并肩折腾的 209 天",
    "tagline": "一句话总结这一年和 AI 的关系（≤36字）",
    "badge": "年度总导演"
  },
  "overview": {
    "latest_night": { "story": "脱敏后的深夜小故事（≤28字）" },
    "busiest_day": { "story": "脱敏后的最狂热一天故事（≤28字）" },
    "harnesses_journey": [
      { "id": "claude-code", "role_tag": "秋冬主力重炮（≤8字）", "quip": "邮票悬停俏皮话（≤20字）" }
    ],
    "models_journey": [
      { "name": "Claude Opus 5.5", "vendor": "anthropic", "quip": "一句俏皮话（≤20字）" }
    ],
    "top_catchphrases": [
      { "phrase": "可以", "count": 1867, "quip": "最高频的放行暗号（≤20字）" }
    ],
    "model_migration": { "persona": "模型迁徙家（≤8字）", "verdict": "模型迁移判词（≤24字）" }
  },
  "insights": {
    "archetype": {
      "name": "多模型幕僚总导演",
      "english_tag": "THE MULTI-AGENT CONDUCTOR",
      "summary": "2 句话精准画像（≤70字）",
      "traits": ["标签1", "标签2", "标签3", "标签4"]
    },
    "fun_facts": [
      { "icon": "flame", "title": "短标题（≤8字）", "value": "亮眼短值（≤12字）", "detail": "趣味解读（≤32字）" }
    ],
    "tool_awards": [
      { "award": "年度最抗造苦力（≤8字）", "winner": "Claude Code", "harness_id": "claude-code", "reason": "俏皮颁奖词（≤22字）" }
    ],
    "model_awards": [
      { "award": "Token 吞金兽（≤8字）", "winner": "Claude Opus 5.5", "vendor": "anthropic", "reason": "颁奖词（≤16字）" }
    ],
    "evolution_quote": "一句话对比年初与年末的进化弧线（≤56字）",
    "evolution": {
      "before": { "tag": "MARCH · 年初的我", "title": "一问一答使用者（≤10字）", "quote": "年初典型短句（≤18字）", "points": ["习惯1（≤20字）", "习惯2", "习惯3"] },
      "after": { "tag": "DECEMBER · 年末的我", "title": "写简报的总导演（≤10字）", "quote": "年末典型短句（≤18字）", "points": ["习惯1（≤20字）", "习惯2", "习惯3"] },
      "shifts": [{ "label": "日均指令", "before": "14 句", "after": "167 句" }]
    },
    "creations": [
      { "month": 3, "icon": "terminal", "title": "逆向 CLI 工具链（≤8字）", "detail": "一句战果（≤20字）" }
    ],
    "conversions": [
      { "icon": "book", "value": "709 亿 Tokens（≤10字）", "equals": "≈ 把《三体》全集读 8 万遍（≤18字）", "note": "换算口径（≤14字）" }
    ],
    "year_keywords": ["词1", "词2", "词3", "词4", "词5"],
    "top_skills": [
      { "name": "release", "sessions": 281, "tag": "一句话提交、打包、发布（≤14字）" },
      { "name": "auto-deploy", "sessions": 210, "tag": "通用能力说明（≤14字）" }
    ],
    "voice": {
      "title": "「都按你的推荐来」派总导演（≤16字）",
      "summary": "两三句串起开工、推进、收尾的指挥节奏（≤64字）",
      "codes": [
        { "phrase": "说中文", "count": 50, "meaning": "母语主权（≤6字）", "quip": "画面感调侃（≤18字）", "icon": "book" }
      ]
    }
  },
  "months": [
    {
      "month": 3,
      "theme_title": "4–8字月度主题",
      "mood_tag": "2–4字状态章",
      "top_three": [
        { "title": "动词开头说清做成什么（≤16字）", "detail": "一行战果副注：数字、反差或细节（≤30字）" }
      ],
      "notes": [
        { "icon": "spark", "label": "微发现标题（≤8字）", "value": "短值（≤10字）", "detail": "一句话说明（≤16字）" }
      ],
      "highlight_card": {
        "headline": "右页高光标题（≤16字）",
        "body": "右页手账短叙事（≤68字）",
        "stat_label": "本月最高产",
        "stat_value": "3.13 · 57 句",
        "stamp": "SPRING LAUNCH"
      },
      "stickers": ["rocket", "coffee", "terminal"]
    }
  ]
}
```

## 字段版面与条数上限

| 字段 | 版面位置 | 数量与规则 |
| :--- | :--- | :--- |
| `overview.harnesses_journey` | 「工作台集邮册」左页 | `id` 直接沿用 `scan-digest.json` 里的 `harnesses_breakdown[].id`（无需另查图标清单）；脚本按 `id` 自动补齐数字并追加漏写工具；`tier` 省略时由模板按指令占比分档 |
| `overview.models_journey` | 「模型图鉴」右页 | 最多 20 行，`name` 与 `vendor` 直接沿用 `scan-digest.json` 里的 `models_breakdown[]`；整段省略时自动补齐；`level` 省略时按会话数自动分档 |
| `overview.token_breakdown.equiv` | 「算力收发回执」底部换算条（默认留空） | **默认不填**，由模板按真实纯产出自动精准换算《三体》/长篇小说/《小王子》/手写长信，避免手算丢零；仅当确需换算成《红楼梦》等其他作品时手写 `{text, note}` 并核对数量级 |
| `overview.model_migration` | 「模型图鉴」右页「模型迁移」 | 只写 `persona`（人设章）与 `verdict`（判词），均可省略；月度领跑、迁移/升代/回迁标记与默认人设判词由 `build.py --digest` 从月度模型数据算好（无模型记录时按工作台迁移） |
| `insights.top_skills` | 「算力水位」右页（前 3 麻绳木夹牛皮吊牌 + 第 4–8 借阅卡）与长图 | 最多 8 条，按 `sessions` 降序；`name` 直接沿用 `scan-digest.json` 的原始技能名，不需填 `icon`；`tag` 写法见 [`story-craft.md`](story-craft.md) |
| `insights.voice` | 「我的指挥暗号」整页与长图 | `codes` 最多 6 条；提炼方法见 [`story-craft.md`](story-craft.md) |
| `insights.creations` | 「年度造物清单」左页 | 6–9 张剪贴卡，按 `month` 升序 |
| `insights.evolution` / `conversions` | 「协作进化弧线」右页 | `points` 各 3 条、`shifts` 最多 3 条（`before`+`after` ≤18 字）；`conversions` 最多 6 格 |
| `insights.tool_awards` / `model_awards` | 「颁奖礼」（前 6 条）/「模型图鉴」底部（前 3 条） | `harness_id` / `vendor` 决定真实品牌图标，省略时按 `winner` 推断 |
| `months[]` | 1–12 月跨页 | 只写活跃月即可，空白月与默认色板/英文月名由 `build.py --digest` 补齐；`top_three` 写 3 条、`notes` 写 1–2 条、`stickers` 选 2–3 个 |

## 内置贴纸与图标 ID

- **`stickers`（16 款白边刀模贴纸）**：`coffee`、`moon`、`rocket`、`bug`、`terminal`、`spark`、`chip`、`gamepad`、`dog`、`book`、`gear`、`crown`、`cat`、`lightning`、`palette`、`film`。
- **`icon`（用于 `notes`、`creations`、`conversions`、`fun_facts`、`voice.codes`）**：支持以上 16 款，外加 `flame`、`sparkle`、`trophy`。
