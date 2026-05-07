"""
启动入口：运行 FastAPI 服务
"""
import sys
import os
import asyncio

if sys.stdout.encoding and sys.stdout.encoding.lower() not in ("utf-8", "utf8"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

# psycopg 的 async 模式在 Windows 上只认 SelectorEventLoop，
# Python 3.8+ Windows 默认是 ProactorEventLoop。uvicorn 内部会
# 再次建 event loop，所以必须在 policy 层面强制切换。
if sys.platform.startswith("win"):
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

# 确保项目根目录在 Python 路径中
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import uvicorn

if __name__ == "__main__":
    print("🚀 启动亚马逊调研工作流服务...")
    print("🌐 访问地址: http://localhost:8000")
    print("⏹  按 Ctrl+C 停止服务\n")

    config = uvicorn.Config(
        "amazon_workflow.server:app",
        host="0.0.0.0",
        port=8000,
        reload=False,
        log_level="info",
        loop="asyncio",
    )
    server = uvicorn.Server(config)

    # 自己建 SelectorEventLoop 并把服务跑在上面，绕过 uvicorn 内部
    # 对 Windows ProactorEventLoop 的默认选择。
    if sys.platform.startswith("win"):
        loop = asyncio.SelectorEventLoop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(server.serve())
        finally:
            loop.close()
    else:
        server.run()
