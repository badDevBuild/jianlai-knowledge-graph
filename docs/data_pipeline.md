# 剑来小程序 — 数据生成流程文档

> 本文档详细记录了项目中四类核心数据的生成全流程。

## 总览

```mermaid
graph TD
    A["📖 小说原文<br/>chapters/ (1222章 TXT)"] -->|scripts/archive/extract_pipeline.py<br/>逐章 Gemini 提取（已归档）| B["📦 逐章原始数据<br/>data/raw/ (1222个 JSON)"]
    B -->|build_knowledge_base.py<br/>合并汇总| C["🗃️ 汇总与时序数据"]
    C --> D["characters.json"]
    C --> E["items.json"]
    C --> F["locations.json"]
    C --> G["factions.json"]
    C --> T["timeline.json / search_index.json"]
    D -->|scripts/archive/batch_generate_profiles.py<br/>NotebookLM 逐人物生成（已归档）| H["profiles_v3/ 目录<br/>(独立JSON/人)"]
    E -->|三步流水线（已归档）<br/>聚合→AI润色→合并| I["items_cleaned.json"]
    F -->|三步流水线（已归档）<br/>聚合→AI润色→合并| J["locations_cleaned.json"]
    G -->|scripts/archive/rewrite_faction_descriptions.py（已归档）<br/>+ scripts/enrich_faction_locations.py| K["factions.json + faction_locations.json"]
    H --> L["scripts/build_frontend_data.py<br/>编译为前端格式"]
    I --> L
    J --> L
    K --> L
    T --> L
    L --> M["data/dist/<br/>前端最终数据"]
    M -->|generate_top_characters.py| M1["characters_top.json"]
    M -->|scripts/classify_quotes.py| M2["quote_tags.json → quotes.json / quotes_top.json"]
    M -->|scripts/build_graph_layout.py| M3["graph_layout.json"]
    M --> N["🌐 CDN 服务器<br/>shushu.host"]
    M1 --> N
    M2 --> N
    M3 --> N
```

---

## 第一层：原始数据提取

### 输入

| 项目 | 说明                                 |
| ---- | ------------------------------------ |
| 来源 | `/chapters/` 目录下 1222 个 TXT 文件 |
| 格式 | `第1章 惊蛰.txt` ~ `第1222章 ...txt` |

### 脚本：[extract_pipeline.py](file:///Users/shushu/剑来/scripts/archive/extract_pipeline.py)（已归档至 `scripts/archive/`）

**工作原理**：逐章读取小说原文，通过本地 Gemini API（`gcli2api` 代理）提取结构化数据。

**提取的七类实体**：

| 类别           | 字段                                           |
| -------------- | ---------------------------------------------- |
| **characters** | name, bio, aliases, faction, cultivation, tags |
| **relations**  | source, target, relation, strength, evidence   |
| **items**      | name, type, owner, description, rank           |
| **locations**  | name, type, parent, description                |
| **factions**   | name, type, description, members               |
| **quotes**     | speaker, text, context                         |
| **events**     | description, participants, chapter             |

**输出**：`data/raw/` 目录下 1222 个 JSON 文件（如 `006_第1章 惊蛰.json`）

**API 配置**：
- 端点：`http://127.0.0.1:7861/v1`（gcli2api 本地代理）
- 模型：`gemini-3-pro-preview` / `gemini-3-pro-high`

---

## 第二层：数据汇总

### 脚本：[build_knowledge_base.py](file:///Users/shushu/剑来/build_knowledge_base.py)

将 1222 个 raw JSON 合并为四个汇总文件。

**核心逻辑**：
- **人物**：按名称合并，累积 aliases/factions/tags（set去重），收集 bio_list、cultivation_log、quotes、relations
- **法宝**：按名称合并，通过 [item_normalizer.py](file:///Users/shushu/剑来/item_normalizer.py) 标准化名称，记录 ownership_log
- **地点**：按名称合并，通过 [location_normalizer.py](file:///Users/shushu/剑来/location_normalizer.py) 标准化名称和类型
- **势力**：按名称合并，通过 [faction_normalizer.py](file:///Users/shushu/剑来/faction_normalizer.py) 标准化（同义词映射+无效项过滤）

**辅助脚本**：
- [character_merger.py](file:///Users/shushu/剑来/character_merger.py) — 人物别名映射表（如 `"陈浊流" → "陈平安"`），约 200+ 条映射规则

**输出文件**（`data/build/` 下）：

| 文件              | 格式                    | 说明             |
| ----------------- | ----------------------- | ---------------- |
| `characters.json` | `dict{name → profile}`  | 汇总的人物粗数据 |
| `items.json`      | `dict{name → item}`     | 汇总的法宝粗数据 |
| `locations.json`  | `dict{name → location}` | 汇总的地点粗数据 |
| `factions.json`   | `dict{name → faction}`  | 汇总的势力粗数据 |

---

## 第三层：数据清洗（各类型独立流水线）

### 🧑 人物档案：profiles_v3/

**脚本**：[batch_generate_profiles.py](file:///Users/shushu/剑来/scripts/archive/batch_generate_profiles.py)（已归档至 `scripts/archive/`）

**工作原理**：
1. 从 `characters.json` 读取人物列表，按重要性排序（quotes数 + relations数）
2. 使用 Prompt 模板 [notebooklm_prompt_char_profile.md](file:///Users/shushu/剑来/docs/notebooklm_prompt_char_profile.md)
3. 调用 **NotebookLM CLI**（`notebooklm ask`），以预先上传的全本小说为知识库
4. 解析 AI 返回的 JSON，合并 quotes/relations，保存为独立文件

**特殊处理**：
- 陈平安单独通过 [regenerate_chen_ping_an.py](file:///Users/shushu/剑来/scripts/archive/regenerate_chen_ping_an.py)（已归档）生成
- 有 blocklist 跳过泛指人物（如"老者"、"少年"等）
- JSON 修复：处理 LLM 输出中的未转义换行等问题

**输出**：`data/build/profiles_v3/` 目录，每个人物一个 JSON 文件（如 `陈平安.json`、`宁姚.json`）

**数据结构**（V3 完整格式）：
```json
{
  "name": "崔瀺",
  "aliases": ["大骊国师"],
  "bio": "...",
  "cultivation": [
    {
      "path": "炼气士",
      "realm": "第十四境",
      "realm_name": "合道 / 圣人",
      "stage": "散道",
      "notes": "早年曾是十二境巅峰..."
    }
  ],
  "quotes": [...],
  "relations": [...]
}
```

---

### ⚔️ 法宝清洗：三步流水线（已归档至 `scripts/archive/`）

| 步骤   | 脚本                                                                 | 说明                                               |
| ------ | -------------------------------------------------------------------- | -------------------------------------------------- |
| Step 1 | [step1_aggregate.py](file:///Users/shushu/剑来/scripts/archive/step1_aggregate.py)   | 归一化名称 + 聚合同名碎片                          |
| Step 2 | [step2_ai_process.py](file:///Users/shushu/剑来/scripts/archive/step2_ai_process.py) | 批量300个/批调 Gemini，生成标准描述/品阶/状态/类型 |
| Step 3 | [step3_finalize.py](file:///Users/shushu/剑来/scripts/archive/step3_finalize.py)     | 合并 AI 结果与原始数据，去重，生成最终产物         |

**数据流**：
```
items.json → items_step1_aggregated.json → items_step2_ai_raw.json → items_cleaned.json
```

**AI 生成的字段**：`standard_name`, `description`, `grade`(品阶), `status`(状态), `type`(类型), `aliases`

---

### 🗺️ 地点清洗：三步流水线（已归档至 `scripts/archive/`）

| 步骤   | 脚本                                                                                     | 说明                                                  |
| ------ | ---------------------------------------------------------------------------------------- | ----------------------------------------------------- |
| Step 1 | [step1_aggregate_locations.py](file:///Users/shushu/剑来/scripts/archive/step1_aggregate_locations.py)   | 归一化 + 聚合                                         |
| Step 2 | [step2_ai_process_locations.py](file:///Users/shushu/剑来/scripts/archive/step2_ai_process_locations.py) | 批量100个/批调 Gemini，重点构建 hierarchy（层级链路） |
| Step 3 | [step3_finalize_locations.py](file:///Users/shushu/剑来/scripts/archive/step3_finalize_locations.py)     | 合并 AI 结果，推断 parent 关系                        |

**数据流**：
```
locations.json → locations_step1_aggregated.json → locations_step2_ai_raw.json → locations_cleaned.json
```

**AI 重点生成的字段**：`canonical_name`, `type`, `hierarchy`（如 `["浩然天下","东宝瓶洲","大骊王朝","龙泉县","泥瓶巷"]`）, `description`, `aliases`

---

### 🏰 势力清洗与地点富化

**脚本**：
- [rewrite_faction_descriptions.py](file:///Users/shushu/剑来/scripts/archive/rewrite_faction_descriptions.py)（已归档至 `scripts/archive/`）
- [enrich_faction_locations.py](file:///Users/shushu/剑来/scripts/enrich_faction_locations.py)（现行生产：通过 NotebookLM 批量查询势力山门/大区，输出 `data/build/faction_locations.json`）

**工作原理**：
1. `rewrite_faction_descriptions.py` 扫描 `factions.json` 描述含 `；` 的条目，批量重写后保存至 `factions_rewritten.json` 并应用回 `factions.json`
2. `enrich_faction_locations.py`（需配置 `JIANLAI_NOTEBOOK_ID`）补充势力 `location` 与 `region`，供前端构建合并

**辅助模块**：[faction_normalizer.py](file:///Users/shushu/剑来/faction_normalizer.py) — 200+ 条同义词映射规则 + 无效项过滤

```
用法：
  JIANLAI_NOTEBOOK_ID=<notebook-id> python scripts/enrich_faction_locations.py
```

---

## 第四层：前端构建与衍生计算

### 1. 前端主打包：[build_frontend_data.py](file:///Users/shushu/剑来/scripts/build_frontend_data.py)

**输入**：
- `data/build/profiles_v3/` 目录（人物档案）
- `data/build/character_images/` 与 `taro-app/public/data/img/avatars/`（头像）
- `data/build/quote_tags.json`（金句情感标签，由 `classify_quotes.py` 生成）
- `data/build/factions.json`、`faction_locations.json`、`locations.json`、`items*.json`、`search_index.json`、`timeline.json`
- `taro-app/src/data/relations.json`

**输出**（`data/dist/` 下）：
- `characters_lite.json` — 人物列表（精简版，含头像 URL）
- `chars/*.json` — 人物详情（逐人）
- `quotes.json` — 语录全量（合并情感标签）
- `relations.json` — 关系图数据
- `factions.json` / `locations.json` / `items.json` / `items_lite.json` / `items/*.json`
- `search_index.json` — 搜索索引
- `timeline.json` — 时间线大事件

### 2. 衍生构建脚本（现行生产）

| 脚本 | 输入 | 输出 | 说明 |
| --- | --- | --- | --- |
| [generate_top_characters.py](file:///Users/shushu/剑来/generate_top_characters.py) | `data/dist/characters_lite.json` | `data/dist/characters_top.json` | 提取 Top 20 热门人物供首页快速加载 |
| [classify_quotes.py](file:///Users/shushu/剑来/scripts/classify_quotes.py) | `data/dist/quotes.json` | `data/build/quote_tags.json`（及更新 `quotes.json` / `quotes_top.json`） | 调用 Gemini 对金句做 6 类情感打标 |
| [build_graph_layout.py](file:///Users/shushu/剑来/scripts/build_graph_layout.py) | `data/dist/factions.json` + `data/dist/relations.json` | `data/dist/graph_layout.json` | 预计算三层势力/人物图谱布局（依赖 `relation_normalizer.py`） |

> `data/dist/` 同时维护 `quotes_top.json`（首页金句快速加载）与 `graph_layout.json`（图谱预计算坐标）。

---

## 第五层：部署

构建产物从 `data/dist/` 通过 `rsync`/API 上传到 CDN 服务器 `shushu.host` 的 `/var/www/jianlai/data/` 目录。

线上静态资源分两处目录托管：
- `/var/www/jianlai/data/`：核心 JSON 产物、`chars/`、`items/` 与 `data/img/`（含 `avatars/` 人物头像图库、`maps/` 世界地图底图）
- `/var/www/jianlai/img/`：UGC 定制头像（`avatars/`）、2,300 张法宝图标（`items/`）与水墨背景图（`bg-*.jpg`）

---

## 附录：Normalizer 模块一览

| 模块                                                                             | 用途           | 核心能力                           |
| -------------------------------------------------------------------------------- | -------------- | ---------------------------------- |
| [item_normalizer.py](file:///Users/shushu/剑来/item_normalizer.py)               | 法宝名称标准化 | 同义词映射、无效项过滤、类型归一化 |
| [location_normalizer.py](file:///Users/shushu/剑来/location_normalizer.py)       | 地点名称标准化 | 同义词映射、无效项过滤、类型归一化 |
| [faction_normalizer.py](file:///Users/shushu/剑来/faction_normalizer.py)         | 势力名称标准化 | 200+ 同义词映射、家族命名规范化    |
| [character_merger.py](file:///Users/shushu/剑来/character_merger.py)             | 人物别名合并   | 300+ 别名映射、数据合并策略        |
| [cultivation_normalizer.py](file:///Users/shushu/剑来/cultivation_normalizer.py) | 修为境界标准化 | 境界名称归一化                     |
| [relation_normalizer.py](file:///Users/shushu/剑来/relation_normalizer.py)       | 关系类型标准化 | 400+ 映射规则、12 语义类别、反向关系翻转 |

## 附录：API 配置

所有 AI 相关脚本使用统一的本地代理配置：

| 配置项     | 值                                    |
| ---------- | ------------------------------------- |
| 代理地址   | `http://127.0.0.1:7861/v1` (gcli2api) |
| API Key    | 通过环境变量提供（如 `LLM_API_KEY` / `JIANLAI_LLM_PASSWORD`） |
| 模型（主） | `gemini-3-pro-preview`                |
| 模型（备） | `gemini-3-pro-high` / `gemini-3-pro-low` |
| 超时       | 180-300秒                             |
