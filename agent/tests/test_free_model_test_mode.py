"""The optional free-test profile stays separate from official DeepSeek."""
from dataagent_gateway.runner import HeadlessHarnessRunner

def test_official_model_remains_default(monkeypatch):
    monkeypatch.delenv("DATACONTROL_AGENT_MODEL_MODE", raising=False)
    assert HeadlessHarnessRunner().profile == "dataagent-headless"

def test_public_gateway_can_be_selected_for_synthetic_testing(monkeypatch):
    monkeypatch.delenv("DATACONTROL_AGENT_MODEL_MODE", raising=False)
    free = HeadlessHarnessRunner(model_mode="free-test")
    assert free.profile == "dataagent-headless-free"
    assert free._command(None)[-3:] == ["--profile", "dataagent-headless-free", "--json"]
    monkeypatch.setenv("DATACONTROL_AGENT_MODEL_MODE", "free-test")
    assert HeadlessHarnessRunner().profile == "dataagent-headless-free"

def test_local_mode_is_separate_and_has_cpu_safe_timeout(monkeypatch):
    monkeypatch.delenv("DATACONTROL_AGENT_RUN_TIMEOUT_LOCAL", raising=False)
    standard = HeadlessHarnessRunner(model_mode="local-deepseek")
    multi = HeadlessHarnessRunner(model_mode="local-deepseek", task_tier="multi")
    assert standard.profile == "dataagent-headless-local"
    assert multi.profile == "dataagent-headless-local-multi"
    assert standard.timeout_seconds >= 180
    assert multi.timeout_seconds >= standard.timeout_seconds
    assert standard._command(None)[-3:] == ["--profile", "dataagent-headless-local", "--json"]


def test_official_deepseek_development_policy(monkeypatch):
    from dataagent_gateway import access_policy
    from dataagent_gateway.resource_limits import child_environment
    monkeypatch.setenv("DATACONTROL_ENV", "development")
    monkeypatch.setenv("DATACONTROL_ALLOW_EXTERNAL_TEST", "0")
    monkeypatch.setenv("DATACONTROL_OFFICIAL_DEEPSEEK_DEV", "1")
    monkeypatch.delenv("DATACONTROL_SCOPED_PILOT", raising=False)
    assert access_policy.model_allowed("deepseek")
    assert not access_policy.model_allowed("free-test")
    assert not access_policy.model_allowed("local-deepseek")
    env = child_environment("deepseek", environ={"DATACONTROL_OFFICIAL_DEEPSEEK_DEV": "1",
                            "DEEPSEEK_BASE_URL": "https://example.invalid", "DEEPSEEK_API_KEY": "synthetic"})
    assert "DEEPSEEK_BASE_URL" not in env and env["DEEPSEEK_API_KEY"] == "synthetic"
