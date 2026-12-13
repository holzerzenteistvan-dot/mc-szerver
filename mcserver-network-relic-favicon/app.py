import os

import uvicorn

if __name__ == "__main__":
    port = int(os.environ.get("SERVER_PORT") or os.environ.get("PORT") or "8000")
    uvicorn.run("web.app:app", host="0.0.0.0", port=port, proxy_headers=True, forwarded_allow_ips="*")
