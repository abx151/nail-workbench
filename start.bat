@echo off
chcp 65001 >nul
if not exist config.json (
  echo [1/2] 生成 config.json ...
  copy config.example.json config.json >nul
  echo      请打开 config.json 填入你的火山方舟 API Key
)
echo [2/2] 启动工作台 http://127.0.0.1:8787
node web\server.mjs
pause
