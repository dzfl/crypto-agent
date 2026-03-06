import json
import re
import requests
from .base import LLMClient


class OllamaClient(LLMClient):

    def __init__(self, host: str, model: str):
        self.host = host.rstrip("/")
        self.model = model

    def generate(self, prompt: str, system: str = "") -> str:
        payload = {"model": self.model, "prompt": prompt, "stream": False}
        if system:
            payload["system"] = system
        try:
            resp = requests.post(f"{self.host}/api/generate", json=payload, timeout=300)
            resp.raise_for_status()
            return self._clean(resp.json().get("response", ""))
        except requests.exceptions.Timeout:
            raise RuntimeError("Ollama タイムアウト（300秒）")
        except requests.exceptions.ConnectionError:
            raise RuntimeError(f"Ollama に接続できません: {self.host}")

    def _clean(self, text: str) -> str:
        """qwen3のthinkingタグを除去する"""
        return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()

    def extract_json(self, text: str) -> dict:
        cleaned = self._clean(text)
        # \{.*\} 貢欲マッチで最外層の { 〜 } 全体を取る。
        # 非貢欲（.*?\}）は最初の } で打ち切るため壊れた JSON になる。
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if not match:
            raise ValueError(f"JSONが見つかりませんでした: {cleaned[:200]}")
        return json.loads(match.group())
