from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from opspilot_api.collector import collect, load_config

config = load_config(ROOT / "collector-config.toml")
observations = collect(config)
print(f"observations={len(observations)}")
for observation in observations:
    print(
        f"{observation.metric}|{observation.target}|"
        f"{observation.value}|{observation.unit}|{observation.severity}"
    )
assert any(item.metric == "cpu_usage" for item in observations)
assert any(item.metric == "memory_usage" for item in observations)
assert any(item.metric == "load_average" for item in observations)
assert any(item.metric == "filesystem_usage" for item in observations)
assert any(item.metric == "collector_heartbeat" for item in observations)
