"""Quick connectivity check for the 3 models used in BSR debate."""
import sys
import os
import asyncio
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

if sys.platform.startswith("win"):
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from models import gpt_5_4, gpt_5_5, claude_sonnet
from langchain_core.messages import HumanMessage

PING = "Reply with exactly the word 'pong' and nothing else."


async def ping(name, llm):
    t0 = time.time()
    try:
        resp = await asyncio.wait_for(
            llm.ainvoke([HumanMessage(content=PING)]),
            timeout=30,
        )
        dt = time.time() - t0
        content = (resp.content or "").strip()
        ok = "pong" in content.lower()
        print(f"[{name}] {'OK' if ok else 'WEIRD'} ({dt:.1f}s) -> {content[:80]!r}")
        return ok
    except asyncio.TimeoutError:
        print(f"[{name}] TIMEOUT after {time.time()-t0:.1f}s")
        return False
    except Exception as e:
        print(f"[{name}] ERROR ({time.time()-t0:.1f}s): {type(e).__name__}: {e}")
        return False


async def main():
    results = await asyncio.gather(
        ping("gpt-5.4    ", gpt_5_4),
        ping("gpt-5.5    ", gpt_5_5),
        ping("sonnet-4-6 ", claude_sonnet),
    )
    ok = sum(results)
    print(f"\n{ok}/3 models reachable")
    return 0 if ok == 3 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
