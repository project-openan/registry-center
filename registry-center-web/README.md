# Registry Center Web

注册中心前端 — **可独立运行，也可作为 OpenAN Portal 插件集成**。

## 两种运行形态

### 1. 独立运行（自带完整壳）

```bash
npm install
npm run dev
# → http://localhost:3004（自带 Header/主题/语言切换）
```

后端代理：同源 `/rest/v1/registry-center/*` → `VITE_BACKEND_TARGET`（默认 `http://127.0.0.1:5000`）。

独立运行形态下，前端按 mTLS 方式访问后端（`owner.identity.mode=certificate`），由浏览器或受控入口提供客户端证书；前端本身不保存或发送 Bearer token。若后端使用 Token 身份（`owner.identity.mode=token`），需通过 Portal 插件模式或受控反向代理注入凭据。

### 2. 作为 OpenAN Portal 插件（纯内容组件）

```bash
npm run build:plugin
# → dist-plugin/
#   ├── index.js              UMD，挂 window.__OPENAN_PLUGIN__registry_center
#   ├── index.css             编译后样式
#   └── plugin.manifest.json  运行时元数据
```

在 Portal 仓执行安装与发布构建（`portal/bundled-plugins.json` 已登记 `registry-center`）：

```bash
npm run plugins:install -- registry-center=<本仓>/registry-center-web/dist-plugin
npm run build:release
```

`portal/bundled-plugins.json` 中对应条目：

```json
{ "id": "registry-center", "mode": "bundle", "entry": "/plugins/registry-center", "enabled": true }
```

- **本地加载**：`plugins:install` 校验清单与资产后复制到 `portal/public/plugins/registry-center/`，随 Portal 构建发布。
- **远程加载**：将条目 `entry` 改为 `http(s)://<host>/plugins/registry-center`；`npm run plugins:validate` / `build:release` 仅接受本地 `/plugins/<id>` 制品，远程制品需单独验证。

作为 Portal 插件时，业务请求使用 Portal 注入的 `PortalContext.api`，经 `/api/registry-center` 网关访问后端；带 `session_token` 且无显式 `Authorization` 的注册中心 UI 请求由编排中心做会话校验，显式凭据走注册中心直连。插件版本由 `plugin.manifest.js` 的 `version` 字段声明（当前为 `0.3.0`）。

## 架构

```text
src/
├── main.jsx                        ← 独立运行入口（自带壳：Header/主题/i18n）
├── index.jsx                       ← Portal 插件入口（纯内容组件，消费 PortalContext）
├── App.jsx                         ← 独立模式应用壳
├── components/
│   ├── registry_center/            ← 业务组件（AgentRegistry，接受注入的 api）
│   └── common/                     ← 独立模式的壳组件（header/setting/error_boundary）
├── service/api.js                  ← API 层（可注入 Portal 的 axios 实例）
├── i18n.js + locales/              ← 国际化（en/zh）
plugin.manifest.js                  ← Portal 插件声明（id/menu/routes/i18n/backend）
vite.config.js                      ← 独立模式 dev/build 配置
vite.bundle.config.js               ← 插件 UMD 打包配置
portal-sdk/                         ← @openan/portal-sdk 本地副本（自包含）
```

### 关键设计

- **单一业务组件**：`AgentRegistry` 同时服务两种形态 — 独立模式由 `App.jsx` 传 `isDark`，插件模式由 `src/index.jsx` 传 `PortalContext.theme/api`。
- **API 可注入**：`getAgentCards(name, org, injectedApi)` — 插件模式注入 Portal 的 axios（走 Portal 网关），独立模式用本地实例（同源代理）。
- **React external**：插件产物不打包 react/react-dom/react-i18next/portal-sdk，由 Portal 运行时全局提供（单一 React 实例）。

## 管理视图

- **注册 Agent**：Agent 列表工具栏的「注册 Agent」按钮打开表单，填写名称、组织、描述、版本、层级、接口 URL、协议绑定和可选技能名，提交到 `POST /agent-cards`（layer-aware 格式）。
- **运维审计**：工具栏切换到「运维审计」视图，按发布状态汇总 Agent 数量，并展示 `GET /operation-logs` 返回的审核操作记录（时间、操作、Agent、状态变更、操作人、备注）。

## API

前端使用的后端接口（完整参数与响应见[注册中心 API 参考](../docs/zh/注册中心API参考.md)），路径均以 `/rest/v1/registry-center` 为前缀：

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/agent-cards` | 查询 Agent 列表，响应 `{ agentCards: [...] }` |
| POST | `/agent-cards` | 注册 Agent（批量） |
| GET | `/agent-cards/{org}/{name}` | 查询单个 Agent |
| PUT | `/agent-cards/{org}/{name}` | 全量更新 |
| DELETE | `/agent-cards/{org}/{name}` | 注销 |
| POST | `/agent-cards/semantic-query` | 语义检索 |
| GET | `/agent-cards/manage` | 管理列表（含审核状态与登记层级） |
| POST | `/agent-cards/{org}/{name}/{action}` | 审核操作：`publish`、`reject`、`deprecate` 或 `unpublish`（备注必填） |
| GET | `/agent-cards/{org}/{name}/review-status` | 审核状态与状态变更历史 |
| GET | `/operation-logs` | 审核操作日志 |
| GET | `/agents/health` | 查询 Agent 健康状态列表 |
| GET | `/agents/health/history` | 查询健康状态变更历史 |
| GET | `/agents/health/stream` | 订阅健康状态变更（SSE） |
| POST | `/agent-cards-with-layer` | 按层级查询 AgentCard |
| GET | `/agent-cards-with-layer/{org}/{name}` | 查询带层级的 AgentCard 详情 |
| POST | `/agent-cards-with-layer/semantic-query` | 带层级的语义检索 |
| POST / GET / DELETE | `/subscriptions`（删除为 `/subscriptions/{id}`） | 变更订阅管理 |
| GET | `/changes` | 按版本对账变更 |
| GET | `/keys` | 获取注册中心验签公钥（JWK Set） |

认证：独立运行时由浏览器携带 mTLS 客户端证书；Portal 插件模式由 Portal 注入 API 客户端并走 `/api/registry-center` 会话网关。前端不保存 token。

## Organization-scoped agent identity

Agent names may repeat across organizations. The registry table and cards use
a stable JSON-encoded `[organization, name]` tuple as their React key, and the
publish dialog uses the same identity for its pending state. Publishing one
organization’s agent therefore does not mark another organization’s namesake
as busy. The original name remains unchanged for display, search, visual asset
selection, health lookup, publish requests, and review-trail requests.
