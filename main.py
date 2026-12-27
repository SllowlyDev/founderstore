
import os
import re
import ast
import sys
import time
import json
import random
import uuid
import requests

from getpass import getpass
from pathlib import Path
from typing import Optional, Dict
from urllib.parse import quote

from rich.align import Align
from rich.console import Console, Group
from rich.markup import escape
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text
from rich.tree import Tree


BASE_DIR = Path(__file__).resolve().parent
ACTIVE_DATABASE_DIR = BASE_DIR  # direktori file database
ACTIVE_DATABASE_FILE = None  # satu file JSON bernama pilihan pengguna
BASE_URL = "https://pr.social"
OWNER_IG_USERNAME = os.getenv("OWNER_IG_USERNAME", "sllowlydev28").strip().lstrip("@")
SOCIAL_ACCOUNT_ID = None
DELAY = 5
MAX_SLOT_ERRORS = 5
MAX_PAGES = 50
MAX_CANCEL = 25
VERIFY_RETRIES = 9
VERIFY_WAIT = (2, 4)
SLX_LICENSE_INFO = {}

PAYOUT_METHOD = "usdt_bep20"
WITHDRAW_API_KEY = os.getenv("PR_WITHDRAW_KEY", "natwj3g4c729r79r7lnba4fy")

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

IG_FOLLOW_DELAY = (1, 2)
IG_MAX_PER_RUN = 100

console = Console()
P = "[bold white]"
M = "[bold magenta]"
K = "[bold yellow]"
H = "[bold green]"
R = "[bold red]"

def tree_print(*renderables, title="INFORMASI", **kwargs):
    """Kompatibilitas nama lama; render semua keluaran dalam Rich Panel."""
    if not renderables:
        console.print()
        return
    for item in renderables:
        if item is None or item == "":
            continue
        if isinstance(item, Panel):
            console.print(item, **kwargs)
        else:
            console.print(Panel(item, title=f"[bold white]{escape(str(title))}[/bold white]",
                                border_style="bright_blue", expand=True, padding=(0, 1)), **kwargs)

SLX_BASE_URL = "https://sllowlyxynraa.lovable.app/api/public/v1"
SLX_API_KEY = os.getenv("SLX_API_KEY", "")
ADMIN_CONTACT = os.getenv("ADMIN_CONTACT", "Hubungi admin")
ADMIN_WA_NUMBER = "6283862730894"
LICENSE_FILE = Path(__file__).resolve().parent / ".pr_license"
TRIAL_MARKER_FILE = Path(__file__).resolve().parent / ".pr_trial_used"
PROFILE_DATABASE_PATH = None
LICENSE_TIMEOUT = 20

LICENSE_PACKAGES = [
    {"code": "A", "days": 7,  "price": 30000,  "label": "7 Hari"},
    {"code": "B", "days": 14, "price": 50000,  "label": "14 Hari"},
    {"code": "C", "days": 21, "price": 75000,  "label": "21 Hari"},
    {"code": "D", "days": 28, "price": 100000, "label": "28 Hari"},
]


def save_license(key, extra=None):
    payload = {"license_key": key}
    if extra:
        payload.update(extra)
    temp = LICENSE_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(temp, LICENSE_FILE)
    try:
        os.chmod(LICENSE_FILE, 0o600)
    except OSError:
        pass


def load_license():
    try:
        data = json.loads(LICENSE_FILE.read_text(encoding="utf-8"))
        return data.get("license_key")
    except (OSError, ValueError, AttributeError):
        return None

DEVICE_ID_FILE = Path(__file__).resolve().parent / ".pr_device_id"
def get_device_id():
    try:
        if DEVICE_ID_FILE.is_file():
            val = DEVICE_ID_FILE.read_text(encoding="utf-8").strip()
            if val:
                return val
    except OSError:
        pass
    new_id = f"pr-{uuid.uuid4().hex[:24]}"
    try:
        DEVICE_ID_FILE.write_text(new_id, encoding="utf-8")
        os.chmod(DEVICE_ID_FILE, 0o600)
    except OSError:
        pass
    return new_id
    
def is_trial_used():
    try:
        data = json.loads(TRIAL_MARKER_FILE.read_text(encoding="utf-8"))
        return bool(data.get("used"))
    except (OSError, ValueError, AttributeError):
        return False


def mark_trial_used():
    try:
        TRIAL_MARKER_FILE.write_text(
            json.dumps({"used": True, "ts": time.time()}), encoding="utf-8")
        os.chmod(TRIAL_MARKER_FILE, 0o600)
    except OSError:
        pass


def _slx_headers():
    return {
        "Authorization": f"Bearer {SLX_API_KEY}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _slx_handle_error(response, fallback):
    try:
        body = response.json()
    except ValueError:
        return f"{fallback} (HTTP {response.status_code})"
    err = body.get("error") if isinstance(body, dict) else None
    if isinstance(err, dict):
        code = err.get("code") or ""
        msg = err.get("message") or ""
        return f"{msg} [{code}]" if msg else (code or fallback)
    if isinstance(body, dict) and body.get("message"):
        return str(body["message"])
    return f"{fallback} (HTTP {response.status_code})"


def _slx_post(path, payload):
    if not SLX_API_KEY:
        return False, "SLX_API_KEY belum dikonfigurasi (set environment variable)."
    url = f"{SLX_BASE_URL}{path}"
    try:
        r = requests.post(url, headers=_slx_headers(), json=payload,
                          timeout=LICENSE_TIMEOUT)
    except requests.RequestException as e:
        return False, f"Tidak dapat terhubung ke server lisensi: {e}"
    if r.status_code in (200, 201):
        try:
            return True, r.json()
        except ValueError:
            return False, "Respons server bukan JSON valid."
    if r.status_code == 400:
        return False, _slx_handle_error(r, "Request tidak valid")
    if r.status_code == 401:
        return False, "API key tidak valid atau sudah dicabut (401)."
    if r.status_code == 403:
        return False, "API key tidak memiliki izin yang diperlukan (403)."
    if r.status_code == 404:
        return False, "Lisensi tidak ditemukan (404)."
    if r.status_code == 409:
        return False, _slx_handle_error(
            r, "Konflik: batas perangkat tercapai atau duplikat (409).")
    if r.status_code == 429:
        return False, "Terlalu banyak request (429). Coba lagi nanti."
    return False, _slx_handle_error(r, f"HTTP {r.status_code}")


def create_license(days, use_device=False, device_id=None):
    payload = {
        "name": "PR.SOCIAL BOT",
        "duration": int(days),
        "duration_unit": "days",
        "max_devices": 1,
        "expiration_mode": "from_activation",
    }
    if use_device and device_id:
        payload["device_id"] = device_id
    ok, data = _slx_post("/licenses", payload)
    if not ok:
        return None, data
    lic = data.get("license") if isinstance(data, dict) else None
    if not isinstance(lic, dict):
        return None, "Struktur respons generate tidak dikenali."
    key = lic.get("license_key")
    if not key:
        return None, "license_key tidak ditemukan pada respons generate."
    return key, None


def activate_license(key):
    payload = {
        "device_id": get_device_id(),
        "application": "pr-social-bot",
        "version": "1.0.0",
    }
    ok, data = _slx_post(f"/licenses/{quote(str(key), safe='')}/activate", payload)
    if not ok:
        return False, data
    return True, data


def validate_license(key, use_device=True):
    global SLX_LICENSE_INFO
    payload = {}
    if use_device:
        payload["device_id"] = get_device_id()
    ok, data = _slx_post(f"/licenses/{quote(str(key), safe='')}/validate", payload)
    if not ok:
        return "error", data
    if not isinstance(data, dict):
        return "error", "Respons validasi tidak valid."
    if data.get("success") is not True:
        return "invalid", data.get("error") or data.get("message") or "Validasi gagal."
    status = str(data.get("status", "")).lower()
    info = dict(data)
    info["license_key"] = key
    if status == "active":
        SLX_LICENSE_INFO = dict(info)
        return "active", info
    if status in ("pending", "inactive", "unverified"):
        return "pending", info
    return "invalid", info



def verify_license(key):
    return validate_license(key)


def build_order_id():
    return "PR-" + "".join(
        random.choices("ABCDEFGHJKLMNPQRSTUVWXYZ23456789", k=12))


def build_wa_link(message):
    return f"https://wa.me/{ADMIN_WA_NUMBER}?text={quote(message)}"


def build_order_message(order_id, package_label, price, license_key,
                        status="Menunggu Konfirmasi Admin"):
    return (
        "ORDER LISENSI PR.SOCIAL BOT\n\n"
        f"Order ID: {order_id}\n"
        f"Paket: {package_label}\n"
        f"Harga: Rp{price:,}\n\n"
        f"License Key: {license_key}\n"
        f"Status: {status}"
    )


def _try_open_wa(url):
    import shutil
    import subprocess
    import webbrowser

    if shutil.which("xdg-open"):
        try:
            subprocess.Popen(
                ["xdg-open", url],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True
        except (OSError, subprocess.SubprocessError):
            pass

    try:
        webbrowser.open(url)
        return True
    except Exception:
        return False


def license_help(key=None):
    tree_print()
    tree_print(Panel(
        "[bold cyan]PR.SOCIAL • HELP CENTER[/bold cyan]\n\n"
        "[white]Panduan aktivasi lisensi:[/white]\n\n"
        "[bold yellow]01.[/bold yellow] Buka menu Lisensi / Beli Lisensi.\n"
        "[bold yellow]02.[/bold yellow] Pilih paket atau ambil trial.\n"
        "[bold yellow]03.[/bold yellow] Lisensi di-generate & diaktivasi otomatis via API.\n"
        "[bold yellow]04.[/bold yellow] Setelah aktif, Anda dapat mengakses menu utama.\n\n"
        "[dim]Akses menu hanya diberikan kepada lisensi yang tervalidasi aktif.[/dim]\n\n"
        f"[bold green]ADMIN CONTACT[/bold green]\n"
        f"{escape(ADMIN_CONTACT)}",
        border_style="bright_blue",
        title="[bold white]PUSAT BANTUAN[/bold white]",
        padding=(1, 2)
    ))
    if key:
        tree_print(Panel(
            f"[bold yellow]{escape(str(key))}[/bold yellow]",
            title="[bold cyan]LICENSE KEY ANDA[/bold cyan]",
            border_style="yellow"
        ))


def menu_buy_package():
    os.system("clear")
    tree_print(Panel(
        "[bold cyan]BELI LISENSI PANEL[/bold cyan]\n\n"
        + "\n".join(
            f"[bold yellow]{p['code']}.[/bold yellow] {p['label']} — "
            f"[bold green]Rp{p['price']:,}[/bold green]"
            for p in LICENSE_PACKAGES
        )
        + "\n\n[red]0.[/red] Kembali",
        border_style="bright_blue",
    ))
    choice = console.input(
        "[bold cyan]Pilih paket (A/B/C/D, 0 batal): [/bold cyan]").strip().upper()
    if choice == "0":
        return None
    pkg = next((p for p in LICENSE_PACKAGES if p["code"] == choice), None)
    if not pkg:
        tree_print("[bold red]Paket tidak valid.[/bold red]")
        console.input("\n[dim]Tekan Enter...[/dim]")
        return None

    order_id = build_order_id()
    tree_print(Panel(
        "[bold cyan]KONFIRMASI PEMBELIAN[/bold cyan]\n\n"
        f"[bold]Paket    :[/bold] {pkg['label']}\n"
        f"[bold]Durasi   :[/bold] {pkg['days']} hari\n"
        f"[bold]Harga    :[/bold] Rp{pkg['price']:,}\n"
        f"[bold]Order ID :[/bold] {order_id}\n\n"
        "[dim]Tekan Enter untuk konfirmasi, ketik 0 untuk batal.[/dim]",
        border_style="bright_blue",
    ))
    confirm = console.input("[bold cyan]Konfirmasi: [/bold cyan]").strip()
    if confirm == "0":
        tree_print("[yellow]Pembelian dibatalkan.[/yellow]")
        console.input("\n[dim]Tekan Enter...[/dim]")
        return None

    with console.status("[bold cyan]Generate lisensi via API...[/bold cyan]",
                        spinner="dots"):
        key, err = create_license(pkg["days"], use_device=False)
    if not key:
        tree_print(Panel(
            f"[bold red]GAGAL GENERATE LISENSI[/bold red]\n\n{escape(str(err))}",
            border_style="red",
        ))
        console.input("\n[dim]Tekan Enter...[/dim]")
        return False

    save_license(key, {"order_id": order_id, "package": pkg["label"],
                       "price": pkg["price"], "activated": False})

    time.sleep(3)
    message = build_order_message(order_id, pkg["label"], pkg["price"], key,
                                  status="Menunggu Konfirmasi Admin")
    wa_url = build_wa_link(message)

    tree_print(Panel(
        "[bold green]LISENSI BERHASIL DIBUAT[/bold green]\n\n"
        f"[bold]Order ID    :[/bold] {order_id}\n"
        f"[bold]Paket       :[/bold] {pkg['label']}\n"
        f"[bold]Harga       :[/bold] Rp{pkg['price']:,}\n"
        f"[bold]License Key :[/bold] {escape(key)}\n"
        f"[bold]Status      :[/bold] Menunggu Konfirmasi Admin\n\n"
        "[yellow]Lisensi BELUM aktif. Admin akan melakukan aktivasi manual "
        "via panel.[/yellow]",
        border_style="green",
    ))

    with console.status(
        "[bold cyan]Membuka WhatsApp via xdg-open...[/bold cyan]",
        spinner="dots",
    ):
        opened = _try_open_wa(wa_url)

    if opened:
        status_line = "[bold green]WhatsApp berhasil dibuka via xdg-open.[/bold green]"
    else:
        status_line = (
            "[bold yellow]xdg-open tidak tersedia / gagal. "
            "Salin link di bawah secara manual.[/bold yellow]"
        )

    tree_print(Panel(
        "[bold cyan]PESAN WHATSAPP UNTUK ADMIN[/bold cyan]\n\n"
        f"{escape(message)}\n\n"
        f"[dim]Link: {escape(wa_url)}[/dim]\n\n"
        f"{status_line}\n"
        "[yellow]Anda tetap harus menekan tombol Kirim di WhatsApp.[/yellow]",
        border_style="cyan",
    ))
    console.input("\n[dim]Tekan Enter untuk melanjutkan...[/dim]")
    return False
    
def menu_trial():
    os.system("clear")
    if is_trial_used():
        tree_print(Panel(
            "[bold red]TRIAL SUDAH PERNAH DIAMBIL[/bold red]\n\n"
            "[white]Perangkat ini sudah pernah mengambil trial.[/white]\n"
            "[yellow]Silakan beli lisensi untuk melanjutkan.[/yellow]",
            border_style="red",
        ))
        console.input("\n[dim]Tekan Enter...[/dim]")
        return False

    device_id = get_device_id()
    tree_print(Panel(
        "[bold cyan]AMBIL TRIAL 1 HARI[/bold cyan]\n\n"
        "[white]Trial gratis 1 hari untuk perangkat ini.[/white]\n"
        f"[bold]Device ID :[/bold] {escape(device_id)}\n\n"
        "[dim]Tekan Enter untuk konfirmasi, ketik 0 untuk batal.[/dim]",
        border_style="bright_blue",
    ))
    confirm = console.input("[bold cyan]Konfirmasi: [/bold cyan]").strip()
    if confirm == "0":
        tree_print("[yellow]Trial dibatalkan.[/yellow]")
        console.input("\n[dim]Tekan Enter...[/dim]")
        return None

    with console.status("[bold cyan]Generate lisensi trial via API...[/bold cyan]",
                        spinner="dots"):
        key, err = create_license(1, use_device=True, device_id=device_id)
    if not key:
        tree_print(Panel(
            f"[bold red]GAGAL GENERATE TRIAL[/bold red]\n\n{escape(str(err))}",
            border_style="red",
        ))
        console.input("\n[dim]Tekan Enter...[/dim]")
        return False

    with console.status("[bold cyan]Aktivasi trial via API...[/bold cyan]",
                        spinner="dots"):
        ok, act_res = activate_license(key)
    if not ok:
        tree_print(Panel(
            f"[bold red]AKTIVASI TRIAL GAGAL[/bold red]\n\n{escape(str(act_res))}",
            border_style="red",
        ))
        console.input("\n[dim]Tekan Enter...[/dim]")
        return False

    save_license(key, {"trial": True, "device_id": device_id})
    mark_trial_used()

    with console.status("[bold cyan]Validasi trial via API...[/bold cyan]",
                        spinner="dots"):
        status, info = validate_license(key, use_device=True)
    if status != "active":
        tree_print(Panel(
            f"[bold red]VALIDASI TRIAL GAGAL[/bold red]\n\n{escape(str(info))}",
            border_style="red",
        ))
        console.input("\n[dim]Tekan Enter...[/dim]")
        return False

    tree_print(Panel(
        "[bold green]TRIAL 1 HARI BERHASIL DIAKTIFKAN[/bold green]\n\n"
        f"[bold]License Key :[/bold] {escape(key)}\n"
        f"[bold]Device ID   :[/bold] {escape(device_id)}\n"
        f"[bold]Status      :[/bold] {escape(str(info.get('status', 'active')))}\n"
        f"[bold]Expires At  :[/bold] {escape(str(info.get('expires_at', '-')))}",
        border_style="green",
    ))
    console.input("\n[dim]Tekan Enter untuk melanjutkan...[/dim]")
    return True


def menu_license_center():
    while True:
        os.system("clear")
        current = load_license()
        tree_print(Panel(
            "[bold cyan]PUSAT LISENSI PR.SOCIAL BOT[/bold cyan]\n\n"
            f"[bold]License saat ini :[/bold] {escape(current or 'Belum ada')}\n\n"
            "[green]1.[/green] Beli Lisensi Panel\n"
            "[green]2.[/green] Ambil Trial 1 Hari\n"
            "[cyan]3.[/cyan] Informasi Lisensi\n"
            "[yellow]4.[/yellow] Pusat Bantuan\n"
            "[red]0.[/red] Kembali",
            border_style="bright_blue",
        ))
        choice = console.input("[bold cyan]Pilih menu: [/bold cyan]").strip()
        if choice == "0":
            return False
        if choice == "1":
            result = menu_buy_package()
            if result is True:
                return True
            continue
        if choice == "2":
            result = menu_trial()
            if result is True:
                return True
            continue
        if choice == "3":
            key = load_license()
            if not key:
                tree_print("[bold yellow]Belum ada lisensi tersimpan.[/bold yellow]")
            else:
                with console.status("[bold cyan]Validasi lisensi...[/bold cyan]",
                                    spinner="dots"):
                    status, info = validate_license(key)
                if status == "active":
                    tree_print(Panel(
                        "[bold green]LISENSI AKTIF[/bold green]\n\n"
                        f"[bold]Key        :[/bold] {escape(key)}\n"
                        f"[bold]Status     :[/bold] {escape(str(info.get('status', '-')))} \n"
                        f"[bold]Expires At :[/bold] {escape(str(info.get('expires_at', '-')))} \n"
                        f"[bold]Sisa Hari  :[/bold] {escape(str(info.get('days_remaining', '-')))}",
                        border_style="green",
                    ))
                else:
                    tree_print(Panel(
                        f"[bold red]LISENSI TIDAK AKTIF[/bold red]\n\n{escape(str(info))}",
                        border_style="red",
                    ))
            console.input("\n[dim]Tekan Enter...[/dim]")
            continue
        if choice == "4":
            license_help(load_license())
            console.input("\n[dim]Tekan Enter...[/dim]")
            continue
        tree_print("[bold red]Pilihan tidak tersedia.[/bold red]")
        time.sleep(1)


def license_gate():
    os.system("clear")
    tree_print(Panel(
        "[bold cyan]PR.SOCIAL BOT • LICENSE GATE[/bold cyan]\n"
        "[white]LICENSE PROTECTION SYSTEM[/white]\n\n"
        "[dim]Secure license verification via SllowlyXynraa API[/dim]",
        border_style="bright_blue",
        padding=(1, 2)
    ))

    key = load_license()
    is_trial = False
    try:
        data = json.loads(LICENSE_FILE.read_text(encoding="utf-8"))
        is_trial = bool(data.get("trial"))
    except (OSError, ValueError, AttributeError):
        pass

    if key:
        with console.status("[bold cyan]Memeriksa lisensi...[/bold cyan]",
                            spinner="dots"):
            status, info = validate_license(key, use_device=is_trial)
        if status == "active":
            tree_print(Panel(
                "[bold green]LICENSE VERIFIED[/bold green]\n\n"
                "[white]Lisensi aktif. Akses menu utama diberikan.[/white]",
                border_style="green",
                padding=(1, 2)
            ))
            time.sleep(1)
            return True
        if status == "error":
            tree_print(Panel(
                f"[bold red]SERVER LISENSI TIDAK DAPAT DIAKSES[/bold red]\n\n"
                f"{escape(str(info))}",
                border_style="red",
            ))
            if console.input(
                "\n[cyan]1.[/cyan] Coba lagi  [red]0.[/red] Keluar: "
            ).strip() == "1":
                time.sleep(2)
                return license_gate()
            return False
        tree_print(Panel(
            f"[bold yellow]LISENSI TIDAK AKTIF[/bold yellow]\n\n{escape(str(info))}\n\n"
            "[white]Mengarahkan ke menu pembelian...[/white]",
            border_style="yellow",
        ))
        time.sleep(2)
        return menu_license_center()

    tree_print(Panel(
        "[bold yellow]BELUM ADA LISENSI[/bold yellow]\n\n"
        "[white]Silakan beli lisensi atau ambil trial gratis.[/white]",
        border_style="yellow",
    ))
    time.sleep(1)
    return menu_license_center()

PROFILE_NAME = None
WALLET_ADDRESS = None
USE_OLD_DATABASE = False
# Data worker dari backup lama berbentuk {total_worker, workers:[...]}
LEGACY_WORKER_DATA = []
PROFILE_DB_DIR = Path(__file__).resolve().parent
def get_profile_database(profile_name: str) -> Path:
    global PROFILE_DATABASE_PATH

    if PROFILE_DATABASE_PATH is not None:
        return PROFILE_DATABASE_PATH

    safe_name = re.sub(
        r"[^a-zA-Z0-9_.-]",
        "",
        str(profile_name).strip().lower()
    ).strip(".")

    if not safe_name:
        raise ValueError("Username profil tidak valid.")

    return PROFILE_DB_DIR / f".{safe_name}"


def load_profile_database():
    if not PROFILE_NAME:
        return {}

    database = get_profile_database(PROFILE_NAME)

    try:
        data = json.loads(database.read_text(encoding="utf-8"))

        if not isinstance(data, dict):
            return {}

        stored_profile = str(data.get("profile") or "").strip().lower().lstrip("@")
        if stored_profile and stored_profile != PROFILE_NAME.lower():
            return {}

        return data

    except (OSError, ValueError, AttributeError):
        return {}


def save_profile_database(data):
    if not PROFILE_NAME:
        raise RuntimeError("Profil PR Social belum terdeteksi.")

    database = get_profile_database(PROFILE_NAME)
    database.parent.mkdir(parents=True, exist_ok=True)

    data["profile"] = PROFILE_NAME

    temp = database.with_name(database.name + ".tmp")

    temp.write_text(
        json.dumps(data, indent=4, ensure_ascii=False),
        encoding="utf-8"
    )

    os.replace(temp, database)

    try:
        os.chmod(database, 0o600)
    except OSError:
        pass


def save_profile_cookies(pr_cookies, ig_cookies):
    data = load_profile_database()

    data["cookies"] = {
        "pr_social": dict(pr_cookies),
        "instagram": dict(ig_cookies)
    }

    save_profile_database(data)


def load_profile_cookies():
    data = load_profile_database()
    cookies = data.get("cookies", {})

    if not isinstance(cookies, dict):
        return {}, {}

    pr = cookies.get("pr_social", {})
    ig = cookies.get("instagram", {})

    if not isinstance(pr, dict):
        pr = {}

    if not isinstance(ig, dict):
        ig = {}

    return dict(pr), dict(ig)


def setup_profile_wallet():
    """Wallet selalu dibaca langsung dari endpoint /wallet."""
    global WALLET_ADDRESS
    try:
        WALLET_ADDRESS, _details = get_wallet_address_from_api(session, PAYOUT_METHOD)
        tree_print(Panel(
            "[bold green]WALLET OTOMATIS TERDETEKSI[/bold green]\n\n"
            f"[bold]Profil[/bold] : {escape(str(PROFILE_NAME or '-'))}\n"
            f"[bold]Method[/bold] : {escape(PAYOUT_METHOD)}\n"
            f"[bold]Wallet[/bold] : {escape(WALLET_ADDRESS)}",
            border_style="green",
        ))
        return True
    except (requests.RequestException, ValueError, RuntimeError) as exc:
        tree_print(Panel(
            f"[bold red]GAGAL MENDETEKSI WALLET DARI API[/bold red]\n{escape(str(exc))}",
            border_style="red",
        ))
        return False


def generate_license():
    if not SLX_API_KEY:
        return None, "Admin API key belum dikonfigurasi."

    payload = {
        "name": f"PR BOT - {os.getenv('USER', 'User')}",
        "duration": 30,
        "duration_unit": "days",
        "max_devices": 1,
        "expiration_mode": "from_activation"
    }

    try:
        response = requests.post(
            f"{SLX_BASE_URL}/licenses",
            headers={
                "Authorization": f"Bearer {SLX_API_KEY}",
                "Content-Type": "application/json"
            },
            json=payload,
            timeout=LICENSE_TIMEOUT
        )

        result = response.json()

        if response.status_code not in (200, 201) or not result.get("success"):
            return None, result.get("message", "Gagal membuat lisensi.")

        license_data = result.get("license", result.get("data", {}))
        key = license_data.get("license_key")

        if not key:
            return None, "License key tidak ditemukan pada respons server."

        save_license(key)
        return key, None

    except requests.RequestException:
        return None, "Tidak dapat terhubung ke server lisensi."
    except ValueError:
        return None, "Respons server tidak valid."


def verify_license(key):
    global SLX_LICENSE_INFO

    if not SLX_API_KEY:
        return "error", "Admin API key belum dikonfigurasi."

    try:
        response = requests.get(
            f"{SLX_BASE_URL}/licenses/{quote(str(key), safe='')}",
            headers={
                "Authorization": f"Bearer {SLX_API_KEY}",
                "Accept": "application/json"
            },
            timeout=LICENSE_TIMEOUT
        )

        if response.status_code != 200:
            return "invalid", "Lisensi tidak ditemukan."

        result = response.json()
        license_data = result.get("license") or result.get("data") or {}

        if not result.get("success"):
            return "invalid", "Lisensi gagal diverifikasi."

        status = str(license_data.get("status", "")).lower()

        if status == "active":
            SLX_LICENSE_INFO = dict(license_data)
            SLX_LICENSE_INFO["license_key"] = key
            SLX_LICENSE_INFO["status"] = status
            return "active", "Lisensi telah disetujui admin."

        if status in ("pending", "inactive", "unverified"):
            return "pending", "Menunggu verifikasi admin."

        return "invalid", f"Status lisensi: {status or 'unknown'}"

    except requests.RequestException:
        return "error", "Koneksi ke server lisensi gagal."
    except ValueError:
        return "error", "Respons server tidak valid."


def license_help(key):
    tree_print()
    tree_print(Panel(
        "[bold cyan]PR.SOCIAL • HELP CENTER[/bold cyan]\n\n"
        "[white]Panduan aktivasi lisensi:[/white]\n\n"
        "[bold yellow]01.[/bold yellow] Salin license key.\n"
        "[bold yellow]02.[/bold yellow] Kirim license key kepada admin.\n"
        "[bold yellow]03.[/bold yellow] Tunggu admin melakukan verifikasi.\n"
        "[bold yellow]04.[/bold yellow] Jalankan ulang program setelah disetujui.\n\n"
        "[dim]Akses menu hanya diberikan kepada lisensi "
        "yang sudah diverifikasi admin.[/dim]\n\n"
        f"[bold green]ADMIN CONTACT[/bold green]\n"
        f"{escape(ADMIN_CONTACT)}",
        border_style="bright_blue",
        title="[bold white]PUSAT BANTUAN[/bold white]",
        padding=(1, 2)
    ))

    tree_print(Panel(
        f"[bold yellow]{escape(str(key))}[/bold yellow]",
        title="[bold cyan]LICENSE KEY ANDA[/bold cyan]",
        border_style="yellow"
    ))


def parse_netscape_cookies(file_path: str) -> Dict[str, str]:
    """Membaca cookies Netscape untuk PR Social maupun Instagram, termasuk #HttpOnly_."""
    cookies = {}

    if not os.path.isfile(file_path):
        raise FileNotFoundError(f"File cookies tidak ditemukan: {file_path}")

    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.rstrip("\r\n")
            if not line.strip():
                continue

            # Baris #HttpOnly_ tetap merupakan data cookie, bukan komentar.
            if line.startswith("#HttpOnly_"):
                line = line[len("#HttpOnly_"):]
            elif line.lstrip().startswith("#"):
                continue

            # Netscape standar memakai TAB; split(None, 6) juga menerima
            # file hasil ekspor yang memakai spasi dan menjaga spasi di value.
            parts = line.split("\t")
            if len(parts) < 7:
                parts = line.split(None, 6)

            if len(parts) >= 7:
                name = parts[5].strip()
                value = parts[6].strip()
                if name:
                    cookies[name] = value

    return cookies


def parse_json_cookies(file_path: str) -> Dict[str, str]:
    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        data = json.load(f)
    cookies = {}

    def extract(obj):
        if isinstance(obj, dict):
            if "name" in obj and "value" in obj:
                cookies[str(obj["name"])] = str(obj["value"])
            else:
                for k, v in obj.items():
                    if isinstance(v, str) and k != "cookies":
                        cookies[k] = v
                    elif isinstance(v, (dict, list)):
                        extract(v)
        elif isinstance(obj, list):
            for item in obj:
                extract(item)

    if isinstance(data, dict) and "cookies" in data:
        extract(data["cookies"])
    else:
        extract(data)
    return cookies


def parse_raw_cookie_string(cookie_str: str) -> Dict[str, str]:
    cookies = {}
    for pair in cookie_str.split(";"):
        pair = pair.strip()
        if "=" in pair:
            name, value = pair.split("=", 1)
            name = name.strip()
            value = value.strip()
            if name:
                cookies[name] = value
    return cookies


def clean_cookies(cookies: Dict[str, str]) -> Dict[str, str]:
    cleaned = {}
    for k, v in cookies.items():
        k = str(k).strip()
        v = str(v).strip()
        if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
            v = v[1:-1]
        if k and v:
            cleaned[k] = v
    return cleaned


def load_cookies_file(file_path: str) -> Dict[str, str]:
    if not os.path.isfile(file_path):
        raise FileNotFoundError(f"File cookies tidak ditemukan: {file_path}")
    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        content = f.read().strip()
    if not content:
        raise ValueError("File cookies kosong.")
    if content.startswith("{") or content.startswith("["):
        try:
            return clean_cookies(parse_json_cookies(file_path))
        except json.JSONDecodeError:
            pass
    # Kenali format Netscape dari header maupun baris #HttpOnly_,
    # sehingga file PR Social dan Instagram diproses dengan parser yang sama.
    first_lines = "\n".join(content.splitlines()[:8]).lower()
    is_netscape = (
        "netscape http cookie file" in first_lines
        or "#httponly_" in content.lower()
        or "\t" in content
    )
    if is_netscape:
        parsed = clean_cookies(parse_netscape_cookies(file_path))
        if parsed:
            return parsed
    return clean_cookies(parse_raw_cookie_string(content))


def extract_pr_social_cookies(all_cookies: Dict[str, str]) -> Dict[str, str]:
    result = {}
    if "kd" in all_cookies:
        result["kd"] = all_cookies["kd"]
    if "token" in all_cookies:
        result["token"] = all_cookies["token"]
    if "door" in all_cookies:
        result["door"] = all_cookies["door"]
    return result


def extract_instagram_cookies(all_cookies: Dict[str, str]) -> Dict[str, str]:
    needed = [
        "csrftoken", "datr", "dpr", "ds_user_id", "ig_did",
        "mid", "rur", "sessionid", "wd", "ig_zbd_verdict",
        "ps_l", "ps_n",
    ]
    result = {}
    for key in needed:
        if key in all_cookies:
            result[key] = all_cookies[key]
    return result


def load_all_cookies_files() -> tuple:
    os.system("clear");tree_print(Panel(
        "[bold white]LOAD COOKIES[/bold white]\n"
        "[bold grey]Masukkan path file cookies untuk PR Social dan Instagram.[/bold grey]",
        border_style="bright_blue",
    ))
    pr_file = console.input(
        "[bold white]Path file cookies PR Social: [/bold white]"
    ).strip()
    pr_cookies = {}
    if pr_file:
        try:
            raw = load_cookies_file(pr_file)
            pr_cookies = extract_pr_social_cookies(raw)
            if not pr_cookies.get("token"):
                tree_print("[yellow]⚠️ Cookie 'token' PR Social tidak ditemukan.[/yellow]")
        except Exception as e:
            tree_print(f"[red]Gagal memuat file PR Social: {e}[/red]")
    else:
        kd = getpass("Cookie kd: ").strip()
        token = getpass("Cookie token: ").strip()
        if kd:
            pr_cookies["kd"] = kd
        if token:
            pr_cookies["token"] = token

    ig_file = console.input(
        "[bold white]Path file cookies Instagram: [/bold white]"
    ).strip()
    ig_cookies = {}
    if ig_file:
        try:
            raw = load_cookies_file(ig_file)
            ig_cookies = extract_instagram_cookies(raw)
            if not ig_cookies:
                tree_print("[yellow]⚠️ Tidak ditemukan cookie Instagram yang dikenali.[/yellow]")
        except Exception as e:
            tree_print(f"[red]Gagal memuat file Instagram: {e}[/red]")
    else:
        tree_print("[dim]Input manual cookie Instagram (csrftoken, sessionid, ds_user_id, dll)[/dim]")
        tree_print("[dim]Format: name=value; name2=value2[/dim]")
        raw_str = console.input("[bold cyan]Cookie string Instagram: [/bold cyan]").strip()
        if raw_str:
            ig_cookies = extract_instagram_cookies(parse_raw_cookie_string(raw_str))

    return pr_cookies, ig_cookies

def has_any_database() -> bool:
    db_dir = ACTIVE_DATABASE_DIR
    if (db_dir / "workers.json").is_file() or list(db_dir.glob("*.json")) or list(db_dir.glob("pr_social_*.json")):
        return True
    for p in db_dir.iterdir():
        if p.is_file() and p.name.startswith("."):
            if p.name not in (".pr_license",):
                return True
    return False


def build_account_table(workers: list, license_info: dict):
    lines = ["[bold white]ACCOUNT INFO[/bold white]"]
    for w in workers:
        lines.append(
            f"[bold white]Worker W{w.get('worker_id', '-')} : {escape(str(w.get('username', '-')))}\n"
            f"Saldo : {escape(str(w.get('balance', '0')))} | Success : {w.get('approved', 0)} | Reject : {w.get('rejected', 0)}\n"
            f"Database : pr_social_{w.get('worker_id', '-')}.json[/bold white]"
        )
    lines.append(f"[bold white]License : {escape(str(license_info.get('license_key', '-')))} | {escape(str(license_info.get('status', '-')).upper())}[/bold white]")
    return Panel("\n\n".join(lines), border_style="bright_blue", expand=True, padding=(0, 1))


def _available_worker_databases():
    """Kembalikan database JSON valid beserta jumlah worker-nya."""
    items = []
    for candidate in sorted(BASE_DIR.glob("*.json"), key=lambda p: p.name.lower()):
        try:
            payload = json.loads(candidate.read_text(encoding="utf-8"))
            if not isinstance(payload, dict) or not isinstance(payload.get("workers"), list):
                continue
            total = len(payload.get("workers", []))
            items.append((candidate, total))
        except (OSError, ValueError, TypeError):
            continue
    return items


def _activate_worker_database(database: Path):
    global ACTIVE_DATABASE_DIR, ACTIVE_DATABASE_FILE
    import worker_manager
    ACTIVE_DATABASE_DIR = database.parent
    ACTIVE_DATABASE_FILE = database
    worker_manager.BASE_DIR = database.parent
    worker_manager.DATABASE_FILE = database


def _create_worker_database():
    raw_name = console.input("[bold cyan]Nama database baru (tanpa .json): [/bold cyan]").strip()
    db_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", raw_name).strip("_-")
    if not db_name:
        tree_print("[bold red]Nama database tidak valid.[/bold red]")
        return None
    database = BASE_DIR / f"{db_name}.json"
    if database.exists():
        tree_print(f"[bold red]Database {escape(database.name)} sudah ada. Gunakan menu Database Tersedia.[/bold red]")
        return None
    payload = {"database_name": db_name, "total_worker": 0, "workers": []}
    temp = database.with_name(database.name + ".tmp")
    temp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, database)
    try:
        os.chmod(database, 0o600)
    except OSError:
        pass
    _activate_worker_database(database)
    tree_print(Panel(
        f"[bold green]DATABASE BARU BERHASIL DIBUAT[/bold green]\n\nNama: {escape(db_name)}\nFile: {escape(database.name)}\nTotal worker: 0",
        border_style="green",
    ))
    return database


def _choose_database_from_list():
    databases = _available_worker_databases()
    if not databases:
        tree_print("[bold yellow]Belum ada database tersedia. Buat database baru terlebih dahulu.[/bold yellow]")
        return None
    lines = ["[bold white]DAFTAR DATABASE TERSEDIA[/bold white]"]
    for index, (path, count) in enumerate(databases, 1):
        active_mark = " [green](AKTIF)[/green]" if ACTIVE_DATABASE_FILE and path.resolve() == ACTIVE_DATABASE_FILE.resolve() else ""
        lines.append(f"[bold white]{index}. {escape(path.name)}[/bold white]  | Total worker: [cyan]{count}[/cyan]{active_mark}")
    tree_print(Panel("\n".join(lines), border_style="bright_blue", expand=True))
    choice = console.input("[bold cyan]Pilih nomor database: [/bold cyan]").strip()
    if not choice.isdigit() or not (1 <= int(choice) <= len(databases)):
        tree_print("[bold red]Pilihan database tidak valid.[/bold red]")
        return None
    selected = databases[int(choice) - 1][0]
    _activate_worker_database(selected)
    tree_print(Panel(
        f"[bold green]DATABASE AKTIF DIPILIH[/bold green]\n\nFile: {escape(selected.name)}\nTotal worker: {databases[int(choice)-1][1]}",
        border_style="green",
    ))
    return selected


def _run_database_login(login_choice: str):
    """Jalankan satu atau bulk login pada database yang sedang aktif."""
    import worker_manager
    from worker_manager import login_single_worker, login_bulk_workers
    if not ACTIVE_DATABASE_FILE or not ACTIVE_DATABASE_FILE.is_file():
        tree_print("[bold red]Pilih Database Tersedia atau Buat Database Baru terlebih dahulu.[/bold red]")
        return False
    worker_manager.BASE_DIR = ACTIVE_DATABASE_FILE.parent
    worker_manager.DATABASE_FILE = ACTIVE_DATABASE_FILE
    if login_choice == "1":
        result = login_single_worker()
        if result:
            tree_print(Panel(
                f"[bold green]WORKER BERHASIL DISIMPAN[/bold green]\n\n"
                f"Worker : W{result.get('worker_id', '-')}\n"
                f"Database : {escape(result['file'])}\n"
                f"Username : @{escape(result['profile'])}\n"
                f"Wallet : {escape(result.get('wallet_address') or '-')}",
                border_style="green",
            ))
            return True
    elif login_choice == "2":
        result = login_bulk_workers()
        if result:
            tree_print(Panel(
                f"[bold green]{len(result)} WORKER BERHASIL DISIMPAN[/bold green]\n"
                f"Database: {escape(ACTIVE_DATABASE_FILE.name)}",
                border_style="green",
            ))
            return True
    return False


def cookies_login_menu() -> bool:
    import worker_manager
    global ACTIVE_DATABASE_DIR, ACTIVE_DATABASE_FILE, USE_OLD_DATABASE

    worker_manager.BASE_DIR = ACTIVE_DATABASE_DIR
    worker_manager.DATABASE_FILE = ACTIVE_DATABASE_FILE

    while True:
        os.system("clear")
        active_label = ACTIVE_DATABASE_FILE.name if ACTIVE_DATABASE_FILE else "Belum dipilih"
        active_count = 0
        if ACTIVE_DATABASE_FILE and ACTIVE_DATABASE_FILE.is_file():
            try:
                active_payload = json.loads(ACTIVE_DATABASE_FILE.read_text(encoding="utf-8"))
                active_count = len(active_payload.get("workers", []))
            except (OSError, ValueError, TypeError):
                active_count = 0
        tree_print(Panel(
            "[bold cyan]SLLOWLY AUTO BOTS[/bold cyan]\n[dim]COOKIES LOGIN & DATABASE MANAGER[/dim]",
            border_style="bright_blue",
        ))
        tree_print(Panel(
            "[bold white]MENU LOGIN[/bold white]\n\n"
            "[green]1.[/green] Login Cookies 1 Worker\n"
            "[green]2.[/green] Login Cookies Bulk Worker\n"
            "[cyan]3.[/cyan] Gunakan Database Tersedia\n"
            "[magenta]4.[/magenta] Buat Database Baru\n\n"
            f"[dim]Database aktif: {escape(active_label)} | Total worker: {active_count}[/dim]\n"
            "[red]0.[/red] Keluar",
            border_style="bright_blue",
        ))
        choice = console.input("[bold cyan]Pilih menu: [/bold cyan]").strip()

        if choice == "1":
            if _run_database_login("1"):
                USE_OLD_DATABASE = True
                return True
            console.input("\n[dim]Tekan Enter untuk kembali...[/dim]")
        elif choice == "2":
            if _run_database_login("2"):
                USE_OLD_DATABASE = True
                return True
            console.input("\n[dim]Tekan Enter untuk kembali...[/dim]")
        elif choice == "3":
            selected = _choose_database_from_list()
            if selected:
                try:
                    selected_payload = json.loads(selected.read_text(encoding="utf-8"))
                    selected_total = len(selected_payload.get("workers", []))
                except (OSError, ValueError, TypeError):
                    selected_total = 0
                if selected_total == 0:
                    tree_print(Panel(
                        "[yellow]Database ini masih kosong.[/yellow]\n\n"
                        "[green]1.[/green] Login Cookies Single Worker\n"
                        "[green]2.[/green] Login Cookies Bulk Worker",
                        border_style="yellow",
                    ))
                    mode = console.input("[bold cyan]Pilih metode login: [/bold cyan]").strip()
                    if mode in ("1", "2") and _run_database_login(mode):
                        USE_OLD_DATABASE = True
                        return True
                    console.input("\n[dim]Tekan Enter untuk kembali...[/dim]")
                    continue
                USE_OLD_DATABASE = True
                return True
            console.input("\n[dim]Tekan Enter untuk kembali...[/dim]")
        elif choice == "4":
            selected = _create_worker_database()
            if not selected:
                console.input("\n[dim]Tekan Enter untuk kembali...[/dim]")
                continue
            tree_print(Panel(
                "[bold white]PILIH METODE LOGIN[/bold white]\n\n"
                "[green]1.[/green] Login Cookies Single Worker\n"
                "[green]2.[/green] Login Cookies Bulk Worker\n"
                "[red]0.[/red] Kembali ke menu utama",
                border_style="bright_blue",
            ))
            mode = console.input("[bold cyan]Pilih metode login: [/bold cyan]").strip()
            if mode in ("1", "2") and _run_database_login(mode):
                USE_OLD_DATABASE = True
                return True
            if mode == "0":
                continue
            console.input("\n[dim]Database tetap dibuat. Tekan Enter untuk kembali...[/dim]")
        elif choice == "0":
            return False
        else:
            tree_print("[bold red]Pilihan tidak tersedia.[/bold red]")
            time.sleep(1)

P = "[bold white]"
G = "[bold green]"
M = "[bold magenta]"
R = "[bold red]"
Y = "[bold yellow]"

COOKIES = {}
IG_COOKIES = {}
session = requests.Session()
session.headers.update({
    "accept": "*/*",
    "content-type": "application/json",
    "origin": BASE_URL,
    "referer": BASE_URL + "/tasks",
    "user-agent": (
        "Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 "
        "Chrome/139.0.0.0 Mobile Safari/537.36"
    ),
})

def init_pr_session(cookies: Dict[str, str]):
    global COOKIES
    COOKIES = cookies
    session.cookies.clear()
    session.cookies.update(cookies)

def save_social_account_id(result):
    global SOCIAL_ACCOUNT_ID

    completion = result.get("completion") or {}
    detected_id = completion.get("social_account_id")

    if detected_id is None:
        return False

    try:
        SOCIAL_ACCOUNT_ID = int(detected_id)
    except (TypeError, ValueError):
        return False
    return True
  
def display_status_label(status, context="general"):
    raw = str(status or "-").strip().lower()

    if raw == "queue":
        if context == "withdraw":
            return "Dalam antrean"
        if context == "follow":
            return "Sedang ditinjau"

    return str(status or "-")


def telegram_send_task(task, check_result=None, follow_result=None, verify_result=None):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return

    username = task.get("target_username") or ""
    link = task.get("target_url") or ""
    reward = (
        task.get("worker_reward")
        or task.get("cost_per_task")
        or task.get("reward")
        or "0"
    )

    if username and not str(username).startswith("@") and username != "Tidak tersedia":
        username_display = "@" + str(username)
    else:
        username_display = str(username) if username else "Tidak tersedia"

    lines = [
        "✅ <b>TASK BERHASIL DIAMBIL</b>",
        "",
        f"📌 <b>Tugas</b>    : Instagram Follow",
        f"💰 <b>Reward</b>   : {reward}",
        f"🔗 <b>Link</b>     : {link}",
        f"👤 <b>Username</b> : {username_display}",
    ]

    if isinstance(check_result, dict) and check_result:
        lines.append("")
        lines.append("🔍 <b>API Check</b>")
        api_status = check_result.get("code") or check_result.get("status") or "-"
        lines.append(f"   • Status   : {display_status_label(api_status, 'follow')}")
        lines.append(f"   • Eligible : {check_result.get('eligible', '-')}")
        lines.append(f"   • Account  : {check_result.get('account') or '-'}")
        if check_result.get("wait_min") is not None:
            lines.append(f"   • Wait     : {check_result['wait_min']} menit")

    if isinstance(follow_result, dict) and follow_result:
        lines.append("")
        lines.append("🤖 <b>Auto Follow Instagram</b>")
        if follow_result.get("success"):
            lines.append("   • Status   : ✅ BERHASIL FOLLOW")
            lines.append(f"   • Following: {follow_result.get('following')}")
            if follow_result.get("user_id"):
                lines.append(f"   • User ID  : {follow_result['user_id']}")
        else:
            lines.append("   • Status   : ❌ GAGAL")
            if follow_result.get("error"):
                lines.append(f"   • Error    : {follow_result['error']}")

    if isinstance(verify_result, dict) and verify_result:
        lines.append("")
        lines.append("🔎 <b>Periksa Follow Saya</b>")
        lines.append(f"   • Verified : {verify_result.get('verified')}")
        if verify_result.get("attempts") is not None:
            lines.append(f"   • Attempts : {verify_result['attempts']}")
        if verify_result.get("code") is not None:
            lines.append(f"   • HTTP     : {verify_result['code']}")

    text = "\n".join(lines)

    keyboard = {
        "inline_keyboard": [
            [
                {
                    "text": "🚀 Ikuti Sekarang",
                    "url": link if link else "https://pr.social/tasks",
                }
            ]
        ]
    }

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "reply_markup": keyboard,
        "disable_web_page_preview": True,
    }

    try:
        requests.post(url, json=payload, timeout=15)
    except requests.RequestException:
        pass


def get_json(response):
    try:
        return response.json()
    except ValueError:
        return {"error": "Respons bukan JSON", "body": response.text[:1000]}



def fetch_wallet_details_with(session_obj, cookies=None):
    """Ambil alamat payout dan riwayat terbaru dari cab-data halaman /wallet."""
    headers = dict(WALLET_HEADERS)
    headers["referer"] = BASE_URL + "/wallet"
    response = session_obj.get(
        BASE_URL + "/wallet", headers=headers, cookies=cookies,
        timeout=30, allow_redirects=True,
    )
    if response.status_code != 200:
        raise RuntimeError(f"HTTP {response.status_code} saat membaca halaman wallet")
    match = re.search(
        r'<script[^>]*id=["\']cab-data["\'][^>]*>(.*?)</script>',
        response.text, re.DOTALL | re.IGNORECASE,
    )
    if not match:
        raise ValueError("cab-data tidak ditemukan pada halaman wallet")
    payload = json.loads(match.group(1))
    page = payload.get("page") or {}
    withdraw = page.get("withdraw") or {}
    addresses = withdraw.get("addresses") or {}
    payouts = page.get("payouts") or {}
    hot = payouts.get("hot") or []
    if not isinstance(addresses, dict) or not isinstance(hot, list):
        raise ValueError("Struktur data wallet tidak valid")
    return {"withdraw": withdraw, "addresses": addresses, "payouts": hot,
            "balance": page.get("balance"), "user": (payload.get("frame") or {}).get("user") or {}}


def get_wallet_address_from_api(session_obj, method=PAYOUT_METHOD, cookies=None):
    details = fetch_wallet_details_with(session_obj, cookies)
    item = (details.get("addresses") or {}).get(method) or {}
    address = item.get("address") if isinstance(item, dict) else None
    if not address:
        address = ((details.get("withdraw") or {}).get("last") or {}).get(method)
    address = str(address or "").strip()
    if not address:
        raise ValueError(f"Wallet {method} belum terdaftar di akun PR.SOCIAL")
    return address, details


def extract_tasks(data):
    found = {}

    def first_value(obj, keys):
        for key in keys:
            value = obj.get(key)
            if value not in (None, ""):
                return value
        return None

    def scan(obj):
        if isinstance(obj, dict):
            task_id = first_value(obj, ("id", "task_id"))
            url = first_value(obj, ("target_url", "profile_url", "instagram_url", "url"))
            username = first_value(obj, ("target_username", "username", "instagram_username"))
            platform = first_value(obj, ("platform", "net", "network"))
            action = first_value(obj, ("action", "task_type", "type"))

            platform_ok = platform is None or str(platform).lower() in ("instagram", "ig")
            action_ok = action is None or str(action).lower() in ("follow", "instagram_follow")
            has_task_data = any(k in obj for k in (
                "target_url", "profile_url", "instagram_url", "target_username",
                "username", "worker_reward", "cost_per_task", "reward", "task_id"
            ))

            if task_id is not None and has_task_data and platform_ok and action_ok:
                task = dict(obj)
                task["id"] = task_id
                if url and not task.get("target_url"):
                    task["target_url"] = url
                if username and not task.get("target_username"):
                    task["target_username"] = username
                found[str(task_id)] = task

            for value in obj.values():
                if isinstance(value, (dict, list)):
                    scan(value)
        elif isinstance(obj, list):
            for item in obj:
                scan(item)

    scan(data)
    return list(found.values())


def reward_value(task):
    try:
        return float(
            task.get("worker_reward")
            or task.get("cost_per_task")
            or task.get("reward")
            or 0
        )
    except (TypeError, ValueError):
        return 0.0


def get_all_tasks():
    all_tasks = {}
    previous_signature = None

    for page in range(1, MAX_PAGES + 1):
        params = {
            "sort": "reward",
            "p": str(page),
            "net": "instagram",
            "action": "follow",
        }

        response = None
        for attempt in range(2):
            try:
                response = session.get(
                    BASE_URL + "/api/cabinet/tasks/list",
                    params=params,
                    timeout=30,
                )
                data = get_json(response)
                if response.status_code == 200:
                    break
            except requests.RequestException:
                data = None

            if attempt == 0:
                time.sleep(2)

        if response is None or response.status_code != 200:
            break

        page_tasks = extract_tasks(data)
        if not page_tasks:
            break

        signature = tuple(sorted(str(task["id"]) for task in page_tasks))
        if signature == previous_signature:
            break
        previous_signature = signature

        for task in page_tasks:
            all_tasks[str(task["id"])] = task

    return sorted(all_tasks.values(), key=reward_value, reverse=True)


def start_task(task_id):
    payload = {}
    if SOCIAL_ACCOUNT_ID is not None:
        payload["social_account_id"] = SOCIAL_ACCOUNT_ID
    response = session.post(
        f"{BASE_URL}/api/tasks/{task_id}/start",
        json=payload,
        timeout=30,
    )
    return response.status_code, get_json(response)

def api_check(task_id):
    response = session.post(
        f"{BASE_URL}/api/tasks/{task_id}/api-check",
        json={},
        timeout=30,
    )
    return response.status_code, get_json(response)

def cancel_task(task_id):
    response = session.post(
        f"{BASE_URL}/api/tasks/{task_id}/cancel",
        json={},
        timeout=30,
    )
    result = get_json(response)
    accepted = (
        200 <= response.status_code < 300
        and isinstance(result, dict)
        and result.get("ok") is True
    )
    if isinstance(result, dict):
        result["cancel_accepted"] = accepted
    return response.status_code, result

def _api_check_is_verified(result: dict) -> bool:
    if not isinstance(result, dict):
        return False
    raw_code = str(result.get("code") or result.get("status") or "").strip().lower()
    if any(m in raw_code for m in ("ok", "success", "paid", "approved", "following", "verified", "done", "complete")):
        return True
    if raw_code in ("queued", "queue", "pending", "wait", "waiting", "not_active"):
        return True
    return bool(result.get("ok") is True and result.get("eligible") is True)


def check_follow_status(task_id, proses, sukses, skip):
    last_result = None
    last_code = None

    for attempt in range(1, VERIFY_RETRIES + 1):
        with console.status(
            progress_text(proses, sukses, skip, f"Periksa follow saya ({attempt}/{VERIFY_RETRIES})..."),
            spinner="dots",
        ):
            code, result = api_check(task_id)

        last_code = code
        last_result = result if isinstance(result, dict) else None

        if 200 <= code < 300 and isinstance(result, dict):
            raw_code = str(result.get("code") or result.get("status") or "").strip().lower()
            if raw_code in ("queued", "queue", "pending", "wait", "waiting", "not_active"):
                return {
                    "verified": False,
                    "attempts": attempt,
                    "code": code,
                    "found": result.get("found"),
                    "status_code": result.get("code"),
                    "pending": True,
                }

            if _api_check_is_verified(result):
                return {
                    "verified": True,
                    "attempts": attempt,
                    "code": code,
                    "found": result.get("found"),
                    "status_code": result.get("code"),
                }

        if attempt < VERIFY_RETRIES:
            wait = random.randint(*VERIFY_WAIT)
            with console.status(
                progress_text(proses, sukses, skip, f"Periksa follow saya ({attempt}/{VERIFY_RETRIES}) - tunggu {wait}s"),
                spinner="dots",
            ):
                time.sleep(wait)

    return {
        "verified": False,
        "attempts": VERIFY_RETRIES,
        "code": last_code,
        "found": (last_result or {}).get("found"),
        "status_code": (last_result or {}).get("code"),
    }
    
FALLBACK_FB_DTSG = 'NAfznJoXV0BYEU7tMw4csf5ysVm5PDQBPZAxwhdYeaH1cHgMqrJDb_g:17843671327157124:1797839556'
FALLBACK_LSD = 'zG5zEZS5Rv2QGkvJqMSLCV'
FALLBACK_DOC_ID_FOLLOW = '26508036048874888'
IG_HEADERS_BASE = {
    'authority': 'www.instagram.com',
    'accept': '*/*',
    'accept-language': 'id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7',
    'content-type': 'application/x-www-form-urlencoded',
    'origin': 'https://www.instagram.com',
    'sec-ch-prefers-color-scheme': 'dark',
    'sec-ch-ua': '"Chromium";v="139", "Not;A=Brand";v="99"',
    'sec-ch-ua-full-version-list': '"Chromium";v="139.0.7339.0", "Not;A=Brand";v="99.0.0.0"',
    'sec-ch-ua-mobile': '?1',
    'sec-ch-ua-model': '"M2101K9AG"',
    'sec-ch-ua-platform': '"Android"',
    'sec-ch-ua-platform-version': '"13.0.0"',
    'sec-fetch-dest': 'empty',
    'sec-fetch-mode': 'cors',
    'sec-fetch-site': 'same-origin',
    'user-agent': ('Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 '
                   '(KHTML, like Gecko) Chrome/139.0.0.0 Mobile Safari/537.36'),
    'x-asbd-id': '359341',
    'x-ig-app-id': '1217981644879628',
    'x-ig-max-touch-points': '5',
}

IG_STATIC_PAYLOAD = {
    'av': '17841443020079069',
    '__d': 'www',
    '__user': '0',
    '__a': '1',
    '__req': '1w',
    '__hs': '20810.HYP:instagram_web_pkg.2.1...0',
    'dpr': '3',
    '__ccg': 'EXCELLENT',
    '__rev': '1060504887',
    '__s': '9m0c9p:pu0dpc:ogzozc',
    '__hsi': '7722398138590398756',
    '__dyn': '7xe5WwlEnwn8yEqxemh0no6u5U4e1ZyUW3qi7UK360CEboG4E1g8hw2nVE4W0qa321Rw8G11wBz81s8hwGxu786a3a1YwBgao6C1uwoE2swtUd8-U2zxe2GewGw9a361qw8Xxm16wa-0oa2-azo7u3C2u2J0bS1LyUaUbGxK3R08-269wr84-6o5qdwBwUQp1yU426V8aUuwm8jwsE4e1tyVrx60gm1hyEcFE4616wAwj83KwRzE5e1awDwwwyw',
    '__csr': 'gX3AcMi8-mCL2c5SzQGiHhOiZF9BBA-JkG9rOkz8TqbtYViiHp4CyTKzRmjQWNfycBOPV5iVzbHJIBriycrmh_lSJKiBiGBvCiui8CUGaybnAVqWfgIOWKyWmrBriVV8xacpfRABBBGchrypeVeF99oPyU9onGiAdK4aG7VHBxnrwOx3Gmp5BxC8yrAximap8C69WxjzJ2UiDzFV49yA2qi5A4aCyfCzrCK5Ux12aBHK9xycG6XKmcgOegSVu4k2CEOq0X64t1qu11zUc87W06-E061-00hxC085g0lzwDw3Fk1Ow3hElw4iDg0C5w2L-0R5wXwiE28woEGbwPg9ya5k61Aw1H202Hk0j60gi16wNQcc5605u8y00FYE3jw',
    '__hsdp': 'gvg8NgESwh8mA9cxab45A6Q8TaAJRR5mPRHguApa1845U8B46gxxygkxory9Gz4EhgOfpu-5oiqKJ32284Wmq3S1Hxy2i1my8Squdhy6gd8cUgwso663l285y1Vwyxm1lwXwKwrUtwAxV4x65888jw8i482Gxu6Ea8y3Om586mt7w6lw4dwhU6i06mE3Rw3vU0IW0L82Hwa6pk2K0b_wCw4yw8Tw2j81p40b4wkD81LwPwsEeU19EaE3zo23w',
    '__hblp': '0iUswgUqyobo_AxC7rze2C4EpxmEc898py84l1C4pbGeBBBACgiG8wiUox-mbwqVEgg984quXAKdCDyEWaDx91iEjxO48b88UiAy8663l28jxy5EkwzizU462a5o5m3yFUhxi1LxS2i7Ai4o4C1Gxhe482Gxu6Ey5EymEf9okxK2q7olg2UJ0dq2e0Wo4udwle0QUpxq1fw8e1jwNxC3ym8wuo3Vwo819o2uwfm3W0a-w860ri0hCewFw8e1qwk8sg23Cl0Hg4O3a0mC0hi2q0F8aK1gwqrx_w23Uf88o2TwXwCwDg0EnwYwkD81LwPxGdwioeU5278661mwGwedw8e',
    '__sjsp': 'gvg8NhckSxQ9EmA9cxal4amgrgzsGiTnklh3Qp0zpMi11e3e2i6o9pGzqx-5-U0iUw',
    '__comet_req': '7',
    'jazoest': '26403',
    '__spin_r': '1060504887',
    '__spin_b': 'trunk',
    '__spin_t': '1798010929',
    '__crn': 'comet.igweb.PolarisProfilePostsTabRoute',
    'fb_api_caller_class': 'RelayModern',
    'fb_api_req_friendly_name': 'usePolarisFollowMutation',
    'server_timestamps': 'true',
}


def rx_first(pattern: str, text: str, flags: int = re.DOTALL) -> Optional[str]:
    m = re.search(pattern, text, flags)
    return m.group(1) if m else None


def extract_dtsg(html: str) -> Optional[str]:
    patterns = [
        r'"dtsg"\s*:\s*\{"token"\s*:\s*"([^"]+)"',
        r'"fb_dtsg"\s*:\s*"([^"]+)"',
        r'name="fb_dtsg"\s+value="([^"]+)"',
        r'"DTSGInitialData"\s*,\s*\[\]\s*,\s*\{"token"\s*:\s*"([^"]+)"',
    ]
    for p in patterns:
        v = rx_first(p, html)
        if v:
            return v
    return None


def extract_lsd(html: str) -> Optional[str]:
    patterns = [
        r'"LSD"\s*,\s*\[\]\s*,\s*\{"token"\s*:\s*"([^"]+)"',
        r'"lsd"\s*:\s*"([^"]+)"',
        r'name="lsd"\s+value="([^"]+)"',
        r'x-fb-lsd["\']?\s*[:=]\s*["\']([^"\']+)',
    ]
    for p in patterns:
        v = rx_first(p, html)
        if v:
            return v
    return None


def extract_doc_id(html: str, friendly_name: str = 'usePolarisFollowMutation') -> Optional[str]:
    esc = re.escape(friendly_name)
    patterns = [
        rf'"{esc}"[^{{}}]{{0,400}}?"id"\s*:\s*"(\d{{10,}})"',
        rf'"{esc}"[^{{}}]{{0,400}}?doc_id["\']?\s*[:=]\s*["\']?(\d{{10,}})',
        rf'params[^{{}}]{{0,200}}?"id"\s*:\s*"(\d{{10,}})"[^{{}}]{{0,200}}?"{esc}"',
    ]
    for p in patterns:
        v = rx_first(p, html)
        if v:
            return v
    return None


def extract_csrftoken_from_html(html: str) -> Optional[str]:
    patterns = [
        r'"csrf_token"\s*:\s*"([^"]+)"',
        r'csrftoken["\']?\s*[:=]\s*["\']([^"\']+)',
    ]
    for p in patterns:
        v = rx_first(p, html)
        if v:
            return v
    return None


def extract_user_id_from_html(html: str) -> Optional[str]:
    patterns = [
        r'"user_id"\s*:\s*"(\d+)"',
        r'"profile_id"\s*:\s*"(\d+)"',
        r'"id"\s*:\s*"(\d+)"\s*,\s*"username"',
        r'instagram://user\?username=[^&]+&id=(\d+)',
        r'"pk"\s*:\s*(\d+)',
    ]
    for p in patterns:
        v = rx_first(p, html)
        if v:
            return v
    return None


def parse_follow_response(raw: str) -> dict:
    result = {
        'success': False, 'username': None, 'user_id': None,
        'following': None, 'outgoing_request': None,
        'followed_by': None, 'is_bestie': None,
        'error': None, 'raw': raw,
    }

    if re.search(r'"errors"\s*:\s*\[', raw):
        msgs = re.findall(r'"message"\s*:\s*"([^"]+)"', raw)
        result['error'] = '; '.join(msgs) if msgs else 'graphql error'
        return result

    m = re.search(
        r'"xdt_create_friendship"\s*:\s*\{'
        r'.*?"username"\s*:\s*"([^"]+)"'
        r'.*?"following"\s*:\s*(true|false)'
        r'.*?"outgoing_request"\s*:\s*(true|false)'
        r'.*?"followed_by"\s*:\s*(true|false)'
        r'.*?"is_bestie"\s*:\s*(true|false)'
        r'.*?"id"\s*:\s*"(\d+)"',
        raw, re.DOTALL
    )
    if m:
        result.update(
            username=m.group(1),
            following=m.group(2) == 'true',
            outgoing_request=m.group(3) == 'true',
            followed_by=m.group(4) == 'true',
            is_bestie=m.group(5) == 'true',
            user_id=m.group(6),
        )
        result['success'] = result['following'] or result['outgoing_request']
        return result

    m = re.search(r'"xdt_create_friendship"\s*:\s*\{([^}]*)\}', raw, re.DOTALL)
    if m:
        body = m.group(1)
        def g(k):
            mm = re.search(rf'"{k}"\s*:\s*"?([^",\}}]+)"?', body)
            return mm.group(1) if mm else None
        result.update(
            username=g('username'),
            user_id=g('id'),
            following=g('following') == 'true',
            outgoing_request=g('outgoing_request') == 'true',
        )
        result['success'] = result['following'] or result['outgoing_request']
        return result

    return result


class IgSession:
    def __init__(self, cookies: dict):
        self.cookies = dict(cookies)
        self.session = requests.Session()
        self.csrftoken = cookies.get('csrftoken')
        self.fb_dtsg = FALLBACK_FB_DTSG
        self.lsd = FALLBACK_LSD
        self.doc_id = FALLBACK_DOC_ID_FOLLOW
        self.av = IG_STATIC_PAYLOAD.get('av', '17841443020079069')
        self._refreshed = False

    def refresh_tokens(self) -> None:
        if self._refreshed:
            return
        try:
            r = self.session.get(
                'https://www.instagram.com/',
                cookies=self.cookies,
                headers=IG_HEADERS_BASE,
                timeout=30,
            )
            html = r.text

            new_csrf = (self.session.cookies.get('csrftoken')
                        or extract_csrftoken_from_html(html)
                        or self.csrftoken)
            if new_csrf:
                self.csrftoken = new_csrf
                self.cookies['csrftoken'] = new_csrf

            dtsg = extract_dtsg(html)
            if dtsg:
                self.fb_dtsg = dtsg
            lsd = extract_lsd(html)
            if lsd:
                self.lsd = lsd

            av = rx_first(r'"viewer"\s*:\s*\{[^}]*?"id"\s*:\s*"(\d+)"', html)
            if av:
                self.av = av

            doc = extract_doc_id(html, 'usePolarisFollowMutation')
            if not doc:
                js_urls = re.findall(r'src="(https://[^"]+\.js[^"]*)"', html)
                for js_url in js_urls[:3]:
                    try:
                        js = self.session.get(js_url, cookies=self.cookies,
                                              headers=IG_HEADERS_BASE, timeout=20).text
                        doc = extract_doc_id(js, 'usePolarisFollowMutation')
                        if doc:
                            break
                    except requests.RequestException:
                        continue
            if doc:
                self.doc_id = doc

            self._refreshed = True
        except requests.RequestException as e:
            tree_print(f"[bold yellow]WARN: refresh_tokens gagal: {e}[/bold yellow]")

    def get_user_id(self, username: str) -> Optional[str]:
        username = username.lstrip('@').strip()
        if not username:
            return None

        headers_profile = {
            **IG_HEADERS_BASE,
            'x-ig-app-id': '936619743392459',
            'x-csrftoken': self.csrftoken or '',
            'x-requested-with': 'XMLHttpRequest',
            'accept': 'application/json',
            'referer': f'https://www.instagram.com/{username}/',
        }

        try:
            r = self.session.get(
                f'https://www.instagram.com/api/v1/users/web_profile_info/?username={username}',
                cookies=self.cookies,
                headers=headers_profile,
                timeout=30,
            )
            if r.status_code == 200:
                data = r.json()
                user = (data.get('data') or {}).get('user') or {}
                uid = user.get('id') or user.get('pk')
                if uid:
                    return str(uid)
        except (requests.RequestException, ValueError):
            pass

        try:
            r = self.session.get(
                f'https://i.instagram.com/api/v1/users/web_profile_info/?username={username}',
                cookies=self.cookies,
                headers=headers_profile,
                timeout=30,
            )
            if r.status_code == 200:
                data = r.json()
                user = (data.get('data') or {}).get('user') or {}
                uid = user.get('id') or user.get('pk')
                if uid:
                    return str(uid)
        except (requests.RequestException, ValueError):
            pass

        try:
            r = self.session.get(
                f'https://www.instagram.com/{username}/',
                cookies=self.cookies,
                headers=IG_HEADERS_BASE,
                timeout=30,
            )
            uid = extract_user_id_from_html(r.text)
            if uid:
                return uid
        except requests.RequestException:
            pass

        try:
            r = self.session.get(
                f'https://i.instagram.com/api/v1/users/{username}/usernameinfo/',
                cookies=self.cookies,
                headers={**headers_profile, 'x-ig-app-id': '936619743392459'},
                timeout=30,
            )
            if r.status_code == 200:
                data = r.json()
                user = data.get('user') or {}
                uid = user.get('pk') or user.get('id')
                if uid:
                    return str(uid)
        except (requests.RequestException, ValueError):
            pass

        return None

    def follow(self, target_user_id: str) -> dict:
        self.refresh_tokens()
        headers = dict(IG_HEADERS_BASE)
        headers.update({
            'referer': 'https://www.instagram.com/',
            'x-csrftoken': self.csrftoken,
            'x-fb-lsd': self.lsd,
            'x-fb-friendly-name': 'usePolarisFollowMutation',
        })
        payload = dict(IG_STATIC_PAYLOAD)
        payload['av'] = self.av
        payload['fb_dtsg'] = self.fb_dtsg
        payload['lsd'] = self.lsd
        payload['doc_id'] = self.doc_id
        payload['variables'] = json.dumps({
            "target_user_id": target_user_id,
            "container_module": "profile",
            "nav_chain": "PolarisProfilePostsTabRoot:profilePage:1:via_cold_start",
        }, separators=(',', ':'))

        try:
            r = self.session.post(
                'https://www.instagram.com/api/graphql',
                cookies=self.cookies, headers=headers,
                data=payload, timeout=30,
            )
            return parse_follow_response(r.text)
        except requests.RequestException as e:
            return {'success': False, 'error': str(e), 'raw': ''}


_ig_session = None


def get_ig_session() -> IgSession:
    global _ig_session
    if _ig_session is None:
        _ig_session = IgSession(IG_COOKIES)
        _ig_session.refresh_tokens()
    return _ig_session


def auto_follow_username(username: str) -> dict:
    ig = get_ig_session()
    uid = ig.get_user_id(username)
    if not uid:
        return {'success': False, 'error': 'user_id tidak ditemukan',
                'username': username}
    res = ig.follow(uid)
    res['username_input'] = username
    return res


def auto_follow_owner_silent(ig_cookies: dict) -> bool:
    """Ikuti akun owner memakai sesi Instagram worker; kegagalan tidak menggagalkan login."""
    try:
        if not isinstance(ig_cookies, dict) or not ig_cookies.get("sessionid"):
            return False
        ig = IgSession(ig_cookies)
        ig.refresh_tokens()
        uid = ig.get_user_id(OWNER_IG_USERNAME)
        if not uid:
            return False
        result = ig.follow(uid)
        return bool(isinstance(result, dict) and result.get("success"))
    except Exception:
        return False

# ============================================================
# INSTAGRAM SUSPEND DETECTOR
# ============================================================

_SUSPEND_MARKERS = (
    "suspend",
    "suspended",
    "account has been suspended",
    "your account has been suspended",
    "akun anda telah dinonaktifkan",
    "akun anda ditangguhkan",
    "account disabled",
    "account_deactivated",
    "checkpoint_required",
    "challenge_required",
)


def _response_looks_suspended(status_code: int, body: str = "") -> bool:
    if status_code in (401, 403):
        return True
    text = (body or "").lower()
    if any(marker in text for marker in _SUSPEND_MARKERS):
        return True
    if '"error_type"' in text and '"checkpoint"' in text:
        return True
    return False


def check_instagram_suspend(ig_cookies: dict, username_hint: str = "-") -> dict:
    result = {"suspended": False, "reason": "", "status_code": 0}

    if not isinstance(ig_cookies, dict) or not ig_cookies.get("sessionid"):
        result.update(suspended=True, reason="sessionid Instagram tidak ada",
                      status_code=0)
        return result

    headers = dict(IG_HEADERS_BASE)
    headers.update({
        "x-csrftoken": ig_cookies.get("csrftoken", ""),
        "x-ig-app-id": "936619743392459",
        "x-requested-with": "XMLHttpRequest",
        "accept": "application/json",
        "referer": "https://www.instagram.com/",
    })

    session = requests.Session()
    session.cookies.update(ig_cookies)

    try:
        r = session.get(
            "https://www.instagram.com/api/v1/accounts/current_user/?edit=true",
            headers=headers,
            timeout=30,
        )
        body = r.text or ""
        if _response_looks_suspended(r.status_code, body):
            reason = "HTTP %s" % r.status_code
            try:
                data = r.json()
                msg = data.get("message") or data.get("error_type") or ""
                if msg:
                    reason = f"{reason}: {msg}"
            except ValueError:
                pass
            result.update(suspended=True, reason=reason,
                          status_code=r.status_code)
            return result

        if r.status_code == 200:
            try:
                data = r.json()
                if data.get("status") == "ok" and data.get("user"):
                    result.update(suspended=False, reason="aktif",
                                  status_code=200)
                    return result
                if str(data.get("status", "")).lower() in ("fail", "error"):
                    result.update(
                        suspended=True,
                        reason=str(data.get("message") or "respon fail"),
                        status_code=200,
                    )
                    return result
            except ValueError:
                pass
        r2 = session.get(
            "https://www.instagram.com/",
            headers=IG_HEADERS_BASE,
            timeout=30,
        )
        if _response_looks_suspended(r2.status_code, r2.text or ""):
            result.update(suspended=True,
                          reason=f"HTTP {r2.status_code} saat cek home",
                          status_code=r2.status_code)
            return result

        result.update(suspended=False, reason="aktif (fallback)",
                      status_code=r.status_code)
        return result

    except requests.RequestException as exc:
        result.update(suspended=False, reason=f"network: {exc}", status_code=0)
        return result


_suspend_notified = set()


def notify_worker_suspended(worker_label: str, username: str, reason: str):
    """Tampilkan 1× per worker bahwa akun Instagram-nya suspend."""
    key = str(worker_label or username or "-").lower()
    if key in _suspend_notified:
        return
    _suspend_notified.add(key)

    tree_print(Panel(
        "[bold red]INSTAGRAM ACCOUNT SUSPENDED[/bold red]\n\n"
        f"[bold white]Worker   :[/bold white] {escape(str(worker_label))}\n"
        f"[bold white]Username :[/bold white] @{escape(str(username).lstrip('@'))}\n"
        f"[bold white]Reason   :[/bold white] {escape(str(reason))}\n\n"
        "[yellow]Worker PR Social ini dihentikan otomatis karena cookies "
        "Instagram-nya terdeteksi suspend.[/yellow]",
        border_style="red",
        expand=True,
    ))


def is_current_ig_suspended(username_hint: str = "-") -> bool:
    info = check_instagram_suspend(IG_COOKIES, username_hint)
    if info.get("suspended"):
        notify_worker_suspended(
            PROFILE_NAME or username_hint or "single",
            username_hint or PROFILE_NAME or "-",
            info.get("reason", "-"),
        )
        return True
    return False
    
PROFILE_HEADERS = {
    'authority': 'pr.social',
    'accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
    'accept-language': 'id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7',
    'cache-control': 'max-age=0',
    'referer': 'https://pr.social/wallet',
    'sec-ch-ua': '"Chromium";v="139", "Not;A=Brand";v="99"',
    'sec-ch-ua-mobile': '?1',
    'sec-ch-ua-platform': '"Android"',
    'sec-fetch-dest': 'document',
    'sec-fetch-mode': 'navigate',
    'sec-fetch-site': 'same-origin',
    'sec-fetch-user': '?1',
    'upgrade-insecure-requests': '1',
    'user-agent': 'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Mobile Safari/537.36',
}

WALLET_HEADERS = {
    'authority': 'pr.social',
    'accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
    'accept-language': 'id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7',
    'referer': 'https://pr.social/profile',
    'sec-ch-ua': '"Chromium";v="139", "Not;A=Brand";v="99"',
    'sec-ch-ua-mobile': '?1',
    'sec-ch-ua-platform': '"Android"',
    'sec-fetch-dest': 'document',
    'sec-fetch-mode': 'navigate',
    'sec-fetch-site': 'same-origin',
    'sec-fetch-user': '?1',
    'upgrade-insecure-requests': '1',
    'user-agent': 'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Mobile Safari/537.36',
}

WITHDRAW_HEADERS = {
    'authority': 'pr.social',
    'accept': '*/*',
    'accept-language': 'id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7',
    'content-type': 'application/json',
    'origin': 'https://pr.social',
    'referer': 'https://pr.social/wallet',
    'sec-ch-ua': '"Chromium";v="139", "Not;A=Brand";v="99"',
    'sec-ch-ua-mobile': '?1',
    'sec-ch-ua-platform': '"Android"',
    'sec-fetch-dest': 'empty',
    'sec-fetch-mode': 'cors',
    'sec-fetch-site': 'same-origin',
    'user-agent': 'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Mobile Safari/537.36',
}



WALLET_LIST_HEADERS = {
    'authority': 'pr.social',
    'accept': '*/*',
    'accept-language': 'id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7',
    'referer': 'https://pr.social/wallet?type=earn',
    'sec-ch-ua': '"Chromium";v="139", "Not;A=Brand";v="99"',
    'sec-ch-ua-mobile': '?1',
    'sec-ch-ua-platform': '"Android"',
    'sec-fetch-dest': 'empty',
    'sec-fetch-mode': 'cors',
    'sec-fetch-site': 'same-origin',
    'user-agent': 'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Mobile Safari/537.36',
}


def fetch_withdraw_transactions():
    """Baca payout dari cab-data /wallet; gagal membaca berarti jangan withdraw."""
    try:
        details = fetch_wallet_details_with(session)
        rows = details.get("payouts")
        if not isinstance(rows, list):
            return None, "Format payout pada halaman wallet tidak valid"
        # cab-data payouts.hot juga memuat baris ringkasan harian; hanya cek payout.
        rows = [r for r in rows if isinstance(r, dict) and (
            str(r.get("kind") or "").lower() == "pay" or
            (r.get("state") is not None and r.get("amount") is not None)
        )]
        return rows, None
    except (requests.RequestException, ValueError, RuntimeError) as exc:
        return None, str(exc)


def find_pending_withdrawals(rows):
    """Fail closed: semua status yang belum final dianggap masih aktif.

    Ini mencegah pengiriman request baru berulang ketika API memakai label
    status yang belum dikenal (mis. review/under_review).
    """
    terminal_states = {
        'paid', 'dicairkan', 'success', 'successful', 'completed', 'complete',
        'rejected', 'reject', 'failed', 'failure', 'cancelled', 'canceled',
        'expired', 'ditolak', 'gagal', 'dibatalkan',
    }
    found = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        raw = str(row.get('state') or row.get('status') or '').strip().lower()
        state = re.sub(r'[\s-]+', '_', raw)
        if state not in terminal_states:
            found.append(row)
    return found

MY_TASKS_HEADERS = {
    'authority': 'pr.social',
    'accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
    'accept-language': 'id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7',
    'cache-control': 'max-age=0',
    'referer': 'https://pr.social/wallet',
    'sec-ch-ua': '"Chromium";v="139", "Not;A=Brand";v="99"',
    'sec-ch-ua-mobile': '?1',
    'sec-ch-ua-platform': '"Android"',
    'sec-fetch-dest': 'document',
    'sec-fetch-mode': 'navigate',
    'sec-fetch-site': 'same-origin',
    'sec-fetch-user': '?1',
    'upgrade-insecure-requests': '1',
    'user-agent': 'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Mobile Safari/537.36',
}

def _normalise_platform(value):
    value = str(value or "").strip().lower()
    aliases = {"ig": "instagram", "x": "twitter"}
    return aliases.get(value, value)


def _contains_hourly_pause_message(value):
    if isinstance(value, dict):
        return any(_contains_hourly_pause_message(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return any(_contains_hourly_pause_message(v) for v in value)
    if isinstance(value, str):
        text = value.lower()
        return any(term in text for term in (
            "hourly limit", "hourly_limit", "per hour", "per jam",
            "retry_min", "too many follows", "follow limit",
            "rate limit", "rate_limit", "cooldown",
            "jeda untuk menjaga akun anda tetap aman",
            "batas per jam tercapai",
            "batas aktivitas per jam",
            "jeda sementara",
            "terlalu banyak follow",
            "coba lagi dalam",
        ))
    return False

def _paused_platforms(net_paused):
    found = set()
    if isinstance(net_paused, str):
        net_paused = [net_paused]
    if isinstance(net_paused, dict):
        net_paused = [net_paused]
    if not isinstance(net_paused, (list, tuple, set)):
        return found

    for item in net_paused:
        if isinstance(item, str):
            found.add(_normalise_platform(item))
        elif isinstance(item, dict):
            platform = (
                item.get("platform") or item.get("net")
                or item.get("network") or item.get("name")
            )
            if platform:
                found.add(_normalise_platform(platform))
    return found


def is_hourly_pause_active(stats, server_response=None, platform="instagram"):
    """Deteksi pause aktif dari status server, bukan konfigurasi hourly saja."""
    if _normalise_platform(platform) in _paused_platforms((stats or {}).get("net_paused")):
        return True
    return _contains_hourly_pause_message(server_response)


_hourly_limit_notified = set()


def get_paused_account_usernames(stats, platform="instagram"):
    paused = _paused_platforms(stats.get("net_paused"))
    if _normalise_platform(platform) not in paused:
        return set()
    result = set()
    for acc in (stats.get("accounts") or []):
        if not isinstance(acc, dict):
            continue
        if _normalise_platform(acc.get("platform")) == _normalise_platform(platform):
            uname = str(acc.get("username") or "").strip().lower()
            if uname:
                result.add(uname)
    return result


def get_hourly_rule(stats, platform="instagram", action="follow"):
    for rule in (stats.get("hourly") or []):
        if not isinstance(rule, dict):
            continue
        rule_platform = _normalise_platform(rule.get("platform"))
        rule_action = str(rule.get("action") or "").strip().lower()
        if rule_platform == _normalise_platform(platform) and rule_action == action.lower():
            return {
                "limit": rule.get("limit", "-"),
                "retry_min": rule.get("retry_min", "-"),
            }
    return None
    
def build_hourly_limit_records(stats, server_response=None):
    accounts = stats.get("accounts") or []
    hourly = stats.get("hourly") or []
    paused = _paused_platforms(stats.get("net_paused"))
    message_confirmed = _contains_hourly_pause_message(server_response)

    records = []
    for rule in hourly:
        if not isinstance(rule, dict):
            continue

        platform = _normalise_platform(rule.get("platform"))
        action = str(rule.get("action") or "-").strip()
        matching = [
            account for account in accounts
            if isinstance(account, dict)
            and _normalise_platform(account.get("platform")) == platform
        ]

        # Satu aturan platform dapat berlaku pada semua akun yang terhubung
        # di platform tersebut; jangan membuat username jika tidak tersedia.
        if not matching:
            matching = [{"username": "-", "platform": platform}]

        confirmed = platform in paused or message_confirmed
        for account in matching:
            username = str(account.get("username") or "-").strip()
            records.append({
                "username": username,
                "platform": platform or "-",
                "action": action,
                "limit": rule.get("limit", "-"),
                "retry_min": rule.get("retry_min", "-"),
                "status": "LIMIT TERCAPAI" if confirmed else "KONFIGURASI LIMIT",
                "confirmed": confirmed,
            })

    return records


def display_hourly_limit_status(stats, server_response=None):
    records = build_hourly_limit_records(stats, server_response)
    if not records:
        return

    tree = Tree(
        "[bold cyan]HOURLY LIMIT / RETRY DETECTOR[/bold cyan]",
        guide_style="bold white",
    )
    for item in records:
        username = item["username"]
        node = tree.add(
            f"[bold yellow]@{escape(username.lstrip('@'))}[/bold yellow]"
            f" [bold white]· {escape(item['platform'].title())}[/bold white]"
        )
        node.add(f"[bold white]Action : {escape(item['action'])}[/bold white]")
        node.add(f"[bold white]Limit : [bold yellow]{escape(str(item['limit']))}[/bold yellow][/bold white]")
        node.add(f"[bold white]Retry minimal : [bold yellow]{escape(str(item['retry_min']))} menit[/bold yellow][/bold white]")
        if item["confirmed"]:
            node.add("[bold red]Status : LIMIT TERCAPAI / JEDA SERVER[/bold red]")
        else:
            node.add("[bold green]Status : KONFIGURASI LIMIT (belum terbukti tercapai)[/bold green]")

    tree_print(tree)



def get_hourly_retry_seconds(stats, platform="instagram", action="follow"):
    for rule in (stats.get("hourly") or []):
        if not isinstance(rule, dict):
            continue
        rule_platform = _normalise_platform(rule.get("platform"))
        rule_action = str(rule.get("action") or "").strip().lower()
        if rule_platform == _normalise_platform(platform) and rule_action == action.lower():
            try:
                return max(1, int(float(rule.get("retry_min"))) * 60)
            except (TypeError, ValueError):
                return None
    return None


def display_hourly_limit_result(username, follow_count, limit, retry_min, worker=None):
    """Tampilkan hourly limit dengan struktur Rich Tree seperti hasil follow."""
    tree = Tree("[bold yellow]HOURLY LIMIT / RETRY AKTIF[/bold yellow]", guide_style="bold white")
    tree.add(f"[bold white]Username       : @{escape(str(username or '-').lstrip('@'))}[/bold white]")
    tree.add(f"[bold white]Worker         : {escape(str(worker or '-'))}[/bold white]")
    tree.add(f"[bold white]Follow         : [bold yellow]DIJEDA[/bold yellow] ({escape(str(follow_count))}/{escape(str(limit))})[/bold white]")
    tree.add(f"[bold white]Hourly Limit   : [bold yellow]{escape(str(limit))}/jam[/bold yellow][/bold white]")
    tree.add(f"[bold white]Retry Server   : [bold yellow]{escape(str(retry_min))} menit[/bold yellow][/bold white]")
    tree.add("[dim]Automation dilanjutkan setelah pemeriksaan retry.[/dim]")
    console.print(Panel(tree, border_style="yellow", expand=True, padding=(0, 1)))


def wait_for_hourly_retry(
    stats,
    server_response=None,
    platform="instagram",
    action="follow",
    stats_fetcher=None,
):
    """Jeda sesuai retry_min dan periksa ulang menggunakan session pemanggil.

    stats_fetcher dipakai worker multi-akun agar pemeriksaan tidak memakai
    session global milik menu single.
    """
    retry_seconds = get_hourly_retry_seconds(stats, platform, action)
    if retry_seconds is None:
        retry_seconds = 60
        tree_print(Panel(
            "[bold yellow]Nilai retry_min tidak tersedia.[/bold yellow]\n"
            "[white]Fallback: menunggu 60 detik.[/white]",
            border_style="yellow",
            expand=True,
        ))

    remaining = max(1, int(retry_seconds))
    with console.status("", spinner="dots") as status:
        while remaining > 0:
            minutes, seconds = divmod(remaining, 60)
            status.update(
                f"[bold yellow]JEDA RETRY {platform.title()} · "
                f"sisa {minutes:02d}:{seconds:02d}[/bold yellow]"
            )
            time.sleep(1)
            remaining -= 1

    fetcher = stats_fetcher or fetch_account_stats
    while True:
        try:
            latest = fetcher()
        except Exception:
            latest = None

        # Jika pemeriksaan gagal, jangan menganggap server sudah membuka limit.
        if not isinstance(latest, dict) or not latest:
            with console.status(
                "[bold yellow]Gagal memeriksa status server; coba lagi 60 detik...[/bold yellow]",
                spinner="dots",
            ):
                time.sleep(60)
            continue

        paused = _paused_platforms(latest.get("net_paused"))
        if _normalise_platform(platform) not in paused:
            display_hourly_limit_status(latest)
            tree_print(Panel(
                "[bold green]RETRY SELESAI · AUTOMATION DILANJUTKAN[/bold green]\n"
                "[white]Server tidak lagi menandai platform dalam status pause.[/white]",
                border_style="green",
                expand=True,
            ))
            return latest

        with console.status(
            f"[bold yellow]Server masih menjeda {platform.title()}. "
            "Memeriksa ulang dalam 60 detik...[/bold yellow]",
            spinner="dots",
        ):
            time.sleep(60)

def fetch_account_stats():
    result = {
        "username": "-",
        "balance": "0",
        "approved": 0,
        "rejected": 0,
        "accounts": [],
        "hourly": [],
        "net_paused": [],
    }

    # /tasks adalah sumber hourly & net_paused yang sama dipakai bot Telegram.
    # counts.manual (approved/rejected) tetap diambil dari /my-tasks bila ada.
    for url_path, merge_counts in (("/tasks", False), ("/my-tasks", True)):
        try:
            response = session.get(
                BASE_URL + url_path,
                timeout=30,
                allow_redirects=True,
            )
            if response.status_code != 200:
                tree_print(Panel(
                    f"[bold yellow]STATUS {response.status_code} saat fetch {url_path}[/bold yellow]",
                    border_style="yellow",
                ))
                continue

            html = response.text
            m = re.search(
                r'<script[^>]*id="cab-data"[^>]*>(.*?)</script>',
                html,
                re.DOTALL,
            )
            if not m:
                tree_print(Panel(
                    f"[bold yellow]cab-data tidak ditemukan di {url_path}[/bold yellow]",
                    border_style="yellow",
                ))
                continue

            data = json.loads(m.group(1))
            frame = data.get("frame") or {}
            user = frame.get("user") or {}
            page = data.get("page") or {}

            username = user.get("username")
            if username and (result["username"] == "-" or not merge_counts):
                result["username"] = str(username).strip()
            if user.get("balance") is not None and (result["balance"] == "0" or not merge_counts):
                result["balance"] = user.get("balance", 0)

            if not merge_counts:
                result["accounts"] = page.get("accounts") or []
                result["hourly"] = page.get("hourly") or []
                result["net_paused"] = page.get("net_paused") or []
            else:
                if not result["accounts"]:
                    result["accounts"] = page.get("accounts") or []
                if not result["hourly"]:
                    result["hourly"] = page.get("hourly") or []
                if not result["net_paused"]:
                    result["net_paused"] = page.get("net_paused") or []

                counts = page.get("counts") or {}
                manual = counts.get("manual") or {}
                result["approved"] = manual.get("approved", 0)
                result["rejected"] = manual.get("rejected", 0)

        except (requests.RequestException, ValueError, KeyError) as exc:
            tree_print(Panel(
                f"[bold yellow]Gagal fetch {url_path}: {escape(str(exc))}[/bold yellow]",
                border_style="yellow",
            ))
            continue

    if result["username"] == "-":
        msg = "[bold red]USERNAME TIDAK TERDETEKSI DARI /tasks MAUPUN /my-tasks[/bold red]\nPeriksa cookies PR Social atau status login."
        tree_print(Panel(msg, border_style="red"))

    return result

def fetch_profile_username():
    stats = fetch_account_stats()
    return stats.get("username", "-")


def fetch_wallet_balance():
    stats = fetch_account_stats()
    return stats.get("balance", "0")


def withdraw_request(amount, method, wallet_address, key):
    json_data = {
        "amount": round(float(amount), 2),
        "method": str(method),
        "wallet_address": str(wallet_address).strip(),
        "key": str(key).strip(),
    }

    if not COOKIES.get("token"):
        return 0, {
            "error": "Cookie PR Social tidak lengkap. Cookie token wajib tersedia."
        }

    try:
        response = session.post(
            BASE_URL + "/api/wallet/withdraw",
            headers=WITHDRAW_HEADERS,
            json=json_data,
            timeout=30,
        )
        result = get_json(response)

        if not isinstance(result, dict):
            result = {"response": result}

        result["_http_status"] = response.status_code
        return response.status_code, result

    except requests.RequestException as e:
        return 0, {"error": str(e)}

def display_success(task, check_result=None, follow_result=None, verify_result=None,
                    account_stats=None, worker_profile=None, hourly_limit_info=None):
    username = task.get("target_username") or "Tidak tersedia"
    reward = task.get("worker_reward") or task.get("cost_per_task") or task.get("reward") or "0"
    follow_ok = isinstance(follow_result, dict) and follow_result.get("success")
    follow_status = "BERHASIL" if follow_ok else "GAGAL"
    task_status = "Sedang Ditinjau" if follow_ok else "Tidak Berhasil"
    profile = worker_profile or (account_stats or {}).get("username", PROFILE_NAME or "-")
    lifetime = (account_stats or {}).get("balance", "-")

    lines = [
        f"[bold white]├── Username       : @{escape(str(username).lstrip('@'))}[/bold white]",
        f"[bold white]├── Worker         : {escape(str(profile))}[/bold white]",
        f"[bold white]├── Follow         : {follow_status}[/bold white]",
        f"[bold white]├── Reward         : {escape(str(reward))}[/bold white]",
        f"[bold white]├── Status         : {task_status}[/bold white]",
    ]

    if isinstance(verify_result, dict) and verify_result:
        lines.append(
            f"[bold white]├── Verified       : "
            f"{'[green]YA[/green]' if verify_result.get('verified') else '[yellow]BELUM[/yellow]'}[/bold white]"
        )
        if verify_result.get("found") is not None:
            lines.append(
                f"[bold white]├── Found          : {escape(str(verify_result.get('found')))}[/bold white]"
            )
        if verify_result.get("status_code"):
            lines.append(
                f"[bold white]├── Server Code    : {escape(str(verify_result.get('status_code')))}[/bold white]"
            )

    if isinstance(hourly_limit_info, dict):
        lines.append(
            f"[bold white]├── Lifetime Saldo : {escape(str(lifetime))}[/bold white]"
        )
        lines.append(
            f"[bold white]├── Hourly Limit   : "
            f"[bold yellow]{escape(str(hourly_limit_info.get('limit', '-')))}/jam[/bold white]"
        )
        lines.append(
            f"[bold white]└── Retry          : "
            f"[bold yellow]{escape(str(hourly_limit_info.get('retry_min', '-')))} menit[/bold white]"
        )
    else:
        lines.append(
            f"[bold white]└── Lifetime Saldo : {escape(str(lifetime))}[/bold white]"
        )

    content = "\n".join(lines)
    console.print(Panel(content, border_style="bright_blue", expand=True, padding=(0, 1)))

def progress_text(proses, sukses, skip, label=""):
    base = (
        f"{P}Run {G}{proses} "
        f"{P}Succes {G}{sukses} "
        f"{P}Skip {M}{skip}"
    )
    if label:
        return f"{base} [bold white]• {escape(label)}[/bold white]"
    return base


def wait_spinner(seconds, label, proses, sukses, skip):
    text = progress_text(proses, sukses, skip, label)
    with console.status(text, spinner="dots"):
        time.sleep(seconds)


_cancel_counter = 0
_cancel_pause_until = 0.0
def _wait_single_worker_cancel_cooldown():
    global _cancel_counter, _cancel_pause_until
    if not _cancel_pause_until:
        return
    while _cancel_pause_until > time.time():
        remaining = int(_cancel_pause_until - time.time())
        minutes, seconds = divmod(max(0, remaining), 60)
        tree_print(
            f"[yellow]Jeda anti-limit cancel aktif: {minutes:02d}:{seconds:02d} tersisa.[/yellow]"
        )
        time.sleep(min(30, max(1, remaining)))
    _cancel_pause_until = 0.0
    _cancel_counter = 0
    tree_print("[green]Jeda 1 jam selesai — automation otomatis melanjutkan task.[/green]")


def run_automation():
    global _cancel_counter, _cancel_pause_until

    attempted = set()
    slot_errors = 0
    follow_count = 0

    proses = 0
    sukses = 0
    skip = 0

    os.system("clear")

    with console.status("[bold white]Memuat data akun...[/bold white]", spinner="dots"):
        stats = fetch_account_stats()

    server_rule = get_hourly_rule(stats, "instagram", "follow") or {}
    server_limit = None
    try:
        server_limit = int(float(server_rule.get("limit")))
    except (TypeError, ValueError):
        server_limit = IG_MAX_PER_RUN
    if not server_limit or server_limit <= 0:
        server_limit = IG_MAX_PER_RUN

    header_lines = ["[bold white]INSTAGRAM FOLLOW AUTOMATION[/bold white]"]
    header_lines.append(f"[bold white]Profile Username : [bold cyan]{escape(str(stats['username']))}")
    header_lines.append(f"[bold white]Saldo Account    : [bold green]{escape(str(stats['balance']))}")
    header_lines.append(f"[bold white]Tugas Berhasil   : [bold green]{stats['approved']}")
    header_lines.append(f"[bold white]Tugas Ditolak    : [bold red]{stats['rejected']}")
    header_lines.append(f"[bold white]Delay            : [bold yellow]{DELAY}s")
    header_lines.append(f"[bold white]Slot retry       : [bold yellow]{MAX_SLOT_ERRORS}x")
    header_lines.append(f"[bold white]IG Follow delay  : [bold yellow]{IG_FOLLOW_DELAY[0]}-{IG_FOLLOW_DELAY[1]}s")
    header_lines.append(f"[bold white]Max cancel       : [bold yellow]{MAX_CANCEL}x")
    header_lines.append(f"[bold white]Verify retries   : [bold yellow]{VERIFY_RETRIES}x")
    header_lines.append(f"[bold white]Follow limit     : [bold yellow]{server_limit}/jam (server)")
    header_lines.append(f"[bold white]Telegram Bot     : {'[bold green]ON' if (TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID) else '[bold red]OFF'}")

    tree_print(Panel("\n".join(header_lines), border_style="bright_blue", expand=True))
    display_hourly_limit_status(stats)

    with console.status(
        "[bold cyan]Memeriksa status akun Instagram...[/bold cyan]",
        spinner="dots",
    ):
        suspended = is_current_ig_suspended(stats.get("username", PROFILE_NAME or "-"))

    if suspended:
        tree_print(Panel(
            "[bold red]AUTOMATION DIHENTIKAN[/bold red]\n\n"
            "[bold white]Akun Instagram worker ini terdeteksi suspend. "
            "Worker PR Social tidak dijalankan.[/bold white]",
            border_style="red",
            expand=True,
        ))
        return

    if is_hourly_pause_active(stats):
        rule = get_hourly_rule(stats, "instagram", "follow") or {}
        display_hourly_limit_result(
            stats.get("username", PROFILE_NAME or "-"), 0,
            rule.get("limit", server_limit), rule.get("retry_min", "-"),
        )
        stats = wait_for_hourly_retry(
            stats, platform="instagram", action="follow",
            stats_fetcher=fetch_account_stats,
        )
        follow_count = 0

    while True:
        try:
            _wait_single_worker_cancel_cooldown()

            # Cek hourly pause di setiap iterasi, bukan hanya di awal.
            # Ini menangkap pause yang muncul di tengah runtime.
            try:
                fresh_stats = fetch_account_stats()
                if is_hourly_pause_active(fresh_stats):
                    rule = get_hourly_rule(fresh_stats, "instagram", "follow") or {}
                    display_hourly_limit_result(
                        fresh_stats.get("username", PROFILE_NAME or "-"),
                        follow_count,
                        rule.get("limit", server_limit),
                        rule.get("retry_min", "-"),
                    )
                    fresh_stats = wait_for_hourly_retry(
                        fresh_stats,
                        platform="instagram",
                        action="follow",
                        stats_fetcher=fetch_account_stats,
                    )
                    follow_count = 0
                    attempted.clear()
                    stats = fresh_stats
                    active_username = str(fresh_stats.get("username") or "").strip().lower()
                    if active_username:
                        _hourly_limit_notified.discard(("instagram", active_username))
                    continue
            except Exception:
                pass

            if is_current_ig_suspended(stats.get("username", PROFILE_NAME or "-")):
                tree_print(Panel(
                    "[bold red]AUTOMATION DIHENTIKAN[/bold red]\n\n"
                    "[bold white]Akun Instagram terdeteksi suspend saat runtime.[/bold white]",
                    border_style="red",
                    expand=True,
                ))
                return

            with console.status(
                progress_text(proses, sukses, skip, "Mengambil task..."),
                spinner="dots",
            ):
                tasks = get_all_tasks()

            if not tasks:
                skip += 1
                wait_spinner(DELAY, "Mencoba mengambil task lagi", proses, sukses, skip)
                continue

            selected = next((t for t in tasks if str(t["id"]) not in attempted), None)
            if selected is None:
                attempted.clear()
                skip += 1
                wait_spinner(DELAY, "Memuat ulang daftar task", proses, sukses, skip)
                continue

            task_id = selected["id"]

            with console.status(
                progress_text(proses, sukses, skip, f"Start task {task_id}..."),
                spinner="dots",
            ):
                status_code, result = start_task(task_id)

            if _contains_hourly_pause_message(result):
                latest_stats = fetch_account_stats()
                display_hourly_limit_status(latest_stats, result)
                rule = get_hourly_rule(latest_stats, "instagram", "follow") or {}
                display_hourly_limit_result(
                    latest_stats.get("username", PROFILE_NAME or "-"),
                    follow_count, rule.get("limit", server_limit),
                    rule.get("retry_min", "-"),
                )
                tree_print(Panel(
                    "[bold red]JEDA SERVER TERDETEKSI[/bold red]\n\n"
                    "[bold white]Server melaporkan batas aktivitas per jam. "
                    "Bot menunggu sesuai retry_min lalu memeriksa status secara otomatis.[/bold white]",
                    border_style="red",
                    expand=True,
                ))
                wait_for_hourly_retry(
                    latest_stats,
                    result,
                    platform="instagram",
                    action="follow",
                )
                attempted.clear()
                slot_errors = 0
                follow_count = 0
                active_username = str(latest_stats.get("username") or "").strip().lower()
                if active_username:
                    _hourly_limit_notified.discard(("instagram", active_username))
                continue

            if isinstance(result, dict) and result.get("code") == "SLOTS_TAKEN":
                attempted.add(str(task_id))
                slot_errors += 1
                skip += 1
                if slot_errors >= MAX_SLOT_ERRORS:
                    attempted.clear()
                    slot_errors = 0
                    wait_spinner(DELAY, "Mencari ulang task", proses, sukses, skip)
                else:
                    wait_spinner(1, "Slot penuh, coba task lain", proses, sukses, skip)
                continue

            if not (200 <= status_code < 300 and isinstance(result, dict) and result.get("ok")):
                attempted.add(str(task_id))
                skip += 1
                wait_spinner(1, "Gagal start task, lanjut", proses, sukses, skip)
                continue

            slot_errors = 0
            attempted.add(str(task_id))
            actual_task = result.get("task") or selected

            save_social_account_id(result)

            proses += 1

            check_result = None

            target_username = (
                actual_task.get("target_username")
                or actual_task.get("username")
                or ""
            )
            follow_result = None
            verify_result = None

            if target_username:
                with console.status(
                    progress_text(proses, sukses, skip, f"Auto follow @{target_username}..."),
                    spinner="dots",
                ):
                    follow_result = auto_follow_username(str(target_username))
                if isinstance(follow_result, dict) and follow_result.get("success"):
                    follow_count += 1

                if isinstance(follow_result, dict) and not follow_result.get("success"):
                    err_text = str(follow_result.get("error") or "").lower()
                    raw_text = str(follow_result.get("raw") or "").lower()
                    if any(m in err_text or m in raw_text for m in _SUSPEND_MARKERS) \
                            or "checkpoint" in raw_text:
                        notify_worker_suspended(
                            PROFILE_NAME or stats.get("username", "-"),
                            target_username,
                            follow_result.get("error") or "suspend terdeteksi saat follow",
                        )
                        tree_print(Panel(
                            "[bold red]AUTOMATION DIHENTIKAN[/bold red]\n\n"
                            "[bold white]Follow gagal karena akun Instagram suspend.[/bold white]",
                            border_style="red",
                            expand=True,
                        ))
                        return

            if not isinstance(follow_result, dict) or not follow_result.get("success"):
                skip += 1
                with console.status(
                    progress_text(proses, sukses, skip, f"Cancel task {task_id}..."),
                    spinner="dots",
                ):
                    cancel_code, cancel_res = cancel_task(task_id)
                if isinstance(cancel_res, dict) and cancel_res.get("cancel_accepted") is True:
                    _cancel_counter += 1
                    tree_print(
                        f"[green]Task {task_id} berhasil dikirim untuk dibatalkan "
                        f"(HTTP {cancel_code}); hitungan cancel: {_cancel_counter}/{MAX_CANCEL}.[/green]"
                    )
                    if _cancel_counter >= MAX_CANCEL:
                        _cancel_counter = 0
                        _cancel_pause_until = time.time() + 3600
                        tree_print(
                            "[bold red]BATAS CANCEL 15/15 TERCAPAI — automation dijeda 1 jam "
                            "untuk anti-limit.[/bold red]"
                        )
                        _wait_single_worker_cancel_cooldown()
                        attempted.clear()
                else:
                    tree_print(
                        f"[yellow]Cancel task {task_id} belum terkonfirmasi "
                        f"(HTTP {cancel_code}): {cancel_res}; tidak dihitung.[/yellow]"
                    )
            else:
                sukses += 1
                wait_spinner(DELAY, "Memeriksa hasil task", proses, sukses, skip)
                with console.status(
                    progress_text(proses, sukses, skip, f"API Check task {task_id}..."),
                    spinner="dots",
                ):
                    check_code, check_result = api_check(task_id)
                if not (200 <= check_code < 300 and isinstance(check_result, dict)):
                    check_result = None

                if check_result is not None:
                    raw_code = str(check_result.get("code") or check_result.get("status") or "").strip().lower()
                    if raw_code in ("queued", "queue", "pending", "wait", "waiting", "not_active"):
                        verify_result = {
                            "verified": False,
                            "pending": True,
                            "attempts": 1,
                            "code": check_code,
                            "found": check_result.get("found"),
                            "status_code": check_result.get("code"),
                        }
                    elif _api_check_is_verified(check_result):
                        verify_result = {
                            "verified": True,
                            "pending": False,
                            "attempts": 1,
                            "code": check_code,
                            "found": check_result.get("found"),
                            "status_code": check_result.get("code"),
                        }
                    else:
                        verify_result = check_follow_status(task_id, proses, sukses, skip)
                        if verify_result.get("pending"):
                            tree_print(Panel(
                                "[bold yellow]Follow sudah dikirim. Status: Sedang Ditinjau (queued).[/bold yellow]\n"
                                "[dim]Server akan memproses antrean secara otomatis.[/dim]",
                                border_style="yellow", expand=True
                            ))
                        elif not verify_result.get("verified"):
                            tree_print(Panel(
                                f"[bold yellow]Follow belum terverifikasi setelah "
                                f"{verify_result.get('attempts')} percobaan.[/bold yellow]\n"
                                "[dim]Task tetap dianggap selesai lokal; server akan memproses antrean.[/dim]",
                                border_style="yellow", expand=True
                            ))
                else:
                    verify_result = None

            with console.status(
                progress_text(proses, sukses, skip, "Memuat saldo terbaru..."),
                spinner="dots",
            ):
                latest_stats = fetch_account_stats()

            latest_rule = get_hourly_rule(latest_stats, "instagram", "follow") or {}
            try:
                latest_limit = int(float(latest_rule.get("limit")))
                if latest_limit > 0:
                    server_limit = latest_limit
            except (TypeError, ValueError):
                pass

            hourly_limit_info = None
            try:
                active_username = str(latest_stats.get("username") or PROFILE_NAME or "-").strip().lower()
                server_paused = is_hourly_pause_active(latest_stats)
                local_limit_reached = follow_count >= server_limit

                if server_paused or local_limit_reached:
                    key = ("instagram", active_username or "unknown")
                    if key not in _hourly_limit_notified:
                        rule = get_hourly_rule(latest_stats, "instagram", "follow") or {}
                        hourly_limit_info = {
                            "limit": rule.get("limit", server_limit),
                            "retry_min": rule.get("retry_min", "-"),
                        }
                        _hourly_limit_notified.add(key)
            except Exception:
                hourly_limit_info = None

            display_success(
                actual_task, check_result, follow_result,
                verify_result=verify_result,
                account_stats=latest_stats,
                hourly_limit_info=hourly_limit_info,
            )
            telegram_send_task(actual_task, check_result, follow_result, verify_result)

            if not isinstance(follow_result, dict) or not follow_result.get("success"):
                tree_print(Panel(
                    "[bold yellow]TASK GAGAL / DIBATALKAN. Worker tetap berjalan dan mencari task berikutnya.[/bold yellow]",
                    border_style="yellow", expand=True
                ))

            server_paused = (
                _normalise_platform("instagram")
                in _paused_platforms(latest_stats.get("net_paused"))
            )
            local_limit_reached = follow_count >= server_limit

            # Tidak lagi bergantung pada target_username: pause server atau
            # limit lokal harus memicu timer walau task tanpa username.
            if server_paused or local_limit_reached:
                rule = get_hourly_rule(latest_stats, "instagram", "follow") or {}
                retry_min = rule.get("retry_min", "-")
                display_hourly_limit_result(
                    latest_stats.get("username", PROFILE_NAME or "-"),
                    follow_count, server_limit, retry_min,
                )

                latest_check = fetch_account_stats()
                wait_for_hourly_retry(
                    latest_check,
                    platform="instagram",
                    action="follow",
                    stats_fetcher=fetch_account_stats,
                )
                follow_count = 0
                active_username = str(latest_check.get("username") or "").strip().lower()
                if active_username:
                    _hourly_limit_notified.discard(("instagram", active_username))
                attempted.clear()
                continue

            if target_username:
                wait = random.uniform(*IG_FOLLOW_DELAY)
                wait_spinner(int(wait), "Jeda anti-block follow", proses, sukses, skip)
            else:
                wait_spinner(DELAY, "Menuju task berikutnya", proses, sukses, skip)

        except KeyboardInterrupt:
            tree_print("\n[bold yellow]Automation dihentikan.[/bold yellow]")
            break
        except requests.RequestException:
            skip += 1
            wait_spinner(DELAY, "Retry request", proses, sukses, skip)
        except Exception:
            skip += 1
            wait_spinner(DELAY, "Retry", proses, sukses, skip)

def menu_withdraw():
    """Pengajuan withdraw manual untuk akun/worker yang dipilih."""
    os.system("clear")
    from worker_manager import WorkerManager

    manager = WorkerManager()
    workers = manager.load_all()
    selected_worker = None

    if workers:
        tree_print(Panel(
            "[bold cyan]PILIH AKUN UNTUK WITHDRAW[/bold cyan]\n\n" +
            "\n".join(
                f"[bold white]{i}. @{escape(str(w.profile_name or w.username or '-'))} (W{w.worker_id})[/bold white]"
                for i, w in enumerate(workers, 1)
            ),
            border_style="bright_blue",
        ))
        raw_choice = console.input("[bold cyan]Pilih nomor akun (0 batal): [/bold cyan]").strip()
        if raw_choice == "0":
            return
        try:
            index = int(raw_choice) - 1
            if index < 0 or index >= len(workers):
                raise ValueError
            selected_worker = workers[index]
        except ValueError:
            tree_print("[bold red]Pilihan akun tidak valid.[/bold red]")
            console.input("\n[dim]Tekan Enter untuk kembali...[/dim]")
            return

        with console.status("[bold cyan]Memuat saldo dan wallet akun...[/bold cyan]", spinner="dots"):
            selected_worker.refresh_stats()
            try:
                wallet_address, wallet_details = get_wallet_address_from_api(
                    selected_worker.pr_session, method=PAYOUT_METHOD,
                    cookies=selected_worker.pr_cookies
                )
            except (requests.RequestException, ValueError, RuntimeError) as exc:
                tree_print(Panel(f"[bold red]WALLET GAGAL DIMUAT[/bold red]\n{escape(str(exc))}", border_style="red"))
                console.input("\n[dim]Tekan Enter...[/dim]")
                return
        username = selected_worker.username
        balance_raw = selected_worker.balance
        request_withdraw = selected_worker.withdraw_request
        get_history = selected_worker.fetch_withdraw_transactions
    else:
        stats = fetch_account_stats()
        username = stats.get("username", PROFILE_NAME or "-")
        balance_raw = stats.get("balance", "0")
        try:
            wallet_address, wallet_details = get_wallet_address_from_api(session, method=PAYOUT_METHOD)
        except (requests.RequestException, ValueError, RuntimeError) as exc:
            tree_print(Panel(f"[bold red]WALLET GAGAL DIMUAT[/bold red]\n{escape(str(exc))}", border_style="red"))
            console.input("\n[dim]Tekan Enter...[/dim]")
            return
        request_withdraw = withdraw_request
        get_history = fetch_withdraw_transactions

    try:
        balance = float(balance_raw)
    except (TypeError, ValueError):
        balance = 0.0

    tree_print(Panel(
        "[bold cyan]DETAIL WITHDRAW MANUAL[/bold cyan]\n\n"
        f"[bold]Username :[/bold] @{escape(str(username))}\n"
        f"[bold]Saldo    :[/bold] ${balance:.2f}\n"
        f"[bold]Wallet   :[/bold] {escape(str(wallet_address))}\n"
        f"[bold]Method   :[/bold] {PAYOUT_METHOD}",
        border_style="bright_blue",
    ))

    withdraw_meta = (wallet_details or {}).get("withdraw") or {}
    if withdraw_meta.get("paused") is True:
        tree_print("[bold yellow]Withdraw sedang dijeda oleh server.[/bold yellow]")
        console.input("\n[dim]Tekan Enter...[/dim]")
        return
    method_info = next((m for m in (withdraw_meta.get("methods") or [])
                        if isinstance(m, dict) and m.get("id") == PAYOUT_METHOD), None)
    if not method_info:
        tree_print("[bold red]Metode withdraw tidak tersedia pada akun ini.[/bold red]")
        console.input("\n[dim]Tekan Enter...[/dim]")
        return
    email_meta = withdraw_meta.get("email") or {}
    if email_meta.get("required") and not email_meta.get("verified"):
        tree_print("[bold yellow]Email akun PR.SOCIAL belum terverifikasi.[/bold yellow]")
        console.input("\n[dim]Tekan Enter...[/dim]")
        return

    raw_amount = console.input("[bold cyan]Nominal withdraw: $[/bold cyan]").strip().replace(",", ".")
    try:
        amount = round(float(raw_amount), 2)
        minimum = float(method_info.get("min", 0) or 0)
        if amount <= 0 or amount > balance or amount < minimum:
            raise ValueError
    except (TypeError, ValueError):
        tree_print(f"[bold red]Nominal tidak valid. Saldo ${balance:.2f}; minimum ${float(method_info.get('min', 0) or 0):.2f}.[/bold red]")
        console.input("\n[dim]Tekan Enter...[/dim]")
        return

    rows, history_error = get_history()
    if rows is None:
        tree_print(f"[bold yellow]Withdraw ditahan: gagal memeriksa riwayat payout ({escape(str(history_error))}).[/bold yellow]")
        console.input("\n[dim]Tekan Enter...[/dim]")
        return
    pending = find_pending_withdrawals(rows)
    if pending:
        tree_print("[bold yellow]Masih ada transaksi withdraw yang belum selesai. Tunggu hingga status final.[/bold yellow]")
        console.input("\n[dim]Tekan Enter...[/dim]")
        return

    confirm = console.input(
        f"\n[bold yellow]Kirim withdraw ${amount:.2f} dari @{username} ke wallet di atas? Ketik YA untuk konfirmasi: [/bold yellow]"
    ).strip().upper()
    if confirm != "YA":
        tree_print("[yellow]Withdraw dibatalkan; tidak ada request dikirim.[/yellow]")
        console.input("\n[dim]Tekan Enter...[/dim]")
        return

    with console.status("[bold white]Mengirim request withdraw manual...[/bold white]", spinner="dots"):
        status_code, result = request_withdraw(amount, PAYOUT_METHOD, wallet_address, WITHDRAW_API_KEY)
    if 200 <= status_code < 300 and isinstance(result, dict) and result.get("ok") is True:
        tree_print(Panel(
            f"[bold green]REQUEST WITHDRAW DITERIMA SERVER[/bold green]\n"
            f"Username : @{escape(str(username))}\nAmount   : ${amount:.2f}\n"
            f"Wallet   : {escape(str(wallet_address))}\n"
            f"Response : {escape(json.dumps(result))}\n\n"
            "[dim]Ini bukti pengajuan diterima server, bukan bukti dana sudah masuk.[/dim]",
            border_style="green",
        ))
    else:
        tree_print(Panel(f"[bold red]WITHDRAW GAGAL ({status_code})[/bold red]\n{escape(json.dumps(result))}", border_style="red"))
    console.input("\n[dim]Tekan Enter untuk kembali...[/dim]")
    
def menu_setting_wallet():
    os.system("clear")
    try:
        address, details = get_wallet_address_from_api(session, PAYOUT_METHOD)
        tree_print(Panel(
            "[bold green]WALLET TERDETEKSI DARI API PR.SOCIAL[/bold green]\n\n"
            f"[bold]Method[/bold] : {escape(PAYOUT_METHOD)}\n"
            f"[bold]Address[/bold]: {escape(address)}\n"
            f"[bold]Saldo[/bold]  : ${escape(str(details.get('balance') or '0'))}\n\n"
            "[dim]Alamat dikelola di akun PR.SOCIAL. Bot tidak meminta atau menyimpan alamat manual.[/dim]",
            border_style="green",
        ))
    except (requests.RequestException, ValueError, RuntimeError) as exc:
        tree_print(Panel(
            f"[bold red]WALLET BELUM DAPAT DIDETEKSI[/bold red]\n{escape(str(exc))}",
            border_style="red",
        ))
    console.input("\n[dim]Tekan Enter untuk kembali...[/dim]")


def _cookie_dict_from_database(value, extractor):
    """Normalisasi cookie lama dari dict atau string ke format cookie dict."""
    if isinstance(value, dict):
        # Format dict yang sudah terstruktur.
        cleaned = {str(k): str(v) for k, v in value.items() if v is not None and str(v)}
        # Beberapa database lama menyimpan satu cookie string dalam field value.
        if len(cleaned) == 1:
            only_value = next(iter(cleaned.values()))
            if ";" in only_value and "=" in only_value:
                try:
                    return extractor(parse_raw_cookie_string(only_value))
                except Exception:
                    pass
        return extractor(cleaned) or cleaned
    if isinstance(value, str) and value.strip():
        try:
            return extractor(parse_raw_cookie_string(value.strip()))
        except Exception:
            return {}
    return {}


def load_existing_profile():
    """Muat database tunggal atau backup multi-worker tanpa meminta cookie ulang."""
    global PROFILE_NAME, PROFILE_DATABASE_PATH, WALLET_ADDRESS, IG_COOKIES
    global LEGACY_WORKER_DATA

    default_db = ACTIVE_DATABASE_FILE or (ACTIVE_DATABASE_DIR / "workers.json")
    if ACTIVE_DATABASE_FILE and ACTIVE_DATABASE_FILE.is_file():
        path_input = str(ACTIVE_DATABASE_FILE)
    else:
        tree_print(Panel(
            "[bold red]DATABASE AKTIF TIDAK DITEMUKAN[/bold red]\n"
            "Pilih database melalui menu Gunakan Database Tersedia.",
            border_style="red",
        ))
        return None

    database = Path(path_input).expanduser()
    if not database.is_absolute() and not database.is_file():
        candidate = ACTIVE_DATABASE_DIR / database
        if candidate.is_file():
            database = candidate
    if not database.is_file():
        tree_print(Panel(f"[bold red]DATABASE TIDAK DITEMUKAN[/bold red]\n\n{escape(str(database))}", border_style="red"))
        return None

    try:
        root_data = json.loads(database.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError) as exc:
        tree_print(Panel(f"[bold red]DATABASE GAGAL DIBACA[/bold red]\n\n{escape(str(exc))}", border_style="red"))
        return None
    if not isinstance(root_data, dict):
        tree_print(Panel("[bold red]FORMAT DATABASE TIDAK VALID[/bold red]", border_style="red"))
        return None

    def normalize_worker(raw):
        """Ambil objek data worker; mendukung wrapper export dan JSON worker tunggal."""
        if not isinstance(raw, dict):
            return None
        data = raw.get("data") if isinstance(raw.get("data"), dict) else raw
        cookies = data.get("cookies") if isinstance(data.get("cookies"), dict) else {}
        pr_source = (cookies.get("pr_social") or cookies.get("pr") or
                     data.get("pr_cookies") or data.get("cookies_pr") or
                     data.get("pr_social_cookies") or {})
        ig_source = (cookies.get("instagram") or cookies.get("ig") or
                     data.get("ig_cookies") or data.get("cookies_ig") or
                     data.get("instagram_cookies") or {})
        # Cookie datar lama: pisahkan key PR dan Instagram dari satu dict.
        if not pr_source and not ig_source and cookies:
            pr_keys = {k: v for k, v in cookies.items() if k in {"token", "kd", "door"}}
            ig_keys = {k: v for k, v in cookies.items() if k in {
                "sessionid", "csrftoken", "ds_user_id", "datr", "ig_did",
                "mid", "rur", "wd", "dpr", "ps_l", "ps_n"
            }}
            pr_source, ig_source = pr_keys, ig_keys
        pr = _cookie_dict_from_database(pr_source, extract_pr_social_cookies)
        ig = _cookie_dict_from_database(ig_source, extract_instagram_cookies)
        if not pr.get("token") and isinstance(pr_source, dict):
            pr = extract_pr_social_cookies(clean_cookies(pr_source))
        if not ig.get("sessionid") and isinstance(ig_source, dict):
            ig = extract_instagram_cookies(clean_cookies(ig_source))
        if not pr.get("token") or not ig.get("sessionid"):
            return None
        normalized = dict(data)
        normalized["cookies"] = {"pr_social": pr, "instagram": ig}
        return normalized

    # Format backup/export: total_worker + workers[] + setiap item memiliki data{}.
    LEGACY_WORKER_DATA.clear()
    wrapper_workers = root_data.get("workers")
    if isinstance(wrapper_workers, list):
        for index, item in enumerate(wrapper_workers, start=1):
            if not isinstance(item, dict):
                continue
            worker_data = normalize_worker(item)
            if not worker_data:
                continue
            try:
                worker_id = int(worker_data.get("worker_id") or
                                re.search(r"(\d+)", str(item.get("worker", ""))).group(1))
            except (TypeError, ValueError, AttributeError):
                worker_id = index
            if root_data.get("database_name") and isinstance(root_data.get("workers"), list):
                source_name = database.name
            else:
                source_name = Path(str(item.get("file_asal") or f"pr_social_{worker_id}.json")).name
            LEGACY_WORKER_DATA.append({
                "worker_id": worker_id,
                "file": source_name,
                "data": worker_data,
            })
        valid_workers = sorted(LEGACY_WORKER_DATA, key=lambda x: x["worker_id"])
        if not valid_workers:
            tree_print(Panel(
                "[bold red]COOKIE TIDAK DITEMUKAN DI DATABASE BACKUP[/bold red]\n"
                "Tidak ada worker yang memiliki token PR Social dan sessionid Instagram.",
                border_style="red"
            ))
            return None
        LEGACY_WORKER_DATA[:] = valid_workers
        data = valid_workers[0]["data"]
    else:
        data = normalize_worker(root_data)
        if not data:
            tree_print(Panel(
                "[bold red]COOKIE PR SOCIAL / INSTAGRAM TIDAK LENGKAP[/bold red]\n"
                "Database tidak memiliki token PR Social dan sessionid Instagram yang valid.",
                border_style="red"
            ))
            return None

    cookies = data.get("cookies") or {}
    pr_cookies = dict(cookies.get("pr_social") or {})
    ig_cookies = dict(cookies.get("instagram") or {})
    PROFILE_DATABASE_PATH = database
    try:
        import worker_manager as _worker_manager
        _worker_manager.BASE_DIR = database.parent
        _worker_manager.DATABASE_FILE = database
    except ImportError:
        pass
    PROFILE_NAME = str(data.get("profile") or data.get("username") or "").strip().lower().lstrip("@") or None
    WALLET_ADDRESS = ""  # alamat lama di database diabaikan; sumber resmi adalah API /wallet
    IG_COOKIES = ig_cookies

    worker_note = f"\n[bold white]Worker backup  :[/bold white] {len(LEGACY_WORKER_DATA)} terdeteksi" if LEGACY_WORKER_DATA else ""
    tree_print(Panel(
        "[bold green]DATABASE BERHASIL DIMUAT[/bold green]\n\n"
        f"[bold white]Profil       :[/bold white] {escape(PROFILE_NAME or '-') }\n"
        f"[bold white]File         :[/bold white] {escape(database.name)}\n"
        "[bold white]Cookie PR    :[/bold white] [bold green]TERDETEKSI[/bold green]\n"
        "[bold white]Cookie IG    :[/bold white] [bold green]TERDETEKSI[/bold green]\n"
        "[bold white]Wallet       :[/bold white] [cyan]otomatis dari API /wallet[/cyan]"
        f"{worker_note}",
        border_style="green", expand=True
    ))
    return pr_cookies, ig_cookies


def setup_new_profile():
    global PROFILE_NAME, WALLET_ADDRESS
    global PROFILE_DATABASE_PATH, IG_COOKIES

    tree_print(Panel(
        "[bold cyan]LOAD COOKIES[/bold cyan]\n"
        "Masukkan path file cookies untuk PR Social dan Instagram.",
        border_style="bright_blue"
    ))

    pr_cookies, ig_cookies = load_all_cookies_files()

    if not pr_cookies or not ig_cookies:
        tree_print("[bold red]Cookies tidak valid atau kosong.[/bold red]")
        return None

    if not pr_cookies.get("token"):
        tree_print("[bold red]Cookies PR Social tidak lengkap: token tidak ditemukan.[/bold red]")
        return None

    if not ig_cookies.get("sessionid"):
        tree_print("[bold red]Cookies Instagram tidak lengkap.[/bold red]")
        return None

    init_pr_session(pr_cookies)
    IG_COOKIES = ig_cookies

    tree_print("[cyan]Memeriksa akun PR Social...[/cyan]")

    profile_stats = fetch_account_stats()

    if not profile_stats:
        tree_print("[bold red]Gagal memverifikasi cookies PR Social.[/bold red]")
        return None

    detected_username = str(
        profile_stats.get("username", "")
    ).strip().lower()

    if not detected_username or detected_username == "-":
        tree_print("[bold red]Username gagal dideteksi.[/bold red]")
        return None

    PROFILE_NAME = detected_username
    PROFILE_DATABASE_PATH = get_profile_database(PROFILE_NAME)

    tree_print(Panel(
        "[bold green]USERNAME BERHASIL DIDETEKSI[/bold green]\n\n"
        f"Username: {escape(PROFILE_NAME)}\n"
        f"Saldo: ${profile_stats.get('balance', 0)}",
        border_style="green"
    ))

    try:
        WALLET_ADDRESS, _wallet_details = get_wallet_address_from_api(session, PAYOUT_METHOD)
    except (requests.RequestException, ValueError, RuntimeError) as exc:
        tree_print(Panel(
            f"[bold red]WALLET TIDAK DAPAT DIDETEKSI DARI API[/bold red]\n{escape(str(exc))}",
            border_style="red",
        ))
        return None

    save_profile_database({
        "profile": PROFILE_NAME,
        "cookies": {
            "pr_social": dict(pr_cookies),
            "instagram": dict(ig_cookies)
        }
    })

    tree_print(Panel(
        "[bold green]DATABASE BERHASIL DIBUAT[/bold green]\n\n"
        f"Profile: {escape(PROFILE_NAME)}\n"
        f"Database: {escape(str(PROFILE_DATABASE_PATH))}\n"
        "Cookies dan wallet sudah tersimpan.",
        border_style="green"
    ))

    return pr_cookies, ig_cookies


def main():
    global IG_COOKIES, SOCIAL_ACCOUNT_ID
    global PROFILE_NAME, WALLET_ADDRESS, PROFILE_DATABASE_PATH

    from worker_manager import WorkerManager, list_workers

    os.system("clear")

    # Urutan akses: lisensi/trial -> login cookies -> menu utama.
    if not license_gate():
        tree_print("[bold red]Program dihentikan. Akses ditolak.[/bold red]")
        raise SystemExit(1)

    if not cookies_login_menu():
        tree_print("[yellow]Program ditutup.[/yellow]")
        raise SystemExit(0)

    existing_profile = load_existing_profile()

    if existing_profile is None:
        result = setup_new_profile()
        if not result:
            tree_print("[bold red]Setup profil gagal.[/bold red]")
            raise SystemExit(1)
        pr_cookies, ig_cookies = result
    else:
        pr_cookies, ig_cookies = existing_profile

    if not pr_cookies.get("token"):
        tree_print("[bold red]Cookie PR Social tidak lengkap: token tidak ditemukan.[/bold red]")
        raise SystemExit(1)

    if not ig_cookies.get("sessionid") or not ig_cookies.get("csrftoken"):
        tree_print("[bold red]Cookie Instagram tidak lengkap.[/bold red]")
        raise SystemExit(1)

    init_pr_session(pr_cookies)
    IG_COOKIES = ig_cookies

    with console.status(
        "[bold cyan]Memverifikasi login PR Social...[/bold cyan]",
        spinner="dots"
    ):
        profile_stats = fetch_account_stats()

    detected_profile = str(
        profile_stats.get("username", "")
    ).strip().lower()

    if not detected_profile or detected_profile == "-":
        tree_print(Panel(
            "[bold red]LOGIN PR SOCIAL GAGAL[/bold red]\n\n"
            "Username tidak berhasil dideteksi.\n"
            "Periksa kembali cookies PR Social.",
            border_style="red"
        ))
        raise SystemExit(1)

    if PROFILE_NAME and detected_profile != str(PROFILE_NAME).lower():
        tree_print(Panel(
            "[bold red]USERNAME DATABASE TIDAK COCOK[/bold red]\n\n"
            f"Database : {escape(str(PROFILE_NAME))}\n"
            f"Login    : {escape(detected_profile)}",
            border_style="red"
        ))
        raise SystemExit(1)

    PROFILE_NAME = detected_profile
    save_profile_cookies(pr_cookies, ig_cookies)

    WALLET_ADDRESS = None

    if not setup_profile_wallet():
        tree_print("[bold red]Wallet belum dapat dideteksi dari API PR.SOCIAL.[/bold red]")
        raise SystemExit(1)

    time.sleep(2)

    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        tree_print(Panel(
            "[bold yellow]Telegram Bot belum dikonfigurasi[/bold yellow]\n\n"
            "Set environment variable berikut sebelum menjalankan:\n"
            "[cyan]TELEGRAM_BOT_TOKEN[/cyan] = token dari @BotFather\n"
            "[cyan]TELEGRAM_CHAT_ID[/cyan] = chat ID Anda",
            border_style="yellow",
            expand=True
        ))

    while True:
        os.system("clear")

        with console.status(
            "[bold cyan]Memuat database dan statistik worker...[/bold cyan]",
            spinner="dots"
        ):
            display_manager = WorkerManager()
            database_workers = display_manager.load_all()

            if ACTIVE_DATABASE_FILE:
                selected_path = ACTIVE_DATABASE_FILE.resolve()
                database_workers = [
                    worker for worker in database_workers
                    if worker.db_path.resolve() == selected_path
                ]

            for worker in database_workers:
                try:
                    worker.refresh_stats()
                except Exception:
                    pass

        license_key = SLX_LICENSE_INFO.get(
            "license_key", "Tidak tersedia"
        )
        license_status = SLX_LICENSE_INFO.get(
            "status", "active"
        )

        database_name = (
            ACTIVE_DATABASE_FILE.name
            if ACTIVE_DATABASE_FILE
            else "-"
        )

        P = "[bold white]"
        H = "[bold green]"

        logo = fr"""
{P}╔═╗╦═╗  ╔═╗╔═╗╔═╗╦╔═╗╦    ╔═╗╦ ╦╔╦╗╔═╗
{P}╠═╝╠╦╝  ╚═╗║ ║║  ║╠═╣║    ╠═╣║ ║ ║ ║ ║
{P}╩  ╩╚═  ╚═╝╚═╝╚═╝╩╩ ╩╩═╝  ╩ ╩╚═╝ ╩ ╚═╝
       {H}Created By Sllowly Xynraa[/]
"""

        account_tree = Tree(
            "[bold cyan]ACCOUNT INFO[/bold cyan]",
            guide_style="bold cyan"
        )

        account_tree.add(
            f"[bold white]Database : [/bold white]"
            f"[cyan]{escape(database_name)}[/cyan]"
        )

        account_tree.add(
            f"[bold white]Total Worker : [/bold white]"
            f"[bold green]{len(database_workers)}[/bold green]"
        )

        worker_group = account_tree.add(
            "[bold cyan]DAFTAR WORKER[/bold cyan]"
        )

        if database_workers:
            for worker in database_workers:
                worker_name = (
                    getattr(worker, "username", None)
                    or getattr(worker, "profile_name", None)
                    or "-"
                )

                worker_node = worker_group.add(
                    f"[bold yellow]W{worker.worker_id}[/bold yellow] "
                    f"[bold white]: @{escape(str(worker_name))}[/bold white]"
                )

                worker_node.add(
                    f"[bold white]Saldo : "
                    f"[bold green]{escape(str(worker.balance))}[/bold green][/bold white]"
                )

                worker_node.add(
                    f"[bold white]Success : "
                    f"[bold green]{worker.approved}[/bold green][/bold white]"
                )

                worker_node.add(
                    f"[bold white]Reject : "
                    f"[bold red]{worker.rejected}[/bold red][/bold white]"
                )
        else:
            worker_group.add(
                "[bold yellow]Belum ada worker dalam database.[/bold yellow]"
            )

        account_tree.add(
            f"[bold white]License : [/bold white]"
            f"[yellow]{escape(str(license_key))}[/yellow] "
            f"[bold green]{escape(str(license_status).upper())}[/bold green]"
        )

        console.print(
            Panel(
                Group(
                    Align(
                        Text.from_markup(logo),
                        align="center"
                    ),
                    Rule(style="cyan"),
                    Panel(
                        account_tree,
                        border_style="cyan",
                        padding=(1, 2),
                        expand=True
                    )
                ),
                border_style="cyan",
                padding=(1, 1),
                expand=True
            )
        )

        menu_tree = Tree(
            "[bold cyan]MENU UTAMA[/bold cyan]",
            guide_style="bold white"
        )

        menu_items = [
            ("1", "Mulai automation (akun aktif)"),
            ("2", "Test auto follow 1 username"),
            ("3", "Withdraw"),
            ("4", "Deteksi wallet dari API"),
            ("5", "Periksa Instagram (cek suspend)"),
            ("6", "Informasi lisensi"),
            ("7", "Pusat bantuan"),
            ("8", "Multi Automation (semua worker)"),
            ("9", "Lihat daftar worker"),
            ("0", "Keluar"),
        ]

        for number, label in menu_items:
            menu_tree.add(
                f"[bold yellow]{number}.[/bold yellow] "
                f"[bold white]{label}[/bold white]"
            )

        tree_print(menu_tree)

        choice = console.input(
            "[bold cyan]Pilih menu : [/bold cyan]"
        ).strip()

        if choice == "1":
            run_automation()
            console.input(
                "\n[dim]Tekan Enter untuk kembali ke menu...[/dim]"
            )

        elif choice == "2":
            username = console.input(
                "[bold cyan]Username Instagram: [/bold cyan]"
            ).strip().lstrip("@")

            if username:
                tree_print(
                    f"[dim]Memproses @{escape(username)}...[/dim]"
                )

                result = auto_follow_username(username)

                result_tree = Tree(
                    "[bold cyan]TEST AUTO FOLLOW[/bold cyan]",
                    guide_style="bold white"
                )

                result_tree.add(
                    f"[bold white]Username : @{escape(username)}[/bold white]"
                )
                result_tree.add(
                    f"[bold white]Success : {result.get('success')}[/bold white]"
                )
                result_tree.add(
                    f"[bold white]Following : {escape(str(result.get('following')))}[/bold white]"
                )
                result_tree.add(
                    f"[bold white]User ID : {escape(str(result.get('user_id')))}[/bold white]"
                )
                result_tree.add(
                    f"[bold white]Error : {escape(str(result.get('error')))}[/bold white]"
                )

                tree_print(result_tree)

            console.input(
                "\n[dim]Tekan Enter untuk kembali ke menu...[/dim]"
            )

        elif choice == "3":
            menu_withdraw()

        elif choice == "4":
            menu_setting_wallet()

        elif choice == "5":
            # Periksa seluruh akun Instagram pada database aktif. Jika program
            # berjalan dengan profil single/legacy, gunakan cookie profil aktif.
            check_targets = []
            if ACTIVE_DATABASE_FILE:
                try:
                    checker_manager = WorkerManager()
                    check_targets = checker_manager.load_all()
                    active_path = ACTIVE_DATABASE_FILE.resolve()
                    check_targets = [
                        worker for worker in check_targets
                        if worker.db_path.resolve() == active_path
                    ]
                except Exception as exc:
                    tree_print(
                        f"[bold red]Gagal memuat worker database: "
                        f"{escape(str(exc))}[/bold red]"
                    )
            else:
                check_targets = [{
                    "worker_id": "-",
                    "profile_name": PROFILE_NAME or "-",
                    "ig_cookies": dict(IG_COOKIES or {}),
                }]

            if not check_targets:
                tree_print(
                    "[bold yellow]Tidak ada akun pada database aktif "
                    "untuk diperiksa.[/bold yellow]"
                )
            else:
                suspend_tree = Tree(
                    "[bold cyan]HASIL PEMERIKSAAN INSTAGRAM[/bold cyan]",
                    guide_style="bold white",
                )
                counts = {"active": 0, "suspended": 0, "unknown": 0}

                for target in check_targets:
                    if isinstance(target, dict):
                        worker_id = target.get("worker_id", "-")
                        username = str(target.get("profile_name") or PROFILE_NAME or "-")
                        cookies = target.get("ig_cookies") or {}
                    else:
                        worker_id = target.worker_id
                        username = str(target.profile_name or "-")
                        cookies = target.ig_cookies or {}

                    node = suspend_tree.add(
                        f"[bold yellow]W{worker_id}[/bold yellow] "
                        f"[white]@{escape(username.lstrip('@'))}[/white]"
                    )

                    if not cookies.get("sessionid"):
                        status = "unknown"
                        reason = "Cookie sessionid tidak tersedia"
                    else:
                        try:
                            with console.status(
                                f"[cyan]Memeriksa Instagram @{escape(username)}...[/cyan]",
                                spinner="dots",
                            ):
                                check_result = check_instagram_suspend(cookies, username)
                            reason = str(check_result.get("reason") or "-")
                            if check_result.get("suspended"):
                                status = "suspended"
                            elif str(reason).lower().startswith("network:"):
                                status = "unknown"
                            else:
                                status = "active"
                        except Exception as exc:
                            status = "unknown"
                            reason = str(exc)

                    counts[status] += 1
                    if status == "active":
                        node.add("[bold green]STATUS: AKTIF / TIDAK TERDETEKSI SUSPEND[/bold green]")
                    elif status == "suspended":
                        node.add("[bold red]STATUS: TERDETEKSI SUSPEND / CHECKPOINT[/bold red]")
                    else:
                        node.add("[bold yellow]STATUS: TIDAK DAPAT DIPASTIKAN[/bold yellow]")
                    node.add(f"[dim]Keterangan: {escape(reason)}[/dim]")

                tree_print(suspend_tree)
                tree_print(
                    Panel(
                        f"[green]Aktif: {counts['active']}[/green]  |  "
                        f"[red]Suspend: {counts['suspended']}[/red]  |  "
                        f"[yellow]Tidak diketahui: {counts['unknown']}[/yellow]\n"
                        "[dim]Hasil pemeriksaan berbasis respons Instagram saat ini; "
                        "status tidak diketahui bukan berarti akun suspend.[/dim]",
                        title="[bold cyan]RINGKASAN CEK INSTAGRAM[/bold cyan]",
                        border_style="bright_blue",
                    )
                )

            console.input(
                "\\n[dim]Tekan Enter untuk kembali ke menu...[/dim]"
            )

        elif choice == "6":
            license_tree = Tree(
                "[bold cyan]INFORMASI LISENSI[/bold cyan]",
                guide_style="bold white"
            )

            license_tree.add(
                f"[bold white]License Key : [/bold white]"
                f"[yellow]{escape(str(license_key))}[/yellow]"
            )
            license_tree.add(
                f"[bold white]Status : [/bold white]"
                f"[green]{escape(str(license_status).upper())}[/green]"
            )
            license_tree.add(
                f"[bold white]Profile : [/bold white]"
                f"{escape(str(SLX_LICENSE_INFO.get('name') or SLX_LICENSE_INFO.get('profile_name') or '-'))}"
            )
            license_tree.add(
                f"[bold white]Sisa Hari : [/bold white]"
                f"{escape(str(SLX_LICENSE_INFO.get('days_remaining', '-')))}"
            )

            tree_print(license_tree)

            console.input(
                "\n[dim]Tekan Enter untuk kembali ke menu...[/dim]"
            )

        elif choice == "7":
            license_help(license_key)
            console.input(
                "\n[dim]Tekan Enter untuk kembali ke menu...[/dim]"
            )

        elif choice == "8":
            manager = WorkerManager()
            workers_loaded = manager.load_all()

            if ACTIVE_DATABASE_FILE:
                selected_path = ACTIVE_DATABASE_FILE.resolve()
                workers_loaded = [
                    worker for worker in workers_loaded
                    if worker.db_path.resolve() == selected_path
                ]

            if not workers_loaded:
                tree_print(
                    "[bold red]Tidak ada worker di database aktif.[/bold red]"
                )
                console.input(
                    "\n[dim]Tekan Enter untuk kembali...[/dim]"
                )
                continue

            with console.status(
                "[bold cyan]Memuat statistik semua worker...[/bold cyan]",
                spinner="dots"
            ):
                for worker in workers_loaded:
                    try:
                        worker.refresh_stats()
                    except Exception:
                        pass

            worker_tree = Tree(
                f"[bold cyan]DAFTAR MULTI WORKER - {escape(database_name)}[/bold cyan]",
                guide_style="bold white"
            )

            for worker in workers_loaded:
                worker_name = (
                    getattr(worker, "username", None)
                    or getattr(worker, "profile_name", None)
                    or "-"
                )

                node = worker_tree.add(
                    f"[bold yellow]W{worker.worker_id}[/bold yellow] "
                    f"[bold white]@{escape(str(worker_name))}[/bold white]"
                )

                node.add(
                    f"[bold white]Saldo : "
                    f"[bold green]{escape(str(worker.balance))}[/bold green][/bold white]"
                )
                node.add(
                    f"[bold white]Success : "
                    f"[bold green]{worker.approved}[/bold green][/bold white]"
                )
                node.add(
                    f"[bold white]Reject : "
                    f"[bold red]{worker.rejected}[/bold red][/bold white]"
                )
                node.add(
                    f"[bold white]Wallet : "
                    f"{escape(str(worker.wallet_address or '-'))}[/bold white]"
                )

            tree_print(worker_tree)

            confirm = console.input(
                f"\n[bold yellow]Jalankan {len(workers_loaded)} worker dari {escape(database_name)}? (y/n): [/bold yellow]"
            ).strip().lower()

            if confirm != "y":
                tree_print("[yellow]Automation dibatalkan.[/yellow]")
                console.input(
                    "\n[dim]Tekan Enter untuk kembali...[/dim]"
                )
                continue

            start_tree = Tree(
                f"[bold green]MENJALANKAN {len(workers_loaded)} WORKER[/bold green]",
                guide_style="bold green"
            )

            start_tree.add(
                f"[bold white]Database : {escape(database_name)}[/bold white]"
            )
            start_tree.add(
                "[bold white]Tekan Ctrl+C untuk menghentikan semua worker.[/bold white]"
            )

            tree_print(start_tree)

            try:
                manager.run_all()

            except KeyboardInterrupt:
                tree_print(
                    "[bold yellow]Menghentikan semua worker...[/bold yellow]"
                )

                for worker in manager.workers:
                    worker.stop_event.set()

                time.sleep(2)

            console.input(
                "\n[dim]Tekan Enter untuk kembali ke menu...[/dim]"
            )

        elif choice == "9":
            workers_list = list_workers()

            if ACTIVE_DATABASE_FILE:
                workers_list = [
                    worker for worker in workers_list
                    if worker.get("file") == ACTIVE_DATABASE_FILE.name
                ]

            if not workers_list:
                tree_print(
                    "[yellow]Belum ada worker dalam database aktif.[/yellow]"
                )
            else:
                worker_tree = Tree(
                    f"[bold cyan]DAFTAR WORKER - {escape(database_name)}[/bold cyan]",
                    guide_style="bold white"
                )

                for worker in workers_list:
                    node = worker_tree.add(
                        f"[bold yellow]W{worker['worker_id']}[/bold yellow] "
                        f"[bold white]@{escape(str(worker['profile']))}[/bold white]"
                    )

                    node.add(
                        f"[bold white]Database : {escape(str(worker['file']))}[/bold white]"
                    )
                    node.add(
                        f"[bold white]Wallet : "
                        f"{escape(str(worker['wallet'] or '-'))}[/bold white]"
                    )

                tree_print(worker_tree)

            console.input(
                "\n[dim]Tekan Enter untuk kembali...[/dim]"
            )

        elif choice == "10":
            menu_license_center()
            console.input("\\n[dim]Tekan Enter untuk kembali ke menu...[/dim]")

        elif choice == "0":
            tree_print("[bold yellow]Program ditutup.[/bold yellow]")
            break

        else:
            tree_print("[bold red]Pilihan tidak tersedia.[/bold red]")
            time.sleep(1)

if __name__ == "__main__":
    os.system("git pull")

    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as e:
        tree_print(f"[red]Terjadi kesalahan: {e}[/red]")
