# Tracker de precios de ereaders

Comprueba diariamente el precio de varios ereaders en PcComponentes, guarda
un histórico en SQLite y avisa por Telegram cuando el precio está cerca de su
mínimo histórico o cae significativamente respecto a la media reciente.

## 1. Instalación

```bash
python -m pip install -r requirements.txt
python -m playwright install chromium
```

## 2. Configurar el bot de Telegram

1. Habla con [@BotFather](https://t.me/BotFather) en Telegram y crea un bot
   con `/newbot`. Te dará un **token** (algo como `123456:ABC-DEF...`).
2. Envía cualquier mensaje a tu nuevo bot (búscalo por su username y escríbele
   "hola").
3. Abre en el navegador:
   `https://api.telegram.org/bot<TU_TOKEN>/getUpdates`
   y busca el campo `"chat":{"id": ...}` — ese número es tu **chat_id**.
4. Copia `.env.example` a `.env` y rellena:

```
TELEGRAM_BOT_TOKEN=tu_token
TELEGRAM_CHAT_ID=tu_chat_id
```

## 3. Probar manualmente

```bash
python main.py
```

Debería imprimir el precio actual de cada producto. La primera vez no enviará
ninguna alerta (no hay histórico todavía). A partir de la segunda ejecución
ya compara con el histórico guardado en `data/prices.db`.

## 4. Configurar productos y umbrales

Edita `config.json`:

- `products`: lista de `{"name": ..., "url": ...}`. La URL debe ser una
  página de producto de **PcComponentes** (es la tienda que scrapea
  `scraper.py`). Para añadir un producto nuevo, busca el modelo en
  pccomponentes.com y copia la URL de su página.
- `thresholds`:
  - `near_min_pct`: avisa si el precio está como mucho un X% por encima del
    mínimo histórico (0.02 = 2%).
  - `drop_vs_avg_pct`: avisa si el precio cae al menos un X% por debajo de la
    media de los últimos `avg_window_days` días (0.10 = 10%).
  - `avg_window_days`: ventana en días para calcular esa media.

Si un producto está sin stock, el script lo indicará en consola y no
guardará precio ese día (no rompe la ejecución del resto).

## 5. Programar la ejecución diaria (Tarea Programada de Windows)

1. Abre el "Programador de tareas" de Windows.
2. Crear tarea básica → nombre, ej. "Ereader price tracker".
3. Desencadenador: Diariamente, a la hora que prefieras.
4. Acción: "Iniciar un programa" → selecciona `run_tracker.bat` (en esta
   carpeta).
5. Guarda. Los logs de cada ejecución se añaden a `tracker.log`.

## Estructura

- `main.py` – orquesta todo: scrapea, guarda en SQLite, compara y notifica.
- `scraper.py` – obtiene el precio actual desde una página de PcComponentes.
- `db.py` – histórico de precios en `data/prices.db`.
- `notifier.py` – envía mensajes por Telegram.
- `config.json` – productos a trackear y umbrales de "oferta".
