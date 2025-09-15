#!/usr/bin/env python3
"""
TurboDown - Descargador de audio/video con yt-dlp
Versión 1.0.3
"""

import yt_dlp
import os
import sys
import argparse
import re
import subprocess
import json
from pathlib import Path
from datetime import datetime

# Configuración global
VERSION = "1.0.3"
MAX_RETRIES = 3
DEFAULT_OUTPUT = Path.home() / "Música" / "TurboDown"
SUPPORTED_DOMAINS = [
    'youtube.com', 'youtu.be', 'soundcloud.com', 'bandcamp.com',
    'vimeo.com', 'dailymotion.com', 'tiktok.com'
]
LOG_FILE = Path("downloads.log")

# ---------------- CONFIG ----------------
def pedir_directorio():
    """Menú interactivo para elegir carpeta de almacenamiento"""
    print("\n⚙️ Configuración inicial de TurboDown")
    while True:
        ruta = input(f"Ingrese carpeta de almacenamiento [{DEFAULT_OUTPUT}]: ").strip()
        if not ruta:
            ruta = DEFAULT_OUTPUT
        ruta = Path(ruta).expanduser().resolve()
        try:
            ruta.mkdir(parents=True, exist_ok=True)
            print(f"📂 Carpeta configurada: {ruta}")
            return ruta
        except Exception as e:
            print(f"❌ Error creando carpeta: {e}")
            continue

def cargar_configuracion():
    """Carga configuración desde la carpeta de salida"""
    # Primero verificamos si existe config.json en la carpeta DEFAULT_OUTPUT
    output_dir = DEFAULT_OUTPUT
    config_file = output_dir / "config.json"

    if not config_file.exists():
        # Preguntar al usuario dónde quiere guardar
        output_dir = pedir_directorio()
        config_file = output_dir / "config.json"
        config = {
            "output_dir": str(output_dir),
            "to_mp3": False,
            "bitrate": "320"
        }
        with config_file.open("w", encoding="utf-8") as f:
            json.dump(config, f, indent=2)
        print(f"💾 Configuración creada en {config_file}")
        return config

    # Si ya existe, cargar
    try:
        with config_file.open("r", encoding="utf-8") as f:
            config = json.load(f)
            return config
    except Exception as e:
        print(f"⚠️ No se pudo leer config.json ({e}), usando valores por defecto.")
        return {
            "output_dir": str(DEFAULT_OUTPUT),
            "to_mp3": False,
            "bitrate": "320"
        }

def guardar_configuracion(config):
    """Guarda configuración en config.json dentro de la carpeta de salida"""
    output_dir = Path(config["output_dir"]).expanduser().resolve()
    config_file = output_dir / "config.json"
    output_dir.mkdir(parents=True, exist_ok=True)
    with config_file.open("w", encoding="utf-8") as f:
        json.dump(config, f, indent=2)
    print(f"💾 Configuración guardada en {config_file}")

# ---------------- UTILIDADES ----------------
def verificar_dependencias():
    """Verifica que FFmpeg esté instalado"""
    try:
        subprocess.run(['ffmpeg', '-version'],
                       stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL,
                       check=True)
        return True
    except (FileNotFoundError, subprocess.CalledProcessError):
        print("\nERROR: FFmpeg no está instalado o no se encuentra en el PATH")
        return False

def validar_url(url):
    """Valida que la URL sea de un dominio soportado"""
    if not re.match(r'^https?://', url):
        return False
    dominio = re.search(r'://([^/]+)', url)
    if not dominio:
        return False
    dominio = dominio.group(1).lower()
    return any(supported in dominio for supported in SUPPORTED_DOMAINS)

def crear_directorio_salida(ruta):
    """Crea el directorio de salida"""
    try:
        ruta.mkdir(parents=True, exist_ok=True)
        return True
    except Exception as e:
        print(f"\nERROR creando directorio: {e}")
        return False

def progreso_hook(d):
    """Barra de progreso personalizada"""
    if d['status'] == 'downloading':
        downloaded = d.get('downloaded_bytes', 0)
        total = d.get('total_bytes') or d.get('total_bytes_estimate', 0)
        porcentaje = d.get('_percent_str', '').strip()
        velocidad = d.get('_speed_str', '').strip()
        eta = d.get('_eta_str', '').strip()

        sys.stdout.write(
            f"\r⏬ {porcentaje} | {downloaded/1024/1024:.1f}MB/"
            f"{total/1024/1024:.1f}MB | Vel: {velocidad} | ETA: {eta}"
        )
        sys.stdout.flush()

    elif d['status'] == 'finished':
        sys.stdout.write("\n✓ Descarga completada, procesando...\n")

def registrar_descarga(url, filename):
    """Escribe en el log la descarga realizada"""
    with LOG_FILE.open("a", encoding="utf-8") as log:
        log.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
                  f"URL: {url} → {filename}\n")

# ---------------- DESCARGA ----------------
def descargar_audio(url, output_path, to_mp3=False, bitrate="320"):
    """Descarga audio/video y convierte opcionalmente a MP3"""
    postprocessors = []
    if to_mp3:
        postprocessors.append({
            'key': 'FFmpegExtractAudio',
            'preferredcodec': 'mp3',
            'preferredquality': bitrate,
        })
        postprocessors.append({'key': 'FFmpegMetadata'})
        postprocessors.append({'key': 'EmbedThumbnail'})

    ydl_opts = {
        'format': 'bestaudio/best',
        'outtmpl': str(output_path / '%(title)s.%(ext)s'),
        'postprocessors': postprocessors,
        'writethumbnail': True,
        'embedthumbnail': True,
        'ignoreerrors': False,
        'quiet': False,
        'no_warnings': False,
        'progress_hooks': [progreso_hook],
        'retries': 5,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)

            if 'entries' in info:  # playlist
                playlist_title = info.get('title', 'playlist')
                print(f"\n📚 Playlist descargada: {playlist_title}")
                return True

            filename = ydl.prepare_filename(info)
            final_file = Path(filename)

            # Solo procesar conversión y eliminación si se solicita MP3
            if to_mp3:
                final_file = final_file.with_suffix(".mp3")
                original = Path(filename)
                
                # Eliminar original solo si existe y es diferente al final
                if original.exists() and original != final_file:
                    try:
                        original.unlink()
                        print(f"🗑️ Eliminado original: {original.name}")
                    except Exception as e:
                        print(f"⚠️ No se pudo eliminar {original}: {e}")

            if final_file.exists():
                print(f"✅ Descarga exitosa: {final_file.name}")
                registrar_descarga(url, final_file.name)
                return True

            return False

    except yt_dlp.utils.DownloadError as e:
        print(f"\nERROR de descarga: {e}")
        return False
    except Exception as e:
        print(f"\nERROR inesperado: {e}")
        return False

# ---------------- INTERACTIVO ----------------
def procesar_entrada_usuario():
    """Entrada interactiva hasta línea vacía"""
    urls = []
    print("\nModo interactivo (deja vacío y presiona Enter para terminar)")
    while True:
        try:
            entrada = input("Ingresa URL: ").strip()
            if not entrada:
                break
            if validar_url(entrada):
                urls.append(entrada)
                print(f"URL añadida: {entrada}")
            else:
                print("⚠️ URL inválida o no soportada.")
        except KeyboardInterrupt:
            print("\n⏹️ Cancelado por usuario")
            break
    return urls

# ---------------- MAIN ----------------
def main():
    parser = argparse.ArgumentParser(
        description='TurboDown - Descargador de audio/video',
        add_help=True
    )

    parser.add_argument('url', nargs='?', default=None,
                        help='URL a descargar o @archivo.txt con lista')
    parser.add_argument('-o', '--output',
                        help='Directorio de salida (tiene prioridad sobre config.json)')
    parser.add_argument('--to-mp3', action='store_true',
                        help='Convertir a MP3 y eliminar original')
    parser.add_argument('--bitrate',
                        help='Bitrate de MP3 (ej: 192, 256, 320)')
    parser.add_argument('--save-config', action='store_true',
                        help='Guardar valores actuales en config.json')

    args = parser.parse_args()

    print(f"\nTurboDown v{VERSION} - Descargador profesional de audio")

    # Cargar configuración
    config = cargar_configuracion()

    # Determinar opciones efectivas (CLI > config.json > defaults)
    output_dir = Path(args.output or config["output_dir"]).resolve()
    to_mp3 = args.to_mp3 or config.get("to_mp3", False)
    bitrate = args.bitrate or config.get("bitrate", "320")

    # Guardar configuración si se pide
    if args.save_config:
        config["output_dir"] = str(output_dir)
        config["to_mp3"] = to_mp3
        config["bitrate"] = bitrate
        guardar_configuracion(config)
        sys.exit(0)

    # Verificar dependencias solo si se pide MP3
    if not verificar_dependencias() and to_mp3:
        sys.exit(1)

    if not crear_directorio_salida(output_dir):
        sys.exit(1)

    urls = []

    # Caso 1: argumento URL o @archivo
    if args.url:
        if args.url.startswith("@"):
            try:
                with open(args.url[1:], 'r', encoding='utf-8') as f:
                    for line in f:
                        url = line.strip()
                        if url and not url.startswith("#") and validar_url(url):
                            urls.append(url)
            except Exception as e:
                print(f"❌ Error leyendo archivo: {e}")
        elif validar_url(args.url):
            urls.append(args.url)
        else:
            print(f"⚠️ URL no soportada: {args.url}")

    # Caso 2: modo interactivo
    if not urls:
        urls = procesar_entrada_usuario()

    if not urls:
        print("\n❌ No se proporcionaron URLs válidas")
        sys.exit(1)

    total, exitosas = len(urls), 0
    inicio = datetime.now()
    print(f"\n⏬ Iniciando descarga de {total} elemento(s)...\n")

    for i, url in enumerate(urls, 1):
        print(f"\n{'='*50}")
        print(f"📥 Descargando {i}/{total}: {url}")
        for intento in range(1, MAX_RETRIES + 1):
            if descargar_audio(url, output_dir, to_mp3, bitrate):
                exitosas += 1
                break
            else:
                if intento < MAX_RETRIES:
                    print(f"🔄 Reintento {intento}/{MAX_RETRIES}")

    duracion = datetime.now() - inicio
    print(f"\n{'='*50}")
    print("🏁 Resumen de descargas:")
    print(f"  Total:    {total}")
    print(f"  Exitosas: {exitosas}")
    print(f"  Fallidas: {total - exitosas}")
    print(f"  Duración: {duracion}")
    print(f"  Directorio: {output_dir}")
    print(f"  Log: {LOG_FILE.resolve()}")
    print(f"{'='*50}\n")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n⛔ Programa interrumpido por el usuario")
        sys.exit(130)
    except Exception as e:
        print(f"\n🔥 Error crítico: {e}")
        sys.exit(1)
