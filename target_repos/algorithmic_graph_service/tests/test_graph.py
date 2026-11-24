import pytest
from app.graph import GraphService

def test_graph_shortest_path():
    g = GraphService()
    g.add_edge("A", "B", 4.0)
    g.add_edge("A", "C", 2.0)
    g.add_edge("C", "B", 1.0)
    g.add_edge("B", "D", 5.0)

    # Path A -> C -> B -> D should be 2 + 1 + 5 = 8.0
    dist = g.shortest_path("A", "D")
    assert dist == 8.0

def test_graph_unreachable():
    g = GraphService()
    g.add_edge("A", "B", 1.0)
    g.add_node("Z")
    assert g.shortest_path("A", "Z") is None

def test_graph_cycle_detection():
    g = GraphService()
    g.add_edge("1", "2")
    g.add_edge("2", "3")
    assert g.has_cycle() is False
    g.add_edge("3", "1")
    assert g.has_cycle() is True
