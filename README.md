# SME 填报监控（GitHub Actions）

每 30 分钟请求 `getList` + `progress`，将摘要推送到企业微信 Webhook。  
监控指定 id 的 `returnReason`；变更时标题会标成「变更」。  
业务响应**不落盘**，仅用 `data/state.json`（Actions cache）记住上次 `returnReason`。

## 本地试跑

```bash
cd ~/tools/api-watch
python3 -m pip install -r requirements.txt
python3 watch_api.py
```

`config.json` 已 gitignore，勿提交。

## 部署

1. 推送到私有仓库 `candyzty/watch`。
2. Settings → Secrets and variables → Actions 添加：

| Secret | 说明 |
|--------|------|
| `SESSION` | Cookie SESSION |
| `CSS_SESSION_ID` | cssSessionId |
| `ROUTE` | route |
| `HM_LVT` | 可选 |
| `WEBHOOK_URL` | 企业微信 webhook 完整 URL |

3. Actions 启用 `SME API Watch`，手动 Run workflow 验证。

## 更新 Cookie

浏览器重新登录后，更新上述 Secrets。
