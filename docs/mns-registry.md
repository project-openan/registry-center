# 3GPP MnS 同步注册发现

主服务的 A01–A10 接口提供 `MnsInfo` 管理服务和 `MgmtDataInfo` 管理数据能力的登记、修改、注销、单对象查询及条件发现。阶段一验收止于 OSS 获取目录记录及关联服务地址。服务变更订阅、取消订阅和通知留待后续确认和排期。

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
| A10 | 服务侧按类型、能力查询并投影字段。数据侧联合查询指标、类别、上报方式和粒度，同一条记录里分组登记的指标和类别也能命中。验证 FM、IDMS、204 无匹配、404 投影为空及 400 非法过滤。 |

管理服务链路从 Producer 登记到 OSS 按类型或能力发现、投影和回读。数据链路从 PM 能力登记到 OSS 按指标、报告方式、粒度发现，再按 DN 读取请求和报告服务。

两类记录在进程重启后均可读取。匿名访问、消费者写入、其他 owner 修改分别返回 401、403、404。AgentCard 查询返回 200。录入可空的数据能力、响应格式不匹配和未知 PATCH 字段的边界用例见 `tests/test_mns_registry.py`。

## V1.4 开发契约

开发和本地联调使用固定的 3GPP Forge Rel-20 快照。Provisioning OAS 为 20.0.0，MnS Registry 与 Management Data Collection 两份 NRM OAS 为 20.2.0。仓库保存版本及 SHA-256 清单，部署提供只读 ZIP。见 [契约清单](../agent_registry/mns/contract.json)。

- 资源属性位于 JSON 顶层，mnsAddress 为 URI 字符串。mnsType 枚举为 PROV_MNS、FILE_DATA_REPORTING_MNS、STREAMING_DATA_REPORTING_MNS 和 FAULT_SUPERVISION_MNS。
- mnsScope 每项是带分支键的对象，阶段一仅开放 objectInstanceList。supportedManagementData 使用双层数组，按标准类别枚举区分数据类别和指标名。历史查询不支持时允许 historicalDataPeriod 为 null，报告方式限 FILE 和 STREAM。
- A10 直接按资源属性筛选。管理服务示例为 /MnsRegistry/MnsInfo[mnsType="FILE_DATA_REPORTING_MNS"]。数据能力示例见上文。发送请求时对 filter 参数值做 URL 编码。

A10 支持对同一个数据能力字段连续指定多个条件。例如，记录中 `supportedManagementData` 为 `[["RRU.PrbTotDl"], ["CAPACITY"]]` 时，以下筛选能同时匹配指标与类别。所有条件必须由同一条记录满足。若指标和类别分别登记在不同记录，查询无匹配。

~~~text
/MnsRegistry/MgmtDataInfo[supportedManagementData="RRU.PrbTotDl"][supportedManagementData="CAPACITY"]
~~~

### 与原始输入的差异

原始输入《3GPP注册发现标准能力.md》§2.3.3–§2.4.4 的部分示例使用 attributes 容器、mnsAddress.href 对象及包含 attributes 的 Jex。当前研发口径采用顶层属性、URI 字符串和直接属性 Jex。

原始输入的 MDAS 示例通过 POST 提交指定 ID，MDAS/IDMS 示例也未提供数据能力引用。当前 POST 使用 id:null，由服务端分配 ID；指定 ID 使用 PUT。当前 MnsInfo 要求至少一条 mgmtDataInfoRef。MDAS/IDMS 没有适用数据能力时的产品注册规则待确认。

V1.4 依据 TS 28.537 §6.5 补充 MgmtDataInfo，供 OSS 按指标和报告方式发现数据能力，并定位对应的请求和报告服务。

## 正式产品互通待确认

| 待确认项 | 需要的证据 |
| --- | --- |
| 目标标准包 | 产品选定的 Release、OAS 版本和传递依赖，以及对应的报文校验结果。 |
| Producer 写入 | 真实 MnsInfo 和 MgmtDataInfo 正反例，确认属性层级、枚举、choice、POST ID、PATCH 媒体类型，以及无真实数据能力引用的 MDAS/IDMS 注册规则。 |
| PM/KPI 条件支持 | TS 28.622 §4.3.75.3 规定条件支持测量粒度、报告周期和历史时长。当前未要求每个 PM/KPI 写入报文都带这三项。以目标报文确认必带、缺省与 null 规则。 |
| OSS 寻址与发现 | 实际根 DN 和 URI、Location、Jex、属性投影及层级响应。当前 BASE_ONLY/BASE_ALL 带 scopeLevel 返回 400。TS 32.158 V19.1 §6.1.2 约定该参数应省略，收到时忽略，目标行为待确认。 |
| 错误响应 | 确认状态映射、响应字段和媒体类型。当前实现返回 application/vnd.3gpp.error+json，固定 ProvMnS OAS 的默认错误响应声明 application/json。 |
| 目标环境联调 | 实际 Producer 和 OSS 在目标 IAM 下跑通管理服务发现和数据能力发现，验证关联 DN 定位及权限。产品若启用 GeoArea/TAI，补目标 Schema 与用例。若部署 GaussDB，在真实实例补验证。 |
