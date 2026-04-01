#!/usr/bin/env python3
"""
Multi-Agent 论文写作系统 — 可视化编排仪表盘 V2
5 阶段串行门控 + 元 Agent (GPT-5.4) + API 自动执行 + 手动窗口支持

用法：
    python dashboard.py
    浏览器打开 http://localhost:9999

环境变量（可选）：
    OPENAI_API_KEY   - GPT-5.4 API key（用于自动节点 + 元 Agent）
    OPENAI_BASE_URL  - 自定义 base URL（默认 https://api.openai.com/v1）
    OPENAI_MODEL     - 自定义模型名（默认 gpt-5.4）
    MOONSHOT_API_KEY  - Kimi API key（可选）
    DASHBOARD_PORT    - 端口号（默认 9999）
"""

import json
import os
import re
import sys
import time
import hashlib
import webbrowser
import threading
from pathlib import Path
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn
from urllib.parse import urlparse

BASE_DIR = Path(__file__).parent
PROMPTS_DIR = BASE_DIR / "prompts"
PORT = int(os.getenv("DASHBOARD_PORT", "9999"))

# 工作区路径（由启动器传入或通过 query 参数指定）
DEFAULT_WORKSPACE = BASE_DIR / "workspace"
CURRENT_WS_ID = os.getenv("WORKSPACE_ID", "")

if CURRENT_WS_ID:
    workspace_dir = DEFAULT_WORKSPACE / CURRENT_WS_ID
else:
    workspace_dir = DEFAULT_WORKSPACE

# API 配置
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "http://10.225.31.12/v1")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-5.4")
MOONSHOT_API_KEY = os.getenv("MOONSHOT_API_KEY", "")

# 阶段文件夹名映射
STAGE_FOLDERS = {
    "stage1": "stage1_选题与文献",
    "stage2": "stage2_实验设计",
    "stage3": "stage3_论文撰写",
    "stage4": "stage4_评审润色",
    "stage5": "stage5_格式文献",
}

# ========== 流水线定义 ==========

STAGES = [
    {"id": "stage1", "name": "选题与相关文献检索", "icon": "📚"},
    {"id": "stage2", "name": "实验设计、实验与分析", "icon": "🔬"},
    {"id": "stage3", "name": "论文撰写", "icon": "✍️"},
    {"id": "stage4", "name": "同行评审与润色", "icon": "🔍"},
    {"id": "stage5", "name": "格式检查与参考文献", "icon": "✅"},
]

# 每个节点的定义
NODES = [
    # ---- 阶段 1 ----
    {"id": "1A", "stage": "stage1", "name": "选题澄清", "model": "gpt5.4", "mode": "manual", "depends_on": [], "prompt_file": "1A_topic_clarify.md"},
    {"id": "1B", "stage": "stage1", "name": "检索词规划", "model": "gpt5.4", "mode": "api", "depends_on": ["1A"], "prompt_file": "1B_search_plan.md"},
    {"id": "1C", "stage": "stage1", "name": "文献搜索", "model": "claude", "mode": "manual", "depends_on": ["1B"], "prompt_file": "1C_literature_search.md"},
    {"id": "1D", "stage": "stage1", "name": "文献验真与去重", "model": "gpt5.4", "mode": "api", "depends_on": ["1C"], "prompt_file": "1D_verify_refs.md"},
    {"id": "1E", "stage": "stage1", "name": "文献综述与Gap识别", "model": "opus4.6", "mode": "manual", "depends_on": ["1D"], "prompt_file": "1E_review_gap.md"},
    {"id": "1G", "stage": "stage1", "name": "阶段经理", "model": "gpt5.4", "mode": "api", "depends_on": ["1E"], "prompt_file": "stage_manager.md", "is_gate": True},
    # ---- 阶段 2 ----
    {"id": "2A", "stage": "stage2", "name": "研究假设与方法设计", "model": "opus4.6", "mode": "manual", "depends_on": ["1G"], "prompt_file": "2A_method_design.md"},
    {"id": "2B", "stage": "stage2", "name": "数据与实验方案设计", "model": "gpt5.4", "mode": "api", "depends_on": ["2A"], "prompt_file": "2B_experiment_plan.md"},
    {"id": "2C", "stage": "stage2", "name": "代码方案生成", "model": "gpt5.4", "mode": "api", "depends_on": ["2B"], "prompt_file": "2C_code_gen.md"},
    {"id": "2D", "stage": "stage2", "name": "结果分析与解释", "model": "opus4.6", "mode": "manual", "depends_on": ["2C"], "prompt_file": "2D_result_analysis.md"},
    {"id": "2E", "stage": "stage2", "name": "阶段经理", "model": "gpt5.4", "mode": "api", "depends_on": ["2D"], "prompt_file": "stage_manager.md", "is_gate": True},
    # ---- 阶段 3 ----
    {"id": "3A", "stage": "stage3", "name": "论文大纲", "model": "gpt5.4", "mode": "api", "depends_on": ["2E"], "prompt_file": "3A_outline.md"},
    {"id": "3B", "stage": "stage3", "name": "Introduction", "model": "sonnet4.6", "mode": "manual", "depends_on": ["3A"], "prompt_file": "3B_introduction.md"},
    {"id": "3C", "stage": "stage3", "name": "Related Work", "model": "sonnet4.6", "mode": "manual", "depends_on": ["3A"], "prompt_file": "3C_related_work.md"},
    {"id": "3D", "stage": "stage3", "name": "Methodology", "model": "sonnet4.6", "mode": "manual", "depends_on": ["3A"], "prompt_file": "3D_methodology.md"},
    {"id": "3E", "stage": "stage3", "name": "Experiments & Results", "model": "gpt5.4", "mode": "api", "depends_on": ["3A"], "prompt_file": "3E_experiments.md"},
    {"id": "3F", "stage": "stage3", "name": "Discussion & Conclusion", "model": "opus4.6", "mode": "manual", "depends_on": ["3E"], "prompt_file": "3F_discussion.md"},
    {"id": "3G", "stage": "stage3", "name": "全文整合", "model": "gpt5.4", "mode": "api", "depends_on": ["3B", "3C", "3D", "3E", "3F"], "prompt_file": "3G_integrate.md"},
    {"id": "3H", "stage": "stage3", "name": "阶段经理", "model": "gpt5.4", "mode": "api", "depends_on": ["3G"], "prompt_file": "stage_manager.md", "is_gate": True},
    # ---- 阶段 4 ----
    {"id": "4A", "stage": "stage4", "name": "同行评审", "model": "opus4.6", "mode": "manual", "depends_on": ["3H"], "prompt_file": "4A_peer_review.md"},
    {"id": "4B", "stage": "stage4", "name": "问题归类", "model": "gpt5.4", "mode": "api", "depends_on": ["4A"], "prompt_file": "4B_classify_issues.md"},
    {"id": "4C", "stage": "stage4", "name": "逐条修改", "model": "sonnet4.6", "mode": "manual", "depends_on": ["4B"], "prompt_file": "4C_revise.md"},
    {"id": "4D", "stage": "stage4", "name": "语言润色", "model": "sonnet4.6", "mode": "manual", "depends_on": ["4C"], "prompt_file": "4D_polish.md"},
    {"id": "4E", "stage": "stage4", "name": "阶段经理", "model": "gpt5.4", "mode": "api", "depends_on": ["4D"], "prompt_file": "stage_manager.md", "is_gate": True},
    # ---- 阶段 5 ----
    {"id": "5A", "stage": "stage5", "name": "格式检查", "model": "gpt5.4", "mode": "api", "depends_on": ["4E"], "prompt_file": "5A_format_check.md"},
    {"id": "5B", "stage": "stage5", "name": "图表检查", "model": "gpt5.4", "mode": "api", "depends_on": [], "prompt_file": "5B_figure_check.md"},
    {"id": "5C", "stage": "stage5", "name": "表格检查", "model": "gpt5.4", "mode": "api", "depends_on": [], "prompt_file": "5C_table_check.md"},
    {"id": "5D", "stage": "stage5", "name": "参考文献插入", "model": "gpt5.4", "mode": "api", "depends_on": [], "prompt_file": "5D_ref_insert.md"},
    {"id": "5E", "stage": "stage5", "name": "参考文献一致性检查", "model": "gpt5.4", "mode": "api", "depends_on": ["5D"], "prompt_file": "5E_ref_consistency.md"},
    {"id": "5F", "stage": "stage5", "name": "终稿整合", "model": "gpt5.4", "mode": "api", "depends_on": ["5A", "5B", "5C", "5E"], "prompt_file": "5F_final_integrate.md"},
    {"id": "5G", "stage": "stage5", "name": "阶段经理", "model": "gpt5.4", "mode": "api", "depends_on": ["5F"], "prompt_file": "stage_manager.md", "is_gate": True},
]

NODE_MAP = {n["id"]: n for n in NODES}
STAGE_MAP = {s["id"]: s for s in STAGES}


# ========== 核心逻辑 ==========

def ensure_workspace():
    workspace_dir.mkdir(exist_ok=True)
    topic_file = workspace_dir / "topic.md"
    if not topic_file.exists():
        topic_file.write_text("在这里写你的研究主题...\n", encoding="utf-8")
    prompt_file = get_topic_chat_prompt_path()
    if not prompt_file.exists():
        prompt_file.write_text(DEFAULT_TOPIC_CHAT_SYSTEM_PROMPT + "\n", encoding="utf-8")


def read_topic():
    p = workspace_dir / "topic.md"
    return p.read_text(encoding="utf-8").strip() if p.exists() else ""


def write_topic(topic: str):
    """写入研究主题到 workspace/<ws_id>/topic.md"""
    topic = (topic or "").strip()
    p = workspace_dir / "topic.md"
    p.write_text(topic + ("\n" if topic and not topic.endswith("\n") else ""), encoding="utf-8")


def load_status():
    p = workspace_dir / "status.json"
    if p.exists():
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_status(status):
    with open(workspace_dir / "status.json", "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, indent=2)


def get_node_dir(node_id):
    """获取节点的工作目录（按阶段分文件夹）"""
    node = NODE_MAP.get(node_id)
    if not node:
        return workspace_dir / node_id
    stage_id = str(node.get("stage", ""))
    stage_folder = STAGE_FOLDERS.get(stage_id, stage_id)
    return workspace_dir / stage_folder / node_id


def read_node_output(node_id):
    p = get_node_dir(node_id) / "output.md"
    if p.exists():
        c = p.read_text(encoding="utf-8").strip()
        return c if len(c) > 5 else None
    return None


def read_node_file(node_id, filename):
    p = get_node_dir(node_id) / filename
    if p.exists():
        return p.read_text(encoding="utf-8").strip()
    return None


def get_system_prompt(node):
    pf = node.get("prompt_file", "")
    if pf:
        p = PROMPTS_DIR / pf
        if p.exists():
            return p.read_text(encoding="utf-8").strip()
    return f"你是{node['name']}助手。"


def get_stage_index(stage_id):
    for i, s in enumerate(STAGES):
        if s["id"] == stage_id:
            return i
    return -1


def is_stage_unlocked(stage_id, status):
    """阶段是否已解锁（前一阶段的门控节点已通过）"""
    idx = get_stage_index(stage_id)
    if idx == 0:
        return True
    prev_stage = STAGES[idx - 1]["id"]
    # 找前一阶段的门控节点
    for n in NODES:
        if n["stage"] == prev_stage and n.get("is_gate"):
            gate_status = status.get(n["id"], {}).get("status", "pending")
            gate_output = read_node_output(n["id"])
            if gate_status == "completed" and gate_output:
                return True
            return False
    # 如果前一阶段没有门控节点，检查所有节点是否完成
    for n in NODES:
        if n["stage"] == prev_stage:
            if status.get(n["id"], {}).get("status") != "completed":
                return False
    return True


def check_node_deps_met(node, status):
    """检查节点的阶段内依赖是否满足"""
    for dep_id in node.get("depends_on", []):
        if status.get(dep_id, {}).get("status") != "completed":
            return False
    return True


def build_user_input(node):
    """为节点拼装用户输入"""
    parts = []

    # 研究主题（1A节点除外，让用户在对话中自由描述研究方向）
    if node["id"] != "1A":
        topic = read_topic()
        if topic and topic != "在这里写你的研究主题...":
            parts.append(f"## 研究主题\n\n{topic}")

    # 上游节点的产出（summary 优先，否则用 output）
    deps = node.get("depends_on", [])
    if deps:
        for dep_id in deps:
            dep_node = NODE_MAP.get(dep_id, {})
            dep_name = dep_node.get("name", dep_id)
            summary = read_node_file(dep_id, "summary.md")
            output = read_node_output(dep_id)
            content = summary or output
            if content:
                parts.append(f"## {dep_name}（{dep_id}）的产出\n\n{content}")
            else:
                parts.append(f"## {dep_name}（{dep_id}）的产出\n\n⚠️ 尚未完成")

    # 如果是阶段内第一个节点且不是阶段1，附加前一阶段的汇总
    if not deps:
        stage_idx = get_stage_index(node["stage"])
        if stage_idx > 0:
            prev_stage = STAGES[stage_idx - 1]["id"]
            # 找前一阶段的门控节点输出
            for n in NODES:
                if n["stage"] == prev_stage and n.get("is_gate"):
                    gate_output = read_node_output(n["id"])
                    if gate_output:
                        parts.append(f"## 上一阶段总结\n\n{gate_output}")
            # 附加前一阶段所有关键产出
            for n in NODES:
                if n["stage"] == prev_stage and not n.get("is_gate"):
                    output = read_node_file(n["id"], "summary.md") or read_node_output(n["id"])
                    if output:
                        parts.append(f"## {n['name']}（{n['id']}）\n\n{output}")

    # 节点特有指令
    sys_prompt = get_system_prompt(node)
    if node.get("is_gate"):
        # 阶段经理需要看本阶段所有产出
        stage_nodes = [n for n in NODES if n["stage"] == node["stage"] and not n.get("is_gate")]
        for sn in stage_nodes:
            output = read_node_output(sn["id"])
            if output:
                parts.append(f"## {sn['name']}（{sn['id']}）\n\n{output[:3000]}")

    return "\n\n---\n\n".join(parts) if parts else "请根据 system prompt 的要求开始工作。"


def get_full_state():
    """计算完整状态"""
    status = load_status()
    stages_data = []

    for stage in STAGES:
        sid = stage["id"]
        unlocked = is_stage_unlocked(sid, status)
        stage_nodes = []
        all_completed = True
        completed_count = 0

        for node in NODES:
            if node["stage"] != sid:
                continue

            nid = node["id"]
            info = status.get(nid, {})
            st = info.get("status", "pending")

            # 自动检测 output.md
            output = read_node_output(nid)
            if output and len(output) > 50 and st not in ("completed",):
                st = "completed"
                status[nid] = {
                    "status": "completed",
                    "completed_at": datetime.now().isoformat(),
                    "char_count": len(output),
                }
                save_status(status)

            deps_met = check_node_deps_met(node, status) and unlocked

            if st != "completed":
                all_completed = False
            else:
                completed_count += 1

            stage_nodes.append({
                "id": nid,
                "name": node["name"],
                "model": node["model"],
                "mode": node["mode"],
                "status": st,
                "deps_met": deps_met,
                "depends_on": node.get("depends_on", []),
                "is_gate": node.get("is_gate", False),
                "has_output": output is not None,
                "char_count": len(output) if output else 0,
            })

        stages_data.append({
            "id": sid,
            "name": stage["name"],
            "icon": stage["icon"],
            "unlocked": unlocked,
            "all_completed": all_completed,
            "completed_count": completed_count,
            "total_count": len(stage_nodes),
            "nodes": stage_nodes,
        })

    return {"topic": read_topic(), "stages": stages_data}


# ========== API 调用 ==========

def call_gpt(system_prompt, user_message, max_tokens=8192):
    """调用 GPT-5.4 API"""
    if not OPENAI_API_KEY:
        return None

    try:
        import urllib.request
        import ssl

        url = f"{OPENAI_BASE_URL}/chat/completions"
        payload = json.dumps({
            "model": OPENAI_MODEL,
            "max_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
        }).encode("utf-8")

        req = urllib.request.Request(url, data=payload, method="POST")
        req.add_header("Authorization", f"Bearer {OPENAI_API_KEY}")
        req.add_header("Content-Type", "application/json")

        # HTTP 不需要 SSL context
        if url.startswith("https"):
            ctx = ssl.create_default_context()
            resp = urllib.request.urlopen(req, timeout=60, context=ctx)
        else:
            resp = urllib.request.urlopen(req, timeout=60)

        with resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data["choices"][0]["message"]["content"]
    except Exception as e:
        print(f"  API 调用失败: {e}")
        return None


def call_gpt_messages(system_prompt, messages, max_tokens=8192):
    """调用 GPT-5.4 API（支持多轮 messages）"""
    if not OPENAI_API_KEY:
        return None

    try:
        import urllib.request
        import ssl

        url = f"{OPENAI_BASE_URL}/chat/completions"
        payload = json.dumps({
            "model": OPENAI_MODEL,
            "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system_prompt}] + messages,
        }).encode("utf-8")

        req = urllib.request.Request(url, data=payload, method="POST")
        req.add_header("Authorization", f"Bearer {OPENAI_API_KEY}")
        req.add_header("Content-Type", "application/json")

        if url.startswith("https"):
            ctx = ssl.create_default_context()
            resp = urllib.request.urlopen(req, timeout=60, context=ctx)
        else:
            resp = urllib.request.urlopen(req, timeout=60)

        with resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data["choices"][0]["message"]["content"]
    except Exception as e:
        print(f"  API 调用失败: {e}")
        return None


DEFAULT_TOPIC_CHAT_SYSTEM_PROMPT = """你是一个科研选题澄清对话助手。你的目标是与用户进行多轮访谈：
1) 先基于用户给出的研究方向做澄清与结构化提问；
2) 每一轮只做必要的追问/建议，并保持对话自然；
3) 避免一次性给出过长最终答案；
4) 当用户的关键信息足够时，引导用户确认“最终研究主题/题目”。

对话风格：中文为主，问题要具体、可回答，并逐步收敛到可验证的研究题目。"""


TOPIC_FINAL_SYSTEM_PROMPT = """你是一个科研选题澄清专家。请你根据下面的多轮对话，生成：
1) topic：一句话或两句话的简短“研究主题/研究题目（中文）”，用于写入 workspace/topic.md；
2) node_output：完整的 1A 输出内容（按 1A_topic_clarify.md 的输出要求：中英文题目、领域定位、研究问题、预期贡献、可行性评估等）。

你必须严格输出 JSON（不能有多余文本）：
{
  "topic": "...",
  "node_output": "..."
}"""


def get_topic_chat_prompt_path():
    return workspace_dir / "topic_chat_system_prompt.md"


def get_topic_chat_system_prompt():
    p = get_topic_chat_prompt_path()
    if p.exists():
        content = p.read_text(encoding="utf-8").strip()
        if content:
            return content
    return DEFAULT_TOPIC_CHAT_SYSTEM_PROMPT


def save_topic_chat_system_prompt(prompt: str):
    prompt = (prompt or "").strip()
    if not prompt:
        raise ValueError("system prompt is empty")
    get_topic_chat_prompt_path().write_text(prompt + "\n", encoding="utf-8")


def reset_topic_chat_system_prompt():
    save_topic_chat_system_prompt(DEFAULT_TOPIC_CHAT_SYSTEM_PROMPT)
    return DEFAULT_TOPIC_CHAT_SYSTEM_PROMPT


def run_meta_agent(current_state):
    """元 Agent：分析当前状态，建议下一步，生成提示词"""
    system_prompt = """你是一个科研项目管理 AI，负责协调一个多 Agent 论文写作系统。

你的职责：
1. 分析当前所有节点的完成状态
2. 判断下一步应该执行哪个节点
3. 为该节点生成完整的提示词（system prompt + user message）
4. 如果需要人工介入，明确说明介入点和注意事项

输出格式（严格 JSON）：
{
  "analysis": "当前进度分析（2-3 句话）",
  "next_node_id": "建议执行的下一个节点 ID",
  "next_node_name": "节点名称",
  "next_node_model": "建议使用的模型",
  "next_node_mode": "api 或 manual",
  "generated_system_prompt": "为该节点生成的 system prompt",
  "generated_user_message": "为该节点生成的 user message（已包含上游产出摘要）",
  "human_notes": "需要人工注意的事项（如果有）",
  "quality_issues": "对已完成节点的质量问题提醒（如果有）"
}"""

    # 精简状态数据
    topic = current_state.get("topic", "")
    stages_summary = []
    for s in current_state.get("stages", []):
        stage_info = {
            "name": s["name"],
            "progress": f"{s['completed_count']}/{s['total_count']}",
        }
        ready_nodes = [n for n in s["nodes"] if n["deps_met"] and n["status"] == "pending"]
        if ready_nodes:
            stage_info["ready_nodes"] = [n["id"] + " " + n["name"] for n in ready_nodes]
        completed_nodes = [n["id"] for n in s["nodes"] if n["status"] == "completed"]
        if completed_nodes:
            stage_info["completed"] = completed_nodes
        stages_summary.append(stage_info)
    
    topic_status = topic if topic and topic != "在这里写你的研究主题..." else "[未设置]"
    user_msg = f"研究主题：{topic_status}\n\n各阶段进度：\n```json\n{json.dumps(stages_summary, ensure_ascii=False, indent=2)}\n```\n\n请分析当前进度，建议下一步应该执行哪个节点。如果主题未设置，请先让用户设置主题。"
    result = call_gpt(system_prompt, user_msg, max_tokens=4096)
    return result


def generate_summary(node_id, node_name, full_output):
    """为节点产出生成压缩摘要，控制下游 context 大小"""
    node_dir = get_node_dir(node_id)
    node_dir.mkdir(parents=True, exist_ok=True)
    if len(full_output) < 800:
        (node_dir / "summary.md").write_text(full_output, encoding="utf-8")
        return

    summary = call_gpt(
        system_prompt="你是一个学术内容摘要助手。将给定内容压缩成 800 字以内的要点摘要。保留所有关键结论、数据、[REF_xxx] 引用标记和结构化信息。去除冗余表述和过渡性语言。输出纯摘要，不要加前缀说明。",
        user_message=f"以下是「{node_name}」节点的完整产出，请压缩：\n\n{full_output[:6000]}",
        max_tokens=1500,
    )
    if summary:
        (node_dir / "summary.md").write_text(summary, encoding="utf-8")
        print(f"  📝 {node_id} summary 已生成（{len(summary)} 字 ← {len(full_output)} 字）")
    else:
        (node_dir / "summary.md").write_text(full_output[:800] + "\n\n[...已截断...]", encoding="utf-8")


def execute_api_node(node_id):
    """执行一个 API 自动节点"""
    node = NODE_MAP.get(node_id)
    if not node:
        return {"ok": False, "error": "节点不存在"}

    system_prompt = get_system_prompt(node)
    user_input = build_user_input(node)

    # 保存 input
    node_dir = get_node_dir(node_id)
    node_dir.mkdir(parents=True, exist_ok=True)
    (node_dir / "input.md").write_text(
        f"## System Prompt\n\n{system_prompt}\n\n---\n\n## User Input\n\n{user_input}",
        encoding="utf-8"
    )

    print(f"  🚀 执行 {node_id} ({node['name']})...")
    result = call_gpt(system_prompt, user_input)

    if result:
        (node_dir / "output.md").write_text(result, encoding="utf-8")
        # 自动生成 summary（控制下游 context 大小）
        generate_summary(node_id, node["name"], result)
        status = load_status()
        status[node_id] = {
            "status": "completed",
            "completed_at": datetime.now().isoformat(),
            "char_count": len(result),
        }
        save_status(status)
        print(f"  ✅ {node_id} 完成（{len(result)} 字）")
        return {"ok": True, "char_count": len(result)}
    else:
        return {"ok": False, "error": "API 调用失败或未配置 API key"}


# ========== Web 界面 ==========

DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Multi-Agent 论文写作系统</title>
<style>
:root {
  --bg: #0d1117; --surface: #161b22; --surface2: #1c2333;
  --border: #30363d; --border-active: #58a6ff;
  --text: #e6edf3; --text2: #8b949e; --text3: #6e7681;
  --green: #3fb950; --green-bg: rgba(63,185,80,0.15);
  --yellow: #d29922; --yellow-bg: rgba(210,153,34,0.15);
  --blue: #58a6ff; --blue-bg: rgba(88,166,255,0.15);
  --red: #f85149; --red-bg: rgba(248,81,73,0.15);
  --purple: #bc8cff; --purple-bg: rgba(188,140,255,0.15);
}
* { margin: 0; padding: 0; box-sizing: border-box; }
body { font-family: -apple-system, BlinkMacSystemFont, 'SF Pro', 'Segoe UI', sans-serif; background: var(--bg); color: var(--text); line-height: 1.5; font-size: 13px; }

/* Header */
.header { padding: 12px 20px; border-bottom: 1px solid var(--border); display: flex; align-items: center; gap: 12px; background: var(--surface); }
.header h1 { font-size: 16px; font-weight: 600; }
.header .topic { color: var(--text2); font-size: 12px; margin-left: auto; max-width: 300px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

/* Quick Actions */
.quick-bar { padding: 10px 20px; background: var(--bg); border-bottom: 1px solid var(--border); display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.btn { display: inline-flex; align-items: center; gap: 5px; padding: 6px 14px; border: none; border-radius: 6px; font-size: 12px; font-weight: 500; cursor: pointer; transition: all 0.2s; }
.btn:hover { transform: translateY(-1px); }
.btn:active { transform: translateY(0); }
.btn-green { background: var(--green); color: #fff; }
.btn-green:hover { box-shadow: 0 0 0 2px var(--green-bg); }
.btn-blue { background: var(--blue); color: #fff; }
.btn-blue:hover { box-shadow: 0 0 0 2px var(--blue-bg); }
.btn-purple { background: var(--purple); color: #fff; }
.btn-purple:hover { box-shadow: 0 0 0 2px var(--purple-bg); }
.btn-outline { background: transparent; border: 1px solid var(--border); color: var(--text2); }
.btn-outline:hover { border-color: var(--blue); color: var(--blue); }
.btn:disabled { opacity: 0.4; cursor: not-allowed; transform: none !important; }

/* Stage Progress */
.stage-bar { display: flex; padding: 8px 20px; gap: 8px; border-bottom: 1px solid var(--border); background: var(--surface); overflow-x: auto; }
.stage-item { flex: 1; min-width: 100px; padding: 10px; border-radius: 8px; text-align: center; font-size: 11px; transition: all 0.2s; border: 1px solid var(--border); position: relative; }
.stage-item:hover:not(.locked) { border-color: var(--border-active); cursor: pointer; }
.stage-item.active { border-color: var(--blue); background: var(--blue-bg); }
.stage-item.locked { opacity: 0.4; cursor: not-allowed; background: var(--surface2); }
.stage-item.completed { border-color: var(--green); background: var(--green-bg); }
.stage-icon { font-size: 16px; margin-bottom: 3px; }
.stage-name { font-weight: 500; color: var(--text); margin-bottom: 2px; }
.stage-count { font-size: 10px; color: var(--text3); }

/* Main Layout */
.main { display: flex; height: calc(100vh - 155px); }

/* Left Panel */
.left-panel { width: 320px; min-width: 320px; border-right: 1px solid var(--border); overflow-y: auto; background: var(--bg); }
.panel-header { padding: 12px 16px; border-bottom: 1px solid var(--border); background: var(--surface); }
.panel-title { font-size: 12px; font-weight: 600; color: var(--text); display: flex; justify-content: space-between; align-items: center; }
.panel-subtitle { font-size: 11px; color: var(--text3); margin-top: 2px; }

.node-list { padding: 8px; }
.node-item { background: var(--surface); border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; margin-bottom: 6px; transition: all 0.15s; }
.node-item:hover { border-color: var(--border-active); }
.node-item.active { border-color: var(--blue); background: var(--blue-bg); }
.node-item.completed { border-left: 3px solid var(--green); }
.node-item.ready { border-left: 3px solid var(--yellow); background: var(--yellow-bg); }
.node-item.blocked { opacity: 0.5; }

.node-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }
.node-id { font-size: 10px; color: var(--text3); background: var(--surface2); padding: 2px 6px; border-radius: 4px; }
.node-name { font-weight: 500; font-size: 12px; flex: 1; margin: 0 8px; }
.node-model { font-size: 10px; padding: 2px 6px; border-radius: 4px; background: var(--purple-bg); color: var(--purple); }
.node-model.api { background: var(--green-bg); color: var(--green); }

.node-status { display: flex; align-items: center; gap: 8px; font-size: 11px; color: var(--text3); margin-bottom: 8px; }
.status-dot { width: 6px; height: 6px; border-radius: 50%; }
.status-dot.completed { background: var(--green); }
.status-dot.ready { background: var(--yellow); }
.status-dot.pending { background: var(--text3); }

.node-actions { display: flex; gap: 6px; flex-wrap: wrap; justify-content: flex-end; }
.node-actions .btn { padding: 4px 10px; font-size: 11px; margin-top: 0; }

/* Right Panel */
.right-panel { flex: 1; overflow-y: auto; padding: 16px 20px; }
.welcome { text-align: center; padding: 60px 20px; color: var(--text3); }
.welcome h2 { font-size: 18px; color: var(--text); margin-bottom: 12px; }
.welcome p { font-size: 13px; line-height: 1.8; max-width: 500px; margin: 0 auto 20px; }
.guide-step { background: var(--surface); border: 1px solid var(--border); border-radius: 8px; padding: 12px 16px; margin-bottom: 10px; text-align: left; }
.guide-step-number { display: inline-block; width: 20px; height: 20px; background: var(--blue); color: #fff; border-radius: 50%; text-align: center; line-height: 20px; font-size: 11px; margin-right: 8px; }
.guide-step-title { font-weight: 500; color: var(--text); }
.guide-step-desc { font-size: 11px; color: var(--text3); margin-left: 28px; margin-top: 4px; }

.detail-card { background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 16px; margin-bottom: 16px; }
.detail-header { display: flex; align-items: center; gap: 10px; margin-bottom: 16px; padding-bottom: 12px; border-bottom: 1px solid var(--border); }
.detail-header h2 { font-size: 15px; margin: 0; }
.badge { display: inline-flex; align-items: center; gap: 4px; padding: 3px 10px; border-radius: 12px; font-size: 11px; font-weight: 500; }
.badge-done { background: var(--green-bg); color: var(--green); }
.badge-ready { background: var(--yellow-bg); color: var(--yellow); }
.badge-wait { background: var(--surface2); color: var(--text3); }

.section { margin-bottom: 16px; }
.section-title { font-size: 11px; font-weight: 600; color: var(--text2); text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 8px; display: flex; align-items: center; gap: 8px; }
.section-title .btn { padding: 3px 8px; font-size: 10px; }

.content-box { background: var(--bg); border: 1px solid var(--border); border-radius: 6px; padding: 12px; font-size: 12px; line-height: 1.7; white-space: pre-wrap; word-break: break-word; max-height: 300px; overflow-y: auto; font-family: 'SF Mono', 'Fira Code', monospace; }
.content-box::-webkit-scrollbar { width: 6px; }
.content-box::-webkit-scrollbar-thumb { background: var(--border); border-radius: 3px; }

.textarea { width: 100%; min-height: 120px; background: var(--bg); border: 1px solid var(--border); border-radius: 6px; padding: 12px; color: var(--text); font-size: 12px; line-height: 1.7; font-family: 'SF Mono', 'Fira Code', monospace; resize: vertical; }
.textarea:focus { outline: none; border-color: var(--blue); }

.action-bar { display: flex; gap: 8px; align-items: center; margin-top: 8px; }
.char-count { font-size: 11px; color: var(--text3); margin-left: auto; }

/* Next Step Panel */
.next-step-panel { background: var(--purple-bg); border: 1px solid var(--purple); border-radius: 10px; padding: 16px; margin-bottom: 16px; }
.next-step-panel h3 { font-size: 13px; color: var(--purple); margin-bottom: 10px; }
.next-step-content { font-size: 12px; line-height: 1.7; }

/* Loading */
.loading { text-align: center; padding: 40px; color: var(--text3); }
.loading-spinner { display: inline-block; width: 24px; height: 24px; border: 2px solid var(--border); border-top-color: var(--blue); border-radius: 50%; animation: spin 1s linear infinite; margin-bottom: 12px; }
@keyframes spin { to { transform: rotate(360deg); } }

/* Toast */
.toast { position: fixed; bottom: 20px; right: 20px; padding: 10px 16px; background: var(--green-bg); border: 1px solid var(--green); color: var(--green); border-radius: 8px; font-size: 12px; opacity: 0; transition: opacity 0.3s; pointer-events: none; z-index: 9999; }
.toast.show { opacity: 1; }
.toast.error { background: var(--red-bg); border-color: var(--red); color: var(--red); }

/* Quick Actions Panel */
.quick-actions { padding: 12px 16px; border-bottom: 1px solid var(--border); background: var(--surface); }
.quick-actions-title { font-size: 11px; font-weight: 600; color: var(--text3); margin-bottom: 8px; }

/* Chat */
.chat-toolbar { display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin-bottom:10px; }
.chat-log {
  background: linear-gradient(180deg, rgba(13,17,23,0.98), rgba(13,17,23,0.92));
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px;
  min-height: 320px;
  max-height: 480px;
  overflow-y: auto;
}
.chat-empty {
  height: 100%; min-height: 290px; display:flex; flex-direction:column; justify-content:center;
  align-items:center; text-align:center; color:var(--text3); padding:20px;
}
.chat-empty-title { font-size:15px; font-weight:600; color:var(--text); margin-bottom:8px; }
.chat-empty-desc { max-width:620px; line-height:1.8; }
.chat-empty-tip {
  margin-top:12px; padding:10px 14px; border-radius:999px; background:var(--surface2);
  color:var(--text2); border:1px solid var(--border); font-size:12px;
}
.chat-message { display:flex; flex-direction:column; margin-bottom:14px; }
.chat-message.user { align-items:flex-end; }
.chat-message.assistant { align-items:flex-start; }
.message-role { font-size:11px; color:var(--text3); margin-bottom:5px; padding:0 4px; }
.message-bubble {
  max-width: min(88%, 880px); padding:12px 14px; border-radius:14px; line-height:1.75;
  white-space:pre-wrap; word-break:break-word; border:1px solid var(--border);
  box-shadow: 0 8px 30px rgba(0,0,0,0.15);
}
.chat-message.user .message-bubble {
  background: linear-gradient(135deg, rgba(88,166,255,0.2), rgba(88,166,255,0.12));
  border-color: rgba(88,166,255,0.55);
}
.chat-message.assistant .message-bubble {
  background: linear-gradient(135deg, rgba(22,27,34,1), rgba(28,35,51,0.95));
}
.prompt-helper {
  font-size:12px; color:var(--text2); line-height:1.7; margin-bottom:10px;
  background: rgba(188,140,255,0.08); border:1px solid rgba(188,140,255,0.35);
  border-radius:8px; padding:10px 12px;
}
.muted-note {
  margin-top:8px; font-size:11px; color:var(--text3); line-height:1.6;
}
</style>
</head>
<body>

<div class="header">
  <button class="btn btn-outline" onclick="window.open('http://localhost:8887', '_blank')" title="返回工作区管理">
    ← 工作区管理
  </button>
  <h1>Multi-Agent 论文写作系统</h1>
  <div style="margin-left:auto; text-align:right; min-width:360px;">
    <div style="font-size:10px; color:var(--text3); margin-bottom:2px;">当前研究主题</div>
    <div id="topicView">
      <div class="topic" id="topicText">加载中...</div>
      <button class="btn btn-outline" style="margin-top:6px; padding:2px 8px; font-size:10px;" onclick="showTopicEditor()">编辑</button>
    </div>
    <div id="topicEdit" style="display:none;">
      <textarea class="textarea" id="topicEditArea" style="min-height:90px; max-height:200px; width:100%;"></textarea>
      <div style="display:flex; gap:8px; justify-content:flex-end; margin-top:6px;">
        <button class="btn btn-green" style="padding:4px 10px; font-size:11px;" onclick="saveTopic()">保存</button>
        <button class="btn btn-outline" style="padding:4px 10px; font-size:11px;" onclick="cancelTopicEdit()">取消</button>
      </div>
    </div>
  </div>
</div>

<div class="quick-bar">
  <button class="btn btn-purple" onclick="runMetaAgent()" id="metaBtn">
    🧠 AI 分析下一步
  </button>
  <button class="btn btn-blue" onclick="goToNextReady()" id="nextBtn">
    ⏭️ 前往下一个待办
  </button>
  <button class="btn btn-outline" onclick="showGuide()">
    📖 使用指南
  </button>
  <span style="margin-left:auto; font-size:11px; color:var(--text3);" id="progressText"></span>
</div>

<div class="stage-bar" id="stageBar"></div>

<div class="main">
  <div class="left-panel">
    <div class="panel-header">
      <div>
        <div class="panel-title">当前阶段节点</div>
        <div class="panel-subtitle" id="stageSubtitle">点击节点查看详情</div>
      </div>
    </div>
    <div class="node-list" id="nodeList">
      <div class="loading">
        <div class="loading-spinner"></div>
        <div>加载中...</div>
      </div>
    </div>
  </div>
  
  <div class="right-panel" id="rightPanel">
    <div class="loading">
      <div class="loading-spinner"></div>
      <div>正在加载...</div>
    </div>
  </div>
</div>

<div class="toast" id="toast"></div>

<script>
let data = {};
let activeNode = null;
let activeStage = null;
let topicChatMessages = [];
let topicChatBusy = false;
let topicChatInited = false;
let topicChatSystemPrompt = '';
let defaultTopicChatSystemPrompt = '';

// 获取当前工作区的 base path
function getBasePath() {
  // 从 URL 解析 /ws/{id}/，支持 /dashboard/ws/{id}/ 代理路径
  const path = window.location.pathname;
  // 匹配 /dashboard/ws/{id} 或 /ws/{id}
  const match = path.match(/(\/dashboard)?\/ws\/[^\/]+/);
  return match ? match[0] : '';
}

function apiUrl(path) {
  return getBasePath() + path;
}

function getDefaultStartMessage() {
  const cur = (data.topic || '').trim();
  if (cur && cur !== '⚠️ 未设置研究主题' && cur !== '在这里写你的研究主题...') {
    return `我的研究方向/初始主题是：${cur}`;
  }
  return '';
}

function updateChatInputCount() {
  const input = document.getElementById('chatInput');
  const counter = document.getElementById('chatInputCount');
  if (input && counter) counter.textContent = `${(input.value || '').length} 字`;
}

function updateChatPromptCount() {
  const input = document.getElementById('chatSystemPromptInput');
  const counter = document.getElementById('chatPromptCount');
  if (input && counter) counter.textContent = `${(input.value || '').length} 字`;
}

function setChatBusy(busy, text='') {
  topicChatBusy = busy;
  const statusEl = document.getElementById('chatBusyText');
  if (statusEl) {
    statusEl.textContent = text || (busy ? 'AI 正在回复...' : '已就绪，可直接聊天');
  }
  ['sendChatBtn', 'finalizeTopicBtn', 'clearChatBtn', 'saveChatPromptBtn', 'resetChatPromptBtn'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.disabled = busy;
  });
}

function primeChatInputWithTopic(force=false) {
  const input = document.getElementById('chatInput');
  const startMsg = getDefaultStartMessage();
  if (!input || !startMsg) return;
  if (force || !(input.value || '').trim()) {
    input.value = startMsg;
    updateChatInputCount();
    input.focus();
  }
}

async function copyTextareaValue(id, btn) {
  const el = document.getElementById(id);
  if (!el) return;
  await navigator.clipboard.writeText(el.value || '');
  const original = btn.textContent;
  btn.textContent = '✓ 已复制';
  setTimeout(() => btn.textContent = original, 1500);
}

async function syncChatPromptFromEditor(showSuccess=true) {
  const input = document.getElementById('chatSystemPromptInput');
  if (!input) return true;
  const prompt = (input.value || '').trim();
  if (!prompt) {
    toast('系统提示词不能为空', 'error');
    return false;
  }
  if (prompt === (topicChatSystemPrompt || '').trim()) return true;
  try {
    const r = await fetch(apiUrl('/api/chat/config'), {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({system_prompt: prompt})
    });
    const d = await r.json();
    if (d.ok) {
      topicChatSystemPrompt = d.system_prompt || prompt;
      input.value = topicChatSystemPrompt;
      updateChatPromptCount();
      if (showSuccess) toast('系统提示词已保存');
      return true;
    }
    toast(d.error || '保存系统提示词失败', 'error');
    return false;
  } catch (e) {
    toast('保存系统提示词失败', 'error');
    return false;
  }
}

async function saveChatSystemPrompt() {
  await syncChatPromptFromEditor(true);
}

async function resetChatPrompt() {
  try {
    const r = await fetch(apiUrl('/api/chat/config/reset'), {method: 'POST'});
    const d = await r.json();
    if (d.ok) {
      topicChatSystemPrompt = d.system_prompt || defaultTopicChatSystemPrompt;
      defaultTopicChatSystemPrompt = d.system_prompt || defaultTopicChatSystemPrompt;
      const input = document.getElementById('chatSystemPromptInput');
      if (input) input.value = topicChatSystemPrompt;
      updateChatPromptCount();
      toast('已恢复默认系统提示词');
    } else {
      toast(d.error || '恢复默认失败', 'error');
    }
  } catch (e) {
    toast('恢复默认失败', 'error');
  }
}

function clearTopicChat(prefill=true) {
  topicChatMessages = [];
  topicChatInited = false;
  renderChatLog();
  if (prefill) primeChatInputWithTopic(true);
  setChatBusy(false, '已清空对话，可重新开始');
}

function handleChatInputKeydown(event) {
  if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') {
    event.preventDefault();
    sendChatMessage();
  }
}

function toast(msg, type='success') {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.className = 'toast show' + (type === 'error' ? ' error' : '');
  setTimeout(() => t.classList.remove('show'), 2500);
}

async function fetchData() {
  try {
    const r = await fetch(apiUrl('/api/status'));
    data = await r.json();
    document.getElementById('topicText').textContent = data.topic || '⚠️ 未设置研究主题';
    updateProgressText();
    renderStageBar();
    renderNodeList();
    if (!activeNode) {
      showWelcome();
    }
  } catch (e) {
    toast('数据加载失败', 'error');
  }
}

function showTopicEditor() {
  const view = document.getElementById('topicView');
  const edit = document.getElementById('topicEdit');
  const cur = document.getElementById('topicText').textContent || '';
  const cleaned = (cur === '⚠️ 未设置研究主题' || cur === '在这里写你的研究主题...') ? '' : cur;
  document.getElementById('topicEditArea').value = cleaned;
  view.style.display = 'none';
  edit.style.display = 'block';
  setTimeout(() => document.getElementById('topicEditArea').focus(), 0);
}

function cancelTopicEdit() {
  const view = document.getElementById('topicView');
  const edit = document.getElementById('topicEdit');
  edit.style.display = 'none';
  view.style.display = 'block';
}

async function saveTopic() {
  const t = document.getElementById('topicEditArea').value.trim();
  if (!t) {
    toast('研究主题不能为空', 'error');
    return;
  }
  try {
    const r = await fetch(apiUrl('/api/topic'), {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({topic: t})
    });
    const d = await r.json();
    if (d.ok) {
      toast('研究主题已保存');
      cancelTopicEdit();
      await fetchData();
    } else {
      toast(d.error || '保存失败', 'error');
    }
  } catch (e) {
    toast('保存失败', 'error');
  }
}

function renderChatLog() {
  const el = document.getElementById('chatLog');
  if (!el) return;
  if (!topicChatMessages || topicChatMessages.length === 0) {
    const starter = getDefaultStartMessage();
    el.innerHTML = `
      <div class="chat-empty">
        <div class="chat-empty-title">系统提示词已经单独分离</div>
        <div class="chat-empty-desc">上面的“系统提示词”只约束 AI 的行为，不会混进聊天记录。你现在可以直接和它对话，也可以先把当前研究主题填入输入框后再发送。</div>
        ${starter ? `<div class="chat-empty-tip">建议开场：${esc(starter)}</div>` : ''}
      </div>
    `;
    return;
  }

  el.innerHTML = topicChatMessages.map(m => {
    const role = m.role === 'user' ? '你' : 'AI';
    const cls = m.role === 'user' ? 'user' : 'assistant';
    return `
      <div class="chat-message ${cls}">
        <div class="message-role">${role}</div>
        <div class="message-bubble">${esc(m.content || '')}</div>
      </div>
    `;
  }).join('');
  el.scrollTop = el.scrollHeight;
}

async function initTopicChat() {
  if (topicChatInited || topicChatBusy) return;
  topicChatInited = true;
  renderChatLog();
  primeChatInputWithTopic(false);
  updateChatInputCount();
  updateChatPromptCount();
  setChatBusy(false, topicChatSystemPrompt ? '系统提示词已加载，可直接聊天' : '请先设置系统提示词');
}

async function sendChatMessage() {
  if (topicChatBusy) return;
  if (!(await syncChatPromptFromEditor(false))) return;
  const inputEl = document.getElementById('chatInput');
  const text = (inputEl.value || '').trim();
  if (!text) {
    toast('先输入你要说的话', 'error');
    return;
  }
  initTopicChat();
  inputEl.value = '';
  updateChatInputCount();

  topicChatMessages.push({role: 'user', content: text});
  renderChatLog();
  setChatBusy(true, 'AI 正在思考...');
  try {
    const r = await fetch(apiUrl('/api/chat/next'), {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({node_id: '1A', messages: topicChatMessages})
    });
    const d = await r.json();
    if (d.ok && d.assistant) {
      topicChatMessages.push({role: 'assistant', content: d.assistant});
      renderChatLog();
    } else {
      toast(d.error || 'AI 回复失败', 'error');
    }
  } catch (e) {
    toast('AI 回复失败', 'error');
  } finally {
    setChatBusy(false, '已就绪，可继续聊天');
    inputEl.focus();
  }
}

async function finalizeTopicFromChat() {
  if (!topicChatMessages || topicChatMessages.length === 0) {
    toast('请先开始对话', 'error');
    return;
  }
  setChatBusy(true, '正在整理最终主题...');
  try {
    const r = await fetch(apiUrl('/api/chat/final'), {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({node_id: '1A', messages: topicChatMessages})
    });
    const d = await r.json();
    if (d.ok) {
      toast('已生成最终主题');
      // 同步到右上角展示
      document.getElementById('topicText').textContent = d.topic || '';
      // 填入 1A 输出框（你可以再编辑后保存）
      const out = document.getElementById('outputArea');
      if (out) {
        out.value = d.node_output || '';
        const count = document.getElementById('charCount');
        if (count) count.textContent = (out.value || '').length + ' 字';
      }
    } else {
      toast(d.error || '生成失败', 'error');
    }
  } catch (e) {
    toast('生成失败', 'error');
  } finally {
    setChatBusy(false, '已生成最终主题，可继续修改或保存');
  }
}

function updateProgressText() {
  if (!data.stages) return;
  const total = data.stages.reduce((sum, s) => sum + s.total_count, 0);
  const completed = data.stages.reduce((sum, s) => sum + s.completed_count, 0);
  document.getElementById('progressText').textContent = `总进度: ${completed}/${total}`;
}

function renderStageBar() {
  const el = document.getElementById('stageBar');
  if (!data.stages) { el.innerHTML = ''; return; }
  el.innerHTML = data.stages.map(s => {
    let cls = 'stage-item';
    if (!s.unlocked) cls += ' locked';
    else if (s.all_completed) cls += ' completed';
    if (activeStage === s.id) cls += ' active';
    
    return `<div class="${cls}" onclick="selectStage('${s.id}')">
      <div class="stage-icon">${s.icon}</div>
      <div class="stage-name">${s.name}</div>
      <div class="stage-count">${s.completed_count}/${s.total_count}</div>
    </div>`;
  }).join('');
  
  if (!activeStage) {
    const firstUnlocked = data.stages.find(s => s.unlocked);
    if (firstUnlocked) selectStage(firstUnlocked.id);
  }
}

function selectStage(sid) {
  const stage = data.stages.find(s => s.id === sid);
  if (!stage || !stage.unlocked) return;
  activeStage = sid;
  activeNode = null;
  renderStageBar();
  renderNodeList();
  document.getElementById('stageSubtitle').textContent = stage.name;
  showWelcome();
}

function renderNodeList() {
  const el = document.getElementById('nodeList');
  if (!data.stages) { el.innerHTML = ''; return; }
  const stage = data.stages.find(s => s.id === activeStage);
  if (!stage) { el.innerHTML = ''; return; }

  // 找出第一个就绪节点
  const firstReadyIndex = stage.nodes.findIndex(n => n.deps_met && n.status !== 'completed');
  
  el.innerHTML = stage.nodes.map((n, index) => {
    let cls = 'node-item';
    if (n.id === activeNode) cls += ' active';
    if (n.status === 'completed') cls += ' completed';
    else if (n.deps_met) cls += ' ready';
    else cls += ' blocked';

    const isReady = n.deps_met && n.status !== 'completed';
    const isCompleted = n.status === 'completed';
    const isFirstReady = index === firstReadyIndex;
    
    let actions = '';
    if (isReady) {
      if (n.mode === 'api') {
        actions = `<button class="btn btn-green" onclick="event.stopPropagation(); executeNode('${n.id}')">⚡ 自动执行</button>`;
      } else {
        actions = `<button class="btn btn-blue" onclick="event.stopPropagation(); selectNode('${n.id}')">📝 开始工作</button>`;
      }
    } else if (isCompleted) {
      actions = `<button class="btn btn-outline" onclick="event.stopPropagation(); selectNode('${n.id}')">👁️ 查看</button>`;
    }

    const statusDot = isCompleted ? 'completed' : (isReady ? 'ready' : 'pending');
    const statusText = isCompleted ? '✓ 已完成' : (isReady ? (isFirstReady ? '● 当前待办' : '● 就绪') : '○ 等待前置');
    
    // 第一个就绪节点添加额外样式
    const readyBadge = isFirstReady && isReady ? `<span style="background:var(--blue); color:#fff; padding:2px 8px; border-radius:10px; font-size:10px; margin-left:8px;">下一步</span>` : '';

    return `<div class="${cls}" onclick="selectNode('${n.id}')">
      <div class="node-header">
        <span class="node-id">${n.id}</span>
        <span class="node-name">${n.name}${readyBadge}</span>
        <span class="node-model ${n.mode}">${n.id === '1A' ? '自选' : n.model} ${n.mode === 'api' ? '⚡' : '✏️'}</span>
      </div>
      <div class="node-status">
        <span class="status-dot ${statusDot}"></span>
        <span>${statusText}</span>
        ${n.char_count > 0 ? `<span style="margin-left:auto">${n.char_count} 字</span>` : ''}
      </div>
      ${actions ? `<div class="node-actions">${actions}</div>` : ''}
    </div>`;
  }).join('');
}

async function selectNode(nid) {
  activeNode = nid;
  renderNodeList();
  const panel = document.getElementById('rightPanel');
  panel.innerHTML = '<div class="loading"><div class="loading-spinner"></div><div>加载节点详情...</div></div>';
  
  try {
    const r = await fetch(apiUrl('/api/node/' + nid));
    const d = await r.json();
    renderDetail(d);
  } catch (e) {
    toast('加载失败', 'error');
  }
}

function renderDetail(d) {
  const panel = document.getElementById('rightPanel');
  const stageData = data.stages.find(s => s.id === activeStage);
  const nodeData = stageData ? stageData.nodes.find(n => n.id === d.id) : null;
  if (!nodeData) return;

  const isReady = nodeData.deps_met && nodeData.status !== 'completed';
  const isCompleted = nodeData.status === 'completed';
  const isApi = d.mode === 'api';

  let badge = '';
  if (isCompleted) badge = '<span class="badge badge-done">✓ 已完成</span>';
  else if (isReady) badge = '<span class="badge badge-ready">● 就绪</span>';
  else badge = '<span class="badge badge-wait">○ 等待前置</span>';

  let html = `
    <div class="detail-card">
      <div class="detail-header">
        <h2>${d.id} ${d.name}</h2>
        ${badge}
        <span class="node-model ${isApi ? 'api' : ''}">${d.id === '1A' ? '自选 Chatbot' : d.model} ${isApi ? '⚡ 自动' : '✏️ 手动'}</span>
      </div>
  `;

  // 选题澄清（1A）简化版：仅提供可复制的提示词
  if (d.id === '1A') {
    const fullPrompt = `${esc(d.system_prompt || '')}\n\n${esc(d.user_input || '')}`.trim();
    html += `
      <div style="margin-bottom:16px; padding:12px; background:var(--blue-bg); border-radius:8px; border:1px solid var(--blue);">
        <div style="font-weight:600; color:var(--blue); margin-bottom:6px;">📝 选题澄清提示词</div>
        <div style="font-size:12px; color:var(--text); line-height:1.7;">
          复制下方提示词，粘贴到你偏好的 Chatbot（如 ChatGPT、Claude、Kimi 等）进行选题讨论。讨论完成后，将结果粘贴到「模型输出」框保存。
        </div>
        <div style="font-size:11px; color:var(--text3); margin-top:8px; padding-top:8px; border-top:1px solid var(--blue); opacity:0.8;">
          💡 模型建议：Claude Sonnet/Opus 或 GPT-4.5/5 在学术选题深度思考上表现更佳
        </div>
      </div>

      <div class="section">
        <div class="section-title">提示词（System Prompt + 用户输入）</div>
        <textarea class="textarea" id="copyPromptArea" style="min-height:300px;" readonly>${fullPrompt}</textarea>
        <div class="action-bar">
          <button class="btn btn-green" onclick="copyTextareaValue('copyPromptArea', this)">📋 复制提示词</button>
          <span class="char-count" id="copyPromptCount">${fullPrompt.length} 字</span>
        </div>
      </div>

      <div class="section">
        <div class="section-title">模型输出（从外部 Chatbot 粘贴结果）</div>
        <textarea class="textarea" id="outputArea" placeholder="将从外部 Chatbot 得到的回复粘贴到这里...">${esc(d.output || '')}</textarea>
        <div class="action-bar">
          <button class="btn btn-green" id="saveOutputBtn_${d.id}" onclick="saveOutput('${d.id}')">💾 保存选题结果</button>
          ${isCompleted ? `<button class="btn btn-outline" onclick="resetNode('${d.id}')" style="color:var(--red)">🔄 重置此节点</button>` : ''}
          <span class="char-count" id="charCount">${d.output ? d.output.length + ' 字' : '0 字'}</span>
        </div>
      </div>
    </div>
    `;

    panel.innerHTML = html;

    // 输出框字符计数
    const ta = document.getElementById('outputArea');
    if (ta) {
      ta.addEventListener('input', function() {
        const count = document.getElementById('charCount');
        if (count) count.textContent = this.value.length + ' 字';
      });
    }
    return;
  }

  // 快捷操作区
  if (isReady && isApi) {
    html += `
      <div style="margin-bottom:16px; padding:12px; background:var(--green-bg); border-radius:6px; border:1px solid var(--green);">
        <div style="font-weight:500; color:var(--green); margin-bottom:8px;">⚡ 此节点可自动执行</div>
        <button class="btn btn-green" onclick="executeNode('${d.id}')">一键执行（API 自动）</button>
      </div>
    `;
  } else if (isReady && !isApi) {
    html += `
      <div style="margin-bottom:16px; padding:12px; background:var(--blue-bg); border-radius:6px; border:1px solid var(--blue);">
        <div style="font-weight:500; color:var(--blue); margin-bottom:8px;">✏️ 此节点需要手动操作</div>
        <div style="font-size:11px; color:var(--text2); margin-bottom:8px;">
          1. 复制 System Prompt → 粘贴到 Claude 窗口系统提示<br>
          2. 复制用户消息 → 粘贴到输入框<br>
          3. 把 AI 回复粘贴到下方「模型输出」框 → 点击保存
        </div>
      </div>
    `;
  }

  // System Prompt
  if (d.system_prompt) {
    html += `
      <div class="section">
        <div class="section-title">
          System Prompt
          <button class="btn btn-outline" onclick="copyText('sp_${d.id}', this)">📋 复制</button>
        </div>
        <div class="content-box" id="sp_${d.id}">${esc(d.system_prompt)}</div>
      </div>
    `;
  }

  // User Input
  if (d.user_input) {
    html += `
      <div class="section">
        <div class="section-title">
          用户消息（已自动拼装上游产出）
          <button class="btn btn-outline" onclick="copyText('ui_${d.id}', this)">📋 复制</button>
        </div>
        <div class="content-box" id="ui_${d.id}">${esc(d.user_input)}</div>
      </div>
    `;
  }

  // Output
  html += `
    <div class="section">
      <div class="section-title">模型输出</div>
      <textarea class="textarea" id="outputArea" placeholder="把模型回复粘贴到这里，然后点击保存...">${esc(d.output || '')}</textarea>
      <div class="action-bar">
        <button class="btn btn-green" onclick="saveOutput('${d.id}')">💾 保存输出</button>
        ${isCompleted ? `<button class="btn btn-outline" onclick="resetNode('${d.id}')" style="color:var(--red)">🔄 重置此节点</button>` : ''}
        <span class="char-count" id="charCount">${d.output ? d.output.length + ' 字' : '0 字'}</span>
      </div>
    </div>
    </div>
  `;

  panel.innerHTML = html;
  
  const ta = document.getElementById('outputArea');
  if (ta) {
    ta.addEventListener('input', function() {
      const count = document.getElementById('charCount');
      if (count) count.textContent = this.value.length + ' 字';
    });
  }
}

function showWelcome() {
  const panel = document.getElementById('rightPanel');
  
  // 找到第一个就绪的节点
  let firstReadyNode = null;
  let firstReadyStage = null;
  if (data.stages) {
    for (const stage of data.stages) {
      if (!stage.unlocked) continue;
      for (const n of stage.nodes) {
        if (n.deps_met && n.status !== 'completed') {
          firstReadyNode = n;
          firstReadyStage = stage;
          break;
        }
      }
      if (firstReadyNode) break;
    }
  }
  
  // 判断是否还没开始（没有 completed 节点）
  const hasStarted = data.stages && data.stages.some(s => s.nodes.some(n => n.status === 'completed'));
  const topicSet = data.topic && data.topic !== '⚠️ 未设置研究主题' && data.topic !== '在这里写你的研究主题...';
  
  let actionHtml = '';
  if (!hasStarted && !topicSet) {
    // 完全没开始，提示设置主题
    actionHtml = `
      <div style="background:var(--yellow-bg); border:1px solid var(--yellow); border-radius:10px; padding:20px; margin:20px 0;">
        <div style="font-size:16px; font-weight:600; color:var(--yellow); margin-bottom:10px;">🚀 第一步：确定研究选题</div>
        <div style="font-size:13px; color:var(--text); line-height:1.7; margin-bottom:15px;">
          你还没有设置研究主题。请先填写你的研究方向，然后让 GPT 帮你收敛成具体的研究题目。
        </div>
        <button class="btn btn-purple" onclick="startTopicClarify()" style="font-size:14px; padding:10px 24px;">
          📝 开始确定选题
        </button>
      </div>
    `;
  } else if (firstReadyNode) {
    // 有就绪节点
    const isApi = firstReadyNode.mode === 'api';
    actionHtml = `
      <div style="background:var(--blue-bg); border:1px solid var(--blue); border-radius:10px; padding:20px; margin:20px 0;">
        <div style="font-size:16px; font-weight:600; color:var(--blue); margin-bottom:10px;">⏭️ 当前待办：${firstReadyNode.name}</div>
        <div style="font-size:13px; color:var(--text); line-height:1.7; margin-bottom:15px;">
          节点 ${firstReadyNode.id} 已就绪${isApi ? '，可以一键自动执行' : '，需要你手动操作'}。
        </div>
        <button class="btn ${isApi ? 'btn-green' : 'btn-blue'}" onclick="selectStage('${firstReadyStage.id}'); selectNode('${firstReadyNode.id}');" style="font-size:14px; padding:10px 24px;">
          ${isApi ? '⚡ 一键执行' : '📝 开始工作'}
        </button>
      </div>
    `;
  } else {
    // 都完成了
    actionHtml = `
      <div style="background:var(--green-bg); border:1px solid var(--green); border-radius:10px; padding:20px; margin:20px 0;">
        <div style="font-size:16px; font-weight:600; color:var(--green);">🎉 所有节点已完成！</div>
      </div>
    `;
  }
  
  panel.innerHTML = `
    <div class="welcome">
      <h2>欢迎使用 Multi-Agent 论文写作系统</h2>
      <p style="color:var(--text2);">5 个阶段 · 31 个节点 · 从选题到终稿全程辅助</p>
      
      ${actionHtml}
      
      <div style="max-width:600px; margin:30px auto 0; text-align:left; border-top:1px solid var(--border); padding-top:20px;">
        <div style="font-size:12px; font-weight:600; color:var(--text3); margin-bottom:12px;">📖 使用说明</div>
        
        <div style="display:grid; grid-template-columns:1fr 1fr; gap:12px; font-size:11px; color:var(--text2);">
          <div style="background:var(--surface); padding:12px; border-radius:8px;">
            <div style="font-weight:500; color:var(--text); margin-bottom:6px;">⚡ 自动节点</div>
            <div>GPT-5.4 自动执行，无需人工干预</div>
          </div>
          <div style="background:var(--surface); padding:12px; border-radius:8px;">
            <div style="font-weight:500; color:var(--text); margin-bottom:6px;">✏️ 手动节点</div>
            <div>需要你复制提示词到 Claude 窗口执行</div>
          </div>
          <div style="background:var(--surface); padding:12px; border-radius:8px;">
            <div style="font-weight:500; color:var(--text); margin-bottom:6px;">🔗 数据流转</div>
            <div>上游产出自动拼装给下游节点</div>
          </div>
          <div style="background:var(--surface); padding:12px; border-radius:8px;">
            <div style="font-weight:500; color:var(--text); margin-bottom:6px;">🚧 阶段门控</div>
            <div>完成当前阶段才能进入下一阶段</div>
          </div>
        </div>
      </div>
    </div>
  `;
}

function startTopicClarify() {
  // 直接选 stage1 和 1A
  selectStage('stage1');
  setTimeout(() => selectNode('1A'), 100);
}

function showGuide() {
  showWelcome();
}

function goToNextReady() {
  if (!data.stages) { toast('数据加载中，请稍候'); return; }
  for (const stage of data.stages) {
    if (!stage.unlocked) continue;
    for (const n of stage.nodes) {
      if (n.deps_met && n.status !== 'completed') {
        selectStage(stage.id);
        selectNode(n.id);
        return;
      }
    }
  }
  toast('所有节点已完成！');
}

function esc(s) { 
  if (!s) return ''; 
  const d = document.createElement('div'); 
  d.textContent = s; 
  return d.innerHTML; 
}

async function copyText(elId, btn) {
  const text = document.getElementById(elId).textContent;
  await navigator.clipboard.writeText(text);
  const original = btn.textContent;
  btn.textContent = '✓ 已复制';
  setTimeout(() => btn.textContent = original, 1500);
}

async function saveOutput(id) {
  const text = document.getElementById('outputArea').value.trim();
  if (!text) { toast('内容不能为空', 'error'); return; }
  
  const btn = document.getElementById('saveOutputBtn_' + id);
  if (btn) btn.textContent = '保存中...';
  
  try {
    const r = await fetch(apiUrl('/api/save/' + id), {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({output: text}),
    });
    const d = await r.json();
    if (d.ok) { 
      toast('已保存 (' + text.length + ' 字)'); 
      await fetchData(); 
      selectNode(id); 
    } else {
      toast('保存失败', 'error');
    }
  } catch (e) {
    toast('保存失败', 'error');
  } finally {
    if (btn) btn.textContent = '💾 保存输出';
  }
}

async function resetNode(id) {
  if (!confirm('确定要重置此节点吗？这将清除已保存的输出。')) return;
  try {
    await fetch(apiUrl('/api/reset/' + id), {method: 'POST'});
    toast('已重置');
    await fetchData();
    selectNode(id);
  } catch (e) {
    toast('重置失败', 'error');
  }
}

async function executeNode(id) {
  toast('正在执行，请稍候...');
  try {
    const r = await fetch(apiUrl('/api/execute/' + id), {method: 'POST'});
    const d = await r.json();
    if (d.ok) { 
      toast('执行完成 (' + d.char_count + ' 字)'); 
      await fetchData();
      selectNode(id);
    } else { 
      toast('执行失败: ' + (d.error || '未知错误'), 'error'); 
    }
  } catch (e) {
    toast('执行失败', 'error');
  }
}

async function runMetaAgent() {
  const btn = document.getElementById('metaBtn');
  const panel = document.getElementById('rightPanel');
  
  btn.disabled = true;
  const originalText = btn.textContent;
  btn.textContent = '🧠 分析中...';
  
  panel.innerHTML = `
    <div class="loading">
      <div class="loading-spinner"></div>
      <div>🧠 AI 正在分析当前进度，请稍候...</div>
      <div style="font-size:11px; color:var(--text3); margin-top:8px;">约需 10-30 秒</div>
    </div>
  `;

  try {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 65000);
    
    const r = await fetch(apiUrl('/api/meta'), {
      method: 'POST',
      signal: controller.signal
    });
    clearTimeout(timeout);
    
    const d = await r.json();
    btn.disabled = false;
    btn.textContent = originalText;

    if (d.ok && d.result) {
      panel.innerHTML = `
        <div class="next-step-panel">
          <h3>🧠 AI 分析结果</h3>
          <div class="next-step-content">${esc(d.result)}</div>
        </div>
        <div style="text-align:center; margin-top:16px;">
          <button class="btn btn-blue" onclick="goToNextReady()">⏭️ 前往建议的节点</button>
        </div>
      `;
    } else {
      toast(d.error || '分析失败', 'error');
      showWelcome();
    }
  } catch (e) {
    btn.disabled = false;
    btn.textContent = originalText;
    if (e.name === 'AbortError') {
      toast('请求超时', 'error');
      panel.innerHTML = '<div class="loading">⏱️ 请求超时（60秒），请重试</div>';
    } else {
      toast('请求失败', 'error');
      showWelcome();
    }
  }
}

// 初始化
fetchData();
setInterval(fetchData, 5000);
</script>

</body>
</html>"""


# ========== HTTP Handler ==========

class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass
    
    def get_workspace(self):
        """从 URL path 解析工作区 ID"""
        path = urlparse(self.path).path
        # 格式: /ws/{id}/ 或 /ws/{id}/api/xxx
        parts = path.strip('/').split('/')
        if len(parts) >= 2 and parts[0] == 'ws':
            ws_id = parts[1]
            ws_path = DEFAULT_WORKSPACE / ws_id
            if ws_path.exists():
                return ws_path, ws_id
        # 默认工作区
        return workspace_dir, "default"
    
    def get_relative_path(self):
        """获取相对于工作区的路径"""
        path = urlparse(self.path).path
        parts = path.strip('/').split('/')
        if len(parts) >= 2 and parts[0] == 'ws':
            # /ws/{id}/api/xxx -> /api/xxx
            return '/' + '/'.join(parts[2:]) if len(parts) > 2 else '/'
        return path

    def do_GET(self):
        global workspace_dir
        # 临时设置工作区
        original_workspace = workspace_dir
        workspace_dir, ws_id = self.get_workspace()
        
        try:
            rel_path = self.get_relative_path()
            
            if rel_path == "/" or rel_path == "":
                self._html(DASHBOARD_HTML)
            elif rel_path == "/api/status":
                self._json(get_full_state())
            elif rel_path.startswith("/api/node/"):
                nid = rel_path.split("/")[-1]
                node = NODE_MAP.get(nid)
                if not node:
                    self._json({"error": "not found"}, 404)
                    return
                self._json({
                    "id": nid,
                    "name": node["name"],
                    "model": node["model"],
                    "mode": node["mode"],
                    "is_gate": node.get("is_gate", False),
                    "system_prompt": get_system_prompt(node),
                    "chat_system_prompt": get_topic_chat_system_prompt() if nid == "1A" else None,
                    "default_chat_system_prompt": DEFAULT_TOPIC_CHAT_SYSTEM_PROMPT if nid == "1A" else None,
                    "user_input": build_user_input(node),
                    "output": read_node_output(nid),
                })
            elif rel_path == "/api/chat/config":
                self._json({
                    "system_prompt": get_topic_chat_system_prompt(),
                    "default_system_prompt": DEFAULT_TOPIC_CHAT_SYSTEM_PROMPT,
                })
            else:
                self._text("Not Found", 404)
        finally:
            workspace_dir = original_workspace

    def do_POST(self):
        global workspace_dir
        original_workspace = workspace_dir
        workspace_dir, ws_id = self.get_workspace()
        rel_path = self.get_relative_path()
        body = self._read_body()

        try:
            if rel_path == "/api/topic":
                data = json.loads(body) if body else {}
                t = (data.get("topic") or "").strip()
                if not t:
                    self._json({"ok": False, "error": "topic is empty"}, 400)
                    return
                write_topic(t)
                self._json({"ok": True})
                return

            if rel_path == "/api/chat/config":
                data = json.loads(body) if body else {}
                prompt = (data.get("system_prompt") or "").strip()
                if not prompt:
                    self._json({"ok": False, "error": "system prompt is empty"}, 400)
                    return
                save_topic_chat_system_prompt(prompt)
                self._json({"ok": True, "system_prompt": get_topic_chat_system_prompt()})
                return

            if rel_path == "/api/chat/config/reset":
                prompt = reset_topic_chat_system_prompt()
                self._json({"ok": True, "system_prompt": prompt})
                return

            if rel_path == "/api/chat/next":
                data = json.loads(body) if body else {}
                nid = data.get("node_id", "1A")
                node = NODE_MAP.get(nid)  # 目前仅对 1A 使用

                msgs_in = data.get("messages", [])
                msgs = []
                if isinstance(msgs_in, list):
                    for m in msgs_in:
                        if not isinstance(m, dict):
                            continue
                        role = m.get("role", "")
                        content = (m.get("content", "") or "").strip()
                        if role in ("user", "assistant") and content:
                            msgs.append({"role": role, "content": content})

                assistant = call_gpt_messages(get_topic_chat_system_prompt(), msgs, max_tokens=1024)
                if assistant:
                    self._json({"ok": True, "assistant": assistant})
                else:
                    self._json({"ok": False, "error": "API call failed or key not configured"}, 500)
                return

            if rel_path == "/api/chat/final":
                data = json.loads(body) if body else {}
                msgs_in = data.get("messages", [])

                msgs = []
                if isinstance(msgs_in, list):
                    for m in msgs_in:
                        if not isinstance(m, dict):
                            continue
                        role = m.get("role", "")
                        content = (m.get("content", "") or "").strip()
                        if role in ("user", "assistant") and content:
                            msgs.append({"role": role, "content": content})

                transcript_parts = []
                for m in msgs:
                    if m["role"] == "user":
                        transcript_parts.append(f"用户：{m['content']}")
                    else:
                        transcript_parts.append(f"助手：{m['content']}")
                transcript = "\n".join(transcript_parts)

                user_message = f"下面是对话记录：\n{transcript}\n\n请生成最终选题的 JSON。"
                result = call_gpt(TOPIC_FINAL_SYSTEM_PROMPT, user_message, max_tokens=2048)

                topic = ""
                node_output = ""
                if result:
                    try:
                        obj = json.loads(result)
                        topic = (obj.get("topic") or "").strip()
                        node_output = (obj.get("node_output") or "").strip()
                    except Exception:
                        # 兜底：没有严格 JSON 时，把整段当作输出
                        node_output = result.strip()
                        topic = node_output.splitlines()[0].strip() if node_output else ""

                if not topic:
                    self._json({"ok": False, "error": "failed to generate topic"}, 500)
                    return

                if node_output:
                    write_topic(topic)
                else:
                    write_topic(topic)

                self._json({"ok": True, "topic": topic, "node_output": node_output})
                return

            if rel_path.startswith("/api/save/"):
                nid = rel_path.split("/")[-1]
                data = json.loads(body) if body else {}
                output = data.get("output", "").strip()
                if not output:
                    self._json({"ok": False, "error": "empty"})
                    return
                d = get_node_dir(nid)
                d.mkdir(parents=True, exist_ok=True)
                (d / "output.md").write_text(output, encoding="utf-8")
                node = NODE_MAP.get(nid)
                if node:
                    threading.Thread(
                        target=generate_summary,
                        args=(nid, node["name"], output),
                        daemon=True,
                    ).start()
                status = load_status()
                status[nid] = {"status": "completed", "completed_at": datetime.now().isoformat(), "char_count": len(output)}
                save_status(status)
                print(f"  ✅ {nid} 已保存（{len(output)} 字）")
                self._json({"ok": True})

            elif rel_path.startswith("/api/reset/"):
                nid = rel_path.split("/")[-1]
                p = get_node_dir(nid) / "output.md"
                if p.exists():
                    p.unlink()
                status = load_status()
                status[nid] = {"status": "pending"}
                save_status(status)
                print(f"  🔄 {nid} 已重置")
                self._json({"ok": True})

            elif rel_path.startswith("/api/execute/"):
                nid = rel_path.split("/")[-1]
                result = execute_api_node(nid)
                self._json(result)

            elif rel_path == "/api/meta":
                state = get_full_state()
                result = run_meta_agent(state)
                if result:
                    self._json({"ok": True, "result": result})
                else:
                    self._json({"ok": False, "error": "API key 未配置或调用失败"})

            else:
                self._text("Not Found", 404)
        finally:
            workspace_dir = original_workspace

    def _read_body(self):
        cl = int(self.headers.get("Content-Length", 0))
        return self.rfile.read(cl).decode("utf-8") if cl > 0 else ""

    def _json(self, data, code=200):
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def _html(self, content):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(content.encode("utf-8"))

    def _text(self, content, code=200):
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(content.encode("utf-8"))

class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
    # 每个请求独立线程，避免卡住导致前端一直转圈
    daemon_threads = True


# ========== 启动 ==========

def main():
    ensure_workspace()

    print("=" * 58)
    print("  Multi-Agent 论文写作系统 — 可视化仪表盘 V2")
    print("=" * 58)
    print()
    print(f"  仪表盘:  http://localhost:{PORT}")
    print(f"  工作区:  {workspace_dir}")
    print()

    has_key = bool(OPENAI_API_KEY)
    print(f"  GPT API: {'✅ 已配置' if has_key else '❌ 未配置（自动节点不可用）'}")
    print(f"  模型:    {OPENAI_MODEL}")
    print()

    total = len(NODES)
    api_count = sum(1 for n in NODES if n["mode"] == "api")
    manual_count = total - api_count
    print(f"  总节点:  {total}（🟢 自动 {api_count} / 🟡 手动 {manual_count}）")
    print()

    if not has_key:
        print("  提示: 设置 OPENAI_API_KEY 环境变量可启用自动节点")
        print("  export OPENAI_API_KEY='sk-...'")
        print()

    print("  按 Ctrl+C 退出")
    print("=" * 58)

    # 默认关闭自动打开浏览器（避免触发 osascript/浏览器探测问题，影响请求处理稳定性）
    # 如需自动打开：AUTO_OPEN_BROWSER=1
    if os.getenv("AUTO_OPEN_BROWSER", "0") == "1":
        threading.Timer(1.0, lambda: webbrowser.open(f"http://localhost:{PORT}")).start()

    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已退出。")
        server.server_close()


if __name__ == "__main__":
    main()
