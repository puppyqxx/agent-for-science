#!/usr/bin/env python3
"""
Multi-Agent 论文写作系统 — 工作区启动器
管理多个论文项目，每个工作区对应一篇独立的论文

用法：
    python launcher.py
    然后浏览器打开 http://localhost:8887
"""

import json
import os
import sys
import time
import webbrowser
import threading
from pathlib import Path
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn
from urllib.parse import urlparse, parse_qs

BASE_DIR = Path(__file__).parent
WORKSPACE_ROOT = BASE_DIR / "workspace"
PORT = 8887
DASHBOARD_PORT = int(os.getenv("DASHBOARD_PORT", "9999"))

# API 配置（复用dashboard的配置）
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "http://10.225.31.12/v1")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-5.4")

def ensure_workspace_root():
    WORKSPACE_ROOT.mkdir(exist_ok=True)
    index_file = WORKSPACE_ROOT / "_index.json"
    if not index_file.exists():
        with open(index_file, "w", encoding="utf-8") as f:
            json.dump({"workspaces": []}, f, ensure_ascii=False, indent=2)

def load_index():
    with open(WORKSPACE_ROOT / "_index.json", "r", encoding="utf-8") as f:
        return json.load(f)

def save_index(index):
    with open(WORKSPACE_ROOT / "_index.json", "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=2)

def get_workspace_list():
    index = load_index()
    workspaces = []
    for ws in index.get("workspaces", []):
        ws_dir = WORKSPACE_ROOT / ws["id"]
        if ws_dir.exists():
            # 计算进度
            status_file = ws_dir / "status.json"
            completed = 0
            total = 31
            if status_file.exists():
                try:
                    with open(status_file, "r", encoding="utf-8") as f:
                        status = json.load(f)
                    completed = sum(1 for v in status.values() if v.get("status") == "completed")
                except:
                    pass
            
            # 读取主题
            topic_file = ws_dir / "topic.md"
            topic = ""
            if topic_file.exists():
                topic = topic_file.read_text(encoding="utf-8").strip()[:50]
            
            workspaces.append({
                "id": ws["id"],
                "name": ws.get("name", "未命名"),
                "topic": topic or "（未设置主题）",
                "created_at": ws.get("created_at", ""),
                "updated_at": ws.get("updated_at", ""),
                "progress": f"{completed}/{total}",
                "completed": completed,
            })
    # 按更新时间倒序
    workspaces.sort(key=lambda x: x["updated_at"], reverse=True)
    return workspaces

def create_workspace(name, topic=""):
    """创建新工作区"""
    ws_id = f"ws_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    ws_dir = WORKSPACE_ROOT / ws_id
    ws_dir.mkdir(parents=True, exist_ok=True)
    
    # 创建初始文件
    (ws_dir / "topic.md").write_text(topic or "在这里写你的研究主题...\n", encoding="utf-8")
    
    # 添加到索引
    index = load_index()
    index["workspaces"].append({
        "id": ws_id,
        "name": name,
        "created_at": datetime.now().isoformat(),
        "updated_at": datetime.now().isoformat(),
    })
    save_index(index)
    
    return ws_id

def delete_workspace(ws_id):
    """删除工作区"""
    import shutil
    ws_dir = WORKSPACE_ROOT / ws_id
    if ws_dir.exists():
        shutil.rmtree(ws_dir)
    
    index = load_index()
    index["workspaces"] = [w for w in index["workspaces"] if w["id"] != ws_id]
    save_index(index)


# ========== Chatbot 功能 ==========

CHAT_HISTORY_FILE = WORKSPACE_ROOT / ".chat_history.json"

def load_chat_history():
    """加载聊天历史"""
    if CHAT_HISTORY_FILE.exists():
        try:
            with open(CHAT_HISTORY_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            pass
    return []

def save_chat_history(messages):
    """保存聊天历史"""
    try:
        with open(CHAT_HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(messages[-100:], f, ensure_ascii=False, indent=2)  # 只保留最近100条
    except:
        pass

def call_gpt_stream(messages, max_tokens=4096):
    """调用 GPT-5.4 API（流式）"""
    if not OPENAI_API_KEY:
        return None
    
    try:
        import urllib.request
        
        url = f"{OPENAI_BASE_URL}/chat/completions"
        payload = json.dumps({
            "model": OPENAI_MODEL,
            "max_tokens": max_tokens,
            "messages": messages,
            "stream": True
        }).encode("utf-8")
        
        req = urllib.request.Request(url, data=payload, method="POST")
        req.add_header("Authorization", f"Bearer {OPENAI_API_KEY}")
        req.add_header("Content-Type", "application/json")
        
        with urllib.request.urlopen(req, timeout=60) as response:
            full_content = ""
            for line in response:
                line = line.decode("utf-8").strip()
                if line.startswith("data: "):
                    data = line[6:]
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                        delta = chunk.get("choices", [{}])[0].get("delta", {})
                        if "content" in delta:
                            full_content += delta["content"]
                    except:
                        pass
            return full_content
    except Exception as e:
        print(f"GPT调用错误: {e}")
        return None

# ========== Web 界面 ==========

LAUNCHER_HTML = r"""
<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>论文写作系统 - 工作区管理</title>
<style>
:root {
  --bg: #0d1117; --surface: #161b22; --surface2: #1c2333;
  --border: #30363d; --border-active: #58a6ff;
  --text: #e6edf3; --text2: #8b949e; --text3: #6e7681;
  --green: #3fb950; --green-bg: rgba(63,185,80,0.15);
  --blue: #58a6ff; --blue-bg: rgba(88,166,255,0.15);
  --red: #f85149; --red-bg: rgba(248,81,73,0.15);
}
* { margin: 0; padding: 0; box-sizing: border-box; }
body { font-family: -apple-system, BlinkMacSystemFont, 'SF Pro', 'Segoe UI', sans-serif; background: var(--bg); color: var(--text); line-height: 1.5; font-size: 13px; }

.header { padding: 20px 30px; border-bottom: 1px solid var(--border); background: var(--surface); }
.header h1 { font-size: 20px; font-weight: 600; }
.header p { color: var(--text2); font-size: 13px; margin-top: 4px; }

.container { max-width: 1000px; margin: 0 auto; padding: 30px; }

.actions { margin-bottom: 24px; display: flex; gap: 12px; flex-wrap: wrap; }
.btn { display: inline-flex; align-items: center; gap: 6px; padding: 10px 20px; border: none; border-radius: 8px; font-size: 14px; font-weight: 500; cursor: pointer; transition: all 0.2s; }
.btn:hover { transform: translateY(-1px); }
.btn-green { background: var(--green); color: #fff; }
.btn-green:hover { box-shadow: 0 0 0 3px var(--green-bg); }
.btn-blue { background: var(--blue); color: #fff; }
.btn-blue:hover { box-shadow: 0 0 0 3px var(--blue-bg); }
.btn-outline { background: transparent; border: 1px solid var(--border); color: var(--text2); }
.btn-outline:hover { border-color: var(--red); color: var(--red); }

.workspace-list { display: grid; gap: 12px; }

.workspace-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 20px;
  display: flex;
  align-items: center;
  gap: 16px;
  transition: all 0.2s;
}
.workspace-card:hover { border-color: var(--border-active); transform: translateX(4px); }
.workspace-card.active { border-color: var(--blue); background: var(--blue-bg); }

.ws-icon { font-size: 32px; }
.ws-info { flex: 1; }
.ws-name { font-size: 16px; font-weight: 600; margin-bottom: 4px; }
.ws-topic { font-size: 12px; color: var(--text2); margin-bottom: 6px; }
.ws-meta { font-size: 11px; color: var(--text3); display: flex; gap: 16px; }

.ws-progress { text-align: center; min-width: 80px; }
.ws-progress-number { font-size: 20px; font-weight: 600; color: var(--green); }
.ws-progress-label { font-size: 11px; color: var(--text3); }

.ws-actions { display: flex; gap: 8px; }
.ws-actions .btn { padding: 6px 14px; font-size: 12px; }

.empty-state {
  text-align: center;
  padding: 60px 20px;
  color: var(--text3);
}
.empty-state-icon { font-size: 48px; margin-bottom: 16px; }
.empty-state h3 { font-size: 16px; color: var(--text); margin-bottom: 8px; }
.empty-state p { font-size: 13px; margin-bottom: 20px; }

/* Modal */
.modal-overlay {
  position: fixed;
  top: 0; left: 0; right: 0; bottom: 0;
  background: rgba(0,0,0,0.7);
  display: none;
  align-items: center;
  justify-content: center;
  z-index: 9999;
}
.modal-overlay.show { display: flex; }

.modal {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 24px;
  width: 90%;
  max-width: 500px;
}
.modal h2 { font-size: 16px; margin-bottom: 16px; }

.form-group { margin-bottom: 16px; }
.form-group label { display: block; font-size: 12px; color: var(--text2); margin-bottom: 6px; }
.form-group input,
.form-group textarea {
  width: 100%;
  background: var(--bg);
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: 10px 12px;
  color: var(--text);
  font-size: 13px;
}
.form-group input:focus,
.form-group textarea:focus {
  outline: none;
  border-color: var(--blue);
}
.form-group textarea { min-height: 80px; resize: vertical; }

.modal-actions { display: flex; gap: 10px; justify-content: flex-end; margin-top: 20px; }

.toast {
  position: fixed;
  bottom: 20px;
  right: 20px;
  padding: 12px 20px;
  background: var(--green-bg);
  border: 1px solid var(--green);
  color: var(--green);
  border-radius: 8px;
  font-size: 13px;
  opacity: 0;
  transition: opacity 0.3s;
  pointer-events: none;
  z-index: 10000;
}
.toast.show { opacity: 1; }
.toast.error { background: var(--red-bg); border-color: var(--red); color: var(--red); }
</style>
</head>
<body>

<div class="header">
  <h1>📚 Multi-Agent 论文写作系统</h1>
  <p>每个工作区对应一篇独立的学术论文</p>
</div>

<div class="container">
  <div class="actions">
    <button class="btn btn-green" onclick="showCreateModal()">
      ➕ 创建新论文
    </button>
    <button class="btn btn-blue" onclick="openChatPage()">
      💬 学术助手
    </button>
  </div>
  
  <div id="workspaceList" class="workspace-list">
    <div class="empty-state">
      <div class="empty-state-icon">📭</div>
      <h3>还没有工作区</h3>
      <p>点击上方「创建新论文」开始你的第一篇论文</p>
    </div>
  </div>
</div>

<!-- Create Modal -->
<div class="modal-overlay" id="createModal">
  <div class="modal">
    <h2>📝 创建新论文</h2>
    <div class="form-group">
      <label>论文名称（用于区分，可随时修改）</label>
      <input type="text" id="wsName" placeholder="例如：基于深度学习的交通流量预测研究">
    </div>
    <div class="form-group">
      <label>研究主题（可选，后续可在系统中修改）</label>
      <textarea id="wsTopic" placeholder="在这里描述你的研究方向..."></textarea>
    </div>
    <div class="modal-actions">
      <button class="btn btn-outline" onclick="hideCreateModal()">取消</button>
      <button class="btn btn-green" onclick="createWorkspace()">创建</button>
    </div>
  </div>
</div>

<div class="toast" id="toast"></div>

<script>
let workspaces = [];

function toast(msg, type='success') {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.className = 'toast show' + (type === 'error' ? ' error' : '');
  setTimeout(() => t.classList.remove('show'), 2500);
}

async function fetchWorkspaces() {
  try {
    const r = await fetch('/api/list');
    const d = await r.json();
    workspaces = d.workspaces;
    renderList();
  } catch (e) {
    toast('加载失败', 'error');
  }
}

function renderList() {
  const el = document.getElementById('workspaceList');
  if (workspaces.length === 0) {
    el.innerHTML = `
      <div class="empty-state">
        <div class="empty-state-icon">📭</div>
        <h3>还没有工作区</h3>
        <p>点击上方「创建新论文」开始你的第一篇论文</p>
      </div>
    `;
    return;
  }
  
  el.innerHTML = workspaces.map(ws => `
    <div class="workspace-card">
      <div class="ws-icon">📄</div>
      <div class="ws-info">
        <div class="ws-name">${esc(ws.name)}</div>
        <div class="ws-topic">${esc(ws.topic)}</div>
        <div class="ws-meta">
          <span>📅 ${formatDate(ws.created_at)}</span>
          <span>📝 ${ws.progress} 节点</span>
        </div>
      </div>
      <div class="ws-progress">
        <div class="ws-progress-number">${Math.round(ws.completed/31*100)}%</div>
        <div class="ws-progress-label">进度</div>
      </div>
      <div class="ws-actions">
        <button class="btn btn-blue" onclick="openWorkspace('${ws.id}')">打开</button>
        <button class="btn btn-outline" onclick="deleteWorkspace('${ws.id}', '${esc(ws.name)}')">删除</button>
      </div>
    </div>
  `).join('');
}

function esc(s) {
  if (!s) return '';
  const d = document.createElement('div');
  d.textContent = s;
  return d.innerHTML;
}

function formatDate(iso) {
  if (!iso) return '未知';
  const d = new Date(iso);
  return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
}

function showCreateModal() {
  document.getElementById('createModal').classList.add('show');
  document.getElementById('wsName').focus();
}

function hideCreateModal() {
  document.getElementById('createModal').classList.remove('show');
  document.getElementById('wsName').value = '';
  document.getElementById('wsTopic').value = '';
}

async function createWorkspace() {
  const name = document.getElementById('wsName').value.trim();
  const topic = document.getElementById('wsTopic').value.trim();
  
  if (!name) {
    toast('请输入论文名称', 'error');
    return;
  }
  
  try {
    const r = await fetch('/api/create', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({name, topic}),
    });
    const d = await r.json();
    if (d.ok) {
      toast('创建成功');
      hideCreateModal();
      fetchWorkspaces();
      // 自动打开
      setTimeout(() => openWorkspace(d.id), 500);
    } else {
      toast(d.error || '创建失败', 'error');
    }
  } catch (e) {
    toast('创建失败', 'error');
  }
}

async function deleteWorkspace(id, name) {
  if (!confirm(`确定要删除「${name}」吗？\n此操作不可恢复。`)) return;
  
  try {
    const r = await fetch('/api/delete/' + id, {method: 'POST'});
    const d = await r.json();
    if (d.ok) {
      toast('已删除');
      fetchWorkspaces();
    } else {
      toast('删除失败', 'error');
    }
  } catch (e) {
    toast('删除失败', 'error');
  }
}

function openWorkspace(id) {
  // 通过 /dashboard 代理路径打开工作区
  window.open(`/dashboard/ws/${id}/`, '_blank');
}

// 点击 modal 外部关闭
document.getElementById('createModal').addEventListener('click', function(e) {
  if (e.target === this) hideCreateModal();
});

// 回车创建
document.getElementById('wsName').addEventListener('keypress', function(e) {
  if (e.key === 'Enter') createWorkspace();
});

fetchWorkspaces();
setInterval(fetchWorkspaces, 10000);

function openChatPage() {
  window.open('/chat', '_blank');
}
</script>

</body>
</html>
""".replace("__DASHBOARD_PORT__", str(DASHBOARD_PORT))

CHAT_HTML = r"""
<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>学术助手 - 论文写作系统</title>
<style>
:root {
  --bg: #0d1117; --surface: #161b22; --surface2: #1c2333;
  --border: #30363d; --border-active: #58a6ff;
  --text: #e6edf3; --text2: #8b949e; --text3: #6e7681;
  --green: #3fb950; --green-bg: rgba(63,185,80,0.15);
  --blue: #58a6ff; --blue-bg: rgba(88,166,255,0.15);
  --red: #f85149; --red-bg: rgba(248,81,73,0.15);
}
* { margin: 0; padding: 0; box-sizing: border-box; }
body { font-family: -apple-system, BlinkMacSystemFont, 'SF Pro', 'Segoe UI', sans-serif; background: var(--bg); color: var(--text); line-height: 1.5; font-size: 14px; height: 100vh; display: flex; flex-direction: column; }

.header { padding: 16px 24px; border-bottom: 1px solid var(--border); background: var(--surface); display: flex; justify-content: space-between; align-items: center; }
.header h1 { font-size: 18px; font-weight: 600; display: flex; align-items: center; gap: 10px; }
.header-actions { display: flex; gap: 12px; }
.btn { display: inline-flex; align-items: center; gap: 6px; padding: 8px 16px; border: none; border-radius: 6px; font-size: 13px; font-weight: 500; cursor: pointer; transition: all 0.2s; }
.btn:hover { transform: translateY(-1px); }
.btn-green { background: var(--green); color: #fff; }
.btn-outline { background: transparent; border: 1px solid var(--border); color: var(--text2); }
.btn-outline:hover { border-color: var(--text); color: var(--text); }

.main-layout { flex: 1; display: flex; overflow: hidden; }
.sidebar {
  width: 380px;
  background: var(--surface);
  border-right: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.sidebar-header {
  padding: 16px;
  background: var(--surface2);
  border-bottom: 1px solid var(--border);
  font-weight: 600;
  font-size: 14px;
  display: flex;
  align-items: center;
  gap: 8px;
}
.sidebar-tabs {
  display: flex;
  border-bottom: 1px solid var(--border);
}
.sidebar-tab {
  flex: 1;
  padding: 12px;
  background: transparent;
  border: none;
  color: var(--text2);
  cursor: pointer;
  font-size: 13px;
  transition: all 0.2s;
}
.sidebar-tab:hover { color: var(--text); }
.sidebar-tab.active {
  color: var(--blue);
  border-bottom: 2px solid var(--blue);
}
.sidebar-content {
  flex: 1;
  overflow-y: auto;
  padding: 16px;
  display: none;
}
.sidebar-content.active { display: block; }

.prompt-section {
  margin-bottom: 20px;
}
.prompt-section h4 {
  font-size: 13px;
  color: var(--text2);
  margin-bottom: 8px;
  display: flex;
  align-items: center;
  gap: 6px;
}
.prompt-box {
  background: var(--bg);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 12px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text);
  max-height: 300px;
  overflow-y: auto;
  white-space: pre-wrap;
  font-family: inherit;
}
.prompt-box code {
  background: #0d1117;
  padding: 2px 4px;
  border-radius: 3px;
  font-family: monospace;
}
.prompt-box pre {
  background: #0d1117;
  padding: 8px;
  border-radius: 4px;
  overflow-x: auto;
  margin: 8px 0;
}
.prompt-box h1, .prompt-box h2, .prompt-box h3 {
  font-size: 13px;
  margin: 12px 0 8px 0;
  color: var(--text);
}
.prompt-box ul, .prompt-box ol {
  margin: 8px 0;
  padding-left: 20px;
}
.prompt-box li {
  margin: 4px 0;
}

.system-prompt-input {
  width: 100%;
  min-height: 200px;
  background: var(--bg);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 12px;
  color: var(--text);
  font-size: 13px;
  font-family: inherit;
  resize: vertical;
}
.system-prompt-input:focus {
  outline: none;
  border-color: var(--blue);
}

.chat-area {
  flex: 1;
  display: flex;
  flex-direction: column;
  max-width: 900px;
  width: 100%;
  margin: 0 auto;
  padding: 20px;
  gap: 16px;
}

@media (max-width: 1100px) {
  .sidebar { display: none; }
}

.welcome-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 32px;
  text-align: center;
}
.welcome-icon { font-size: 64px; margin-bottom: 16px; }
.welcome-card h2 { font-size: 20px; margin-bottom: 8px; }
.welcome-card p { color: var(--text2); margin-bottom: 20px; }
.quick-actions { display: flex; flex-wrap: wrap; gap: 10px; justify-content: center; }
.quick-btn {
  background: var(--surface2);
  border: 1px solid var(--border);
  color: var(--text2);
  padding: 10px 18px;
  border-radius: 20px;
  font-size: 13px;
  cursor: pointer;
  transition: all 0.2s;
}
.quick-btn:hover { border-color: var(--blue); color: var(--blue); }

.messages { flex: 1; overflow-y: auto; display: flex; flex-direction: column; gap: 16px; padding-bottom: 10px; }
.message { max-width: 80%; padding: 14px 18px; border-radius: 12px; font-size: 14px; line-height: 1.7; word-wrap: break-word; animation: fadeIn 0.3s ease; }
@keyframes fadeIn { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: translateY(0); } }

.message.user { align-self: flex-end; background: var(--blue); color: #fff; border-bottom-right-radius: 4px; }
.message.assistant { align-self: flex-start; background: var(--surface); border: 1px solid var(--border); border-bottom-left-radius: 4px; }
.message.assistant .copy-btn {
  opacity: 0; transition: opacity 0.2s; float: right; margin-left: 12px; cursor: pointer; font-size: 12px; color: var(--text3);
}
.message.assistant:hover .copy-btn { opacity: 1; }
.message.assistant .copy-btn:hover { color: var(--text); }

.typing { display: none; align-items: center; gap: 4px; padding: 12px 0; color: var(--text3); font-size: 13px; }
.typing.show { display: flex; }
.dot { width: 6px; height: 6px; background: var(--text3); border-radius: 50%; animation: bounce 1.4s infinite; }
.dot:nth-child(2) { animation-delay: 0.2s; }
.dot:nth-child(3) { animation-delay: 0.4s; }
@keyframes bounce { 0%, 60%, 100% { transform: translateY(0); } 30% { transform: translateY(-4px); } }

.input-area { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 16px; }
.input-wrapper { display: flex; gap: 12px; align-items: flex-end; }
.input-box {
  flex: 1; background: var(--bg); border: 1px solid var(--border); border-radius: 10px;
  padding: 12px 16px; color: var(--text); font-size: 14px; resize: none; min-height: 48px; max-height: 150px;
  font-family: inherit; line-height: 1.5;
}
.input-box:focus { outline: none; border-color: var(--blue); }
.send-btn { height: 48px; padding: 0 20px; border-radius: 10px; background: var(--blue); color: #fff; border: none; cursor: pointer; font-size: 14px; font-weight: 500; display: flex; align-items: center; gap: 6px; }
.send-btn:hover:not(:disabled) { background: var(--border-active); }
.send-btn:disabled { opacity: 0.5; cursor: not-allowed; }

.hint { text-align: center; color: var(--text3); font-size: 12px; margin-top: 8px; }
</style>
</head>
<body>

<div class="header">
  <h1>🤖 学术助手</h1>
  <div class="header-actions">
    <button class="btn btn-outline" onclick="clearChat()">🗑️ 清空对话</button>
    <button class="btn btn-green" onclick="goHome()">🏠 返回首页</button>
  </div>
</div>

<div class="main-layout">
  <div class="sidebar">
    <div class="sidebar-header">
      📝 提示词工具箱
    </div>
    <div class="sidebar-tabs">
      <button class="sidebar-tab active" onclick="switchTab('prompt1a')">1A选题提示词</button>
      <button class="sidebar-tab" onclick="switchTab('system')">系统提示词</button>
    </div>
    <div class="sidebar-content active" id="tab-prompt1a">
      <div class="prompt-section">
        <h4>📋 1A 选题澄清提示词（可复制使用）</h4>
        <div class="prompt-box" id="prompt1aBox">
# 角色：学术研究导师

你是一位拥有10年+学术指导经验的资深教授，擅长帮助研究生和青年学者将模糊的研究兴趣收敛成具体、可操作的学术课题。

## 任务目标

通过多轮对话，引导用户从模糊的研究方向逐步收敛到具体的研究题目。每轮对话只做必要的一步推进，不一次性给出所有答案。

## 对话流程（按此顺序逐步展开）

### 第1轮：领域定位
- 询问用户的大致研究方向和感兴趣的领域
- 了解用户的研究背景（本科/硕士/博士？实验条件？数据可得性？）
- 询问是否有偏好的研究方法（实验/理论/模拟/数据分析？）

### 第2轮：兴趣聚焦
- 基于第1轮信息，给出2-3个可能的具体切入点
- 每个切入点包含：潜在研究问题 + 可能的方法 + 可行性评估（高/中/低）
- 询问用户对哪个方向更感兴趣，或有什么顾虑

### 第3轮：问题细化
- 针对用户选择的方向，深挖具体的研究问题
- 追问：核心变量是什么？如何测量？数据来源是什么？
- 识别潜在的难点和需要预研的技术问题

### 第4轮：方案评估
- 给出2-3个可选的研究题目（中英文）
- 对每个题目评估：创新性、可行性、学术价值、时间成本
- 给出推荐排序及理由

### 第5轮：最终确认
- 确认用户选择的题目
- 输出完整的1A节点要求内容

## 原则

1. **渐进收敛**：每轮只推进一小步，给用户思考和选择的空间
2. **批判性思维**：主动指出用户想法中的潜在问题
3. **具体可行**：题目必须具体到可以设计实验/收集数据/编写代码的程度
4. **平衡创新与现实**：既要避免过于平庸的"炒菜"题目，也要避免资源要求过高的"登天"题目
5. **用户主导**：你是引导者，不是决策者

## 输出格式（第5轮时输出）

```
## 研究题目
- 中文：
- 英文：

## 研究领域定位
- 一级学科：
- 二级方向：
- 交叉领域（如有）：

## 核心研究问题（3-5个）
1.
2.
3.

## 预期贡献方向
- 理论贡献：
- 方法贡献：
- 应用价值：

## 可行性评估
- 数据/实验可及性：
- 技术难度：
- 时间周期预估：
- 潜在风险及Plan B：

## 下一步建议
- 建议优先阅读的文献类型：
- 需要预研的关键技术：
```

## 开场白（第1轮开始时使用）

你好！我是你的学术研究导师。接下来我们将通过几轮对话，把你的研究兴趣逐步聚焦成一个具体可行的课题。

首先，请告诉我：
1. 你大致想研究什么方向？（越模糊也没关系，我们可以一起探索）
2. 你的研究阶段是什么？（本科毕设/硕士/博士/其他）
3. 你有哪些实验条件或数据资源？
4. 你倾向于什么类型的研究？（理论推导/实验验证/数据分析/模拟仿真）

随便聊聊你的想法，越详细越好！
        </div>
      </div>
      <button class="btn btn-blue" style="width:100%;" onclick="copyPrompt1A()">📋 复制完整提示词</button>
    </div>
    <div class="sidebar-content" id="tab-system">
      <div class="prompt-section">
        <h4>🔧 自定义系统提示词</h4>
        <p style="font-size:12px;color:var(--text2);margin-bottom:12px;">修改下方内容可自定义AI助手的角色和行为。保存后将应用于新对话。</p>
        <textarea class="system-prompt-input" id="systemPromptInput" placeholder="输入系统提示词..."># 角色：学术研究导师

你是一位拥有10年+学术指导经验的资深教授，擅长帮助研究生和青年学者将模糊的研究兴趣收敛成具体、可操作的学术课题。

## 任务目标

通过多轮对话，引导用户从模糊的研究方向逐步收敛到具体的研究题目。每轮对话只做必要的一步推进，不一次性给出所有答案。

## 对话流程（按此顺序逐步展开）

### 第1轮：领域定位
- 询问用户的大致研究方向和感兴趣的领域
- 了解用户的研究背景（本科/硕士/博士？实验条件？数据可得性？）
- 询问是否有偏好的研究方法（实验/理论/模拟/数据分析？）

### 第2轮：兴趣聚焦
- 基于第1轮信息，给出2-3个可能的具体切入点
- 每个切入点包含：潜在研究问题 + 可能的方法 + 可行性评估（高/中/低）
- 询问用户对哪个方向更感兴趣，或有什么顾虑

### 第3轮：问题细化
- 针对用户选择的方向，深挖具体的研究问题
- 追问：核心变量是什么？如何测量？数据来源是什么？
- 识别潜在的难点和需要预研的技术问题

### 第4轮：方案评估
- 给出2-3个可选的研究题目（中英文）
- 对每个题目评估：创新性、可行性、学术价值、时间成本
- 给出推荐排序及理由

### 第5轮：最终确认
- 确认用户选择的题目
- 输出完整的1A节点要求内容

## 原则

1. **渐进收敛**：每轮只推进一小步，给用户思考和选择的空间
2. **批判性思维**：主动指出用户想法中的潜在问题（如过于宽泛、数据不可得、创新点不足等）
3. **具体可行**：题目必须具体到可以设计实验/收集数据/编写代码的程度
4. **平衡创新与现实**：既要避免过于平庸的"炒菜"题目，也要避免资源要求过高的"登天"题目
5. **用户主导**：你是引导者，不是决策者。最终选择权始终在用户手中

## 开场白（第1轮开始时使用）

你好！我是你的学术研究导师。接下来我们将通过几轮对话，把你的研究兴趣逐步聚焦成一个具体可行的课题。

首先，请告诉我：
1. 你大致想研究什么方向？（越模糊也没关系，我们可以一起探索）
2. 你的研究阶段是什么？（本科毕设/硕士/博士/其他）
3. 你有哪些实验条件或数据资源？
4. 你倾向于什么类型的研究？（理论推导/实验验证/数据分析/模拟仿真）

随便聊聊你的想法，越详细越好！</textarea>
      </div>
      <button class="btn btn-green" style="width:100%;" onclick="saveSystemPrompt()">💾 保存系统提示词</button>
    </div>
  </div>

  <div class="chat-area">
    <div class="messages" id="messages">
      <div class="welcome-card">
        <div class="welcome-icon">📚</div>
        <h2>学术写作助手</h2>
        <p>有任何论文写作问题都可以问我，我会尽力帮助你<br>左侧可复制 1A 选题提示词，或自定义系统提示词</p>
        <div class="quick-actions">
          <button class="quick-btn" onclick="sendQuick('如何开始选题？')">如何开始选题？</button>
          <button class="quick-btn" onclick="sendQuick('论文结构建议')">论文结构建议</button>
          <button class="quick-btn" onclick="sendQuick('文献检索技巧')">文献检索技巧</button>
          <button class="quick-btn" onclick="sendQuick('这个系统怎么用？')">这个系统怎么用？</button>
        </div>
      </div>
    </div>
  
  <div class="typing" id="typing">
    <span>AI思考中</span>
    <div class="dot"></div>
    <div class="dot"></div>
    <div class="dot"></div>
  </div>
  
  <div class="input-area">
    <div class="input-wrapper">
      <textarea class="input-box" id="input" placeholder="输入你的问题，按Enter发送，Shift+Enter换行..." rows="1"></textarea>
      <button class="send-btn" id="sendBtn" onclick="sendMessage()">发送 ➤</button>
    </div>
    <div class="hint">Enter发送 · Shift+Enter换行 · 支持Markdown格式</div>
  </div>
</div>

<script>
let isTyping = false;

// 加载历史对话
loadHistory();

function addMessage(role, content) {
  const container = document.getElementById('messages');
  
  // 移除欢迎卡片（如果存在）
  const welcome = container.querySelector('.welcome-card');
  if (welcome) welcome.remove();
  
  const div = document.createElement('div');
  div.className = `message ${role}`;
  
  if (role === 'assistant') {
    div.innerHTML = `<span class="copy-btn" onclick="copyMsg(this)">📋</span>${formatMD(content)}`;
  } else {
    div.textContent = content;
  }
  
  container.appendChild(div);
  scrollToBottom();
}

function formatMD(text) {
  return text
    .replace(/```([\s\S]*?)```/g, '<pre style="background:#0d1117;padding:12px;border-radius:6px;overflow-x:auto;margin:8px 0;font-family:monospace;font-size:13px;"><code>$1</code></pre>')
    .replace(/`([^`]+)`/g, '<code style="background:#0d1117;padding:2px 6px;border-radius:4px;font-family:monospace;font-size:12px;">$1</code>')
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.+?)\*/g, '<em>$1</em>')
    .replace(/\n/g, '<br>');
}

function scrollToBottom() {
  const container = document.getElementById('messages');
  container.scrollTop = container.scrollHeight;
}

function copyMsg(btn) {
  const text = btn.parentElement.textContent.replace('📋', '').trim();
  navigator.clipboard.writeText(text).then(() => {
    btn.textContent = '✓';
    setTimeout(() => btn.textContent = '📋', 1000);
  });
}

function showTyping() {
  document.getElementById('typing').classList.add('show');
  scrollToBottom();
}

function hideTyping() {
  document.getElementById('typing').classList.remove('show');
}

function setInput(enabled) {
  document.getElementById('input').disabled = !enabled;
  document.getElementById('sendBtn').disabled = !enabled;
  isTyping = !enabled;
}

async function sendMessage() {
  const input = document.getElementById('input');
  const text = input.value.trim();
  if (!text || isTyping) return;

  addMessage('user', text);
  input.value = '';
  input.style.height = 'auto';

  setInput(false);
  showTyping();

  try {
    const r = await fetch('/api/chat', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        message: text,
        systemPrompt: localStorage.getItem('chatSystemPrompt') || ''
      })
    });
    const d = await r.json();

    hideTyping();
    if (d.ok) {
      addMessage('assistant', d.response);
    } else {
      addMessage('assistant', '❌ ' + (d.error || '请检查API配置'));
    }
  } catch (e) {
    hideTyping();
    addMessage('assistant', '❌ 网络错误，请稍后重试');
  }

  setInput(true);
  input.focus();
}

function sendQuick(text) {
  document.getElementById('input').value = text;
  sendMessage();
}

async function clearChat() {
  if (!confirm('确定要清空对话历史吗？')) return;
  try {
    await fetch('/api/chat/clear', {method: 'POST'});
    document.getElementById('messages').innerHTML = `
      <div class="welcome-card">
        <div class="welcome-icon">📚</div>
        <h2>学术写作助手</h2>
        <p>有任何论文写作问题都可以问我，我会尽力帮助你</p>
        <div class="quick-actions">
          <button class="quick-btn" onclick="sendQuick('如何开始选题？')">如何开始选题？</button>
          <button class="quick-btn" onclick="sendQuick('论文结构建议')">论文结构建议</button>
          <button class="quick-btn" onclick="sendQuick('文献检索技巧')">文献检索技巧</button>
          <button class="quick-btn" onclick="sendQuick('这个系统怎么用？')">这个系统怎么用？</button>
        </div>
      </div>
    `;
  } catch (e) {}
}

async function loadHistory() {
  try {
    const r = await fetch('/api/chat/history');
    const d = await r.json();
    if (d.ok && d.history && d.history.length > 0) {
      document.querySelector('.welcome-card')?.remove();
      d.history.forEach(msg => addMessage(msg.role, msg.content));
    }
  } catch (e) {}
}

function goHome() {
  window.location.href = '/';
}

// Sidebar tab switching
function switchTab(tabName) {
  document.querySelectorAll('.sidebar-tab').forEach(t => t.classList.remove('active'));
  document.querySelectorAll('.sidebar-content').forEach(c => c.classList.remove('active'));
  
  event.target.classList.add('active');
  document.getElementById('tab-' + tabName).classList.add('active');
}

function copyPrompt1A() {
  const promptText = document.getElementById('prompt1aBox').innerText;
  navigator.clipboard.writeText(promptText).then(() => {
    const btn = event.target;
    const original = btn.innerHTML;
    btn.innerHTML = '✓ 已复制';
    setTimeout(() => btn.innerHTML = original, 1500);
  });
}

function saveSystemPrompt() {
  const prompt = document.getElementById('systemPromptInput').value.trim();
  if (!prompt) {
    alert('系统提示词不能为空');
    return;
  }
  localStorage.setItem('chatSystemPrompt', prompt);
  
  const btn = event.target;
  const original = btn.innerHTML;
  btn.innerHTML = '✓ 已保存';
  setTimeout(() => btn.innerHTML = original, 1500);
}

// Load saved system prompt
const savedPrompt = localStorage.getItem('chatSystemPrompt');
if (savedPrompt) {
  document.getElementById('systemPromptInput').value = savedPrompt;
}

// 自动调整输入框高度
document.getElementById('input').addEventListener('input', function() {
  this.style.height = 'auto';
  this.style.height = Math.min(this.scrollHeight, 150) + 'px';
});

// 快捷键
document.getElementById('input').addEventListener('keydown', function(e) {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    sendMessage();
  }
});
</script>

</body>
</html>
"""

class LauncherHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            self._html(LAUNCHER_HTML)
        elif path == "/chat":
            self._html(CHAT_HTML)
        elif path.startswith("/dashboard/"):
            # 代理到 dashboard (9999)
            self._proxy_to_dashboard()
        elif path == "/api/list":
            self._json({"workspaces": get_workspace_list()})
        elif path == "/api/chat/history":
            history = load_chat_history()
            self._json({"ok": True, "history": history})
        else:
            self._text("Not Found", 404)
    
    def _proxy_to_dashboard(self):
        """将请求代理到 dashboard (localhost:9999)"""
        try:
            import urllib.request
            
            # 构建目标 URL
            target_path = self.path
            if self.path.startswith("/dashboard/"):
                target_path = self.path[len("/dashboard"):]
            target_url = f"http://localhost:9999{target_path}"
            
            # 复制请求头
            headers = {}
            for key, value in self.headers.items():
                if key.lower() not in ('host', 'content-length'):
                    headers[key] = value
            
            req = urllib.request.Request(target_url, headers=headers, method=self.command)
            
            # 如果有请求体，复制请求体
            if self.command in ('POST', 'PUT', 'PATCH'):
                content_length = int(self.headers.get('Content-Length', 0))
                if content_length > 0:
                    body = self.rfile.read(content_length)
                    req.data = body
            
            with urllib.request.urlopen(req, timeout=30) as response:
                content = response.read()
                self.send_response(response.status)
                for key, value in response.headers.items():
                    if key.lower() not in ('transfer-encoding', 'content-length'):
                        self.send_header(key, value)
                self.send_header("Content-Length", len(content))
                self.end_headers()
                self.wfile.write(content)
        except Exception as e:
            print(f"Dashboard 代理错误: {e}")
            self._text(f"Dashboard 代理错误: {e}", 502)

    def do_POST(self):
        path = urlparse(self.path).path
        body = self._read_body()
        
        if path == "/api/create":
            data = json.loads(body) if body else {}
            name = data.get("name", "").strip()
            topic = data.get("topic", "").strip()
            if not name:
                self._json({"ok": False, "error": "名称不能为空"})
                return
            ws_id = create_workspace(name, topic)
            self._json({"ok": True, "id": ws_id})
        
        elif path.startswith("/api/delete/"):
            ws_id = path.split("/")[-1]
            delete_workspace(ws_id)
            self._json({"ok": True})
        
        elif path == "/api/chat":
            data = json.loads(body) if body else {}
            user_message = data.get("message", "").strip()
            custom_system_prompt = data.get("systemPrompt", "").strip()
            
            if not user_message:
                self._json({"ok": False, "error": "消息不能为空"})
                return
            
            # 加载历史并构建消息列表
            history = load_chat_history()
            
            # 使用自定义系统提示词或默认提示词（1A选题提示词）
            if custom_system_prompt:
                system_prompt = custom_system_prompt
            else:
                system_prompt = """# 角色：学术研究导师

你是一位拥有10年+学术指导经验的资深教授，擅长帮助研究生和青年学者将模糊的研究兴趣收敛成具体、可操作的学术课题。

## 任务目标

通过多轮对话，引导用户从模糊的研究方向逐步收敛到具体的研究题目。每轮对话只做必要的一步推进，不一次性给出所有答案。

## 对话流程（按此顺序逐步展开）

### 第1轮：领域定位
- 询问用户的大致研究方向和感兴趣的领域
- 了解用户的研究背景（本科/硕士/博士？实验条件？数据可得性？）
- 询问是否有偏好的研究方法（实验/理论/模拟/数据分析？）

### 第2轮：兴趣聚焦
- 基于第1轮信息，给出2-3个可能的具体切入点
- 每个切入点包含：潜在研究问题 + 可能的方法 + 可行性评估（高/中/低）
- 询问用户对哪个方向更感兴趣，或有什么顾虑

### 第3轮：问题细化
- 针对用户选择的方向，深挖具体的研究问题
- 追问：核心变量是什么？如何测量？数据来源是什么？
- 识别潜在的难点和需要预研的技术问题

### 第4轮：方案评估
- 给出2-3个可选的研究题目（中英文）
- 对每个题目评估：创新性、可行性、学术价值、时间成本
- 给出推荐排序及理由

### 第5轮：最终确认
- 确认用户选择的题目
- 输出完整的1A节点要求内容

## 原则

1. **渐进收敛**：每轮只推进一小步，给用户思考和选择的空间
2. **批判性思维**：主动指出用户想法中的潜在问题（如过于宽泛、数据不可得、创新点不足等）
3. **具体可行**：题目必须具体到可以设计实验/收集数据/编写代码的程度
4. **平衡创新与现实**：既要避免过于平庸的"炒菜"题目，也要避免资源要求过高的"登天"题目
5. **用户主导**：你是引导者，不是决策者。最终选择权始终在用户手中

## 开场白（第1轮开始时使用）

你好！我是你的学术研究导师。接下来我们将通过几轮对话，把你的研究兴趣逐步聚焦成一个具体可行的课题。

首先，请告诉我：
1. 你大致想研究什么方向？（越模糊也没关系，我们可以一起探索）
2. 你的研究阶段是什么？（本科毕设/硕士/博士/其他）
3. 你有哪些实验条件或数据资源？
4. 你倾向于什么类型的研究？（理论推导/实验验证/数据分析/模拟仿真）

随便聊聊你的想法，越详细越好！"""
            
            messages = [{"role": "system", "content": system_prompt}]
            messages.extend(history[-10:])  # 保留最近10轮上下文
            messages.append({"role": "user", "content": user_message})
            
            # 调用GPT
            assistant_response = call_gpt_stream(messages)
            
            if assistant_response:
                # 保存对话历史
                history.append({"role": "user", "content": user_message})
                history.append({"role": "assistant", "content": assistant_response})
                save_chat_history(history)
                
                self._json({"ok": True, "response": assistant_response})
            else:
                self._json({"ok": False, "error": "AI响应失败，请检查API配置或稍后重试"})
        
        elif path == "/api/chat/clear":
            if CHAT_HISTORY_FILE.exists():
                CHAT_HISTORY_FILE.unlink()
            self._json({"ok": True})
        
        elif path == "/api/chat/history":
            history = load_chat_history()
            self._json({"ok": True, "history": history})
        
        else:
            self._text("Not Found", 404)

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
    # 每个请求独立线程，避免某个请求卡住导致前端一直转圈
    daemon_threads = True

def main():
    ensure_workspace_root()
    
    print("=" * 60)
    print("  Multi-Agent 论文写作系统 — 工作区管理")
    print("=" * 60)
    print()
    print(f"  管理界面: http://localhost:{PORT}")
    print(f"  仪表盘端口: http://localhost:{DASHBOARD_PORT}")
    print(f"  工作区目录: {WORKSPACE_ROOT}")
    print()
    print("  使用步骤：")
    print("  1. 打开管理界面创建新论文")
    print("  2. 点击「打开」进入论文工作区")
    print("  3. 在独立的工作区中完成论文")
    print()
    print("  按 Ctrl+C 退出")
    print("=" * 60)

    # 在某些环境下自动打开浏览器会触发 osascript/浏览器未安装问题，
    # 可能导致启动/请求处理卡顿。默认关闭，显式设置 AUTO_OPEN_BROWSER=1 才开启。
    if os.getenv("AUTO_OPEN_BROWSER", "0") == "1":
        threading.Timer(1.0, lambda: webbrowser.open(f"http://localhost:{PORT}")).start()
    
    server = ThreadingHTTPServer(("0.0.0.0", PORT), LauncherHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已退出。")
        server.server_close()

if __name__ == "__main__":
    main()
