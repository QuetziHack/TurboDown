#!/usr/bin/env python3
"""
TurboDown - Descargador de audio/video con yt-dlp
Versión 1.0.4
"""

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
import yt_dlp

# Configuración global
VERSION = "1.0.4"
MAX_RETRIES = 3
DEFAULT_OUTPUT = Path.home() / "storage" / "music" / "TurboDown"
SUPPORTED_DOMAINS = [
    "youtube.com",
    "youtu.be",
    "soundcloud.com",
    "bandcamp.com",
    "vimeo.com",
    "dailymotion.com",
    "tiktok.com",
]
CONFIG_FILE = Path("config.json")
LOG_FILE = Path("downloads.log")


# ---------------- CONFIG ----------------
def pedir_directorio() -> Path:
    """Menú interactivo para elegir carpeta de almacenamiento."""
    print("\n⚙️ Configuración inicial de TurboDown")
    while True:
        ruta_str = input(f"Ingrese carpeta de almacenamiento [{DEFAULT_OUTPUT}]: ").strip()
        ruta_base = Path(ruta_str) if ruta_str else DEFAULT_OUTPUT
        ruta = ruta_base.expanduser().resolve()
        try:
            ruta.mkdir(parents=True, exist_ok=True)
            print(f"📂 Carpeta configurada: {ruta}")
            return ruta
        except Exception as e:
            print(f"❌ Error creando carpeta: {e}")


def cargar_configuracion() -> dict:
    """Carga configuración desde config.json o crea una nueva."""
    default_config = {
        "output_dir": str(DEFAULT_OUTPUT.expanduser().resolve()),
        "to_mp3": False,
        "bitrate": "320",
    }

    if not CONFIG_FILE.exists():
        output_dir = pedir_directorio()
        config = {
            "output_dir": str(output_dir),
            "to_mp3": True,
            "bitrate": "320",
        }
        guardar_configuracion(config)
        return config

    try:
        with CONFIG_FILE.open("r", encoding="utf-8") as f:
            data = json.load(f)

        if not isinstance(data, dict):
            raise ValueError("El contenido de config.json no es un objeto JSON válido.")

        config = default_config.copy()
        config.update(data)
        config["output_dir"] = str(Path(str(config["output_dir"])).expanduser().resolve())
        config["to_mp3"] = bool(config.get("to_mp3", False))
        config["bitrate"] = str(config.get("bitrate", "320"))
        return config

    except Exception as e:
        print(f"⚠️ No se pudo leer {CONFIG_FILE} ({e}), usando valores por defecto.")
        return default_config


def guardar_configuracion(config: dict) -> None:
    """Guarda configuración en config.json."""
    output_dir = Path(str(config["output_dir"])).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    payload = {
        "output_dir": str(output_dir),
        "to_mp3": bool(config.get("to_mp3", False)),
        "bitrate": str(config.get("bitrate", "320")),
    }

    with CONFIG_FILE.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    print(f"💾 Configuración guardada en {CONFIG_FILE.resolve()}")


# ---------------- UTILIDADES ----------------
def verificar_dependencias() -> bool:
    """Verifica que FFmpeg esté instalado y accesible en el PATH."""
    try:
        subprocess.run(
            ["ffmpeg", "-version"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
        return True
    except (FileNotFoundError, subprocess.CalledProcessError):
        print("\n❌ ERROR: FFmpeg no está instalado o no se encuentra en el PATH.")
        return False


def validar_url(url: str) -> bool:
    """Valida que la URL tenga HTTP/HTTPS y pertenezca a un dominio soportado."""
    if not re.match(r"^https?://", url, re.IGNORECASE):
        return False
    match = re.search(r"://([^/?#]+)", url)
    if not match:
        return False
    dominio = match.group(1).lower()
    if dominio.startswith("www."):
        dominio = dominio[4:]
    return any(
        dominio == supported or dominio.endswith(f".{supported}")
        for supported in SUPPORTED_DOMAINS
    )


def crear_directorio_salida(ruta: Path) -> bool:
    """Crea el directorio de salida si no existe."""
    try:
        ruta.mkdir(parents=True, exist_ok=True)
        return True
    except Exception as e:
        print(f"\n❌ ERROR creando directorio '{ruta}': {e}")
        return False


def progreso_hook(d: dict) -> None:
    """Muestra el progreso de descarga en consola."""
    if d.get("status") == "downloading":
        downloaded = d.get("downloaded_bytes", 0) or 0
        total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
        porcentaje = d.get("_percent_str", "").strip()
        velocidad = d.get("_speed_str", "").strip()
        eta = d.get("_eta_str", "").strip()

        total_mb = f"{total / 1024 / 1024:.1f}MB" if total > 0 else "?MB"
        sys.stdout.write(
            f"\r⏬ {porcentaje} | {downloaded / 1024 / 1024:.1f}MB/{total_mb} "
            f"| Vel: {velocidad} | ETA: {eta}   "
        )
        sys.stdout.flush()

    elif d.get("status") == "finished":
        sys.stdout.write("\n✓ Descarga completada, procesando...\n")
        sys.stdout.flush()


def registrar_descarga(url: str, filename: str) -> None:
    """Registra la descarga exitosa en el archivo de log."""
    with LOG_FILE.open("a", encoding="utf-8") as log:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log.write(f"[{timestamp}] URL: {url} → {filename}\n")


def _buscar_archivo_resultante(info: dict, output_path: Path, to_mp3: bool) -> Path | None:
    """Localiza el archivo final generado por yt-dlp."""
    requested_downloads = info.get("requested_downloads") or []
    for item in requested_downloads:
        filepath = item.get("filepath")
        if filepath and Path(filepath).exists():
            return Path(filepath)

    title = info.get("title")
    ext = "mp3" if to_mp3 else info.get("ext")
    if title and ext:
        candidate = output_path / f"{title}.{ext}"
        if candidate.exists():
            return candidate

    return None


# ---------------- DESCARGA ----------------
def descargar_audio(url: str, output_path: Path, to_mp3: bool = False, bitrate: str = "320") -> bool:
    """Descarga audio/video y convierte opcionalmente a MP3."""
    postprocessors = []
    if to_mp3:
        postprocessors.append(
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": str(bitrate),
            }
        )
        postprocessors.append({"key": "FFmpegMetadata"})
        postprocessors.append({"key": "EmbedThumbnail"})

    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": str(output_path / "%(title)s.%(ext)s"),
        "postprocessors": postprocessors,
        "writethumbnail": to_mp3,
        "ignoreerrors": False,
        "quiet": False,
        "no_warnings": False,
        "progress_hooks": [progreso_hook],
        "retries": 5,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if not info:
                print("\n❌ No se obtuvo información del recurso.")
                return False

            if "entries" in info:
                playlist_title = info.get("title", "playlist")
                entries = [e for e in (info.get("entries") or []) if e]
                print(f"\n📚 Playlist procesada: {playlist_title} ({len(entries)} elemento(s))")
                for entry in entries:
                    arch = _buscar_archivo_resultante(entry, output_path, to_mp3)
                    registrar_descarga(url, arch.name if arch else playlist_title)
                return len(entries) > 0

            final_file = _buscar_archivo_resultante(info, output_path, to_mp3)
            if final_file and final_file.exists():
                print(f"✅ Descarga exitosa: {final_file.name}")
                registrar_descarga(url, final_file.name)
                return True

            print("⚠️ La descarga terminó pero no se pudo confirmar el archivo final.")
            return False

    except yt_dlp.utils.DownloadError as e:
        print(f"\n❌ ERROR de descarga: {e}")
        return False
    except Exception as e:
        print(f"\n❌ ERROR inesperado: {e}")
        return False


# ---------------- INTERACTIVO ----------------
def procesar_entrada_usuario() -> list[str]:
    """Solicita URLs de forma interactiva hasta recibir una línea vacía."""
    urls = []
    print("\nModo interactivo (deja vacío y presiona Enter para terminar)")
    while True:
        try:
            entrada = input("Ingresa URL: ").strip()
            if not entrada:
                break
            if validar_url(entrada):
                urls.append(entrada)
                print(f"✔ URL añadida: {entrada}")
            else:
                print("⚠️ URL inválida o no soportada.")
        except KeyboardInterrupt:
            print("\n⏹️ Entrada cancelada por el usuario.")
            break
    return urls


# ---------------- MAIN ----------------
def main() -> None:
    parser = argparse.ArgumentParser(
        description="TurboDown - Descargador de audio/video",
        add_help=True,
    )

    parser.add_argument(
        "url",
        nargs="?",
        default=None,
        help="URL a descargar o @archivo.txt con lista de URLs",
    )
    parser.add_argument(
        "-o",
        "--output",
        help="Directorio de salida (tiene prioridad sobre config.json)",
    )
    parser.add_argument(
        "--to-mp3",
        action="store_true",
        help="Convertir a MP3 y embeber metadatos/miniatura",
    )
    parser.add_argument(
        "--no-mp3",
        action="store_true",
        help="No convertir a MP3 aunque esté activado en config.json",
    )
    parser.add_argument(
        "--bitrate",
        help="Bitrate de MP3 (ej: 192, 256, 320)",
    )
    parser.add_argument(
        "--save-config",
        action="store_true",
        help="Guardar valores actuales en config.json y salir",
    )

    args = parser.parse_args()

    print(f"\nTurboDown v{VERSION} - Descargador profesional de audio")

    config = cargar_configuracion()

    output_dir = Path(args.output or config["output_dir"]).expanduser().resolve()
    if args.no_mp3:
        to_mp3 = False
    elif args.to_mp3:
        to_mp3 = True
    else:
        to_mp3 = bool(config.get("to_mp3", False))

    bitrate = str(args.bitrate or config.get("bitrate", "320"))

    if args.save_config:
        guardar_configuracion(
            {
                "output_dir": str(output_dir),
                "to_mp3": to_mp3,
                "bitrate": bitrate,
            }
        )
        sys.exit(0)

    if to_mp3 and not verificar_dependencias():
        sys.exit(1)

    if not crear_directorio_salida(output_dir):
        sys.exit(1)

    urls = []

    if args.url:
        if args.url.startswith("@"):
            lista_path = Path(args.url[1:]).expanduser()
            try:
                with lista_path.open("r", encoding="utf-8") as f:
                    for num_linea, line in enumerate(f, 1):
                        url = line.strip()
                        if not url or url.startswith("#"):
                            continue
                        if validar_url(url):
                            urls.append(url)
                        else:
                            print(f"⚠️ Línea {num_linea} ignorada (URL no soportada): {url}")
            except Exception as e:
                print(f"❌ Error leyendo archivo '{lista_path}': {e}")
        elif validar_url(args.url):
            urls.append(args.url)
        else:
            print(f"⚠️ URL no soportada: {args.url}")

    if not urls:
        urls = procesar_entrada_usuario()

    if not urls:
        print("\n❌ No se proporcionaron URLs válidas.")
        sys.exit(1)

    total, exitosas = len(urls), 0
    inicio = datetime.now()
    print(f"\n⏬ Iniciando descarga de {total} elemento(s)...\n")

    for i, url in enumerate(urls, 1):
        print(f"\n{'=' * 50}")
        print(f"📥 Descargando {i}/{total}: {url}")
        for intento in range(1, MAX_RETRIES + 1):
            if descargar_audio(url, output_dir, to_mp3, bitrate):
                exitosas += 1
                break
            if intento < MAX_RETRIES:
                print(f"🔄 Reintento {intento}/{MAX_RETRIES}")

    duracion = datetime.now() - inicio
    print(f"\n{'=' * 50}")
    print("🏁 Resumen de descargas:")
    print(f"  Total:      {total}")
    print(f"  Exitosas:   {exitosas}")
    print(f"  Fallidas:   {total - exitosas}")
    print(f"  Duración:   {duracion}")
    print(f"  Directorio: {output_dir}")
    print(f"  Log:        {LOG_FILE.resolve()}")
    print(f"{'=' * 50}\n")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n⛔ Programa interrumpido por el usuario")
        sys.exit(130)
    except Exception as e:
        print(f"\n🔥 Error crítico: {e}")
        sys.exit(1)

