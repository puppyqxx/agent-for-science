#!/bin/bash
# 启动两个ngrok隧道（后台运行）

echo "启动 ngrok 穿透..."
echo ""

# 杀掉已有的ngrok
pkill -f ngrok 2>/dev/null
sleep 2

# 启动launcher穿透
ngrok http 8887 --log=stdout > /tmp/ngrok1.log 2>&1 &
echo "Launcher隧道 PID: $!"

# 启动dashboard穿透  
ngrok http 9999 --log=stdout > /tmp/ngrok2.log 2>&1 &
echo "Dashboard隧道 PID: $!"

echo ""
echo "等待隧道建立..."
sleep 5

echo ""
echo "=== 访问链接 ==="
echo ""

# 获取链接
URL1=$(grep -o 'https://[a-zA-Z0-9-]*\.ngrok-free\.app' /tmp/ngrok1.log | head -1)
URL2=$(grep -o 'https://[a-zA-Z0-9-]*\.ngrok-free\.app' /tmp/ngrok2.log | head -1)

if [ -n "$URL1" ]; then
    echo "📚 工作区管理: $URL1"
    echo "🤖 学术助手:   $URL1/chat"
else
    echo "⚠️  Launcher隧道启动失败，查看 /tmp/ngrok1.log"
fi

if [ -n "$URL2" ]; then
    echo "📊 论文仪表盘: $URL2"
else
    echo "⚠️  Dashboard隧道启动失败，查看 /tmp/ngrok2.log"
fi

echo ""
echo "按回车键停止隧道..."
read

pkill -f ngrok
echo "隧道已关闭"
