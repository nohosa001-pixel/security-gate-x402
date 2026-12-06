import json
from fastapi.testclient import TestClient
from app.main import app


client = TestClient(app)


def test_mcp_app_initialize_and_resources():
    r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert r.status_code == 200
    body = r.json()["result"]
    assert "resources" in body["capabilities"]
    assert "tools" in body["capabilities"]

    rl = client.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "resources/list", "params": {}})
    assert rl.status_code == 200
    resources = rl.json()["result"]["resources"]
    assert len(resources) == 1
    assert resources[0]["uri"] == "ui://agrid/verdict-card.html"
    assert resources[0]["mimeType"] == "text/html;profile=mcp-app"

    rr = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "resources/read",
            "params": {"uri": "ui://agrid/verdict-card.html"},
        },
    )
    assert rr.status_code == 200
    contents = rr.json()["result"]["contents"]
    assert len(contents) == 1
    assert contents[0]["mimeType"] == "text/html;profile=mcp-app"
    html = contents[0]["text"]
    assert "<!DOCTYPE html>" in html
    assert "ui/initialize" in html
    assert len(html.encode("utf-8")) < 10 * 1024 * 1024


def test_mcp_app_tools_meta_and_free_dashboard_entrypoint():
    tl = client.post("/mcp", json={"jsonrpc": "2.0", "id": 4, "method": "tools/list", "params": {}})
    assert tl.status_code == 200
    tools = {t["name"]: t for t in tl.json()["result"]["tools"]}

    for name in (
        "inspect_agent_output",
        "verify_agent_output",
        "inspect_code_ast_safety",
        "verify_counterparty_kyw_solvency",
    ):
        assert tools[name]["_meta"]["ui"]["resourceUri"] == "ui://agrid/verdict-card.html"

    dash_tool = tools["open_agrid_security_dashboard"]
    assert dash_tool["_meta"]["ui"]["resourceUri"] == "ui://agrid/verdict-card.html"
    entrypoints = dash_tool["_meta"]["com.google.antigravity/ui"]["entrypoints"]
    types = {ep["type"] for ep in entrypoints}
    assert types == {"aux_pane", "global"}

    # Dashboard entrypoint must succeed with empty args {} and zero 402 payment wall
    call = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "open_agrid_security_dashboard", "arguments": {}},
        },
    )
    assert call.status_code == 200
    res = call.json()["result"]
    assert "structuredContent" in res
    assert res["structuredContent"]["view"] == "dashboard"
    assert res["structuredContent"]["status"] == "ONLINE"
    parsed = json.loads(res["content"][0]["text"])
    assert parsed["view"] == "dashboard"


def test_mcp_get_options_glama_and_favicon():
    g_mcp = client.get("/mcp")
    assert g_mcp.status_code == 200
    assert g_mcp.json()["protocol"] == "mcp"
    assert g_mcp.json()["mcp_app_ui"] == "ui://agrid/verdict-card.html"

    opt_mcp = client.options("/mcp")
    assert opt_mcp.status_code == 200
    assert "POST" in opt_mcp.headers.get("access-control-allow-methods", "")

    glama = client.get("/glama.json")
    assert glama.status_code == 200
    assert glama.json()["name"] == "agent-security-gate-x402"

    fav = client.get("/favicon.ico")
    assert fav.status_code == 200


def test_crawler_aliases_and_mcp_call_unified_routing():
    # POST /mcp/tools crawler tolerance (avoids 405 Method Not Allowed)
    post_tools = client.post("/mcp/tools", json={})
    assert post_tools.status_code == 200
    assert len(post_tools.json()["tools"]) == 19

    # POST /.well-known/agent-card.json & GET /.well-known/agent-registration.json aliases
    assert client.post("/.well-known/agent-card.json").status_code == 200
    assert client.get("/.well-known/agent-registration.json").status_code == 200

    # Static robots.txt must point to Security Gate sitemap (never eudragent.com)
    static_robots = client.get("/static/robots.txt")
    assert static_robots.status_code == 200
    assert "eudragent.com" not in static_robots.text
    assert "agent-security-gate-x402" in static_robots.text

    # POST /mcp/call must support all 19 tools including open_agrid_security_dashboard
    dash_call = client.post("/mcp/call", json={"name": "open_agrid_security_dashboard", "arguments": {}})
    assert dash_call.status_code == 200
    assert dash_call.json()["isError"] is False
    assert "ONLINE" in dash_call.json()["content"][0]["text"]

    # Server card & glama manifest synced with v2.3.0 / new tools
    sc = client.get("/.well-known/mcp/server-card.json")
    assert sc.status_code == 200
    assert sc.json()["serverInfo"]["version"] == "2.3.0"
    sc_names = {t["name"] for t in sc.json()["tools"]}
    assert "open_agrid_security_dashboard" in sc_names
    assert "verify_counterparty_kyw_solvency" in sc_names

    gl = client.get("/glama.json")
    gl_names = {t["name"] for t in gl.json()["tools"]}
    assert "verify_counterparty_kyw_solvency" in gl_names
    assert "open_agrid_security_dashboard" in gl_names
