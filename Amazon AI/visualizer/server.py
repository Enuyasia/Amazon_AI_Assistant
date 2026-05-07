import os
import sys
import tempfile
from pathlib import Path
from flask import Flask, jsonify, send_file, request, Response

if sys.stdout.encoding and sys.stdout.encoding.lower() not in ("utf-8", "utf8"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from visualizer.graph_parser import parse_langgraph_file

app = Flask(__name__)

state = {
    "current_file": None,
    "graph_data": {"nodes": [], "edges": [], "error": None},
    "last_modified": 0,
    "watch_dir": str(ROOT),
}

TEMPLATE_PATH = Path(__file__).parent / "templates" / "index.html"


def scan_py_files(directory):
    result = []
    skip_dirs = {".venv", "__pycache__", ".git", "node_modules", "visualizer"}
    for root, dirs, files in os.walk(directory):
        dirs[:] = [d for d in dirs if d not in skip_dirs]
        for f in files:
            if f.endswith(".py"):
                rel = os.path.relpath(os.path.join(root, f), directory)
                result.append(rel.replace("\\", "/"))
    return sorted(result)


@app.route("/")
def index():
    html = TEMPLATE_PATH.read_text(encoding="utf-8")
    return Response(html, mimetype="text/html; charset=utf-8")


@app.route("/api/files")
def list_files():
    files = scan_py_files(state["watch_dir"])
    return jsonify({"files": files, "current": state["current_file"]})


@app.route("/api/select", methods=["POST"])
def select_file():
    data = request.get_json()
    rel_path = data.get("file", "")
    full_path = os.path.join(state["watch_dir"], rel_path)
    state["current_file"] = rel_path
    state["graph_data"] = parse_langgraph_file(full_path)
    state["last_modified"] = os.path.getmtime(full_path) if os.path.exists(full_path) else 0
    return jsonify({"ok": True})


@app.route("/api/graph")
def get_graph():
    if state["current_file"]:
        full_path = os.path.join(state["watch_dir"], state["current_file"])
        if os.path.exists(full_path):
            mtime = os.path.getmtime(full_path)
            if mtime != state["last_modified"]:
                state["graph_data"] = parse_langgraph_file(full_path)
                state["last_modified"] = mtime
    return jsonify(state["graph_data"])


@app.route("/api/parse_text", methods=["POST"])
def parse_text():
    data = request.get_json()
    code = data.get("code", "")
    with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as f:
        f.write(code)
        tmp_path = f.name
    try:
        result = parse_langgraph_file(tmp_path)
    finally:
        os.unlink(tmp_path)
    return jsonify(result)


if __name__ == "__main__":
    print("=" * 50)
    print("  LangGraph Visualizer running")
    print("  Open: http://localhost:5678")
    print("=" * 50)
    app.run(host="0.0.0.0", port=5679, debug=False)