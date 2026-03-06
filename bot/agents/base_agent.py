"""
BaseAgent - 全エージェント共通の基底クラス
LLMクライアントと persona.md の読み込みのみを担当する。
取引・感情・スケジュール等は各サブクラスで実装する。
"""

import os
from pathlib import Path
from llm.ollama_client import OllamaClient


class BaseAgent:

    def __init__(self, agent_id: str):
        self.agent_id = agent_id
        self.llm = OllamaClient(
            host=os.getenv("OLLAMA_HOST", "http://192.168.100.13:11434"),
            model=os.getenv("OLLAMA_MODEL", "qwen3.5:9b"),
        )

    def load_persona(self) -> str:
        """毎サイクル読み込む（キャッシュしない）。オーナーの編集が次サイクルで反映される。"""
        path = Path(f"/app/vault/agents/{self.agent_id}/persona.md")
        return path.read_text(encoding="utf-8") if path.exists() else ""
