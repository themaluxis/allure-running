#!/usr/bin/env python3
"""Call the private systemd Garmin sync socket and require a success reply."""
import socket
import sys

SOCKET = "/run/running-garmin-sync.sock"
ALLOWED = {"maxence", "anais"}


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in ALLOWED:
        print("Usage: garmin_sync_trigger.py {maxence|anais}", file=sys.stderr)
        return 2
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(320)
            client.connect(SOCKET)
            client.sendall((sys.argv[1] + "\n").encode("ascii"))
            client.shutdown(socket.SHUT_WR)
            chunks = []
            while data := client.recv(1024):
                chunks.append(data)
        reply = b"".join(chunks).decode("utf-8", "replace").strip()
        print(reply)
        return 0 if reply.startswith("OK:") else 1
    except OSError as exc:
        print(f"Worker Garmin inaccessible : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
