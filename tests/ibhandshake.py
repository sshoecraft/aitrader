"""Raw IB API version handshake probe. Sends no startApi, so it takes no client id.
usage: python3 ibhandshake.py HOST PORT [timeout]"""
import socket
import struct
import sys
import time

host, port = sys.argv[1], int(sys.argv[2])
timeout = float(sys.argv[3]) if len(sys.argv) > 3 else 10.0
t0 = time.time()
try:
    s = socket.create_connection((host, port), timeout=timeout)
except Exception as e:
    print(f"{host}:{port} connect FAILED {e!r}")
    sys.exit(2)
print(f"{host}:{port} connected in {time.time()-t0:.2f}s")
payload = b"v100..187"
s.sendall(b"API\x00" + struct.pack(">I", len(payload)) + payload)
s.settimeout(timeout)
t1 = time.time()
data = b""
try:
    while True:
        chunk = s.recv(4096)
        if not chunk:
            print(f"peer closed after {time.time()-t1:.2f}s, bytes={data!r}")
            break
        data += chunk
        if len(data) >= 4 and len(data) >= 4 + struct.unpack(">I", data[:4])[0]:
            break
except socket.timeout:
    print(f"TIMEOUT after {timeout}s waiting for reply, bytes={data!r}")
    sys.exit(3)
if data:
    print(f"reply in {time.time()-t1:.2f}s: {data!r}")
