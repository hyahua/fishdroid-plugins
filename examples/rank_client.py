"""Python 3.10+ example. Run without args to validate only."""
from datetime import datetime, timezone, timedelta
from pathlib import Path
import http.client
import json
import secrets
import ssl
import sys

TZ = timezone(timedelta(hours=8))
CERT = Path(__file__).resolve().parent / "plugins/angler_digest/resources/ranking.pem"


def upload(rows, *, publish=False):
    context = ssl.create_default_context(cafile=str(CERT))
    conn = http.client.HTTPSConnection("8.136.124.223", context=context, timeout=10)
    path = "/rank/v1/daily" if publish else "/rank/v1/validate"
    try:
        conn.request("POST", path, json.dumps(rows, ensure_ascii=False).encode("utf8"),
                     {"Content-Type": "application/json"})
        response = conn.getresponse()
        data = response.read(1024)
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}: {data.decode('utf8', 'replace')}")
        result = json.loads(data)
        if result.get("accepted" if publish else "valid") != len(rows):
            raise RuntimeError("Unexpected acknowledgement")
        return result
    finally:
        conn.close()


if __name__ == "__main__":
    if len(sys.argv) == 1:
        day = datetime.now(TZ).date() - timedelta(days=2)
        rows = [dict(day=str(day), token=secrets.token_hex(32), alias="示例钓友",
                     rods=600, net=150000, coins=800000, red=3, estimated=False, fun=False)]
        print(upload(rows))
    elif len(sys.argv) == 3 and sys.argv[1] in ("--check", "--publish"):
        rows = json.loads(Path(sys.argv[2]).read_text("utf-8-sig"))
        print(upload(rows, publish=sys.argv[1] == "--publish"))
    else:
        sys.exit("Usage: python rank_client.py [--check FILE | --publish FILE]")
