import ast
import re
import os
from typing import Optional


def parse_langgraph_file(filepath):
    if not os.path.exists(filepath):
        return {"nodes": [], "edges": [], "error": "File not found: " + filepath}
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            source = f.read()
    except Exception as e:
        return {"nodes": [], "edges": [], "error": str(e)}

    nodes = []
    edges = []
    node_set = set()

    try:
        tree = ast.parse(source)
        visitor = LangGraphVisitor()
        visitor.visit(tree)
        nodes = visitor.nodes
        edges = visitor.edges
        node_set = set(n["id"] for n in nodes)
    except SyntaxError:
        pass

    regex_nodes, regex_edges = parse_with_regex(source)
    for n in regex_nodes:
        if n["id"] not in node_set:
            nodes.append(n)
            node_set.add(n["id"])
    for e in regex_edges:
        if e not in edges:
            edges.append(e)

    for edge in edges:
        for key in ("source", "target"):
            nid = edge.get(key)
            if nid and nid not in node_set and nid not in ("__start__", "__end__", "START", "END"):
                nodes.append({"id": nid, "label": nid, "type": "unknown"})
                node_set.add(nid)

    return {
        "nodes": nodes,
        "edges": edges,
        "error": None,
        "source_file": os.path.basename(filepath),
    }


class LangGraphVisitor(ast.NodeVisitor):
    def __init__(self):
        self.nodes = []
        self.edges = []
        self._node_set = set()
        self._graph_vars = set()

    def visit_Assign(self, node):
        if isinstance(node.value, ast.Call):
            func_name = self._get_call_name(node.value)
            if func_name in ("StateGraph", "MessageGraph", "Graph"):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        self._graph_vars.add(target.id)
        self.generic_visit(node)

    def visit_Expr(self, node):
        if isinstance(node.value, ast.Call):
            self._process_call(node.value)
        self.generic_visit(node)

    def _process_call(self, call_node):
        if not isinstance(call_node.func, ast.Attribute):
            return
        method = call_node.func.attr
        args = call_node.args
        kwargs = {kw.arg: kw.value for kw in call_node.keywords}

        if method == "add_node":
            node_id = self._get_str(args[0]) if args else self._get_str(kwargs.get("node"))
            if node_id and node_id not in self._node_set:
                self.nodes.append({"id": node_id, "label": node_id, "type": "node"})
                self._node_set.add(node_id)

        elif method == "add_edge":
            src = self._get_str(args[0]) if len(args) > 0 else self._get_str(kwargs.get("start_key"))
            tgt = self._get_str(args[1]) if len(args) > 1 else self._get_str(kwargs.get("end_key"))
            if src and tgt:
                self.edges.append({"source": src, "target": tgt, "type": "edge", "label": ""})

        elif method == "add_conditional_edges":
            src = self._get_str(args[0]) if args else self._get_str(kwargs.get("source"))
            if src:
                mapping = None
                if len(args) >= 3:
                    mapping = args[2]
                elif "path_map" in kwargs:
                    mapping = kwargs["path_map"]
                if mapping and isinstance(mapping, ast.Dict):
                    for key, val in zip(mapping.keys, mapping.values):
                        tgt = self._get_str(val)
                        label = self._get_str(key) or "?"
                        if tgt:
                            self.edges.append({"source": src, "target": tgt, "type": "conditional", "label": label})
                else:
                    self.edges.append({"source": src, "target": "?", "type": "conditional", "label": "conditional"})

        elif method == "set_entry_point":
            tgt = self._get_str(args[0]) if args else None
            if tgt:
                self.edges.append({"source": "START", "target": tgt, "type": "edge", "label": ""})

        elif method == "set_finish_point":
            src = self._get_str(args[0]) if args else None
            if src:
                self.edges.append({"source": src, "target": "END", "type": "edge", "label": ""})

    def _get_call_name(self, call_node):
        if isinstance(call_node.func, ast.Name):
            return call_node.func.id
        if isinstance(call_node.func, ast.Attribute):
            return call_node.func.attr
        return ""

    def _get_str(self, node):
        if node is None:
            return None
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name):
            if node.id in ("START", "END"):
                return node.id
            return node.id
        if isinstance(node, ast.Attribute):
            return node.attr
        return None


def parse_with_regex(source):
    nodes = []
    edges = []
    node_set = set()

    for m in re.finditer(r'\.add_node\(\s*["\']([^"\']+)["\']', source):
        nid = m.group(1)
        if nid not in node_set:
            nodes.append({"id": nid, "label": nid, "type": "node"})
            node_set.add(nid)

    for m in re.finditer(r'\.add_edge\(\s*["\']([^"\']+)["\']\s*,\s*["\']([^"\']+)["\']', source):
        edges.append({"source": m.group(1), "target": m.group(2), "type": "edge", "label": ""})

    for m in re.finditer(r'\.add_conditional_edges\(\s*["\']([^"\']+)["\']', source):
        src = m.group(1)
        edges.append({"source": src, "target": "?", "type": "conditional", "label": "conditional"})

    for m in re.finditer(r'\.set_entry_point\(\s*["\']([^"\']+)["\']', source):
        edges.append({"source": "START", "target": m.group(1), "type": "edge", "label": ""})

    for m in re.finditer(r'\.set_finish_point\(\s*["\']([^"\']+)["\']', source):
        edges.append({"source": m.group(1), "target": "END", "type": "edge", "label": ""})

    return nodes, edges