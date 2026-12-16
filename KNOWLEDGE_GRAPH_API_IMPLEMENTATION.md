<!--
 Copyright 2026 ZTE Corporation.
 All Rights Reserved.

 SPDX-License-Identifier: Apache-2.0

    Licensed under the Apache License, Version 2.0 (the "License"); you may
    not use this file except in compliance with the License. You may obtain
    a copy of the License at

         http://www.apache.org/licenses/LICENSE-2.0

    Unless required by applicable law or agreed to in writing, software
    distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
    WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
    License for the specific language governing permissions and limitations
    under the License.
-->
# 知识图谱API实现说明

## 概述
知识图谱API提供RESTful接口用于图数据管理，包括节点和关系的CRUD操作、图查询、批量操作以及导入导出功能。

## 包结构

```
agent_registry/knowledge_graph_api/
├── __init__.py               # 导出knowledge_graph_router和相关的驱动管理函数
└── router.py                 # API路由器，定义所有端点
```

## API端点

所有端点路径前缀：`/rest/v1/registry-center/knowledge-graph`

### 节点操作 (Nodes)
- **GET /nodes** - 列出所有节点，支持分页和标签过滤
- **POST /nodes** - 创建节点
- **GET /nodes/{id}** - 通过elementId获取节点
- **PUT /nodes/{id}** - 更新节点属性
- **DELETE /nodes/{id}** - 删除节点（force=true时删除节点及其所有关系）

### 关系操作 (Relationships)
- **GET /relationships** - 列出所有关系，支持分页和类型过滤
- **POST /relationships** - 创建关系（起始节点和结束节点必须存在）
- **GET /relationships/{id}** - 通过elementId获取关系
- **PUT /relationships/{id}** - 更新关系属性
- **DELETE /relationships/{id}** - 删除关系

### 图操作 (Graph)
- **GET /graph** - 按 `limit`（默认 1000，最大 10000）返回节点和关系片段

### 批量操作 (Bulk)
- **POST /bulk/nodes** - 批量创建节点（最多1000个，原子性操作）
- **POST /bulk/relationships** - 批量创建关系（最多1000个；逐条创建，无跨条目事务，失败可能保留已创建的部分）

### 导入导出
- **POST /import** - 导入图数据
- **GET /export** - 导出图数据（支持按标签或属性过滤）

### 同步操作 (Sync)
- **GET /sync** - 触发 Agent 到知识图谱的同步

## 配置

### 数据库配置

图库 API 默认关闭；关闭时图接口返回 404。启用方式：

1. 在 `etc/conf/server.conf` 设置 `knowledge_graph.enabled=true`（或使用环境变量
   `REGISTRY_KNOWLEDGE_GRAPH_ENABLED=true`）。
2. 从 `etc/conf/db/neo4j.json.template` 复制 `etc/conf/db/neo4j.json`，配置
   `uri`、`user` 和 `password_env`：

   ```json
   {
     "uri": "bolt://127.0.0.1:7687",
     "user": "neo4j",
     "password_env": "NEO4J_PASSWORD"
   }
   ```

密码通过 `password_env` 指定的环境变量或仓库根目录 `.env` 注入，不写入配置文件。
图库接口还要求调用方具备图操作权限。主端口默认 AUTHENTICATE 处理器返回匿名主体，
因此通常需要把已验证身份（证书 CN 或 token 身份）列入
`knowledge_graph.allowed.owners`；自定义 AUTHENTICATE 处理器若返回带
`knowledge_graph:read`/`knowledge_graph:write` scope 的 Principal，也可按 scope
授权。主端口 Token 模式下还需 `nms_oss` 角色。默认匿名认证没有图库权限。

### 启动数据库服务
仅用于本地调试；不要把 7474/7687 发布到非回环地址。密码从环境变量读取，
不要写成固定口令。
```bash
read -rsp "Neo4j password: " NEO4J_PASSWORD; echo
docker run -it --rm --name graph-db-server \
  --publish=127.0.0.1:7474:7474 --publish=127.0.0.1:7687:7687 \
  --env NEO4J_AUTH="neo4j/$NEO4J_PASSWORD" \
  neo4j:2026.05.0
```

## 使用示例

以下示例使用源码默认的 HTTPS 端口 5000，并按实际认证模式取用参数：

- **默认证书模式**：使用有效客户端证书，并将证书 CN 列入 `knowledge_graph.allowed.owners`；该模式下 `Authorization` 不参与授权。
- **Token 模式**：凭据需映射到 `nms_oss` 角色，并将已认证 token 身份列入 `knowledge_graph.allowed.owners`（默认主端口 AUTHENTICATE 处理器不返回 scope）。
- **自定义 AUTHENTICATE 处理器**：返回带 `knowledge_graph:read`/`knowledge_graph:write` scope 的 Principal 时，可按 scope 授权。

若 `verify_client=true`（默认），还需客户端证书和私钥；若部署关闭了 HTTPS
或修改了端口，请替换 URL 和 TLS 参数。示例同时列出 `Authorization` 与证书参数，
按所选模式保留需要的部分；节点 ID 为占位符。

### 创建节点
```bash
curl --cacert etc/ssl/trust.cer \
  --cert etc/ssl/demo-client.cer --key etc/ssl/demo-client.key \
  -H "Authorization: Bearer ${TOKEN}" \
  -X POST https://127.0.0.1:5000/rest/v1/registry-center/knowledge-graph/nodes \
  -H "Content-Type: application/json" \
  -d '{"labels": ["Person"], "properties": {"name": "张三", "age": 30}}'
```

### 创建关系
```bash
curl --cacert etc/ssl/trust.cer \
  --cert etc/ssl/demo-client.cer --key etc/ssl/demo-client.key \
  -H "Authorization: Bearer ${TOKEN}" \
  -X POST https://127.0.0.1:5000/rest/v1/registry-center/knowledge-graph/relationships \
  -H "Content-Type: application/json" \
  -d '{"type": "KNOWS", "startNodeId": "node-1-id", "endNodeId": "node-2-id", "properties": {"since": 2020}}'
```

### 批量创建节点
```bash
curl --cacert etc/ssl/trust.cer \
  --cert etc/ssl/demo-client.cer --key etc/ssl/demo-client.key \
  -H "Authorization: Bearer ${TOKEN}" \
  -X POST https://127.0.0.1:5000/rest/v1/registry-center/knowledge-graph/bulk/nodes \
  -H "Content-Type: application/json" \
  -d '{
    "nodes": [
      {"labels": ["Person"], "properties": {"name": "张三", "age": 25}},
      {"labels": ["Person"], "properties": {"name": "李四", "age": 30}}
    ]
  }'
```

## 测试

### 运行测试
```bash
python -m pytest tests/test_knowledge_graph_api.py -v
```

### 测试文件
测试位于 `tests/test_knowledge_graph_api.py`，覆盖节点、关系、图、批量、导入导出
和同步接口。运行命令见[运行测试](#运行测试)。

## OpenAPI规范

文件：`knowledge-graph-openapi.yaml`

文件中的路径是历史手工子集；接口以运行时 FastAPI 路由和本文件的 API 端点清单为准。
