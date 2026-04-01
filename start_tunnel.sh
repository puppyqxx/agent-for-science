#!/bin/bash
# Multi-Agent 论文写作系统 - 内网穿透启动脚本
# 用法: ./start_tunnel.sh

# 颜色定义
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}  论文写作系统 - 内网穿透启动器${NC}"
echo -e "${BLUE}========================================${NC}"
echo ""

# 检查 ngrok 是否安装
if ! command -v ngrok &> /dev/null; then
    echo -e "${YELLOW}⚠️  ngrok 未安装${NC}"
    echo ""
    echo "安装方式:"
    echo "  1. macOS: brew install ngrok"
    echo "  2. 或访问: https://ngrok.com/download"
    echo ""
    echo "安装后需要配置 token:"
    echo "  ngrok config add-authtoken <你的token>"
    echo "  (去 https://dashboard.ngrok.com 注册获取)"
    echo ""
    exit 1
fi

# 检查服务是否在运行
echo -e "${BLUE}检查本地服务...${NC}"

if ! lsof -i :8887 > /dev/null 2>&1; then
    echo -e "${YELLOW}⚠️  launcher 服务未启动 (端口 8887)${NC}"
    echo "正在启动 launcher..."
    cd "$(dirname "$0")"
    python3 launcher.py > /tmp/launcher.log 2>&1 &
    sleep 2
fi

if ! lsof -i :9999 > /dev/null 2>&1; then
    echo -e "${YELLOW}⚠️  dashboard 服务未启动 (端口 9999)${NC}"
    echo "正在启动 dashboard..."
    cd "$(dirname "$0")"
    python3 dashboard.py > /tmp/dashboard.log 2>&1 &
    sleep 2
fi

echo -e "${GREEN}✅ 本地服务已就绪${NC}"
echo ""

# 创建临时目录存放 ngrok 日志
mkdir -p /tmp/ngrok_tunnels

# 启动第一个 ngrok (launcher)
echo -e "${BLUE}正在启动 ngrok 穿透...${NC}"
ngrok http 8887 --log=stdout > /tmp/ngrok_tunnels/launcher.log 2>&1 &
LAUNCHER_PID=$!

# 启动第二个 ngrok (dashboard)  
ngrok http 9999 --log=stdout > /tmp/ngrok_tunnels/dashboard.log 2>&1 &
DASHBOARD_PID=$!

# 等待 ngrok 启动
sleep 3

echo ""
echo -e "${BLUE}========================================${NC}"
echo -e "${GREEN}🚀 穿透已启动！${NC}"
echo -e "${BLUE}========================================${NC}"
echo ""

# 提取 URL（尝试几次）
for i in {1..5}; do
    sleep 1
    
    LAUNCHER_URL=$(grep -o 'https://[a-zA-Z0-9-]*\.ngrok-free\.app' /tmp/ngrok_tunnels/launcher.log | head -1)
    DASHBOARD_URL=$(grep -o 'https://[a-zA-Z0-9-]*\.ngrok-free\.app' /tmp/ngrok_tunnels/dashboard.log | head -1)
    
    if [ -n "$LAUNCHER_URL" ] && [ -n "$DASHBOARD_URL" ]; then
        break
    fi
done

if [ -n "$LAUNCHER_URL" ] && [ -n "$DASHBOARD_URL" ]; then
    echo -e "${GREEN}📚 工作区管理:${NC} $LAUNCHER_URL"
    echo -e "${GREEN}🤖 学术助手:   ${NC} $LAUNCHER_URL/chat"
    echo -e "${GREEN}📊 论文仪表盘: ${NC} $DASHBOARD_URL"
    echo ""
    echo -e "${YELLOW}把上面链接发给朋友即可访问！${NC}"
    echo ""
    echo -e "${BLUE}========================================${NC}"
    echo "按 Ctrl+C 关闭穿透"
    echo -e "${BLUE}========================================${NC}"
else
    echo -e "${YELLOW}⚠️  获取链接失败，查看日志:${NC}"
    echo "  /tmp/ngrok_tunnels/launcher.log"
    echo "  /tmp/ngrok_tunnels/dashboard.log"
fi

# 等待用户按 Ctrl+C
trap 'echo ""; echo -e "${BLUE}正在关闭穿透...${NC}"; kill $LAUNCHER_PID $DASHBOARD_PID 2>/dev/null; exit 0' INT
wait
