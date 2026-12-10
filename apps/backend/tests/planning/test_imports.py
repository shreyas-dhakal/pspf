from uuid import uuid4

import pytest

from app.engines.dependency_graph.imports import RelationshipImport, mapped_relationships


def test_tree_sitter_emits_static_inference_only():
    pytest.importorskip("tree_sitter_python")
    root, dependency = uuid4(), uuid4()
    payload = RelationshipImport(
        format="python", source_identifier="application.py", root_asset_id=root,
        document="import requests as client\nfrom local import config\n",
        node_map={"requests": dependency},
    )
    rows = list(mapped_relationships(payload))
    assert rows[0][0].rel_type == "DEPENDS_ON"
    assert rows[0][0].target_node_id == dependency
    assert rows[0][1:] == ("inferred", {"line": 1, "parser": "tree-sitter-python", "static_only": True})
    assert rows[1][0] is None and rows[1][2]["target"] == "local"


def test_graphify_v8_preserves_static_source_and_target():
    src, dst = uuid4(), uuid4()
    payload = RelationshipImport(
        format="graphify", source_identifier="graphify-out/graph.json",
        document={
            "directed": False,
            "links": [
                {"source": "app", "target": "lib", "relation": "imports", "confidence": "EXTRACTED"},
                {"source": "lib", "target": "app", "relation": "calls", "confidence": "INFERRED"},
            ],
        },
        node_map={"app": src, "lib": dst},
    )
    [(relationship, provenance, detail)] = list(mapped_relationships(payload))
    assert (relationship.source_node_id, relationship.target_node_id) == (src, dst)
    assert provenance == "inferred" and detail["static_only"]


def test_compose_yaml_keeps_network_membership_separate_from_communication():
    payload = RelationshipImport(
        format="compose", source_identifier="compose.yml",
        document="services:\n  web:\n    depends_on: [db]\n    networks: [private]\n",
        node_map={"web": uuid4(), "db": uuid4(), "private": uuid4()},
    )
    assert [edge.rel_type for edge, _, _ in mapped_relationships(payload)] == ["DEPENDS_ON", "DEPLOYED_ON"]

