#!/usr/bin/env python3
"""Start the wardrobe app.   python run.py [--host 0.0.0.0] [--port 8000]

Default is 127.0.0.1 (this computer only). To open it on your phone over home Wi-Fi use
--host 0.0.0.0 AND set WARDROBE_PASSWORD, since anyone on that network could otherwise browse it.
"""
import argparse
import os
import socket

import uvicorn

ap = argparse.ArgumentParser()
ap.add_argument("--host", default="127.0.0.1")
ap.add_argument("--port", type=int, default=8000)
a = ap.parse_args()
if a.host not in ("127.0.0.1", "localhost") and not os.environ.get("WARDROBE_PASSWORD"):
    print("!! Listening beyond this computer without WARDROBE_PASSWORD set. Anyone who can reach this address can see your wardrobe.")
if a.host == "0.0.0.0":
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(("10.255.255.255", 1)); print(f"On your phone (same Wi-Fi): http://{s.getsockname()[0]}:{a.port}")
    except OSError:
        pass
uvicorn.run("app.main:app", host=a.host, port=a.port)
