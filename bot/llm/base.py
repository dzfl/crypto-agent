class LLMClient:
    def generate(self, prompt: str, system: str = "") -> str:
        raise NotImplementedError
