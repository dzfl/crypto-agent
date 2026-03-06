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

        # Markdown コードブロックを除去（```json ... ``` や ``` ... ```）
        cleaned = re.sub(r"```(?:json)?\s*", "", cleaned).strip()

        # 最外層の { 〜 } を貪欲マッチで取得
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if not match:
            raise ValueError(f"JSONが見つかりませんでした: {cleaned[:200]}")

        raw_json = match.group()

        # 試行1: そのままパース
        try:
            return json.loads(raw_json)
        except json.JSONDecodeError:
            pass

        # 試行2: 文字列内の改行・タブを除去してパース
        # （LLMがフィールド値内で改行を入れるケース対策）
        try:
            sanitized = re.sub(r'(?<=: ")[^"]*(?=")', 
                               lambda m: m.group().replace('\n', ' ').replace('\r', ' ').replace('\t', ' '),
                               raw_json)
            return json.loads(sanitized)
        except json.JSONDecodeError:
            pass

        # 試行3: 各フィールド値を単純化して必須キーだけ抽出
        result = {}
        for key in ("action", "confidence", "reason", "risk_level", "comment", "emotion_note"):
            m = re.search(rf'"{key}"\s*:\s*"([^"]*)"', raw_json)
            if m:
                result[key] = m.group(1)
            else:
                # 数値フィールド（confidence）
                m = re.search(rf'"{key}"\s*:\s*([0-9.]+)', raw_json)
                if m:
                    result[key] = float(m.group(1))
        if "action" in result:
            return result

        raise ValueError(f"JSON解析失敗: {raw_json[:200]}")
