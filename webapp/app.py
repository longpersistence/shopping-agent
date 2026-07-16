from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, render_template, request

from shopping_agent import Agent


PROJECT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_DIR / "data"


def create_app(data_dir: Path = DATA_DIR) -> Flask:
    app = Flask(__name__)
    agent = Agent(data_dir)

    @app.get("/")
    def index() -> str:
        return render_template("index.html")

    @app.post("/api/run")
    def run_agent():
        payload = request.get_json(silent=True) or {}
        instruction = str(payload.get("instruction", "")).strip()
        if not instruction:
            return jsonify({"error": "instruction is required"}), 400
        return jsonify(agent.run(instruction))

    @app.post("/api/chat")
    def chat_agent():
        payload = request.get_json(silent=True) or {}
        session_id = str(payload.get("session_id") or uuid.uuid4().hex[:12])
        message = str(payload.get("message", "")).strip()
        if not message:
            return jsonify({"error": "message is required"}), 400
        result = agent.run_turn(session_id, message)
        result["session_id"] = session_id
        return jsonify(result)

    @app.post("/api/reset")
    def reset_session():
        payload = request.get_json(silent=True) or {}
        session_id = str(payload.get("session_id") or "").strip()
        if session_id:
            agent.dialogue.sessions.pop(session_id, None)
            agent.sessions.pop(session_id, None)
        return jsonify({"status": "ok", "session_id": session_id or None})

    @app.get("/api/health")
    def health():
        return jsonify(
            {
                "status": "ok",
                "products": len(agent.catalog.products),
                "item_types": agent.catalog.item_types,
                "model": agent.deepseek.config.model,
            }
        )

    return app


app = create_app()


def main() -> int:
    port = int(os.environ.get("SHOPPING_AGENT_WEB_PORT", "5000"))
    app.run(host="127.0.0.1", port=port, debug=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
