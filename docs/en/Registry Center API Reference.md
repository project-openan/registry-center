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
# Registry Center API Reference

> Applies to Registry Center v1.2.0 (26-winter).

## Before You Begin

### Introduction

  The Registry Center is a service focused on unified Agent management. It provides the following APIs:
  - **Register AgentCard**: Register Agents from different vendors into the center for unified management.
  - **Query AgentCard List**: Query the list of AgentCards matching specified conditions.
  - **Query Specific AgentCard**: Precisely look up a unique AgentCard instance by AgentCard name and organization.
  - **Update Specific AgentCard**: Update information of a specified AgentCard.
  - **Delete Specific AgentCard**: Delete an AgentCard that is no longer needed.
  - **Semantic Query AgentCard**: Search for matching AgentCards based on natural language semantics.
  - **Review AgentCard**: Publish, reject, deprecate, or unpublish a card with a required remark, and query its review status/history.
  - **Registration Layer**: Optional per-card layer metadata with layer-aware query and semantic search.
  - **Public Key Management**: Provide an API to retrieve the Registry Center's signing public key.
  - **Agent Heartbeat Reporting**: Agents periodically report liveness; the Registry Center maintains health status based on heartbeats.
  - **Agent Health Query**: Query the health status list of heartbeat-monitored Agents.
  - **Agent Health History and Stream**: Query health transitions and subscribe to live health changes.
  - **Change Subscription Management**: Create, query, and delete registry change broadcast subscriptions.
  - **Change Reconciliation**: Pull registry change events by version number so subscribers can catch up.
  - **Operation Log**: Query the recorded review-operation trail.

### Constraints and Limitations

  For details, see the interface constraints of each API.

  For AgentCard registration/update, `agentCards` must be a non-empty list of
  objects conforming to the AgentCard schema. PUT requires each Card's `name`
  and `provider.organization` to match the URL; it never renames an identity or
  rewrites signed payloads. A malformed item returns 422; if earlier items in
  the batch succeeded, `registeredAgents` / `updatedAgents` records that partial
  success. The batch is not an all-or-nothing transaction.

### Transport, Caller Identity and Permissions

HTTP/HTTPS, incoming client certificates, caller Token authentication, owner authorization and
AgentCard JWS signatures are independent. Disabling peer-certificate verification does not disable authentication.

| Listener | Caller identity | Operation boundary |
| --- | --- | --- |
| Main `/rest/v1/registry-center/*` | `owner.identity.mode=token`: Bearer validated by the configured `integration.auth.*` provider | Ordinary roles discover public cards; `vendor_agent` can write/heartbeat cards permitted by the owner guard (any matching card when isolation is disabled); `nms_oss` has administrative access. |
| Main, certificate/proxy identity | Existing certificate or trusted proxy identity policy | Certificate identity requires HTTPS with client verification; only trust explicitly configured proxies. |
| Integration `/integration/*` | Independently configured Token/mTLS provider | Role/operation-specific policy; this is not the main API port. Token acquisition is available only when the integration API/provider supports it. |

In main-port Token mode, administrative endpoints—including the management list, review actions, review-status, operation-logs, subscriptions, and health list/history/stream—require the `nms_oss` role; other authenticated roles receive 403. Owner isolation does not gate these administrative routes.

Example main-port discovery (`REGISTRY_API_TOKEN` comes from your configured identity provider):

```bash
curl --cacert /secure/trust.cer \
  --cert /secure/client.cer --key /secure/client.key \
  -H "Authorization: Bearer ${REGISTRY_API_TOKEN}" \
  https://registry.example/rest/v1/registry-center/agent-cards
```

With `verify_client=true` (the default), include the client certificate and key;
with `verify_client=false`, only the token is required.

401 means missing/invalid/expired credentials (or an independently failed card-signature check);
403 means verified identity without role/owner permission; 503 means required authentication,
signing or storage capability is unavailable. Provider failure does not become anonymous access.
This service is not the orchestration center's web-account login server.

The JWKS `/rest/v1/registry-center/keys` route is exempt from application Token authentication.
That exemption cannot bypass TLS: when `verify_client=true`, every HTTPS connection, including JWKS,
must present a valid client certificate. See [current transport details](../transport-runtime.md).

## Register AgentCard

- Typical Scenario

    When operators or device vendors need to register a new AgentCard, they can call this API to create a new AgentCard record in the Registry Center component.

- Description

    Register a specified AgentCard with the Registry Center.

- Interface Constraints

  - The size of a single AgentCard registration request body must not exceed 1024 KB.
  - The maximum concurrency for this API on a single instance is 50.

- Method

    POST

- URI

    */rest/v1/registry-center/agent-cards*

- Request Parameters

  <a id="table-1-body-parameters"></a>**Table 1** body parameters

    | Parameter Name | Required | Type              | Value Range                                                          | Default | Description |
    |------------|------|-----------------|---------------------------------------------------------------|-----|------|
    | agentCards | Yes    | array_reference | Supports single or batch registration; must be a non-empty list. Batch registration processes cards in order and stops at the first failure (fail-fast); cards already registered are reported in the registeredAgents field of the error response. See [Table 2](#table-2-agentcard-object-parameters) for details. | -   | -    |

  <a id="table-2-agentcard-object-parameters"></a>**Table 2** AgentCard object parameters
    
    | Parameter Name      | Required | Type              | Value Range                                                                                         | Default | Description               |
    |---------------------|------|-----------------|-----------------------------------------------------------------------------------------------------|-----|---------------------------|
    | name                | Yes    | string          | 1–100 characters. Must match the regular expression `^[a-zA-Z0-9_-]+(?:\s+[a-zA-Z0-9_-]+)*$`.         | -   | AgentCard name.           |
    | description         | Yes    | string          | Maximum 1000 characters.                                                                            | -   | AgentCard description.    |
    | version             | Yes    | string          | Maximum 50 characters.                                                                              | -   | AgentCard version.        |
    | provider            | Yes    | reference       | See [Table 4](#table-4-agentprovider-object-parameters) for details.                                | -   | Provider information.     |
    | skills              | Yes    | array_reference | Maximum: 100 skills (an empty list is accepted); maximum JSON serialized length per skill: 4096 characters. See [Table 7](#table-7-agentskill-object-parameters) for details. | -   | Skill list.               |
    | capabilities        | Yes    | reference       | Must be present; an empty object `{}` is accepted. See [Table 5](#table-5-agentcapabilities-object-parameters) for details. | -   | AgentCard capabilities.   |
    | supportedInterfaces | Yes    | array_reference | At least one interface; the registry does not enforce the 1–3 range from the A2A schema. See [Table 3](#table-3-agentinterface-object-parameters) for details. | -   | Supported protocols.      |
    | signatures          | Conditional | array       | Required when `signature_validation_enabled=true` (default); optional when signature verification is disabled. | -   | AgentCard integrity signatures. The default configuration rejects unsigned or invalid cards with 401. |
    | defaultInputModes   | No    | array of string  | List of supported default input media types (MIME types).                                          | -   | Default input modes.      |
    | defaultOutputModes  | No    | array of string  | List of supported default output media types (MIME types).                                         | -   | Default output modes.     |

  > Runtime note: the current validation enforces the maximum lengths above but does not reject empty `description` or `version`, and an empty `skills` list is accepted. `provider.organization` must be a single path segment (no `/`, `\`, `.` or `..`) and must not contain dangerous characters.

  <a id="table-3-agentinterface-object-parameters"></a>**Table 3** AgentInterface object parameters

    | Parameter Name   | Required | Type     | Value Range                                | Default | Description                                                       |
    |:----------------|:-----|:-------|:--------------------------------------------|:----|:-------------------------------------------------------------------|
    | url             | Yes    | string | 1–1024 characters; must be a valid Web URL.  | -   | The base URL of the interface, used for sending A2A requests.     |
    | protocolBinding | Yes    | string | Must not be empty or whitespace only.       | -   | Protocol binding identifier, indicating the transport protocol used by this interface. |
    | protocolVersion | No     | string | -                                           | -   | A2A protocol version number, indicating the A2A protocol version supported by this interface. |

  <a id="table-4-agentprovider-object-parameters"></a>**Table 4** AgentProvider object parameters

    | Parameter Name | Required | Type     | Value Range                              | Default | Description                                                                 |
    |:-------------|:-----|:-------|:------------------------------------------|:----|:-----------------------------------------------------------------------------|
    | organization | Yes    | string | 1–100 characters; must not be empty.       | -   | The organization name of the Agent provider, used to identify the source organization or development team of the Agent. |
    | url          | No    | string | Optional; when present, 1–1024 characters and a valid Web URL. | -   | The official website link of the Agent provider, for users to learn about the organization background or obtain technical support. |

  <a id="table-5-agentcapabilities-object-parameters"></a>**Table 5** AgentCapabilities object parameters

    | Parameter Name     | Required | Type              | Value Range                                                                                                                               | Default | Description                                                                                                                                                                              |
    |:------------------|:-----|:----------------|:-------------------------------------------------------------------------------------------------------------------------------------------|:------|:----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
    | streaming         | No    | boolean         | true or false.                                                                                                                             | false | Whether streaming is supported. If true, the Agent can return response content in real time via Server-Sent Events (SSE); if false, only one-shot synchronous responses are supported. |
    | pushNotifications | No    | boolean         | true or false.                                                                                                                             | false | Whether push notifications are supported. If true, the Agent can proactively send task status updates and artifact notifications to the client; requires PushNotificationConfig configuration. |
    | extendedAgentCard | No    | boolean         | true or false.                                                                                                                             | false | Declares whether the Agent supports providing an extended version of the Agent Card after authentication.                                                                           |
    | extensions        | No    | array_reference | Maximum: 10 extensions; maximum JSON serialized length per extension: 512 characters. See [Table 6](#table-6-agentextension-object-parameters) for details. | -     | List of supported extension capabilities, used to declare A2A protocol extension features implemented by the Agent.                                                           |

  <a id="table-6-agentextension-object-parameters"></a>**Table 6** AgentExtension object parameters

    | Parameter Name | Required | Type      | Value Range     | Default | Description                                                                                       |
    |:------------|:-----|:--------|:-----------------|:------|:-------------------------------------------------------------------------------------------|
    | uri         | Yes    | string  | -                | -     | The unique identifier of the extension; must be a versioned URI format for globally unique identification.      |
    | description | No    | string  | -                | -     | Human-readable description of the extension feature, describing how the Agent uses this extension.        |
    | required    | No    | boolean | true or false.    | false | Indicates whether the client must support this extension. If true, the client must understand and activate this extension, otherwise the Agent will reject the request. |
    | params      | No    | object  | -                | -     | Extension-specific configuration or discovery parameters, used to pass additional information needed for extension initialization.        |

  <a id="table-7-agentskill-object-parameters"></a>**Table 7** AgentSkill object parameters

    | Parameter Name | Required | Type              | Value Range | Default | Description                                              |
    |:------------|:-----|:----------------|:-------------|:----|:--------------------------------------------------|
    | id          | Yes    | string          | -            | -   | The unique identifier of the skill, used to distinguish different skills within the AgentCard. |
    | name        | Yes    | string          | -            | -   | The human-readable name of the skill, the skill title displayed to end users.                |
    | description | Yes    | string          | -            | -   | Detailed functional description of the skill, helping clients understand the specific role and applicable scenarios of this skill. |
    | tags        | No    | array of string | -            | -   | Keyword tags for categorization and discovery, facilitating client-side retrieval and matching of skills by category.     |
    | inputModes | No    | array of string | -            | -   | List of supported input media types (MIME types).                                           |
    | outputModes | No    | array of string | -            | -   | List of supported output media types (MIME types).                                          |

  > The request example below is unsigned and works only when `signature_validation_enabled=false`. With the default configuration (`true`), include a valid `signatures` entry; an unsigned or invalid card returns 401. See the [Development Guide](./Registry%20Center%20Development%20Guide.md#agent-registration-scenario) for signing.

- Request Example

    ```json
    POST /rest/v1/registry-center/agent-cards HTTP/1.1
    Host: your-domain.com
    Content-Type: application/json
    {
      "agentCards": [
        {
          "name": "RAN Energy Saving Agent",
          "description": "RAN Energy Saving Agent for autonomous closed-loop energy efficiency optimization, including intent exploration, fulfillment, effect evaluation and reporting.",
          "version": "1.0.0",
          "provider": {
            "organization": "Org",
            "url": "https://example.com"
          },
          "skills": [
            {
              "id": "ran-es-intent-exploration",
              "name": "RAN ES Intent Exploration",
              "description": "Evaluate and determine best possible values for RAN ES intent targets, considering current resource conditions and system capabilities.",
              "tags": [
                "wireless",
                "energy-saving",
                "intent"
              ]
            },
            {
              "id": "ran-es-intent-lifecycle-management",
              "name": "RAN ES Intent Lifecycle Management",
              "description": "Manage RAN ES intent lifecycle including creation, modification, deletion, activation, deactivation, and perform data collection, analysis, solution formulation and configuration.",
              "tags": [
                "wireless",
                "energy-saving",
                "intent"
              ]
            },
            {
              "id": "ran-es-intent-reporting",
              "name": "RAN ES Intent Reporting",
              "description": "Provide intent report query, subscription and notification capabilities, reporting intent fulfillment status, achieved values, recommended values and configuration changes.",
              "tags": [
                "wireless",
                "energy-saving",
                "reporting"
              ]
            }
          ],
          "capabilities": {
            "streaming": true,
            "pushNotifications": false,
            "extensions": []
          },
          "defaultInputModes": [
            "text",
            "json"
          ],
          "defaultOutputModes": [
            "text",
            "json"
          ],
          "supportedInterfaces": [
            {
              "protocolBinding": "GRPC",
              "protocolVersion": "1.0.0",
              "url": "http://127.0.0.1:5000/"
            },
            {
              "protocolBinding": "HTTP+JSON",
              "protocolVersion": "1.0.0",
              "url": "http://127.0.0.1:5000/"
            }
          ]
        }
      ]
    }
    ```

- Response Parameters

    Registration successful returns a results array with one entry per card, in the same order as the request agentCards.

    | Parameter | Type | Description |
    |------|----|------|
    | results[].name           | string  | AgentCard name. |
    | results[].organization   | string  | Provider organization. |
    | results[].status         | string  | Status after registration: published (searchable) or registered (pending approval when agent_approval_enabled=true). |
    | results[].registrySigned | boolean | Whether the registry center has countersigned the card. |
    | results[].layer          | string  | Registration layer. Present when the request uses the wrapped `{agentCard, layer}` format; legacy direct AgentCard responses omit it. |

- Response Example

    Registration successful:

    ```json
    HTTP/1.1 201 Created
    {
      "results": [
        {
          "name": "RAN Energy Saving Agent",
          "organization": "Org",
          "status": "published",
          "registrySigned": false
        }
      ]
    }
    ```

    In batch registration, the first failed card aborts the request (fail-fast). The error response additionally carries a registeredAgents field listing the cards already registered by this request, so the client can determine the retry scope:

    ```json
    {
      "errors": {"error": [{"errorMessage": "Card 2/2 (Bad Agent!): ..."}]},
      "registeredAgents": [
        {"name": "RAN Energy Saving Agent", "organization": "Org", "status": "published", "registrySigned": false}
      ]
    }
    ```

- Status Codes

| Status Code | Description                          |
|--------|--------------------------------------|
| 201 | Registration successful.             |
| 401 | Caller authentication or card signature verification failed.       |
| 413 | Request body too large.              |
| 422 | Registration failed, AgentCard parameter validation failed. |
| 409 | Registration failed, registration count exceeds limit or duplicate registration. |
| 503 | Service busy.                        |

## Query AgentCard List

- Typical Scenario

    When users need to query Agent information, they can call this API to retrieve the Agent list.

- Description

  - Returns only published, complete cards (and healthy cards when heartbeat hiding is enabled).
  - Without `layer`, sending both `name` and `organization` performs an exact, case-sensitive key lookup; only `name` uses case-insensitive substring matching, and `organization` is exact.
  - Supports multi-condition combined queries (AND logic).
  - All query parameters are optional; when no parameters are provided, all discoverable Agents are returned.

- Interface Constraints

  - When no parameters are provided, all discoverable Agents in the system are returned (default registration limit is 100), not pending, rejected, deprecated, unhealthy-hidden, or incomplete cards.
  - When parameters are provided, results are returned based on actual matches, with a minimum of 0 results.
  - The maximum concurrency for this API on a single instance is 100.

- Method

    GET

- URI

    */rest/v1/registry-center/agent-cards*

- Request Parameters

  <a id="table-8-query-parameters"></a>**Table 8** query parameters

    | Parameter Name | Type     | Required | Default | Description                                           |
    |--------------|--------|----|-----|------------------------------------------------|
    | name         | string | No  | -   | Agent name. Fuzzy (case-insensitive substring) only when `organization` is omitted; when `organization` is also supplied, both form an exact case-sensitive key match. |
    | organization | string | No  | -   | Organization name for exact-match query. Case-sensitive matching is supported. |
    | layer        | string | No  | -   | Registration layer for exact-match filtering. Non-empty string, maximum 64 characters; case-sensitive. |

- Request Example

  - Query all Agents

    ```json
    GET /rest/v1/registry-center/agent-cards HTTP/1.1
    Host: your-domain.com
    Content-Type: application/json
    ```

  - Query by name

    ```json
    GET /rest/v1/registry-center/agent-cards?name=RAN%20Energy%20Saving%20Agent HTTP/1.1
    Host: your-domain.com
    Content-Type: application/json
    ```

  - Query by organization

    ```json
    GET /rest/v1/registry-center/agent-cards?organization=Org HTTP/1.1
    Host: your-domain.com
    Content-Type: application/json
    ```

  - Combined query (AND)

    ```json
    GET /rest/v1/registry-center/agent-cards?name=RAN%20Energy%20Saving%20Agent&organization=Org HTTP/1.1
    Host: your-domain.com
    Content-Type: application/json
    ```

- Response Parameters

    <a id="table-9-response-parameters"></a>**Table 9** response parameters
    
    | Parameter Name | Type              | Value Range | Default | Description               |
    |------|-----------------|----|-----|--------------------|
    | agentCards | array_reference | -  | -   | List of matching Agents. See [Table 2](#table-2-agentcard-object-parameters) for details. |

- Response Example

    ```json
    {
      "agentCards": [
        {
          "name": "RAN Energy Saving Agent",
          "description": "RAN Energy Saving Agent for autonomous closed-loop energy efficiency optimization, including intent exploration, fulfillment, effect evaluation and reporting.",
          "version": "1.0.0",
          "provider": {
            "organization": "Org",
            "url": ""
          },
          "skills": [
            {
              "id": "ran-es-intent-exploration",
              "name": "RAN ES Intent Exploration",
              "description": "Evaluate and determine best possible values for RAN ES intent targets, considering current resource conditions and system capabilities.",
              "tags": [
                "wireless",
                "energy-saving",
                "intent"
              ]
            },
            {
              "id": "ran-es-intent-lifecycle-management",
              "name": "RAN ES Intent Lifecycle Management",
              "description": "Manage RAN ES intent lifecycle including creation, modification, deletion, activation, deactivation, and perform data collection, analysis, solution formulation and configuration.",
              "tags": [
                "wireless",
                "energy-saving",
                "intent"
              ]
            },
            {
              "id": "ran-es-intent-reporting",
              "name": "RAN ES Intent Reporting",
              "description": "Provide intent report query, subscription and notification capabilities, reporting intent fulfillment status, achieved values, recommended values and configuration changes.",
              "tags": [
                "wireless",
                "energy-saving",
                "reporting"
              ]
            }
          ],
          "capabilities": {
            "streaming": true,
            "pushNotifications": false,
            "extensions": []
          },
          "defaultInputModes": [
            "text",
            "json"
          ],
          "defaultOutputModes": [
            "text",
            "json"
          ],
          "supportedInterfaces": [
            {
              "protocolBinding": "GRPC",
              "protocolVersion": "1.0.0",
              "url": "http://127.0.0.1:5000/"
            },
            {
              "protocolBinding": "HTTP+JSON",
              "protocolVersion": "1.0.0",
              "url": "http://127.0.0.1:5000/"
            }
          ]
        }
      ]
    }
    ```

- Status Codes

  | Status Code | Description               |
  |--------|----------------------|
  | 200 | Query successful, returns matching agents (empty list if none found). |
  | 500 | Query failed, internal service error. |
  | 503 | Service busy.             |

## Query Specific AgentCard

- Typical Scenario

    Based on the name and organization parameters provided by the user, precisely query the Agent corresponding to the name and organization.

- Description

    Based on the unique combination of Agent name and organization, precisely query and return the complete details of a single Agent. Only agents in published status are returned, and a published card that lacks the fields consumers need (see Table 2 and Table 3) is hidden as well; if the agent does not exist, is not published or is hidden, the API returns 200 with an empty agentCards list, without distinguishing the cases.

- Interface Constraints

    The maximum concurrency for this API on a single instance is 100.

- Method

    GET

- URI

    */rest/v1/registry-center/agent-cards/{organization}/{name}*

- Request Parameters

  <a id="table-10-path-parameters"></a>**Table 10** path parameters

    | Parameter Name | Type     | Required | Description                                                         |
    |--------------|--------|----|--------------------------------------------------------------|
    | name         | string | Yes  | Agent name, passed as a path parameter. The name of the Agent to query.        |
    | organization | string | Yes  | The organization name to which the Agent belongs, passed as a path parameter. Together with name, it uniquely identifies an Agent. |

- Request Example

  ```json
  GET /rest/v1/registry-center/agent-cards/Org/RAN%20Energy%20Saving%20Agent HTTP/1.1
  Host: your-domain.com
  Content-Type: application/json
  ```

- Response Parameters

    <a id="table-11-response-parameters"></a>**Table 11** response parameters
    
    | Parameter Name | Type    | Value Range | Default | Description                 |
    |------|-------|----|-----|----------------------|
    | agentCards    | array_reference | -  | -   | List of matching Agents. See [Table 2](#table-2-agentcard-object-parameters) for details. |

- Response Example

   ```json
   {
     "agentCards": [
       {
         "name": "RAN Energy Saving Agent",
        "description": "RAN Energy Saving Agent for autonomous closed-loop energy efficiency optimization, including intent exploration, fulfillment, effect evaluation and reporting.",
        "version": "1.0.0",
        "provider": {
          "organization": "Org",
          "url": ""
        },
        "skills": [
          {
            "id": "ran-es-intent-exploration",
            "name": "RAN ES Intent Exploration",
            "description": "Evaluate and determine best possible values for RAN ES intent targets, considering current resource conditions and system capabilities.",
            "tags": [
              "wireless",
              "energy-saving",
              "intent"
            ]
          },
          {
            "id": "ran-es-intent-lifecycle-management",
            "name": "RAN ES Intent Lifecycle Management",
            "description": "Manage RAN ES intent lifecycle including creation, modification, deletion, activation, deactivation, and perform data collection, analysis, solution formulation and configuration.",
            "tags": [
              "wireless",
              "energy-saving",
              "intent"
            ]
          },
          {
            "id": "ran-es-intent-reporting",
            "name": "RAN ES Intent Reporting",
            "description": "Provide intent report query, subscription and notification capabilities, reporting intent fulfillment status, achieved values, recommended values and configuration changes.",
            "tags": [
              "wireless",
              "energy-saving",
              "reporting"
            ]
          }
        ],
        "capabilities": {
          "streaming": true,
          "pushNotifications": false,
          "extensions": []
        },
        "defaultInputModes": [
          "text",
          "json"
        ],
        "defaultOutputModes": [
          "text",
          "json"
        ],
        "supportedInterfaces": [
          {
            "protocolBinding": "GRPC",
            "protocolVersion": "1.0.0",
            "url": "http://127.0.0.1:5000/"
          },
          {
            "protocolBinding": "HTTP+JSON",
            "protocolVersion": "1.0.0",
            "url": "http://127.0.0.1:5000/"
          }
        ]
      }
    ]
  }
  ```

- Status Codes

  | Status Code | Description                      |
  |--------|----------------------------|
  | 200 | Query successful (returns an empty agentCards list if the agent does not exist, is not published or is hidden as incomplete). |
  | 500 | Query failed, internal service error.         |
  | 503 | Service busy.                          |

## Update Specific AgentCard

- Typical Scenario

    If the information of a registered Agent has changed, the user needs to call this API to update the Agent information.

- Description

    Completely replace an existing Agent. This API uses the complete AgentCard data in the request body to replace all information of the existing Agent. The name and organization in the request body must match the path parameters and query parameters. The agentCards list in the request body must be non-empty; an empty list returns 422. Updating a `rejected` card is the owner's resubmission path: the status returns to `registered` (pending review), a `resubmitted` history entry is recorded, and the card remains undiscoverable until published. A `deprecated` card cannot be updated and returns 409.

- Interface Constraints

    The maximum concurrency for this API on a single instance is 100.

- Method

    PUT

- URI

    */rest/v1/registry-center/agent-cards/{organization}/{name}*

- Request Parameters

  <a id="table-12-path-parameters"></a>**Table 12** path parameters

    | Parameter Name | Type     | Required | Description                                                                     |
    |--------------|--------|----|--------------------------------------------------------------------------|
    | name         | string | Yes  | The name of the Agent to be updated, passed as a path parameter. This value must match the name field in the request body.         |
    | organization | string | Yes  | The organization name of the Agent to be updated. This value must match the provider.organization field in the request body. |

- Request Example

  ```json
  PUT /rest/v1/registry-center/agent-cards/Org/RAN%20Energy%20Saving%20Agent HTTP/1.1
  Host: your-domain.com
  Content-Type: application/json
  {
    "agentCards": [
      {
        "name": "RAN Energy Saving Agent",
        "description": "RAN Energy Saving Agent for autonomous closed-loop energy efficiency optimization, including intent exploration, fulfillment, effect evaluation and reporting.",
        "version": "1.0.0",
        "provider": {
          "organization": "Org",
          "url": ""
        },
        "skills": [
          {
            "id": "ran-es-intent-exploration",
            "name": "RAN ES Intent Exploration",
            "description": "Evaluate and determine best possible values for RAN ES intent targets, considering current resource conditions and system capabilities.",
            "tags": [
              "wireless",
              "energy-saving",
              "intent"
            ]
          },
          {
            "id": "ran-es-intent-lifecycle-management",
            "name": "RAN ES Intent Lifecycle Management",
            "description": "Manage RAN ES intent lifecycle including creation, modification, deletion, activation, deactivation, and perform data collection, analysis, solution formulation and configuration.",
            "tags": [
              "wireless",
              "energy-saving",
              "intent"
            ]
          },
          {
            "id": "ran-es-intent-reporting",
            "name": "RAN ES Intent Reporting",
            "description": "Provide intent report query, subscription and notification capabilities, reporting intent fulfillment status, achieved values, recommended values and configuration changes.",
            "tags": [
              "wireless",
              "energy-saving",
              "reporting"
            ]
          }
        ],
        "capabilities": {
          "streaming": true,
          "pushNotifications": false,
          "extensions": []
        },
        "defaultInputModes": [
          "text",
          "json"
        ],
        "defaultOutputModes": [
          "text",
          "json"
        ],
        "supportedInterfaces": [
          {
            "protocolBinding": "GRPC",
            "protocolVersion": "1.0.0",
            "url": "http://127.0.0.1:5000/"
          },
          {
            "protocolBinding": "HTTP+JSON",
            "protocolVersion": "1.0.0",
            "url": "http://127.0.0.1:5000/"
          }
        ]
     }
    ]
  }
  ```

- Response Parameters

    Update successful returns a results array with one entry per card, in the same order as the request agentCards.

    | Parameter | Type | Description |
    |------|----|------|
    | results[].name           | string  | AgentCard name. |
    | results[].organization   | string  | Provider organization. |
    | results[].registrySigned | boolean | Whether the registry center has countersigned the card. |
    | results[].layer          | string  | Registration layer. Present for a wrapped update that supplies a layer. |

- Response Example

    Update successful:

    ```json
    HTTP/1.1 200 OK
    {
      "results": [
        {
          "name": "RAN Energy Saving Agent",
          "organization": "Org",
          "registrySigned": false
        }
      ]
    }
    ```

    In batch update, the first failed card aborts the request (fail-fast). The error response additionally carries an updatedAgents field listing the cards already updated by this request.

- Status Codes

    | Status Code | Description                          |
    |--------|--------------------------------------|
    | 200 | Update successful.                   |
    | 400 | Parameter validation failed.         |
    | 401 | Caller authentication or card signature verification failed.       |
    | 403 | Permission denied.                   |
| 404 | Query failed, Agent not found.      |
| 409 | The card is deprecated and cannot be updated. |
    | 422 | Update failed, AgentCard parameter validation failed. |
    | 503 | Service busy.                        |

## Delete Specific AgentCard

- Typical Scenario

    If a registered Agent needs to be unregistered, the user needs to call this API to deregister the Agent information.

- Description

    Remove the specified Agent from the Agent Registry Center. This operation completely deletes the Agent's registration information, after which the Agent can no longer be scheduled and used by workflows.

- Interface Constraints

    The maximum concurrency for this API on a single instance is 50.

- Method

    DELETE

- URI

    */rest/v1/registry-center/agent-cards/{organization}/{name}*

- Request Parameters

  <a id="table-13-path-parameters"></a>**Table 13** path parameters

    | Parameter Name | Type     | Required | Description                                                           |
    |--------------|--------|----|----------------------------------------------------------------|
    | name         | string | Yes  | The name of the Agent to be unregistered, passed as a path parameter. Used to uniquely identify the Agent to be deleted.       |
    | organization | string | Yes  | The organization name of the Agent to be unregistered, passed as a path parameter. Together with name, it uniquely identifies an Agent. |

- Request Example

  ```json
  DELETE /rest/v1/registry-center/agent-cards/Org/RAN%20Energy%20Saving%20Agent HTTP/1.1
  Host: your-domain.com
  Content-Type: application/json
  ```

- Response Parameters

    | Parameter | Type | Description |
    |------|----|------|
    | name         | string  | Name of the deleted Agent. |
    | organization | string  | Provider organization. |
    | deleted      | boolean | Always true, indicating successful deletion. |

- Response Example

    Deletion successful:

    ```json
    HTTP/1.1 200 OK
    {
      "name": "RAN Energy Saving Agent",
      "organization": "Org",
      "deleted": true
    }
    ```

- Status Codes

  | Status Code | Description                      |
  |--------|----------------------------|
  | 200 | Deletion successful.                 |
  | 403 | Permission denied.                   |
  | 404 | Deletion failed, Agent not found.        |
  | 503 | Service busy.                          |

## Semantic Query AgentCard

- Typical Scenario

    The user inputs a task description in natural language, and the system identifies the semantic intent of the task and returns the list of Agents best matching the task for the user to select and invoke.

- Description

    This API receives a natural language task description and selects matching published Agents. Pending cards, and published cards that lack the fields consumers need, are excluded before the selection model is called. Semantic retrieval depends on the `chat` capability defined in `etc/config/models.yaml` — the entry names its secret through `api_key_env`, and the value comes from the process environment or `.env`. Missing model configuration, model invocation failure, or invalid model output returns 503; a successful search with no matches returns 200 with an empty agentCards list.

- Interface Constraints

    The maximum concurrency for this API on a single instance is 100.

- Method

    POST

- URI

    */rest/v1/registry-center/agent-cards/semantic-query*

- Request Parameters

  <a id="table-14-body-parameters"></a>**Table 14** body parameters

    | Parameter Name | Type     | Required | Default | Description                                                              |
    |------|--------|----|-----|-------------------------------------------------------------------|
    | task | string | Yes  | -   | Non-blank natural language task description, at most 10,000 characters. |
    | layer | string | No | - | Registration layer for exact-match filtering. Non-empty string, maximum 64 characters; case-sensitive. |
    | topN | integer | No | 10 | Requested result limit passed to the selection model, 1–50; the current implementation does not enforce it as a hard result cap. When the JSON body contains `layer` or `topN`, the body `topN` is used and query `top_n` is ignored. |

  The main port accepts the query parameter `top_n` (default 10, integer 1–50). If the JSON body contains `layer` or `topN`, the body `topN` is used (default 10) and the query `top_n` is ignored.
  The integration port accepts the JSON field `topN` with the same default and
  bounds; it rejects booleans, fractions and numeric strings rather than
  coercing or clamping them. Invalid task/count input returns 422 before any
  model call.

- Request Example

  - Basic query

    ```json
    POST /rest/v1/registry-center/agent-cards/semantic-query HTTP/1.1
    Host: your-domain.com
    Content-Type: application/json
    {
      "task": "Need to query intent report"
    }
    ```

- Response Parameters

    <a id="table-15-response-parameters"></a>**Table 15** response parameters
    
    | Parameter Name | Type    | Value Range | Default | Description               |
    |------|-------|---|-----|--------------------|
    | agentCards    | array_reference | - | -   | List of matching Agents. See [Table 2](#table-2-agentcard-object-parameters) for details. |

- Response Example

   - Query successful
      ```json
      {
        "agentCards": [
          {
            "name": "RAN Energy Saving Agent",
            "description": "RAN Energy Saving Agent for autonomous closed-loop energy efficiency optimization, including intent exploration, fulfillment, effect evaluation and reporting.",
            "version": "1.0.0",
            "provider": {
              "organization": "Org",
              "url": ""
            },
            "skills": [
              {
                "id": "ran-es-intent-exploration",
                "name": "RAN ES Intent Exploration",
                "description": "Evaluate and determine best possible values for RAN ES intent targets, considering current resource conditions and system capabilities.",
                "tags": [
                  "wireless",
                  "energy-saving",
                  "intent"
                ]
              },
              {
                "id": "ran-es-intent-lifecycle-management",
                "name": "RAN ES Intent Lifecycle Management",
                "description": "Manage RAN ES intent lifecycle including creation, modification, deletion, activation, deactivation, and perform data collection, analysis, solution formulation and configuration.",
                "tags": [
                  "wireless",
                  "energy-saving",
                  "intent"
                ]
              },
              {
                "id": "ran-es-intent-reporting",
                "name": "RAN ES Intent Reporting",
                "description": "Provide intent report query, subscription and notification capabilities, reporting intent fulfillment status, achieved values, recommended values and configuration changes.",
                "tags": [
                  "wireless",
                  "energy-saving",
                  "reporting"
                ]
              }
            ],
            "capabilities": {
              "streaming": true,
              "pushNotifications": false,
              "extensions": []
            },
            "defaultInputModes": [
              "text",
              "json"
            ],
            "defaultOutputModes": [
              "text",
              "json"
            ],
            "supportedInterfaces": [
              {
                "protocolBinding": "GRPC",
                "protocolVersion": "1.0.0",
                "url": "http://127.0.0.1:5000/"
              },
              {
                "protocolBinding": "HTTP+JSON",
                "protocolVersion": "1.0.0",
                "url": "http://127.0.0.1:5000/"
              }
            ]
          }
        ]
      }
      ```

- Status Codes

  | Status Code | Description                      |
  |--------|----------------------------|
  | 200 | Query successful (returns an empty agentCards list if no agent matches). |
  | 500 | Query failed, internal service error.      |
  | 503 | Service busy.                          |

## Registration layer and layer-aware discovery

Layer is registration metadata, not a signed AgentCard field. `agentCards` accepts either an ordinary AgentCard or a wrapper `{"agentCard": <complete signed card>, "layer": "OMC"}`. A declared layer must be a non-empty string after trimming, at most 64 characters. Missing layer for a new registration uses `unknown`; an update omitting layer preserves existing metadata. Do not alter the signed card when adding the wrapper.

The ordinary `GET /rest/v1/registry-center/agent-cards` accepts an optional `layer` query filter, including with organization/name filters. `POST /agent-cards/semantic-query` also accepts `layer` and `topN` (requested result limit 1–50, default 10; not enforced as a hard cap). Ordinary responses remain `agentCards`, without layer metadata.

The following routes return registration metadata. In main-port Token mode they require an `nms_oss` administrator credential; ordinary discovery/vendor roles are not sufficient. Other identity modes continue to use their configured authentication policies. Application Token authorization never bypasses required mTLS.

| Method | Path (under `/rest/v1/registry-center`) | Input | Result |
| --- | --- | --- | --- |
| POST | `/agent-cards-with-layer` | Optional layer; limit 1–1000 (default 100), offset >=0 (default 0); no task | agents, count, hasMore |
| GET | `/agent-cards-with-layer/{organization}/{name}` | URL-encoded organization and name | agentCard, layer; 404 when not visible |
| POST | `/agent-cards-with-layer/semantic-query` | Required non-empty task; optional layer, topN 1–50 (default 10) | agents, count |

Only published records are visible; published cards that lack the fields consumers need are hidden, and unhealthy records are additionally hidden when the health-hiding policy is enabled. Semantic queries require usable model configuration; layer metadata may require storage migration. Invalid JSON/parameters return 422, role denial 403, rate limiting 429, unavailable storage/migration or concurrency 503. General failures return 500; authentication may fail before request validation.

Example (an existing administrative token, trusted HTTPS deployment):

```http
POST /rest/v1/registry-center/agent-cards-with-layer HTTP/1.1
Host: registry.example.test
Authorization: Bearer <nms-oss-token>
Content-Type: application/json

{"layer":"OMC","limit":20,"offset":0}
```

```json
{"agents":[],"count":0,"hasMore":false}
```

Non-empty `agents` items have `{"agentCard": <complete card>, "layer": "OMC"}`. The detail route returns one such item rather than an array. The semantic route has no `hasMore` field. Do not substitute a truncated response card as a registration request.

## Get Public Key Information

- Typical Scenario

    When operators or device vendors need to obtain public key information, they can call this API to retrieve it.

- Description

    Provides the public key in JWK Set format from the Registry Center's signing certificate, used to verify the Registry Center's signature on AgentCards.

- Interface Constraints

  - Rate limiting: 10 requests/second.
  - Authentication: exempt from application Token authentication; HTTPS with `verify_client=true` still requires a client certificate at the TLS handshake.

- Method

    GET

- URI

    */rest/v1/registry-center/keys*

- Request Parameters

    None.

- Request Example

  ```json
  GET /rest/v1/registry-center/keys HTTP/1.1
  Host: your-domain.com
  Content-Type: application/json
  ```

- Response Parameters

  <a id="table-16-jwk-object-array"></a>**Table 16** JWK object array

    | Parameter Name | Type     | Value Range | Default | Description              |
    |------|--------|------|-----|-------------------|
    | keys | array_reference  | -    | -   | List of public keys in JWK Set format. |

  <a id="table-17-jwk-object"></a>**Table 17** JWK object

    | Parameter Name | Required | Type              | Value Range         | Default | Description                        |
    |:---------|:-----|:----------------|:----------------------|:----|:----------------------------|
    | kty      | Yes    | string          | RSA                   | -   | Key type.                        |
    | n        | Yes    | string          | base64url-encoded     | -   | RSA modulus.                        |
    | e        | Yes    | string          | base64url-encoded     | -   | RSA public exponent.                     |
    | alg      | Yes    | string          | RS256                 | -   | Signature algorithm.                        |
    | use      | Yes    | string          | sig                   | -   | Key usage.                        |
    | kid      | Yes    | string          | -                     | -   | Key identifier.                       |
    | key_ops  | No    | array of string | ["verify"]            | -   | Key operations.                     |

- Response Example

    ```json
    {
      "keys": [
        {
          "kty": "RSA",
          "n": "base64url-encoded-modules",
          "e": "AQAB",
          "alg": "RS256",
          "use": "sig",
          "kid": "test-key-1",
          "key_ops": ["verify"]
        }
      ]
    }
    ```

- Status Codes

  | Status Code | Description                     |
  |--------|---------------------------|
  | 200 | Retrieval successful.              |
  | 429 | Retrieval failed, rate limit exceeded. |
  | 500 | Retrieval failed, internal service error. |
  | 503 | Signing is disabled, signer unavailable or certificate loading failed. |

## Review an AgentCard

- Typical scenario

    An administrator approves or rejects a pending card, deprecates a card, or takes a published card back to pending review.

- Function

    Changes the review status of a card and records the review trail. All four actions follow the same rules, and the CLI commands (`agent approval`, `agent reject`, `agent deprecate`, `agent unpublish`) share them with the endpoints.

    | Action | Path suffix | Status change |
    |--------|-------------|---------------|
    | Publish | `publish` | `registered` to `published` |
    | Reject | `reject` | `registered` to `rejected` |
    | Deprecate | `deprecate` | pending, published or rejected to `deprecated` (terminal) |
    | Unpublish | `unpublish` | `published` to `registered` |

- Constraints

  - `remark` must be non-empty and is recorded as the reason; a missing remark returns 400. The current implementation does not enforce a maximum length.
  - The request returns 409 when the current status does not allow the action, for example publishing a rejected card or applying any action to a deprecated card.
  - Repeating the current status is an idempotent no-op: it returns 200 and adds no history entry.
  - Publishing checks that the card is complete; an incomplete card returns 422 until it is updated.
  - Each review attempt is written to the audit log. A state-changing action also writes the operation log and the card's status history; an idempotent no-op adds no history or operation-log entry. The operator is the verified caller identity, or the client address when none is verified.
  - A deprecated card can no longer be updated: PUT returns 409 for it, so delete it and register it again.

- Method

    POST

- URI

    */rest/v1/registry-center/agent-cards/{organization}/{name}/{action}*

    `{action}` is `publish`, `reject`, `deprecate` or `unpublish`.

- Request parameters

    The path parameters are the same as for "Report Agent Heartbeat"; the body is below.

    | Parameter | Mandatory | Type   | Value Range   | Default | Description |
    |-----------|-----------|--------|---------------|---------|-------------|
    | remark    | Yes       | string | Non-empty string; no maximum enforced by the current implementation | - | Review reason. |

- Example request

    ```http
    POST /rest/v1/registry-center/agent-cards/TestOrg/DemoAgent/publish HTTP/1.1
    Host: your-domain.com
    Content-Type: application/json

    {"remark": "Capabilities match the test results, approved"}
    ```

- Response parameters

    | Parameter      | Type   | Description |
    |----------------|--------|-------------|
    | status         | string | Always `success`. |
    | publishStatus  | string | Status of the card after the action. |

- Example response

    ```json
    {
      "status": "success",
      "publishStatus": "published"
    }
    ```

- Status codes

    | Status code | Description |
    |-------------|-------------|
    | 200 | Action applied, or treated as an idempotent no-op. |
    | 400 | The review remark is missing. |
    | 401 | Authentication failed. |
    | 404 | The agent is not registered. |
    | 409 | The current status does not allow the action. |
    | 422 | The card is incomplete and cannot be published. |
    | 429 | Rate limit exceeded. |
    | 500 | Internal server error. |
    | 503 | Server busy, or no authoritative record store. |

## Query Review Status

- Typical Scenario

    A caller with the required role needs to know where a registration is in the review process, why it was rejected, and who performed each transition.

- Description

    Returns the card's current review status and its transition history, newest first. The history contains the reason, operator and time of each transition where available.

- Method

    GET

- URI

    */rest/v1/registry-center/agent-cards/{organization}/{name}/review-status*

- Request Parameters

    Path parameters are the same as for "Report Agent Heartbeat".

    | Parameter Name | Type | Required | Default | Description |
    |----------------|------|----------|---------|-------------|
    | limit | integer | No | 20 | Maximum history entries, 1–100 (newest first). |

- Response Parameters

    | Parameter | Type | Description |
    |-----------|------|-------------|
    | agent_name | string | AgentCard name. |
    | organization | string | Provider organization. |
    | status | string | Current status: `registered`, `published`, `rejected` or `deprecated`. |
    | last_transition | object/null | Most recent transition, or `null` when no history exists. |
    | history | array | Transition entries newest first: `from_status`, `to_status`, `reason`, `operator`, `at`. |

- Status Codes

    | Status code | Description |
    |-------------|-------------|
    | 200 | Query successful. |
    | 401 | Authentication failed. |
    | 403 | The caller lacks the required role. |
    | 404 | The agent is not registered. |
    | 422 | Invalid query parameters. |
    | 429 | Rate limit exceeded. |
    | 500 | Internal server error. |
    | 503 | No authoritative record store is available. |

## Query Operation Logs

- Typical Scenario

    An administrator inspects the recorded review-operation trail.

- Description

    Returns the recorded operation-log entries, oldest first. Entries are appended for state-changing review actions and include the action, operator, agent identity, status transition and remark.

- Method

    GET

- URI

    */rest/v1/registry-center/operation-logs*

- Request Parameters

    | Parameter | Type | Required | Default | Description |
    |-----------|------|----------|---------|-------------|
    | limit | integer | No | 500 | Maximum entries returned, 1–5000. |

- Response Parameters

    | Parameter | Type | Description |
    |-----------|------|-------------|
    | operationLogs | array | Operation-log entries. Review entries contain `timestamp`, `action` (for example `publish_review`), `operator`, `agent_name`, `organization`, `from_status`, `to_status` and `remark`. |

- Status Codes

    | Status code | Description |
    |-------------|-------------|
    | 200 | Query successful. |
    | 401 | Authentication failed. |
    | 403 | The caller lacks the required role. |
    | 422 | Invalid query parameters. |
    | 429 | Rate limit exceeded. |
    | 500 | Internal server error. |

## Report Agent Heartbeat

- Typical Scenario

    After deployment, an Agent periodically calls this API to report liveness. When heartbeat detection is enabled, the Registry Center maintains Agent health status based on heartbeat times and the failure threshold.

- Description

    Records the server-side receive time of the Agent's most recent heartbeat. If the Agent was previously suspect or offline, receiving a heartbeat immediately restores it to healthy and publishes a health change event.

- Constraints

  - Health tracking takes effect only when `heartbeat.enabled=true`; when disabled, the API returns 200 with `heartbeat_enabled` set to false and records nothing.
  - With `owner.isolation.enabled=true` only the card's owner may report a heartbeat: an unverifiable caller gets 401 and a non-owner gets 403 (the claim drives health hiding, the offline TTL and public health events).
  - The Agent must be registered; unregistered Agents receive 404.
  - Rate limit: 100 requests/second/IP by default, configurable via `flowcontrol.ratelimit.heartbeat`.
  - The heartbeat time is always the server-side receive time; timestamps provided by the request are not trusted.

- Method

    POST

- URI

    */rest/v1/registry-center/agent-cards/{organization}/{name}/heartbeat*

- Request Parameters

  <a id="table-18-heartbeat-path-parameters"></a>**Table 18** Path parameters

    | Parameter    | Mandatory | Type   | Value Range | Default | Description                        |
    |--------------|-----------|--------|-------------|---------|------------------------------------|
    | organization | Yes       | string | 1~100 chars | -       | Agent organization, same as registered. |
    | name         | Yes       | string | 1~100 chars | -       | Agent name, same as registered.         |

    The request body may be empty.

- Example Request

    ```http
    POST /rest/v1/registry-center/agent-cards/TestOrg/DemoAgent/heartbeat HTTP/1.1
    Host: your-domain.com
    ```

- Response Parameters

  <a id="table-19-heartbeat-response-parameters"></a>**Table 19** Response parameters

    | Parameter         | Type    | Description                                                              |
    |-------------------|---------|--------------------------------------------------------------------------|
    | heartbeat_enabled | boolean | Whether heartbeat detection is enabled.                                   |
    | interval          | int     | Expected heartbeat period (seconds). Agents should report with this period plus ±10% random jitter. |
    | failure_threshold | int     | Offline boundary multiplier: an Agent becomes offline after `interval * failure_threshold + grace_period`; suspect starts after `interval + grace_period` (threshold=1 skips suspect). |
    | grace_period      | int     | Suspect-state buffer duration (seconds).                                   |
    | server_time       | string  | Current server time (ISO 8601) for Agent clock alignment.                  |
    | health_status     | string  | Current health status: healthy/suspect/offline/unknown.                    |

- Example Response

    ```json
    {
      "heartbeat_enabled": true,
      "interval": 30,
      "failure_threshold": 3,
      "grace_period": 10,
      "server_time": "2026-09-17T12:00:00.123456+00:00",
      "health_status": "healthy"
    }
    ```

- Status Codes

  | Status Code | Description                          |
  |--------|--------------------------------------|
  | 200 | Report successful.                   |
  | 401 | Authentication failed.               |
  | 404 | Agent not registered.                |
  | 429 | Report failed, rate limit exceeded.  |
  | 500 | Report failed, internal service error. |
  | 503 | Server busy.                         |

## Query Agent Health Status List

- Typical Scenario

    A system administrator queries the health status of all heartbeat-monitored Agents from an observability dashboard to identify offline Agents promptly.

- Description

    Returns the health status list of all heartbeat-monitored Agents with optional status filtering.

- Constraints

  - Returns data only when `heartbeat.enabled=true`; otherwise returns an empty list.
  - The status filter value must be one of healthy/suspect/offline/unknown.

- Method

    GET

- URI

    */rest/v1/registry-center/agents/health*

- Request Parameters

  <a id="table-20-health-query-parameters"></a>**Table 20** Query parameters

    | Parameter | Mandatory | Type   | Value Range                    | Default | Description           |
    |-----------|-----------|--------|--------------------------------|---------|-----------------------|
    | status    | No        | string | healthy/suspect/offline/unknown | -       | Filter by health status. |

- Example Request

    ```http
    GET /rest/v1/registry-center/agents/health?status=offline HTTP/1.1
    Host: your-domain.com
    ```

- Response Parameters

  <a id="table-21-health-status-object"></a>**Table 21** Health status object

    | Parameter          | Type   | Description                                     |
    |--------------------|--------|-------------------------------------------------|
    | name               | string | Agent name.                                     |
    | organization       | string | Agent organization.                             |
    | health_status      | string | Health status.                                  |
    | last_heartbeat_at  | string | Server-side receive time of the last heartbeat. |
    | status_changed_at  | string | Time of the last health status transition.       |

- Example Response

    ```json
    {
      "agents": [
        {
          "name": "DemoAgent",
          "organization": "TestOrg",
          "health_status": "offline",
          "last_heartbeat_at": "2026-09-17T11:07:00.056845+00:00",
          "status_changed_at": "2026-09-17T11:07:07.595837+00:00"
        }
      ]
    }
    ```

- Status Codes

  | Status Code | Description                        |
  |--------|------------------------------------|
  | 200 | Query successful.                  |
  | 400 | Invalid status filter value.       |
  | 500 | Query failed, internal service error. |

## Query Agent Health History

- Typical Scenario

    An operator reviews recent health-status transitions for monitoring or an audit.

- Description

    Returns recent health transitions, newest first, for the requested Agent name/organization filters. Only currently publicly visible cards are returned. The response is `{"history": [...]}` with `name`, `organization`, `previous_health_status`, `health_status` and `changed_at` on each entry.

- Method

    GET

- URI

    */rest/v1/registry-center/agents/health/history*

- Request Parameters

    | Parameter | Type | Required | Default | Description |
    |-----------|------|----------|---------|-------------|
    | name | string | No | - | Filter by Agent name. |
    | organization | string | No | - | Filter by organization. |
    | limit | integer | No | 50 | Maximum entries, 1–500. |

- Status Codes

    | Status code | Description |
    |-------------|-------------|
    | 200 | Query successful. |
    | 401 | Authentication failed. |
    | 403 | The caller lacks the required role. |
    | 422 | Invalid query parameters. |
    | 429 | Rate limit exceeded. |
    | 500 | Internal server error. |
    | 503 | Heartbeat detection is disabled or no authoritative record store is available. |

## Stream Agent Health Changes

- Typical Scenario

    A console wants real-time health updates without polling.

- Description

    Server-Sent Events stream. The server sends `: connected`, then `event: health_changed` frames whose data is the registry event JSON, filtered by the current public visibility rule. A `: ping` comment is sent every 15 seconds.

- Method

    GET

- URI

    */rest/v1/registry-center/agents/health/stream*

- Response

    `text/event-stream`

- Status Codes

    | Status code | Description |
    |-------------|-------------|
    | 200 | Stream established. |
    | 401 | Authentication failed. |
    | 403 | The caller lacks the required role. |
    | 429 | Rate limit exceeded. |
    | 503 | Heartbeat detection is disabled or no authoritative record store is available. |

## Create Change Subscription

- Typical Scenario

    A service operator wants real-time notifications when registry data changes (registration, update, deregistration, health changes, review events, or reconciliation summaries), and first registers a callback URL through this API.

- Description

    Creates a change broadcast subscription. When matching change events occur, the Registry Center pushes events in batches to the subscriber via HTTPS callback, signed with HMAC-SHA256 for verification. Event types are `AGENT_REGISTERED`, `AGENT_UPDATED`, `AGENT_DEREGISTERED`, `AGENT_HEALTH_CHANGED`, `AGENT_REVIEW_REJECTED`, `AGENT_REVIEW_DEPRECATED`, and `SYNC_REQUIRED`. Review events carry identity and review details without the card body; deregistration events may omit the card. `SYNC_REQUIRED` is a delivery-degradation control event and may be sent even when it is not listed in `event_types`, so subscribers must handle it.

- Constraints

  - Available only when `broadcast.enabled=true`; otherwise 503.
  - callback_url must be HTTPS; HTTP can be allowed in development via `broadcast.allow.http.callbacks=true`.
  - `broadcast.callback.allowlist` is mandatory: an empty allowlist rejects the request (422) and no delivery is attempted.
  - Rate limit: 50 requests/second/IP by default.

- Method

    POST

- URI

    */rest/v1/registry-center/subscriptions*

- Request Parameters

  <a id="table-22-subscription-body-parameters"></a>**Table 22** Body parameters

    | Parameter    | Mandatory | Type            | Value Range                                                          | Default     | Description                                              |
    |--------------|-----------|-----------------|----------------------------------------------------------------------|-------------|----------------------------------------------------------|
    | callback_url | Yes       | string          | 1~2048 chars, HTTPS URL                                              | -           | Event callback URL.                                       |
    | event_types  | No        | array of string | AGENT_REGISTERED/AGENT_UPDATED/AGENT_DEREGISTERED/AGENT_HEALTH_CHANGED/AGENT_REVIEW_REJECTED/AGENT_REVIEW_DEPRECATED/SYNC_REQUIRED | All types   | Event type whitelist to subscribe to.                     |
    | filters      | No        | reference       | -                                                                    | -           | Filter conditions. See [Table 23](#table-23-subscription-filters). |
    | secret       | No        | string          | 1~256 chars                                                          | -           | HMAC-SHA256 signing secret, recommended; events are unsigned if omitted. |

  <a id="table-23-subscription-filters"></a>**Table 23** Subscription filters

    | Parameter     | Mandatory | Type            | Description              |
    |---------------|-----------|-----------------|--------------------------|
    | organizations | No        | array of string | Filter by Agent organization. |
    | tags          | No        | array of string | Filter by Agent tags.         |

- Example Request

    ```json
    {
      "callback_url": "https://operator.example.com/registry-events",
      "event_types": ["AGENT_REGISTERED", "AGENT_UPDATED", "AGENT_DEREGISTERED", "AGENT_HEALTH_CHANGED", "AGENT_REVIEW_REJECTED", "AGENT_REVIEW_DEPRECATED", "SYNC_REQUIRED"],
      "filters": {"organizations": ["acme"]},
      "secret": "whsec-demo"
    }
    ```

- Response Parameters

  <a id="table-24-subscription-object"></a>**Table 24** Subscription object

    | Parameter       | Type   | Description                          |
    |-----------------|--------|--------------------------------------|
    | subscription_id | string | Unique subscription ID for query and deletion. |
    | callback_url    | string | Callback URL.                        |
    | event_types     | array  | Subscribed event types.              |
    | filters         | object | Filter conditions.                   |
    | created_at      | string | Creation time.                       |

- Example Response

    ```json
    {
      "subscription_id": "sub_6133a2d93b32459990bf",
      "callback_url": "https://operator.example.com/registry-events",
      "event_types": ["AGENT_REGISTERED", "AGENT_UPDATED", "AGENT_DEREGISTERED", "AGENT_HEALTH_CHANGED", "AGENT_REVIEW_REJECTED", "AGENT_REVIEW_DEPRECATED", "SYNC_REQUIRED"],
      "filters": {"organizations": ["acme"], "tags": null},
      "created_at": "2026-09-17T11:07:14.009321+00:00"
    }
    ```

- Status Codes

  | Status Code | Description                                 |
  |--------|---------------------------------------------|
  | 201 | Created successfully.                       |
  | 422 | Invalid request parameters (callback URL, event types, etc.). |
  | 429 | Creation failed, rate limit exceeded.       |
  | 500 | Creation failed, internal service error.    |
  | 503 | Change broadcast is disabled.               |

## Query Subscription List

- Typical Scenario

    An administrator views active change subscriptions and their callback configurations.

- Description

    Returns all change subscriptions. The response does not include the secret.

- Constraints

  - Available only when `broadcast.enabled=true`; otherwise 503.

- Method

    GET

- URI

    */rest/v1/registry-center/subscriptions*

- Request Parameters

    None.

- Example Response

    ```json
    {
      "subscriptions": [
        {
          "subscription_id": "sub_6133a2d93b32459990bf",
          "callback_url": "https://operator.example.com/registry-events",
          "event_types": null,
          "filters": {"organizations": null, "tags": null},
          "created_at": "2026-09-17T11:07:14.009321+00:00"
        }
      ]
    }
    ```

- Status Codes

  | Status Code | Description                        |
  |--------|------------------------------------|
  | 200 | Query successful.                  |
  | 500 | Query failed, internal service error. |
  | 503 | Change broadcast is disabled.      |

## Delete Subscription

- Typical Scenario

    A subscriber cancels the subscription when it no longer needs change notifications.

- Description

    Deletes a change subscription by ID. The Registry Center stops pushing events to the callback URL afterwards.

- Constraints

  - Available only when `broadcast.enabled=true`; otherwise 503.

- Method

    DELETE

- URI

    */rest/v1/registry-center/subscriptions/{subscription_id}*

- Request Parameters

  <a id="table-25-delete-subscription-path-parameters"></a>**Table 25** Path parameters

    | Parameter       | Mandatory | Type   | Description            |
    |-----------------|-----------|--------|------------------------|
    | subscription_id | Yes       | string | Unique subscription ID. |

- Example Response

    ```json
    {
      "subscription_id": "sub_6133a2d93b32459990bf",
      "deleted": true
    }
    ```

- Status Codes

  | Status Code | Description                        |
  |--------|------------------------------------|
  | 200 | Deletion successful.               |
  | 404 | Subscription not found.            |
  | 500 | Deletion failed, internal service error. |
  | 503 | Change broadcast is disabled.      |

## Change Reconciliation Query

- Typical Scenario

    A subscriber uses this API to incrementally pull change events by version when it receives a `SYNC_REQUIRED` summary event, suspects missed events, or performs periodic verification.

- Description

    Returns events whose `registry_version` is greater than the given since value (ascending), which together with the full AgentCard query supports initial synchronization and missed-event recovery.

- Constraints

  - Events are retained for `broadcast.outbox.retention.days` (7 days by default). Cleanup runs every 3600 flusher iterations, so expired rows may remain until the next cleanup; do not rely on an exact TTL boundary, and expired events are not guaranteed to be retrievable.
  - Maximum 1000 events per page.

- Method

    GET

- URI

    */rest/v1/registry-center/changes*

- Request Parameters

  <a id="table-26-reconciliation-query-parameters"></a>**Table 26** Query parameters

    | Parameter | Mandatory | Type | Value Range | Default | Description                           |
    |-----------|-----------|------|-------------|---------|---------------------------------------|
    | since     | No        | int  | >=0         | 0       | Last known registry_version.          |
    | limit     | No        | int  | 1~1000      | 100     | Maximum events per page.              |

- Response Parameters

  <a id="table-27-change-event-object"></a>**Table 27** Change event object

    | Parameter        | Type   | Description                                                            |
    |------------------|--------|------------------------------------------------------------------------|
    | event_id         | string | Unique event ID (UUID) for subscriber-side idempotent deduplication.    |
    | event_type       | string | Event type; see the event_types description in [Table 22](#table-22-subscription-body-parameters). |
    | timestamp        | string | Event creation time (server clock).                                     |
    | registry_version | int    | Globally monotonic version number of the Registry Center.               |
    | data             | object | Event payload: registration/update events carry `name`/`organization` plus available `agent_card`, `tags`, `layer` and `discovery_public`; deregistration may omit `agent_card`; health events contain `health_status`/`previous_health_status`; review events contain `reason`, `operator`, `from_status` and `to_status`; `SYNC_REQUIRED` contains `since_version` and may include `requires_snapshot`/`reason`. |
    | has_more         | boolean | Whether more pages exist.                                               |
    | next_since       | int    | Starting point for the next page (registry_version of the last event on this page). |

- Example Response

    ```json
    {
      "changes": [
        {
          "event_id": "0198f6a2-7c1d-7cc2-9a3b-4f2e1d0c9b8a",
          "event_type": "AGENT_REGISTERED",
          "timestamp": "2026-09-17T12:00:00.123456+00:00",
          "registry_version": 1,
          "data": {"name": "DemoAgent", "organization": "TestOrg"}
        }
      ],
      "has_more": false,
      "next_since": 1
    }
    ```

- Status Codes

  | Status Code | Description                        |
  |--------|------------------------------------|
  | 200 | Query successful.                  |
  | 429 | Query failed, rate limit exceeded. |
  | 500 | Query failed, internal service error. |

## Management list registration metadata

`GET /rest/v1/registry-center/agent-cards/manage` returns all review states (or the requested `status`), with `publishStatus` and `registration.layer` on each card. `statusCounts` remains the unfiltered review-state totals. `registration.layer` is the stored vendor-defined string; legacy registrations without a declared layer return `unknown`. The management response is an envelope for the UI, not a signed AgentCard registration payload. Public AgentCard discovery responses remain unchanged.

The native frontend groups only explicit service/service-layer and network/network-layer labels (case/separator variants included) into its two standard tabs. Other declared values retain their original label under Other / Unspecified; missing metadata is shown as Unspecified. Organization/vendor names are never used to infer a layer. Upgrade the backend and frontend together to display existing stored layers; a new frontend against an older management API displays missing metadata as Unspecified.
