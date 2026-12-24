"""Version-aware local instance discovery. Never route a new EXE to an older app."""
import json
from pathlib import Path
import urllib.request

VERSION = "4.2.0"
APP_ID = "tenderscout-kz"


def health(port):
    if not isinstance(port, int) or not 1 <= port <= 65535:
        return None
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{port}/api/health", timeout=1) as response:
            data = json.loads(response.read(16384))
        return data if isinstance(data, dict) and data.get("app") == APP_ID else None
    except (OSError, ValueError):
        return None


def same_instance(data, data_dir):
    return bool(data and data.get("version") == VERSION and data.get("data_dir")
                and Path(data["data_dir"]).resolve() == Path(data_dir).resolve())


def existing_url(data_dir, preferred_port):
    ports = []
    try:
        state = json.loads((Path(data_dir) / "runtime.json").read_text(encoding="utf-8"))
        if isinstance(state, dict):
            ports.append(state.get("port"))
    except (OSError, ValueError):
        pass
    ports.append(preferred_port)
    for port in dict.fromkeys(p for p in ports if isinstance(p, int)):
        if same_instance(health(port), data_dir):
            return f"http://127.0.0.1:{port}"
    return None


def save_runtime(data_dir, port, instance):
    path = Path(data_dir) / "runtime.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"port":port, "version":VERSION, "instance":instance}), encoding="utf-8")
    temporary.replace(path)


def clear_runtime(data_dir, instance):
    path = Path(data_dir) / "runtime.json"
    try:
        if json.loads(path.read_text(encoding="utf-8")).get("instance") == instance:
            path.unlink()
    except (OSError, ValueError, AttributeError):
        pass
