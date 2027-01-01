# 3GPP MnS 同步注册发现

主服务的 A01–A10 接口提供 `MnsInfo` 管理服务和 `MgmtDataInfo` 管理数据能力的登记、修改、注销、单对象查询及条件发现。阶段一验收止于 OSS 获取目录记录及关联服务地址。

## 本地启用

1. 按 [契约清单](../agent_registry/mns/contract.json) 获取 [3GPP Forge Rel-20 固定 ZIP](https://forge.3gpp.org/rep/api/v4/projects/sa5%2FMnS/repository/archive.zip?sha=55bd19e699748d8580a376a0b1861376f5587516)，将 ZIP 以只读方式提供给 Registry。实现会校验 SHA-256 和主要 OAS 版本，离线解析传递引用。
2. 使用下列配置启动主服务。示例的接口版本、注册根和身份映射应按接入环境配置。默认关闭，启用后需要显式配置 MnS 授权。
3. 仓储复用已有后端连接。SQL 使用独立 `mns_registry_object` 表，file 在 AgentCard 数据文件同级的 `mns` 目录下原子更新 JSON。已验证 file、SQLite、PostgreSQL 16 和 MySQL 8。GaussDB 适配器通过 PostgreSQL 代理环境验证，真实 GaussDB 待验。

~~~properties
mns.enabled=true
mns.contract_bundle=/etc/openan/3gpp-mns-rel20.zip
mns.api_version=v1900
mns.registry_dn=DC=registry.example,SubNetwork=REG1,MnsRegistry=1
registry.public.base_url=https://registry.example
mns.query_limits={}
mns.authz={"certificate":{"pm-vendor":{"role":"producer"},"oss":{"role":"consumer","read":[["certificate","pm-vendor"]]}}}
~~~

根 URI 由注册根的 `SubNetwork` 推导，`Location` 使用配置的可信外部地址。目录对象的完整 DN 作主键，版本用于并发修改保护。注册根有存量记录时固定。授予 Producer 或管理员权限时，可用 `classes` 与 `operations` 限定 IOC 及允许方法，用 `read` 指定可读的 owner 范围。Token 使用 JSON 数组字符串 `["issuer","subject"]` 作为 `token` 下的身份键。

## 接口与测试

| 操作 | 路径 |
| --- | --- |
| 服务端分配 ID 的登记 | `POST /rest/v1/registry-center/ProvMnS/v1900/SubNetwork=REG1/MnsRegistry`，JSON 包含 `objectClass` 及 `"id":null` |
| 确定 ID 创建、详情、替换、局部更新、注销 | 在根路径追加 `/MnsInfo={id}` 或 `/MgmtDataInfo={id}`，使用 PUT、GET、PATCH、DELETE。PATCH 使用 `application/merge-patch+json`。 |
| 条件发现 | `GET` 根路径，支持 `scopeType`、可选 `scopeLevel`、`filter` 和 `attributes`，提供基于单个记录的组合匹配和层级响应。 |

PM 联调可先用确定 ID 的 PUT 登记 `MnsInfo=request`、`MnsInfo=report` 和 `MgmtDataInfo=pm`。用根路径 GET，传入 `scopeType=BASE_ALL`，并对 `filter=/MnsRegistry/MgmtDataInfo[supportedManagementData="RRU.PrbTotDl"][supportedReportingMethod="FILE"]` 做 URL 参数编码。根据返回的 DN 分别读取请求与报告服务。管理范围用 Rel-20 的 `[{"objectInstanceList":["DC=vendor.example,SubNetwork=SN1"]}]` 表示。

将 `OPENAN_TEST_MNS_ARCHIVE` 指向固定 ZIP，执行 `python -m pytest -q tests/test_mns_registry.py`。未设置 ZIP 时，仍执行授权、存储和路由测试，依赖正式模型的用例跳过。

### A01–A10 本地 HTTP 验证

执行 `python -m pytest -q -s tests/test_mns_live_http.py`。测试从隔离目录启动真实主服务进程，使用 SQLite 和主端口 Bearer 认证，从 HTTP 客户端发起以下操作。测试结束后停止监听进程。

| 接口 | 本地验证结果 |
| --- | --- |
| A01 | 两类对象 POST 返回 201，生成 ID 和 Location，可按 Location 回读。 |
| A02 | PM 请求与报告服务创建返回 201，全量替换返回 200，省略旧可选字段后该字段消失。 |
| A03 | 数据能力创建返回 201，重复 PUT 与全量替换返回 200，URI 与 Body 的 ID 不一致返回 400。 |
| A04 | 服务详情和属性投影返回 200，请求服务与报告服务均可按数据记录中的 DN 定位。 |
| A05 | 数据能力详情返回 200，能读取报告方式和两条服务 DN。 |
| A06 | 服务局部更新返回 200，未修改字段保留。 |
| A07 | 数据报告周期整组替换返回 200，非法更新返回 400，原记录保留。 |
| A08 | 注销服务返回 204，回读 404。引用它的数据记录仍可读取。 |
| A09 | 注销数据能力返回 204，回读 404。引用它的服务记录仍可读取。 |
| A10 | 服务侧按类型、能力查询并投影字段，数据侧按指标、上报方式、粒度联合查询。验证 FM、IDMS、204 无匹配、404 投影为空及 400 非法过滤。 |

两类记录在进程重启后均可读取。匿名访问、消费者写入、其他 owner 修改分别返回 401、403、404。AgentCard 查询返回 200。录入可空的数据能力、响应格式不匹配和未知 PATCH 字段的边界用例见 `tests/test_mns_registry.py`。

## 产品验收边界

- V1.4 引用的 Rel-20 YAML 已固定到提交 `55bd19e699748d8580a376a0b1861376f5587516`。其 `MnsInfo` 类型使用 `PROV_MNS`、`FAULT_SUPERVISION_MNS`、`STREAMING_DATA_REPORTING_MNS`、`FILE_DATA_REPORTING_MNS`。范围采用 `objectInstanceList`，首期仅开启 DN 分支。SRS 中的 CamelCase 和范围数组是评审示例。
- 当前开发校验处理固定快照中的三个 schema 表达问题。范围选择要求明确分支字段。数据类别采用明确标准枚举并与测量名区分。历史数据时长按信息模型接受 NULL。报告方法依据首期 SRS 支持 FILE 和 STREAM。
- 已用本地样例验证 PM 数据能力到两侧服务 DN 的定位，以及 FM、MDAS、IDMS 管理服务发现。正式产品 Release、准确 URI/POST/PATCH 规则、Jex 和错误媒体类型组合须由产品/标准负责人按 V1.4 第 7 章确认。当前固定快照作为研发和联调基线。
- 阶段一实现按直接属性的 Jex 和层级响应验证。采用 `attributes` 容器的客户端需要用目标标准包和真实报文确认契约。

### 正式产品互通待确认

| 待确认项 | 需要的证据 |
| --- | --- |
| 标准包 | 产品选定的 Release、版本、提交或发布包，以及正式 OAS 的依赖与校验结果。 |
| 模型与写入报文 | 实际 Producer 的 MnsInfo/MgmtDataInfo 正反例，确认范围和数据 choice、空值、枚举、POST 标识和 PATCH 媒体类型。 |
| 寻址、发现与错误 | 目标部署的根 DN 和 URI、Location，以及真实 OSS 的 Jex 编码、属性投影、层级响应、错误结构和媒体类型。 |
| 目标环境联调 | 实际 Producer 和 OSS 在目标 IAM 下交互的记录，能发现服务、定位 PM 数据能力及其关联服务，且权限行为符合部署要求。 |
| 可选部署范围 | 若产品需要 GeoArea/TAI，补目标 Schema 及样例。若部署真实 GaussDB，补该环境的存储验证。 |
