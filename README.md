# SME 填报监控（GitHub Actions）

每 30 分钟请求 `getList` + `progress`，将摘要推送到企业微信 Webhook。  
监控指定 id 的 `returnReason`；变更时标题会标成「变更」。  
业务响应不落盘，仅用 `data/state.json`（Actions cache）记住上次 `returnReason`。

Cookie / Webhook 写在仓库内的 `config.json`（已按你的要求纳入版本库）。  
若配置了同名 GitHub Secrets，会覆盖文件中的值。

## 本地试跑

```bash
cd ~/tools/api-watch
python3 -m pip install -r requirements.txt
python3 watch_api.py
```

## 部署

1. 推送到仓库 `candyzty/watch`。
2. Actions 启用 `SME API Watch`，手动 Run workflow 验证。
3. （可选）用 Secrets 覆盖 SESSION / WEBHOOK_URL 等。

## 更新 Cookie

浏览器重新登录后，改 `config.json` 再推送即可。
