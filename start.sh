#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
[ -f config.json ] || { cp config.example.json config.json; echo "已生成 config.json，请填入 API Key"; }
echo "启动工作台 http://127.0.0.1:8787"
node web/server.mjs
