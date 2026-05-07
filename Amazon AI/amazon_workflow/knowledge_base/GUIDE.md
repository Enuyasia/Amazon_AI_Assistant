# 知识库(RAG)使用指南

> 位置:`amazon_workflow/knowledge_base/`
>
> 本文档分三部分:**功能结构** → **如何操作知识库** → **如何接入产品主流程**。
> 姊妹文档:`amazon_workflow/KNOWLEDGE_BASE.md` 是项目级简述,本指南是模块级手册。

---

## 第一部分 · 功能结构

### 1. 目录布局

```
amazon_workflow/knowledge_base/
├── categories.yaml          # 品类树(3 大类 7 叶子,可动态扩)
├── scoring_rubric.md        # 0–10 分统一标尺(人读 + LLM prompt 派生)
├── samples/
│   └── <leaf>/<ASIN>.json   # 每条样本一个文件,Git 可版本化
├── kb_store.py              # 文件系统存储:幂等写、Top-K、追加叶子
├── kb_categorizer.py        # distilled_spec → leaf(LLM 主 + 启发式兜)
├── kb_scorer.py             # 打分 + 合规检查 → golden / anti / neutral
├── kb_retriever.py          # 两段式参考(A 战术锚点 + B 质量基准)
├── kb_backfill.py           # 库存诊断 + BSR 补齐计划(只诊断不执行)
├── seed_samples.py          # 手工 override 种子
├── kb_demo.py               # 端到端演示脚本
└── kb_smoke_scraper.py      # 解析器 + 入库通路冒烟
```

### 2. 分层职责

| 层 | 模块 | 对外函数 |
|---|---|---|
| 存储 | `kb_store.py` | `write_sample` / `read_sample` / `iter_samples` / `top_k_by_score` / `count_golden` / `add_leaf` |
| 分类 | `kb_categorizer.py` | `classify_leaf(spec_text, use_llm=True)` |
| 打分 | `kb_scorer.py` | `score_sample(title, bullets, use_llm=True)` |
| 检索 | `kb_retriever.py` | `build_listing_references(leaf, tactical_competitors)` |
| 诊断 | `kb_backfill.py` | `ensure_category_corpus(leaf, min_golden=5)` / `audit_all()` |

所有对外接口都通过 `knowledge_base/__init__.py` 导出,使用方一行 import 搞定:

```python
from amazon_workflow.knowledge_base import (
    classify_leaf, score_sample, build_listing_references,
    write_sample, top_k_by_score, ensure_category_corpus,
)
```

### 3. 数据模型

每条样本的 JSON schema(详细字段见 `KNOWLEDGE_BASE.md`):

```json
{
  "asin": "B0xxxxx",
  "category_leaf": "wireless_carplay",
  "source": "stage5_scraper | seed | bsr_agent",
  "captured_at": "2026-05-07",
  "title": "...",
  "bullets": ["...", "...", "...", "...", "..."],
  "quality_score": 9.3,
  "compliance": "Pass",
  "score_breakdown": {
    "market_insight_50": 9.4,
    "product_feature_30": 9.0,
    "keyword_seo_20": 9.5
  },
  "label": "golden_sample",
  "violations": [],
  "method": "llm | heuristic | seed_override"
}
```

标签规则(决定是否进参考池):

| 条件 | label | 是否进参考池 |
|---|---|---|
| compliance=Pass 且 score ≥ 9.0 | `golden_sample` | 是(学习) |
| compliance=Fail 或 score ≤ 5.0 | `anti_pattern` | 是(避坑) |
| 其它(6–8.9 分) | `neutral` | 否(不污染) |

### 4. 核心数据流

```
distilled_spec ──► classify_leaf ──► leaf
                                       │
scraped_block ──► _parse_scraped_block ─┼──► score_sample ──► write_sample
                                       │                           │
                                       ▼                           ▼
                           build_listing_references ◄──── samples/<leaf>/*.json
                                       │
                                       ▼
                               prompt_block → Stage 8 HumanMessage
```

两个无状态特性:
- **LLM 可选降级**:`classify_leaf` / `score_sample` 有 `use_llm=False` 路径,无 API key 也能跑。
- **被动入库幂等**:`write_sample` 14 天内同 ASIN 不重写,重复 run 不会污染。

---

## 第二部分 · 如何操作知识库

### 1. 查看库存

```python
from amazon_workflow.knowledge_base import top_k_by_score, ensure_category_corpus
from amazon_workflow.knowledge_base.kb_store import iter_samples, count_golden

# 所有样本
for s in iter_samples():
    print(s["category_leaf"], s["asin"], s["quality_score"], s["label"])

# 某叶子 Top 3 golden
for s in top_k_by_score("wireless_carplay", label="golden_sample", k=3):
    print(s["asin"], s["quality_score"])

# 叶子库存诊断
report = ensure_category_corpus("wireless_carplay", min_golden=5)
# -> {"status": "ok" | "low", "golden": 3, "missing": 2, "plan": [...]}
```

命令行一次性体检全部叶子:

```bash
python -m amazon_workflow.knowledge_base.kb_backfill
```

### 2. 手工写入一条样本(种子)

两种方式:

**(a) 直接走打分路径(推荐,让 scorer 决定 label):**

```python
import asyncio
from amazon_workflow.knowledge_base import score_sample, write_sample

async def seed_one():
    title = "YourBrand Wireless CarPlay Adapter ..."
    bullets = ["HANDS-FREE COMMUTE - ...", "...", "...", "...", "..."]
    score = await score_sample(title, bullets, use_llm=True)
    write_sample("wireless_carplay", {
        "asin": "B0MANUAL01",
        "source": "manual_curation",
        "title": title,
        "bullets": bullets,
        **score,
    })

asyncio.run(seed_one())
```

**(b) Override 写入(当 scorer 还未校准、要强制定 label):**

参考 `seed_samples.py` 的 `label_override` / `score_override` 字段。把新条目加进 `SEEDS` 列表,然后跑:

```bash
python -m amazon_workflow.knowledge_base.kb_demo
```

Step 1(seed)会把新种子写盘。

### 3. 追加新品类(叶子)

不用改代码、不用重启:

```python
from amazon_workflow.knowledge_base.kb_store import add_leaf

add_leaf(parent_group="video_connectivity", new_leaf="usbc_hdmi_adapter")
# 自动更新 categories.yaml,并建 samples/usbc_hdmi_adapter/ 目录
```

若想让 `classify_leaf` 的启发式兜底也认识新叶子,同时在 `kb_categorizer.py::_HEURISTICS` 加一行关键词表(可选;LLM 主路不依赖它)。

### 4. 删除或重评一条样本

样本就是单个 JSON 文件,直接删或改:

```bash
# 删
rm amazon_workflow/knowledge_base/samples/wireless_carplay/B0XXX.json

# 重评:删掉后下次 scraper 跑到同 ASIN 会重新打分入库(因为不在 14 天窗口内)
```

如果想强制在 14 天窗口内重写,把 `captured_at` 改成旧日期即可,或者临时调用:

```python
from amazon_workflow.knowledge_base.kb_store import write_sample
write_sample("wireless_carplay", sample, freshness_days=0)
```

### 5. 冒烟和演示

三条命令足够验证整条链路:

```bash
cd "D:/亚马逊项目/Amazon AI - v0.2/Amazon AI"

python -m amazon_workflow.knowledge_base.kb_demo            # KB 自身端到端
python -m amazon_workflow.knowledge_base.kb_smoke_scraper   # 解析器 + 入库
python -m amazon_workflow.knowledge_base.kb_backfill        # 叶子库存体检
```

全部无 API key 可跑(走启发式)。加 `--llm` 开真实 LLM:

```bash
python -m amazon_workflow.knowledge_base.kb_demo --llm
```

---

## 第三部分 · 如何接入产品主流程

### 1. 已接入的两个节点

**Stage 5 被动入库** — `amazon_workflow/nodes/scraper.py`

`scrape_competitors_async` 尾部:
```python
# gather 完成后
kb_leaf, kb_refs = await _archive_to_kb(state, scraped)
return {
    "scraped_competitors": scraped,
    "kb_leaf": kb_leaf,
    "kb_references": kb_refs,
    "current_node": "scrape_competitors",
}
```

`_archive_to_kb` 内部做三件事:
1. `classify_leaf(state["distilled_spec"])` 选叶子
2. `_parse_scraped_block()` 解析每条 Gemini 压缩文本 → 并发 `score_sample` → `write_sample`
3. `build_listing_references(leaf, tactical_competitors)` 预渲染 A/B 参考

异常全部吞掉,主流程永不断。

**Stage 8 参考注入** — `amazon_workflow/nodes/listing.py`

`generate_listing_draft` 开头:
```python
refs = state.get("kb_references") or {}
if not refs:
    # 兜底:scraper 没写到,就地重建一次
    leaf = state.get("kb_leaf") or (await classify_leaf(
        state.get("distilled_spec", "")
    )).get("leaf", "")
    if leaf:
        refs = build_listing_references(leaf=leaf, tactical_competitors=...)

reference_block = refs.get("prompt_block", "")
# 拼进 HumanMessage 最后
```

同时 `LISTING_DRAFT_SYSTEM` 加了 `Content Composition (50/30/20)` + `Using Reference A and B` 两节,`LISTING_CRITIC_SYSTEM` 加了 `content_balance_spec_heavy` 违规规则。

### 2. State 字段契约

`amazon_workflow/state.py` 已新增两字段,节点间靠这俩传 KB 结果:

```python
class WorkflowState(TypedDict):
    ...
    kb_leaf: str
    kb_references: dict
```

后续任何节点想用 KB,直接读 `state["kb_leaf"]` 和 `state["kb_references"]["prompt_block"]` 即可,无需再分类。

### 3. 接入其他节点的三步模板

**场景 A:节点需要消费 KB 参考(如二次生成、A+ 撰写)**

```python
from amazon_workflow.knowledge_base import build_listing_references, classify_leaf

async def your_node(state):
    leaf = state.get("kb_leaf")
    if not leaf:
        leaf = (await classify_leaf(state.get("distilled_spec", ""))).get("leaf", "")
    refs = state.get("kb_references") or build_listing_references(leaf=leaf)
    prompt_block = refs.get("prompt_block", "")

    messages = [
        SystemMessage(content=YOUR_SYSTEM_PROMPT),
        HumanMessage(content=f"{your_main_input}\n\n{prompt_block}"),
    ]
    ...
```

**场景 B:节点产出新样本想入库(如 BSR 补齐、人工精选上传)**

```python
from amazon_workflow.knowledge_base import classify_leaf, score_sample
from amazon_workflow.knowledge_base.kb_store import write_sample

routing = await classify_leaf(spec_text)
leaf = routing["leaf"]
score = await score_sample(title, bullets)
write_sample(leaf, {
    "asin": asin,
    "source": "your_source_tag",
    "title": title,
    "bullets": bullets,
    **score,
})
```

**场景 C:节点只想读库存做决策(如"golden < 5 则先跑 backfill")**

```python
from amazon_workflow.knowledge_base import ensure_category_corpus

report = ensure_category_corpus(leaf, min_golden=5)
if report["status"] == "low":
    # 触发补齐逻辑,或把 report["plan"] 写进 interrupt 给人工看
    ...
```

### 4. 不改 graph 的设计约束

当前接线严格遵守"不新增节点、不改 edge、不动 checkpointer":
- 所有 KB 调用都在节点内部,对 `graph.py` 完全透明。
- `kb_backfill` 只诊断不执行 — 想真正自动化补齐,需要在 `graph.py` 开头加 `kb_warmup` 节点,那是架构级改动,要单独立项。

### 5. 新品类人工审核(待接线)

`classify_leaf` 置信度 < 0.7 时返回:

```json
{"propose_new_leaf": "usbc_hdmi_adapter", "parent_group": "video_connectivity", "confidence": 0.55}
```

按设计应该把这个 payload 塞进 `keyword_human_review` 的 interrupt 里,人工点确认后调 `kb_store.add_leaf()`。这条链还没打通,要实现需要改 `nodes/keyword.py` 的 human review 节点。

### 6. 生产上线前的检查清单

- [ ] 7 个叶子每个至少 1 golden + 1 anti(当前只盖 2 叶)
- [ ] `score_sample(use_llm=True)` 在 ≥50 条真实样本上分布校准过
- [ ] Stage 8 自审分、人工修订轮次加了埋点(本地 JSONL 即可)
- [ ] `_parse_scraped_block` 对 Gemini 漂格式的失败样本落 `samples/_rejected/`
- [ ] `write_sample` 改成 `.tmp + os.replace` 原子写
- [ ] 合规黑名单扩到至少覆盖 Amazon US 常见禁语清单

详细优先级见 `C:\Users\43202\.claude\plans\polymorphic-yawning-gosling.md`。

---

## 附录 · 常见问题

**Q1. 为什么不用数据库?**
几百条样本规模,JSON + 内存过滤足够;和项目纯 state 风格一致;样本可 Git 版本化。体量上千条、需要向量检索时再迁 SQLite + FAISS。

**Q2. 为什么不走 graph 加节点?**
节点内部函数调用不改拓扑、不动 checkpointer,回滚成本最低。当前接入两个 hook 就够 80% 的价值。

**Q3. LLM 挂了会怎样?**
`classify_leaf` / `score_sample` 都有启发式兜底,返回合理结果;Stage 5 入库失败也被 `_archive_to_kb` 吞掉,主流程不中断。真实环境要看日志 `[kb_ingest]`、`[kb_scorer]`、`[kb_categorizer]` 是否频繁 fallback。

**Q4. 怎么知道知识库真的有在帮 Stage 8?**
目前没埋点。短期观察控制台 `[listing_draft]` 之后生成的 HumanMessage 里有没有 `## Reference B` 段;长期应该在 `build_listing_references` 和 `listing_self_critique` 里加本地 JSONL 埋点,对比接入前后的自审分分布。
