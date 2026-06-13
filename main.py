import json
import time
from pathlib import Path

from dotenv import load_dotenv

import db
from notifier import send_telegram_message
from scraper import fetch_price

CONFIG_PATH = Path(__file__).parent / "config.json"
DELAY_BETWEEN_PRODUCTS = 8  # seconds, to avoid hammering the store


def load_config():
    with open(CONFIG_PATH, encoding="utf-8") as f:
        return json.load(f)


def check_product(conn, product, thresholds):
    name = product["name"]
    url = product["url"]

    result = fetch_price(url)
    if result is None:
        print(f"[{name}] no se pudo obtener el precio (¿sin stock?)")
        return

    price = result["price"]
    store = result["store"]

    min_price = db.get_min_price(conn, name)
    avg_price = db.get_avg_price(conn, name, thresholds["avg_window_days"])

    db.insert_snapshot(conn, name, price, store, url)
    print(f"[{name}] precio actual: {price:.2f} EUR ({store})")

    if min_price is None:
        # First time we see this product, nothing to compare against yet.
        return

    near_min = price <= min_price * (1 + thresholds["near_min_pct"])
    drop_vs_avg = (
        avg_price is not None
        and price <= avg_price * (1 - thresholds["drop_vs_avg_pct"])
    )

    if not (near_min or drop_vs_avg):
        return

    # Avoid re-notifying every day for the same price: only alert again if
    # the price has dropped further than the last time we alerted.
    last_alert_price = db.get_last_alert_price(conn, name)
    if last_alert_price is not None and price >= last_alert_price:
        return

    lines = [f"\U0001F4D6 Oferta en {name}", f"Precio actual: {price:.2f} EUR"]
    if near_min:
        lines.append(f"Es igual o casi el mínimo histórico ({min_price:.2f} EUR)")
    if drop_vs_avg:
        lines.append(f"Cae un {thresholds['drop_vs_avg_pct'] * 100:.0f}%+ respecto a la media reciente ({avg_price:.2f} EUR)")
    lines.append(url)
    send_telegram_message("\n".join(lines))
    db.record_alert(conn, name, price)
    print(f"[{name}] ¡Oferta detectada! Notificación enviada.")


def main():
    load_dotenv()
    config = load_config()
    conn = db.get_connection()

    for i, product in enumerate(config["products"]):
        if i > 0:
            time.sleep(DELAY_BETWEEN_PRODUCTS)
        try:
            check_product(conn, product, config["thresholds"])
        except Exception as e:
            print(f"[{product['name']}] error: {e}")

    conn.close()


if __name__ == "__main__":
    main()
