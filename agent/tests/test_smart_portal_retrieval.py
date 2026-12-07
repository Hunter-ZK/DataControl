import httpx

from agent3.contracts.authz import AuthzContext
from agent3.metadata.datacontrol_http import PortalMetadataProvider


def test_provider_uses_shared_smart_search_and_preserves_evidence():
    def handler(request):
        assert request.url.path.endswith("/search")
        assert request.url.params["mode"] == "smart"
        return httpx.Response(200, json={"data": {
            "items": [{"assetId": "DS1", "assetType": "TABLE", "title": "客户",
                       "technicalName": "dw.customer", "matchReasons": ["field"],
                       "matchedTerms": ["客户"]}],
            "total": 1, "retrievalMode": "smart", "vectorStatus": "not_configured",
        }})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        provider = PortalMetadataProvider("http://portal/api/v1", client=client)
        result = provider.search_assets(AuthzContext.system(), "客户")
        assert result["assets"][0]["matchReasons"] == ["field"]
        assert result["vectorStatus"] == "not_configured"
        assert provider.search_tables(AuthzContext.system(), "客户")[0].full_name == "dw.customer"


def test_all_tables_reads_past_200():
    def handler(request):
        assert request.url.path.endswith("/tables/page")
        start = int(request.url.params["offset"])
        items = [{"assetId": f"DS{i}", "tableName": f"dw.t{i}"}
                 for i in range(start, min(start + 100, 205))]
        return httpx.Response(200, json={"data": {"items": items, "total": 205}})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        provider = PortalMetadataProvider("http://portal/api/v1", client=client)
        assert len(provider.all_tables(AuthzContext.system())) == 205
