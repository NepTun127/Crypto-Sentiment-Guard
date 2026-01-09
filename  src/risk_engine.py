import os
from dotenv import load_dotenv  

load_dotenv()

class RiskManager:
    def __init__(self):
        self.start_deposit = float(os.getenv("START_DEPOSIT", 100))
        self.daily_limit_percent = float(os.getenv("DAILY_LIMIT_PCT", 1.5))
        self.max_trades = int(os.getenv("MAX_TRADES", 5))
        # Рахуємо денний ліміт у доларах
        self.daily_limit_dollars = self.start_deposit * (self.daily_limit_percent / 100)
        # Рахуємо, скільки ми готові втратити в ОДНІЙ угоді: $1.5 / 5 = $0.3
        self.risk_per_trade = self.daily_limit_dollars / self.max_trades

    def can_we_trade(self, current_day_loss, trades_today):

        # Якщо кількість сьогоднішніх угод вже 5 або більше — торгівля заборонена
        if trades_today >= self.max_trades:
            print(f"🛑 Ліміт угод ({self.max_trades}) вичерпано.")
            return False

        # Якщо сумарний збиток за сьогодні вже досяг $1.5 — торгівля заборонена
        if current_day_loss >= self.daily_limit_dollars:
            print(f"🛑 Денний збиток (${current_day_loss}) досяг ліміту {self.daily_limit_percent}%.")
            return False

        # Якщо ліміти не порушені, повертаємо True (торгувати можна)
        return True

    def calculate_position(self, entry_price, stop_loss_price):
        price_diff_percent = abs(entry_price - stop_loss_price) / entry_price

        # Захист від помилки (якщо ціна входу дорівнює ціні стопу, не ділимо на нуль)
        if price_diff_percent == 0:
            return 0

        position_size = self.risk_per_trade / price_diff_percent

        return round(position_size, 2)

print(RiskManager().calculate_position(100, 95))