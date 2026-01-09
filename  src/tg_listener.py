import os
import re
import mysql.connector
from telethon import TelegramClient, events
from dotenv import load_dotenv
from risk_engine import RiskManager

# Завантажуємо змінні середовища (.env)
load_dotenv()
bot_token = os.getenv("BOT_TOKEN")
api_id = int(os.getenv("TG_API_ID"))
api_hash = os.getenv("TG_API_HASH")
my_chat_id = int(os.getenv("MY_CHAT_ID"))

# Ініціалізація клієнта Telegram
client = TelegramClient("bot_session", api_id, api_hash).start(bot_token=bot_token)

# --- БЛОК РОБОТИ З БАЗОЮ ДАНИХ ---

def get_db_connection():
    """Створює нове підключення до БД. Винесено в окрему функцію для зручності."""
    return mysql.connector.connect(
        host='localhost',
        user='root',
        password='root',
        database='crypto_bot'
    )

def register_user(user_id, username, first_name):
    """Реєструє нового користувача або ігнорує, якщо він вже є (INSERT IGNORE)."""
    connection = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        query = "INSERT IGNORE INTO users (user_id, username, first_name) VALUES (%s, %s, %s)"
        cursor.execute(query, (user_id, username, first_name))
        connection.commit()
    except mysql.connector.Error as err:
        print(f"❌ Помилка реєстрації користувача: {err}")
    finally:
        if connection and connection.is_connected():
            connection.close()



def get_admin_view():
    """Отримує список усіх користувачів та кількість їхніх сигналів за допомогою JOIN."""
    connection = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        query = """
            SELECT u.first_name, u.username, COUNT(s.id) 
            FROM users u
            LEFT JOIN signals s ON u.user_id = s.user_id
            GROUP BY u.user_id
        """
        cursor.execute(query)
        rows = cursor.fetchall()

        if not rows:
            return "📭 База користувачів порожня."

        report = "<b>👑 АДМІНІСТРАТИВНИЙ ЗВІТ</b>\n\n"
        for first_name, username, count in rows:
            user_link = f"@{username}" if username != "NoUsername" else "немає юзернейму"
            report += f"👤 <b>{first_name}</b> ({user_link})\n└ Активність: <code>{count}</code> сигналів\n"

        return report

    except mysql.connector.Error as err:
        return f"❌ Помилка SQL: {err}"
    finally:
        if connection: connection.close()


def save_signal_to_db(user_id, coin, entry, stop, take, volume, rr):
    """Зберігає сигнал у БД, обов'язково прив'язуючи його до ID користувача."""
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        insert_query = """
            INSERT INTO signals 
            (user_id, coin_name, entry_price, stop_loss, take_profit, volume, rr_ratio) 
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """
        data = (user_id, coin, entry, stop, take, volume, rr)
        cursor.execute(insert_query, data)
        connection.commit()
        print(f"✅ Сигнал по {coin} збережено для користувача {user_id}! ID: {cursor.lastrowid}")
    except mysql.connector.Error as error:
        print(f"❌ Помилка запису сигналу: {error}")
    finally:
        if cursor: cursor.close()
        if connection: connection.close()

def get_db_stats(user_id):
    """Рахує статистику ТІЛЬКИ для того, хто ввів команду (фільтр WHERE user_id)."""
    connection = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        # SQL агрегатні функції: COUNT та SUM
        query = "SELECT COUNT(*), SUM(volume) FROM signals WHERE user_id = %s"
        cursor.execute(query, (user_id,))
        res = cursor.fetchone()

        total_signals = res[0] if res[0] else 0
        total_vol = round(res[1], 2) if res[1] else 0

        return f"📊 **Твоя статистика:**\n\n✅ Всього сигналів: `{total_signals}`\n💰 Твій об'єм: `{total_vol}`"
    except mysql.connector.Error as err:
        return f"❌ Помилка БД: {err}"
    finally:
        if connection: connection.close()

def get_trade_history(user_id):
    """Виводить 5 останніх сигналів саме цього користувача."""
    connection = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        # Додали WHERE user_id = %s для приватності даних
        query = "SELECT coin_name, entry_price, volume, created_at FROM signals WHERE user_id = %s ORDER BY id DESC LIMIT 5"
        cursor.execute(query, (user_id,))
        rows = cursor.fetchall()

        if not rows:
            return "📭 У тебе ще немає збережених сигналів."

        history_message = "<b>📜 Твоя остання історія сигналів:</b>\n\n"
        for row in rows:
            history_message += f"🪙 {row[0]} | Вхід: {row[1]} | Об'єм: {row[2]}\n"
            history_message += f"⏰ {row[3].strftime('%d.%m %H:%M')}\n"
            history_message += "-------------------\n"
        return history_message
    except mysql.connector.Error as err:
        return f"❌ Помилка історії: {err}"
    finally:
        if connection: connection.close()

# --- БЛОК ПАРСИНГУ ТА ОБРОБКИ ---

def extract_prices(text):
    """Витягує ціни з тексту за допомогою регулярних виразів."""
    text = text.lower()
    patterns = {
        'entry': r"(?:вхід|buy|entry|tbx|точка входу|вход)\s*[:=-]?\s*(\d+\.?\d*)",
        'stop': r"(?:стоп|sl|stop)\s*[:=-]?\s*(\d+\.?\d*)",
        'take': r"(?:tp|тп|target|goal|ціль|тейк|цель)\s*[:=-]?\s*(\d+\.?\d*)"
    }

    e = re.search(patterns['entry'], text)
    s = re.search(patterns['stop'], text)
    t = re.search(patterns['take'], text)

    return (
        float(e.group(1)) if e else None,
        float(s.group(1)) if s else None,
        float(t.group(1)) if t else None
    )

@client.on(events.NewMessage())
async def my_event_handler(event):
    """Основний обробник усіх вхідних повідомлень."""
    sender = await event.get_sender()
    if not sender: return

    user_id = sender.id
    username = sender.username or "NoUsername"
    first_name = sender.first_name or "Unknown"

    # 1. Автоматична реєстрація користувача при будь-якому повідомленні
    register_user(user_id, username, first_name)

    # 2. Пошук криптовалютних сигналів
    text = event.raw_text
    coins = ["SOL", "DASH", "BTC", "ETH"]
    found_coin = next((c for c in coins if c in text.upper()), None)

    if found_coin:
        entry, stop, take = extract_prices(text)

        if entry and stop:
            # Розрахунок ризиків через RiskManager
            volume = RiskManager().calculate_position(entry_price=entry, stop_loss_price=stop)

            # Розрахунок R/R Ratio
            rr_ratio = "Не вказано"
            if take:
                risk = abs(entry - stop)
                reward = abs(take - entry)
                rr_ratio = f"1 : {round(reward/risk, 2)}" if risk != 0 else "0"

            # 3. Збереження в БД з прив'язкою до user_id
            save_signal_to_db(user_id, found_coin, entry, stop, take or 0, volume, rr_ratio)

            # 4. Відправка гарного звіту
            report = (
                f"📊 **НОВИЙ СИГНАЛ: {found_coin}**\n\n"
                f"✅ Вхід: `{entry}`\n🛡 Стоп: `{stop}`\n"
                f"🎯 Тейк: `{take or '---'}`\n⚖️ R/R: **{rr_ratio}**\n"
                f"💰 Об'єм: **{volume}**"
            )
            await client.send_message(event.chat_id, report)

# --- БЛОК КОМАНД БОТА ---

@client.on(events.NewMessage(pattern='/history'))
async def history_handler(event):
    sender = await event.get_sender()
    text = get_trade_history(sender.id)
    await event.respond(text, parse_mode='html')

@client.on(events.NewMessage(pattern='/stats'))
async def stats_handler(event):
    sender = await event.get_sender()
    response = get_db_stats(sender.id)
    await event.respond(response)



ADMIN_ID = my_chat_id

@client.on(events.NewMessage(pattern='/admin_view'))
async def admin_view_handler(event):
    sender = await event.get_sender()

    # Тільки ти маєш доступ до цієї команди
    if sender.id == ADMIN_ID:
        report = get_admin_view()
        await event.respond(report, parse_mode='html')
    else:
        await event.respond("⛔️ У вас немає прав доступу до цієї команди.")


async def start_listener():
    print("🛰️ Бот у багатокористувацькому режимі запущений...")
    await client.run_until_disconnected()



if __name__ == "__main__":
    print("🤖 Офіційний бот запущений і готовий до роботи!")
    client.run_until_disconnected()