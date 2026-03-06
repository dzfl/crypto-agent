from .base import ExchangeClient

TRADE_FEE = 0.001  # 手数料 0.1%


class SimulatorClient(ExchangeClient):

    def __init__(self, initial_usdt: float):
        self.usdt = initial_usdt
        self.btc = 0.0
        self._current_price = 0.0

    def set_price(self, price: float):
        self._current_price = price

    def get_ticker(self, symbol="BTCUSDT"):
        return {"price": self._current_price}

    def get_balance(self):
        return {"usdt": self.usdt, "btc": self.btc,
                "total_usdt": self.usdt + self.btc * self._current_price}

    def buy_market(self, symbol: str, amount_usdt: float):
        # ハードガード：保有USDT以上は使えない
        amount_usdt = min(amount_usdt, self.usdt)
        if amount_usdt <= 0 or self._current_price <= 0:
            return {"status": "skipped", "reason": "残高不足または価格未取得"}
        fee = amount_usdt * TRADE_FEE
        btc_bought = (amount_usdt - fee) / self._current_price
        self.usdt -= amount_usdt
        self.btc += btc_bought
        return {"status": "filled", "action": "BUY", "price": self._current_price,
                "amount_usdt": amount_usdt, "amount_btc": btc_bought, "fee_usdt": fee}

    def sell_market(self, symbol: str, amount_btc: float):
        # ハードガード：保有BTC以上は売れない
        amount_btc = min(amount_btc, self.btc)
        if amount_btc <= 0 or self._current_price <= 0:
            return {"status": "skipped", "reason": "残高不足または価格未取得"}
        gross_usdt = amount_btc * self._current_price
        fee = gross_usdt * TRADE_FEE
        net_usdt = gross_usdt - fee
        self.btc -= amount_btc
        self.usdt += net_usdt
        return {"status": "filled", "action": "SELL", "price": self._current_price,
                "amount_btc": amount_btc, "amount_usdt": net_usdt, "fee_usdt": fee}

    def check_stop_loss(self, entry_price: float, stop_loss_pct: float) -> bool:
        if self.btc <= 0 or entry_price <= 0:
            return False
        return (self._current_price - entry_price) / entry_price <= -abs(stop_loss_pct)
