from agent3.adapters.mcp.server import RevisionCore
from agent3.contracts.authz import AuthzContext


def test_semantic_core_refreshed_by_authoritative_revision():
    revision = ["1"]
    built = []
    def factory():
        value = object()
        built.append(value)
        return value
    core = RevisionCore(factory, lambda: AuthzContext(principal="user:1",
                        attributes={"knowledgeRevision": revision[0]}))
    first = core()
    assert core() is first
    revision[0] = "2"
    assert core() is not first
    assert len(built) == 2
