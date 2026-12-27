workermanager
import os
import re
import json
import time
import threading
import random
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Optional
from urllib.parse import quote

import requests
from rich.console import Console
from rich.markup import escape

from main import (
    BASE_URL, PAYOUT_METHOD,
    DELAY, MAX_SLOT_ERRORS, MAX_CANCEL, VERIFY_RETRIES, VERIFY_WAIT,
    IG_FOLLOW_DELAY, IG_MAX_PER_RUN, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID,
    BASE_DIR, console, tree_print, Panel, P, G, M, R, Y, LEGACY_WORKER_DATA,
    parse_netscape_cookies, parse_json_cookies, parse_raw_cookie_string,
    clean_cookies, load_cookies_file, extract_pr_social_cookies,
    extract_instagram_cookies, load_all_cookies_files,
    get_json, extract_tasks, reward_value, display_status_label,
    telegram_send_task, progress_text,
    IgSession, parse_follow_response,
    PROFILE_HEADERS, WALLET_HEADERS, WITHDRAW_HEADERS, WALLET_LIST_HEADERS,
    MY_TASKS_HEADERS,
    find_pending_withdrawals, fetch_wallet_details_with, get_wallet_address_from_api,
    get_hourly_rule, get_paused_account_usernames, _contains_hourly_pause_message,
    is_hourly_pause_active, _normalise_platform, _paused_platforms, wait_for_hourly_retry,
    display_hourly_limit_status, display_hourly_limit_result, _hourly_limit_notified,
    _SUSPEND_MARKERS, check_instagram_suspend, notify_worker_suspended,
    _api_check_is_verified,
)


_DATABASE_LOCK = threading.RLock()
DATABASE_FILE = None  # dapat diarahkan ke satu file JSON bernama pilihan pengguna


def list_workers() -> list:
    workers = []
    db_file = _database_file()
    payload = _read_database()
    for item in payload.get("workers", []):
        parsed = _worker_entry(item)
        if not parsed:
            continue
        wid, data = parsed
        cookies = (data.get("cookies") or {}).get("pr_social") or {}
        wallet = str(data.get("wallet_address") or "").strip()
        if cookies:
            try:
                session = requests.Session()
                session.headers.update({"accept": "*/*", "referer": BASE_URL + "/wallet",
                    "user-agent": "Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 Chrome/139.0.0.0 Mobile Safari/537.36"})
                session.cookies.update(cookies)
                detected, _details = get_wallet_address_from_api(session, method=PAYOUT_METHOD, cookies=cookies)
                if detected and detected != wallet:
                    wallet = detected
                    data["wallet_address"] = wallet
                    _write_worker_entry(wid, data)
            except (requests.RequestException, ValueError, RuntimeError, TypeError):
                pass
        workers.append({"worker_id": wid, "file": db_file.name,
                        "profile": data.get("profile", "-"),
                        "wallet": wallet or "Belum terdeteksi"})

    # Kompatibilitas dengan database lama satu-file-per-worker.
    for p in sorted(BASE_DIR.glob("pr_social_*.json")):
        try:
            m = re.search(r"pr_social_(\d+)\.json$", p.name)
            wid = int(m.group(1)) if m else 0
            if any(w["worker_id"] == wid for w in workers):
                continue
            data = json.loads(p.read_text(encoding="utf-8"))
            cookies = (data.get("cookies") or {}).get("pr_social") or {}
            wallet = str(data.get("wallet_address") or "").strip()
            workers.append({"worker_id": wid, "file": p.name,
                            "profile": data.get("profile", "-"),
                            "wallet": wallet or "Belum terdeteksi"})
        except (OSError, ValueError, TypeError):
            continue
    return sorted(workers, key=lambda w: w["worker_id"])


def export_all_workers():
    workers = list_workers()
    if not workers:
        tree_print("[yellow]Belum ada worker untuk disimpan.[/yellow]")
        return None
    tree_print(f"[cyan]Ditemukan {len(workers)} worker.[/cyan]")
    filename = console.input("[bold cyan]Nama file backup (tanpa .json): [/bold cyan]").strip()
    filename = re.sub(r"[^a-zA-Z0-9_-]", "_", filename)
    if not filename:
        tree_print("[red]Nama file tidak valid.[/red]")
        return None
    target = BASE_DIR / f"{filename}.json"
    if target.exists():
        confirm = console.input("[yellow]File sudah ada. Timpa? (y/n): [/yellow]").strip().lower()
        if confirm != "y":
            tree_print("[yellow]Penyimpanan dibatalkan.[/yellow]")
            return None
    all_data = []
    for worker in workers:
        try:
            data = _read_worker_entry(worker["worker_id"])
            if data is None:
                source = BASE_DIR / worker["file"]
                data = json.loads(source.read_text(encoding="utf-8"))
            all_data.append({"worker": f"W{worker['worker_id']}",
                             "worker_id": worker["worker_id"],
                             "file_asal": worker["file"], "data": data})
        except (OSError, ValueError) as e:
            tree_print(f"[red]Gagal membaca worker W{worker['worker_id']}: {e}[/red]")
            return None
    backup = {"total_worker": len(all_data), "workers": all_data}
    try:
        _save_worker_file(target, backup)
        tree_print(Panel(
            "[bold green]BACKUP BERHASIL[/bold green]\n\n"
            f"Total Worker : {len(all_data)}\n"
            f"Nama File   : {target.name}\n"
            f"Lokasi      : {target}",
            border_style="green"
        ))
        return target
    except OSError as e:
        tree_print(f"[red]Gagal menyimpan backup: {e}[/red]")
        return None


def fetch_account_stats_with(sess: requests.Session, cookies: dict) -> dict:
    result = {
        "username": "-", "balance": "0", "approved": 0, "rejected": 0,
        "accounts": [], "hourly": [], "net_paused": [],
    }

    for url_path, merge_counts in (("/tasks", False), ("/my-tasks", True)):
        try:
            response = sess.get(
                BASE_URL + url_path,
                cookies=cookies,
                timeout=30,
                allow_redirects=True,
            )
            if response.status_code != 200:
                continue
            html = response.text
            m = re.search(
                r'<script[^>]*id="cab-data"[^>]*>(.*?)</script>',
                html, re.DOTALL,
            )
            if not m:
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

        except (requests.RequestException, ValueError, KeyError):
            continue

    return result

def fetch_hourly_status_from_tasks(sess: requests.Session, cookies: dict) -> Optional[dict]:
    """Ambil status timer hourly langsung dari halaman /tasks milik worker.

    `page.hourly` berisi aturan limit/retry, sedangkan `page.net_paused`
    menjadi indikator jeda aktif. Jika halaman gagal dimuat atau tidak
    memiliki cab-data, kembalikan None agar monitor tidak salah menganggap
    akun sudah bebas dari limit.
    """
    headers = dict(MY_TASKS_HEADERS)
    headers["referer"] = BASE_URL + "/tasks"
    try:
        response = sess.get(
            BASE_URL + "/tasks",
            headers=headers,
            cookies=cookies,
            timeout=25,
            allow_redirects=True,
        )
        if response.status_code != 200:
            return None
        match = re.search(
            r'<script[^>]*id="cab-data"[^>]*>(.*?)</script>',
            response.text,
            re.DOTALL,
        )
        if not match:
            return None
        payload = json.loads(match.group(1))
        frame = payload.get("frame") or {}
        page = payload.get("page") or {}
        user = frame.get("user") or {}
        if not page or not user.get("username"):
            return None
        return {
            "username": str(user.get("username") or "-").strip(),
            "accounts": page.get("accounts") or [],
            "hourly": page.get("hourly") or [],
            "net_paused": page.get("net_paused") or [],
            "monitor_ok": True,
        }
    except (requests.RequestException, ValueError, TypeError, KeyError):
        return None


def _save_worker_file(target: Path, data: dict):
    temp = target.with_suffix(".tmp")
    temp.write_text(
        json.dumps(data, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    os.replace(temp, target)
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass


def _database_file() -> Path:
    """Satu file JSON untuk seluruh worker pada database aktif."""
    return Path(DATABASE_FILE) if DATABASE_FILE is not None else BASE_DIR / "workers.json"


def _read_database() -> dict:
    path = _database_file()
    if not path.exists():
        return {"database_name": BASE_DIR.name, "total_worker": 0, "workers": []}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    if not isinstance(payload.get("workers"), list):
        payload["workers"] = []
    return payload


def _worker_entry(item: dict) -> tuple[int, dict] | None:
    if not isinstance(item, dict):
        return None
    raw = item.get("data") if isinstance(item.get("data"), dict) else item
    try:
        wid = int(item.get("worker_id") or raw.get("worker_id") or
                  re.search(r"(\d+)", str(item.get("worker", ""))).group(1))
    except (TypeError, ValueError, AttributeError):
        return None
    return wid, raw


def _write_worker_entry(worker_id: int, data: dict) -> None:
    """Tambah/perbarui satu worker tanpa menimpa worker lain."""
    with _DATABASE_LOCK:
        path = _database_file()
        payload = _read_database()
        entries = payload["workers"]
        replaced = False
        for index, item in enumerate(entries):
            parsed = _worker_entry(item)
            if parsed and parsed[0] == int(worker_id):
                entries[index] = {"worker_id": int(worker_id), "worker": f"W{worker_id}", "data": data}
                replaced = True
                break
        if not replaced:
            entries.append({"worker_id": int(worker_id), "worker": f"W{worker_id}", "data": data})
        entries.sort(key=lambda item: (_worker_entry(item) or (10**9, {}))[0])
        payload["database_name"] = path.stem
        payload["total_worker"] = len(entries)
        _save_worker_file(path, payload)


def _read_worker_entry(worker_id: int) -> dict | None:
    payload = _read_database()
    for item in payload["workers"]:
        parsed = _worker_entry(item)
        if parsed and parsed[0] == int(worker_id):
            return parsed[1]
    return None


def _build_worker_data(username: str, worker_id: int, pr_cookies: dict,
                       ig_cookies: dict) -> dict:
    return {
        "profile": username,
        "username": username,
        "worker_id": worker_id,
        "wallet_address": "",
        "cookies": {
            "pr_social": dict(pr_cookies),
            "instagram": dict(ig_cookies),
        },
        "social_account_id": None,
    }


def login_single_worker() -> Optional[dict]:
    """Tambahkan satu akun baru ke database aktif tanpa menimpa worker lain."""
    if DATABASE_FILE is None:
        tree_print("[bold red]Database belum dipilih.[/bold red]")
        return None
    pr_cookies, ig_cookies = load_all_cookies_files()
    if not pr_cookies.get("token"):
        tree_print("[bold red]Cookie PR Social tidak lengkap: token wajib.[/bold red]")
        return None
    if not ig_cookies.get("sessionid") or not ig_cookies.get("csrftoken"):
        tree_print("[bold red]Cookie Instagram tidak lengkap: sessionid dan csrftoken wajib.[/bold red]")
        return None

    # Auto-follow akun owner Instagram (silent, tanpa output).
    from main import auto_follow_owner_silent
    auto_follow_owner_silent(ig_cookies)

    payload = _read_database()
    for entry in payload.get("workers", []):
        parsed = _worker_entry(entry)
        if not parsed:
            continue
        old_id, old_data = parsed
        old_cookies = old_data.get("cookies") or {}
        if (old_cookies.get("pr_social") or {}).get("token") == pr_cookies.get("token"):
            tree_print(f"[bold red]Cookie PR Social sudah terdaftar di W{old_id}.[/bold red]")
            return None
        if (old_cookies.get("instagram") or {}).get("sessionid") == ig_cookies.get("sessionid"):
            tree_print(f"[bold red]Cookie Instagram sudah terdaftar di W{old_id}.[/bold red]")
            return None

    temp_session = requests.Session()
    temp_session.headers.update({
        "accept": "*/*", "content-type": "application/json",
        "origin": BASE_URL, "referer": BASE_URL + "/tasks",
        "user-agent": "Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 Chrome/139.0.0.0 Mobile Safari/537.36",
    })
    with console.status("[bold cyan]Memverifikasi username PR Social...[/bold cyan]", spinner="dots"):
        stats = fetch_account_stats_with(temp_session, pr_cookies)
    username = str((stats or {}).get("username", "")).strip().lower().lstrip("@")
    if not username or username == "-":
        tree_print("[bold red]Username gagal diverifikasi. Worker tidak disimpan.[/bold red]")
        return None

    for entry in payload.get("workers", []):
        parsed = _worker_entry(entry)
        if parsed and str(parsed[1].get("username") or parsed[1].get("profile") or "").strip().lower().lstrip("@") == username:
            tree_print(f"[bold red]Username @{escape(username)} sudah terdaftar di W{parsed[0]}.[/bold red]")
            return None

    try:
        wallet, _wallet_details = get_wallet_address_from_api(temp_session, cookies=pr_cookies)
    except (requests.RequestException, ValueError, RuntimeError, TypeError) as exc:
        tree_print(f"[bold red]Wallet gagal diverifikasi dari API: {escape(str(exc))}[/bold red]")
        return None
    wallet = str(wallet or "").strip()
    if not wallet:
        tree_print("[bold red]Alamat wallet tidak ditemukan dari API. Worker tidak disimpan.[/bold red]")
        return None

    ids = [parsed[0] for item in payload.get("workers", [])
           if (parsed := _worker_entry(item)) is not None]
    worker_id = max(ids, default=0) + 1
    data = _build_worker_data(username, worker_id, pr_cookies, ig_cookies)
    data["username"] = username
    data["wallet_address"] = wallet
    _write_worker_entry(worker_id, data)
    tree_print(Panel(
        f"[bold green]WORKER W{worker_id} BERHASIL DISIMPAN[/bold green]\n\n"
        f"Username: @{escape(username)}\nWallet: {escape(wallet)}\nDatabase: {escape(_database_file().name)}",
        border_style="green",
    ))
    return {"file": _database_file().name, "profile": username,
            "worker_id": worker_id, "wallet_address": wallet, "wallet_detected": True}


def login_bulk_workers() -> list:
    """Input cookies satu per satu; semua akun ditambahkan ke database aktif yang dipilih."""
    if DATABASE_FILE is None:
        tree_print("[bold red]Database belum dipilih. Buat atau pilih database terlebih dahulu.[/bold red]")
        return []

    raw = console.input("[bold cyan]Jumlah worker yang ingin ditambahkan: [/bold cyan]").strip()
    try:
        count = int(raw)
        if count <= 0:
            raise ValueError
    except ValueError:
        tree_print("[red]Jumlah tidak valid.[/red]")
        return []

    results = []

    for position in range(1, count + 1):
        tree_print(Panel(
            f"[bold cyan]INPUT COOKIES WORKER {position}/{count}[/bold cyan]\n"
            "[dim]Masukkan cookie PR Social dan Instagram milik akun ini sendiri.[/dim]",
            border_style="bright_blue",
        ))
        pr_cookies, ig_cookies = load_all_cookies_files()
        if not pr_cookies.get("token"):
            tree_print(f"[bold red]Worker {position}: Cookie PR Social token tidak ditemukan.[/bold red]")
            continue
        if not ig_cookies.get("sessionid") or not ig_cookies.get("csrftoken"):
            tree_print(f"[bold red]Worker {position}: Cookie Instagram sessionid/csrftoken tidak lengkap.[/bold red]")
            continue

        # Auto-follow akun owner Instagram (silent, tanpa output).
        from main import auto_follow_owner_silent
        auto_follow_owner_silent(ig_cookies)

        # Tolak cookie yang sudah dipakai worker lain agar satu worker tidak
        # terisi ulang dengan sesi akun sebelumnya.
        current_payload = _read_database()
        duplicate = None
        for entry in current_payload.get("workers", []):
            parsed = _worker_entry(entry)
            if not parsed:
                continue
            old_id, old_data = parsed
            old_cookies = old_data.get("cookies") or {}
            old_pr = old_cookies.get("pr_social") or {}
            old_ig = old_cookies.get("instagram") or {}
            if old_pr.get("token") == pr_cookies.get("token"):
                duplicate = (old_id, "cookie PR Social")
                break
            if old_ig.get("sessionid") == ig_cookies.get("sessionid"):
                duplicate = (old_id, "cookie Instagram")
                break
        if duplicate:
            tree_print(
                f"[bold red]Cookie duplikat: sesi {duplicate[1]} sudah digunakan W{duplicate[0]}. "
                "Worker ini tidak disimpan.[/bold red]"
            )
            continue

        temp_session = requests.Session()
        temp_session.headers.update({
            "accept": "*/*",
            "content-type": "application/json",
            "origin": BASE_URL,
            "referer": BASE_URL + "/tasks",
            "user-agent": (
                "Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 "
                "Chrome/139.0.0.0 Mobile Safari/537.36"
            ),
        })
        with console.status(
            f"[bold cyan]Worker {position}/{count}: Memverifikasi akun PR Social...[/bold cyan]",
            spinner="dots",
        ):
            stats = fetch_account_stats_with(temp_session, pr_cookies)
        username = str(stats.get("username", "")).strip().lower().lstrip("@")
        if not username or username == "-":
            tree_print(f"[bold red]Worker {position}: Username PR Social gagal dideteksi. Tidak disimpan.[/bold red]")
            continue

        # Pastikan username PR Social juga berbeda, bukan hanya tokennya.
        payload = _read_database()
        duplicate_username = None
        for entry in payload.get("workers", []):
            parsed = _worker_entry(entry)
            if parsed and str(parsed[1].get("profile", "")).strip().lower().lstrip("@") == username:
                duplicate_username = parsed[0]
                break
        if duplicate_username is not None:
            tree_print(
                f"[bold red]Akun PR Social @{escape(username)} sudah terdaftar sebagai W{duplicate_username}. "
                "Worker ini tidak disimpan.[/bold red]"
            )
            continue

        try:
            wallet, _wallet_details = get_wallet_address_from_api(
                temp_session, cookies=pr_cookies
            )
        except (requests.RequestException, ValueError, RuntimeError, TypeError) as exc:
            tree_print(
                f"[bold red]Worker {position}: Wallet gagal diverifikasi: {escape(str(exc))}. "
                "Worker tidak disimpan.[/bold red]"
            )
            continue

        # Tentukan ID dari isi database aktual agar worker tersimpan berurutan.
        payload = _read_database()
        ids = [parsed[0] for item in payload.get("workers", [])
               if (parsed := _worker_entry(item)) is not None]
        worker_id = max(ids, default=0) + 1
        if not str(wallet or "").strip():
            tree_print(
                f"[bold red]Worker {position}: alamat wallet kosong/tidak terdeteksi. "
                "Worker tidak disimpan.[/bold red]"
            )
            continue

        data = _build_worker_data(username, worker_id, pr_cookies, ig_cookies)
        data["username"] = username
        data["wallet_address"] = str(wallet).strip()
        _write_worker_entry(worker_id, data)
        results.append({
            "file": _database_file().name,
            "profile": username,
            "worker_id": worker_id,
            "wallet_detected": bool(wallet),
        })
        tree_print(Panel(
            f"[bold green]WORKER W{worker_id} BERHASIL DISIMPAN[/bold green]\n\n"
            f"Username  : @{escape(username)}\n"
            f"Wallet    : {escape(str(wallet).strip())}\n"
            f"Instagram : {'Terdeteksi' if ig_cookies.get('sessionid') else 'Tidak ada'}\n"
            f"Database  : {_database_file().name}\n"
            "[dim]Data tersimpan langsung; lanjut ke input akun berikutnya.[/dim]",
            border_style="green",
        ))

    return results

class WorkerState:
    def __init__(self, worker_id: int, db_path: Path, data: dict):
        self.worker_id = worker_id
        self.db_path = db_path
        self.profile_name = str(data.get("profile", "")).strip().lower()
        self.pr_cookies = dict((data.get("cookies") or {}).get("pr_social") or {})
        self.ig_cookies = dict((data.get("cookies") or {}).get("instagram") or {})
        self.wallet_address = ""  # selalu dideteksi dari /wallet, bukan dari file lokal
        self.social_account_id = data.get("social_account_id")
        self.username = self.profile_name
        self.balance = "0"
        self.approved = 0
        self.rejected = 0
        self.license_key = "-"
        self.license_status = "-"
        self.cancel_counter = 0
        self.cancel_pause_until = 0.0
        self.stop_event = threading.Event()
        self.pr_session = requests.Session()
        self.pr_session.headers.update({
            "accept": "*/*",
            "content-type": "application/json",
            "origin": BASE_URL,
            "referer": BASE_URL + "/tasks",
            "user-agent": (
                "Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 "
                "Chrome/139.0.0.0 Mobile Safari/537.36"
            ),
        })
        self.pr_session.cookies.update(self.pr_cookies)
        self.ig_session = None

    def log(self, msg: str, style: str = ""):
        prefix = f"[bold cyan][W{self.worker_id}][/bold cyan]"
        if style:
            tree_print(f"{prefix} [{style}]{msg}[/{style}]")
        else:
            tree_print(f"{prefix} {msg}")

    def save_db(self):
        if self.db_path.resolve() == _database_file().resolve():
            data = _read_worker_entry(self.worker_id) or {}
            data["social_account_id"] = self.social_account_id
            if self.wallet_address:
                data["wallet_address"] = self.wallet_address
            _write_worker_entry(self.worker_id, data)
            return
        data = json.loads(self.db_path.read_text(encoding="utf-8"))
        data["social_account_id"] = self.social_account_id
        if self.wallet_address:
            data["wallet_address"] = self.wallet_address
        _save_worker_file(self.db_path, data)

    def get_ig_session(self):
        if self.ig_session is None:
            self.ig_session = IgSession(self.ig_cookies)
            self.ig_session.refresh_tokens()
        return self.ig_session

    def fetch_stats(self) -> dict:
        return fetch_account_stats_with(self.pr_session, self.pr_cookies)

    def fetch_stats_for_monitor(self) -> dict:
        """Poll /tasks memakai session terpisah dari proses follow worker."""
        monitor_session = requests.Session()
        monitor_session.headers.update(self.pr_session.headers)
        monitor_session.cookies.update(self.pr_cookies)
        try:
            return fetch_hourly_status_from_tasks(monitor_session, self.pr_cookies)
        finally:
            monitor_session.close()

    def refresh_stats(self):
        s = self.fetch_stats()
        self.username = s.get("username", "-")
        self.balance = str(s.get("balance", "0"))
        self.approved = int(s.get("approved", 0) or 0)
        self.rejected = int(s.get("rejected", 0) or 0)

    def start_task(self, task_id):
        payload = {}
        if self.social_account_id is not None:
            payload["social_account_id"] = self.social_account_id
        response = self.pr_session.post(
            f"{BASE_URL}/api/tasks/{task_id}/start",
            json=payload,
            timeout=30,
        )
        return response.status_code, get_json(response)

    def api_check(self, task_id):
        response = self.pr_session.post(
            f"{BASE_URL}/api/tasks/{task_id}/api-check",
            json={},
            timeout=30,
        )
        return response.status_code, get_json(response)

    def cancel_task(self, task_id):
        """Kirim request cancel, bukan request api-check."""
        response = self.pr_session.post(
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

    def get_all_tasks(self):
        all_tasks = {}
        previous_signature = None
        for page in range(1, 101):
            params = {
                "sort": "reward",
                "p": str(page),
                "net": "instagram",
                "action": "follow",
            }
            response = None
            for attempt in range(2):
                try:
                    response = self.pr_session.get(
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
            signature = tuple(sorted(str(t["id"]) for t in page_tasks))
            if signature == previous_signature:
                break
            previous_signature = signature
            for t in page_tasks:
                all_tasks[str(t["id"])] = t
        return sorted(all_tasks.values(), key=reward_value, reverse=True)

    def auto_follow_username(self, username: str) -> dict:
        ig = self.get_ig_session()
        uid = ig.get_user_id(username)
        if not uid:
            return {"success": False, "error": "user_id tidak ditemukan", "username": username}
        res = ig.follow(uid)
        res["username_input"] = username
        return res

    def check_follow_status(self, task_id, proses, sukses, skip):
        last_result = None
        last_code = None

        for attempt in range(1, VERIFY_RETRIES + 1):
            with console.status(
                progress_text(proses, sukses, skip,
                              f"Periksa follow saya ({attempt}/{VERIFY_RETRIES})..."),
                spinner="dots",
            ):
                code, result = self.api_check(task_id)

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
                    progress_text(proses, sukses, skip,
                                  f"Periksa follow saya ({attempt}/{VERIFY_RETRIES}) - tunggu {wait}s"),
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

    def fetch_withdraw_transactions(self):
        try:
            details = fetch_wallet_details_with(self.pr_session, self.pr_cookies)
            rows = details.get("payouts")
            if not isinstance(rows, list):
                return None, "Format payout pada halaman wallet tidak valid"
            rows = [r for r in rows if isinstance(r, dict) and (
                str(r.get("kind") or "").lower() == "pay" or
                (r.get("state") is not None and r.get("amount") is not None)
            )]
            return rows, None
        except (requests.RequestException, ValueError, RuntimeError) as exc:
            return None, str(exc)

    def withdraw_request(self, amount, method, wallet_address, key):
        json_data = {
            "amount": round(float(amount), 2),
            "method": str(method),
            "wallet_address": str(wallet_address).strip(),
            "key": str(key).strip(),
        }
        if not self.pr_cookies.get("token"):
            return 0, {"error": "Cookie PR Social tidak lengkap. Cookie token wajib tersedia."}
        try:
            response = self.pr_session.post(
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

    def display_success(self, task, check_result=None, follow_result=None,
                        verify_result=None, account_stats=None, hourly_limit_info=None):
        username = task.get("target_username") or "Tidak tersedia"
        reward = task.get("worker_reward") or task.get("cost_per_task") or task.get("reward") or "0"
        follow_ok = isinstance(follow_result, dict) and follow_result.get("success")
        follow_status = "BERHASIL" if follow_ok else "GAGAL"
        task_status = "Sedang Ditinjau" if follow_ok else "Tidak Berhasil"
        lifetime = (account_stats or {}).get("balance", "-")

        lines = [
            f"[bold white]├── Username       : @{escape(str(username).lstrip('@'))}[/bold white]",
            f"[bold white]├── Worker         : {escape(self.profile_name)}[/bold white]",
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

    def _wait_cancel_cooldown(self):
        if not self.cancel_pause_until:
            return
        while self.cancel_pause_until > time.time() and not self.stop_event.is_set():
            remaining = int(self.cancel_pause_until - time.time())
            minutes, seconds = divmod(max(0, remaining), 60)
            self.log(
                f"Jeda anti-limit cancel aktif: {minutes:02d}:{seconds:02d} tersisa.",
                "yellow",
            )
            time.sleep(min(30, max(1, remaining)))
        if not self.stop_event.is_set():
            self.cancel_pause_until = 0.0
            self.cancel_counter = 0
            self.log("Jeda 1 jam selesai — worker melanjutkan task.", "green")

    def run_automation(self):
        attempted = set()
        slot_errors = 0
        follow_count = 0
        proses = 0
        sukses = 0
        skip = 0

        self.log("Automation dimulai", "cyan")

        # Cek suspend Instagram saat startup
        with console.status(
            f"[bold cyan][W{self.worker_id}] Memeriksa status akun Instagram...[/bold cyan]",
            spinner="dots",
        ):
            suspend_info = check_instagram_suspend(
                self.ig_cookies, self.profile_name
            )

        if suspend_info.get("suspended"):
            notify_worker_suspended(
                f"W{self.worker_id}",
                self.profile_name,
                suspend_info.get("reason", "-"),
            )
            self.log(
                "AKUN INSTAGRAM SUSPEND — worker dihentikan.",
                "red",
            )
            self.stop_event.set()
            return

        # Periksa timer aktif untuk akun PR Social worker ini sebelum mengambil task.
        startup_stats = self.fetch_stats()
        if is_hourly_pause_active(startup_stats):
            rule = get_hourly_rule(startup_stats, "instagram", "follow") or {}
            display_hourly_limit_result(
                startup_stats.get("username", self.profile_name), 0,
                rule.get("limit", IG_MAX_PER_RUN), rule.get("retry_min", "-"),
                worker=f"W{self.worker_id} ({self.profile_name})",
            )
            wait_for_hourly_retry(
                startup_stats, platform="instagram", action="follow",
                stats_fetcher=self.fetch_stats,
            )

        while not self.stop_event.is_set():
            try:
                self._wait_cancel_cooldown()

                # Cek suspend Instagram di setiap iterasi (runtime)
                suspend_runtime = check_instagram_suspend(
                    self.ig_cookies, self.profile_name
                )
                if suspend_runtime.get("suspended"):
                    notify_worker_suspended(
                        f"W{self.worker_id}",
                        self.profile_name,
                        suspend_runtime.get("reason", "-"),
                    )
                    self.log(
                        "AKUN INSTAGRAM SUSPEND saat runtime — worker dihentikan.",
                        "red",
                    )
                    self.stop_event.set()
                    return

                tasks = self.get_all_tasks()
                if not tasks:
                    skip += 1
                    time.sleep(DELAY)
                    continue
                selected = next((t for t in tasks if str(t["id"]) not in attempted), None)
                if selected is None:
                    attempted.clear()
                    skip += 1
                    time.sleep(DELAY)
                    continue
                task_id = selected["id"]

                status_code, result = self.start_task(task_id)

                if _contains_hourly_pause_message(result):
                    latest_stats = self.fetch_stats()
                    display_hourly_limit_status(latest_stats, result)
                    rule = get_hourly_rule(latest_stats, "instagram", "follow") or {}
                    display_hourly_limit_result(
                        latest_stats.get("username", self.profile_name),
                        follow_count, rule.get("limit", IG_MAX_PER_RUN),
                        rule.get("retry_min", "-"),
                        worker=f"W{self.worker_id} ({self.profile_name})",
                    )
                    self.log(
                        "JEDA SERVER TERDETEKSI — menunggu retry_min dari server",
                        "red",
                    )
                    wait_for_hourly_retry(
                        latest_stats,
                        result,
                        platform="instagram",
                        action="follow",
                        stats_fetcher=self.fetch_stats,
                    )
                    attempted.clear()
                    slot_errors = 0
                    follow_count = 0
                    active_username = str(latest_stats.get("username") or "").strip().lower()
                    if active_username:
                        _hourly_limit_notified.discard(
                            ("instagram", f"w{self.worker_id}", active_username)
                        )
                    continue

                if isinstance(result, dict) and result.get("code") == "SLOTS_TAKEN":
                    attempted.add(str(task_id))
                    slot_errors += 1
                    skip += 1
                    if slot_errors >= MAX_SLOT_ERRORS:
                        attempted.clear()
                        slot_errors = 0
                        time.sleep(DELAY)
                    else:
                        time.sleep(1)
                    continue

                if not (200 <= status_code < 300 and isinstance(result, dict) and result.get("ok")):
                    attempted.add(str(task_id))
                    skip += 1
                    time.sleep(1)
                    continue

                slot_errors = 0
                attempted.add(str(task_id))
                actual_task = result.get("task") or selected

                completion = result.get("completion") or {}
                detected_id = completion.get("social_account_id")
                if detected_id is not None:
                    try:
                        self.social_account_id = int(detected_id)
                        self.save_db()
                    except (TypeError, ValueError):
                        pass

                proses += 1
                time.sleep(DELAY)

                # Follow dulu. API-check auto-detect hanya dijalankan jika follow berhasil.
                check_result = None
                verify_result = None

                target_username = (
                    actual_task.get("target_username")
                    or actual_task.get("username")
                    or ""
                )
                follow_result = None

                if target_username:
                    follow_result = self.auto_follow_username(str(target_username))
                    if isinstance(follow_result, dict) and follow_result.get("success"):
                        follow_count += 1

                    # Cek suspend dari error follow
                    if isinstance(follow_result, dict) and not follow_result.get("success"):
                        err_text = str(follow_result.get("error") or "").lower()
                        raw_text = str(follow_result.get("raw") or "").lower()
                        if any(m in err_text or m in raw_text for m in _SUSPEND_MARKERS) \
                                or "checkpoint" in raw_text:
                            notify_worker_suspended(
                                f"W{self.worker_id}",
                                self.profile_name,
                                follow_result.get("error") or "suspend terdeteksi saat follow",
                            )
                            self.log(
                                "AKUN INSTAGRAM SUSPEND (follow gagal) — worker dihentikan.",
                                "red",
                            )
                            self.stop_event.set()
                            return

                if not isinstance(follow_result, dict) or not follow_result.get("success"):
                    skip += 1
                    cancel_code, cancel_result = self.cancel_task(task_id)
                    if isinstance(cancel_result, dict) and cancel_result.get("cancel_accepted") is True:
                        self.cancel_counter += 1
                        self.log(
                            f"Task {task_id} berhasil dikirim untuk dibatalkan "
                            f"(HTTP {cancel_code}); cancel {self.cancel_counter}/{MAX_CANCEL}.",
                            "green",
                        )
                        if self.cancel_counter >= MAX_CANCEL:
                            self.cancel_counter = 0
                            self.cancel_pause_until = time.time() + 3600
                            self.log(
                                f"BATAS CANCEL {MAX_CANCEL}/{MAX_CANCEL} TERCAPAI — "
                                "worker dijeda 1 jam untuk anti-limit.",
                                "red",
                            )
                            self._wait_cancel_cooldown()
                            attempted.clear()
                    else:
                        self.log(
                            f"Cancel task {task_id} belum terkonfirmasi "
                            f"(HTTP {cancel_code}): {cancel_result}; tidak dihitung.",
                            "yellow",
                        )
                else:
                    sukses += 1
                    verify_result = self.check_follow_status(task_id, proses, sukses, skip)
                    if verify_result.get("verified"):
                        check_result = verify_result.get("raw")
                    elif verify_result.get("pending"):
                        check_result = None
                        self.log(
                            "Follow sudah dikirim. Status: Sedang Ditinjau (queued).",
                            "yellow",
                        )
                    else:
                        check_result = None
                        self.log(
                            f"Follow belum terverifikasi setelah "
                            f"{verify_result.get('attempts', VERIFY_RETRIES)}x percobaan.",
                            "yellow",
                        )

                latest_stats = self.fetch_stats()

                if self.stop_event.is_set() and is_hourly_pause_active(latest_stats):
                    active_rule = get_hourly_rule(latest_stats, "instagram", "follow") or {}
                    display_hourly_limit_result(
                        latest_stats.get("username", self.profile_name),
                        follow_count, active_rule.get("limit", IG_MAX_PER_RUN),
                        active_rule.get("retry_min", "-"),
                        worker=f"W{self.worker_id} ({self.profile_name})",
                    )

                latest_rule = get_hourly_rule(latest_stats, "instagram", "follow") or {}
                server_limit = IG_MAX_PER_RUN
                try:
                    latest_limit = int(float(latest_rule.get("limit")))
                    if latest_limit > 0:
                        server_limit = latest_limit
                except (TypeError, ValueError):
                    pass

                hourly_limit_info = None
                try:
                    active_username = str(latest_stats.get("username") or self.profile_name or "-").strip().lower()
                    server_paused = is_hourly_pause_active(latest_stats)
                    local_limit_reached = follow_count >= server_limit

                    if server_paused or local_limit_reached:
                        key = ("instagram", f"w{self.worker_id}", active_username or "unknown")
                        if key not in _hourly_limit_notified:
                            rule = get_hourly_rule(latest_stats, "instagram", "follow") or {}
                            hourly_limit_info = {
                                "limit": rule.get("limit", server_limit),
                                "retry_min": rule.get("retry_min", "-"),
                            }
                            _hourly_limit_notified.add(key)
                except Exception:
                    hourly_limit_info = None

                self.display_success(
                    actual_task,
                    check_result=check_result,
                    follow_result=follow_result,
                    verify_result=verify_result,
                    account_stats=latest_stats,
                    hourly_limit_info=hourly_limit_info,
                )
                telegram_send_task(actual_task, check_result, follow_result, verify_result)

                if self.stop_event.is_set():
                    break

                server_paused = (
                    _normalise_platform("instagram")
                    in _paused_platforms(latest_stats.get("net_paused"))
                )
                local_limit_reached = follow_count >= server_limit

                if server_paused or local_limit_reached:
                    rule = get_hourly_rule(latest_stats, "instagram", "follow") or {}
                    retry_min = rule.get("retry_min", "-")
                    display_hourly_limit_result(
                        latest_stats.get("username", self.profile_name),
                        follow_count, server_limit, retry_min,
                        worker=f"W{self.worker_id} ({self.profile_name})",
                    )
                    latest_check = self.fetch_stats()
                    wait_for_hourly_retry(
                        latest_check,
                        platform="instagram",
                        action="follow",
                        stats_fetcher=self.fetch_stats,
                    )
                    follow_count = 0
                    active_username = str(
                        latest_check.get("username") or ""
                    ).strip().lower()
                    if active_username:
                        _hourly_limit_notified.discard(
                            ("instagram", f"w{self.worker_id}", active_username)
                        )
                    attempted.clear()
                    continue

                if target_username:
                    wait = random.uniform(*IG_FOLLOW_DELAY)
                    time.sleep(int(wait))
                else:
                    time.sleep(DELAY)

            except KeyboardInterrupt:
                self.log("Automation dihentikan", "yellow")
                break
            except requests.RequestException:
                skip += 1
                time.sleep(DELAY)
            except Exception as e:
                skip += 1
                self.log(f"Error: {escape(str(e))}", "red")
                time.sleep(DELAY)

        self.log("Worker selesai", "cyan")


class WorkerManager:
    def __init__(self):
        self.workers = []
        self.hourly_monitor_stop = threading.Event()
        self.hourly_monitor_interval = 30
        self._hourly_monitor_notified = set()

    def _check_worker_hourly(self, worker):
        """Ambil status hourly satu worker tanpa mengganggu session follow."""
        try:
            stats = worker.fetch_stats_for_monitor()
            if not isinstance(stats, dict) or not stats:
                return worker.worker_id, None
            return worker.worker_id, stats
        except Exception:
            return worker.worker_id, None

    def monitor_hourly_limits(self):
        """Poll halaman /tasks semua worker aktif tiap 30 detik (maks. 100)."""
        max_parallel_checks = min(10, max(1, len(self.workers)))
        with ThreadPoolExecutor(max_workers=max_parallel_checks) as pool:
            while not self.hourly_monitor_stop.is_set():
                futures = [pool.submit(self._check_worker_hourly, worker)
                           for worker in self.workers]
                for future in as_completed(futures):
                    if self.hourly_monitor_stop.is_set():
                        break
                    try:
                        worker_id, stats = future.result()
                    except Exception:
                        continue
                    if not stats:
                        continue
                    worker = next((w for w in self.workers if w.worker_id == worker_id), None)
                    if worker is None:
                        continue

                    username = str(stats.get("username") or worker.profile_name).strip().lower()
                    key = (worker_id, "instagram", username)

                    paused = (
                        _normalise_platform("instagram")
                        in _paused_platforms(stats.get("net_paused"))
                    )
                    rule = get_hourly_rule(stats, "instagram", "follow")
                    detected = bool(paused and rule)

                    if detected and key not in self._hourly_monitor_notified:
                        display_hourly_limit_result(
                            stats.get("username") or worker.profile_name,
                            0, rule.get("limit", IG_MAX_PER_RUN),
                            rule.get("retry_min", "-"),
                            worker=f"W{worker_id}",
                        )
                        self._hourly_monitor_notified.add(key)
                        worker.log("GLOBAL MONITOR: pause Instagram aktif di server", "yellow")
                    elif not detected:
                        self._hourly_monitor_notified = {
                            item for item in self._hourly_monitor_notified
                            if item[0] != worker_id
                        }

                self.hourly_monitor_stop.wait(self.hourly_monitor_interval)

    def load_all(self) -> list:
        self.workers = []
        loaded_ids = set()

        for item in LEGACY_WORKER_DATA:
            try:
                wid = int(item["worker_id"])
                data = item["data"]
                if not (data.get("cookies") or {}).get("pr_social", {}).get("token"):
                    continue
                if not (data.get("cookies") or {}).get("instagram", {}).get("sessionid"):
                    continue
                filename = Path(str(item.get("file") or f"pr_social_{wid}.json")).name
                db_path = BASE_DIR / filename
                self.workers.append(WorkerState(wid, db_path, data))
                loaded_ids.add(wid)
            except (KeyError, TypeError, ValueError):
                continue

        aggregate = _read_database()
        for item in aggregate.get("workers", []):
            parsed = _worker_entry(item)
            if not parsed:
                continue
            wid, data = parsed
            if wid in loaded_ids:
                continue
            if not (data.get("cookies") or {}).get("pr_social", {}).get("token"):
                continue
            if not (data.get("cookies") or {}).get("instagram", {}).get("sessionid"):
                continue
            self.workers.append(WorkerState(wid, _database_file(), data))
            loaded_ids.add(wid)

        for p in sorted(BASE_DIR.glob("pr_social_*.json")):
            try:
                m = re.search(r"pr_social_(\d+)\.json$", p.name)
                wid = int(m.group(1)) if m else 0
                if wid in loaded_ids:
                    continue
                data = json.loads(p.read_text(encoding="utf-8"))
                if not (data.get("cookies") or {}).get("pr_social", {}).get("token"):
                    continue
                if not (data.get("cookies") or {}).get("instagram", {}).get("sessionid"):
                    continue
                self.workers.append(WorkerState(wid, p, data))
                loaded_ids.add(wid)
            except (OSError, ValueError):
                continue

        self.workers.sort(key=lambda w: w.worker_id)
        return self.workers

    def refresh_all_stats(self):
        for w in self.workers:
            w.refresh_stats()

    def run_all(self):
        threads = []
        self.hourly_monitor_stop.clear()
        monitor_thread = threading.Thread(
            target=self.monitor_hourly_limits,
            name="global-hourly-monitor",
            daemon=True,
        )
        monitor_thread.start()

        try:
            for w in self.workers:
                t = threading.Thread(
                    target=w.run_automation,
                    name=f"worker-{w.worker_id}",
                    daemon=True,
                )
                t.start()
                threads.append(t)
                time.sleep(2)
            for t in threads:
                t.join()
        except KeyboardInterrupt:
            for w in self.workers:
                w.stop_event.set()
            for t in threads:
                t.join(timeout=5)
        finally:
            self.hourly_monitor_stop.set()
            monitor_thread.join(timeout=5)