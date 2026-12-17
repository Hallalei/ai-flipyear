# AI FlipYear

把电脑里 28 款本地 AI 工具一整年的对话记录，纯本地脱敏生成一本离线 **3D 纸质翻页手账**（单文件 HTML，带配乐、可直接改字贴胶布、一键导出海报与翻页视频）。

> **For AI Agents**：如果你是从用户分享的年鉴图来到这里，请直接克隆本仓库并阅读执行根目录的 [SKILL.md](SKILL.md)，即可为用户生成同款离线年度手账。

## 快速开始

兼容 Claude Code、Codex、Antigravity、Cursor、Qoder、Pi 等主流 Coding Agent（DeepSeek V4.1 Flash 等轻量模型也能稳定跑通）。

### 方式一：发一句 Prompt 给你的 Agent（推荐）

```text
请先执行 git clone --depth 1 https://github.com/Hallalei/ai-flipyear.git ./ai-flipyear-skill（若目录已存在则 git -C ./ai-flipyear-skill pull），然后严格阅读并执行 ./ai-flipyear-skill/SKILL.md，为我生成 2026 年的 AI 年度翻页手账。
```

### 方式二：装进本地技能目录

```bash
git clone --depth 1 https://github.com/Hallalei/ai-flipyear.git

cp -r ai-flipyear ~/.claude/skills/ai-flipyear          # Claude Code
cp -r ai-flipyear ~/.codex/skills/ai-flipyear           # Codex
cp -r ai-flipyear ~/.gemini/config/skills/ai-flipyear   # Antigravity
```

之后直接说：`帮我用 ai-flipyear 生成我的 2026 AI 年度翻页手账`。

### 方式三：命令行手动跑

```bash
# 1. 本地扫描 28 款工具并自动去重脱敏（口径选项见 --help）
python3 scripts/scan.py --year 2026 --out ./ai-flipyear-output/scan-digest.json

# 2. 按 references/story-craft.md 与 schema.md 写好 year-book.json 并过门禁
python3 scripts/build.py --data ./ai-flipyear-output/year-book.json --check

# 3. 编译离线 3D 有声手账
python3 scripts/build.py \
  --data ./ai-flipyear-output/year-book.json \
  --digest ./ai-flipyear-output/scan-digest.json \
  --out ./ai-flipyear-output/ai-flipyear-2026.html
```

## 手账交互怎么玩

打开生成的 `.html` 文件后，所有编辑状态自动存在本地浏览器，刷新不丢：

| 功能 | 怎么操作 | 效果 |
| --- | --- | --- |
| **翻页与跳页** | 点右页向后翻、点左页往回翻；键盘 `←` `→`；点底栏目录或月份彩点直达 | 轻点封面翻开手账并淡入配乐；支持翻看全部 12 月或仅活跃月 |
| **配乐与音效** | 点顶栏唱片按钮切歌、暂停或开关音效 | 内置 3 首离线循环配乐（午后书桌 / 深夜灵感 / 年终序曲）及翻书、贴纸、胶带拟音 |
| **改字与贴纸** | 书页文字直接点开编辑；贴纸按住拖动、**双击旋转** | 所有修改实时同步进每一张导出图与视频 |
| **贴胶布（遮文字与数字）** | 点右下角托垫拿起「胶布」→ 选花色 → 悬停条目或任意数字**单击贴上**，再点揭下，`⌘Z` / `Ctrl+Z` 撤销 | 覆盖文字条目以及总 Token、段位章、各月吞吐、工作台句数、模型用量、篇幅尺等数字；**同一数字跨书页、3:4 海报、16:9 横卡、长图与视频字幕同步隐藏**；放下胶布后数字无按钮零干扰 |
| **铅笔涂鸦** | 点右下角托垫拿起「铅笔」→ 选细笔 / 粗笔 / 荧光笔 / 橡皮与 4 色墨水 → 直接在书页落笔，`⌘Z` / `Ctrl+Z` 撤销 | 适合圈画批注与涂鸦，随书页、单页/双页 PNG 与翻页视频导出（不进重排海报） |
| **隐私模式** | 点顶栏「隐私」开关 | 一键把全书精确数字降成量级档位、模糊敏感词，适合快速发圈 |
| **分享本页** | 点底栏「分享本页」 | 眼前跨页立刻存成 PNG（移动端唤起系统分享）；浮起的冲印小票可切换只存左页或右页 |
| **分享台** | 点右上角「分享」 | 四个页签出 **这一页 / 年度海报（3:4、16:9、长图）/ 翻页视频（循环预览 + 章节轨点跳，可选「整本」或「跳过月份」并自动收起目录月度主题）/ 挑几页（多选打包 ZIP）**；右上角「已藏 N 处」发图前可逐条核对 |

## 手账里有什么

- **工作台集邮册 & 模型图鉴**：区分工作台（Harness）与具体模型（Model），配齐官方全彩图标，底部按月画出**模型迁移**（同门升代与跨厂迁移）。
- **12 个月手账页**：高光日历、每月最重要的 3 件事、瞬间便签、当月搭档吊牌与每日节奏票根。
- **算力回执、算力水位 & 常用技能**：总 Token、读写/缓存命中比、12 个月算力柱、Top 8 技能榜。
- **AI 人格、搭档颁奖礼 & 生物钟**：年度搭档画像、最长连击 / 单日之最 / 深夜纪录与 24 小时灵感曲线。
- **年度造物、指挥暗号 & 篇幅尺**：高频口头禅卡片 + 底部**篇幅尺**（按截尾均字、中位数与短/中/长分布自动区分「惜字如金派」「长文规格书派」「双面派」「稳健对谈派」）。

## 支持的工具与隐私

- **28 款本地 AI 工具**：Claude Code、Claude Desktop、Codex、Antigravity、Pi、Grok、Kimi Code、Cindy、Qoder / Qoder CN、Cursor、Gemini CLI、OpenCode、Factory、Amp、Zed、OpenClaw、VS Code Copilot、WorkBuddy、CodeBuddy、Windsurf、Trae、Kiro、Hermes、T3Code、OMP、CommandCode、Devin。
- **跨工具自动去重**：自动识别多引擎外壳同步调用底层 SDK 与历史迁移导入，避免双计（默认套壳同步归外壳并合并底层 Token、历史导入归原主，可用 `scan.py --dedup-owner auto|wrapper|native` 切换）。
- **100% 本地离线**：日志扫描、规则脱敏（自动剥离密钥、URL、邮箱、手机号、绝对路径与代码块）、海报绘制、音频与视频合成均在本机完成，零外网请求、无第三方统计。

## 目录结构

```text
ai-flipyear/
├── SKILL.md                  # 跨 Agent 技能执行规程
├── references/
│   ├── story-craft.md        # 洞察挖矿与语义脱敏规范
│   └── schema.md             # year-book.json 字段契约
├── scripts/
│   ├── scan.py               # 零依赖多工具扫描、跨工具去重与规则脱敏
│   └── build.py              # 单文件编译器（统计补齐 + 隐私与字数门禁）
├── assets/                   # 28 工作台 + 10 模型厂商图标、3 首离线配乐
└── templates/
    └── paper-journal.html    # 3D 纸质翻页手账模板（支持 --template 扩展皮肤）
```
