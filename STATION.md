# 做一个数据站（STATION）

> 这份文件定义「一个数据站从零到上线」的标准流程，以及对「做完」的验收定义。
> 第一个实现见本项目（农产品采购决策台），它的 `web/`、`build_demo.py`、`scripts/` 就是模板。
> 适用：行情站、统计看板、指标站等**数据驱动 + 公开可看**的站点。
> 不适用：需要登录/后端写入的业务系统；一次性页面。

---

## 0. 先定义「做完」

**一个站只有同时满足这 5 条才算做完**，否则只能叫"跑起来了"：

| # | 标准 | 怎么验 |
|---|---|---|
| 1 | 有公开可访问的地址 | 浏览器/curl 打开 200，内容正确 |
| 2 | 陌生人不问也知道这是什么 | 首屏有「这是什么 / 给谁用 / 怎么读」 |
| 3 | 数据新鲜度可见 | 页眉显示「数据截至 X · 构建于 Y」；超期有警告 |
| 4 | 口径与局限写在页面上 | 口径横幅 + 「已知局限」折叠区 |
| 5 | 单文件可离线打开 | 双击 `docs/index.html` 能看，无外链、无 CDN |

> 第 2~4 条是最容易漏的：技术上一跑通就想收工，结果别人点开看不懂，等于没做。

---

## 1. 目录约定

```
<repo>/
├── api/                 分析层（纯 Python，可单独跑）
│   └── analytics.py     核心计算，不依赖 web
├── scraper/             取数层
│   ├── db.py            表结构（唯一真源）
│   └── fetch_*.py       抓取 + 补历史
├── web/
│   ├── index.html       页面模板（开发时调 /api/*，构建时注入数据）
│   ├── themes/
│   │   └── editorial.css   统一视觉（跨站复用，别改结构只改 tokens）
│   └── vendor/          echarts.min.js + LICENSE（本地化，禁 CDN）
├── build_demo.py        构建：数据 + echarts + 主题 → 单文件
├── scripts/
│   └── screenshot_demo.py  验收截图 + console 错误收集
├── docs/                构建产物 = 发布目录（Pages 从 main /docs 起）
│   ├── index.html       单文件，2~3 MB
│   ├── .nojekyll
│   └── screenshots/
├── tests/               单元测试（至少覆盖算法边界）
├── data/*.db            gitignore，可重建
└── STATION.md           本文件
```

---

## 2. 五步流程

### 第 1 步 · 契约先定（不要先写页面）

先在纸上钉死四件事，写进 `build_demo.py` 的 payload 里：

1. **数据契约**：页面需要哪些字段（列表项、序列、参考区间、阶梯表）
2. **口径**：这个百分比/倍数到底算什么，一句话说得清
3. **用户**：谁在什么场景看它，看完会做一个什么动作
4. **去处**：只在本地看，还是要发出去

> 契约不清楚就写页面，最后一定大改。

### 第 2 步 · 取数与补历史

- 抓取脚本要**网络通道自适应**：先直连（`trust_session_env=False`），失败再退代理
- 抓取要**幂等**：以源站 id 为主键，`INSERT OR REPLACE`；已抓日期记 `fetch_log`
- 需要历史窗口的（如"往年同期"），单独写 `backfill_*.py`：**锚点取库里最新日期**，按窗口补，跳过已抓
- 建库时**去重 + 自然键唯一索引**；只删全字段相同的行，同名不同价的保留

### 第 3 步 · 分析层独立可测

`api/analytics.py` 只收 `List[Point]`，不碰 HTTP、不碰路径。这样能直接单测：

```python
adv = analyze(series, ...)          # 纯函数
ref = season_reference(series)      # 参考区间
```

**每条输出都要带"可信度/口径标记"**（如 `mode: season|hist`、`momentum_stale`），页面上原样展示，不要藏在 reason 里。

### 第 4 步 · 页面

四块必备：**首屏口径 → 说明区 → 列表 → 详情**。

- 首屏：一句话 + 3 个数字 + **口径横幅**（基准生效比例）
- 说明区：三栏（这是什么 / 给谁用 / 怎么读）+ 「已知局限」`<details>`
- 列表：搜索、分类筛选、档位筛选、排序、分批渲染
- 详情：序列图 + 参考区间（`markArea`）+ 参考线（`markLine`）+ 交互输入

**技术硬要求**：
- 图表颜色**读 CSS 变量**，换主题不改 JS
- 主题 `<link>` 必须排在基础 `<style>` **之后**
- 主题变量选择器用 `html[data-theme]`（特异性 0,1,1），否则压不过基础 `:root`

### 第 5 步 · 构建

```bash
python build_demo.py       # → docs/index.html
```

**构建自检（缺一不可，脚本里硬校验）**：

| 检查 | 为什么 |
|---|---|
| 无外链 `<script src=...>` | 离线打开会白屏 |
| 无外链 `<link rel=stylesheet>` | 离线打开会丢样式 |
| 无 CDN 域名 | 同上 |
| 内嵌 JSON 可解析 | 注入失误会导致整页空白 |
| 体积 < 3.5 MB | 超过就别塞，改懒加载 |

---

## 3. 验收：截图即证据

```bash
python scripts/screenshot_demo.py
```

至少 6 张：桌面浅色 / 桌面暗色 / 详情弹窗 / 弹窗内交互 / 移动端 / 筛选后。

**同时收集 console 错误**，有错就算不通过。

> 真事：图例写着「往年同期 P25–P75」，图上什么都没画——因为 echarts `simple` 版不含 markArea。
> **不报错、不告警，只有截图能发现。** 所以「看到截图」是验收的一部分，不是可选项。

---

## 4. 发布

### 4.1 GitHub Pages

1. 产物放 `docs/`（含 `.nojekyll`，防 Jekyll 处理 `.md`）
2. 仓库 Settings → Pages → Source: **Deploy from a branch → main / docs**
3. 也可用 API 开（用本机已存的 git 凭证）：
   ```bash
   curl -X POST -H "Authorization: Bearer <token>" \
     -H "Accept: application/vnd.github+json" \
     https://api.github.com/repos/<owner>/<repo>/pages \
     -d '{"source":{"branch":"main","path":"/docs"}}'
   ```
4. 地址：`https://<owner>.github.io/<repo>/`

### 4.2 推送（国内必看：今天实测翻转过三次）

**不要假定"直连行"或"代理行"——每次推送前先探测，两种都试。**

同一天内实测到的三种状态：

| 状态 | 直连 | 代理 |
|---|---|---|
| 早间 | ❌ `Could not connect` | ✅ 推送成功 |
| 午间 | ❌ 超时 | ✅ dry-run 通过 |
| 傍晚 | ✅ 1.1 秒通 | ❌ `schannel: failed to receive handshake` |

探测命令（用 `ls-remote`，不动远端）：

```bash
# 直连
git -c http.proxy= -c https.proxy= ls-remote --heads origin
# 走代理
git -c http.proxy=http://127.0.0.1:7890 -c https.proxy=http://127.0.0.1:7890 ls-remote --heads origin
```

哪个 exit 0 就用哪个推。**curl 与 git 的结果经常相反**（curl 直连 200 时 git 直连可能不通），所以必须分别探测，不能用一个推断另一个。

其他：
- Pages 有 **10 分钟缓存**，推完立刻看会以为失败
- 若两种都不通：切代理节点，或等几分钟（源站侧限流也会表现为握手失败）

### 4.3 git 完全不通时的备用通道：GitHub REST API

实测：**api.github.com 可达而 github.com 不可达**的情况经常出现。此时用 API 直接建提交，绕开 git 协议。

顺序（空仓库有个坑）：

1. **空仓库不能用 Git Data API** → `POST /git/blobs` 直接返回 `409 Git Repository is empty`
2. 先用 Contents API 种一个文件把分支建出来：
   `PUT /repos/{o}/{r}/contents/README.md`，body `{message, content: base64, branch:"main"}`
3. 逐个 `POST /git/blobs`（base64）→ 收集返回的 sha
4. `POST /git/trees`，带 `base_tree`（父提交的 tree sha）
5. `POST /git/commits`，带 `parents:[父提交 sha]`
6. `PATCH /git/refs/heads/main`，带 `{sha, force:true}`
7. `POST /pages` 开 Pages

注意：
- 大 body 用 curl 的 `--data-binary "@body.json"` 从文件读，别在命令行拼
- 这台机器上 **Python 的 urllib/SSL 会 `UNEXPECTED_EOF`**，用 **curl 更稳**
- 13 个文件（含 4 张截图）全程约 40 秒

### 4.4 仓库膨胀（必须提前决定）

单文件 2~3 MB，每 3 天提交一次 → **一年 240 MB**。三选一：

| 方案 | 做法 | 代价 |
|---|---|---|
| **orphan 分支 force push（推荐）** | 发布产物单独分支，每次重建一个提交 | 无历史 |
| Actions 部署 | 产物不入库，直接发 artifacts | 要写 workflow；抓数仍在本地 |
| 不处理 | — | 一年后必须收拾 |

---

## 5. 复用清单

| 直接抄（不用改） | 必须重写 |
|---|---|
| `web/themes/editorial.css` | 取数脚本（数据源各异） |
| `web/vendor/echarts.min.js` + LICENSE | 分析逻辑（业务各异） |
| `scripts/screenshot_demo.py` | 页面文案（口径各异） |
| `build_demo.py` 的骨架与自检 | 数据契约字段 |
| `docs/.nojekyll` | 分类与层级 |

---

## 6. 八个坑（踩过的，别再踩）

| # | 坑 | 表现 / 解法 |
|---|---|---|
| 1 | **echarts `simple` 版无 markArea/markLine** | 参考区间与参考线静默不渲染；用完整版 `echarts.min.js` |
| 2 | **主题 `<link>` 位置错了** | 配色生效、布局不生效的最诡异"半生效"；必须排在基础 `<style>` 之后 |
| 3 | 主题变量选择器特异性不足 | 用 `html[data-theme="light"], html[data-theme="dark"]`（0,1,1）压过 `:root`（0,1,0） |
| 4 | Python `%` 格式化 + 中文百分号 | `100%——` 触发 `ValueError`；字面 `%` 写成 `%%`，或用 f-string |
| 5 | PowerShell 5.1 读无 BOM 的 UTF-8 脚本 | 中文吞引号 → 诡异解析错误；写脚本时带 BOM |
| 6 | 代理方向因工具而异，且会**随时间翻转** | 见 4.2：同一天内直连/代理互有胜负，必须每次用 `ls-remote` 探测后再推；curl 与 git 的结论常常相反 |
| 7 | 单文件体积 × 提交频率 | 见 4.3 |
| 8 | Pages 缓存 10 分钟 | 推完等一会儿再验 |
| 9 | **主题只写了浅色 token** | combined 选择器 `html[data-theme="light"], html[data-theme="dark"]` 给的是浅色值，若不同时写一个独立的 `html[data-theme="dark"]` 块，暗色会被浅色覆盖——**表现为"点切换没反应"**，而且它会压住页面自带的 dark 块（同特异性、位置更靠后）。验收必须比对明暗两张截图的哈希 |
| 10 | **git 通道整体不可用时** | 见 4.4；api.github.com 常比 github.com 可达 |

---

## 7. 设计判决（不是坑，是结论）

1. **圆角 + 投影 + 渐变 + emoji 图标 = "AI 味"的主要来源**。用字体、字距、hairline、单一强调色建立层级。
2. **强调色只用于选中与警示，数据本身保持中性**（涨跌色除外）。
3. **工具页要"扫"，聚合页要"读"**：工具页用密度（Swiss 风），聚合页用留白与衬线（Editorial 风）。当前统一选 Editorial，因为对外展示优先。
4. 数字一律 `tabular-nums`，否则列表里会跳。

---

## 8. 一站收尾检查表

- [ ] 5 条「做完」标准全部满足
- [ ] 构建自检 5 项通过
- [ ] 6 张截图无 console 错误
- [ ] 单元测试绿
- [ ] `docs/` 已提交、Pages 已开、地址实测 200
- [ ] 页眉有数据日期与构建时间
- [ ] 「已知局限」写清了粒度、缺口、降级口径
- [ ] README 顶部有在线地址
