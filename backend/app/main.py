from __future__ import annotations

import argparse

import uvicorn

from app.fastapi_app import create_app


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db", default="../data/trace_viewer.sqlite")
    parser.add_argument("--api-key", default="../APIkey.md")
    parser.add_argument("--frontend-dist", default="../frontend/dist")
    args = parser.parse_args()

    app = create_app(db_path=args.db, api_key_path=args.api_key, frontend_dist=args.frontend_dist)
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
