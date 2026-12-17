<!--
Copyright (c) 2026 Huawei Technologies Co., Ltd.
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

# A2A-T AgentCard 注册中心

<p align="center">
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.12+-blue.svg" alt="Python"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache%202.0-green.svg" alt="License"></a>
  <img src="https://img.shields.io/badge/version-v1.2.0-blue.svg" alt="Version">
</p>

<p align="center">
  <strong>面向 A2A-T 生态的多厂商智能体 AgentCard 统一注册与管理服务。</strong>
  <br>
  A centralized registry for managing AgentCards across multi-vendor AI agents in the A2A-T ecosystem.
</p>

<p align="center">
  <a href="./README.md">English</a>
</p>

> **当前版本：** v1.2.0（26-winter）

---

## 概述

注册中心是 A2A-T 协议生态中的 AgentCard 统一管理服务，支持将不同厂商的 AI Agent 进行集中注册、发现与管控，实现多源智能体的可控接入与维护。

**典型场景：** 运营商管理 RAN 节能优化 Agent，企业平台编排多厂商 AI 服务，内部系统的 Agent 注册审核流程。

<img src="docs/zh/images/integrated_interactive_relationship.png" width="700" alt="注册中心集成架构">

## 特性

| 分类 | 能力 |
|------|------|
| **AgentCard 管理** | 注册、查询（按名称/组织）、更新、注销 Agent 描述信息 |
| **语义检索** | 基于 LLM 对已发布 AgentCard 做自然语言任务匹配；模型故障返回 503。旧版 Milvus 向量模式仍为实验特性，不具备 SQL 侧的审批/所有权同等能力：相关端点返回 503 而不是空结果 |
| **审核流程** | 可选人工审核流程：发布、驳回、弃用、下线均须填写审核备注，可查询审核轨迹 |
| **登记层级** | 每张卡片可选厂商自定义层级元数据，支持按层级查询与语义检索 |
| **标签管理** | 独立的标签实体，支持完整 CRUD，可分配给 Agent |
| **TLS 安全通信** | TLS 1.2/1.3，强密码套件，支持双向 TLS 客户端证书校验 |
| **签名验证** | 基于 JWS 的 AgentCard 完整性校验（RS256、ES256），支持静态 JWK 文件和动态 `jku` 查询。`jku` 查询受运维配置的主机白名单约束（`etc/conf/server.conf` 的 `jwk_allowlist`，或 `REGISTRY_JWK_ALLOWLIST`）；未配置白名单时 `jku` 路径关闭（fail closed），仅使用后端密钥 |
| **所有者隔离** | 所有者身份来自经过校验的 TLS 客户端证书、显式信任的反向代理，或经过校验的 Token 身份（`owner.identity.mode=token`）；无所有者的历史卡片需管理员认领后分配 |
| **内容安全** | Prompt 注入关键词和高危 Skill 描述的黑名单过滤（默认启用，不可关闭） |
| **流控限流** | 按接口粒度的速率限制（可配置：50–100 次/秒，JWK 端点：10 次/秒）和并发控制 |
| **心跳检测** | Agent 周期上报存活状态，可配置失败阈值与宽限期，及时发现离线 Agent |
| **变更广播** | 向运维白名单内的目的地址尽力投递 Webhook（HMAC 签名、防抖、限流、Outbox 持久化、版本号对账）；SQL 持久化模式下版本号按提交顺序分配（部署形态仍为单实例），交付状态按订阅者分别记录，失败交付在有限尝试预算内持久重试，但不保证恰好一次语义 |
| **日志审计** | 滚动 JSON 格式审计日志，记录操作八要素（时间、客户端IP、用户、级别、操作、对象、结果、详情） |
| **CLI 管理** | 交互式命令行工具，支持 Agent 列表/详情、带必填备注的发布/驳回/弃用/下线审核以及标签管理 |
| **自定义扩展** | 可插拔的处理器（认证、审计、解密、存储）和大模型（LLM）提供者 |

身份配置、审批可见性、历史事件同步与容器探针配置见[升级与部署说明](docs/zh/注册中心升级与部署说明.md)
（[English](docs/en/Registry%20Center%20Upgrade%20Notes.md)）。通用知识图谱接口已预置且默认关闭，
启用需要经过认证的运维身份和独立的图库权限。`docker-compose.yml` 是仅绑定回环地址的开发配置：
关闭客户端证书校验，但默认保留 Token 认证和基于 Token 的 owner 身份；需要在本地创建未入库的
`.env` 和 `etc/config/models.yaml`。`etc/conf/integration_credentials.conf` 是已入库模板，
需填入至少一个启用的 token 凭据条目后，compose 的 static-bearer 配置才能启动（后两个 bind
mount 设置了 `create_host_path: false`）；启用 TLS/签名时还需可读的证书与签名材料。它不作为
生产访问策略模板。

## 快速开始

### 环境要求
- **Python** 3.12+
- **操作系统**：生产环境需 Linux；Windows 仅支持开发调试

### 安装运行

```bash
# 克隆仓库
git clone https://github.com/project-openan/registry-center.git
cd registry-center

# 创建并激活虚拟环境
python3 -m venv .venv
source .venv/bin/activate      # Linux
# .venv\Scripts\activate       # Windows

# 安装依赖
pip install -r requirements.txt

# 仅开发使用自签材料；生产提供受管理的证书/密钥，已有输出不覆盖。
# TLS 与数据签名分目录保存。
python -m generate_selfsign_cert etc/ssl serverAuth
python -m generate_selfsign_cert etc/ssl serverAuth --issue-client demo
python -m generate_selfsign_cert etc/sign_cert dataSigning
# 检查公开 server.conf.example / persistence.conf.example，仅缺文件时复制，不覆盖现场。
# 按安全指南设置实际 jwk_* 路径；init 的历史 sign_* 键不生效。
# 启动前配置 models.yaml、具名密钥及选定数据库 profile。
python -m agent_registry.init

# 启动服务
python -m agent_registry.start
```

公开配置使用 5000 端口 HTTPS，业务调用前核对 CA/SAN 与客户端身份。单改 enable_https=false 不是完整 HTTP 配置：证书所有者身份需要 mTLS。要在 HTTP 下认证调用者，使用 owner.identity.mode=token 并配置对应认证 provider，传输校验与应用授权分开设置。参见[传输策略](docs/transport-runtime.md)与安全能力指南，不为了跑通示例关闭卡片完整性或调用者授权。

Docker/Podman 打包、运行时凭据挂载、端口优先级及非交互初始化请参阅
[容器部署指南](docs/container-deployment.md)。

### 注册第一个 Agent

按完整 AgentCard 契约准备 agent-card.signed.json，按安全能力指南配置注册 Agent 的验签公钥/JKU。内容安全使用内置关键词黑名单；`models.yaml` 仅在需要语义检索/LLM 能力时配置。注册中心 dataSigning 密钥用于中心输出签名，不替代注册 Agent 自身签名。开启审核时，需发布后才能在发现接口查到卡片。

上述开发 mTLS 配置可这样调用；后续所有者操作需使用相同已验证客户端身份：

```python
import json
import requests

with open("agent-card.signed.json", encoding="utf-8") as source:
    card = json.load(source)
response = requests.post(
    "https://127.0.0.1:5000/rest/v1/registry-center/agent-cards",
    json={"agentCards": [card]},
    verify="etc/ssl/trust.cer",
    cert=("etc/ssl/demo-client.cer", "etc/ssl/demo-client.key"),
    timeout=30,
)
response.raise_for_status()
print(response.status_code)
```

Token 模式另带有权限的 vendor/admin Bearer；HTTPS 的 verify_client=false 只取消客户端证书要求，不取消应用身份或卡片验签。该示例要求已准备签名卡片/provider，不是匿名无签名注册捷径。

## 架构

```mermaid
flowchart TB
    subgraph clients[" "]
        direction LR
        rest["REST 客户端<br/>(HTTPS/TLS)"]
        cli["CLI 管理<br/>(本地)"]
    end

    subgraph server["注册中心服务"]
        direction TB
        mw["安全中间件<br/>流控限流 · 签名验证<br/>所有者隔离 · 内容安全"]
        core["RegistryCore<br/>增删改查 · 语义检索 · 审核"]
    end

    subgraph storage["存储后端"]
        direction LR
        file[("文件存储<br/>JSON")]
        pg[("SQL authority<br/>PostgreSQL / MySQL<br/>GaussDB / SQLite")]
        milvus[("Milvus<br/>向量数据库")]
    end

    subgraph ext["外部依赖"]
        llm["LLM 大模型"]
        auth["认证系统<br/>(宿主提供)"]
    end

    rest -->|"REST API"| mw
    cli -->|"UDS / TCP"| core
    mw --> core
    core --> file
    core --> pg
    core --> milvus
    core --> llm
    core --> auth

    style server fill:#e1f5fe,stroke:#0288d1
    style storage fill:#f3e5f5,stroke:#7b1fa2
    style clients fill:#e8f5e9,stroke:#388e3c
    style ext fill:#fff3e0,stroke:#f57c00
```

## API 概览

| 方法 | 端点 | 说明 |
|------|------|------|
| `POST` | `/rest/v1/registry-center/agent-cards` | 注册 AgentCard |
| `GET` | `/rest/v1/registry-center/agent-cards` | 查询 Agent 列表（可按名称/组织过滤） |
| `GET` | `/rest/v1/registry-center/agent-cards/{org}/{name}` | 查询指定 Agent 详情 |
| `PUT` | `/rest/v1/registry-center/agent-cards/{org}/{name}` | 更新指定 Agent |
| `DELETE` | `/rest/v1/registry-center/agent-cards/{org}/{name}` | 注销指定 Agent |
| `POST` | `/rest/v1/registry-center/agent-cards/semantic-query` | 按任务描述语义检索 Agent |
| `GET` | `/rest/v1/registry-center/agent-cards/manage` | 管理列表（含审核状态与登记层级） |
| `POST` | `/rest/v1/registry-center/agent-cards/{org}/{name}/{action}` | 审核操作：`publish`、`reject`、`deprecate` 或 `unpublish` |
| `GET` | `/rest/v1/registry-center/agent-cards/{org}/{name}/review-status` | 审核状态与状态变更历史 |
| `GET` | `/rest/v1/registry-center/operation-logs` | 审核操作审计日志 |
| `POST` | `/rest/v1/registry-center/agent-cards-with-layer` | 按层级查询 AgentCard |
| `GET` | `/rest/v1/registry-center/agent-cards-with-layer/{org}/{name}` | 查询带层级的 AgentCard 详情 |
| `POST` | `/rest/v1/registry-center/agent-cards-with-layer/semantic-query` | 带层级的语义检索 |
| `GET` | `/rest/v1/registry-center/keys` | 获取注册中心验签公钥（JWK Set） |
| `POST` | `/rest/v1/registry-center/agent-cards/{org}/{name}/heartbeat` | Agent 心跳上报 |
| `GET` | `/rest/v1/registry-center/agents/health` | 查询 Agent 健康状态列表 |
| `GET` | `/rest/v1/registry-center/agents/health/history` | 查询 Agent 健康状态变更历史 |
| `GET` | `/rest/v1/registry-center/agents/health/stream` | 订阅 Agent 健康状态变更（SSE） |
| `POST` | `/rest/v1/registry-center/subscriptions` | 创建变更订阅 |
| `GET` | `/rest/v1/registry-center/subscriptions` | 查询订阅列表 |
| `DELETE` | `/rest/v1/registry-center/subscriptions/{id}` | 删除订阅 |
| `GET` | `/rest/v1/registry-center/changes` | 变更对账查询（按版本号增量拉取） |

完整接口规范、请求/响应示例、错误码说明请参阅 [API 参考](docs/zh/注册中心API参考.md)。

## 配置速查

| 配置文件 | 用途 |
|----------|------|
| `etc/conf/server.conf` | 功能开关与部署接入信息：IP、端口、TLS/凭据引用、IAM 地址和身份模式 |
| `etc/conf/server.properties` | 运行参数与业务策略：TLS 协议/密码套件、资源限额、心跳周期、通知重试及 OAuth 缓存/scope 策略 |
| `etc/conf/persistence.conf` | 存储后端：`file`（默认）、`sqlite`、`postgresql`、`gauss`、`mysql` |
| `etc/conf/log_config.conf` | 审计日志轮转参数（文件大小、备份数量） |
| `.env` | 本地密钥（Git 忽略）；模型定义见 `etc/config/models.yaml` |

同一键只放在一个服务配置文件。加载顺序仍为 `server.conf` →
`server.properties` → `REGISTRY_*` 环境变量。重复定义会告警（只输出键名），
同时保留后加载值覆盖的历史行为。迁移时将**实际生效值**移到 `server.properties`，
再删除旧定义，不用模板默认值覆盖现场策略。初始化向导只修改部署信息和开关。
镜像从公开 `server.conf.example` 与 `server.properties` 初始化，不读取本地部署凭据。

模型定义放在本地（Git 忽略）的 `etc/config/models.yaml`，密钥来自环境变量或
`.env`：每条模型条目用 `provider`（默认 `openai_compatible`，`openai` 为旧别名）、`model`、`url` 描述，并用
`api_key_env` 填写**保存密钥的环境变量名**。`embed`、`rerank` 使用相同结构。
AOC 签名服务用 `provider: aoc_signed`，并在 `auth` 下填写 `app_key_env`、
`app_secret_env` 等。本地可参考
[`models.yaml.example`](etc/config/models.yaml.example) 与
[`.env.example`](.env.example)；系统环境变量优先于 `.env`。
协议请求/响应结构由内置 Profile 提供，应用不再读取旧 JSON。
存量部署可先运行 `python -m scripts.migrate_llm_config` 迁移配置。

交互式配置：

```bash
python -m agent_registry.init
```

数据库连接统一使用 `etc/conf/db/` 模板，密码由 `.env` / 环境变量引用；参见 [Database configuration / 数据库配置](docs/database-configuration.md)。旧连接配置不再作为运行时来源。

## CLI 管理

启动交互式命令行：
```bash
python -m agent_registry.cli
```

主要命令：

```bash
# Agent 管理
agent-registry> agent list                        # 查询全量 Agent
agent-registry> agent get -o MyOrg -n "My Agent"  # 查询 Agent 详情
agent-registry> agent approval -o MyOrg -n "My Agent" -r "同意发布"  # 发布待审核 Agent
agent-registry> agent reject -o MyOrg -n "My Agent" -r "描述与实测不符"  # 驳回待审核 Agent
agent-registry> agent deprecate -o MyOrg -n "My Agent" -r "已被新版本替代"  # 弃用 Agent
agent-registry> agent unpublish -o MyOrg -n "My Agent" -r "修改后需重新审核"  # 已发布 Agent 退回待审核
agent-registry> agent set-tags -o MyOrg -n "My Agent" -t tag1,tag2  # 设置标签

# 标签管理
agent-registry> tag create --name mytag           # 创建标签
agent-registry> tag list                          # 查看所有标签
agent-registry> tag update --id <uuid> --name newname  # 更新标签
agent-registry> tag delete --id <uuid>            # 删除标签
```

## 文档导航

| 文档 | 说明 |
|------|------|
| [用户指南](docs/zh/注册中心用户指南.md) | 特性介绍、安装部署、CLI 使用、接口能力、FAQ |
| [开发指南](docs/zh/注册中心开发指南.md) | 系统架构、Agent 注册流程、语义检索、自定义 LLM/处理器扩展 |
| [API 参考](docs/zh/注册中心API参考.md) | 完整 REST 接口规范，含请求参数、响应格式、状态码 |
| [安全能力指南](docs/zh/注册中心安全能力指南.md) | TLS 通信、访问控制、日志审计、内容安全、证书工具 |
| [系统集成指南](docs/zh/注册中心系统集成指南.md) | 第三方 OAuth 2.0 接入、取 token 与接入端口权限 |
| [升级与部署说明](docs/zh/注册中心升级与部署说明.md) | 版本行为变化、安全迁移与运维约束 |
| [GCP 容器化部署指南](docs/zh/注册中心GCP容器化部署指南.md) | 在 Google Cloud Platform 上容器化部署注册中心 |
| [容器部署](docs/container-deployment.md) | 镜像构建、运行时挂载、非 root 运行与探针 |
| [数据库配置](docs/database-configuration.md) | 数据库 profile 布局与凭据引用 |
| [传输与认证配置](docs/transport-runtime.md) | 传输、调用者身份与监听器职责 |
| [LLM 配置说明](etc/config/README_zh.md) | LLM 配置文件字段说明与示例 |

> 补充设计说明：[注册中心审核状态机设计](docs/zh/注册中心审核状态机设计.md)、[注册中心 Agent 层级注册 Release Note](docs/zh/注册中心Agent层级注册Release Note.md)、[知识图谱 API 实现说明](KNOWLEDGE_GRAPH_API_IMPLEMENTATION.md)。

## 部署说明

本项目仅交付源码，使用者需自行完成：

1. **构建安装**：在 Linux 服务器上安装依赖
2. **准备证书**：开发调试可用 `python -m generate_selfsign_cert etc/ssl serverAuth`。
   会在默认 TLS 路径生成 `server.cer`、`server_key.pem`、`cert_pwd` 和 `trust.cer`，
   并包含回环 SAN；所有已有输出禁止覆盖。明文口令与私钥一起保护，Windows 使用服务账号 ACL。
   签名材料独立生成：`python -m generate_selfsign_cert etc/sign_cert dataSigning`，
   与公开模板中的 `jwk_*` 路径匹配。
3. **交互式配置**：`python -m agent_registry.init`
4. **集成安全基础设施**：由部署方提供身份提供方、证书/密钥、数据库等基础设施，并在注册中心配置相应认证与授权策略
5. **权限最小化**：文件权限 `400`，目录权限 `700`，可执行 `.sh` 文件 `500`

> **注意：** 本模块用于内部系统集成，不可直接开放到公网，如需公网部署需同步提供防火墙、WAF、Web 认证等安全能力。

## 设计约束

- 单实例部署，非分布式架构
- 生产环境必须运行在 Linux 上，Windows 仅限开发调试
- Agent 注册数量上限默认 100 个（可通过 `agent.num.max` 配置）
- 请求体大小限制 1 MB
- AgentCard 不可包含个人数据（如电话号码）或敏感信息（如密码、凭据）

## 许可证

本项目基于 **Apache License 2.0** 开源协议。详见 [LICENSE](LICENSE)。
