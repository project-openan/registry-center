# Copyright 2026 ZTE Corporation.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0
#
#    Licensed under the Apache License, Version 2.0 (the "License"); you may
#    not use this file except in compliance with the License. You may obtain
#    a copy of the License at
#
#         http://www.apache.org/licenses/LICENSE-2.0
#
#    Unless required by applicable law or agreed to in writing, software
#    distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
#    WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
#    License for the specific language governing permissions and limitations
#    under the License.

"""
Tests for Knowledge Graph API endpoints.
"""

import pytest
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch
import json

from agent_registry.server import app
from agent_registry.knowledge_graph_api import router as kg_router_module
from common.custom.custom_handle import HandlerRegistry
from common.custom.interface_type import InterfaceType
from common.util.authenticate_util import Principal
from unittest.mock import AsyncMock

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def graph_operator(monkeypatch):
    """Functional tests opt into the pre-embedded graph API as an operator."""
    import agent_registry.server as server_module
    from agent_registry.agent_registry.agent_card_signer import AgentCardSigner
    # This graph unit test is unrelated to signing and must not require local PKI.
    monkeypatch.setattr(server_module, 'get_registry_signer',
                        lambda: AgentCardSigner(sign_enabled=False))
    monkeypatch.setattr(kg_router_module, 'get_conf', lambda: {
        'knowledge_graph.enabled': 'true', 'knowledge_graph.allowed.owners': 'graph-admin'})
    monkeypatch.setitem(HandlerRegistry._instances, InterfaceType.AUTHENTICATE.value,
                        MagicMock(handle=AsyncMock(return_value=Principal('127.0.0.1', identity='graph-admin'))))


@pytest.fixture
def client():
    """Create test client."""
    with TestClient(app) as client:
        yield client


@pytest.fixture
def mock_neo4j_driver():
    """Mock Neo4j driver for testing."""
    with patch('agent_registry.knowledge_graph_api.router.get_neo4j_driver') as mock_get_driver:
        mock_driver = MagicMock()
        mock_session = MagicMock()
        mock_driver.session.return_value.__enter__ = MagicMock(return_value=mock_session)
        mock_driver.session.return_value.__exit__ = MagicMock(return_value=False)
        # Explicit transactions run on the same mocked session.
        mock_session.begin_transaction.return_value.__enter__ = MagicMock(return_value=mock_session)
        mock_session.begin_transaction.return_value.__exit__ = MagicMock(return_value=False)
        mock_get_driver.return_value = mock_driver
        yield mock_driver


# Optional: Real Neo4j integration tests (requires running Neo4j instance)
@pytest.fixture
def real_neo4j_driver():
    """Create a real Neo4j driver for integration tests."""
    from neo4j import GraphDatabase
    
    # Check if Neo4j is available
    try:
        driver = GraphDatabase.driver("bolt://localhost:7687", auth=("neo4j", "password"))
        # Verify connection
        with driver.session() as session:
            session.run("RETURN 1")
        yield driver
        driver.close()
    except Exception as e:
        pytest.skip(f"Neo4j not available: {e}")


@pytest.fixture
def real_client_with_neo4j(real_neo4j_driver):
    """Create test client with real Neo4j connection."""
    # Patch the get_neo4j_driver to return real driver
    with patch('agent_registry.knowledge_graph_api.router.get_neo4j_driver', return_value=real_neo4j_driver):
        with TestClient(app) as client:
            yield client


@pytest.mark.integration
class TestIntegrationWithRealNeo4j:
    """Integration tests that verify actual data writes to Neo4j.
    
    These tests require a running Neo4j instance on localhost:7687.
    Run with: pytest tests/test_knowledge_graph_api.py::TestIntegrationWithRealNeo4j -v
    """
    
    def test_create_node_actually_writes_to_neo4j(self, real_client_with_neo4j, real_neo4j_driver):
        """Test that creating a node actually persists to Neo4j database."""
        # Create a unique test node
        test_data = {
            "labels": ["IntegrationTest"],
            "properties": {"name": f"测试节点_{id(self)}", "value": 123}
        }
        
        response = real_client_with_neo4j.post(
            "/rest/v1/registry-center/knowledge-graph/nodes",
            json=test_data
        )
        assert response.status_code == 201
        node_id = response.json()["data"]["id"]
        
        # Verify by directly querying Neo4j
        with real_neo4j_driver.session() as session:
            result = session.run(
                "MATCH (n:IntegrationTest) WHERE elementId(n) = $id RETURN n.name as name, n.value as value",
                id=node_id
            )
            record = result.single()
            assert record is not None, "Node was not persisted to Neo4j"
            assert record["name"] == test_data["properties"]["name"]
            assert record["value"] == test_data["properties"]["value"]
        
        # Cleanup
        with real_neo4j_driver.session() as session:
            session.run("MATCH (n:IntegrationTest) DETACH DELETE n")
    
    def test_update_node_actually_updates_in_neo4j(self, real_client_with_neo4j, real_neo4j_driver):
        """Test that updating a node actually modifies it in Neo4j."""
        # First create a node
        test_data = {
            "labels": ["IntegrationTest"],
            "properties": {"name": "OriginalName", "version": 1}
        }
        
        create_response = real_client_with_neo4j.post(
            "/rest/v1/registry-center/knowledge-graph/nodes",
            json=test_data
        )
        assert create_response.status_code == 201
        node_id = create_response.json()["data"]["id"]
        
        # Update the node
        update_data = {
            "labels": ["IntegrationTest"],
            "properties": {"name": "UpdatedName", "version": 2, "city": "Beijing"}
        }
        
        update_response = real_client_with_neo4j.put(
            f"/rest/v1/registry-center/knowledge-graph/nodes/{node_id}",
            json=update_data
        )
        assert update_response.status_code == 200
        
        # Verify update in Neo4j
        with real_neo4j_driver.session() as session:
            result = session.run(
                "MATCH (n:IntegrationTest) WHERE elementId(n) = $id RETURN n.name as name, n.version as version, n.city as city",
                id=node_id
            )
            record = result.single()
            assert record is not None
            assert record["name"] == "UpdatedName"
            assert record["version"] == 2
            assert record["city"] == "Beijing"
        
        # Cleanup
        with real_neo4j_driver.session() as session:
            session.run("MATCH (n:IntegrationTest) DETACH DELETE n")
    
    def test_delete_node_actually_removes_from_neo4j(self, real_client_with_neo4j, real_neo4j_driver):
        """Test that deleting a node actually removes it from Neo4j."""
        # Create a node
        test_data = {
            "labels": ["IntegrationTest"],
            "properties": {"name": "ToDelete"}
        }
        
        create_response = real_client_with_neo4j.post(
            "/rest/v1/registry-center/knowledge-graph/nodes",
            json=test_data
        )
        assert create_response.status_code == 201
        node_id = create_response.json()["data"]["id"]
        
        # Delete the node
        delete_response = real_client_with_neo4j.delete(
            f"/rest/v1/registry-center/knowledge-graph/nodes/{node_id}"
        )
        assert delete_response.status_code == 204
        
        # Verify deletion in Neo4j
        with real_neo4j_driver.session() as session:
            result = session.run(
                "MATCH (n:IntegrationTest) WHERE elementId(n) = $id RETURN count(n) as count",
                id=node_id
            )
            record = result.single()
            assert record["count"] == 0, "Node was not deleted from Neo4j"
    
    def test_relationship_persists_to_neo4j(self, real_client_with_neo4j, real_neo4j_driver):
        """Test that creating a relationship actually persists to Neo4j."""
        # Create two nodes
        node1_data = {"labels": ["IntegrationTest"], "properties": {"name": "Node1"}}
        node2_data = {"labels": ["IntegrationTest"], "properties": {"name": "Node2"}}
        
        resp1 = real_client_with_neo4j.post("/rest/v1/registry-center/knowledge-graph/nodes", json=node1_data)
        resp2 = real_client_with_neo4j.post("/rest/v1/registry-center/knowledge-graph/nodes", json=node2_data)
        
        node1_id = resp1.json()["data"]["id"]
        node2_id = resp2.json()["data"]["id"]
        
        # Create relationship
        rel_data = {
            "type": "TEST_RELATIONSHIP",
            "startNodeId": node1_id,
            "endNodeId": node2_id,
            "properties": {"since": 2024}
        }
        
        rel_response = real_client_with_neo4j.post(
            "/rest/v1/registry-center/knowledge-graph/relationships",
            json=rel_data
        )
        assert rel_response.status_code == 201
        
        # Verify relationship in Neo4j
        with real_neo4j_driver.session() as session:
            result = session.run(
                """MATCH (start:IntegrationTest)-[r:TEST_RELATIONSHIP]->(end:IntegrationTest)
                   WHERE elementId(start) = $startId AND elementId(end) = $endId
                   RETURN r.since as since""",
                startId=node1_id, endId=node2_id
            )
            record = result.single()
            assert record is not None, "Relationship was not persisted to Neo4j"
            assert record["since"] == 2024
        
        # Cleanup
        with real_neo4j_driver.session() as session:
            session.run("MATCH (n:IntegrationTest) DETACH DELETE n")

class TestNodeEndpoints:
    """Test node CRUD endpoints."""
    
    def test_list_nodes(self, client, mock_neo4j_driver):
        """Test listing all nodes."""
        mock_session = mock_neo4j_driver.session.return_value.__enter__.return_value
        mock_result = MagicMock()
        
        # Mock node records
        mock_record = MagicMock()
        mock_record.__getitem__ = lambda self, key: {
            'id': 'node-1',
            'labels': ['Person'],
            'properties': {'name': '张三'}
        }.get(key)
        mock_result.__iter__ = MagicMock(return_value=iter([mock_record]))
        
        # Mock count result
        mock_count_result = MagicMock()
        mock_count_result.single.return_value = {'count': 1}
        
        mock_session.run.side_effect = [mock_result, mock_count_result]
        
        response = client.get("/rest/v1/registry-center/knowledge-graph/nodes")
        
        assert response.status_code == 200
        data = response.json()
        assert data['success'] is True
        assert 'data' in data
        assert 'pagination' in data
    
    def test_create_node(self, client, mock_neo4j_driver):
        """Test creating a node."""
        mock_session = mock_neo4j_driver.session.return_value.__enter__.return_value
        mock_result = MagicMock()
        mock_result.single.return_value = {
            'id': 'node-1',
            'labels': ['Person'],
            'properties': {'name': '张三', 'age': 30}
        }
        mock_session.run.return_value = mock_result
        
        node_data = {
            "labels": ["Person"],
            "properties": {
                "name": "张三",
                "age": 30
            }
        }
        
        response = client.post("/rest/v1/registry-center/knowledge-graph/nodes", json=node_data)
        
        assert response.status_code == 201
        data = response.json()
        assert data['success'] is True
        assert data['data']['id'] == 'node-1'
        assert 'Person' in data['data']['labels']
    
    def test_create_node_without_labels(self, client, mock_neo4j_driver):
        """Test creating node without labels (should fail)."""
        node_data = {
            "properties": {
                "name": "张三"
            }
        }
        
        response = client.post("/rest/v1/registry-center/knowledge-graph/nodes", json=node_data)
        
        assert response.status_code == 400
    
    def test_get_node_by_id(self, client, mock_neo4j_driver):
        """Test getting a node by ID."""
        mock_session = mock_neo4j_driver.session.return_value.__enter__.return_value
        mock_result = MagicMock()
        mock_result.single.return_value = {
            'id': 'node-1',
            'labels': ['Person'],
            'properties': {'name': '张三'}
        }
        mock_session.run.return_value = mock_result
        
        response = client.get("/rest/v1/registry-center/knowledge-graph/nodes/node-1")
        
        assert response.status_code == 200
        data = response.json()
        assert data['success'] is True
        assert data['data']['id'] == 'node-1'
    
    def test_get_node_not_found(self, client, mock_neo4j_driver):
        """Test getting non-existent node."""
        mock_session = mock_neo4j_driver.session.return_value.__enter__.return_value
        mock_result = MagicMock()
        mock_result.single.return_value = None
        mock_session.run.return_value = mock_result
        
        response = client.get("/rest/v1/registry-center/knowledge-graph/nodes/nonexistent")
        
        assert response.status_code == 404
    
    def test_update_node(self, client, mock_neo4j_driver):
        """Test updating a node."""
        mock_session = mock_neo4j_driver.session.return_value.__enter__.return_value
        
        # Mock check result
        mock_check_result = MagicMock()
        mock_check_result.single.return_value = MagicMock()
        
        # Mock update result
        mock_update_result = MagicMock()
        mock_update_result.single.return_value = {
            'id': 'node-1',
            'labels': ['Person'],
            'properties': {'name': '李四', 'age': 31}
        }
        
        mock_session.run.side_effect = [mock_check_result, mock_update_result]
        
        update_data = {
            "properties": {
                "name": "李四",
                "age": 31
            }
        }
        
        response = client.put("/rest/v1/registry-center/knowledge-graph/nodes/node-1", json=update_data)
        
        assert response.status_code == 200
        data = response.json()
        assert data['success'] is True
    
    def test_delete_node(self, client, mock_neo4j_driver):
        """Test deleting a node."""
        mock_session = mock_neo4j_driver.session.return_value.__enter__.return_value
        mock_result = MagicMock()
        mock_result.single.return_value = {'deleted': 1}
        mock_session.run.return_value = mock_result
        
        response = client.delete("/rest/v1/registry-center/knowledge-graph/nodes/node-1")
        
        assert response.status_code == 204
    
    def test_delete_node_with_relationships(self, client, mock_neo4j_driver):
        """Test deleting node with relationships (should fail without force)."""
        mock_session = mock_neo4j_driver.session.return_value.__enter__.return_value
        
        # First call: delete attempt returns 0 deleted
        mock_delete_result = MagicMock()
        mock_delete_result.single.return_value = {'deleted': 0}
        
        # Second call: check for relationships returns relCount > 0
        mock_check_result = MagicMock()
        mock_check_result.single.return_value = {'relCount': 5}
        
        mock_session.run.side_effect = [mock_delete_result, mock_check_result]
        
        response = client.delete("/rest/v1/registry-center/knowledge-graph/nodes/node-1")
        
        assert response.status_code == 409


class TestRelationshipEndpoints:
    """Test relationship CRUD endpoints."""
    
    def test_list_relationships(self, client, mock_neo4j_driver):
        """Test listing all relationships."""
        mock_session = mock_neo4j_driver.session.return_value.__enter__.return_value
        mock_result = MagicMock()
        
        mock_record = MagicMock()
        mock_record.__getitem__ = lambda self, key: {
            'id': 'rel-1',
            'type': 'KNOWS',
            'startNodeId': 'node-1',
            'endNodeId': 'node-2',
            'properties': {'since': 2020}
        }.get(key)
        mock_result.__iter__ = MagicMock(return_value=iter([mock_record]))
        
        mock_count_result = MagicMock()
        mock_count_result.single.return_value = {'count': 1}
        
        mock_session.run.side_effect = [mock_result, mock_count_result]
        
        response = client.get("/rest/v1/registry-center/knowledge-graph/relationships")
        
        assert response.status_code == 200
        data = response.json()
        assert data['success'] is True
        assert len(data['data']) >= 0
    
    def test_create_relationship(self, client, mock_neo4j_driver):
        """Test creating a relationship."""
        mock_session = mock_neo4j_driver.session.return_value.__enter__.return_value
        
        # Mock node existence checks
        mock_node_result = MagicMock()
        mock_node_result.single.return_value = MagicMock()
        
        # Mock relationship creation
        mock_rel_result = MagicMock()
        mock_rel_result.single.return_value = {
            'id': 'rel-1',
            'type': 'KNOWS',
            'startNodeId': 'node-1',
            'endNodeId': 'node-2',
            'properties': {'since': 2020}
        }
        
        mock_session.run.side_effect = [mock_node_result, mock_node_result, mock_rel_result]
        
        rel_data = {
            "type": "KNOWS",
            "startNodeId": "node-1",
            "endNodeId": "node-2",
            "properties": {
                "since": 2020
            }
        }
        
        response = client.post("/rest/v1/registry-center/knowledge-graph/relationships", json=rel_data)
        
        assert response.status_code == 201
        data = response.json()
        assert data['success'] is True
        assert data['data']['type'] == 'KNOWS'
    
    def test_create_relationship_missing_fields(self, client, mock_neo4j_driver):
        """Test creating relationship with missing fields."""
        rel_data = {
            "type": "KNOWS",
            "startNodeId": "node-1"
            # Missing endNodeId
        }
        
        response = client.post("/rest/v1/registry-center/knowledge-graph/relationships", json=rel_data)
        
        assert response.status_code == 400
    
    def test_get_relationship_by_id(self, client, mock_neo4j_driver):
        """Test getting relationship by ID."""
        mock_session = mock_neo4j_driver.session.return_value.__enter__.return_value
        mock_result = MagicMock()
        mock_result.single.return_value = {
            'id': 'rel-1',
            'type': 'KNOWS',
            'startNodeId': 'node-1',
            'endNodeId': 'node-2',
            'properties': {}
        }
        mock_session.run.return_value = mock_result
        
        response = client.get("/rest/v1/registry-center/knowledge-graph/relationships/rel-1")
        
        assert response.status_code == 200
        data = response.json()
        assert data['success'] is True
    
    def test_delete_relationship(self, client, mock_neo4j_driver):
        """Test deleting a relationship."""
        mock_session = mock_neo4j_driver.session.return_value.__enter__.return_value
        mock_result = MagicMock()
        mock_result.single.return_value = {'deleted': 1}
        mock_session.run.return_value = mock_result
        
        response = client.delete("/rest/v1/registry-center/knowledge-graph/relationships/rel-1")
        
        assert response.status_code == 204


class TestGraphEndpoint:
    """Test graph endpoint."""
    
    def test_get_graph(self, client, mock_neo4j_driver):
        """Test getting entire graph."""
        mock_session = mock_neo4j_driver.session.return_value.__enter__.return_value
        
        # Mock node result
        mock_node_result = MagicMock()
        mock_node_record = MagicMock()
        mock_node_record.__getitem__ = lambda self, key: {
            'id': 'node-1',
            'labels': ['Person'],
            'properties': {'name': '张三'}
        }.get(key)
        mock_node_result.__iter__ = MagicMock(return_value=iter([mock_node_record]))
        
        # Mock relationship result
        mock_rel_result = MagicMock()
        mock_rel_record = MagicMock()
        mock_rel_record.__getitem__ = lambda self, key: {
            'id': 'rel-1',
            'type': 'KNOWS',
            'startNodeId': 'node-1',
            'endNodeId': 'node-2',
            'properties': {}
        }.get(key)
        mock_rel_result.__iter__ = MagicMock(return_value=iter([mock_rel_record]))
        
        mock_session.run.side_effect = [mock_node_result, mock_rel_result]
        
        response = client.get("/rest/v1/registry-center/knowledge-graph/graph")
        
        assert response.status_code == 200
        data = response.json()
        assert data['success'] is True
        assert 'data' in data
        assert 'nodes' in data['data']
        assert 'relationships' in data['data']



class TestBulkEndpoints:
    """Test bulk operation endpoints."""
    
    def test_bulk_create_nodes(self, client, mock_neo4j_driver):
        """Test bulk creating nodes."""
        mock_session = mock_neo4j_driver.session.return_value.__enter__.return_value
        mock_result = MagicMock()
        
        # Mock multiple node creations
        mock_record = MagicMock()
        mock_record.__getitem__ = lambda self, key: {
            'id': 'node-1',
            'labels': ['Person'],
            'properties': {'name': '张三'}
        }.get(key)
        mock_result.__iter__ = MagicMock(return_value=iter([mock_record]))
        mock_session.run.return_value = mock_result
        
        nodes_data = {
            "nodes": [
                {
                    "labels": ["Person"],
                    "properties": {"name": "张三", "age": 25}
                },
                {
                    "labels": ["Person"],
                    "properties": {"name": "李四", "age": 30}
                }
            ]
        }
        
        response = client.post("/rest/v1/registry-center/knowledge-graph/bulk/nodes", json=nodes_data)
        
        assert response.status_code == 201
        data = response.json()
        assert data['success'] is True
        assert data['count'] >= 0
    
    def test_bulk_create_relationships(self, client, mock_neo4j_driver):
        """Test bulk creating relationships."""
        mock_session = mock_neo4j_driver.session.return_value.__enter__.return_value
        
        # Mock node existence checks
        mock_node_result = MagicMock()
        mock_node_result.single.return_value = MagicMock()
        
        # Mock relationship creation
        mock_rel_result = MagicMock()
        mock_rel_result.single.return_value = {
            'id': 'rel-1',
            'type': 'KNOWS',
            'startNodeId': 'node-1',
            'endNodeId': 'node-2',
            'properties': {}
        }
        
        mock_session.run.side_effect = [mock_node_result, mock_node_result, mock_rel_result]
        
        rels_data = {
            "relationships": [
                {
                    "type": "KNOWS",
                    "startNodeId": "node-1",
                    "endNodeId": "node-2",
                    "properties": {"since": 2020}
                }
            ]
        }
        
        response = client.post("/rest/v1/registry-center/knowledge-graph/bulk/relationships", json=rels_data)
        
        assert response.status_code == 201
        data = response.json()
        assert data['success'] is True


class TestImportExportEndpoints:
    """Test import/export endpoints."""

    def test_import_relationship_missing_fields_reports_one_error(self, client, mock_neo4j_driver):
        """A missing field is reported once, not as a follow-up KeyError."""
        mock_session = mock_neo4j_driver.session.return_value.__enter__.return_value
        mock_node_result = MagicMock()
        mock_node_result.single.return_value = {'id': 'node-1'}
        mock_session.run.side_effect = [mock_node_result]

        response = client.post("/rest/v1/registry-center/knowledge-graph/import", json={
            "nodes": [{"labels": ["Person"], "properties": {"name": "张三"}}],
            "relationships": [{"type": "KNOWS", "endNodeId": "node-2"}],
        })

        data = response.json()
        assert data['data']['relationshipsCreated'] == 0
        rel_errors = [e for e in data['data']['errors'] if e['index'] == 0 and 'startNodeId' in e['message']]
        assert len(rel_errors) == 1
        # The node import still succeeded, so this is a partial import.
        assert response.status_code == 201

    def test_import_without_a_single_created_item_is_unprocessable(self, client, mock_neo4j_driver):
        """201 would claim the graph changed; a fully failed import must not."""
        response = client.post("/rest/v1/registry-center/knowledge-graph/import", json={
            "nodes": [{"properties": {"name": "no labels"}}],
            "relationships": [],
        })

        assert response.status_code == 422
        data = response.json()
        assert data['success'] is False
        assert data['data']['nodesCreated'] == 0
        assert data['data']['errors'][0]['message'] == "Missing labels"

    def test_import_graph(self, client, mock_neo4j_driver):
        """Test importing graph data."""
        mock_session = mock_neo4j_driver.session.return_value.__enter__.return_value
        
        # Mock node creation result
        mock_node_result = MagicMock()
        mock_node_result.single.return_value = {'id': 'node-1'}
        
        # Mock relationship creation result
        mock_rel_result = MagicMock()
        mock_rel_result.single.return_value = {'id': 'rel-1'}
        
        mock_session.run.side_effect = [mock_node_result, mock_rel_result]
        
        import_data = {
            "nodes": [
                {
                    "labels": ["Person"],
                    "properties": {"name": "张三", "id": 1}
                }
            ],
            "relationships": [
                {
                    "type": "KNOWS",
                    "startNodeId": "node-1",
                    "endNodeId": "node-2",
                    "properties": {"since": 2020}
                }
            ]
        }
        
        response = client.post("/rest/v1/registry-center/knowledge-graph/import", json=import_data)
        
        assert response.status_code == 201
        data = response.json()
        assert data['success'] is True
        assert 'data' in data
    
    def test_export_graph(self, client, mock_neo4j_driver):
        """Test exporting graph data."""
        mock_session = mock_neo4j_driver.session.return_value.__enter__.return_value
        
        # Mock node result
        mock_node_result = MagicMock()
        mock_node_record = MagicMock()
        mock_node_record.__getitem__ = lambda self, key: {
            'id': 'node-1',
            'labels': ['Person'],
            'properties': {'name': '张三'}
        }.get(key)
        mock_node_result.__iter__ = MagicMock(return_value=iter([mock_node_record]))
        
        # Mock relationship result
        mock_rel_result = MagicMock()
        mock_rel_record = MagicMock()
        mock_rel_record.__getitem__ = lambda self, key: {
            'id': 'rel-1',
            'type': 'KNOWS',
            'startNodeId': 'node-1',
            'endNodeId': 'node-2',
            'properties': {}
        }.get(key)
        mock_rel_result.__iter__ = MagicMock(return_value=iter([mock_rel_record]))
        
        mock_session.run.side_effect = [mock_node_result, mock_rel_result]
        
        response = client.get("/rest/v1/registry-center/knowledge-graph/export")
        
        assert response.status_code == 200
        data = response.json()
        assert data['success'] is True
        assert 'data' in data
        assert 'metadata' in data


if __name__ == "__main__":
    pytest.main([__file__, "-v"])


# ---------------------------------------------------------------------------
# Edge branches: filters, bulk/import validation, driver lifecycle, sync.
# All Neo4j access stays behind the injected driver boundary.
# ---------------------------------------------------------------------------

NODE_RECORD = {'id': 'node-1', 'labels': ['Person'], 'properties': {'name': 'n1'}}
REL_RECORD = {'id': 'rel-1', 'type': 'KNOWS', 'startNodeId': 'node-1',
              'endNodeId': 'node-2', 'properties': {'since': 2024}}


def _session_with(mock_neo4j_driver, run_results):
    """Configure the mocked session to hand back one result per query."""
    session = mock_neo4j_driver.session.return_value.__enter__.return_value
    session.run.side_effect = list(run_results)
    return session


def _count(total):
    counter = MagicMock()
    counter.single.return_value = {'count': total}
    return counter


def _records(*records):
    result = MagicMock()
    result.__iter__ = MagicMock(return_value=iter(records))
    return result


def _single(record):
    result = MagicMock()
    result.single.return_value = record
    return result


def _error_detail(response):
    """HTTPExceptions are reshaped by the server's exception handler."""
    return response.json()["errors"]["error"][0]["errorMessage"]


class TestKnowledgeGraphEdgeBranches:

    def test_list_nodes_with_label_filter_uses_label_queries(self, client, mock_neo4j_driver):
        session = _session_with(mock_neo4j_driver, [_records(NODE_RECORD), _count(1)])

        response = client.get("/rest/v1/registry-center/knowledge-graph/nodes?label=Person")

        assert response.status_code == 200
        assert response.json()["data"][0]["id"] == "node-1"
        assert "MATCH (n:Person)" in session.run.call_args_list[0].args[0]
        assert "MATCH (n:Person)" in session.run.call_args_list[1].args[0]

    def test_invalid_label_is_rejected_before_touching_neo4j(self, client, mock_neo4j_driver):
        response = client.post("/rest/v1/registry-center/knowledge-graph/nodes",
                               json={"labels": ["bad label"], "properties": {"name": "n"}})
        assert response.status_code == 422
        assert "Invalid label" in _error_detail(response)

    def test_create_node_requires_properties(self, client, mock_neo4j_driver):
        response = client.post("/rest/v1/registry-center/knowledge-graph/nodes",
                               json={"labels": ["Person"]})
        assert response.status_code == 400
        assert "Properties are required" in _error_detail(response)

    def test_create_node_returns_500_when_neo4j_returns_no_record(self, client, mock_neo4j_driver):
        _session_with(mock_neo4j_driver, [_single(None)])
        response = client.post("/rest/v1/registry-center/knowledge-graph/nodes",
                               json={"labels": ["Person"], "properties": {"name": "n"}})
        assert response.status_code == 500

    def test_list_relationships_with_type_filter(self, client, mock_neo4j_driver):
        session = _session_with(mock_neo4j_driver, [_records(REL_RECORD), _count(1)])

        response = client.get(
            "/rest/v1/registry-center/knowledge-graph/relationships?type=KNOWS")

        assert response.status_code == 200
        assert response.json()["data"][0]["type"] == "KNOWS"
        assert "-[r:KNOWS]->" in session.run.call_args_list[0].args[0]

    def test_create_relationship_requires_non_empty_type(self, client, mock_neo4j_driver):
        response = client.post("/rest/v1/registry-center/knowledge-graph/relationships",
                               json={"type": "", "startNodeId": "n1", "endNodeId": "n2"})
        assert response.status_code == 400
        assert "cannot be empty" in _error_detail(response)

    def test_create_relationship_reports_missing_start_node(self, client, mock_neo4j_driver):
        _session_with(mock_neo4j_driver, [_single(None)])
        response = client.post("/rest/v1/registry-center/knowledge-graph/relationships",
                               json={"type": "KNOWS", "startNodeId": "gone", "endNodeId": "n2"})
        assert response.status_code == 400
        assert "Start node not found" in _error_detail(response)

    def test_create_relationship_reports_missing_end_node(self, client, mock_neo4j_driver):
        _session_with(mock_neo4j_driver, [_single({'n': 1}), _single(None)])
        response = client.post("/rest/v1/registry-center/knowledge-graph/relationships",
                               json={"type": "KNOWS", "startNodeId": "n1", "endNodeId": "gone"})
        assert response.status_code == 400
        assert "End node not found" in _error_detail(response)

    def test_create_relationship_returns_500_when_neo4j_returns_no_record(self, client, mock_neo4j_driver):
        _session_with(mock_neo4j_driver, [_single({'n': 1}), _single({'n': 2}), _single(None)])
        response = client.post("/rest/v1/registry-center/knowledge-graph/relationships",
                               json={"type": "KNOWS", "startNodeId": "n1", "endNodeId": "n2"})
        assert response.status_code == 500

    @pytest.mark.parametrize("payload,detail", [
        ({}, "Nodes array is required"),
        ({"nodes": []}, "Nodes array is required"),
        ({"nodes": [{"labels": ["A"], "properties": {}}] * 1001}, "Maximum 1000"),
        ({"nodes": [{"labels": [], "properties": {}}]}, "at least one label"),
    ])
    def test_bulk_nodes_validation(self, client, mock_neo4j_driver, payload, detail):
        response = client.post("/rest/v1/registry-center/knowledge-graph/bulk/nodes",
                               json=payload)
        assert response.status_code == 400
        assert detail in _error_detail(response)

    @pytest.mark.parametrize("payload,detail", [
        ({}, "Relationships array is required"),
        ({"relationships": []}, "Relationships array is required"),
        ({"relationships": [{"type": "K", "startNodeId": "a", "endNodeId": "b"}] * 1001},
         "Maximum 1000"),
        ({"relationships": [{"type": "K", "startNodeId": "a"}]}, "Missing required field"),
    ])
    def test_bulk_relationships_validation(self, client, mock_neo4j_driver, payload, detail):
        response = client.post("/rest/v1/registry-center/knowledge-graph/bulk/relationships",
                               json=payload)
        assert response.status_code == 400
        assert detail in _error_detail(response)

    def test_bulk_relationships_reports_missing_node(self, client, mock_neo4j_driver):
        _session_with(mock_neo4j_driver, [_single(None)])
        response = client.post("/rest/v1/registry-center/knowledge-graph/bulk/relationships",
                               json={"relationships": [{"type": "KNOWS", "startNodeId": "gone",
                                                        "endNodeId": "gone"}]})
        assert response.status_code == 400
        assert "Node not found: gone" in _error_detail(response)

    @pytest.mark.parametrize("payload,detail", [
        ({"relationships": []}, "Nodes array is required"),
        ({"nodes": []}, "Relationships array is required"),
    ])
    def test_import_requires_nodes_and_relationships(self, client, mock_neo4j_driver,
                                                     payload, detail):
        response = client.post("/rest/v1/registry-center/knowledge-graph/import", json=payload)
        assert response.status_code == 400
        assert detail in _error_detail(response)

    def test_import_records_per_item_errors_instead_of_failing(self, client, mock_neo4j_driver):
        # both items carry invalid identifiers: every error is reported once
        payload = {
            "nodes": [{"labels": ["bad label"], "properties": {}}],
            "relationships": [{"type": "bad type", "startNodeId": "n1", "endNodeId": "n2"}],
        }
        response = client.post("/rest/v1/registry-center/knowledge-graph/import", json=payload)
        assert response.status_code == 422
        body = response.json()
        assert body["success"] is False
        assert len(body["data"]["errors"]) == 2
        assert body["data"]["nodesCreated"] == 0
        assert body["data"]["relationshipsCreated"] == 0

    def test_export_with_label_filter_queries_label_subgraph(self, client, mock_neo4j_driver):
        session = _session_with(mock_neo4j_driver, [_records(NODE_RECORD), _records(REL_RECORD)])

        response = client.get("/rest/v1/registry-center/knowledge-graph/export?filter=label%3DPerson")

        assert response.status_code == 200
        body = response.json()
        assert body["data"]["nodes"][0]["id"] == "node-1"
        assert body["data"]["relationships"][0]["type"] == "KNOWS"
        assert "MATCH (n:`Person`)" in session.run.call_args_list[0].args[0]

    def test_export_with_property_filter_queries_property_subgraph(self, client, mock_neo4j_driver):
        session = _session_with(mock_neo4j_driver, [_records(NODE_RECORD), _records(REL_RECORD)])

        response = client.get(
            "/rest/v1/registry-center/knowledge-graph/export?filter=property%3Dname%3An1")

        assert response.status_code == 200
        assert response.json()["data"]["nodes"][0]["id"] == "node-1"
        assert "WHERE n.`name` = $propValue" in session.run.call_args_list[0].args[0]

    def test_export_property_filter_requires_key_and_value(self, client, mock_neo4j_driver):
        response = client.get(
            "/rest/v1/registry-center/knowledge-graph/export?filter=property%3Dname")
        assert response.status_code == 422
        assert "key:value" in _error_detail(response)

    def test_sync_endpoint_returns_plan(self, client):
        with patch('agent_registry.knowledge_graph_api.router.process',
                   return_value={"create_nodes": 3, "delete_nodes": 1}):
            response = client.get("/rest/v1/registry-center/knowledge-graph/sync")
        assert response.status_code == 200
        assert response.json() == {"success": True,
                                   "data": {"create_nodes": 3, "delete_nodes": 1}}

    def test_sync_endpoint_reports_failures_as_500(self, client):
        with patch('agent_registry.knowledge_graph_api.router.process',
                   side_effect=RuntimeError('neo4j unreachable')):
            response = client.get("/rest/v1/registry-center/knowledge-graph/sync")
        assert response.status_code == 500
        assert "neo4j unreachable" in _error_detail(response)

    def test_driver_is_created_once_and_closed_explicitly(self, monkeypatch):
        monkeypatch.setattr(kg_router_module, '_neo4j_driver', None)
        monkeypatch.setattr(kg_router_module, 'PERSISTENCE_CONF',
                            {'neo4j.uri': 'bolt://neo4j:7687', 'neo4j.username': 'neo4j',
                             'neo4j.password': 'unit-test-secret'})
        with patch('agent_registry.knowledge_graph_api.router.GraphDatabase.driver') as factory:
            first = kg_router_module.get_neo4j_driver()
            second = kg_router_module.get_neo4j_driver()

            assert first is second
            assert factory.call_count == 1  # driver is cached
            factory.assert_called_once_with('bolt://neo4j:7687', auth=('neo4j', 'unit-test-secret'))

            kg_router_module.close_neo4j_driver()
            assert kg_router_module._neo4j_driver is None
            factory.return_value.close.assert_called_once()

    def test_driver_without_configured_password_is_refused(self, monkeypatch):
        monkeypatch.setattr(kg_router_module, '_neo4j_driver', None)
        monkeypatch.setattr(kg_router_module, 'PERSISTENCE_CONF', {'neo4j.uri': 'bolt://neo4j:7687'})
        with pytest.raises(Exception) as exc:
            kg_router_module.get_neo4j_driver()
        assert "credentials are not configured" in str(getattr(exc.value, 'detail', exc.value))

    def test_verified_tls_identity_supplies_the_operator(self, monkeypatch):
        """No authenticated principal (anonymous auth handler): a verified TLS
        peer certificate CN is still accepted as the graph operator."""
        from fastapi.testclient import TestClient as _TC
        monkeypatch.setattr(kg_router_module, 'get_conf', lambda: {
            'knowledge_graph.enabled': 'true', 'knowledge_graph.allowed.owners': 'graph-admin'})
        monkeypatch.setitem(HandlerRegistry._instances, InterfaceType.AUTHENTICATE.value,
                            MagicMock(handle=AsyncMock(return_value=Principal('127.0.0.1'))))
        driver = MagicMock()
        session = MagicMock()
        # /nodes issues a node query and a count query
        session.run.side_effect = [_records(), _count(0)]
        driver.session.return_value.__enter__.return_value = session
        monkeypatch.setattr(kg_router_module, 'get_neo4j_driver', lambda: driver)
        peer_cert = {"subject": ((("commonName", "graph-admin"),),)}

        async def wrapped(scope, receive, send):
            if scope["type"] == "http":
                scope["tls_peer_cert"] = peer_cert
                scope["tls_direct_peer"] = ("127.0.0.1", 40000)
            await app(scope, receive, send)

        with _TC(wrapped) as tls_client:
            response = tls_client.get("/rest/v1/registry-center/knowledge-graph/nodes?limit=1")
        assert response.status_code == 200


class TestEventLoopNotBlocked:
    """The Neo4j driver is synchronous; the route handlers must not run it on the event loop."""

    def test_no_route_handler_is_a_coroutine(self):
        import inspect
        endpoints = [route.endpoint for route in kg_router_module.knowledge_graph_router.routes]
        assert endpoints
        assert [e.__name__ for e in endpoints if inspect.iscoroutinefunction(e)] == []

    def test_slow_graph_query_does_not_delay_other_requests(self, monkeypatch):
        import asyncio
        import time

        import httpx

        class _SlowSession:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def run(self, query, **params):
                time.sleep(1.0)
                return MagicMock(__iter__=lambda self: iter([]), single=lambda: {"count": 0})

        monkeypatch.setattr(kg_router_module, "get_neo4j_driver",
                            lambda: MagicMock(session=lambda: _SlowSession()))

        async def scenario():
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                start = time.monotonic()
                slow = asyncio.create_task(client.get("/rest/v1/registry-center/knowledge-graph/nodes"))
                await asyncio.sleep(0.1)
                await client.get("/rest/v1/registry-center/keys")
                other_done = time.monotonic() - start
                await slow
                return other_done

        assert asyncio.run(scenario()) < 0.8
