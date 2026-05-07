import os
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain_anthropic import ChatAnthropic

load_dotenv()

# All models via aicodemirror proxy
gpt_5_5 = ChatOpenAI(model="gpt-5.5", request_timeout=600, temperature=0.2)
gpt_5_4 = ChatOpenAI(model="gpt-5.4", request_timeout=600, temperature=0.2)

# Claude via aicodemirror proxy
claude_sonnet = ChatAnthropic(model="claude-sonnet-4-6", timeout=300, max_tokens=16384, temperature=0.2)
claude_opus = ChatAnthropic(model="claude-opus-4-7", timeout=600, max_tokens=100000, temperature=0.2)

# Gemini proxy currently 503 — fallback to gpt-5.4 for Map layer
gemini_pro = ChatOpenAI(model="gpt-5.4", request_timeout=300, temperature=0.2)
gemini_flash = ChatOpenAI(model="gpt-5.4", request_timeout=300, temperature=0.2)
