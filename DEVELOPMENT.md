# Cómo está hecho este proyecto

Este documento explica las decisiones de diseño y el porqué de cada pieza,
para que entiendas el proyecto más allá de "es un script de Python con
SQLite". Está pensado para alguien con conocimientos de programación pero
sin experiencia previa en scraping.

## 1. El objetivo en una frase

Cada día, un script:
1. Visita páginas de producto de PcComponentes.
2. Extrae el precio actual.
3. Lo guarda en una base de datos local (histórico).
4. Compara el precio de hoy con el histórico.
5. Si es una "oferta guapa", manda un mensaje de Telegram.

Es un **pipeline lineal**: scrape → guardar → comparar → notificar. Cada
paso está en su propio fichero para poder cambiarlo sin tocar los demás.

## 2. Por qué cada fichero existe

```
main.py      -> el "director de orquesta": llama a los demás en orden
scraper.py   -> sabe sacar un precio de una URL (y SOLO eso)
db.py        -> sabe leer/escribir en SQLite (y SOLO eso)
notifier.py  -> sabe mandar un mensaje de Telegram (y SOLO eso)
config.json  -> datos que cambian (productos, umbrales) — NO van en código
.env         -> secretos (token de Telegram) — NUNCA van en código ni en git
```

Esta separación se llama a veces "separación de responsabilidades": si
mañana quisieras notificar por email en vez de Telegram, solo tocarías
`notifier.py`. Si PcComponentes cambia su web, solo tocarías `scraper.py`.

## 3. La parte más interesante: el scraper

### 3.1 El primer plan no funcionó (y eso está bien)

Originalmente la idea era usar **idealo.es**, porque agrega precios de
varias tiendas y tiene gráficas de histórico ya hechas — nos ahorraría
trabajo. Pero al probarlo:

```bash
curl -A "Mozilla/5.0 ..." https://www.idealo.es/precios/...
# -> HTTP 503, página anti-bot
```

idealo (y muchas tiendas grandes) usan sistemas anti-bot (Akamai,
Cloudflare, DataDome...) que detectan tráfico automatizado y lo bloquean,
incluso simulando un navegador completo. Probé también con un navegador
headless real (Playwright + Chromium) y seguía dando 503.

**Lección**: antes de construir nada, hay que comprobar que la fuente de
datos es accesible. Si hubiera diseñado todo el proyecto alrededor de
idealo y lo hubiera probado al final, habría sido tiempo tirado.

### 3.2 Por qué PcComponentes sí funciona

PcComponentes es una **SPA (Single Page Application)** hecha en React. Eso
significa que si haces un `curl` o `requests.get()` normal, recibes un HTML
casi vacío — el contenido real lo "pinta" JavaScript en el navegador
*después* de cargar la página.

Por eso `scraper.py` usa **Playwright**: abre un Chromium real (sin
interfaz gráfica, "headless"), carga la página, espera unos segundos a que
el JavaScript termine de renderizar, y *entonces* lee el HTML resultante.

```python
page.goto(url, wait_until="domcontentloaded")
page.wait_for_timeout(4000)  # dar tiempo a que React pinte el precio
```

### 3.3 Cómo se localiza el precio en el HTML

Inspeccionando la página (con el propio Playwright, viendo el HTML
renderizado) encontré que PcComponentes marca el precio con un atributo
`data-e2e="price-card"`:

```html
<span class="sale-XXXX priceBase-YYYY" data-e2e="price-card">169,99€</span>
```

El `XXXX`/`YYYY` son clases CSS generadas automáticamente (CSS Modules) y
cambian cada vez que PcComponentes despliega una nueva versión de su web —
**no son fiables**. Pero `data-e2e="price-card"` es un atributo que suelen
usar para tests automatizados internos (e2e = "end to end"), y es mucho más
estable.

Dentro de la página hay *varios* `price-card` (productos relacionados,
recomendaciones...). El que tiene la clase que empieza por `sale-` es el
precio del producto principal con descuento. Si no hay descuento, se usa
el primero de la lista.

```python
element = page.query_selector('[data-e2e="price-card"][class*="sale"]')
if element is None:
    element = page.query_selector('[data-e2e="price-card"]')
```

Esto es **scraping por selector CSS**: en vez de procesar todo el texto de
la página, le pides al navegador "dame el elemento que cumple esta regla".

### 3.4 Limpiar el texto del precio

El navegador devuelve texto como `"169,99€"`. Hay que convertirlo a un
`float` de Python (`169.99`). Para eso hay una expresión regular
(`PRICE_RE`) que:
1. Encuentra el patrón numérico (acepta tanto `1.234,56` como `169,99`).
2. Quita los puntos de miles (`.` → nada).
3. Cambia la coma decimal por punto (`,` → `.`).
4. Convierte a `float`.

### 3.5 Productos sin stock

Si un producto no tiene precio visible (está agotado), `fetch_price()`
devuelve `None`. `main.py` lo detecta y simplemente lo registra en consola
sin guardar nada ni romper la ejecución del resto de productos — un fallo
en un producto no debe tumbar todo el script.

## 4. La base de datos (SQLite)

SQLite es una base de datos que vive en **un solo fichero**
(`data/prices.db`), sin necesidad de instalar ni arrancar un servidor.
Perfecta para un script local que corre una vez al día.

Hay dos tablas:

```sql
price_history (id, product_name, price, store, url, fetched_at)
alerts        (product_name, price, alerted_at)
```

- `price_history`: una fila por cada vez que el script comprueba un
  producto. Con esto construimos nuestro propio histórico día a día —
  no dependemos de que ninguna web nos dé un gráfico de precios.
- `alerts`: guarda el último precio por el que ya avisamos de cada
  producto. Esto es clave para el siguiente punto.

`db.py` solo expone funciones pequeñas (`insert_snapshot`,
`get_min_price`, `get_avg_price`, `get_last_alert_price`,
`record_alert`) — `main.py` no escribe SQL directamente, así si algún día
cambias SQLite por otra cosa, solo tocas `db.py`.

## 5. La lógica de "oferta guapa" (y un bug que evité)

Pediste dos criterios:
- el precio está cerca del **mínimo histórico** (≤ 2% por encima), o
- el precio cae ≥10% respecto a la **media de los últimos 30 días**.

### El bug que casi se cuela

Imagina que el precio nunca cambia, por ejemplo siempre 169,99€:

- Día 1: no hay histórico todavía → no se compara con nada.
- Día 2: el mínimo histórico (de día 1) es 169,99€. El precio de hoy
  (169,99€) es "≤ mínimo + 2%" → **se cumple la condición de oferta**.
- Día 3: igual. Día 4: igual. ...

Resultado: **una notificación todos los días para siempre**, aunque el
precio no haya cambiado nunca. Técnicamente "es el mínimo histórico", pero
no es información útil ni una "oferta" real.

### La solución: tabla `alerts`

Antes de notificar, comprobamos `get_last_alert_price()`: el precio por el
que avisamos la última vez. Solo enviamos un nuevo aviso si el precio
**ha bajado más** que esa última alerta:

```python
last_alert_price = db.get_last_alert_price(conn, name)
if last_alert_price is not None and price >= last_alert_price:
    return  # ya avisamos de un precio igual o mejor, no repetir
```

Así:
- Día 2 (169,99€, primera vez que cumple condición): avisa, guarda 169,99
  en `alerts`.
- Día 3 (169,99€ otra vez): NO avisa (no ha bajado más).
- Día 10 (160€, bajada real): SÍ avisa, porque 160 < 169,99. Actualiza
  `alerts` a 160.

Es la diferencia entre "te aviso cuando hay algo nuevo que contarte" y
"te recuerdo cada día lo mismo".

## 6. Telegram: cómo llega el mensaje

`notifier.py` usa la **API HTTP de Telegram Bot** — no hay librería
especial, es una petición `POST` normal:

```python
requests.post(
    f"https://api.telegram.org/bot{token}/sendMessage",
    data={"chat_id": chat_id, "text": text, "parse_mode": "HTML"},
)
```

Dos datos hacen falta:
- **`token`**: identifica *tu bot* (lo da @BotFather al crearlo).
- **`chat_id`**: identifica *la conversación* donde mandar el mensaje (tu
  chat privado con el bot). Se obtiene llamando a `getUpdates` después de
  escribirle algo al bot — Telegram te devuelve el `chat.id` del mensaje
  que le mandaste.

Ambos viven en `.env` (no en el código) y se cargan con `python-dotenv`
(`load_dotenv()`), que simplemente lee el fichero `.env` y los mete como
variables de entorno (`os.environ[...]`). Esto evita que el token quede
escrito en el código fuente (y por tanto en git, si algún día subes esto a
GitHub — por eso `.env` está en `.gitignore`).

## 7. `main.py`: el flujo completo

```python
for producto in config["products"]:
    resultado = fetch_price(producto["url"])      # scraper.py
    if resultado is None:
        log "sin stock"; continue

    min_hist = db.get_min_price(...)              # antes de insertar
    avg_recent = db.get_avg_price(...)
    db.insert_snapshot(...)                        # ahora sí, guardamos hoy

    if (precio cerca del mínimo) or (caída vs media):
        if no hemos avisado ya de un precio igual o mejor:
            enviar Telegram
            db.record_alert(...)
```

Detalle importante: `get_min_price`/`get_avg_price` se llaman **antes** de
`insert_snapshot`. Si lo hiciéramos al revés, el precio de hoy ya estaría
incluido en su propio histórico, y "comparar con el mínimo histórico"
perdería sentido (el precio de hoy siempre sería ≥ el mínimo que lo
incluye a él mismo).

También hay un `time.sleep(8)` entre productos — para no lanzar 4
peticiones seguidas a PcComponentes desde el mismo proceso, lo que en mis
pruebas provocaba bloqueos temporales (HTTP 403) a partir de la segunda
petición.

## 8. Cómo verifiqué que funcionaba

1. Probé el scraper contra varias URLs candidatas con un script temporal
   (`test_scrape.py`, luego borrado) hasta confirmar el selector correcto.
2. Ejecuté `python main.py` dos veces seguidas y comprobé con consultas
   SQL directas que `price_history` tenía las filas esperadas.
3. Verifiqué que la segunda ejecución detectaba correctamente "precio =
   mínimo histórico" (porque solo había un día de datos) e intentaba
   avisar.
4. Configuré `.env` con tu token/chat_id real y mandé un mensaje de prueba
   con `send_telegram_message(...)` directamente desde una consola Python,
   sin pasar por todo `main.py`, para aislar el problema si algo fallaba.

## 9. Ideas si quieres seguir trasteando

- **Más tiendas**: añadir un `if "fnac.es" in url: ...` en `scraper.py`
  con su propio selector, y usar esa URL en `config.json`.
- **Gráficas**: con los datos de `price_history` podrías generar un PNG
  con `matplotlib` y mandarlo por Telegram junto al mensaje.
- **Tests**: ahora mismo no hay tests automáticos. Lo más fácil de testear
  sin red sería `_parse_price()` en `scraper.py` (es una función pura,
  texto → número) y la lógica de umbrales de `main.py`.
