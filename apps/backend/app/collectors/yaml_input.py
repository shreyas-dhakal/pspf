import yaml


class ComposeLoader(yaml.SafeLoader):
    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise ValueError("YAML aliases are excluded from Compose inventory extraction")
        if getattr(self, "_depth", 0) >= 30:
            raise ValueError("Compose YAML nesting exceeds limit")
        self._depth = getattr(self, "_depth", 0) + 1
        try:
            return super().compose_node(parent, index)
        finally:
            self._depth -= 1


def compose_services(content, path):
    try:
        doc = yaml.load(content, Loader=ComposeLoader)
    except yaml.YAMLError:
        return []
    if not isinstance(doc, dict) or not isinstance(doc.get("services"), dict):
        return []
    result = []
    for name, service in doc["services"].items():
        if isinstance(name, str) and isinstance(service, dict):
            image = service.get("image")
            dependencies = service.get("depends_on")
            result.append({"name": name, "image": image if isinstance(image, str) else None,
                           "depends_on": [str(dep) for dep in dependencies] if isinstance(dependencies, (list, dict)) else [],
                           "path": path, "kind": "compose_service"})
    return result
