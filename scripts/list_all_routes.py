import sys
from pathlib import Path

sys.path.insert(0, str(Path("apps/api").resolve()))
from hinaa_api.main import create_app

app = create_app()
routes = []
for r in app.routes:
    if hasattr(r, "path"):
        methods = sorted(list(getattr(r, "methods", ["WS"])))
        routes.append((r.path, methods))

print(f"Total routes on port 8000: {len(routes)}")
for path, methods in sorted(routes, key=lambda x: x[0]):
    print(f"{methods} {path}")
