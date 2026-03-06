class ExchangeClient:
    def get_ticker(self, symbol: str) -> dict:
        raise NotImplementedError
    def get_balance(self) -> dict:
        raise NotImplementedError
    def buy_market(self, symbol: str, amount_quote: float) -> dict:
        raise NotImplementedError
    def sell_market(self, symbol: str, amount_base: float) -> dict:
        raise NotImplementedError
