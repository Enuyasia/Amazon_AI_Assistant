# 知识库整合 —— 待改动清单

> 本文档只列"从 v0.2 整合到 5_7 后仍未落地"的改动点，以及每一项的具体操作路径。
> 已完成部分见 `state.py` / `nodes/scraper.py` / `nodes/listing.py` 的当前代码。

---

## 1. 新品类人工审核链（`classify_leaf` 低置信度兜底）

### 现状
`amazon_workflow/knowledge_base/kb_categorizer.py::classify_leaf` 在 LLM 置信度 < 0.7 时返回：

```json
{"leaf": "", "propose_new_leaf": "usbc_hdmi_adapter",
 "parent_group": "video_connectivity", "confidence": 0.55, "method": "llm"}
```

Stage 5 `_archive_to_kb` 拿到空 `leaf` 就直接放弃归档（`nodes/scraper.py` 里打印 `[kb_ingest] no leaf returned, propose=...`）。人工没有决策入口，新品类永远冷启动不了。

### 目标
当 `classify_leaf` 返回 `propose_new_leaf` 时，把它塞进 `keyword_human_review` 的 interrupt payload，人工确认后调 `kb_store.add_leaf()` 追加叶子，然后 Stage 5 继续正常归档。

### 操作步骤
1. **状态字段**：`amazon_workflow/state.py` 增加

   ```python
   kb_pending_leaf: dict   # {"propose_new_leaf": str, "parent_group": str, "confidence": float}
   ```

2. **生成 proposal**：`amazon_workflow/nodes/extract.py::generate_category` 末尾（或新建 `nodes/kb_bootstrap.py` 的早期节点）调用 `classify_leaf(state["distilled_spec"])`，把 proposal 写进 `state["kb_pending_leaf"]`。注意：这是**早于 Stage 5** 的，因为要在 BSR 类目审核时一起让人工拍板。

3. **Interrupt payload**：`amazon_workflow/nodes/keyword_review.py::keyword_human_review` 的 `interrupt(...)` content 里附加 `kb_pending_leaf` 提示块，例：

   ```
   ## 知识库新叶子提议（可选）
   候选叶子：usbc_hdmi_adapter（父组 video_connectivity，置信度 0.55）
   如确认，请在反馈中写：approve_leaf usbc_hdmi_adapter
   ```

4. **Feedback 解析**：`keyword_review.py::route_keyword_review` / `keyword_modifier` 里识别 `approve_leaf <name>` 指令，命中则：

   ```python
   from amazon_workflow.knowledge_base.kb_store import add_leaf
   add_leaf(parent_group=state["kb_pending_leaf"]["parent_group"],
            new_leaf=state["kb_pending_leaf"]["propose_new_leaf"])
   ```

5. **可选**：在 `kb_categorizer.py::_HEURISTICS` 追加该叶子的关键词表，让启发式兜底也认识。

### 影响面
- 只动 `state.py` / `nodes/extract.py` / `nodes/keyword_review.py` + `knowledge_base/kb_categorizer.py`。
- 不新增 graph 节点、不改 edge。
- 回滚：删这 4 处 diff 即可。

---

## 2. `kb_backfill` 从诊断升级为执行

### 现状
`amazon_workflow/knowledge_base/kb_backfill.py::ensure_category_corpus(leaf, min_golden=5)` 只返回 `{"status": "low", "missing": 2, "plan": [...]}`，不真的去补样本。

### 目标
当某叶子 golden < 阈值时，自动触发 BSR Top N 搜索补齐（类似 `run_sellersprite_agent` 但拿 Top-Rated 品类榜），走 `score_sample` + `write_sample` 入库。

### 操作步骤（按复杂度递增，三选一）

**A. 最小侵入：离线脚本**
写 `amazon_workflow/knowledge_base/kb_backfill_runner.py`，命令行调用：

```bash
python -m amazon_workflow.knowledge_base.kb_backfill_runner --leaf wireless_carplay --min 5
```

内部：调 `my_agent.py` 相同 MCP 客户端搜 Top N → Pangolin 抓详情 → `score_sample` → `write_sample`。完全脱离主流程，冷启动时运营手动跑。

**B. 主流程加 warmup 节点**（架构级，v0.2 文档明确标注为 P1）
`amazon_workflow/graph.py` 在 `scrape_competitors` 之前插 `kb_warmup`：

```python
graph.add_node("kb_warmup", kb_warmup_node)
graph.add_edge("scrape_competitors", "kb_warmup")
graph.add_edge("kb_warmup", "generate_whitepaper")
```

`kb_warmup_node` 读 `state["kb_leaf"]`，若 `ensure_category_corpus(leaf).status == "low"` 则触发补齐（同步或 fire-and-forget）。**这会改 graph 拓扑，要单独立项**。

**C. 折中：Stage 5 尾部条件分支**（不改拓扑）
`nodes/scraper.py::_archive_to_kb` 末尾加：

```python
from amazon_workflow.knowledge_base import ensure_category_corpus
report = ensure_category_corpus(leaf, min_golden=5)
if report["status"] == "low":
    # fire-and-forget 后台补齐；失败不影响主流程
    asyncio.create_task(_run_backfill(leaf, report["plan"]))
```

推荐 A → C → B 顺序推进。

### 影响面
方案 A：零侵入。方案 C：`scraper.py` + 新增 `_run_backfill`。方案 B：改 `graph.py`，需重跑 checkpointer。

---

## 3. 生产上线前 checklist（v0.2 GUIDE 第六节）

以下 6 项是 v0.2 GUIDE.md 里明确列的上线前待办，整合进 5_7 后依然存在：

| 项 | 当前状态 | 改动位置 |
|---|---|---|
| 7 个叶子每个 ≥1 golden + 1 anti | 当前只盖 2 叶（tracking、video_connectivity 部分叶子有种子） | `knowledge_base/seed_samples.py` 扩种子 或 跑 §2 backfill |
| `score_sample(use_llm=True)` 在 ≥50 条真实样本上校准 | 未校准 | 离线脚本，对比 LLM 打分 vs 人工标签分布 |
| Stage 8 自审分、修订轮次埋点 | 无 | `nodes/listing.py::listing_self_critique` 和 `listing_human_review` 里 `open("logs/stage8_metrics.jsonl","a")` 追加一行 |
| `_parse_scraped_block` 失败样本落盘 | 直接返回 None 丢掉 | `nodes/scraper.py::_parse_scraped_block` 失败时 `write_sample(leaf="_rejected", ...)` 或独立 `samples/_rejected/` |
| `write_sample` 原子写 | 直接 `json.dump` 到目标文件 | `knowledge_base/kb_store.py::write_sample` 改成 `tmp = path + ".tmp"; json.dump(...); os.replace(tmp, path)` |
| 合规黑名单扩到 Amazon US 常见禁语 | `kb_scorer.py::_BAN_PHRASES` 很短 | `knowledge_base/kb_scorer.py` 里的黑名单列表追加 |

### 操作建议
- 埋点（第 3 项）和原子写（第 5 项）最简单，可以今天就做。
- 扩种子（第 1 项）和扩黑名单（第 6 项）是纯数据活，不改代码逻辑。
- 校准（第 2 项）和失败样本落盘（第 4 项）要独立小项目。

---

## 4. 风险与回滚

当前已整合的部分（state/scraper/listing 的 KB 钩子）都满足：

- **失败不断流水线**：`_archive_to_kb` 整块 try 吞异常；`generate_listing_draft` 读不到 `kb_references` 会就地重建，重建失败也只是没 Reference A/B，主流程继续。
- **一键回滚**：删掉 `amazon_workflow/knowledge_base/` 目录 + revert 上述 3 个 py 文件的 diff 即可完全拆掉。

本文件列的改动如果落地，建议每项一个独立 PR，保持回滚粒度。

---

## 5. 参考

- `amazon_workflow/knowledge_base/GUIDE.md` — KB 模块本体使用手册
- v0.2 原版 `ARCHITECTURE.md` 第 6 节（知识库子系统）
- v0.2 原版 `KNOWLEDGE_BASE.md`（项目级简述）
