import networkx as nx

from app.engines.dependency_graph.service import blast_radius, components, dependency_graph, ordering


def test_cycles_impact_and_ordering():
    graph = nx.MultiDiGraph()
    graph.add_edge("application", "database", rel_type="DEPENDS_ON")
    graph.add_edge("database", "runtime", rel_type="REQUIRES")
    graph.add_edge("application", "process", rel_type="SUPPORTS")
    graph.add_edge("runtime", "owner", rel_type="OWNED_BY")
    assert blast_radius(graph, "runtime") == {"runtime", "database", "application", "process"}
    deps = dependency_graph(graph)
    assert ordering(deps)["groups"].index(["runtime"]) < ordering(deps)["groups"].index(["application"])
    graph.add_edge("runtime", "database", rel_type="DEPENDS_ON")
    assert ["database", "runtime"] in components(dependency_graph(graph), cycles_only=True)

