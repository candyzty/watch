# SME 填报监控（GitHub Actions）

每 30 分钟请求 `getList` + `progress`，将摘要推送到企业微信 Webhook。  
监控指定 id 的 `returnReason`；变更时标题会标成「变更」。  
业务响应不落盘，仅用 `data/state.json`（Actions cache）记住上次 `returnReason`。

Cookie / Webhook 在仓库内 `config.json`。若配置了同名 GitHub Secrets，会覆盖文件中的值。

> **重要：** GitHub 自带 `schedule` 经常漏跑。请用下面的 **外部定时（方案 1）** 作为主触发。

## 本地试跑

```bash
cd ~/tools/api-watch
python3 -m pip install -r requirements.txt
python3 watch_api.py
```

## 外部定时触发（推荐，每 30 分钟）

用 [cron-job.org](https://cron-job.org)（免费）每隔 30 分钟调用 GitHub API，等价于点一次 **Run workflow**。

### A. 创建 GitHub PAT

1. 打开：https://github.com/settings/tokens  
2. **Generate new token (classic)**  
3. Note 随意，例如 `watch-cron`  
4. 勾选权限：
   - 私有仓库：`repo`（全选即可）
   - 以及 **`workflow`**
5. 生成后 **立刻复制** 保存（形如 `ghp_xxxx`），页面关闭后看不到明文。

> Fine-grained token 也可以：选中仓库 `candyzty/watch`，Permissions 里给 **Actions: Read and write**、**Contents: Read**。

### B. 在 cron-job.org 建任务

1. 注册并登录 https://cron-job.org  
2. **Create cronjob**  
3. 填写：

| 项 | 值 |
|----|-----|
| Title | SME Watch |
| URL | `https://api.github.com/repos/candyzty/watch/actions/workflows/watch.yml/dispatches` |
| Schedule | Every 30 minutes（或自定义 `*/30 * * * *`） |
| Request method | **POST** |

4. **Request headers**（逐条添加）：

```text
Accept: application/vnd.github+json
Authorization: Bearer ghp_你的PAT
X-GitHub-Api-Version: 2022-11-28
Content-Type: application/json
```

5. **Request body**：

```json
{"ref":"main"}
```

6. 保存。可先点 **Test run** / 等第一次执行。  
7. 回到 https://github.com/candyzty/watch/actions ，应出现新的 **SME API Watch** 运行（Event 多为 `workflow_dispatch`），企业微信应收到播报。

### C. 本机用 curl 自测（可选）

```bash
curl -X POST \
  -H "Accept: application/vnd.github+json" \
  -H "Authorization: Bearer ghp_你的PAT" \
  -H "X-GitHub-Api-Version: 2022-11-28" \
  https://api.github.com/repos/candyzty/watch/actions/workflows/watch.yml/dispatches \
  -d '{"ref":"main"}'
```

成功时 HTTP 状态一般为 **204**（无响应体）。然后到 Actions 页刷新查看。

## 仓库内 schedule（仅备用）

工作流仍保留 GitHub `*/30 * * * *`，但不可靠，**不要只依赖它**。

## 更新 Cookie

浏览器重新登录后，改 `config.json` 再 `git push` 即可。
