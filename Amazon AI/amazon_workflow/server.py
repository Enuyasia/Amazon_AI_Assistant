# -*- coding: utf-8 -*-
"""
FastAPI + WebSocket server for Amazon Research Workflow.
"""
import json, uuid, asyncio, traceback
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from langgraph.types import Command
from amazon_workflow import graph as graph_module
from amazon_workflow.graph import build_graph
from amazon_workflow.persistence import handles


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        await handles.open()
        graph_module.workflow_app = build_graph(
            checkpointer=handles.checkpointer,
            store=handles.store,
        )
        print(f"[lifespan] Postgres persistence ready; graph rebuilt with PostgresSaver + PostgresStore.")
    except Exception as e:
        print(f"[lifespan] Postgres init failed ({e}); falling back to MemorySaver (non-persistent).")
        # Fallback graph is already the module-level MemorySaver build.
    try:
        yield
    finally:
        await handles.close()


app = FastAPI(title="Amazon Research Workflow", lifespan=lifespan)
STATIC_DIR = Path(__file__).parent / "static"
STATIC_DIR.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
active_connections: dict = {}
pending_interrupts: dict = {}

class StartWorkflowRequest(BaseModel):
    file_path: str
    thread_id: Optional[str] = None

class ResumeRequest(BaseModel):
    thread_id: str
    feedback: str

class RegenerateRequest(BaseModel):
    thread_id: str
    node_name: str  # the review node to re-run from (e.g. "whitepaper_human_review")

async def send_to_client(thread_id: str, message: dict):
    ws = active_connections.get(thread_id)
    if ws:
        try:
            await ws.send_text(json.dumps(message, ensure_ascii=False))
        except Exception:
            pass

def _node_display_name(node: str) -> str:
    names = {
        "extract_document": "\u6587\u6863\u89e3\u6790",
        "distill_spec": "\u4ea7\u54c1\u89c4\u683c\u63d0\u53d6",
        "spec_human_review": "\u4ea7\u54c1\u89c4\u683c\u5ba1\u6838",
        "apply_spec_feedback": "\u89c4\u683c\u4fee\u6539",
        "generate_category": "BSR\u7c7b\u76ee\u8def\u5f84\u751f\u6210",
        "keyword_human_review": "\u7c7b\u76ee\u8def\u5f84\u5ba1\u6838",
        "keyword_modifier": "\u7c7b\u76ee\u8def\u5f84\u4fee\u6539",
        "finalize_keyword_approved": "\u7c7b\u76ee\u8def\u5f84\u5b9a\u7a3f",
        "run_sellersprite_agent": "\u5356\u5bb6\u7cbe\u7075\u7ade\u54c1\u641c\u7d22\uff08\u7ea65-10\u5206\u949f\uff09",
        "extract_top30": "Top30\u7ade\u54c1\u63d0\u53d6",
        "score_similarity": "\u7ade\u54c1\u76f8\u4f3c\u5ea6\u8bc4\u5206",
        "competitor_human_review": "\u7ade\u54c1\u4eba\u5de5\u7b5b\u9009",
        "parse_competitor_selection": "\u7b5b\u9009\u6307\u4ee4\u89e3\u6790",
        "competitor_confirm_review": "\u7b5b\u9009\u7ed3\u679c\u786e\u8ba4",
        "scrape_competitors": "\u7ade\u54c1\u6570\u636e\u6293\u53d6\uff08\u7ea610-15\u5206\u949f\uff09",
        "generate_whitepaper": "\u7ade\u54c1\u767d\u76ae\u4e66\u751f\u6210",
        "whitepaper_human_review": "\u7ade\u54c1\u767d\u76ae\u4e66\u5ba1\u6838",
        "revise_whitepaper": "\u7ade\u54c1\u767d\u76ae\u4e66\u4fee\u6539",
        "generate_keyword": "\u5546\u4e1a\u5316\u5173\u952e\u8bcd\u77e9\u9635\u751f\u6210",
        "generate_product_strategy": "\u4ea7\u54c1\u6218\u7565\u5206\u6790\u751f\u6210",
        "strategy_human_review": "\u4ea7\u54c1\u6218\u7565\u5206\u6790\u5ba1\u6838",
        "revise_product_strategy": "\u4ea7\u54c1\u6218\u7565\u5206\u6790\u4fee\u6539",
        "finalize_strategy_approved": "\u4ea7\u54c1\u6218\u7565\u5206\u6790\u5b9a\u7a3f",
        "generate_listing_draft": "\u6807\u9898\u4e94\u70b9\u521d\u7a3f\u751f\u6210",
        "listing_self_critique": "\u6807\u9898\u4e94\u70b9 LLM \u81ea\u5ba1",
        "listing_self_revise": "\u6807\u9898\u4e94\u70b9 LLM \u81ea\u6539",
        "listing_human_review": "\u6807\u9898\u4e94\u70b9\u4eba\u5de5\u5ba1\u6838",
        "revise_listing": "\u6807\u9898\u4e94\u70b9\u4fee\u6539",
        "finalize_listing": "\u6807\u9898\u4e94\u70b9\u5b9a\u7a3f",
        "finalize_listing_approved": "\u6807\u9898\u4e94\u70b9\u5b9a\u7a3f",
        "reflect_listing": "\u6807\u9898\u4e94\u70b9\u7ecf\u9a8c\u6c89\u6dc0",
        "reflect_whitepaper": "\u7ade\u54c1\u767d\u76ae\u4e66\u7ecf\u9a8c\u6c89\u6dc0",
        "reflect_strategy": "\u4ea7\u54c1\u6218\u7565\u7ecf\u9a8c\u6c89\u6dc0",
        "generate_listing_chinese": "\u6807\u9898\u4e94\u70b9\u4e2d\u6587\u7248\u751f\u6210",
    }
    return names.get(node, node)

async def run_workflow(thread_id: str, initial_state: dict):
    config = {"configurable": {"thread_id": thread_id}}
    await send_to_client(thread_id, {"type": "workflow_started", "thread_id": thread_id, "message": "\u5de5\u4f5c\u6d41\u5df2\u542f\u52a8"})
    try:
        async for event in graph_module.workflow_app.astream(initial_state, config=config, stream_mode="updates"):
            for node_name, state_update in event.items():
                if node_name == "__interrupt__":
                    interrupt_data = state_update
                    if isinstance(interrupt_data, (list, tuple)) and len(interrupt_data) > 0:
                        payload = interrupt_data[0].value if hasattr(interrupt_data[0], "value") else interrupt_data[0]
                    else:
                        payload = interrupt_data
                    pending_interrupts[thread_id] = payload
                    await send_to_client(thread_id, {"type": "interrupt", "thread_id": thread_id, "payload": payload})
                else:
                    current_node = state_update.get("current_node", node_name) if isinstance(state_update, dict) else node_name
                    await send_to_client(thread_id, {"type": "node_complete", "thread_id": thread_id, "node": current_node, "message": "\u2713 " + _node_display_name(current_node) + " \u5b8c\u6210"})
        final_state = (await graph_module.workflow_app.aget_state(config)).values
        await send_to_client(thread_id, {"type": "workflow_complete", "thread_id": thread_id, "result": {
            "listing_final": final_state.get("listing_final", ""),
            "listing_english": final_state.get("listing_english", ""),
            "listing_chinese": final_state.get("listing_chinese", ""),
            "competitor_whitepaper": final_state.get("competitor_whitepaper", ""),
            "product_strategy_final": final_state.get("product_strategy_final", ""),
        }})
    except Exception as e:
        tb = traceback.format_exc()
        print(f"\n[run_workflow ERROR] thread={thread_id}\n{tb}")
        await send_to_client(thread_id, {"type": "error", "thread_id": thread_id, "message": "\u5de5\u4f5c\u6d41\u51fa\u9519: " + str(e)})

async def resume_workflow(thread_id: str, feedback: str):
    config = {"configurable": {"thread_id": thread_id}}
    await send_to_client(thread_id, {"type": "resuming", "thread_id": thread_id, "message": "\u6b63\u5728\u7ee7\u7eed\u5de5\u4f5c\u6d41..."})
    try:
        async for event in graph_module.workflow_app.astream(Command(resume=feedback), config=config, stream_mode="updates"):
            for node_name, state_update in event.items():
                if node_name == "__interrupt__":
                    interrupt_data = state_update
                    if isinstance(interrupt_data, (list, tuple)) and len(interrupt_data) > 0:
                        payload = interrupt_data[0].value if hasattr(interrupt_data[0], "value") else interrupt_data[0]
                    else:
                        payload = interrupt_data
                    pending_interrupts[thread_id] = payload
                    await send_to_client(thread_id, {"type": "interrupt", "thread_id": thread_id, "payload": payload})
                else:
                    current_node = state_update.get("current_node", node_name) if isinstance(state_update, dict) else node_name
                    await send_to_client(thread_id, {"type": "node_complete", "thread_id": thread_id, "node": current_node, "message": "\u2713 " + _node_display_name(current_node) + " \u5b8c\u6210"})
        state_snapshot = await graph_module.workflow_app.aget_state(config)
        # Only send workflow_complete if truly finished (no next nodes AND no pending interrupt)
        if not state_snapshot.next and thread_id not in pending_interrupts:
            final_state = state_snapshot.values
            await send_to_client(thread_id, {"type": "workflow_complete", "thread_id": thread_id, "result": {
                "listing_final": final_state.get("listing_final", ""),
                "listing_english": final_state.get("listing_english", ""),
                "listing_chinese": final_state.get("listing_chinese", ""),
                "competitor_whitepaper": final_state.get("competitor_whitepaper", ""),
                "product_strategy_final": final_state.get("product_strategy_final", ""),
            }})
        elif state_snapshot.next and thread_id not in pending_interrupts:
            # Still running but no interrupt captured - stream ended mid-flow, log it
            print(f"[resume_workflow] Stream ended, next={state_snapshot.next}, no interrupt captured")
    except Exception as e:
        tb = traceback.format_exc()
        print(f"\n[resume_workflow ERROR] thread={thread_id}\n{tb}")
        await send_to_client(thread_id, {"type": "error", "thread_id": thread_id, "message": "\u6062\u590d\u5de5\u4f5c\u6d41\u51fa\u9519: " + str(e)})

@app.get("/", response_class=HTMLResponse)
async def index():
    html_path = STATIC_DIR / "index.html"
    if html_path.exists():
        return HTMLResponse(content=html_path.read_text(encoding="utf-8"))
    return HTMLResponse(content="<h1>Please place index.html in amazon_workflow/static/</h1>")

@app.post("/api/start")
async def start_workflow(req: StartWorkflowRequest):
    thread_id = req.thread_id or str(uuid.uuid4())
    initial_state: dict = {
        "file_path": req.file_path, "extracted_text": "", "distilled_spec": "",
        "spec_review_feedback": "", "spec_review_round": 0,
        "raw_keyword": "", "keyword_matrix": "",
        "bsr_debate": {},
        "keyword_review_feedback": "", "keyword_review_round": 0, "final_keyword": "",
        "agent_output": "", "top30_table": "", "similarity_table": "",
        "competitor_review_feedback": "", "selected_asins": [],
        "competitor_confirm_feedback": "", "competitor_confirm_round": 0,
        "scraped_competitors": [],
        "competitor_whitepaper": "",
        "market_research_draft": "",
        "market_review_1_feedback": "", "market_research_v2": "",
        "market_review_2_feedback": "", "market_research_v3": "",
        "market_review_3_feedback": "", "market_research_v4": "",
        "market_review_4_feedback": "", "market_research_v5": "",
        "market_review_5_feedback": "", "market_research_final": "",
        "market_review_round": 0,
        "product_strategy_draft": "", "strategy_review_feedback": "",
        "strategy_review_round": 0, "product_strategy_final": "",
        "listing_draft": "", "listing_self_critique": "",
        "listing_self_audit_round": 0,
        "listing_review_feedback": "",
        "listing_review_round": 0, "listing_final": "", "listing_english": "", "listing_chinese": "",
        "current_node": "", "error": None,
    }
    asyncio.create_task(run_workflow(thread_id, initial_state))
    return {"thread_id": thread_id, "status": "started"}

# Map: review node -> (generation node to re-run, predecessor node of that gen node)
# We set as_node=predecessor so that astream(None) executes gen_node as the next step.
# Setting as_node=gen_node would be a no-op (LangGraph would treat gen_node as already done).
REGEN_NODE_MAP = {
    "spec_human_review":       ("distill_spec",               "extract_document"),
    "keyword_human_review":    ("generate_category",          "spec_human_review"),
    "competitor_human_review": ("score_similarity",           "extract_top30"),
    "competitor_confirm_review": ("parse_competitor_selection", "competitor_human_review"),
    "whitepaper_human_review": ("generate_whitepaper",        "scrape_competitors"),
    "strategy_human_review":   ("generate_product_strategy",  "generate_keyword"),
    "listing_human_review":    ("generate_listing_draft",     "finalize_strategy_approved"),
}

async def regenerate_from_node(thread_id: str, review_node: str):
    """Re-run the generation node before the given review node, then re-interrupt."""
    entry = REGEN_NODE_MAP.get(review_node)
    if not entry:
        await send_to_client(thread_id, {"type": "error", "thread_id": thread_id,
                                          "message": f"Unknown review node: {review_node}"})
        return
    gen_node, predecessor = entry

    config = {"configurable": {"thread_id": thread_id}}
    await send_to_client(thread_id, {"type": "resuming", "thread_id": thread_id,
                                      "message": f"\u91cd\u65b0\u751f\u6210 {_node_display_name(gen_node)}..."})
    try:
        # Rewind: mark the predecessor as "just done" so astream(None) will execute gen_node next.
        await graph_module.workflow_app.aupdate_state(config, {}, as_node=predecessor)
        # Now stream forward from predecessor -> gen_node -> review_node (re-interrupt)
        async for event in graph_module.workflow_app.astream(None, config=config, stream_mode="updates"):
            for node_name, state_update in event.items():
                if node_name == "__interrupt__":
                    interrupt_data = state_update
                    if isinstance(interrupt_data, (list, tuple)) and len(interrupt_data) > 0:
                        payload = interrupt_data[0].value if hasattr(interrupt_data[0], "value") else interrupt_data[0]
                    else:
                        payload = interrupt_data
                    pending_interrupts[thread_id] = payload
                    await send_to_client(thread_id, {"type": "interrupt", "thread_id": thread_id, "payload": payload})
                else:
                    current_node = state_update.get("current_node", node_name) if isinstance(state_update, dict) else node_name
                    await send_to_client(thread_id, {"type": "node_complete", "thread_id": thread_id,
                                                      "node": current_node,
                                                      "message": "\u2713 " + _node_display_name(current_node) + " \u5b8c\u6210"})
    except Exception as e:
        tb = traceback.format_exc()
        print(f"\n[regenerate ERROR] thread={thread_id}\n{tb}")
        await send_to_client(thread_id, {"type": "error", "thread_id": thread_id,
                                          "message": "\u91cd\u65b0\u751f\u6210\u51fa\u9519: " + str(e)})

@app.post("/api/regenerate")
async def regenerate(req: RegenerateRequest):
    thread_id = req.thread_id
    # Clear any pending interrupt so we can re-run
    pending_interrupts.pop(thread_id, None)
    asyncio.create_task(regenerate_from_node(thread_id, req.node_name))
    return {"status": "regenerating", "thread_id": thread_id, "node": req.node_name}

@app.post("/api/resume")
async def resume(req: ResumeRequest):
    thread_id = req.thread_id
    if thread_id not in pending_interrupts:
        raise HTTPException(status_code=400, detail="No pending interrupt for this thread")
    pending_interrupts.pop(thread_id, None)
    asyncio.create_task(resume_workflow(thread_id, req.feedback))
    return {"status": "resuming", "thread_id": thread_id}

@app.get("/api/state/{thread_id}")
async def get_state(thread_id: str):
    config = {"configurable": {"thread_id": thread_id}}
    try:
        state = await graph_module.workflow_app.aget_state(config)
        return {"thread_id": thread_id, "values": state.values, "next": list(state.next), "has_interrupt": thread_id in pending_interrupts}
    except Exception as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.get("/api/bsr_debate/{thread_id}")
async def get_bsr_debate(thread_id: str):
    """Return the 3-role debate record (roles + judge + fallback flag) for this thread."""
    config = {"configurable": {"thread_id": thread_id}}
    try:
        state = await graph_module.workflow_app.aget_state(config)
        debate = (state.values or {}).get("bsr_debate") or None
        return {"thread_id": thread_id, "bsr_debate": debate}
    except Exception as e:
        raise HTTPException(status_code=404, detail=str(e))


class ForkRequest(BaseModel):
    thread_id: str
    checkpoint_id: str
    state_patch: Optional[dict] = None


def _serialize_checkpoint(snapshot) -> dict:
    cfg = (snapshot.config or {}).get("configurable", {}) or {}
    parent_cfg = (snapshot.parent_config or {}).get("configurable", {}) if snapshot.parent_config else {}
    values = snapshot.values if isinstance(snapshot.values, dict) else {}
    current_node = values.get("current_node", "") if isinstance(values, dict) else ""
    created_at = getattr(snapshot, "created_at", None)
    return {
        "checkpoint_id": cfg.get("checkpoint_id", ""),
        "parent_checkpoint_id": parent_cfg.get("checkpoint_id") if parent_cfg else None,
        "thread_id": cfg.get("thread_id", ""),
        "checkpoint_ns": cfg.get("checkpoint_ns", ""),
        "created_at": created_at if isinstance(created_at, str) else (created_at.isoformat() if created_at else None),
        "current_node": current_node,
        "current_node_display": _node_display_name(current_node) if current_node else "",
        "next": list(snapshot.next or []),
        "next_display": [_node_display_name(n) for n in (snapshot.next or [])],
        "source": (snapshot.metadata or {}).get("source"),
        "step": (snapshot.metadata or {}).get("step"),
    }


@app.get("/api/checkpoints/{thread_id}")
async def list_checkpoints(thread_id: str):
    config = {"configurable": {"thread_id": thread_id}}
    try:
        snapshots = []
        async for snap in graph_module.workflow_app.aget_state_history(config):
            snapshots.append(_serialize_checkpoint(snap))
        return {"thread_id": thread_id, "checkpoints": snapshots}
    except Exception as e:
        raise HTTPException(status_code=404, detail=str(e))


async def run_from_config(thread_id: str, config: dict, intro_message: str):
    """Drive astream(None, config=...) after a fork/update, forwarding events to WS."""
    await send_to_client(thread_id, {"type": "resuming", "thread_id": thread_id, "message": intro_message})
    try:
        async for event in graph_module.workflow_app.astream(None, config=config, stream_mode="updates"):
            for node_name, state_update in event.items():
                if node_name == "__interrupt__":
                    interrupt_data = state_update
                    if isinstance(interrupt_data, (list, tuple)) and len(interrupt_data) > 0:
                        payload = interrupt_data[0].value if hasattr(interrupt_data[0], "value") else interrupt_data[0]
                    else:
                        payload = interrupt_data
                    pending_interrupts[thread_id] = payload
                    await send_to_client(thread_id, {"type": "interrupt", "thread_id": thread_id, "payload": payload})
                else:
                    current_node = state_update.get("current_node", node_name) if isinstance(state_update, dict) else node_name
                    await send_to_client(thread_id, {"type": "node_complete", "thread_id": thread_id,
                                                      "node": current_node,
                                                      "message": "✓ " + _node_display_name(current_node) + " 完成"})
        state_snapshot = await graph_module.workflow_app.aget_state(config)
        if not state_snapshot.next and thread_id not in pending_interrupts:
            final_state = state_snapshot.values
            await send_to_client(thread_id, {"type": "workflow_complete", "thread_id": thread_id, "result": {
                "listing_final": final_state.get("listing_final", ""),
                "listing_english": final_state.get("listing_english", ""),
                "listing_chinese": final_state.get("listing_chinese", ""),
                "competitor_whitepaper": final_state.get("competitor_whitepaper", ""),
                "product_strategy_final": final_state.get("product_strategy_final", ""),
            }})
    except Exception as e:
        tb = traceback.format_exc()
        print(f"\n[run_from_config ERROR] thread={thread_id}\n{tb}")
        await send_to_client(thread_id, {"type": "error", "thread_id": thread_id, "message": "分叉执行出错: " + str(e)})


@app.post("/api/fork")
async def fork_from_checkpoint(req: ForkRequest):
    """Re-run from a specific checkpoint. LangGraph auto-creates a new branch
    (parent_checkpoint_id points back to the fork source). Original path is preserved."""
    thread_id = req.thread_id
    config = {"configurable": {"thread_id": thread_id, "checkpoint_id": req.checkpoint_id}}
    pending_interrupts.pop(thread_id, None)
    try:
        if req.state_patch:
            await graph_module.workflow_app.aupdate_state(config, req.state_patch)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"update_state failed: {e}")
    asyncio.create_task(run_from_config(
        thread_id, config, f"从 checkpoint {req.checkpoint_id[:8]} 分叉重跑..."
    ))
    return {"status": "forked", "thread_id": thread_id, "checkpoint_id": req.checkpoint_id}


@app.websocket("/ws/{thread_id}")
async def websocket_endpoint(websocket: WebSocket, thread_id: str):
    await websocket.accept()
    active_connections[thread_id] = websocket
    if thread_id in pending_interrupts:
        await send_to_client(thread_id, {"type": "interrupt", "thread_id": thread_id, "payload": pending_interrupts[thread_id]})
    try:
        while True:
            data = await websocket.receive_text()
            msg = json.loads(data)
            if msg.get("type") == "ping":
                await websocket.send_text(json.dumps({"type": "pong"}))
    except WebSocketDisconnect:
        active_connections.pop(thread_id, None)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=False)
