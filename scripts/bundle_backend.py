"""Bundle all backend source files into one readable markdown file."""

import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

FILES = [
    ("Application", [
        "app/app.py",
        "app/__init__.py",
        "config.py",
        "security.py",
        "db.py",
        "sources.py",
        "live.py",
        "scheduler.py",
        "retrain.py",
        "utils.py",
        "models/predict.py",
    ]),
    ("Training pipeline", [
        "models/train.py",
        "models/optimize.py",
        "data/fetch_usgs.py",
        "data/fetch_emsc.py",
        "data/generate_synthetic.py",
        "data/build_combined.py",
        "data/prepare_dataset.py",
    ]),
    ("Scripts", [
        "scripts/smoke_test.py",
        "scripts/deploy_check.py",
        "scripts/hash_password.py",
        "scripts/reset_model.py",
        "scripts/security_scan.py",
        "scripts/set_duckdns.py",
    ]),
    ("Tests", [
        "tests/test_predict.py",
        "tests/test_security.py",
    ]),
    ("Config & deployment", [
        "requirements.txt",
        "runtime.txt",
        "render.yaml",
        "fly.toml",
        "Dockerfile",
        ".env.example",
    ]),
]

LANG = {".py": "python", ".txt": "text", ".yaml": "yaml", ".yml": "yaml",
        ".toml": "toml", ".example": "ini", "": "text"}

out = []
out.append("# TsunamiAI India — Backend Source Bundle\n")
out.append("Complete backend source for review. Generated automatically.\n")

total_lines = 0
for section, files in FILES:
    out.append(f"\n## {section}\n")
    for rel in files:
        path = os.path.join(BASE, rel)
        if not os.path.exists(path):
            out.append(f"\n### `{rel}`\n\n_File not present._\n")
            continue
        with open(path, encoding="utf-8", errors="replace") as f:
            code = f.read().rstrip("\n")
        lines = code.count("\n") + 1 if code else 0
        total_lines += lines
        lang = LANG.get(os.path.splitext(rel)[1].lower(), "text")
        out.append(f"\n### `{rel}` — {lines} lines\n\n```{lang}\n{code}\n```\n")

out.append(f"\n---\n\n**Total: {total_lines} lines across the backend.**\n")

target = os.path.join(BASE, "BACKEND_CODE.md")
with open(target, "w", encoding="utf-8") as f:
    f.write("".join(out))
print(f"wrote {target} ({os.path.getsize(target)} bytes, {total_lines} lines of code)")
