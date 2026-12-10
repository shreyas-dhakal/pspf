"""Parse bounded local input and emit declarations with explicitly mapped endpoints."""
import re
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
    format: Literal["cyclonedx", "npm", "compose", "dockerfile", "kubernetes", "infrastructure",
                    "architecture", "business_document", "python", "graphify"]
    source_identifier: str = Field(min_length=1, max_length=400)
    document: dict | str
    node_map: dict[str, UUID] = Field(default_factory=dict, max_length=10000)
    root_asset_id: UUID | None = None
    evidence_ids: list[str] = Field(default_factory=list, max_length=100)


def python_imports(source: str) -> Iterator[tuple[str, int, str]]:
    """Prefer the installed Tree-sitter grammar and retain static-only Python support without it."""
    try:
        import tree_sitter_python
    except ModuleNotFoundError as exc:
        if exc.name != "tree_sitter_python":
            raise
        yield from python_ast_imports(source)
        return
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
                yield module.text.decode(), module.start_point.row + 1, "tree-sitter-python"
        elif node.type == "import_statement":
            for name in node.children_by_field_name("name"):
                if name.type == "aliased_import":
                    name = name.child_by_field_name("name")
                if name:
                    yield name.text.decode(), name.start_point.row + 1, "tree-sitter-python"
        else:
            pending.extend(reversed(node.named_children))


def python_ast_imports(source):
    import ast

    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for item in node.names:
                yield item.name, item.lineno, "python-ast"
        elif isinstance(node, ast.ImportFrom):
            yield "." * node.level + (node.module or ""), node.lineno, "python-ast"


def declarations(body: RelationshipImport):
    """Yield source identifier, target identifier, relation, provenance and source details."""
    doc = body.document
    fmt = body.format
    if fmt == "python":
        if not isinstance(doc, str) or body.root_asset_id is None:
            raise ValueError("Python import requires source text and root_asset_id")
        for module, line, parser in python_imports(doc):
            yield "$root", module, "DEPENDS_ON", "inferred", {"line": line, "parser": parser, "static_only": True}
        return
    if fmt == "dockerfile":
        if not isinstance(doc, str) or body.root_asset_id is None:
            raise ValueError("Dockerfile import requires text and root_asset_id")
        stages = set()
        logical = re.sub(r"\\\r?\n[ \t]*", " ", doc)
        for line, raw in enumerate(logical.splitlines(), start=1):
            match = re.fullmatch(
                r"\s*FROM\s+(?:--platform=\S+\s+)?(?P<image>[^\s#]+)(?:\s+AS\s+(?P<stage>[\w.-]+))?\s*",
                raw, re.IGNORECASE,
            )
            if not match:
                continue
            image, stage = match.group("image", "stage")
            if image.lower() != "scratch" and "$" not in image and image.lower() not in stages:
                yield "$root", image, "DEPENDS_ON", "observed", {"line": line, "declaration_only": True}
            if stage:
                stages.add(stage.lower())
        return
    if isinstance(doc, str) and fmt in {"compose", "kubernetes"}:
        documents = yaml_documents(doc)
        if fmt == "kubernetes":
            for resource in documents:
                yield from kubernetes_declarations(resource)
            return
        if len(documents) != 1:
            raise ValueError("Compose import requires one document")
        doc = documents[0]
    if not isinstance(doc, dict):
        raise TypeError("This format requires a JSON object")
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
    elif fmt == "kubernetes":
        yield from kubernetes_declarations(doc)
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


def yaml_documents(text):
    import yaml

    try:
        for token in yaml.scan(text, Loader=yaml.SafeLoader):
            if isinstance(token, (yaml.tokens.AliasToken, yaml.tokens.AnchorToken)):
                raise ValueError("YAML anchors and aliases are unsupported")  # noqa: TRY004
        return [doc for doc in yaml.safe_load_all(text) if doc is not None]
    except (yaml.YAMLError, RecursionError) as exc:
        raise ValueError("Configuration YAML is invalid or too deeply nested") from exc


def kubernetes_declarations(resource):
    kind = resource.get("kind")
    if kind == "List":
        for item in resource.get("items", []):
            if item.get("kind") != "List":
                yield from kubernetes_declarations(item)
        return
    if kind not in {"Pod", "Deployment", "StatefulSet", "DaemonSet", "Job", "CronJob", "ReplicaSet"}:
        return
    metadata = resource.get("metadata") or {}
    if not metadata.get("name"):
        return
    spec = resource.get("spec") or {}
    if kind == "CronJob":
        spec = spec.get("jobTemplate", {}).get("spec", {})
    if kind != "Pod":
        spec = spec.get("template", {}).get("spec", {})
    source = f"{kind}/{metadata.get('namespace', 'default')}/{metadata['name']}"
    if spec.get("nodeName"):
        yield source, f"Node/{spec['nodeName']}", "DEPLOYED_ON", "observed", {"declaration_only": True}
    for field in ("initContainers", "containers"):
        for container in spec.get(field, []):
            if container.get("image"):
                yield source, container["image"], "DEPENDS_ON", "observed", {
                    "container": container.get("name"), "declaration_only": True,
                }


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

