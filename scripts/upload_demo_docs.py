"""上传多格式演示语料到本地服务：make seed-demo-docs（需服务已启动）。"""
import argparse
import time
from pathlib import Path

import httpx

DEFAULT_DIR = Path("samples/demo_docs")
SUFFIXES = {".md", ".txt", ".docx", ".xlsx", ".pdf"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8200/api/v1")
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", default="admin123")
    args = parser.parse_args()

    files = sorted(p for p in args.dir.glob("*") if p.suffix.lower() in SUFFIXES)
    if not files:
        print(f"没有可上传文件：{args.dir}（先跑 make demo-docs）")
        return 1

    client = httpx.Client(timeout=120)
    token = client.post(
        f"{args.base_url}/auth/login",
        json={"username": args.username, "password": args.password},
    ).json()["data"]["token"]
    headers = {"Authorization": f"Bearer {token}"}

    for path in files:
        with path.open("rb") as fh:
            resp = client.post(
                f"{args.base_url}/docs",
                headers=headers,
                files={"file": (path.name, fh, "application/octet-stream")},
            )
        data = resp.json()
        if data.get("code") != 0:
            print(f"FAIL {path.name}: {data.get('message')}")
            continue
        doc_id = data["data"]["doc_id"]
        for _ in range(120):
            detail = client.get(f"{args.base_url}/docs/{doc_id}", headers=headers).json()["data"]
            if detail["status"] in ("ready", "failed"):
                break
            time.sleep(1)
        print(f"{detail['status']:7} chunks={detail['chunk_count']:3} {path.name} ({doc_id})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
