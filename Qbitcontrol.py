import time
import logging
import json
import math
from pathlib import Path
import html
from datetime import datetime
import os
import asyncio
import functools

# Importar librerías necesarias
import qbittorrentapi
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, Bot
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes, MessageHandler, filters
from telegram.error import BadRequest
import urllib.parse
from qbittorrentapi.exceptions import APIConnectionError, NotFound404Error

# --- CONFIGURACIÓN ---
# Rellena con tus datos
QBIT_HOST = "192.168.0.160"  # o la IP de tu servidor qBittorrent
QBIT_PORT = 6363
QBIT_USER = None      # tu usuario de la Web UI
QBIT_PASS = None # tu contraseña de la Web UI
MAX_SPEED_BPS = 125_000_000  # 1000 Mbps son 125,000,000 Bytes/s


TELEGRAM_TOKEN = "xxxxxxxxxo" # Token de tu bot obtenido de @BotFather
TELEGRAM_CHAT_ID = "xxxxxxxxxxx"         # Tu ID de chat personal


# --- COMENTARIO AÑADIDO ---
# Esta lista actúa como un FILTRO LÓGICO.
# Su única función es identificar qué dominios pertenecen a trackers privados.
# El script la usa para decidir qué trackers deben aparecer en secciones
# específicas como "Trackers Activos" o en el resumen de estadísticas.
PRIVATE_TRACKER_DOMAINS = [
    "xxxxxx.li", "xxxxxx.org", "xxxxxxx.club", "xxxxxxx.li",
    "xxxxxxxx.cx", "xxxxxxxx.com", "tracker.xxxxxxx.org",
    "xxxxxxxx.eu", "ssl.xxxxxxx.com"
]

# --- COMENTARIO AÑADIDO ---
# Este diccionario es un MAPA VISUAL (o "pincel decorativo").
# Su función es asociar un dominio de tracker (sea público o privado) con un emoji.
# Se usa para decorar la interfaz, mostrando un icono reconocible al lado del
# nombre de un torrent o de una etiqueta para hacerlo más intuitivo.
TRACKER_EMOTICONS = {
    # --- Trackers Privados y Semi-Privados (de tu lista) ---
    "xxxxxxx.org": "🌀",  # Privado
    "xxxxxxx.cx": "🎯",  # Privado
    "hd-olimpo.club": "🏛️", # Privado
    "xxxxxxx.it": "🫏",     # Privado
    "xxxxxxx.eu": "🍆",      # Privado (Adulto)
    "tracker.xxxxxxx.org": "😈", # Privado (Adulto)
    "ssl.xxxxxxx.com": "🍑",  # Semi-Privado (Adulto)
    "xxxxxx.org": "🪙",        # Semi-Privado

    # --- Trackers que ya tenías (y no estaban en la nueva lista) ---
    "xxxxxx.li": "⚡️",
    "xxxxxxx.li": "🌍",
    "xxxxx.com": "🛡️",

    # --- Trackers Públicos en Español ---
    "divxtotal.in": "🇪🇸",
    "elitetorrent.li": "🇪🇸",
    "epublibre.org": "📚",
    "frozen-layer.com": "❄️",
    "gamestorrents.fm": "🎮",
    "moviesdvdr.co": "📀",
    "opensharing.org": "👐",
    "rintor.net": "🌐",
    "wolfmax4k.org": "🐺",

    # --- Trackers Públicos Generales ---
    "1337x.to": "🏴‍☠️",
    "bitru.org": "🇷🇺",
    "bitsearch.to": "🔎",
    "rapidzona.org": "⏩",
    "torrent-pirat.com": "🦜",
    "traht.org": "🇷🇺",

    # --- Trackers Públicos (Contenido Adulto) ---
    "myporn.club": "🔞",
    "onejav.com": "🇯🇵",
    "pornotorrent.eu": "🌶️",
    "pornrips.to": "💦",
    "sexy-pics.org": "📸",
    "sosulki.info": "🍭",
    "sukebei.nyaa.si": "😼",
    "xxxclub.to": "♣️",
    "xxxtor.com": "💋"
}
# --- VARIABLES GLOBALES Y GESTOR DE VISTAS ---
logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)

STATE_FILE = Path("qbit_dashboard_state.json")

# Gestor de estado para el dashboard único
view_manager = {
    "message_id": None,
    "chat_id": None,
    "current_view": "main",
    "active_hash": None,
    "last_content": "",
    "connection_lost": False
}

def load_state():
    global view_manager
    if STATE_FILE.exists():
        with open(STATE_FILE, 'r') as f:
            try:
                data = json.load(f)
                view_manager.update(data)
                # Forzamos la vista principal al reiniciar, por si se quedó en un submenú
                view_manager["current_view"] = "main"
                logger.info(f"Estado del dashboard cargado. Message ID: {view_manager.get('message_id')}")
            except json.JSONDecodeError:
                logger.error("No se pudo decodificar el archivo de estado. Empezando de cero.")
                pass

def save_state():
    with open(STATE_FILE, 'w') as f:
        json.dump(view_manager, f, indent=4)

# --- FUNCIONES DE UTILIDAD (sin cambios significativos) ---
def format_bytes(size_bytes):
    if size_bytes == 0: return "0B"
    size_name = ("B", "KB", "MB", "GB", "TB")
    i = int(math.log(abs(size_bytes), 1024)) if size_bytes > 0 else 0
    p = 1024 ** i
    s = round(size_bytes / p, 2)
    return f"{s} {size_name[i]}"

def format_eta(eta_seconds):
    if eta_seconds > 8640000: return "∞"
    m, s = divmod(eta_seconds, 60)
    h, m = divmod(m, 60)
    d, h = divmod(h, 24)
    if d > 0: return f"{d}d {h}h"
    if h > 0: return f"{h}h {m}m"
    return f"{m}m {s}s"

def create_progress_bar(progress):
    filled_blocks = int(round(float(progress) * 15))
    return "🟦" * filled_blocks + "⬜️" * (15 - filled_blocks)

def generate_speed_bar(current_speed_bytes, max_speed_bytes):
    """
    Genera una barra de progreso para la velocidad que cambia de color.
    """
    if max_speed_bytes == 0:
        return "⬜️" * 12  # Barra de 12 bloques
    
    # Asegura que el progreso no supere el 100%
    progress = min(current_speed_bytes / max_speed_bytes, 1.0)
    
    # --- Lógica de selección de color ---
    if progress > 0.66:
        fill_char = "🟥"  # Rojo para velocidad alta
    elif progress > 0.33:
        fill_char = "🟨"  # Amarillo para velocidad media
    else:
        fill_char = "🟦"  # Azul para velocidad baja
    
    # Si no hay progreso, no mostramos ningún bloque de color
    if progress == 0:
        fill_char = "⬜️"

    filled_blocks = int(round(progress * 12))
    
    # Evita que un bloque azul aparezca con 0% de uso por el redondeo
    if current_speed_bytes > 0 and filled_blocks == 0:
        filled_blocks = 1

    return fill_char * filled_blocks + "⬜️" * (12 - filled_blocks)

async def restart_qnap_service():
    """Se conecta al QNAP por SSH y ejecuta el comando de reinicio."""
    loop = asyncio.get_running_loop()
    try:
        def ssh_command():
            client = paramiko.SSHClient()
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            client.connect(QNAP_HOST, port=QNAP_PORT, username=QNAP_USER, password=QNAP_PASS, timeout=15)
            stdin, stdout, stderr = client.exec_command(QNAP_COMMAND)
            exit_status = stdout.channel.recv_exit_status()
            client.close()
            logger.info(f"Comando de reinicio enviado a {QNAP_HOST}. Código de salida: {exit_status}")
            return True, "Comando enviado con éxito."
        
        success, message = await loop.run_in_executor(None, ssh_command)
        return success, message

    except Exception as e:
        logger.error(f"Fallo crítico en la conexión SSH o ejecución de comando: {e}", exc_info=True)
        return False, str(e)


# --- GENERADORES DE VISTAS PARA EL DASHBOARD ---

def get_status_emoji(torrent_state):
    return {
        "downloading": "📥", "pausedDL": "⏸️", "stalledDL": "స్త", "forcedDL": "🔥",
        "uploading": "✅", "pausedUP": "✅", "completed": "✅",
        "checkingDL": "🔄", "checkingUP": "🔄", "error": "❌",
        "stoppedDL": "⏸️", "stoppedUP": "✅", "moving": "🚚" # AÑADIDOS
    }.get(torrent_state, "❓")

def get_tracker_emoticon_for_torrent(torrent, tracker_map):
    """
    Busca en los trackers de un torrent si alguno coincide con nuestro mapa de emoticonos.
    Devuelve el primer emoticono que encuentra, o None si no hay coincidencias.
    """
    for tracker in torrent.trackers:
        try:
            domain = urllib.parse.urlparse(tracker['url']).netloc.split(':')[0]
            if domain in tracker_map:
                return tracker_map[domain]
        except Exception:
            continue
    return None

async def generate_main_view(qbt_client: qbittorrentapi.Client):
    """
    Genera el texto y los botones para la vista principal del dashboard.
    Versión con diseño reestructurado y trackers activos.
    """
    PAGE_SIZE = 15
    main_data = qbt_client.sync_maindata()
    torrents = qbt_client.torrents_info(sort='added_on', reverse=True)

    # --- Lógica de contadores (la que ya funciona bien) ---
    states = {'downloading': 0, 'seeding': 0, 'paused': 0, 'stalled': 0, 'checking': 0, 'error': 0, 'moving': 0}
    active_seeding_count = 0
    all_torrents = qbt_client.torrents_info(status_filter='all')
    for t in all_torrents:
        # Primero, contamos si hay subida activa, sin importar el estado
        if t.upspeed > 0:
            active_seeding_count += 1

        # Segundo, clasificamos el estado para los contadores del panel
        if 'paused' in t.state or 'stopped' in t.state:
            states['paused'] += 1
        elif t.state == 'moving': # <-- AÑADIR ESTA CONDICIÓN
            states['moving'] += 1
        elif t.state == 'stalledDL':
            states['stalled'] += 1
        elif 'checking' in t.state:
            states['checking'] += 1
        elif 'downloading' in t.state:
            states['downloading'] += 1
        elif t.state in ['uploading', 'stalledUP', 'forcedUP']:
            states['seeding'] += 1
        elif t.state == 'error':
            states['error'] += 1

    # --- NUEVO: totales y ratio global ---
    total_torrents = len(all_torrents)
    total_uploaded = sum(t.uploaded for t in all_torrents)
    total_downloaded = sum(t.downloaded for t in all_torrents)
    global_ratio = (total_uploaded / total_downloaded) if total_downloaded > 0 else float('inf')
    global_ratio_str = f"{global_ratio:.2f}" if global_ratio != float('inf') else "∞"

    moving_torrents_count = states['moving']
    dl_ing_torrents_count = states['downloading']
    up_ing_torrents_count = active_seeding_count
    paused_torrents_count = states['paused']
    stalled_torrents_count = states['stalled']
    checking_torrents_count = states['checking']

    dl_speed = format_bytes(main_data.server_state.dl_info_speed)
    up_speed = format_bytes(main_data.server_state.up_info_speed)
    dl_speed_val = main_data.server_state.dl_info_speed
    up_speed_val = main_data.server_state.up_info_speed
    dl_bar = generate_speed_bar(dl_speed_val, MAX_SPEED_BPS)
    up_bar = generate_speed_bar(up_speed_val, MAX_SPEED_BPS)
    if dl_speed_val > 0:
        # Si hay descarga, la barra de descarga (🔽) va primero
        speed_bars_str = (
            f"<code>🔽 {dl_bar}</code>\n"
            f"<code>🔼 {up_bar}</code>\n\n"
        )
    else:
        # Si la descarga es 0, la barra de subida (🔼) va primero
        speed_bars_str = (
            f"<code>🔼 {up_bar}</code>\n"
            f"<code>🔽 {dl_bar}</code>\n\n"
        )
    free_space = format_bytes(main_data.server_state.free_space_on_disk)
    connection_status = main_data.server_state.connection_status.capitalize()

    # --- Lógica para la lista de botones (como la tienes) ---
    downloading_torrents = [t for t in torrents if t.state in ['downloading', 'forcedDL', 'stalledDL', 'checkingDL']]
    paused_torrents = [t for t in torrents if 'paused' in t.state or 'stopped' in t.state]
    seeding_torrents = [t for t in torrents if t.state in ['uploading', 'forcedUP']]
    moving_torrents = [t for t in torrents if t.state == 'moving']
    active_torrents = moving_torrents + downloading_torrents + paused_torrents + seeding_torrents

    # --- INICIO DE LA NUEVA SECCIÓN DE ETIQUETAS (VERSIÓN 2 - CORREGIDA) ---
    HNR_TAG = "Hit & Run"
    DELETED_TRACKER_TAG = "Tracker Borrado"
    
    # 1. Recopilamos todas las etiquetas únicas (esto funcionaba bien)
    all_tags = set()
    for t in all_torrents:
        if t.tags:
            tag_list = t.tags.split(',')
            for tag in tag_list:
                cleaned_tag = tag.strip()
                if cleaned_tag:
                    all_tags.add(cleaned_tag)
        
    # 2. Excluimos las etiquetas especiales del listado principal
    tags_to_display = sorted([tag for tag in all_tags if tag not in [HNR_TAG, DELETED_TRACKER_TAG]])
    
    tags_lines = []
    if tags_to_display:
        for tag in tags_to_display:
            # 3. CORRECCIÓN CLAVE: Nueva forma de encontrar torrents para cada etiqueta.
            # Esta lógica es más robusta y no se saltará ninguna etiqueta.
            tag_torrents = [
                t for t in all_torrents if t.tags and tag in [cleaned.strip() for cleaned in t.tags.split(',')]
            ]
            total_count = len(tag_torrents)
            
            # Si, por alguna razón, no encuentra torrents, saltamos a la siguiente etiqueta
            if total_count == 0:
                continue

            # 4. Ahora que 'tag_torrents' es correcto, los contadores funcionarán
            hnr_count = sum(1 for t in tag_torrents if HNR_TAG in t.tags)
            deleted_tracker_count = sum(1 for t in tag_torrents if DELETED_TRACKER_TAG in t.tags)
            
            # 5. He integrado tus emoticonos de tracker en la línea de la etiqueta
            emoticon = TRACKER_EMOTICONS.get(tag, '🏷️') # Usa el emoticono del tracker o el genérico
            main_line = f"│ {emoticon} <b>{html.escape(tag)}:</b> <code>{total_count}</code>"
            tags_lines.append(main_line)
            
            # 6. Las sub-líneas ahora deberían aparecer correctamente
            if hnr_count > 0:
                tags_lines.append(f"│    └ 🚨 <code>{HNR_TAG}: {hnr_count}</code>")
            if deleted_tracker_count > 0:
                tags_lines.append(f"│    └ ☠️ <code>{DELETED_TRACKER_TAG}: {deleted_tracker_count}</code>")

        tags_str = "\n".join(tags_lines)
        tags_count = len(tags_to_display)
    else:
        tags_str = "│ Ninguna"
        tags_count = 0
    # --- FIN DE LA NUEVA SECCIÓN DE ETIQUETAS (VERSIÓN 2 - CORREGIDA) ---

    # --- Trackers privados activos ---
    active_tracker_domains = set()
    for torrent in active_torrents:
        for tracker in torrent.trackers:
            try:
                domain = urllib.parse.urlparse(tracker['url']).netloc.split(':')[0]
                if domain in PRIVATE_TRACKER_DOMAINS:
                    active_tracker_domains.add(domain)
            except Exception:
                continue

    if active_tracker_domains:
        formatted_trackers = []
        for domain in sorted(list(active_tracker_domains)):
            emoticon = TRACKER_EMOTICONS.get(domain, '🛰️')
            # CORRECCIÓN: Usamos <code> en lugar de `
            formatted_trackers.append(f"│ {emoticon} <code>{domain}</code>")
        trackers_str = "\n".join(formatted_trackers)
        trackers_count = len(formatted_trackers)
    else:
        trackers_str = "│ Ninguno"
        trackers_count = 0

    # Esta es la línea que verás en la vista previa del chat de Telegram
    summary_line = f"📥{dl_ing_torrents_count} ⬆️{up_ing_torrents_count} ⏸️{paused_torrents_count} | 🔽{dl_speed} 🔼{up_speed}"

    text = (
        f"{summary_line}\n\n"
        f"{speed_bars_str}" # Usamos la variable con las barras ya ordenadas
        f"┌───┤ <b>PANEL DE CONTROL</b> ├───────\n"
        f"│\n"
        f"│ 🟢 <b>Estado:</b> <code>{connection_status}</code>\n"
        f"│ 💿 <b>Espacio libre:</b> <code>{free_space}</code>\n"
        f"│ ⚖️ <b>Ratio Global:</b> <code>{global_ratio_str}</code>\n"
        f"│\n"
        f"├───┤ <b>TORRENTS ({total_torrents})</b> ├──────────\n"
        f"│\n"
        f"│ 🚚 <b>Moviendo:</b> <code>{moving_torrents_count}</code>\n"
        f"│ 📥 <b>Descargando:</b> <code>{dl_ing_torrents_count}</code>\n"
        f"│ ✅ <b>Subiendo:</b> <code>{up_ing_torrents_count}</code>\n"
        f"│ ⏸️ <b>En Pausa:</b> <code>{paused_torrents_count}</code>\n"
        f"│ స్త <b>Estancados:</b> <code>{stalled_torrents_count}</code>\n"
        f"│\n"
        # --- LÍNEAS AÑADIDAS ---
        f"├───┤ <b>ETIQUETAS ({tags_count})</b> ├─────────\n"
        f"│\n"
        f"{tags_str}\n"
        f"│\n"
        # --- FIN DE LÍNEAS AÑADIDAS ---
        f"├───┤ <b>TRACKERS ACTIVOS ({trackers_count})</b> ├─────\n"
        f"│\n"
        f"{trackers_str}\n"
        f"│\n"
        f"└─ 🕒 <code>Última actualización: {datetime.now().strftime('%H:%M:%S')}</code>"
    )
    # --- El resto de la función para generar botones y paginación no cambia ---
    buttons = []
    # Mostramos hasta 95 torrents para dejar espacio a otros botones y evitar el límite de 100
    torrents_to_display = active_torrents[:95]
    if not torrents_to_display:
        text += "\n\n<i>No hay torrents activos para mostrar.</i>"
    else:
        for torrent in torrents_to_display:
            # 1. El icono principal será el del tracker, o en su defecto, el del estado.
            main_icon = get_tracker_emoticon_for_torrent(torrent, TRACKER_EMOTICONS) or get_status_emoji(torrent.state)
            emoji = main_icon

            # 2. Si el estado es 'moviendo' o 'verificando', AÑADE el icono de estado como prefijo.
            #    Esto asegura que se vean ambos emoticonos.
            if torrent.state == 'moving' or 'checking' in torrent.state:
                status_icon = get_status_emoji(torrent.state)
                # Evita duplicados como "🚚🚚" si no hay icono de tracker
                if main_icon != status_icon:
                    emoji = f"{status_icon}{main_icon}"

            # 3. Lógica mejorada para añadir el icono de pausa al final.
            if ('paused' in torrent.state or 'stopped' in torrent.state):
                # Evita añadir '⏸️' si el icono principal ya lo es.
                if main_icon != get_status_emoji('pausedDL'):
                     emoji += '⏸️'
            progress_percent = f"{torrent.progress * 100:.1f}%"
            name = torrent.name if len(torrent.name) < 22 else torrent.name[:19] + "..."
            speed_str = ""
            if torrent.dlspeed > 1024:
                speed_str = f" | ⬇️ {format_bytes(torrent.dlspeed)}/s"
            elif torrent.upspeed > 1024:
                speed_str = f" | ⬆️ {format_bytes(torrent.upspeed)}/s"
            button_text = f"{emoji} {html.escape(name)} | {progress_percent}{speed_str}"
            buttons.append([InlineKeyboardButton(button_text, callback_data=f"detail:{torrent.hash}")])
    
    global_actions = [InlineKeyboardButton("Pausar Todos ⏸️", callback_data="global:pause_all"), InlineKeyboardButton("Reanudar Todos ▶️", callback_data="global:resume_all")]
    buttons.append(global_actions)
    # Quitamos el botón de trackers global, ya que la info está integrada
    buttons.append([
        InlineKeyboardButton("Trackers 📊", callback_data="view:trackers"),
        InlineKeyboardButton("Completados 🏁", callback_data="view:completed")
    ])
    return text, InlineKeyboardMarkup(buttons)

async def generate_detail_view(qbt_client: qbittorrentapi.Client, torrent_hash: str):
    """Genera la vista de detalle para un torrent específico."""
    try:
        torrent = qbt_client.torrents_info(torrent_hashes=torrent_hash)[0]
        status_emoji = get_status_emoji(torrent.state)
        progress_bar = create_progress_bar(torrent.progress)
        percentage = f"{torrent.progress * 100:.2f}%"
        
        text = f"<b>{html.escape(torrent.name)}</b>\n"
        if torrent.progress < 1:
            text += (
                f"<code>{progress_bar}</code>\n\n"
                f"{status_emoji} <b>Estado:</b> {percentage} (<code>{torrent.state}</code>)\n"
                f"💾 <b>Tamaño:</b> {format_bytes(torrent.downloaded)} / {format_bytes(torrent.total_size)}\n"
                f"⬇️ <b>Vel. Bajada:</b> {format_bytes(torrent.dlspeed)}/s | ⬆️ <b>Vel. Subida:</b> {format_bytes(torrent.upspeed)}/s\n"
                f"⏳ <b>ETA:</b> {format_eta(torrent.eta)} | ⚖️ <b>Ratio:</b> {torrent.ratio:.2f}\n"
                f"🌱 <b>Semillas:</b> {torrent.num_seeds} | 👥 <b>Pares:</b> {torrent.num_leechs}"
            )
        else: # torrent.progress >= 1
            text += (
                f"\n✅ <b>Completado y compartiendo</b> (<code>{torrent.state}</code>)\n\n"
                f"⬆️ <b>Vel. Subida:</b> {format_bytes(torrent.upspeed)}/s\n"
                f"⚖️ <b>Ratio:</b> {torrent.ratio:.2f}\n"
                f"📤 <b>Subido:</b> {format_bytes(torrent.uploaded)} (de {format_bytes(torrent.total_size)})\n"
                f"🌱 <b>Semillas:</b> {torrent.num_seeds} | 👥 <b>Pares:</b> {torrent.num_leechs}"
            )

        if torrent.category:
            text += f"\n📂 <b>Categoría:</b> {html.escape(torrent.category)}"

        is_active = "downloading" in torrent.state or "forced" in torrent.state or "uploading" in torrent.state or "stalledUP" in torrent.state or "stalledDL" in torrent.state
        pause_resume_btn = InlineKeyboardButton("Pausar ⏸️" if is_active else "Reanudar ▶️", callback_data=f"action:toggle:{torrent.hash}")
        category_btn = InlineKeyboardButton("Categoría 📂", callback_data=f"category:{torrent.hash}")
        delete_btn = InlineKeyboardButton("Eliminar 💥", callback_data=f"delete_prompt:{torrent.hash}")
        back_btn = InlineKeyboardButton("« Volver a la lista", callback_data="view:main")
        buttons = InlineKeyboardMarkup([[pause_resume_btn, category_btn], [delete_btn], [back_btn]])
        
        return text, buttons

    except (NotFound404Error, IndexError):
        text = "❌ <b>Error</b>\n\nEl torrent ya no existe."
        buttons = InlineKeyboardMarkup([[InlineKeyboardButton("« Volver", callback_data="view:main")]])
        return text, buttons

async def generate_category_view(qbt_client: qbittorrentapi.Client, torrent_hash: str):
    """Genera SOLAMENTE el teclado para seleccionar una categoría."""
    categories_dict = qbt_client.torrents_categories()
    category_names = sorted(categories_dict.keys())
    
    cat_buttons = []
    for i, name in enumerate(category_names):
        cat_buttons.append([InlineKeyboardButton(name, callback_data=f"action:set_cat:{torrent_hash}:{i}")])
    
    cat_buttons.append([InlineKeyboardButton("Sin Categoría", callback_data=f"action:set_cat:{torrent_hash}:-1")])
    cat_buttons.append([InlineKeyboardButton("« Volver", callback_data=f"detail:{torrent_hash}")])

    return InlineKeyboardMarkup(cat_buttons)

async def generate_delete_prompt_view(qbt_client: qbittorrentapi.Client, torrent_hash: str):
    """Genera la vista de confirmación de borrado."""
    try:
        torrent = qbt_client.torrents_info(torrent_hashes=torrent_hash)[0]
    except (NotFound404Error, IndexError):
        return "❌ <b>Error</b>\n\nEl torrent ya no existe.", InlineKeyboardMarkup([[InlineKeyboardButton("« Volver", callback_data="view:main")]])

    text = (
        f"❓ ¿Seguro que quieres eliminar este torrent Y SUS ARCHIVOS del disco?\n\n"
        f"<b>{html.escape(torrent.name)}</b>"
    )
    buttons = InlineKeyboardMarkup([
        [InlineKeyboardButton("SÍ, BORRAR ARCHIVOS 💥", callback_data=f"action:delete_files:{torrent_hash}")],
        [InlineKeyboardButton("NO, CANCELAR ❌", callback_data=f"detail:{torrent_hash}")]
    ])
    return text, buttons

async def generate_trackers_view(qbt_client: qbittorrentapi.Client):
    """Genera la vista de resumen de trackers privados."""
    tracker_stats = {}
    all_torrents = qbt_client.torrents_info()

    for torrent in all_torrents:
        found_private_domains = set()
        statuses_by_domain = {}
        for tracker in torrent.trackers:
            try:
                domain = urllib.parse.urlparse(tracker['url']).netloc.split(':')[0]
                if domain in PRIVATE_TRACKER_DOMAINS:
                    found_private_domains.add(domain)
                    statuses_by_domain[domain] = tracker.get('status', -1)
            except Exception:
                continue

        for domain in found_private_domains:
            if domain not in tracker_stats:
                tracker_stats[domain] = {'count': 0, 'seeding_count': 0, 'uploaded': 0, 'downloaded': 0, 'status_codes': []}
            
            stats = tracker_stats[domain]
            stats['count'] += 1
            stats['uploaded'] += torrent.uploaded
            stats['downloaded'] += torrent.downloaded
            if domain in statuses_by_domain:
                stats['status_codes'].append(statuses_by_domain[domain])
            if torrent.progress == 1:
                stats['seeding_count'] += 1

    final_message_text = "📊 <b>Resumen de Trackers Privados</b>"
    if not tracker_stats:
        final_message_text += "\n\nNo se encontraron torrents activos para los trackers definidos."
    else:
        items = []
        for domain, stats in sorted(tracker_stats.items()):
            statuses = stats['status_codes']
            status_icon = '🔴'
            if statuses:
                if all(s == 2 for s in statuses): status_icon = '🟢'  # Todos OK
                elif any(s == 2 for s in statuses): status_icon = '🟡' # Algunos OK
            
            ratio = stats['uploaded'] / stats['downloaded'] if stats['downloaded'] > 0 else float('inf')
            ratio_str = f"{ratio:.2f}" if ratio != float('inf') else "∞"
            
            line = (
                f"{status_icon} <b>{html.escape(domain)}:</b> <code>{stats['count']} torrents</code>\n"
                f"  - 📤 <code>{format_bytes(stats['uploaded'])}</code> | 📥 <code>{format_bytes(stats['downloaded'])}</code> | ⚖️ <code>{ratio_str}</code>"
            )
            items.append(line)
        final_message_text += "\n\n" + "\n".join(items)

    buttons = InlineKeyboardMarkup([[InlineKeyboardButton("« Volver al dashboard", callback_data="view:main")]])
    return final_message_text, buttons

async def generate_completed_view(qbt_client: qbittorrentapi.Client):
    """
    Genera la vista que muestra los últimos 10 torrents completados.
    """
    # Obtenemos todos los torrents del cliente
    all_torrents = qbt_client.torrents_info(status_filter='all')

    # Filtramos para quedarnos solo con los que tienen una fecha de finalización
    # El atributo 'completion_on' es un timestamp de Unix. Si es > 0, está completado.
    completed_torrents = [t for t in all_torrents if t.completion_on > 0]

    # Ordenamos la lista por fecha de finalización, de más reciente a más antiguo
    completed_torrents.sort(key=lambda t: t.completion_on, reverse=True)

    # Nos quedamos con los primeros 10
    last_10_completed = completed_torrents[:20]

    text = "🏁 <b>Últimas 10 descargas completadas</b>\n\n"
    if not last_10_completed:
        text += "<i>No se han encontrado descargas completadas.</i>"

    buttons = []
    for torrent in last_10_completed:
        # Acortamos el nombre si es demasiado largo para el botón
        name = torrent.name if len(torrent.name) < 35 else torrent.name[:32] + "..."
        # Formateamos la fecha de finalización para que sea legible
        completion_date = datetime.fromtimestamp(torrent.completion_on).strftime('%d-%m-%y %H:%M')
        
        button_text = f"✅ {html.escape(name)} | {completion_date}"
        # Al presionar, llamará a la vista de detalle que ya existe
        buttons.append([InlineKeyboardButton(button_text, callback_data=f"detail:{torrent.hash}")])

    # Añadimos el botón para volver al panel principal
    buttons.append([InlineKeyboardButton("« Volver al dashboard", callback_data="view:main")])

    return text, InlineKeyboardMarkup(buttons)


# --- TAREA PRINCIPAL DE ACTUALIZACIÓN ---

async def update_dashboard(context: ContextTypes.DEFAULT_TYPE):
    """Tarea periódica que actualiza el dashboard si está en la vista principal."""
    qbt_client = context.bot_data['qbt_client']
    bot = context.bot

    try:
        # --- LÍNEA AÑADIDA ---
        # Si no tenemos un ID de mensaje, no podemos actualizar nada. Salimos.
        qbt_client.app.version # Prueba de conexión
        
        if view_manager['connection_lost']:
            logger.info("Conexión con qBittorrent restaurada.")
            view_manager['connection_lost'] = False
            view_manager['last_content'] = ""

        # --- LÓGICA MODIFICADA ---
        # Ahora generamos la vista para 'main' o 'detail'
        current_view = view_manager.get('current_view')
        text, buttons = None, None

        if current_view == 'main':
            text, buttons = await generate_main_view(qbt_client)
        elif current_view == 'detail':
            # Nos aseguramos de tener un torrent activo para actualizar
            active_hash = view_manager.get('active_hash')
            if active_hash:
                text, buttons = await generate_detail_view(qbt_client, active_hash)
        
        # Si se generó una nueva vista (main o detail), la actualizamos
        if text and buttons and text != view_manager.get('last_content'):
            await bot.edit_message_text(
                chat_id=view_manager['chat_id'],
                message_id=view_manager['message_id'],
                text=text,
                reply_markup=buttons,
                parse_mode='HTML'
            )
            view_manager['last_content'] = text
            save_state()

    except APIConnectionError:
        if not view_manager['connection_lost']:
            logger.error("Se ha perdido la conexión con qBittorrent.")
            text = f"🔴 <b>Conexión perdida con qBittorrent</b>\n\nHora del fallo: {datetime.now().strftime('%H:%M:%S')}\n\nEl bot intentará reconectar automáticamente."
            buttons = InlineKeyboardMarkup([[InlineKeyboardButton("Reiniciar qBittorrent (QNAP) 🔁", callback_data="system:restart_qbit")]])
            try:
                await bot.edit_message_text(
                    chat_id=view_manager['chat_id'], message_id=view_manager['message_id'],
                    text=text, parse_mode='HTML', reply_markup=buttons
                )
                view_manager['last_content'] = text # Actualizamos el contenido para no re-enviarlo
            except Exception as e:
                logger.error(f"No se pudo editar el mensaje de error de conexión: {e}")

    except Exception as e:
        logger.error(f"Error inesperado en el ciclo de actualización: {e}", exc_info=True)


# --- MANEJADORES DE COMANDOS Y BOTONES ---

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Crea el mensaje del dashboard inicial."""
    chat_id = update.message.chat_id
    
    # Si ya hay un mensaje guardado, intenta borrarlo
    if view_manager.get('message_id'):
        try:
            await context.bot.delete_message(chat_id=chat_id, message_id=view_manager['message_id'])
        except Exception:
            logger.warning("No se pudo borrar el dashboard anterior. Puede que ya no exista.")

    message = await update.message.reply_text("Iniciando dashboard de qBittorrent...", parse_mode='HTML')
    view_manager.update({
        "message_id": message.message_id,
        "chat_id": message.chat_id,
        "current_view": "main",
        "last_content": ""
    })
    save_state()
    logger.info(f"Dashboard creado/reseteado en el chat {chat_id} con Message ID {message.message_id}")
    # Forzar una actualización inmediata
    await update_dashboard(context)


async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Router principal para todos los botones del dashboard."""
    query = update.callback_query
    await query.answer()
    
    qbt_client = context.bot_data.get('qbt_client')
    bot = context.bot
    
    try:
        data = query.data
        parts = data.split(':')
        view_or_action, command = parts[0], parts[1]

        text, buttons = None, None

        # --- NAVEGACIÓN ENTRE VISTAS ---
        if view_or_action == 'view':
            view_manager['current_view'] = command
            if command == 'main':
                view_manager['active_hash'] = None
                text, buttons = await generate_main_view(qbt_client)
            elif command == 'trackers':
                text, buttons = await generate_trackers_view(qbt_client)
            elif command == 'completed': # <-- AÑADIR ESTA CONDICIÓN
                text, buttons = await generate_completed_view(qbt_client)
                
            elif command in ['category', 'delete_prompt']:
                view_manager['active_hash'] = parts[2]
                if command == 'category':
                    text, buttons = await generate_category_view(qbt_client, view_manager['active_hash'])
                else: # delete_prompt
                    text, buttons = await generate_delete_prompt_view(qbt_client, view_manager['active_hash'])

       
        # ESTA ES LA VERSIÓN CORRECTA
        elif view_or_action in ['detail', 'category', 'delete_prompt']:
            torrent_hash = command
            view_manager['active_hash'] = torrent_hash
            view_manager['current_view'] = view_or_action

            if view_or_action == 'detail':
                text, buttons = await generate_detail_view(qbt_client, torrent_hash)
            elif view_or_action == 'category':
                category_keyboard = await generate_category_view(qbt_client, torrent_hash)
                await query.edit_message_reply_markup(reply_markup=category_keyboard)
                return # Salimos para no llamar a edit_message_text
            elif view_or_action == 'delete_prompt':
                text, buttons = await generate_delete_prompt_view(qbt_client, torrent_hash)

        # --- ACCIONES GLOBALES ---
        elif view_or_action == 'global':
            if command == 'pause_all':
                # 1. Obtener solo los torrents que están en cualquier estado de descarga
                downloading_torrents = qbt_client.torrents_info(status_filter='downloading')
                # 2. Extraer sus hashes
                hashes_to_pause = [t.hash for t in downloading_torrents]
                # 3. Si la lista no está vacía, enviar el comando de pausa
                if hashes_to_pause:
                    qbt_client.torrents_pause(torrent_hashes=hashes_to_pause)
            elif command == 'resume_all':
                qbt_client.torrents_resume(hashes='all')
            await asyncio.sleep(0.5) # Dar tiempo a la API
            text, buttons = await generate_main_view(qbt_client)

        # --- ACCIONES DE TORRENT ---
        elif view_or_action == 'action':
            torrent_hash = parts[2]
            if command == 'toggle':
                torrent = qbt_client.torrents_info(torrent_hashes=torrent_hash)[0]
                
                # Definimos si un torrent está activo (descargando, forzado o subiendo)
                is_active = "downloading" in torrent.state or "forced" in torrent.state or "uploading" in torrent.state or "stalledUP" in torrent.state or "stalledDL" in torrent.state

                if is_active:
                    # Si está activo, lo pausamos
                    qbt_client.torrents_pause(torrent_hashes=torrent_hash)
                else:
                    # Si no está activo (pausado, completado y parado, etc.), lo reanudamos
                    qbt_client.torrents_resume(torrent_hashes=torrent_hash)
                
                await asyncio.sleep(0.5)
                # Regeneramos la vista de detalle para reflejar el cambio
                text, buttons = await generate_detail_view(qbt_client, torrent_hash)

            elif command == 'set_cat':
                category_index = int(parts[3]) # Obtenemos el índice: 0, 1, 2... o -1
                
                category_name = "" # Por defecto, sin categoría
                if category_index >= 0:
                    # Volvemos a pedir las categorías para asegurar que la lista es la misma
                    categories_dict = qbt_client.torrents_categories()
                    category_names = sorted(categories_dict.keys())
                    # Si el índice es válido, obtenemos el nombre
                    if category_index < len(category_names):
                        category_name = category_names[category_index]

                qbt_client.torrents_set_category(torrent_hashes=torrent_hash, category=category_name)
                await asyncio.sleep(0.5)
                
                # Volvemos a la vista de detalle para ver el cambio
                text, buttons = await generate_detail_view(qbt_client, torrent_hash)

            elif command == 'delete_files':
                qbt_client.torrents_delete(delete_files=True, torrent_hashes=torrent_hash)
                view_manager['current_view'] = 'main' # Volver a la lista principal
                await asyncio.sleep(0.5)
                text, buttons = await generate_main_view(qbt_client)
        
        # --- ACCIONES DE SISTEMA ---
        elif view_or_action == 'system':
            if command == 'restart_qbit':
                original_text = "🔴 <b>Conexión perdida...</b>"
                await query.edit_message_text(f"{original_text}\n\n<i>🔄 Enviando comando de reinicio...</i>", parse_mode='HTML')
                success, message = await restart_qnap_service()
                if success:
                    await query.edit_message_text(f"{original_text}\n\n<i>✅ Comando enviado. Esperando 30s a que reinicie...</i>", parse_mode='HTML')
                else:
                    await query.edit_message_text(f"{original_text}\n\n<i>❌ Fallo: {html.escape(message)}</i>", parse_mode='HTML', reply_markup=query.message.reply_markup)
                return # Salimos para que el bucle principal se encargue del resto

        # Si se generó una nueva vista, la editamos
        if text and buttons:
            await query.edit_message_text(text=text, reply_markup=buttons, parse_mode='HTML')
            view_manager['last_content'] = text
            save_state()

    except NotFound404Error:
        await query.answer("El torrent ya no existe.", show_alert=True)
        view_manager['current_view'] = 'main'
        text, buttons = await generate_main_view(qbt_client)
        await query.edit_message_text(text=text, reply_markup=buttons, parse_mode='HTML')
    except APIConnectionError:
        await query.answer("⚠️ qBittorrent no responde. Inténtalo de nuevo más tarde.", show_alert=True)
    except Exception as e:
        logger.error(f"Error en button_callback: {e}", exc_info=True)
        await query.answer("Ocurrió un error inesperado.", show_alert=True)

async def handle_new_download(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Maneja la adición de archivos .torrent o enlaces magnet."""
    qbt_client = context.bot_data.get('qbt_client')
    is_magnet = update.message.text and update.message.text.startswith('magnet:')
    is_torrent_file = update.message.document and update.message.document.file_name.endswith('.torrent')

    if not (is_magnet or is_torrent_file):
        return

    try:
        if is_torrent_file:
            file = await context.bot.get_file(update.message.document.file_id)
            with open(await file.download_to_drive(), 'rb') as f:
                qbt_client.torrents_add(torrent_files=f)
            status_msg = "Archivo .torrent añadido a la cola."
        elif is_magnet:
            qbt_client.torrents_add(urls=update.message.text)
            status_msg = "Enlace magnet añadido a la cola."
        
        # Borrar el mensaje del usuario y notificarle
        await update.message.delete()
        sent_msg = await context.bot.send_message(chat_id=update.message.chat_id, text=f"✅ {status_msg}")
        
        # Forzar actualización del dashboard y borrar la notificación tras unos segundos
        await update_dashboard(context)
        await asyncio.sleep(5)
        await sent_msg.delete()

    except Exception as e:
        logger.error(f"Error al añadir descarga: {e}")
        await update.message.reply_text("❌ No se pudo añadir la descarga a qBittorrent.")

async def post_initialization(application: Application):
    """
    Envía el dashboard inicial después de que el bot se haya configurado.
    """
    bot = application.bot
    # Si ya hay un mensaje guardado, intenta borrarlo
    if view_manager.get('message_id'):
        try:
            await bot.delete_message(chat_id=TELEGRAM_CHAT_ID, message_id=view_manager['message_id'])
            logger.info("Dashboard anterior borrado para crear uno nuevo.")
        except Exception:
            pass # No pasa nada si ya no existía

    try:
        message = await bot.send_message(
            chat_id=TELEGRAM_CHAT_ID,
            text="Iniciando dashboard de qBittorrent...",
            parse_mode='HTML'
        )
        view_manager.update({
            "message_id": message.message_id,
            "chat_id": message.chat_id,
            "current_view": "main",
            "last_content": ""
        })
        save_state()
        logger.info(f"Dashboard inicial creado con Message ID {message.message_id}")
    except Exception as e:
        logger.error(f"No se pudo crear el dashboard inicial: {e}")

def main():
    """Función principal que configura e inicia el bot."""
    # ... (el bucle de conexión inicial no cambia) ...
    qbt_client = qbittorrentapi.Client(host=QBIT_HOST, port=QBIT_PORT, username=QBIT_USER, password=QBIT_PASS)
    
    while True:
        try:
            qbt_client.auth_log_in()
            logger.info(f"Conexión con qBittorrent exitosa. Versión: {qbt_client.app.version}")
            break
        except Exception as e:
            logger.error(f"No se pudo conectar a qBittorrent. Reintentando en 15 segundos... Error: {e}")
            time.sleep(15)

    load_state()

    # --- LÍNEAS MODIFICADAS ---
    application = Application.builder().token(TELEGRAM_TOKEN).post_init(post_initialization).build()
    application.bot_data['qbt_client'] = qbt_client
    
    # El bot reaccionará a un único comando: /start o /dashboard para (re)crear el panel
    application.add_handler(CommandHandler(["start", "dashboard"], start_command))
    
    # Manejadores para añadir torrents
    application.add_handler(MessageHandler(filters.Document.ALL, handle_new_download))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_new_download))

    # Manejador único para todos los botones
    application.add_handler(CallbackQueryHandler(button_callback))
    
    job_queue = application.job_queue
    
    
    # --- LÍNEA PROBLEMÁTICA ELIMINADA ---
    # Ya no necesitamos el job_queue.run_once, post_initialization lo reemplaza.

    job_queue.run_repeating(update_dashboard, interval=7, first=5)
    
    logger.info("El bot se ha iniciado y está listo.")
    application.run_polling()

if __name__ == '__main__':
    main()
