# qBit-Telegram Dashboard Bot

Un bot de Telegram completo y robusto que crea un panel de control interactivo para monitorizar y gestionar tu cliente qBittorrent. Ofrece una visión detallada en tiempo real, acciones rápidas y la capacidad de añadir descargas directamente desde Telegram.

Usarlo junto a https://github.com/jepdelpuru/Qbittrackerscan con cron

## ✨ Características Principales

Este bot transforma la gestión de tu cliente qBittorrent en una experiencia fluida y móvil.

* **📊 Panel de Control Interactivo:** Una única vista principal que se actualiza automáticamente con información crucial:
    * Velocidades de subida y bajada en tiempo real.
    * Barras de progreso visuales y coloreadas para el uso del ancho de banda.
    * Contadores detallados de torrents por estado (Descargando, Subiendo, Pausado, Estancado, etc.).
    * Ratio global, espacio libre en disco y estado de la conexión.
    * Resúmenes de **Etiquetas** y **Trackers Privados** activos, decorados con emojis personalizables.

* **⚙️ Gestión Completa de Torrents:**
    * **Lista de Torrents Activos:** Navega por tus descargas y subidas directamente desde el panel.
    * **Vista de Detalle:** Selecciona cualquier torrent para ver información ampliada (tamaño, progreso, ETA, ratio, peers/semillas).
    * **Acciones por Torrent:** Pausa, reanuda, cambia la categoría o elimina torrents (con un diálogo de confirmación para borrar archivos) desde la vista de detalle.

* **⚡ Acciones Globales:**
    * Pausa todas las descargas activas con un solo botón.
    * Reanuda todos los torrents pausados.

* **📥 Añadir Descargas Fácilmente:**
    * Añade nuevas descargas simplemente enviando un **archivo `.torrent`** o un **enlace `magnet:`** al chat del bot. El bot procesará la solicitud, eliminará tu mensaje y te enviará una breve confirmación.

* **📈 Vistas Adicionales:**
    * **Resumen de Trackers:** Una página dedicada a estadísticas de tus trackers privados, mostrando datos subidos/descargados y ratio por tracker.
    * **Últimos Completados:** Una lista de los últimos 20 torrents que han finalizado su descarga, ordenados por fecha.

* **🧠 Inteligencia y Resiliencia:**
    * **Persistencia de Estado:** El bot guarda el estado del panel en un archivo `json`. Si se reinicia, tomará el control del panel anterior sin necesidad de crear uno nuevo.
    * **Gestión de Conexión:** Si pierde la conexión con qBittorrent, el panel lo indicará y el bot intentará reconectar automáticamente en segundo plano.

* **🎨 Altamente Personalizable:**
    * Define tus propios **dominios de trackers privados** para la lógica de estadísticas.
    * Asigna **emojis únicos** a cada tracker (público o privado) para una identificación visual rápida.

## 🚀 Puesta en Marcha

Sigue estos pasos para configurar y lanzar tu propio bot.

### 1. Prerrequisitos

* **Python 3.8** o superior.
* Un cliente **qBittorrent** en funcionamiento (local o en un servidor).
* La **Web UI de qBittorrent** debe estar activada. Puedes hacerlo en `Opciones -> Web UI`.
* Un **bot de Telegram**. Si no tienes uno, créalo hablando con [@BotFather](https://t.me/BotFather) y guarda el **token de la API**.
* Tu **ID de Chat de Telegram**. Puedes obtenerlo hablando con [@userinfobot](https://t.me/userinfobot).

### 2. Instalación

1.  **Clona el repositorio:**
    ```bash
    git clone [https://github.com/tu-usuario/tu-repositorio.git](https://github.com/tu-usuario/tu-repositorio.git)
    cd tu-repositorio
    ```

2.  **Crea un entorno virtual (recomendado):**
    ```bash
    python -m venv venv
    source venv/bin/activate  # En Windows: venv\Scripts\activate
    ```

3.  **Instala las dependencias:**
    Crea un archivo llamado `requirements.txt` con el siguiente contenido:
    ```
    python-telegram-bot[ext]
    qbittorrent-api
    ```
    Y luego instálalo:
    ```bash
    pip install -r requirements.txt
    ```

### 3. Configuración

Abre el archivo `qbitmonitorBotonesND.py` y edita la sección de `CONFIGURACIÓN` con tus propios datos.

```python
# --- CONFIGURACIÓN ---
# Rellena con tus datos
QBIT_HOST = "192.168.0.160"  # La IP de tu servidor qBittorrent
QBIT_PORT = 6363             # El puerto de la Web UI de qBittorrent
QBIT_USER = "tu_usuario"     # Tu usuario de la Web UI (si tienes)
QBIT_PASS = "tu_contraseña"  # Tu contraseña de la Web UI (si tienes)
MAX_SPEED_BPS = 125_000_000  # Opcional: ajusta a tu velocidad máxima de internet en Bytes/s

TELEGRAM_TOKEN = "xxxxxxxxxo"   # El token de tu bot obtenido de @BotFather
TELEGRAM_CHAT_ID = "xxxxxxxxxxx" # Tu ID de chat personal
