import os

import uvicorn

from .server import create_app

if __name__ == "__main__":
    uvicorn.run(create_app(), host=os.environ.get("HINA_HOST", "127.0.0.1"), port=int(os.environ.get("HINA_PORT", "8800")))
