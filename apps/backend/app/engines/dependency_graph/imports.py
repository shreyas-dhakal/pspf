"""Parse bounded local input and emit declarations with explicitly mapped endpoints."""
from collections.abc import Iterator
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.engines.dependency_graph.service import RELATIONSHIPS


class RelationshipInput(BaseModel):
    source_node_id: UUID
    target_node_id: UUID
    rel_type: str

    def checked(self):
        if self.rel_type not in RELATIONSHIPS:
            raise ValueError(f"Unsupported relationship type {self.rel_type}")
        return self


class RelationshipImport(BaseModel):
    format: Literal["cyclonedx", "npm", "compose", "infrastructure", "architecture", "business_document",
                    "python", "graphify"]
    source_identifier: str = Field(min_length=1, max_length=400)
    document: dict | str
    node_map: dict[str, UUID] = Field(default_factory=dict, max_length=10000)
    root_asset_id: UUID | None = None
    evidence_ids: list[str] = Field(default_factory=list, max_length=100)


def python_imports(source: str) -> Iterator[tuple[str, int]]:
    try:
        import tree_sitter_python
    except ImportError as exc:
        raise ValueError("Python source import requires the optional tree-sitter-python grammar") from exc
    from tree_sitter import Language, Parser

    parser = Parser(Language(tree_sitter_python.language()))
    tree = parser.parse(source.encode())
    if tree.root_node.has_error:
        raise ValueError("Python source has syntax errors")
    pending = [tree.root_node]
    while pending:
        node = pending.pop()
        if node.type == "import_from_statement":
            module = node.child_by_field_name("module_name")
            if module:
                yield module.text.decode(), module.start_point.row + 1
        elif node.type == "import_statement":
            for name in node.children_by_field_name("name"):
                if name.type == "aliased_import":
                    name = name.child_by_field_name("name")
                if name:
                    yield name.text.decode(), name.start_point.row + 1
        else:
            pending.extend(reversed(node.named_children))


def declarations(body: RelationshipImport):
    """Yield source identifier, target identifier, relation, provenance and source details."""
    doc = body.document
    fmt = body.format
    if fmt == "python":
        if not isinstance(doc, str) or body.root_asset_id is None:
            raise ValueError("Python import requires source text and root_asset_id")
        for module, line in python_imports(doc):
            yield "$root", module, "DEPENDS_ON", "inferred", {"line": line, "static_only": True}
        return
    if not isinstance(doc, dict):
        raise ValueError("This format requires a JSON object")
    if fmt == "cyclonedx":
        for dep in doc.get("dependencies", []):
            for target in dep.get("dependsOn", []):
                yield dep["ref"], target, "DEPENDS_ON", "observed", {"declaration_only": True}
    elif fmt == "npm":
        if body.root_asset_id is None:
            raise ValueError("npm import requires root_asset_id")
        for section in ("dependencies", "optionalDependencies", "peerDependencies", "devDependencies"):
            for target, requirement in doc.get(section, {}).items():
                yield "$root", target, "DEPENDS_ON", "observed", {
                    "declaration_only": True, "section": section, "requirement": requirement,
                }
    elif fmt == "compose":
        for source, config in doc.get("services", {}).items():
            for target in config.get("depends_on", []):
                yield source, target, "DEPENDS_ON", "observed", {"declaration_only": True}
            for network in config.get("networks", []):
                yield source, network, "DEPLOYED_ON", "observed", {"declaration_only": True}
    elif fmt == "graphify":
        # The v8 export preserves source→target in links even if directed=false.
        for link in doc.get("links", []):
            if link.get("relation") in {"imports", "depends_on"} and link.get("confidence") in {
                "EXTRACTED", "INFERRED",
            }:
                yield link["source"], link["target"], "DEPENDS_ON", "inferred", {
                    "static_only": True, "source_file": link.get("source_file"),
                    "source_location": link.get("source_location"), "confidence": link["confidence"],
                }
    else:
        for rel in doc.get("relationships", []):
            relation = rel["rel_type"]
            if relation not in RELATIONSHIPS:
                raise ValueError(f"Unsupported relationship type {relation}")
            yield rel["source"], rel["target"], relation, (
                "inferred" if fmt == "business_document" else "observed"
            ), {"declaration_only": True}


def mapped_relationships(body):
    node_map = dict(body.node_map)
    if body.root_asset_id is not None:
        node_map["$root"] = body.root_asset_id
    for source, target, relation, provenance, detail in declarations(body):
        if source in node_map and target in node_map:
            yield (RelationshipInput(source_node_id=node_map[source], target_node_id=node_map[target],
                                     rel_type=relation), provenance, detail)
        else:
            yield None, provenance, {"source": source, "target": target, "relation": relation}

