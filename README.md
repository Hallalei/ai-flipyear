# AI FlipYear · 跨工具 AI 年度翻页手账 Skill

> 把散落在电脑里一整年的 AI 对话记录，本地脱敏生成一本精致、拟物、可直接发朋友圈 / 小红书 / X 的 **3D 纸质月历年鉴**。
>
> **For AI Agents**：如果你是从用户分享的年鉴图来到这里，请直接克隆本仓库并严格阅读执行根目录的 [SKILL.md](SKILL.md)，即可为用户生成同款离线 3D 年度翻页手账。

## 为什么做它？

- **跨工具全聚合（28 款主流 AI 工作台 × 全模型层）**：自动探测本机 **Claude Code、Claude Desktop、Codex、Antigravity、Pi、Grok、Kimi Code、Cindy、Qoder / Qoder CN、Cursor、Gemini CLI、OpenCode、Factory、Amp、Zed、OpenClaw、VS Code Copilot、Windsurf、Trae、Kiro** 等 28 款本地 AI 工具记录，区分「工作台（Harness）」与「具体模型（Model）」两层，内置全套真实全彩官方品牌图标。
- **精致拟物 3D 纸质手账**：纸纹质感、书脊立体折痕、真实 3D 翻页动画、每月星标「最重要的 3 件事」、迷你月历高光热力点、16 款可拖拽白边刀模贴纸、麻绳木夹牛皮吊牌技能榜与复古借阅卡。
- **三层硬脱敏，敢直接发圈**：
  1. **规则层**：零依赖本地 Python 脚本扫描，自动剥离密钥、Token、内网地址、URL、邮箱、手机号、绝对路径与代码块；
  2. **语义与门禁层**：AI 仅消费脱敏摘要转译内部代号与人名，`build.py` 内置隐私硬扫与版面字数检查，命中明文泄漏直接阻断构建；
  3. **发布前可视微调与涂鸦**：页面文字直接点开即可修改；书桌右下角牛皮纸文具托垫上常驻**贴胶布**（和纸胶带卷，支持选花色、给任意条目贴/撕小胶布，原文彻底不进渲染与导出）与**涂鸦**（铅笔支持 4 色手账墨水、细笔/粗笔/荧光笔/橡皮擦与 `⌘Z` 撤销，落笔同步进所有导出图与视频），并内置一键「隐私模式」开关。
- **Token 手账化**：封面圆章、目录首格与海报首张票展示全年 Token 总吞吐与量级徽章；「算力收发回执」拆开读入、缓存复用与亲手写出，给出读写比和书目量级换算；每月票根盖上当月 Token 邮戳。只谈量级，不折算金额。
- **常用技能与指挥暗号**：第 31 页「最常召唤的技能」（前三名麻绳木夹牛皮吊牌 + 第 4–8 名图书馆借阅登记卡，保留真实技能原名，发布前不想露出的条目可随时贴小胶布遮住），「我的指挥暗号」把高频指令提炼成协作风格画像。
- **有声手账**：内置三首 Google Lyria 4 原创配乐（午后书桌、深夜灵感、年终序曲），离线无缝循环；翻页、封面开合、快速翻阅、贴纸撕贴、胶带撕拉、盖章等 Web Audio 拟音克制温暖。轻点封面翻开手账后自然淡入，顶栏唱片随时切歌与调音。
- **一键分享（单文件零外链，全部本地 Canvas 渲染）**：
  - **分享本页**：底部翻页条一点，眼前这一跨页立刻冲印成木桌精装 PNG（触屏设备直接唤起系统分享，可存相册或发 App）；浮起的冲印小票里还能改成只要左页 / 右页，或挑更多页；
  - **分享台**：右上角「分享」打开，四种成品各只有一个规格开关和一个按钮——**这一页**（对页 / 左页 / 右页）、**年度海报**（3:4 竖版总览、16:9 横版卡片、含 Token 回执与指挥暗号的活跃月拼贴长图）、**翻页视频**（竖 / 横版，3D 翻页动画导出 MP4/WebM，配乐跟随唱片架并带翻书声）、**挑几页**（全书书架按点选顺序多选，每页一张，适合小红书多图轮播，桌面端打包成一个 ZIP）；
  - 改过的字、贴纸、小胶布、手绘涂鸦与隐私模式实时同步进每一张图和每一帧，隐私开关在分享台里只放一处。
- **轻量模型开箱即用**：排版、图标、配乐、交互与全部统计数字固化在模板和脚本里。`build.py --digest` 确定性补齐日历、Token 与搭档名单，模型只需写故事字段，DeepSeek V4.1 Flash 等轻量模型也能稳定出成品。

## 快速开始

本仓库遵循开放 Agent Skills 规范，兼容 Claude Code、Codex、Antigravity、Cursor、Qoder、Pi 等主流工具。

### 方式一：一句 Prompt 免安装体验（推荐）

直接复制下面这句话发给你的 AI Coding Agent，约 2 分钟即可在本地生成你的专属有声翻页手账：

```text
请先执行 git clone --depth 1 https://github.com/Hallalei/ai-flipyear.git ./ai-flipyear-skill（若目录已存在则 git -C ./ai-flipyear-skill pull），然后严格阅读并执行 ./ai-flipyear-skill/SKILL.md，为我生成 2026 年的 AI 年度翻页手账。
```

### 方式二：安装到本地技能目录（常驻即用）

```bash
git clone --depth 1 https://github.com/Hallalei/ai-flipyear.git

# Claude Code
cp -r ai-flipyear ~/.claude/skills/ai-flipyear

# Codex
cp -r ai-flipyear ~/.codex/skills/ai-flipyear

# Antigravity
cp -r ai-flipyear ~/.gemini/config/skills/ai-flipyear
```

安装后，在任意 AI 工具里直接说：

> 帮我用 ai-flipyear 生成我的 2026 AI 年度翻页手账

### 方式三：命令行手动运行

```bash
# 1. 本地扫描并生成脱敏摘要 JSON
python3 scripts/scan.py --year 2026 --out ./ai-flipyear-output/scan-digest.json

# 2. 按 references/story-craft.md 写洞察底稿，再按 references/schema.md 压成 year-book.json 并跑门禁自检
python3 scripts/build.py --data ./ai-flipyear-output/year-book.json --check

# 3. 注入模板与扫描摘要，生成离线 3D 有声手账
python3 scripts/build.py \
  --data ./ai-flipyear-output/year-book.json \
  --digest ./ai-flipyear-output/scan-digest.json \
  --out ./ai-flipyear-output/ai-flipyear-2026.html
```

## 目录结构

```text
ai-flipyear/
├── SKILL.md                  # 跨 Agent 技能主规程
├── README.md                 # 项目说明
├── references/
│   ├── story-craft.md        # 洞察挖矿、老友吐槽口吻与语义脱敏规范
│   └── schema.md             # year-book.json 故事字段契约与贴纸 ID
├── scripts/
│   ├── scan.py               # 零依赖 Python 3 多工具扫描与规则脱敏引擎（28 款工具）
│   └── build.py              # 单文件编译器（--digest 补齐统计 + --check 隐私与字数门禁）
├── assets/
│   ├── icons/                # 28 家工作台 + 10 家模型厂商真实官方全彩图标库
│   └── audio/                # 三首 Lyria 4 原创配乐与 manifest.json
└── templates/
    └── paper-journal.html    # 3D 纸质月历手账模板（支持 --template 扩展多皮肤）
```

## 扩展新模板

`templates/` 目录天然支持多皮肤扩展：新增 `templates/<name>.html` 并保留 `/*__AI_FLIPYEAR_DATA__*/`、`/*__AI_FLIPYEAR_ICONS__*/`、`/*__AI_FLIPYEAR_AUDIO__*/` 三个注入占位符，即可通过 `build.py --template <name>` 切换皮肤。

## 隐私声明

所有日志扫描、统计聚合、海报绘制、音频合成与视频录制均 **100% 在本机完成**，脚本零外网请求，生成的 HTML 为完全离线单文件，无任何第三方统计或 CDN 依赖。
