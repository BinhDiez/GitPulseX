
#!/usr/bin/env python3
"""
GitPulseX – GitHub Multi-Repository Release & Stats Collector
(migriert auf PySide6)
"""

import requests
from datetime import datetime, timezone
from pathlib import Path
from platformdirs import user_data_path
import json
import argparse
import sys
import re
import os
import logging
from logging.handlers import RotatingFileHandler
from typing import Dict, List, Optional, Tuple

# ══════════════════════════════════════════════════════════════
# PySide6-Importe (ersetzt PyQt5)
# ══════════════════════════════════════════════════════════════
from PySide6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QSpinBox, QDateEdit, QComboBox, QTextEdit, QScrollArea,
    QWidget, QFrame, QMainWindow, QMessageBox, QProgressBar
)
from PySide6.QtCore import (
    Qt, QTimer, QDate, Signal, QUrl, QRect, QSize, QMetaObject,
    Q_ARG, QEvent, QThread
)
from PySide6.QtGui import (
    QPalette, QColor, QPixmap, QFontMetrics, QDesktopServices, QIcon, QFont
)

# ============================================================
# Konfiguration
# ============================================================

APP_NAME = "GitPulseX"
APP_AUTHOR = "BinhDiez"
APP_VERSION = "2.1.0"
APP_WINDOW_TITLE = f"{APP_NAME} v{APP_VERSION}"

APP_GITHUB_OWNER = "BinhDiez"
APP_GITHUB_REPO = "GitPulseX"
APP_GITHUB_URL = f"https://github.com/{APP_GITHUB_OWNER}/{APP_GITHUB_REPO}"
APP_LICENSE = "MIT"

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT_FILE = "GitHub_all_repos_stats.txt"
DEFAULT_CONFIG_FILE = "github_stats_config.json"
USERS_FILE = "github_users.json"
TOKENS_FILE = "github_tokens.json"
LOG_DIR_NAME = "logs"
LOG_FILE_NAME = "app.log"
STATISTICS_DIR_NAME = "statistics"
SETTINGS_DIR_NAME = "settings"
ASSETS_DIR_NAME = "assets"

LOG_LEVEL_DEFAULT = logging.INFO
LOG_MAX_BYTES = 1_000_000
LOG_BACKUP_COUNT = 5

logger = logging.getLogger(APP_NAME)


# ============================================================
# Konfigurationsklasse
# ============================================================

class Config:
    PERSISTED_KEYS = (
        "output_file", "save_location", "include_page_views",
        "include_traffic", "include_clones", "include_contributors",
        "include_forks", "include_stars", "include_watchers",
        "show_dialog", "skip_forks", "skip_archived", "skip_private",
        "only_with_releases", "repo_filter", "include_followers",
        "followers_detail", "log_level",
    )

    def __init__(self):
        self.owner = ""
        self.token = ""
        self.output_file = DEFAULT_OUTPUT_FILE
        self.include_page_views = True
        self.include_traffic = True
        self.include_clones = True
        self.include_contributors = True
        self.include_forks = True
        self.include_stars = True
        self.include_watchers = True
        self.verbose = False
        self.show_dialog = True
        self.skip_forks = True
        self.skip_archived = True
        self.skip_private = False
        self.only_with_releases = False
        self.repo_filter = ""
        self.include_followers = True
        self.followers_detail = False
        self.save_location = ""
        self.log_level = "INFO"

    def load_from_file(self, config_file: str = None):
        if config_file is None:
            config_path = APP_PATHS["settings"] / DEFAULT_CONFIG_FILE
        else:
            config_path = Path(config_file)
            if not config_path.is_absolute():
                config_path = APP_PATHS["settings"] / config_path
        if config_path.exists():
            try:
                with open(config_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)

                unknown = []
                for key, value in data.items():
                    if key == "owner":
                        continue
                    if key not in self.PERSISTED_KEYS:
                        unknown.append(key)
                        continue
                    if key == "output_file" and isinstance(value, str):
                        value = strip_dynamic_parts_from_filename(value)
                    if key == "save_location" and value == "script":
                        value = "statistics"
                    current = getattr(self, key)
                    if current is not None and not isinstance(value, type(current)):
                        if isinstance(current, bool) and not isinstance(value, bool):
                            value = bool(value)
                        elif isinstance(current, str) and isinstance(value, (int, float)):
                            value = str(value)
                    setattr(self, key, value)

                if self.verbose:
                    print(f"Konfiguration geladen von: {config_path}")
                    if unknown:
                        print(f"  ⚠️  Unbekannte Keys ignoriert: {', '.join(unknown)}")
            except Exception:
                print("Warnung: Konfigurationsdatei konnte nicht geladen werden")
                logger.exception("Warnung: Konfigurationsdatei konnte nicht geladen werden")

    def save_to_file(self, config_file: str = None):
        if config_file is None:
            config_path = APP_PATHS["settings"] / DEFAULT_CONFIG_FILE
        else:
            config_path = Path(config_file)
            if not config_path.is_absolute():
                config_path = APP_PATHS["settings"] / config_path

        data = {}
        for key in self.PERSISTED_KEYS:
            if key == "output_file":
                raw_name = Path(self.output_file).name
                base_name = strip_dynamic_parts_from_filename(raw_name)
                if not base_name.lower().endswith(".txt"):
                    base_name = "GitHub_all_repos_stats.txt"
                data[key] = base_name
                self.output_file = base_name
            else:
                data[key] = getattr(self, key, None)

        try:
            with open(config_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            if self.verbose:
                print(f"💾 Konfiguration gespeichert: {config_path}")
        except Exception:
            print("⚠️  Konfiguration konnte nicht gespeichert werden")
            logger.exception("⚠️  Konfiguration konnte nicht gespeichert werden")

    def parse_args(self):
        parser = argparse.ArgumentParser(
            description="Sammelt GitHub Statistiken für ALLE Repositories eines Benutzers"
        )
        parser.add_argument("-o", "--owner", default=self.owner)
        parser.add_argument("-t", "--token", default=self.token)
        parser.add_argument("-f", "--output", default=self.output_file)
        parser.add_argument("--log-level", default=None,
                            choices=["DEBUG", "INFO", "WARNING", "ERROR"])

        parser.add_argument("--no-page-views", action="store_false",
                            dest="include_page_views", default=None)
        parser.add_argument("--no-traffic", action="store_false",
                            dest="include_traffic", default=None)
        parser.add_argument("--no-clones", action="store_false",
                            dest="include_clones", default=None)
        parser.add_argument("--no-dialog", action="store_false",
                            dest="show_dialog", default=None)
        parser.add_argument("--include-forks", action="store_false",
                            dest="skip_forks", default=None)
        parser.add_argument("--include-archived", action="store_false",
                            dest="skip_archived", default=None)
        parser.add_argument("--include-private", action="store_true",
                            dest="skip_private", default=None)
        parser.add_argument("--only-with-releases", action="store_true",
                            dest="only_with_releases", default=None)
        parser.add_argument("--filter", default=None, dest="repo_filter")
        parser.add_argument("-v", "--verbose", action="store_true", default=None)
        parser.add_argument("--no-followers", action="store_false",
                            dest="include_followers", default=None)
        parser.add_argument("--followers-detail", action="store_true",
                            dest="followers_detail", default=None)
        parser.add_argument("--no-followers-detail", action="store_false",
                            dest="followers_detail", default=None)

        args = parser.parse_args()

        if args.owner:
            self.owner = args.owner
        if args.token:
            self.token = args.token
        if args.output:
            self.output_file = args.output
        if args.repo_filter is not None:
            self.repo_filter = args.repo_filter

        for attr in ("include_page_views", "include_traffic", "include_clones",
                     "show_dialog", "skip_forks", "skip_archived", "skip_private",
                     "only_with_releases", "include_followers", "followers_detail"):
            val = getattr(args, attr, None)
            if val is not None:
                setattr(self, attr, val)

        if args.verbose is not None:
            self.verbose = args.verbose
        if args.log_level:
            self.log_level = args.log_level


# ============================================================
# Versionsprüfung
# ============================================================

def check_latest_release(current_version: str = APP_VERSION, timeout: int = 5) -> Optional[dict]:
    url = f"https://api.github.com/repos/{APP_GITHUB_OWNER}/{APP_GITHUB_REPO}/releases/latest"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{APP_NAME}-release-check",
    }
    try:
        response = requests.get(url, headers=headers, timeout=timeout)
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            return None
        data = response.json()
        tag = data.get("tag_name", "").strip()
        if not tag:
            return None
        latest_clean = tag.lstrip("vV").strip()
        is_newer = _version_is_newer(latest_clean, current_version)
        return {
            "tag": tag, "name": data.get("name", tag),
            "url": data.get("html_url", APP_GITHUB_URL),
            "published_at": data.get("published_at", ""),
            "body": (data.get("body", "") or "").strip(),
            "is_newer": is_newer,
        }
    except Exception:
        return None


def _version_is_newer(latest: str, current: str) -> bool:
    def _parse(v):
        parts = []
        for p in v.split("."):
            try:
                parts.append(int(p))
            except ValueError:
                parts.append(0)
        while len(parts) < 3:
            parts.append(0)
        return tuple(parts[:3])
    try:
        return _parse(latest) > _parse(current)
    except Exception:
        return False


# ============================================================
# Pfad-Verwaltung
# ============================================================

def get_app_paths() -> dict:
    is_frozen = getattr(sys, "frozen", False)
    env_data_dir = os.environ.get("GITPULSEX_DATA_DIR", "").strip()

    # Bundle-Verzeichnis (für Assets + Lizenzen via datas)
    bundle_dir = Path(getattr(sys, "_MEIPASS", SCRIPT_DIR)) if is_frozen else SCRIPT_DIR

    if env_data_dir:
        base = Path(env_data_dir).expanduser().resolve()
    elif is_frozen:
        base = Path(user_data_path(APP_NAME, APP_AUTHOR))
    else:
        base = SCRIPT_DIR

    paths = {
        "base":       base,
        "logs":       base / LOG_DIR_NAME,
        "settings":   base / SETTINGS_DIR_NAME,
        "statistics": base / STATISTICS_DIR_NAME,
        "assets":     bundle_dir / ASSETS_DIR_NAME,
        "licenses":   bundle_dir / "licenses",   # ★ NEU
        "is_frozen":  is_frozen,
    }

    # Beschreibbare Ordner anlegen (assets/licenses sind im Bundle read-only)
    for key in ("logs", "settings", "statistics"):
        try:
            paths[key].mkdir(parents=True, exist_ok=True)
        except Exception as e:
            print(f"⚠️  Ordner '{paths[key]}' konnte nicht angelegt werden: {e}")

    return paths


APP_PATHS = get_app_paths()


def migrate_legacy_files():
    if APP_PATHS["is_frozen"]:
        return
    migrations = [
        (SCRIPT_DIR / DEFAULT_CONFIG_FILE, APP_PATHS["settings"] / DEFAULT_CONFIG_FILE),
        (SCRIPT_DIR / USERS_FILE, APP_PATHS["settings"] / USERS_FILE),
        (SCRIPT_DIR / TOKENS_FILE, APP_PATHS["settings"] / TOKENS_FILE),
    ]
    for old_path, new_path in migrations:
        if not old_path.exists():
            continue
        if new_path.exists():
            bak = old_path.with_suffix(old_path.suffix + ".bak")
            try:
                old_path.rename(bak)
            except Exception:
                pass
            continue
        try:
            old_path.rename(new_path)
        except Exception:
            pass

    old_log = SCRIPT_DIR / LOG_FILE_NAME
    new_log = APP_PATHS["logs"] / LOG_FILE_NAME
    if old_log.exists() and old_log != new_log:
        try:
            if new_log.exists():
                old_log.rename(old_log.with_suffix(".log.bak"))
            else:
                old_log.rename(new_log)
        except Exception:
            pass

    for asset_name in ("BinhDiez.png", "GitPulseX.png"):
        old_path = SCRIPT_DIR / asset_name
        new_path = APP_PATHS["assets"] / asset_name
        if not old_path.exists():
            continue
        if new_path.exists():
            try:
                old_path.unlink()
            except Exception:
                pass
            continue
        try:
            old_path.rename(new_path)
        except Exception:
            pass


def get_downloads_dir() -> Path:
    import platform
    system = platform.system()
    home = Path.home()
    if system == "Windows":
        try:
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders"
            )
            path, _ = winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")
            winreg.CloseKey(key)
            p = Path(path)
            if p.exists():
                return p
        except Exception:
            pass
        return home / "Downloads"
    elif system == "Darwin":
        return home / "Downloads"
    else:
        xdg = os.environ.get("XDG_DOWNLOAD_DIR", "")
        if xdg:
            p = Path(xdg)
            if p.exists():
                return p
        user_dirs = home / ".config" / "user-dirs.dirs"
        if user_dirs.exists():
            try:
                with open(user_dirs, "r", encoding="utf-8") as f:
                    for line in f:
                        if line.startswith("XDG_DOWNLOAD_DIR"):
                            val = line.split("=", 1)[1].strip().strip('"')
                            val = val.replace("$HOME", str(home))
                            p = Path(val)
                            if p.exists():
                                return p
            except Exception:
                pass
        p = home / "Downloads"
        return p if p.exists() else home


def build_output_filename(config_owner: str, base_output: str) -> str:
    base = Path(base_output)
    stem = base.stem or "GitHub_all_repos_stats"
    suffix = base.suffix if base.suffix else ".txt"
    stamp = datetime.now().strftime("%Y-%m-%d")
    safe_owner = re.sub(r"[^A-Za-z0-9_\-]", "_", config_owner or "user")
    return f"{stem}_{safe_owner}_{stamp}{suffix}"


def strip_dynamic_parts_from_filename(name: str) -> str:
    p = Path(name)
    stem = p.stem
    suffix = p.suffix or ".txt"
    prev = None
    while prev != stem:
        prev = stem
        stem = re.sub(r"_[A-Za-z0-9_.\-]+_\d{4}-\d{2}-\d{2}$", "", stem)
    if not stem or stem in ("_", "-"):
        stem = "GitHub_all_repos_stats"
    return f"{stem}{suffix}"


def parse_iso_safe(s: str) -> Optional[datetime]:
    if not s or not isinstance(s, str):
        return None
    s = s.strip()
    if not s:
        return None
    candidate = s.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(candidate)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S.%f%z",
                "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(s, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except Exception:
            continue
    return None


def open_directory(path: Path):
    import subprocess, platform
    try:
        if platform.system() == "Windows":
            os.startfile(str(path))
        elif platform.system() == "Darwin":
            subprocess.run(["open", str(path)])
        else:
            subprocess.run(["xdg-open", str(path)])
    except Exception as e:
        print(f"⚠️  Verzeichnis konnte nicht geöffnet werden: {e}")


def classify_platform(asset_name: str) -> str:
    name = asset_name.lower()
    if any(x in name for x in ["windows", "win32", "win64", "win-", "_win", "-win.", ".exe", ".msi"]):
        return "windows"
    is_macos = ("macos" in name or "mac os" in name or "darwin" in name
                or "osx" in name or "_mac." in name or "_mac_" in name)
    if is_macos:
        if any(x in name for x in [
            "darwin-arm", "darwin_arm", "macos-arm", "macos_arm",
            "apple-silicon", "apple_silicon", "aarch64", "arm64",
            "m1-", "_m1.", "_m1_", "-m1.", "m2-", "_m2.", "_m2_", "-m2.",
            "m3-", "_m3.", "_m3_", "-m3.", "_macos_as.", "_macos_as_",
            "_as.", "_as_", "macos_as", "macos-as", "apple_silicon",
            "apple-silicon", "_apple_silicon_", "-apple-silicon-",
            "_apple_silicon.", "-apple-silicon."
        ]):
            return "mac_arm"
        if any(x in name for x in [
            "darwin-x64", "darwin_amd64", "macos-x64", "macos_x64",
            "macos_intel", "macos-intel", "_macos_intel.", "_macos_intel_",
            "intel", "x86_64", "amd64", "x64"
        ]):
            return "mac_intel"
        return "mac_intel"
    if any(x in name for x in ["linux", "ubuntu", "debian", "fedora",
                                "rhel", "centos", "alpine", "appimage",
                                ".deb", ".rpm", ".snap", ".flatpak"]):
        return "linux"
    if any(x in name for x in ["android", ".apk", "aab"]):
        return "android"
    if any(x in name for x in ["freebsd", "openbsd", "netbsd"]):
        return "bsd"
    return "other"


def build_report_preview(full_text: str, max_lines: int = 80) -> str:
    lines = full_text.splitlines()
    if not lines:
        return full_text
    preview: List[str] = []
    for i, line in enumerate(lines[:15]):
        preview.append(line)
        if line.startswith("Repos:"):
            if i + 1 < len(lines) and not lines[i + 1].strip():
                preview.append("")
            break
    preview.append("")
    preview.append("")

    def extract_section(start_marker, end_markers, max_lines=40):
        result = []
        inside = False
        for line in lines:
            if not inside:
                if line.startswith(start_marker):
                    inside = True
                    result.append(line)
                continue
            if any(line.startswith(em) for em in end_markers):
                break
            result.append(line)
            if len(result) >= max_lines:
                result.append("    … (gekürzt)")
                break
        return result

    overview = extract_section("🌍 GESAMTÜBERSICHT",
                               ["🏆 REPOSITORY-RANKING", "📋 DETAILS", "📈 Ende"], 40)
    if overview:
        preview.extend(overview)
        preview.append("")
        preview.append("")

    ranking = extract_section("🏆 REPOSITORY-RANKING",
                              ["💻 SPRACH-VERTEILUNG", "📋 DETAILS", "📈 Ende"], 18)
    if ranking:
        preview.extend(ranking)
        preview.append("")
        preview.append("")

    if len(preview) > max_lines:
        preview = preview[:max_lines]
        preview.append("")

    preview.append("=" * 78)
    preview.append("  ℹ️  Dies ist eine VORSCHAU.")
    preview.append("      Der vollständige Bericht enthält:")
    preview.append("        • Alle Repositories im Detail")
    preview.append("        • Release-Listen mit Downloadzahlen")
    preview.append("        • Plattform-Verteilung")
    preview.append("        • Follower-Analyse (falls aktiviert)")
    preview.append("      → Button 'Bericht öffnen' zeigt den kompletten Inhalt.")
    preview.append("=" * 78)
    return "\n".join(preview)


# ============================================================
# Logging
# ============================================================

def setup_logging(log_dir: Optional[Path] = None, level: int = LOG_LEVEL_DEFAULT) -> Path:
    if log_dir is None:
        log_dir = APP_PATHS["logs"]
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / LOG_FILE_NAME

    logger.setLevel(level)
    if logger.handlers:
        logger.handlers.clear()

    fmt = "%(asctime)s [%(levelname)-8s] %(name)s: %(message)s"
    formatter = logging.Formatter(fmt, datefmt="%Y-%m-%d %H:%M:%S")

    try:
        file_handler = RotatingFileHandler(
            log_file, maxBytes=LOG_MAX_BYTES,
            backupCount=LOG_BACKUP_COUNT, encoding="utf-8"
        )
        file_handler.setLevel(level)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    except Exception as e:
        print(f"⚠️  Logdatei konnte nicht angelegt werden: {e}")

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setLevel(level)
    stream_handler.setFormatter(logging.Formatter("%(levelname)-7s: %(message)s"))
    logger.addHandler(stream_handler)
    logger.propagate = False

    logger.info("=" * 60)
    logger.info(f"{APP_NAME} v{APP_VERSION} gestartet")
    logger.info(f"Logdatei: {log_file}")
    logger.info("=" * 60)
    return log_file


def get_log_file_path(log_dir: Optional[Path] = None) -> Path:
    if log_dir is None:
        log_dir = APP_PATHS["logs"]
    return Path(log_dir) / LOG_FILE_NAME


def log_level_from_str(level_str: str) -> int:
    mapping = {
        "DEBUG": logging.DEBUG, "INFO": logging.INFO,
        "WARNING": logging.WARNING, "ERROR": logging.ERROR,
        "CRITICAL": logging.CRITICAL,
    }
    return mapping.get(str(level_str).upper(), logging.INFO)


def install_excepthook():
    def _hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        logger.critical("Unbehandelte Exception – Anwendung wird beendet",
                        exc_info=(exc_type, exc_value, exc_tb))
        sys.__excepthook__(exc_type, exc_value, exc_tb)
    sys.excepthook = _hook


def safe_slot(func):
    import functools

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except Exception:
            logger.exception(f"Exception im Qt-Slot '{func.__name__}'")
            try:
                from PySide6.QtWidgets import QMessageBox
                QMessageBox.critical(
                    None, "Unerwarteter Fehler",
                    f"Ein unerwarteter Fehler ist aufgetreten:\n\n{func.__name__}\n\n"
                    f"Details siehe Logdatei."
                )
            except Exception:
                pass
    return wrapper


def apply_log_level(config: "Config", verbose_override: bool = False) -> None:
    if verbose_override:
        effective = logging.DEBUG
        source = "CLI --verbose (überschreibt config.log_level)"
    else:
        effective = log_level_from_str(config.log_level)
        source = f"config.log_level={config.log_level!r}"

    logger.setLevel(effective)
    for handler in logger.handlers:
        handler.setLevel(effective)

    logger.info(f"Log-Level angewendet: {logging.getLevelName(effective)} (Quelle: {source})")


# ============================================================
# Avatar-Verwaltung
# ============================================================

_APP_AVATAR_PIXMAP = None
_APP_AVATAR_USER = ""


def fetch_github_avatar(username: str, token: str = "") -> Optional[QPixmap]:
    if not username:
        return None
    url = f"https://api.github.com/users/{username}"
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "github-stats-collector"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        response = requests.get(url, headers=headers, timeout=10)
        if response.status_code != 200:
            return None
        avatar_url = response.json().get("avatar_url", "")
        if not avatar_url:
            return None
        img_resp = requests.get(avatar_url, timeout=10)
        if img_resp.status_code != 200:
            return None
        pix = QPixmap()
        if not pix.loadFromData(img_resp.content):
            return None
        return pix
    except Exception:
        return None


def set_app_avatar(username: str, token: str = "") -> bool:
    global _APP_AVATAR_PIXMAP, _APP_AVATAR_USER
    if username == _APP_AVATAR_USER and _APP_AVATAR_PIXMAP is not None:
        return True
    pix = fetch_github_avatar(username, token)
    if pix is not None:
        _APP_AVATAR_PIXMAP = pix
        _APP_AVATAR_USER = username
        return True
    _APP_AVATAR_PIXMAP = None
    _APP_AVATAR_USER = ""
    return False


def clear_app_avatar():
    global _APP_AVATAR_PIXMAP, _APP_AVATAR_USER
    _APP_AVATAR_PIXMAP = None
    _APP_AVATAR_USER = ""


# ============================================================
# Language
# ============================================================

class Language:
    def __init__(self):
        self.current_lang = "de"
        self.translations = {
            "de": {"btn_ok": "OK", "btn_cancel": "Abbrechen", "app_title_format": "{}"}
        }

    def tr(self, key, *args):
        text = self.translations.get(self.current_lang, {}).get(key, key)
        if args:
            try:
                return text.format(*args)
            except Exception:
                return text
        return text


# ============================================================
# UniversalDialog (vollständig migriert)
# ============================================================

class myUniversalDialog(QDialog):
    closed = Signal()

    ACCEPT_ACTIONS = {
        'yes', 'ok', 'accept', 'no', 'open', 'openfile', 'openfolder',
        'print', 'save', 'continue', 'clean', 'retry', 'apply', 'install',
        'exit', 'restart', 'statistics', 'downloads', 'script', 'no_token',
        'switch_user', 'keep_token', 'delete_token', 'open_folder',
        'settings', 'Info',
    }
    REJECT_ACTIONS = {'cancel', 'close', 'abort', 'reject'}

    def __init__(self, parent=None, title="", message="", buttons=None,
                 icon_type="", voice_message="", default_button="",
                 text_alignment=Qt.AlignCenter, input_fields=None,
                 selectable_text=False, show_copy_button=False,
                 action_callbacks=None, field_changed_callbacks=None):

        if parent is Ellipsis:
            parent = None
        super().__init__(parent)

        self.lang = parent.lang if parent and hasattr(parent, 'lang') else Language()
        self.parent_widget = parent
        self.message = message
        self.voice_message = voice_message or message
        self.buttons = buttons or [(self.lang.tr('btn_ok'), "primary", "accept")]
        self.icon_type = icon_type
        self.result_value = None
        self.default_button = default_button
        self.text_alignment = text_alignment
        self.button_widgets = []
        self.input_fields = input_fields or []
        self.input_widgets = {}
        self.input_values = {}
        self.selectable_text = selectable_text
        self.show_copy_button = show_copy_button
        self.msg_label = None
        self.msg_edit = None
        self.action_callbacks = action_callbacks or {}
        self.field_changed_callbacks = field_changed_callbacks or {}

        self.main_window = (parent.main_window if parent and hasattr(parent, 'main_window')
                            else self._find_main_window(parent))
        self.voice_enabled = self._get_voice_enabled()

        self.init_button_style()
        self.init_ui(title, message, buttons, icon_type)
        self._apply_ultimate_dark_mode()

        if hasattr(self, 'default_button_widget') and self.default_button_widget:
            QTimer.singleShot(50, self.default_button_widget.setFocus)

        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFocusPolicy(Qt.StrongFocus)

    # --- Alle Methoden von init_ui bis _ensure_critical_widgets_visible
    #     sind identisch mit dem Original, mit folgenden Anpassungen:
    #     • QFontMetrics.width() → horizontalAdvance()
    #     • exec_() → exec()
    #     • pyqtSignal → Signal
    # ------------------------------------------------------------

    def init_ui(self, title, message, buttons, icon_type):
        screen = QApplication.primaryScreen()
        screen_geometry = screen.availableGeometry()
        max_dialog_height = int(screen_geometry.height() * 0.8)
        max_dialog_width = int(screen_geometry.width() * 0.85)

        self.setWindowTitle(f"{title} — {APP_NAME}")
        self.setMinimumSize(800, 450)
        self.setMaximumSize(max_dialog_width, max_dialog_height)
        self.setSizeGripEnabled(True)
        self.setFocusPolicy(Qt.StrongFocus)

        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(15, 10, 15, 15)

        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(20, 10, 20, 10)
        header_layout.setSpacing(20)

        ICON_SIZE = 72
        header_layout.addStretch(1)

        left_icon = QLabel()
        left_icon.setFixedSize(ICON_SIZE, ICON_SIZE)
        left_icon.setAlignment(Qt.AlignCenter)
        left_icon.setStyleSheet("background-color: transparent;")

        if _APP_AVATAR_PIXMAP is not None and not _APP_AVATAR_PIXMAP.isNull():
            left_icon.setPixmap(_APP_AVATAR_PIXMAP.scaled(
                ICON_SIZE, ICON_SIZE, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            p = APP_PATHS["assets"] / "BinhDiez.png"
            if p.exists():
                pix = QPixmap(str(p))
                if not pix.isNull():
                    left_icon.setPixmap(pix.scaled(
                        ICON_SIZE, ICON_SIZE, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        header_layout.addWidget(left_icon, 0, Qt.AlignVCenter)
        header_layout.addStretch(1)

        title_label = QLabel(title)
        title_label.setStyleSheet("""
            QLabel { color: #FFFFFF; font-size: 22px; font-weight: bold;
                     padding: 5px; background-color: transparent; }
        """)
        title_label.setAlignment(Qt.AlignCenter)
        header_layout.addWidget(title_label, 0, Qt.AlignVCenter)
        header_layout.addStretch(1)

        right_path = APP_PATHS["assets"] / "GitPulseX.png"
        right_icon = QLabel()
        right_icon.setFixedSize(ICON_SIZE, ICON_SIZE)
        right_icon.setAlignment(Qt.AlignCenter)
        right_icon.setStyleSheet("background-color: transparent;")
        if right_path.exists():
            pix2 = QPixmap(str(right_path))
            if not pix2.isNull():
                right_icon.setPixmap(pix2.scaled(
                    ICON_SIZE, ICON_SIZE, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        header_layout.addWidget(right_icon, 0, Qt.AlignVCenter)
        header_layout.addStretch(1)
        main_layout.addWidget(header)

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setMinimumHeight(80)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll_area.setStyleSheet("""
            QScrollArea { border: none; background-color: transparent; }
            QScrollBar:vertical { background: #0A0A0A; width: 10px; margin: 0px; }
            QScrollBar::handle:vertical { background: #444444; min-height: 20px; border-radius: 5px; }
            QScrollBar::handle:vertical:hover { background: #666666; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
        """)

        msg_container = QWidget()
        msg_layout = QVBoxLayout(msg_container)
        msg_layout.setContentsMargins(15, 2, 15, 2)
        msg_layout.setSpacing(4)

        if icon_type and icon_type != "":
            icon_label = QLabel()
            icon_label.setAlignment(Qt.AlignCenter)
            icon_texts = {"warning": "⚠️", "error": "❌", "question": "❓",
                          "info": "ℹ️", "success": "✅"}
            icon_colors = {"warning": "#FF9800", "error": "#F44336",
                           "question": "#2196F3", "info": "#2196F3",
                           "success": "#4CAF50"}
            icon_label.setText(icon_texts.get(icon_type, "ℹ️"))
            icon_label.setStyleSheet(
                f"font-size: 48px; background-color: transparent; "
                f"color: {icon_colors.get(icon_type, '#FFFFFF')};")
            msg_layout.addWidget(icon_label)

        html_tags = ("<br", "<p ", "<p>", "<b>", "<i>", "<span",
                     "<div", "<ul", "<ol", "<li", "<table")
        has_html_tags = any(tag in message for tag in html_tags)
        has_newlines = ("\n" in message)
        use_html = has_html_tags and not has_newlines and ("<a " in message or "<b>" in message)

        if self.selectable_text or self.show_copy_button:
            msg_container_widget = QWidget()
            msg_container_layout = QVBoxLayout(msg_container_widget)
            msg_container_layout.setContentsMargins(0, 0, 0, 0)
            msg_container_layout.setSpacing(5)

            if self.selectable_text:
                self.msg_edit = QTextEdit()
                if use_html:
                    self.msg_edit.setHtml(self._fix_html_links(message))
                else:
                    self.msg_edit.setPlainText(message)
                self.msg_edit.setReadOnly(True)
                self.msg_edit.setObjectName("messageEdit")
                self.msg_edit.setFrameStyle(QFrame.NoFrame)
                self.msg_edit.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
                self.msg_edit.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
                self.msg_edit.setMinimumHeight(400)
                self.msg_edit.setLineWrapMode(QTextEdit.NoWrap)
                self.msg_edit.setTextInteractionFlags(
                    Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
                mono_font = QFont("Menlo", 11)
                mono_font.setStyleHint(QFont.Monospace)
                mono_font.setFixedPitch(True)
                self.msg_edit.setFont(mono_font)
                try:
                    self.msg_edit.setTabStopDistance(
                        4 * QFontMetrics(mono_font).horizontalAdvance(" "))
                except Exception:
                    pass
                self.msg_edit.setStyleSheet("""
                    QTextEdit#messageEdit {
                        background-color: #000000; color: #FFFFFF;
                        border: 1px solid #333333; border-radius: 4px;
                        padding: 10px; font-size: 12px;
                        font-family: 'Menlo', 'Consolas', 'Courier New', monospace;
                        selection-background-color: #1565C0;
                        selection-color: #FFFFFF;
                    }
                """)
                msg_container_layout.addWidget(self.msg_edit)
            else:
                fixed_message = self._fix_html_links(message) if use_html else message
                self.msg_label = QLabel(fixed_message)
                self.msg_label.setWordWrap(True)
                self.msg_label.setObjectName("messageLabel")
                self.msg_label.setTextFormat(Qt.RichText if use_html else Qt.PlainText)
                self.msg_label.setOpenExternalLinks(use_html)
                self.msg_label.setStyleSheet("""
                    QLabel#messageLabel { font-size: 16px; padding: 15px;
                                          color: #FFFFFF; background-color: transparent; }
                """)
                msg_container_layout.addWidget(self.msg_label)

            if self.show_copy_button:
                copy_btn = QPushButton("📋 Text kopieren")
                copy_btn.setObjectName("copyButton")
                copy_btn.setStyleSheet("""
                    QPushButton#copyButton {
                        background-color: #1565C0; color: white;
                        border-radius: 4px; padding: 5px 15px;
                        font-size: 12px; max-width: 150px;
                    }
                    QPushButton#copyButton:hover { background-color: #0d47a1; }
                    QPushButton#copyButton:pressed { background-color: #0a3b8a; }
                """)
                copy_btn.clicked.connect(self._copy_text_to_clipboard)
                button_row = QHBoxLayout()
                button_row.addStretch()
                button_row.addWidget(copy_btn)
                msg_container_layout.addLayout(button_row)

            msg_layout.addWidget(msg_container_widget)
        else:
            fixed_message = self._fix_html_links(message) if use_html else message
            self.msg_label = QLabel(fixed_message)
            self.msg_label.setWordWrap(True)
            self.msg_label.setObjectName("messageLabel")
            self.msg_label.setTextFormat(Qt.RichText if use_html else Qt.PlainText)
            self.msg_label.setOpenExternalLinks(use_html)
            self.msg_label.setStyleSheet("""
                QLabel#messageLabel { font-size: 16px; padding: 15px;
                                      color: #FFFFFF; background-color: transparent; }
            """)
            if self.text_alignment == Qt.AlignLeft:
                self.msg_label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
                self.msg_label.setIndent(5)
            else:
                self.msg_label.setAlignment(Qt.AlignCenter)
            msg_layout.addWidget(self.msg_label)

        if self.input_fields:
            separator = QFrame()
            separator.setFrameShape(QFrame.HLine)
            separator.setStyleSheet("background-color: #333333; margin: 10px 0px;")
            msg_layout.addWidget(separator)
            for field_config in self.input_fields:
                msg_layout.addWidget(self._create_input_field(field_config))

        scroll_area.setWidget(msg_container)
        main_layout.addWidget(scroll_area)

        button_widget = QWidget()
        button_layout = QHBoxLayout(button_widget)
        button_layout.setSpacing(15)
        button_layout.setContentsMargins(10, 10, 10, 10)

        self.default_button_widget = None
        self.button_widgets = []

        button_defs = buttons if buttons is not None else self.buttons
        max_button_width = 0
        for button_def in button_defs:
            if len(button_def) >= 3:
                text = button_def[0]
                temp_btn = QPushButton(text)
                fm = QFontMetrics(temp_btn.font())
                width = fm.horizontalAdvance(text) + 50
                max_button_width = max(max_button_width, width)
        max_button_width = max(min(max_button_width, 400), 100)

        for i, button_def in enumerate(button_defs):
            if len(button_def) == 3:
                text, style_type, action = button_def
            elif len(button_def) == 4:
                text, style_type, action, min_width = button_def
            else:
                continue

            btn = QPushButton(text)
            btn.setProperty("action", action)
            self.button_widgets.append(btn)

            is_default = (self.default_button == action or
                          (i == 0 and not self.default_button))
            self.style_button(btn, style_type, (max_button_width, 40), is_default)

            if action in self.action_callbacks:
                cb = self.action_callbacks[action]
                btn.clicked.connect(lambda checked=False, fn=cb: fn())
            else:
                btn.clicked.connect(lambda checked, r=action: self.handle_button(r))
            btn.setFocusPolicy(Qt.StrongFocus)
            button_layout.addWidget(btn)
            if is_default:
                self.default_button_widget = btn

        button_layout.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(button_widget)
        self.setLayout(main_layout)
        self.adjustSize()

    def init_button_style(self):
        self.button_styles = {
            'primary': {'bg': "#1565C0", 'hover': "#0d47a1"},
            'success': {'bg': "#2E7D32", 'hover': "#1B5E20"},
            'danger': {'bg': "#C62828", 'hover': "#8E0000"},
            'warning': {'bg': "#FF8a65", 'hover': "#F57C00"},
            'dark': {'bg': "#4a4a4a", 'hover': "#333333"},
        }

    def style_button(self, button, style_type, custom_size=None, is_default=False, min_width=None):
        style = self.button_styles.get(style_type, self.button_styles['primary'])
        focus_border = "3px solid #FFFFFF"
        focus_padding = "3px" if is_default else "1px"
        button.setStyleSheet(f"""
        QPushButton {{
            font-weight: bold; color: white; background-color: {style['bg']};
            border-radius: 10px; padding: 8px 16px; min-height: 20px;
            border: none; margin: 3px; font-size: 14px;
        }}
        QPushButton:hover {{ background-color: {style['hover']}; }}
        QPushButton:focus {{
            border: {focus_border}; border-radius: 10px;
            background-color: {style['hover']}; padding: {focus_padding};
        }}
        QPushButton:pressed {{
            background-color: {style['hover']};
            padding-top: 9px; padding-left: 9px;
        }}
        """)
        if custom_size:
            button.setFixedWidth(custom_size[0])
            button.setFixedHeight(custom_size[1])
        else:
            fm = QFontMetrics(button.font())
            width = max(100, min(fm.horizontalAdvance(button.text()) + 60, 500))
            button.setFixedWidth(width)
            button.setFixedHeight(40)

    def _create_input_field(self, field_config):
        field_type = field_config.get('type', 'text')
        label_text = field_config.get('label', '')
        field_name = field_config.get('name', f"field_{len(self.input_widgets)}")

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(10, 2, 10, 2)
        layout.setSpacing(2)

        if label_text:
            label = QLabel(label_text)
            label.setStyleSheet(
                "font-weight: bold; margin-top: 2px; font-size: 14px; "
                "color: #FFFFFF; background-color: transparent;")
            layout.addWidget(label)

        widget = None
        if field_type == 'text':
            widget = QLineEdit()
            widget.setMinimumHeight(36)
            widget.setText(str(field_config.get('default', '')))
            if field_config.get('placeholder'):
                widget.setPlaceholderText(field_config['placeholder'])
            widget.setStyleSheet("""
                QLineEdit {
                    background-color: #1A1A1A; color: #FFFFFF;
                    border: 2px solid #4FC3F7; border-radius: 6px;
                    padding: 6px 10px; font-size: 16px; min-height: 24px;
                }
                QLineEdit:focus { border: 2px solid #FFFFFF; }
            """)
            layout.addWidget(widget)

        elif field_type == 'number':
            widget = QSpinBox()
            widget.setMinimum(field_config.get('min', -999999))
            widget.setMaximum(field_config.get('max', 999999))
            widget.setValue(int(field_config.get('default', 0)))
            layout.addWidget(widget)

        elif field_type == 'date':
            widget = QDateEdit()
            widget.setCalendarPopup(True)
            widget.setDisplayFormat("dd.MM.yyyy")
            default = field_config.get('default', QDate.currentDate())
            if isinstance(default, str):
                default = QDate.fromString(default, "dd.MM.yyyy")
            widget.setDate(default)
            layout.addWidget(widget)

        elif field_type == 'combobox':
            widget = QComboBox()
            widget.setMinimumHeight(36)
            items = field_config.get('items', [])
            widget.addItems(items)
            default = field_config.get('default', None)
            if default is not None and default in items:
                widget.setCurrentText(default)
            elif items:
                widget.setCurrentIndex(0)
            widget.setStyleSheet("""
                QComboBox {
                    background-color: #1A1A1A; color: #FFFFFF;
                    border: 2px solid #4FC3F7; border-radius: 6px;
                    padding: 6px 10px; font-size: 16px; min-height: 24px;
                }
                QComboBox:hover { border: 2px solid #1565C0; background-color: #222222; }
                QComboBox:focus { border: 2px solid #4FC3F7; }
                QComboBox::drop-down { border: none; width: 30px; }
                QComboBox::down-arrow {
                    image: none; border-left: 6px solid transparent;
                    border-right: 6px solid transparent;
                    border-top: 8px solid #FFFFFF;
                    width: 0; height: 0; margin-right: 10px;
                }
                QComboBox QAbstractItemView {
                    background-color: #1A1A1A; color: #FFFFFF;
                    selection-background-color: #1565C0;
                    selection-color: #FFFFFF; border: 1px solid #4FC3F7;
                    padding: 4px;
                }
            """)
            layout.addWidget(widget)
        else:
            widget = QLineEdit()

        self.input_widgets[field_name] = widget

        cb = self.field_changed_callbacks.get(field_name)
        if cb:
            if isinstance(widget, QLineEdit):
                widget.textChanged.connect(lambda _t, _cb=cb, _w=widget: _cb(_w.text()))
            elif isinstance(widget, QComboBox):
                widget.currentTextChanged.connect(lambda _t, _cb=cb, _w=widget: _cb(_w.currentText()))
            elif isinstance(widget, QSpinBox):
                widget.valueChanged.connect(lambda _v, _cb=cb, _w=widget: _cb(_w.value()))

        return container

    def _apply_ultimate_dark_mode(self):
        self._force_dark_palette()
        self._apply_high_priority_stylesheet()
        self._apply_dark_theme_recursive(self)
        self._ensure_critical_widgets_visible()
        self.setAttribute(Qt.WA_StyledBackground, True)

    def _force_dark_palette(self):
        p = QPalette()
        p.setColor(QPalette.Window, QColor(0, 0, 0))
        p.setColor(QPalette.WindowText, QColor(255, 255, 255))
        p.setColor(QPalette.Base, QColor(10, 10, 10))
        p.setColor(QPalette.AlternateBase, QColor(15, 15, 15))
        p.setColor(QPalette.ToolTipBase, QColor(0, 0, 0))
        p.setColor(QPalette.ToolTipText, QColor(255, 255, 255))
        p.setColor(QPalette.Text, QColor(255, 255, 255))
        p.setColor(QPalette.Button, QColor(25, 25, 25))
        p.setColor(QPalette.ButtonText, QColor(255, 255, 255))
        p.setColor(QPalette.BrightText, QColor(255, 255, 255))
        p.setColor(QPalette.Link, QColor(79, 195, 247))
        p.setColor(QPalette.LinkVisited, QColor(79, 195, 247))
        p.setColor(QPalette.Highlight, QColor(21, 101, 192))
        p.setColor(QPalette.HighlightedText, QColor(255, 255, 255))
        self.setPalette(p)

    def _apply_high_priority_stylesheet(self):
        self.setStyleSheet("""
            QDialog, QDialog * { background-color: #000000; color: #FFFFFF; }
            QLabel, QLabel * { color: #FFFFFF !important; background-color: transparent; font-size: 16px; }
            QLineEdit, QSpinBox, QDateEdit, QComboBox {
                background-color: #0A0A0A; color: #FFFFFF !important;
                border: 1px solid #333333; border-radius: 4px; padding: 5px;
                selection-background-color: #1565C0; selection-color: #FFFFFF; font-size: 16px;
            }
            QLineEdit:focus, QSpinBox:focus, QDateEdit:focus, QComboBox:focus {
                border: 2px solid #1565C0;
            }
            QComboBox QAbstractItemView {
                background-color: #0A0A0A; color: #FFFFFF !important;
                selection-background-color: #1565C0; selection-color: #FFFFFF;
            }
            QTextEdit {
                background-color: #000000; color: #FFFFFF !important;
                border: 1px solid #333333; border-radius: 4px; padding: 5px; font-size: 14px;
            }
            QScrollArea, QScrollArea * { background-color: transparent; }
            QScrollBar:vertical { background: #0A0A0A; width: 10px; margin: 0px; }
            QScrollBar::handle:vertical { background: #444444; min-height: 20px; border-radius: 5px; }
            QScrollBar::handle:vertical:hover { background: #666666; }
            QFrame, QFrame * { background-color: transparent; }
            * { color: #FFFFFF; }
        """)

    def _apply_dark_theme_recursive(self, widget):
        for child in widget.findChildren(QWidget):
            child.setPalette(self.palette())
            self._apply_dark_theme_recursive(child)

    def _ensure_critical_widgets_visible(self):
        for widget in self.input_widgets.values():
            if isinstance(widget, (QLineEdit, QSpinBox, QDateEdit, QComboBox)):
                widget.setStyleSheet(widget.styleSheet() + """
                    QLineEdit, QSpinBox, QDateEdit, QComboBox {
                        color: #FFFFFF !important; background-color: #0A0A0A; font-size: 16px;
                    }
                """)
        for button in self.button_widgets:
            button.setStyleSheet(button.styleSheet() + " QPushButton { color: #FFFFFF !important; }")

    @safe_slot
    def _copy_text_to_clipboard(self, _checked=False):
        if self.msg_edit is not None:
            text_to_copy = self.msg_edit.toPlainText()
        elif self.msg_label is not None:
            text_to_copy = self.msg_label.text()
        else:
            text_to_copy = self.message
        if not text_to_copy:
            return
        total_len = len(text_to_copy)
        LARGE_THRESHOLD = 50000
        PREVIEW_LEN = 5000
        if total_len > LARGE_THRESHOLD:
            dialog = myUniversalDialog(
                self, "Sehr großer Text",
                f"Der Text hat <b>{total_len:,}</b> Zeichen.<br><br>"
                f"Das Kopieren des <b>gesamten</b> Textes kann ein paar "
                f"Sekunden dauern und die App kurz einfrieren.<br><br>"
                f"Möchtest du:<br>&nbsp;&nbsp;• <b>Alles kopieren</b> ({total_len:,} Zeichen)<br>"
                f"&nbsp;&nbsp;• <b>Nur Anfang kopieren</b> ({PREVIEW_LEN:,} Zeichen)<br>"
                f"&nbsp;&nbsp;• <b>Abbrechen</b>",
                buttons=[("Alles kopieren", "warning", "all"),
                         ("Nur Anfang", "success", "preview"),
                         ("Abbrechen", "danger", "cancel")],
                icon_type="warning", text_alignment=Qt.AlignLeft)
            dialog.exec()
            if dialog.result_value == "cancel" or dialog.result_value is None:
                return
            elif dialog.result_value == "preview":
                text_to_copy = text_to_copy[:PREVIEW_LEN]
                text_to_copy += (f"\n\n… (gekürzt; Original: {total_len:,} Zeichen)"
                                 f"\nVollständiger Bericht in der Datei.")
        try:
            QApplication.clipboard().setText(text_to_copy)
            print(f"📋 {len(text_to_copy):,} Zeichen in die Zwischenablage kopiert.")
            original_title = self.windowTitle()
            self.setWindowTitle(f"✅ {len(text_to_copy):,} Zeichen kopiert — {original_title}")
            QTimer.singleShot(2500, lambda: self.setWindowTitle(original_title))
        except Exception as e:
            print(f"❌ Kopieren fehlgeschlagen: {e}")

    def _fix_html_links(self, html_text):
        if not html_text or "<a " not in html_text:
            return html_text

        def fix_link(match):
            full_tag = match.group(0)
            if 'href=' in full_tag:
                full_tag = re.sub(r'style="[^"]*"', '', full_tag)
                return full_tag.replace('>', ' style="color:#4FC3F7; text-decoration:underline;">')
            return full_tag

        return re.sub(r'<a[^>]*>(.*?)</a>', fix_link, html_text, flags=re.DOTALL)

    def _find_main_window(self, widget):
        if widget is None:
            return None
        current = widget
        while current is not None:
            if isinstance(current, QMainWindow) and hasattr(current, 'voice_enabled'):
                return current
            if hasattr(current, 'voice_enabled') and hasattr(current, 'page_changed'):
                return current
            try:
                parent = current.parent()
                if parent == current:
                    break
                current = parent
            except Exception:
                break
        return None

    def _get_voice_enabled(self):
        return getattr(self.main_window, 'voice_enabled', False) if self.main_window else False

    def handle_button(self, action):
        if action in self.ACCEPT_ACTIONS and self.input_fields:
            collected = {}
            for name, widget in self.input_widgets.items():
                if isinstance(widget, QLineEdit):
                    val = widget.text()
                elif isinstance(widget, QSpinBox):
                    val = widget.value()
                elif isinstance(widget, QDateEdit):
                    val = widget.date().toString("dd.MM.yyyy")
                elif isinstance(widget, QComboBox):
                    val = widget.currentText()
                else:
                    val = None
                collected[name] = val
            self.input_values = collected
        self.result_value = action
        if action in self.REJECT_ACTIONS:
            self.reject()
        elif action in self.ACCEPT_ACTIONS:
            self.accept()
        else:
            self.accept()

    def get_input_values(self):
        return self.input_values

    def get_input_value(self, field_name):
        return self.input_values.get(field_name)

    def showEvent(self, event):
        super().showEvent(event)
        self.adjust_dialog_height()
        self._position_dialog_top()
        if self.input_fields:
            QTimer.singleShot(100, self._select_all_text_in_first_input)
            QTimer.singleShot(150, self._scroll_to_input_fields)
            QTimer.singleShot(250, self._scroll_to_input_fields)

    def _scroll_to_input_fields(self):
        scroll_area = self.findChild(QScrollArea)
        if not scroll_area:
            return
        sb = scroll_area.verticalScrollBar()
        if not sb:
            return
        if len(self.input_fields) > 2:
            sb.setValue(0)
        else:
            sb.setValue(sb.maximum())

    def _select_all_text_in_first_input(self):
        if self.input_widgets:
            first = list(self.input_widgets.values())[0]
            if isinstance(first, QLineEdit):
                first.setFocus()
                first.selectAll()
            elif isinstance(first, QSpinBox):
                first.setFocus()
                first.selectAll()
            elif isinstance(first, QDateEdit):
                first.setFocus()
                first.lineEdit().selectAll()

    def exec(self):
        result = super().exec()
        if result == QDialog.Accepted and self.result_value in self.REJECT_ACTIONS:
            return QDialog.Rejected
        return result

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.reject()
            self.closed.emit()
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
            focused = self.focusWidget()
            if isinstance(focused, (QLineEdit, QSpinBox, QDateEdit)):
                if len(self.input_widgets) > 1:
                    widgets = list(self.input_widgets.values())
                    if focused in widgets:
                        idx = widgets.index(focused)
                        if idx == len(widgets) - 1:
                            if self.default_button_widget:
                                self.default_button_widget.click()
                            elif self.button_widgets:
                                self.button_widgets[0].click()
                        else:
                            widgets[idx + 1].setFocus()
                else:
                    if self.default_button_widget:
                        self.default_button_widget.click()
                    elif self.button_widgets:
                        self.button_widgets[0].click()
            elif focused in self.button_widgets:
                focused.click()
            elif self.default_button_widget:
                self.default_button_widget.click()
            elif self.button_widgets:
                self.button_widgets[0].click()
        else:
            super().keyPressEvent(event)

    def adjust_dialog_height(self):
        temp_label = QLabel(self.message)
        temp_label.setWordWrap(True)
        temp_label.setTextFormat(Qt.RichText if "<" in self.message else Qt.PlainText)
        available_width = max(self.width() - 80, 300)
        temp_label.resize(available_width, 10000)
        text_height = temp_label.heightForWidth(available_width)
        temp_label.deleteLater()

        header_height = 55
        icon_height = 80 if self.icon_type else 0
        button_height = 70
        content_height = text_height + 30
        if self.input_fields:
            content_height += 30 + len(self.input_fields) * 75
        if self.selectable_text:
            content_height = max(min(content_height, 500), 320)

        total_height = header_height + icon_height + content_height + 40 + button_height
        screen = QApplication.primaryScreen().availableGeometry()
        final_height = max(250, min(int(total_height), int(screen.height() * 0.8)))
        self.setMinimumHeight(final_height)
        self.setMaximumHeight(int(screen.height() * 0.8))
        self.resize(self.width(), final_height)

    def _position_dialog_top(self):
        screen = QApplication.primaryScreen().availableGeometry()
        geo = self.frameGeometry()
        x = screen.left() + (screen.width() - geo.width()) // 2
        y = screen.top() + 40
        if y + geo.height() > screen.bottom():
            y = max(screen.top() + 10, screen.bottom() - geo.height() - 20)
        self.move(x, y)

    def reject(self):
        if self.result_value is None:
            self.result_value = 'cancel'
        super().reject()
        self.closed.emit()


# ============================================================
# Benutzerverwaltung
# ============================================================

class UserManager:
    def __init__(self, users_file: Path = None):
        self.users_file = users_file or (APP_PATHS["settings"] / USERS_FILE)
        self.users: List[str] = []
        self.last_user: str = ""
        self._load()

    def _load(self):
        if self.users_file.exists():
            try:
                with open(self.users_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self.users = list(dict.fromkeys(data.get("users", [])))
                    self.last_user = data.get("last_user", "")
            except Exception:
                logger.exception("Benutzerdatei konnte nicht geladen werden")

    def _save(self):
        try:
            with open(self.users_file, "w", encoding="utf-8") as f:
                json.dump({"users": self.users, "last_user": self.last_user},
                          f, indent=2, ensure_ascii=False)
        except Exception:
            logger.exception("Benutzerdatei konnte nicht gespeichert werden")

    def add_user(self, username: str, make_current: bool = True):
        username = (username or "").strip()
        if not username:
            return
        if username not in self.users:
            self.users.append(username)
        if make_current:
            self.last_user = username
        self._save()

    def remove_user(self, username: str):
        if username in self.users:
            self.users.remove(username)
        if self.last_user == username:
            self.last_user = self.users[-1] if self.users else ""
        self._save()

    def set_current(self, username: str):
        if username in self.users:
            self.last_user = username
            self._save()

    def has_users(self) -> bool:
        return len(self.users) > 0

    def get_users(self) -> List[str]:
        return list(self.users)

    def get_current(self) -> str:
        return self.last_user


def check_github_user_exists(username: str) -> Tuple[bool, str]:
    try:
        url = f"https://api.github.com/users/{username}"
        headers = {"Accept": "application/vnd.github+json",
                   "User-Agent": "github-stats-collector"}
        response = requests.get(url, headers=headers, timeout=10)
        if response.status_code == 200:
            return (True, "")
        elif response.status_code == 404:
            return (False, "")
        elif response.status_code == 403:
            return (True, "GitHub Rate-Limit")
        else:
            return (True, f"HTTP {response.status_code}")
    except Exception as e:
        return (True, f"Netzwerkfehler: {e}")


def get_rate_limit_status(token: str = "") -> Optional[dict]:
    try:
        url = "https://api.github.com/rate_limit"
        headers = {"Accept": "application/vnd.github+json",
                   "User-Agent": "github-stats-collector"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        response = requests.get(url, headers=headers, timeout=10)
        if response.status_code == 200:
            return response.json().get("rate", {})
    except Exception:
        pass
    return None


# ============================================================
# Token-Verwaltung
# ============================================================

class TokenManager:
    def __init__(self, tokens_file: Path = None):
        self.tokens_file = tokens_file or (APP_PATHS["settings"] / TOKENS_FILE)
        self.tokens: Dict[str, dict] = {}
        self._load()

    def _load(self):
        if self.tokens_file.exists():
            try:
                with open(self.tokens_file, "r", encoding="utf-8") as f:
                    self.tokens = json.load(f).get("tokens", {}) or {}
            except Exception:
                logger.exception("Token-Datei konnte nicht geladen werden")

    def _save(self):
        try:
            with open(self.tokens_file, "w", encoding="utf-8") as f:
                json.dump({"tokens": self.tokens}, f, indent=2, ensure_ascii=False)
            try:
                os.chmod(self.tokens_file, 0o600)
            except Exception:
                pass
        except Exception:
            logger.exception("Token-Datei konnte nicht gespeichert werden")

    def get_token(self, username: str) -> str:
        entry = self.tokens.get(username)
        return entry.get("token", "") if isinstance(entry, dict) else ""

    def has_token(self, username: str) -> bool:
        return bool(self.get_token(username))

    def set_token(self, username: str, token: str):
        if not username:
            return
        token = token.strip()
        if not token:
            self.remove_token(username)
            return
        self.tokens[username] = {
            "token": token,
            "saved_at": datetime.now().isoformat(timespec="seconds"),
        }
        self._save()

    def remove_token(self, username: str):
        if username in self.tokens:
            del self.tokens[username]
            self._save()

    def get_saved_at(self, username: str) -> str:
        entry = self.tokens.get(username)
        return entry.get("saved_at", "") if isinstance(entry, dict) else ""


def check_token_valid(token: str) -> Tuple[bool, str, str]:
    if not token:
        return (False, "", "Leerer Token")
    try:
        url = "https://api.github.com/user"
        headers = {"Accept": "application/vnd.github+json",
                   "User-Agent": "github-stats-collector",
                   "Authorization": f"Bearer {token}"}
        response = requests.get(url, headers=headers, timeout=10)
        if response.status_code == 200:
            return (True, response.json().get("login", ""), "")
        elif response.status_code == 401:
            return (False, "", "401 Unauthorized – Token ungültig oder abgelaufen")
        elif response.status_code == 403:
            return (True, "", "403 – Scope reicht evtl. nicht aus")
        else:
            return (False, "", f"HTTP {response.status_code}")
    except Exception as e:
        return (True, "", f"Netzwerkfehler: {e}")


# ============================================================
# GitHub API Client
# ============================================================


class GitHubStatsCollector:
    def __init__(self, config: Config, repo_name: str = None):
        self.config = config
        self.repo_name = repo_name or config.owner
        self.headers = {"Accept": "application/vnd.github+json",
                        "User-Agent": "github-stats-collector"}
        if config.token:
            self.headers["Authorization"] = f"Bearer {config.token}"
        self.base_url = "https://api.github.com"
        self.repo_url = f"{self.base_url}/repos/{config.owner}/{self.repo_name}"
        self.releases = []
        self.total_downloads = 0
        self.platform_stats = {k: 0 for k in
                               ("windows", "mac_intel", "mac_arm", "linux",
                                "android", "bsd", "other")}
        self.assets = []
        self.page_views = None
        self.traffic_data = None
        self.clone_data = None
        self.contributors = []
        self.stars = 0
        self.forks = 0
        self.watchers = 0
        self.repo_info = None
        self.error = None
        self.rate_limited = False

    def fetch_all_pages(self, url: str) -> List[dict]:
        all_data = []
        current_url = url
        while current_url:
            try:
                response = requests.get(current_url, headers=self.headers, timeout=30)
                response.raise_for_status()
                data = response.json()
                if isinstance(data, list):
                    all_data.extend(data)
                elif isinstance(data, dict):
                    all_data.append(data)
                current_url = response.links.get("next", {}).get("url")
            except requests.exceptions.RequestException as e:
                err_str = str(e).lower()
                if "rate limit" in err_str or "403" in err_str or "429" in err_str:
                    self.rate_limited = True
                break
        return all_data

    def fetch_releases(self):
        self.releases = self.fetch_all_pages(f"{self.repo_url}/releases")
        for release in self.releases:
            for asset in release.get("assets", []):
                count = asset["download_count"]
                self.total_downloads += count
                platform = classify_platform(asset["name"])
                if platform not in self.platform_stats:
                    platform = "other"
                self.platform_stats[platform] += count
                self.assets.append((count, asset["name"]))
        self.assets.sort(reverse=True)

    def fetch_page_views(self):
        if not self.config.token:
            return
        try:
            response = requests.get(f"{self.repo_url}/traffic/views",
                                    headers=self.headers, timeout=30)
            if response.status_code == 200:
                data = response.json()
                self.page_views = {"count": data.get("count", 0),
                                   "uniques": data.get("uniques", 0),
                                   "views": data.get("views", [])}
        except Exception:
            pass

    def fetch_traffic(self):
        if not self.config.token or not self.config.include_traffic:
            return
        try:
            response = requests.get(f"{self.repo_url}/traffic/popular/referrers",
                                    headers=self.headers, timeout=30)
            if response.status_code == 200:
                self.traffic_data = response.json()
        except Exception:
            pass

    def fetch_clones(self):
        if not self.config.token or not self.config.include_clones:
            return
        try:
            response = requests.get(f"{self.repo_url}/traffic/clones",
                                    headers=self.headers, timeout=30)
            if response.status_code == 200:
                data = response.json()
                self.clone_data = {"count": data.get("count", 0),
                                   "uniques": data.get("uniques", 0),
                                   "clones": data.get("clones", [])}
        except Exception:
            pass

    def fetch_repository_metadata(self):
        try:
            response = requests.get(self.repo_url, headers=self.headers, timeout=30)
            if response.status_code == 200:
                data = response.json()
                self.repo_info = data
                self.stars = data.get("stargazers_count", 0)
                self.forks = data.get("forks_count", 0)
                self.watchers = data.get("watchers_count", 0)
            if self.config.include_contributors:
                self.contributors = self.fetch_all_pages(
                    f"{self.repo_url}/contributors")
        except Exception:
            pass

    def collect_all(self):
        try:
            self.fetch_releases()
            self.fetch_repository_metadata()
            if self.config.include_page_views:
                self.fetch_page_views()
            if self.config.include_clones:
                self.fetch_clones()
            if self.config.include_traffic:
                self.fetch_traffic()
        except Exception as e:
            self.error = str(e)
            logger.exception(f"Fehler beim Sammeln der Stats für '{self.repo_name}'")

    @property
    def has_releases(self) -> bool:
        return len(self.releases) > 0

    @property
    def description(self) -> str:
        return (self.repo_info.get("description", "") or "") if self.repo_info else ""

    @property
    def language(self) -> str:
        return (self.repo_info.get("language", "") or "") if self.repo_info else ""

    @property
    def is_fork(self) -> bool:
        if self.repo_info:
            return self.repo_info.get("fork", False)
        return False

    @property
    def is_archived(self) -> bool:
        if self.repo_info:
            return self.repo_info.get("archived", False)
        return False

    @property
    def is_private(self) -> bool:
        if self.repo_info:
            return self.repo_info.get("private", False)
        return False

    @property
    def html_url(self) -> str:
        if self.repo_info:
            return self.repo_info.get(
                "html_url", f"https://github.com/{self.config.owner}/{self.repo_name}")
        return f"https://github.com/{self.config.owner}/{self.repo_name}"


# ============================================================
# Multi-Repo-Collector
# ============================================================

class MultiRepoCollector:
    def __init__(self, config: Config):
        self.config = config
        self.headers = {"Accept": "application/vnd.github+json",
                        "User-Agent": "github-stats-collector"}
        if config.token:
            self.headers["Authorization"] = f"Bearer {config.token}"
        self.base_url = "https://api.github.com"
        self.repositories = []
        self.collectors: Dict[str, GitHubStatsCollector] = {}
        self.repo_metadata: Dict[str, dict] = {}
        self.followers = []
        self.followers_detailed = []
        self.following_count = 0
        self.followers_count = 0
        self.user_info = None
        self.rate_limited = False

    def _check_rate_limit(self, err_str: str) -> bool:
        s = err_str.lower()
        return "rate limit" in s or "403" in s or "429" in s

    def _print_rate_limit_hint(self):
        print("\n" + "=" * 60 + "\n⚠️  GITHUB RATE LIMIT ERREICHT!\n" + "=" * 60)
        print("Ohne Token: nur 60 Anfragen/Stunde.")
        print("→ Bitte GitHub Personal Access Token verwenden:")
        print("   https://github.com/settings/tokens")
        print("→ Aufruf mit:  --token ghp_xxxxxxxxxxxx\n" + "=" * 60 + "\n")

    def fetch_user_repositories(self) -> List[dict]:
        all_repos = []
        page = 1
        per_page = 100
        while True:
            url = f"{self.base_url}/users/{self.config.owner}/repos"
            params = {"per_page": per_page, "page": page,
                      "sort": "updated", "direction": "desc"}
            try:
                response = requests.get(url, headers=self.headers,
                                        params=params, timeout=30)
                if response.status_code == 404:
                    print(f"❌ Benutzer '{self.config.owner}' nicht gefunden!")
                    break
                response.raise_for_status()
                data = response.json()
                if not data:
                    break
                all_repos.extend(data)
                if len(data) < per_page:
                    break
                page += 1
            except requests.exceptions.RequestException as e:
                if self._check_rate_limit(str(e)):
                    self._print_rate_limit_hint()
                    self.rate_limited = True
                break
        return all_repos

    def fetch_user_info(self):
        try:
            response = requests.get(f"{self.base_url}/users/{self.config.owner}",
                                    headers=self.headers, timeout=30)
            if response.status_code == 200:
                self.user_info = response.json()
                self.followers_count = self.user_info.get("followers", 0)
                self.following_count = self.user_info.get("following", 0)
            elif response.status_code == 403:
                self._print_rate_limit_hint()
                self.rate_limited = True
        except Exception as e:
            if self._check_rate_limit(str(e)):
                self._print_rate_limit_hint()
                self.rate_limited = True
            else:
                logger.exception(f"Fehler beim Abrufen der Benutzer-Info für '{self.config.owner}'")

    def fetch_followers(self):
        if not self.config.include_followers:
            return
        all_followers = []
        page = 1
        per_page = 100
        while True:
            url = f"{self.base_url}/users/{self.config.owner}/followers"
            params = {"per_page": per_page, "page": page}
            try:
                response = requests.get(url, headers=self.headers,
                                        params=params, timeout=30)
                response.raise_for_status()
                data = response.json()
                if not data:
                    break
                all_followers.extend(data)
                if len(data) < per_page:
                    break
                page += 1
            except requests.exceptions.RequestException as e:
                if self._check_rate_limit(str(e)):
                    self._print_rate_limit_hint()
                    self.rate_limited = True
                break
        self.followers = all_followers

    def enrich_followers(self, progress_cb=None):
        if not self.config.followers_detail or not self.followers:
            return
        detailed = []
        total = len(self.followers)
        for i, follower in enumerate(self.followers, 1):
            login = follower.get("login")
            if not login:
                continue
            success = False
            try:
                response = requests.get(f"{self.base_url}/users/{login}",
                                        headers=self.headers, timeout=15)
                if response.status_code == 200:
                    data = response.json()
                    detailed.append({
                        "login": data.get("login", login),
                        "name": data.get("name", "") or "",
                        "location": (data.get("location", "") or "").strip(),
                        "company": (data.get("company", "") or "").strip(),
                        "bio": (data.get("bio", "") or "").strip(),
                        "blog": (data.get("blog", "") or "").strip(),
                        "public_repos": data.get("public_repos", 0),
                        "followers": data.get("followers", 0),
                        "following": data.get("following", 0),
                        "created_at": data.get("created_at", ""),
                        "html_url": data.get("html_url", ""),
                    })
                    success = True
                elif response.status_code == 403:
                    self.rate_limited = True
                    break
                if i % 10 == 0:
                    import time
                    time.sleep(0.5)
            except Exception:
                pass
            if progress_cb:
                try:
                    progress_cb(i, total, login, success)
                except Exception:
                    pass
        self.followers_detailed = detailed

    def filter_repositories(self, repos: List[dict]) -> List[dict]:
        filtered = []
        regex = None
        if self.config.repo_filter:
            try:
                regex = re.compile(self.config.repo_filter, re.IGNORECASE)
            except re.error as e:
                print(f"⚠️  Ungültiger Regex-Filter: {e}")
        for repo in repos:
            if self.config.skip_forks and repo.get("fork", False):
                continue
            if self.config.skip_archived and repo.get("archived", False):
                continue
            if self.config.skip_private and repo.get("private", False):
                continue
            if regex and not regex.search(repo.get("name", "")):
                continue
            filtered.append(repo)
        return filtered

    def collect_all(self):
        self.fetch_user_info()
        if self.rate_limited:
            return
        self.fetch_followers()
        if self.rate_limited:
            return
        self.enrich_followers()
        all_repos = self.fetch_user_repositories()
        if self.rate_limited or not all_repos:
            return
        filtered = self.filter_repositories(all_repos)
        print(f"📦 {len(filtered)} von {len(all_repos)} Repositories werden analysiert...\n")
        for i, repo in enumerate(filtered, 1):
            repo_name = repo["name"]
            self.repo_metadata[repo_name] = repo
            collector = GitHubStatsCollector(self.config, repo_name)
            collector.collect_all()
            if self.config.only_with_releases and not collector.has_releases:
                continue
            self.collectors[repo_name] = collector
            self.repositories.append(repo_name)

    def get_total_stats(self) -> dict:
        totals = {"total_downloads": 0, "total_stars": 0, "total_forks": 0,
                  "total_watchers": 0, "total_releases": 0, "total_assets": 0,
                  "total_views": 0, "total_unique_views": 0,
                  "total_clones": 0, "total_unique_clones": 0}
        platform_totals = {k: 0 for k in
                           ("windows", "mac_intel", "mac_arm", "linux",
                            "android", "bsd", "other")}
        for collector in self.collectors.values():
            totals["total_downloads"] += collector.total_downloads
            totals["total_stars"] += collector.stars
            totals["total_forks"] += collector.forks
            totals["total_watchers"] += collector.watchers
            totals["total_releases"] += len(collector.releases)
            totals["total_assets"] += len(collector.assets)
            for key in platform_totals:
                platform_totals[key] += collector.platform_stats.get(key, 0)
            if collector.page_views:
                totals["total_views"] += collector.page_views.get("count", 0)
                totals["total_unique_views"] += collector.page_views.get("uniques", 0)
            if collector.clone_data:
                totals["total_clones"] += collector.clone_data.get("count", 0)
                totals["total_unique_clones"] += collector.clone_data.get("uniques", 0)
        totals["repos_analyzed"] = len(self.collectors)
        totals["platform_totals"] = platform_totals
        return totals


# ============================================================
# Worker-Thread
# ============================================================

class AnalysisWorker(QThread):
    progress = Signal(int, int)
    status = Signal(str)
    log = Signal(str)
    finished_ok = Signal(object, object)
    finished_err = Signal(str, str)
    cancelled = Signal()

    def __init__(self, config: Config):
        super().__init__()
        self.config = config
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def _check_cancel(self) -> bool:
        if self._cancelled:
            self.cancelled.emit()
            return True
        return False

    def run(self):
        try:
            self.status.emit(f"Lade Benutzer-Informationen für {self.config.owner}…")
            self.log.emit(f"👤 Benutzer: {self.config.owner}")
            multi = MultiRepoCollector(self.config)

            if self._check_cancel():
                return
            multi.fetch_user_info()
            if multi.rate_limited:
                self._emit_error("Rate-Limit erreicht beim Abrufen der Benutzer-Info.",
                                 "<b>Rate-Limit erreicht</b> beim Abrufen der Benutzer-Info.<br><br>"
                                 "Bitte einen GitHub-Token verwenden oder später erneut versuchen.")
                return
            self.log.emit(f"📊 Follower: {multi.followers_count:,} | "
                          f"Following: {multi.following_count:,}")

            if self.config.include_followers:
                self.status.emit("Lade Follower-Liste…")
                if self._check_cancel():
                    return
                multi.fetch_followers()
                if multi.rate_limited:
                    self._emit_error("Rate-Limit erreicht beim Abrufen der Follower.",
                                     "<b>Rate-Limit erreicht</b> beim Abrufen der Follower.<br><br>"
                                     "Bitte einen GitHub-Token verwenden.")
                    return
                self.log.emit(f"👥 {len(multi.followers)} Follower geladen")
                if self.config.followers_detail and multi.followers:
                    total_f = len(multi.followers)
                    self.status.emit(f"Reichere {total_f} Follower an…")
                    last_logged = {"i": 0}

                    def on_fp(current, total, login, success):
                        if current - last_logged["i"] >= 10 or current == total:
                            last_logged["i"] = current
                            self.log.emit(f"  … {current}/{total} Follower ({login})")

                    multi.enrich_followers(progress_cb=on_fp)
                    if multi.rate_limited:
                        self._emit_error(
                            f"Rate-Limit erreicht während der Follower-Anreicherung. "
                            f"Nur {len(multi.followers_detailed)} von {total_f} Followern geladen.",
                            f"<b>Rate-Limit erreicht</b> während der Follower-Anreicherung.<br><br>"
                            f"Nur <b>{len(multi.followers_detailed)} von {total_f}</b> "
                            f"Followern konnten geladen werden.")
                        return
                    self.log.emit(f"✅ {len(multi.followers_detailed)} Follower detailliert")

            self.status.emit("Lade Repository-Liste…")
            if self._check_cancel():
                return
            all_repos = multi.fetch_user_repositories()
            if multi.rate_limited:
                self._emit_error("Rate-Limit erreicht beim Abrufen der Repo-Liste.",
                                 "<b>Rate-Limit erreicht</b> beim Abrufen der Repository-Liste.<br><br>"
                                 "Bitte einen GitHub-Token verwenden.")
                return
            if not all_repos:
                self._emit_error(
                    f"Für '{self.config.owner}' wurden keine Repositories auf GitHub gefunden.",
                    f"Für den Benutzer <b>'{self.config.owner}'</b> wurden keine "
                    f"Repositories auf GitHub gefunden.<br><br>"
                    f"<b>Mögliche Ursachen:</b><br>"
                    f"&nbsp;&nbsp;• Der Benutzer hat keine öffentlichen Repositories<br>"
                    f"&nbsp;&nbsp;• Der Token hat keinen Zugriff auf private Repos<br>"
                    f"&nbsp;&nbsp;• Der Benutzername ist falsch geschrieben")
                return

            filtered = multi.filter_repositories(all_repos)
            total = len(filtered)
            total_all = len(all_repos)
            if total == 0:
                reasons = []
                if self.config.skip_archived:
                    reasons.append("Archivierte Repos sind ausgeschlossen (skip_archived = true)")
                if self.config.skip_forks:
                    reasons.append("Forks sind ausgeschlossen (skip_forks = true)")
                if self.config.skip_private:
                    reasons.append("Private Repos sind ausgeschlossen (skip_private = true)")
                if self.config.only_with_releases:
                    reasons.append("Nur Repos mit Releases (only_with_releases = true)")
                if self.config.repo_filter:
                    reasons.append(f"Regex-Filter aktiv: '{self.config.repo_filter}'")
                plain = (f"Für '{self.config.owner}' wurden {total_all} Repositories gefunden,\n"
                         f"aber ALLE durch die aktuellen Filter ausgeschlossen:\n\n"
                         + "\n".join(f"  • {r}" for r in reasons) +
                         "\n\nTipp: In 'github_stats_config.json' anpassen:\n"
                         "  • \"skip_archived\": false\n  • \"skip_forks\": false\n"
                         "  • \"only_with_releases\": false")
                html = (f"Für den Benutzer <b>'{self.config.owner}'</b> wurden "
                        f"<b>{total_all}</b> Repositories gefunden,<br>aber <b>keines</b> "
                        f"konnte analysiert werden.<br><br><b>Aktive Filter:</b><br>"
                        + "<br>".join(f"&nbsp;&nbsp;• {r}" for r in reasons) +
                        "<br><br><b>Tipp:</b> In <code>github_stats_config.json</code> "
                        "Filter anpassen.")
                self._emit_error(plain, html)
                return

            self.log.emit(f"📦 {total} von {total_all} Repos werden analysiert")
            self.progress.emit(0, total)
            for i, repo in enumerate(filtered, 1):
                if self._check_cancel():
                    return
                repo_name = repo["name"]
                multi.repo_metadata[repo_name] = repo
                self.status.emit(f"Analysiere {repo_name} ({i}/{total})…")
                self.progress.emit(i - 1, total)
                collector = GitHubStatsCollector(self.config, repo_name)
                collector.collect_all()
                if self.config.only_with_releases and not collector.has_releases:
                    self.log.emit(f"⏭️  {repo_name} (keine Releases)")
                    self.progress.emit(i, total)
                    continue
                multi.collectors[repo_name] = collector
                multi.repositories.append(repo_name)
                dl = collector.total_downloads
                if collector.rate_limited:
                    self.log.emit(f"⚠️  {repo_name} ({dl:,} Downloads, UNVOLLSTÄNDIG – Rate-Limit)")
                    multi.rate_limited = True
                elif dl > 0:
                    self.log.emit(f"✅ {repo_name} ({dl:,} Downloads)")
                else:
                    self.log.emit(f"✅ {repo_name}")
                self.progress.emit(i, total)

            self.status.emit("Erstelle Bericht…")
            self.log.emit("📝 Bericht wird erstellt…")
            if multi.rate_limited:
                self.log.emit("\n⚠️  ACHTUNG: Mindestens ein Repo war von Rate-Limit betroffen.")
                self.log.emit("   Die Zahlen können UNVOLLSTÄNDIG sein!")
                self.log.emit("   → Bitte GitHub-Token verwenden.")

            report = MultiRepoReportGenerator(multi)
            report.generate_report()
            self.status.emit("Fertig ✓")
            self.finished_ok.emit(multi, report.get_report_text())
        except Exception as e:
            import traceback
            logger.exception(f"Unerwarteter Fehler im AnalysisWorker: {e}")
            self._emit_error(
                f"Unerwarteter Fehler: {e}\n\n{traceback.format_exc()}",
                f"<b>Unerwarteter Fehler:</b><br><br><code>{e}</code><br><br>"
                f"Details siehe Logdatei.")

    def _emit_error(self, plain: str, html: str):
        for line in plain.split("\n"):
            self.log.emit(line)
        self.finished_err.emit(plain, html)


# ============================================================
# Fortschrittsanzeige
# ============================================================

class AnalysisProgressDialog(QDialog):
    def __init__(self, parent, config: Config):
        super().__init__(parent)
        self.config = config
        self.worker = None
        self.cancelled = False
        self.result_multi = None
        self.result_report_text = None
        self.error_message = None
        self.error_message_plain = None
        self.error_message_html = None

        self.setWindowTitle("GitHub-Analyse läuft…")
        self.setModal(True)
        self.setMinimumSize(750, 480)
        self.setStyleSheet("""
            QDialog { background-color: #000000; color: #FFFFFF; }
            QLabel { color: #FFFFFF; background-color: transparent; }
            QLabel#titleLabel { font-size: 20px; font-weight: bold; }
            QLabel#statusLabel { font-size: 15px; padding: 4px; }
            QProgressBar {
                border: 1px solid #333333; border-radius: 6px;
                text-align: center; background-color: #0A0A0A;
                color: #FFFFFF; min-height: 22px; font-weight: bold;
            }
            QProgressBar::chunk { background-color: #1565C0; border-radius: 5px; }
            QTextEdit {
                background-color: #000000; color: #FFFFFF;
                border: 1px solid #333333; border-radius: 4px;
                padding: 8px; font-family: 'Consolas', 'Courier New', monospace;
                font-size: 13px;
            }
            QPushButton {
                background-color: #C62828; color: #FFFFFF;
                border-radius: 8px; padding: 8px 20px;
                font-weight: bold; font-size: 14px;
                border: none; min-width: 140px; min-height: 36px;
            }
            QPushButton:hover { background-color: #8E0000; }
            QPushButton:disabled { background-color: #333333; color: #888888; }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        title = QLabel("📊 GitHub-Analyse läuft…")
        title.setObjectName("titleLabel")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)

        self.status_label = QLabel("Starte…")
        self.status_label.setObjectName("statusLabel")
        self.status_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.status_label)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        layout.addWidget(self.progress)

        self.log_edit = QTextEdit()
        self.log_edit.setReadOnly(True)
        layout.addWidget(self.log_edit, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.cancel_btn = QPushButton("Abbrechen")
        self.cancel_btn.clicked.connect(self._on_cancel)
        btn_row.addWidget(self.cancel_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        self.setWindowFlags(self.windowFlags() & ~Qt.WindowCloseButtonHint)

    def start(self, worker: AnalysisWorker):
        self.worker = worker
        worker.progress.connect(self._on_progress)
        worker.status.connect(self._on_status)
        worker.log.connect(self._on_log)
        worker.finished_ok.connect(self._on_finished_ok)
        worker.finished_err.connect(self._on_finished_err)
        worker.cancelled.connect(self._on_cancelled)
        worker.start()

    def _on_progress(self, current: int, total: int):
        self.progress.setValue(int(current / total * 100) if total > 0 else 0)

    def _on_status(self, text: str):
        self.status_label.setText(text)

    def _on_log(self, text: str):
        self.log_edit.append(text)
        sb = self.log_edit.verticalScrollBar()
        sb.setValue(sb.maximum())

    @safe_slot
    def _on_finished_ok(self, multi, report_text):
        self.result_multi = multi
        self.result_report_text = report_text
        self.progress.setValue(100)
        self.accept()

    @safe_slot
    def _on_finished_err(self, plain: str, html: str):
        self.error_message_plain = plain
        self.error_message_html = html
        self.error_message = html
        self.status_label.setText("❌ Fehler – Dialog wird geschlossen…")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setText("Bitte warten…")
        QTimer.singleShot(1200, self.reject)

    def _on_cancelled(self):
        self.cancelled = True
        self.reject()

    @safe_slot
    def _on_cancel(self, _checked=False):
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setText("Wird abgebrochen…")
        self._on_log("⏹️  Abbruch angefordert – warte auf aktuelles Repo…")
        if self.worker:
            self.worker.cancel()

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            event.ignore()
            self._on_cancel()
        else:
            event.accept()


# ============================================================
# BusyDialog
# ============================================================

class BusyDialog(QDialog):
    def __init__(self, parent, text: str = "Bitte warten…"):
        super().__init__(parent)
        self.setWindowTitle("Bitte warten…")
        self.setModal(True)
        self.setMinimumWidth(420)
        self.setStyleSheet("""
            QDialog { background-color: #000000; color: #FFFFFF; }
            QLabel { color: #FFFFFF; background-color: transparent; font-size: 15px; }
        """)
        self.setWindowFlags(Qt.Dialog | Qt.CustomizeWindowHint | Qt.WindowTitleHint)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 25, 30, 25)
        layout.setSpacing(15)

        self.icon_label = QLabel("⏳")
        self.icon_label.setAlignment(Qt.AlignCenter)
        self.icon_label.setStyleSheet("font-size: 42px; background: transparent;")
        layout.addWidget(self.icon_label)

        self.text_label = QLabel(text)
        self.text_label.setAlignment(Qt.AlignCenter)
        self.text_label.setWordWrap(True)
        layout.addWidget(self.text_label)

        self._dot_state = 0
        self._base_text = text
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._animate)
        self._timer.start(300)

    def _animate(self):
        self._dot_state = (self._dot_state + 1) % 4
        self.text_label.setText(self._base_text + "." * self._dot_state)

    def closeEvent(self, event):
        event.ignore()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            event.ignore()
        else:
            super().keyPressEvent(event)


def run_with_busy_dialog(parent, text: str, func):
    busy = BusyDialog(parent, text)
    busy.show()
    QApplication.processEvents()
    try:
        return func()
    finally:
        busy.accept()


# ============================================================
# Report Generator
# ============================================================

class MultiRepoReportGenerator:
    def __init__(self, multi_collector: MultiRepoCollector):
        self.multi = multi_collector
        self.lines = []

    def add_line(self, line: str = ""):
        self.lines.append(line)

    def add_section(self, title: str, char: str = "=", width: int = 80):
        self.lines.extend([char * width, title, char * width, ""])

    def generate_report(self):
        now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        config = self.multi.config
        self.add_section("📊 GitHub Multi-Repository Statistik")
        self.add_line(f"Benutzer:    {config.owner}")
        self.add_line(f"Erstellt:    {now}")
        self.add_line(f"Repos:       {len(self.multi.collectors)} analysiert")
        self.add_line("")
        self._add_followers_overview()
        self._add_overview()
        self._add_repo_ranking()
        self.add_section("📋 DETAILS PRO REPOSITORY", "=")
        self.add_line("")
        sorted_repos = sorted(self.multi.collectors.items(),
                              key=lambda x: x[1].total_downloads, reverse=True)
        for i, (repo_name, collector) in enumerate(sorted_repos, 1):
            self._add_repo_details(repo_name, collector, i)
        self.add_section("📈 Ende der Statistik")

    def _add_overview(self):
        self.add_section("🌍 GESAMTÜBERSICHT", "-")

        stats = self.multi.get_total_stats()

        self.add_line(f"{'Metrik':<30} {'Wert':>15}")
        self.add_line("-" * 47)
        self.add_line(f"{'Analysierte Repositories':<30} {stats['repos_analyzed']:>15,}")
        self.add_line(f"{'Gesamt Downloads':<30} {stats['total_downloads']:>15,}")
        self.add_line(f"{'Gesamt Releases':<30} {stats['total_releases']:>15,}")
        self.add_line(f"{'Gesamt Assets':<30} {stats['total_assets']:>15,}")
        self.add_line(f"{'Gesamt Stars':<30} {stats['total_stars']:>15,}")
        self.add_line(f"{'Gesamt Forks':<30} {stats['total_forks']:>15,}")
        self.add_line(f"{'Gesamt Watchers':<30} {stats['total_watchers']:>15,}")

        if self.multi.config.include_page_views and stats['total_views'] > 0:
            self.add_line(f"{'Seitenaufrufe (14 Tage)':<30} {stats['total_views']:>15,}")
            self.add_line(f"{'Einzigartige Besucher':<30} {stats['total_unique_views']:>15,}")

        if self.multi.config.include_clones and stats['total_clones'] > 0:
            self.add_line(f"{'Clones (14 Tage)':<30} {stats['total_clones']:>15,}")
            self.add_line(f"{'Einzigartige Cloner':<30} {stats['total_unique_clones']:>15,}")

        self.add_line("")

        platform = stats['platform_totals']
        total_platform = sum(platform.values())

        if total_platform > 0:
            self.add_line("💻 Plattform-Verteilung (Gesamt):")
            self.add_line(f"{'Plattform':<25} {'Downloads':>12} {'Anteil':>8}")
            self.add_line("-" * 47)

            labels = {
                "windows": "Windows",
                "mac_intel": "macOS Intel",
                "mac_arm": "macOS Apple Silicon",
                "linux": "Linux",
                "android": "Android",
                "bsd": "BSD",
                "other": "Sonstige"
            }
            for key, label in labels.items():
                count = platform.get(key, 0)
                pct = (count / total_platform * 100) if total_platform > 0 else 0
                self.add_line(f"{label:<25} {count:>12,} {pct:>7.1f}%")

            self.add_line("")

    def _add_repo_ranking(self):
        self.add_section("🏆 REPOSITORY-RANKING (nach Downloads)", "-")

        sorted_repos = sorted(
            self.multi.collectors.items(),
            key=lambda x: x[1].total_downloads,
            reverse=True
        )

        self.add_line(f"{'#':<4} {'Repository':<30} {'Downloads':>12} {'Stars':>8} {'Releases':>9}")
        self.add_line("-" * 66)

        for i, (repo_name, collector) in enumerate(sorted_repos[:30], 1):
            self.add_line(
                f"{i:<4} {repo_name[:30]:<30} "
                f"{collector.total_downloads:>12,} "
                f"{collector.stars:>8,} "
                f"{len(collector.releases):>9}"
            )

        if len(sorted_repos) > 30:
            self.add_line(f"... und {len(sorted_repos) - 30} weitere Repositories")

        self.add_line("")
        self._add_language_distribution()

    def _add_language_distribution(self):
        languages = {}
        for repo_name, collector in self.multi.collectors.items():
            lang = collector.language or "Unbekannt"
            if lang not in languages:
                languages[lang] = {"count": 0, "downloads": 0, "stars": 0}
            languages[lang]["count"] += 1
            languages[lang]["downloads"] += collector.total_downloads
            languages[lang]["stars"] += collector.stars

        if not languages:
            return

        self.add_section("💻 SPRACH-VERTEILUNG", "-")
        self.add_line(f"{'Sprache':<20} {'Repos':>8} {'Downloads':>12} {'Stars':>8}")
        self.add_line("-" * 52)

        sorted_langs = sorted(
            languages.items(),
            key=lambda x: x[1]["downloads"],
            reverse=True
        )
        for lang, data in sorted_langs:
            self.add_line(
                f"{lang[:20]:<20} {data['count']:>8} "
                f"{data['downloads']:>12,} {data['stars']:>8,}"
            )
        self.add_line("")

    def _add_repo_details(self, repo_name: str, collector: GitHubStatsCollector, index: int):
        separator = f"═══ [{index}] {repo_name} ═══"
        self.add_line(separator)
        self.add_line("")

        if collector.description:
            self.add_line(f"📝 {collector.description[:100]}")
            self.add_line("")

        self.add_line(f"🔗 URL:        {collector.html_url}")
        if collector.language:
            self.add_line(f"💻 Sprache:    {collector.language}")
        self.add_line(f"⭐ Stars:      {collector.stars:,}")
        self.add_line(f"🍴 Forks:      {collector.forks:,}")
        self.add_line(f"👁️  Watchers:   {collector.watchers:,}")
        self.add_line(f"📦 Releases:   {len(collector.releases)}")
        self.add_line(f"📥 Downloads:  {collector.total_downloads:,}")
        self.add_line("")

        if collector.releases:
            self._add_repo_releases(collector)
        else:
            self.add_line("⚠️  Keine Releases vorhanden.")
            self.add_line("")

        if collector.total_downloads > 0:
            self._add_repo_platforms(collector)

        if collector.assets:
            self._add_repo_top_assets(collector)

        if collector.page_views:
            self._add_repo_page_views(collector)

        if collector.clone_data:
            self._add_repo_clones(collector)

        if collector.traffic_data:
            self._add_repo_traffic(collector)

        if collector.contributors:
            self._add_repo_contributors(collector)

        self.add_line("")

    def _add_repo_releases(self, collector: GitHubStatsCollector):
        self.add_line("  📦 Release-Details:")
        now = datetime.now(timezone.utc)

        for release in collector.releases[:10]:
            release_name = release.get("name") or release["tag_name"]
            tag_name = release["tag_name"]
            published = release.get("published_at", "")
            release_total = 0

            for asset in release.get("assets", []):
                release_total += asset["download_count"]

            release_date = parse_iso_safe(published)
            if release_date:
                age_days = max((now - release_date).days, 1)
            else:
                age_days = 1

            dl_per_day = release_total / age_days
            date_short = published[:10] if published else "?"

            self.add_line(f"    • {release_name[:40]:<40} ({tag_name})")
            self.add_line(f"      Datum: {date_short}  |  Downloads: {release_total:,}  |  {dl_per_day:.2f}/Tag")

            if release.get("assets"):
                top_assets = sorted(
                    release["assets"],
                    key=lambda a: a["download_count"],
                    reverse=True
                )[:3]
                for asset in top_assets:
                    self.add_line(
                        f"        - {asset['download_count']:>8,}  {asset['name']}"
                    )

        if len(collector.releases) > 10:
            self.add_line(f"    ... und {len(collector.releases) - 10} weitere Releases")

        self.add_line("")

    def _add_repo_platforms(self, collector: GitHubStatsCollector):
        stats = collector.platform_stats
        total = sum(stats.values())

        if total == 0:
            return

        self.add_line("  💻 Plattform-Verteilung:")
        labels = {
            "windows": "Windows",
            "mac_intel": "macOS Intel",
            "mac_arm": "macOS ARM",
            "linux": "Linux",
            "android": "Android",
            "bsd": "BSD",
            "other": "Sonstige"
        }
        for key, label in labels.items():
            count = stats.get(key, 0)
            if count > 0:
                pct = (count / total * 100)
                bar = "█" * int(pct / 5)
                self.add_line(f"    {label:<15} {count:>8,}  {pct:>5.1f}%  {bar}")
        self.add_line("")

    def _add_repo_top_assets(self, collector: GitHubStatsCollector):
        self.add_line("  🏆 Top Assets:")
        for count, name in collector.assets[:5]:
            self.add_line(f"    {count:>8,}  {name}")
        self.add_line("")

    def _add_repo_page_views(self, collector: GitHubStatsCollector):
        views = collector.page_views
        self.add_line(f"  👁️  Seitenaufrufe (14 Tage): {views['count']:,} "
                      f"(unique: {views['uniques']:,})")

        if views.get("views"):
            recent = views["views"][-7:]
            self.add_line("    Letzte Tage:")
            for day in recent:
                date = day["timestamp"][:10]
                bar = "█" * min(day["count"] // 5, 40)
                self.add_line(f"      {date}  {day['count']:>5}  {bar}")
        self.add_line("")

    def _add_repo_clones(self, collector: GitHubStatsCollector):
        clones = collector.clone_data
        self.add_line(f"  📦 Clones (14 Tage): {clones['count']:,} "
                      f"(unique: {clones['uniques']:,})")
        self.add_line("")

    def _add_repo_traffic(self, collector: GitHubStatsCollector):
        if not collector.traffic_data:
            return
        self.add_line("  🔗 Top Referrer:")
        for ref in collector.traffic_data[:5]:
            name = ref["referrer"] or "Direkt"
            self.add_line(
                f"    {name[:35]:<35} {ref['count']:>6} views"
            )
        self.add_line("")

    def _add_repo_contributors(self, collector: GitHubStatsCollector):
        self.add_line(f"  👥 Contributors ({len(collector.contributors)}):")
        for contrib in collector.contributors[:5]:
            name = contrib.get("login", "?")
            commits = contrib.get("contributions", 0)
            self.add_line(f"    {name[:30]:<30} {commits:>5} commits")
        if len(collector.contributors) > 5:
            self.add_line(f"    ... und {len(collector.contributors) - 5} weitere")
        self.add_line("")

    def _add_followers_overview(self):
        multi = self.multi
        config = multi.config

        if not config.include_followers:
            return

        self.add_section("👥 FOLLOWER-ANALYSE", "-")

        followers_count = multi.followers_count or len(multi.followers)
        following_count = multi.following_count

        ratio = (followers_count / following_count) if following_count > 0 else 0

        self.add_line(f"{'Metrik':<30} {'Wert':>15}")
        self.add_line("-" * 47)
        self.add_line(f"{'Follower':<30} {followers_count:>15,}")
        self.add_line(f"{'Following':<30} {following_count:>15,}")
        self.add_line(f"{'Follower/Following-Ratio':<30} {ratio:>15.2f}")
        self.add_line("")

        if not multi.followers_detailed:
            if multi.followers:
                self.add_line("Basis-Follower-Liste (ohne Detail-Infos):")
                self.add_line(f"  (Detail-Abfrage war "
                              f"{'aktiviert, aber fehlgeschlagen' if config.followers_detail else 'deaktiviert'})")
                self.add_line("")
                for f in multi.followers[:20]:
                    self.add_line(f"  • {f.get('login', '?')}")
                if len(multi.followers) > 20:
                    self.add_line(f"  ... und {len(multi.followers) - 20} weitere")
                self.add_line("")
            return

        detailed = multi.followers_detailed
        self._add_followers_by_location(detailed)
        self._add_followers_by_company(detailed)
        self._add_top_followers(detailed)
        self._add_followers_by_account_age(detailed)
        self._add_followers_list(detailed)

    def _add_followers_by_location(self, detailed):
        self.add_line("🌍 Follower nach Ort (Freitext-Feld):")

        locations = {}
        without_location = 0

        for f in detailed:
            loc = f["location"]
            if not loc:
                without_location += 1
                continue
            normalized = loc.split(",")[0].strip().title()
            locations[normalized] = locations.get(normalized, 0) + 1

        if not locations:
            self.add_line("  Keine Ortsangaben vorhanden.")
            self.add_line("")
            return

        sorted_locs = sorted(locations.items(), key=lambda x: x[1], reverse=True)

        self.add_line(f"  {'Ort':<35} {'Anzahl':>8}")
        self.add_line("  " + "-" * 45)
        for loc, count in sorted_locs[:20]:
            bar = "█" * min(count, 30)
            self.add_line(f"  {loc[:35]:<35} {count:>8}  {bar}")

        if len(sorted_locs) > 20:
            self.add_line(f"  ... und {len(sorted_locs) - 20} weitere Orte")

        if without_location > 0:
            self.add_line(f"  (ohne Ortsangabe: {without_location})")
        self.add_line("")

        self.add_line("  ℹ️  Hinweis: location ist ein Freitext-Feld und "
                      "daher ungenau/nicht standardisiert.")
        self.add_line("")

    def _add_followers_by_company(self, detailed):
        companies = {}
        for f in detailed:
            comp = f["company"]
            if not comp:
                continue
            normalized = comp.lstrip("@").strip()
            companies[normalized] = companies.get(normalized, 0) + 1

        if not companies:
            return

        self.add_line("🏢 Top-Unternehmen/Organisationen:")
        sorted_companies = sorted(companies.items(),
                                  key=lambda x: x[1], reverse=True)

        for comp, count in sorted_companies[:15]:
            self.add_line(f"  {comp[:40]:<40} {count:>5}")
        self.add_line("")

    def _add_top_followers(self, detailed):
        if not detailed:
            return

        self.add_line("⭐ Top-Follower (nach eigenen Followern):")
        self.add_line(f"  {'#':<4} {'Login':<25} {'Follower':>10} {'Repos':>7} {'Ort'}")
        self.add_line("  " + "-" * 75)

        sorted_followers = sorted(detailed,
                                  key=lambda x: x["followers"],
                                  reverse=True)

        for i, f in enumerate(sorted_followers[:20], 1):
            login = f["login"][:25]
            followers = f["followers"]
            repos = f["public_repos"]
            loc = f["location"][:25] if f["location"] else "—"
            self.add_line(
                f"  {i:<4} {login:<25} {followers:>10,} {repos:>7} {loc}"
            )
        self.add_line("")

    def _add_followers_by_account_age(self, detailed):
        if not detailed:
            return

        now = datetime.now(timezone.utc)
        buckets = {
            "< 1 Jahr": 0,
            "1-3 Jahre": 0,
            "3-5 Jahre": 0,
            "5-10 Jahre": 0,
            "> 10 Jahre": 0,
            "Unbekannt": 0,
        }

        for f in detailed:
            created = f.get("created_at", "")
            if not created:
                buckets["Unbekannt"] += 1
                continue
            created_dt = parse_iso_safe(created)
            if created_dt is None:
                buckets["Unbekannt"] += 1
                continue

            age_days = (now - created_dt).days
            age_years = age_days / 365.25

            if age_years < 1:
                buckets["< 1 Jahr"] += 1
            elif age_years < 3:
                buckets["1-3 Jahre"] += 1
            elif age_years < 5:
                buckets["3-5 Jahre"] += 1
            elif age_years < 10:
                buckets["5-10 Jahre"] += 1
            else:
                buckets["> 10 Jahre"] += 1

        total = sum(buckets.values())
        if total == 0:
            return

        self.add_line("📅 Follower nach Account-Alter:")
        for bucket, count in buckets.items():
            if count == 0:
                continue
            pct = (count / total * 100)
            bar = "█" * int(pct / 3)
            self.add_line(f"  {bucket:<15} {count:>5}  {pct:>5.1f}%  {bar}")
        self.add_line("")

        # ===== Bonus: Jüngste und älteste Follower =====
        with_date = [
            (f, parse_iso_safe(f.get("created_at", "")))
            for f in detailed
        ]
        with_date = [(f, dt) for f, dt in with_date if dt is not None]

        if with_date:
            with_date.sort(key=lambda x: x[1])
            self.add_line("📅 Jüngste Follower-Accounts:")
            for f, dt in with_date[:5]:
                age_days = (now - dt).days
                self.add_line(
                    f"  {f['login'][:30]:<30} seit {dt.strftime('%Y-%m-%d')} "
                    f"({age_days} Tage)"
                )
            self.add_line("")

    def _add_followers_list(self, detailed):
        if not detailed:
            return

        self.add_line(f"📋 Alle Follower ({len(detailed)}):")
        self.add_line(
            f"  {'Login':<25} {'Name':<25} {'Ort':<20} {'Followers':>9}"
        )
        self.add_line("  " + "-" * 82)

        for f in sorted(detailed, key=lambda x: x["login"].lower()):
            login = f["login"][:25]
            name = (f["name"] or "—")[:25]
            loc = (f["location"] or "—")[:20]
            followers = f["followers"]
            self.add_line(
                f"  {login:<25} {name:<25} {loc:<20} {followers:>9,}"
            )
        self.add_line("")

    def get_report_text(self) -> str:
        return "\n".join(self.lines)

    def save(self, output_file: str) -> Path:
        outfile = Path(output_file)
        with open(outfile, "w", encoding="utf-8") as f:
            f.write(self.get_report_text())
        return outfile


# ============================================================
# Dialog-Wrapper
# ============================================================

def ask_save_location(config) -> Optional[Path]:
    raw = Path(config.output_file)
    if raw.is_absolute():
        return raw.parent

    statistics_dir = APP_PATHS["statistics"]
    downloads_dir = get_downloads_dir()

    if config.save_location in ("statistics", "script"):
        return statistics_dir
    if config.save_location == "downloads":
        return downloads_dir
    if not config.show_dialog:
        return statistics_dir

    info_html = (
        "<div style='text-align:left; font-size:14px; line-height:1.5;'>"
        "<p style='margin-bottom:12px;'>Wählen Sie den Speicherort für den Bericht:</p>"
        f"<div style='margin-bottom:12px;'><b>📊 Statistik-Ordner</b> (empfohlen)<br>"
        f"<span style='color:#4FC3F7; font-family:monospace;'>{statistics_dir}</span></div>"
        f"<div style='margin-bottom:12px;'><b>⬇ Downloads-Ordner</b><br>"
        f"<span style='color:#4FC3F7; font-family:monospace;'>{downloads_dir}</span></div>"
        "<hr style='border:none; border-top:1px solid #333; margin:10px 0;'>"
        f"<div style='color:#B0B0B0; font-size:12px;'><b>Dateiname</b>: "
        f"<code>{raw.name}</code><br><b>Tipp</b>: Einmal wählen und merken – "
        f"jederzeit änderbar in <code>settings/github_stats_config.json</code>."
        "</div></div>")

    dialog_ref = [None]
    def _on_info_clicked():
        show_info_dialog(dialog_ref[0], None)

    dialog = myUniversalDialog(
        None, "Speicherort wählen", info_html,
        buttons=add_info_button([
            ("Statistik-Ordner", "primary", "statistics"),
            ("Downloads-Ordner", "success", "downloads"),
            ("Abbrechen", "danger", "cancel"),
        ]),
        icon_type="", text_alignment=Qt.AlignLeft,
        input_fields=[{
            "type": "combobox", "name": "remember",
            "label": "Für zukünftige Starts merken?",
            "items": ["Nein, jedes Mal fragen", "Ja, Auswahl merken"],
            "default": "Ja, Auswahl merken",
        }],
        default_button="statistics",
        action_callbacks={"info": _on_info_clicked},
    )
    dialog_ref[0] = dialog
    dialog.exec()

    result = dialog.result_value
    if result in ("cancel", None):
        return None

    remember = (dialog.get_input_value("remember") or "").startswith("Ja")
    target = downloads_dir if result == "downloads" else statistics_dir
    chosen = "downloads" if result == "downloads" else "statistics"
    if remember:
        config.save_location = chosen
        config.save_to_file()
    return target


def ask_username_dialog(parent=None, initial: str = "",
                        title: str = "GitHub-Benutzer",
                        message: str = "Bitte GitHub-Benutzernamen eingeben:",
                        config: "Config" = None) -> Optional[str]:
    info_html = (
        "<div style='text-align:left; font-size:14px; line-height:1.6;'>"
        f"<p>{message}</p><p style='color:#B0B0B0; font-size:12px;'>"
        "Der Name wird <b>live gegen GitHub geprüft</b>.<br>"
        "Bitte vollständig eingeben, nicht nur einzelne Buchstaben.<br>"
        "Beispiel: <code>BinhDiez</code></p></div>")

    while True:
        # Info-Callback (late-binding auf 'dialog')
        def _on_info_clicked():
            show_info_dialog(dialog, None)

        dialog = myUniversalDialog(
            parent, title, info_html,
            buttons=add_help_buttons([
                ("OK", "primary", "accept"),
                ("Abbrechen", "danger", "cancel"),
            ]),
            icon_type="", text_alignment=Qt.AlignLeft,
            input_fields=[{
                "type": "text", "name": "username",
                "label": "GitHub-Benutzername:",
                "default": initial, "placeholder": "z.B. BinhDiez",
            }],
            default_button="accept",
            action_callbacks={"info": _on_info_clicked},
        )
        dialog.exec()
        result = dialog.result_value

        if result == "settings":
            if config is not None:
                if show_settings_dialog(parent, config):
                    show_confirm_dialog(parent, "Einstellungen gespeichert",
                                        "Die Einstellungen wurden gespeichert.",
                                        config=None)
            continue

        if result != "accept":
            return None

        val = (dialog.get_input_value("username") or "").strip()
        if len(val) < 2:
            show_error_dialog(parent, "Ungültiger Benutzername",
                              f"Der eingegebene Name <b>'{val}'</b> ist zu kurz.<br><br>"
                              "GitHub-Benutzernamen haben mindestens 2 Zeichen.")
            initial = val
            continue
        if not re.match(r'^[A-Za-z0-9\-]+$', val):
            show_error_dialog(parent, "Ungültiger Benutzername",
                              f"Der Name <b>'{val}'</b> enthält ungültige Zeichen.<br><br>"
                              "GitHub-Benutzernamen dürfen nur Buchstaben, Zahlen und "
                              "Bindestriche enthalten.")
            initial = val
            continue

        exists, api_error = run_with_busy_dialog(
            parent, f"Prüfe Benutzer '{val}' bei GitHub",
            lambda v=val: check_github_user_exists(v))
        if api_error:
            if not show_confirm_dialog(
                    parent, "GitHub nicht erreichbar",
                    f"Der Benutzer <b>'{val}'</b> konnte nicht live geprüft werden "
                    f"({api_error}).<br><br>Möchten Sie trotzdem fortfahren?",
                    config=config):
                initial = val
                continue
        elif not exists:
            show_error_dialog(parent, "Benutzer nicht gefunden",
                              f"Der GitHub-Benutzer <b>'{val}'</b> existiert nicht.<br><br>"
                              "Bitte prüfen Sie die Schreibweise.")
            initial = val
            continue
        return val


def ask_user_selection(parent=None, users: Optional[List[str]] = None,
                       preselect: str = "", config: "Config" = None) -> Optional[str]:
    users = list(users or [])
    items = users + ["➕ Anderen Benutzer eingeben…"]
    default = preselect if preselect in users else items[0]

    while True:
        def _on_info_clicked():
            show_info_dialog(dialog, None)

        dialog = myUniversalDialog(
            parent, "Benutzer auswählen",
            f"Es sind <b>{len(users)}</b> Benutzer gespeichert.<br>"
            "Bitte wählen Sie den gewünschten Benutzer:",
            buttons=add_help_buttons([
                ("OK", "primary", "accept"),
                ("Abbrechen", "danger", "cancel"),
            ]),
            icon_type="", text_alignment=Qt.AlignLeft,
            input_fields=[{
                "type": "combobox", "name": "user",
                "label": "Benutzer:", "items": items, "default": default,
            }],
            default_button="accept",
            action_callbacks={"info": _on_info_clicked},
        )
        dialog.exec()
        result = dialog.result_value

        if result == "settings":
            if config is not None:
                if show_settings_dialog(parent, config):
                    show_confirm_dialog(parent, "Einstellungen gespeichert",
                                        "Die Einstellungen wurden gespeichert.",
                                        config=None)
            continue

        if result != "accept":
            return None

        selected = dialog.get_input_value("user") or ""
        if selected == "➕ Anderen Benutzer eingeben…":
            return ask_username_dialog(
                parent, "", "Neuen Benutzer hinzufügen",
                "Bitte neuen GitHub-Benutzernamen eingeben:")
        return selected


def ask_token_dialog(parent=None, rate_limit_warning: bool = False,
                     initial_token: str = "", existing_token_valid: bool = False,
                     existing_token_user: str = "") -> Optional[str]:

    warning_block = ""
    if rate_limit_warning:
        warning_block = (
            "<div style='background-color:#3A1F00; border-left:4px solid #FF9800; "
            "padding:10px; margin-bottom:12px; border-radius:4px;'>"
            "<b style='color:#FFB74D;'>⚠️ Rate-Limit erreicht!</b><br>"
            "<span style='color:#FFFFFF; font-size:13px;'>Ohne gültigen Token wird "
            "die Analyse <b>fehlschlagen</b>.</span></div>")

    if existing_token_valid:
        status_block = (
            "<div style='background-color:#0D2C0D; border-left:4px solid #4CAF50; "
            "padding:10px; margin-bottom:12px; border-radius:4px;'>"
            "<b style='color:#81C784;'>✅ Gültiger Token vorhanden</b><br>"
            f"<span style='color:#FFFFFF; font-size:13px;'>Gespeichert für Benutzer "
            f"<b>{existing_token_user}</b>.<br>Du kannst ihn behalten oder einen "
            f"neuen eingeben.</span></div>")
    else:
        status_block = ("<p>Ohne Token erlaubt GitHub nur <b>60 Anfragen/Stunde</b>.<br>"
                        "Mit Token sind es <b>5.000 Anfragen/Stunde</b>.</p>")

    info_html = (
        "<div style='text-align:left; font-size:14px; line-height:1.6;'>"
        + warning_block + status_block +
        "<p>Token erstellen/verwalten:<br>"
        "<a href='https://github.com/settings/tokens' style='color:#4FC3F7;'>"
        "https://github.com/settings/tokens</a><br>"
        "<small>(Scope: <code>public_repo</code>, oder <code>repo</code> für private "
        "Repos)</small></p><p style='color:#B0B0B0; font-size:12px;'>"
        "Der Token wird lokal in <code>github_tokens.json</code> gespeichert "
        "(Klartext!) und automatisch gelöscht, wenn er ungültig wird.</p></div>")

    # Info-Callback mit late-binding
    dialog_ref = [None]
    def _on_info_clicked():
        show_info_dialog(dialog_ref[0], None)

    if existing_token_valid and not rate_limit_warning:
        buttons = add_info_button([
            ("Behalten & fortfahren", "success", "keep_token"),
            ("Neuen Token eingeben", "primary", "accept"),
            ("Token löschen", "danger", "delete_token"),
            ("Abbrechen", "danger", "cancel"),
        ])
        icon, default_btn = "success", "keep_token"
    elif rate_limit_warning:
        buttons = add_info_button([
            ("Token eingeben", "success", "accept"),
            ("Trotzdem ohne Token", "danger", "no_token"),
            ("Abbrechen", "danger", "cancel"),
        ])
        icon, default_btn = "warning", "accept"
    else:
        buttons = add_info_button([
            ("Token eingeben", "success", "accept"),
            ("Ohne Token fortfahren", "warning", "no_token"),
            ("Abbrechen", "danger", "cancel"),
        ])
        icon, default_btn = "info", "accept"

    def _on_token_field_changed(text: str):
        if not hasattr(_on_token_field_changed, "_btn"):
            return
        btn = _on_token_field_changed._btn
        new_text = ("Behalten & fortfahren" if text.strip()
                    else "Ohne Token fortfahren")
        if btn.text() != new_text:
            btn.setText(new_text)
            fm = QFontMetrics(btn.font())
            btn.setFixedWidth(max(180, fm.horizontalAdvance(new_text) + 40))

    use_callbacks = existing_token_valid and not rate_limit_warning
    field_callbacks = {"token": _on_token_field_changed} if use_callbacks else None

    dialog = myUniversalDialog(
        parent, "GitHub Token", info_html, buttons=buttons, icon_type=icon,
        text_alignment=Qt.AlignLeft,
        input_fields=[{
            "type": "text", "name": "token",
            "label": "GitHub Token:",
            "default": initial_token,
            "placeholder": "ghp_… (leer lassen = ohne Token)",
        }],
        default_button=default_btn,
        field_changed_callbacks=field_callbacks,
        action_callbacks={"info": _on_info_clicked},
    )
    dialog_ref[0] = dialog

    if use_callbacks:
        for btn in dialog.button_widgets:
            if btn.property("action") == "keep_token":
                _on_token_field_changed._btn = btn
                _on_token_field_changed(initial_token)
                break

    dialog.exec()

    rv = dialog.result_value
    if rv == "cancel":
        return None
    if rv in ("no_token", "keep_token"):
        return initial_token
    if rv == "delete_token":
        return "__DELETE__"
    return (dialog.get_input_value("token") or "").strip()


def show_error_dialog(parent, title: str, message: str,
                      config: "Config" = None, show_settings: bool = True):
    buttons = [("OK", "primary", "accept")]
    if show_settings and config is not None:
        buttons = add_settings_button(buttons)
    while True:
        dialog = myUniversalDialog(parent, title, message, buttons=buttons,
                                   icon_type="error", text_alignment=Qt.AlignLeft)
        dialog.exec()
        if dialog.result_value == "settings":
            if config is None:
                continue
            if not show_settings_dialog(parent, config):
                continue
            if show_confirm_dialog(
                    parent, "Einstellungen geändert",
                    "Die Einstellungen wurden gespeichert.<br><br>"
                    "Möchtest du die Analyse jetzt <b>mit den neuen Einstellungen "
                    "erneut starten</b>?"):
                return True
            continue
        break
    return False


def show_confirm_dialog(parent, title: str, message: str,
                        config: "Config" = None) -> bool:
    buttons = [("Ja", "success", "yes"), ("Nein, neu eingeben", "warning", "no")]
    if config is not None:
        buttons = add_settings_button(buttons)
    while True:
        dialog = myUniversalDialog(parent, title, message, buttons=buttons,
                                   icon_type="", text_alignment=Qt.AlignLeft,
                                   default_button="yes")
        dialog.exec()
        if dialog.result_value == "settings":
            if config is None:
                continue
            if not show_settings_dialog(parent, config):
                continue
            continue
        return dialog.result_value == "yes"


_RELEASE_INFO_CACHE = None   # wird in main() gesetzt


def show_info_dialog(parent, release_info: Optional[dict] = None):
    """
    Info-Dialog mit vollständiger Lizenz-Übersicht.
    Nutzt automatisch den Release-Cache aus main(), wenn kein
    release_info übergeben wurde (z. B. aus einem Startup-Dialog).
    """
    if release_info is None:
        release_info = _RELEASE_INFO_CACHE

    update_block = ""
    if release_info and release_info.get("is_newer"):
        new_tag = release_info["tag"]
        new_url = release_info["url"]
        published = release_info.get("published_at", "")[:10]
        update_block = (
            "<div style='background-color:#1A3A1A; border-left:4px solid #4CAF50; "
            "padding:12px; margin:12px 0; border-radius:4px;'>"
            "<b style='color:#81C784;'>🎉 Neues Release verfügbar!</b><br>"
            f"<span style='color:#FFFFFF; font-size:13px;'>Version <b>{new_tag}</b> "
            f"ist seit {published} verfügbar.<br>"
            f"<a href='{new_url}' style='color:#4FC3F7;'>→ Zum Release auf GitHub</a>"
            f"</span></div>")

    # ---- Lizenz-Block ----
    license_block = (
        "<div style='background-color:#0D1A26; border-left:4px solid #4FC3F7; "
        "padding:12px; margin:12px 0; border-radius:4px; font-size:12px;'>"
        "<b style='color:#4FC3F7;'>📚 Verwendete Bibliotheken und Lizenzen</b>"
        "<table style='width:100%; border-collapse:collapse; margin-top:8px;' cellpadding='4'>"
        "<tr style='border-bottom:1px solid #333;'>"
        "<th style='text-align:left; color:#B0B0B0; font-weight:normal; padding-bottom:4px;'>Bibliothek</th>"
        "<th style='text-align:left; color:#B0B0B0; font-weight:normal; padding-bottom:4px;'>Zweck</th>"
        "<th style='text-align:left; color:#B0B0B0; font-weight:normal; padding-bottom:4px;'>Lizenz</th>"
        "</tr>"
        "<tr><td style='padding:3px 0;'><b>PySide6 / Qt</b></td>"
        "<td style='padding:3px 0;'>GUI-Framework (Qt for Python)</td>"
        "<td style='padding:3px 0; color:#4FC3F7;'>LGPLv3</td></tr>"
        "<tr><td style='padding:3px 0;'><b>requests</b></td>"
        "<td style='padding:3px 0;'>HTTP-Client</td>"
        "<td style='padding:3px 0; color:#4FC3F7;'>Apache 2.0</td></tr>"
        "<tr><td style='padding:3px 0;'><b>platformdirs</b></td>"
        "<td style='padding:3px 0;'>Plattform-Pfade</td>"
        "<td style='padding:3px 0; color:#4FC3F7;'>MIT</td></tr>"
        "</table>"
        "<p style='margin-top:10px; color:#B0B0B0; font-size:11px;'>"
        "Vollständige Lizenztexte liegen im Ordner "
        "<code style='color:#4FC3F7;'>licenses/</code>:<br>"
        "&nbsp;&nbsp;• <code>LICENSE</code> – MIT-Lizenz dieses Projekts<br>"
        "&nbsp;&nbsp;• <code>LGPL-3.0.txt</code> – LGPLv3 (PySide6/Qt)<br>"
        "&nbsp;&nbsp;• <code>Apache-2.0.txt</code> – Apache 2.0 (requests)<br>"
        "&nbsp;&nbsp;• <code>THIRD_PARTY_NOTICES.md</code> – Übersicht aller Drittanbieter<br><br>"
        "<i>PySide6 wird dynamisch zur Laufzeit geladen (LGPLv3-konform). "
        "Der Quellcode ist öffentlich auf "
        "<a href='https://code.qt.io/cgit/pyside/pyside-setup.git/' "
        "style='color:#4FC3F7;'>code.qt.io</a> verfügbar.</i>"
        "</p></div>")

    info_html = (
        "<div style='text-align:left; font-size:14px; line-height:1.7;'>"
        f"<p style='font-size:18px;'><b>{APP_NAME}</b> "
        f"<span style='color:#4FC3F7;'>v{APP_VERSION}</span></p>"
        "<p>GitHub Multi-Repository Statistik-Collector<br>"
        "Analysiert Repositories, Releases, Downloads, Follower und mehr.</p>"
        "<hr style='border:none; border-top:1px solid #333; margin:12px 0;'>"
        f"<p><b>Autor:</b> {APP_AUTHOR}<br><b>Lizenz:</b> {APP_LICENSE}<br>"
        f"<b>Projekt:</b> <a href='{APP_GITHUB_URL}' style='color:#4FC3F7;'>"
        f"{APP_GITHUB_URL}</a></p>"
        "<p style='color:#B0B0B0; font-size:12px;'>Bugs & Feature-Wünsche bitte "
        "als Issue auf GitHub melden.<br>Pull Requests sind willkommen.</p>"
        + update_block + license_block +
        "</div>")

    buttons = [
        ("OK", "primary", "accept"),
        ("Lizenzen öffnen", "primary", "open_licenses"),
    ]

    dialog = myUniversalDialog(parent, f"Über {APP_NAME}", info_html,
                               buttons=buttons,
                               icon_type="", text_alignment=Qt.AlignLeft)
    dialog.exec()

    # "Lizenzen öffnen"-Button
    if dialog.result_value == "open_licenses":
        licenses_dir = APP_PATHS.get("licenses")
        if licenses_dir is None:
            # Fallback, falls get_app_paths noch nicht angepasst
            bundle = Path(getattr(sys, "_MEIPASS", APP_PATHS["base"])) \
                     if APP_PATHS.get("is_frozen") else APP_PATHS["base"]
            licenses_dir = bundle / "licenses"

        if licenses_dir.exists():
            try:
                open_directory(licenses_dir)
            except Exception as e:
                print(f"⚠️  Lizenzen-Ordner konnte nicht geöffnet werden: {e}")
        else:
            print(f"⚠️  Lizenzen-Ordner nicht gefunden: {licenses_dir}")


def show_settings_dialog(parent, config: Config) -> bool:
    def _bool(v): return "Ja" if v else "Nein"
    info_html = (
        "<div style='text-align:left; font-size:14px; line-height:1.6;'>"
        "<p>Hier kannst du alle Einstellungen anpassen.</p>"
        "<p style='color:#81C784;'>Die Werte werden <b>sofort</b> in "
        "<code>github_stats_config.json</code> gespeichert.</p>"
        "<p style='color:#FFB74D;'>Nach dem Speichern läuft die Analyse automatisch "
        "neu, damit die geänderten Filter greifen.</p></div>")

    dialog = myUniversalDialog(
        parent, "Einstellungen", info_html,
        buttons=[("Speichern", "success", "accept"),
                 ("Abbrechen", "danger", "cancel")],
        icon_type="", text_alignment=Qt.AlignLeft,
        input_fields=[
            {"type": "combobox", "name": "save_location",
             "label": "Speicherort für Berichte:",
             "items": ["Statistik-Ordner (empfohlen)", "Downloads-Ordner",
                       "Jedes Mal fragen"],
             "default": {"statistics": "Statistik-Ordner (empfohlen)",
                         "downloads": "Downloads-Ordner",
                         "": "Jedes Mal fragen"}.get(
                             config.save_location, "Statistik-Ordner (empfohlen)")},
            {"type": "combobox", "name": "skip_forks",
             "label": "Forks überspringen?", "items": ["Ja", "Nein"],
             "default": _bool(config.skip_forks)},
            {"type": "combobox", "name": "skip_archived",
             "label": "Archivierte Repos überspringen?", "items": ["Ja", "Nein"],
             "default": _bool(config.skip_archived)},
            {"type": "combobox", "name": "skip_private",
             "label": "Private Repos überspringen?", "items": ["Ja", "Nein"],
             "default": _bool(config.skip_private)},
            {"type": "combobox", "name": "only_with_releases",
             "label": "Nur Repos mit Releases anzeigen?", "items": ["Nein", "Ja"],
             "default": "Ja" if config.only_with_releases else "Nein"},
            {"type": "text", "name": "repo_filter",
             "label": "Regex-Filter für Repo-Namen (leer = kein Filter):",
             "default": config.repo_filter,
             "placeholder": "z. B. ^tool- (leer lassen für alle)"},
            {"type": "combobox", "name": "include_page_views",
             "label": "Seitenaufrufe abfragen? (nur mit Token)",
             "items": ["Ja", "Nein"], "default": _bool(config.include_page_views)},
            {"type": "combobox", "name": "include_clones",
             "label": "Clone-Statistiken abfragen? (nur mit Token)",
             "items": ["Ja", "Nein"], "default": _bool(config.include_clones)},
            {"type": "combobox", "name": "include_traffic",
             "label": "Traffic-Quellen abfragen? (nur mit Token)",
             "items": ["Ja", "Nein"], "default": _bool(config.include_traffic)},
            {"type": "combobox", "name": "include_followers",
             "label": "Follower-Liste abrufen?", "items": ["Ja", "Nein"],
             "default": _bool(config.include_followers)},
            {"type": "combobox", "name": "followers_detail",
             "label": "Follower-Details abrufen? (langsam, viele API-Calls)",
             "items": ["Nein", "Ja"],
             "default": "Ja" if config.followers_detail else "Nein"},
            {"type": "combobox", "name": "show_dialog",
             "label": "Report-Dialog nach Analyse anzeigen?",
             "items": ["Ja", "Nein"], "default": _bool(config.show_dialog)},
            {"type": "combobox", "name": "log_level",
             "label": "Log-Level (für Logdatei app.log):",
             "items": ["DEBUG", "INFO", "WARNING", "ERROR"],
             "default": config.log_level or "INFO"},
        ],
        default_button="accept")
    dialog.exec()
    if dialog.result_value != "accept":
        return False

    def _get_bool(field):
        return (dialog.get_input_value(field) or "Nein") == "Ja"

    _save_loc_map = {"Statistik-Ordner (empfohlen)": "statistics",
                     "Downloads-Ordner": "downloads", "Jedes Mal fragen": ""}
    config.save_location = _save_loc_map.get(
        dialog.get_input_value("save_location") or "", "statistics")
    config.skip_forks = _get_bool("skip_forks")
    config.skip_archived = _get_bool("skip_archived")
    config.skip_private = _get_bool("skip_private")
    config.only_with_releases = _get_bool("only_with_releases")
    config.repo_filter = (dialog.get_input_value("repo_filter") or "").strip()
    config.include_page_views = _get_bool("include_page_views")
    config.include_clones = _get_bool("include_clones")
    config.include_traffic = _get_bool("include_traffic")
    config.include_followers = _get_bool("include_followers")
    config.followers_detail = _get_bool("followers_detail")
    config.show_dialog = _get_bool("show_dialog")
    config.log_level = (dialog.get_input_value("log_level") or "INFO").upper()

    config.save_to_file()
    try:
        new_level = log_level_from_str(config.log_level)
        logger.setLevel(new_level)
        for handler in logger.handlers:
            handler.setLevel(new_level)
    except Exception:
        pass
    return True

def add_help_buttons(buttons):
    """Fügt 'Info'- und 'Einstellungen'-Buttons vor 'cancel' ein."""
    new_buttons = list(buttons or [])
    insert_at = len(new_buttons)
    if new_buttons and len(new_buttons[-1]) >= 3 and new_buttons[-1][2] == "cancel":
        insert_at = len(new_buttons) - 1
    new_buttons.insert(insert_at, ("Einstellungen", "primary", "settings"))
    new_buttons.insert(insert_at, ("Info", "primary", "info"))
    return new_buttons


def add_info_button(buttons):
    """Fügt einen 'Info'-Button vor 'cancel' ein (ohne Einstellungen)."""
    new_buttons = list(buttons or [])
    insert_at = len(new_buttons)
    if new_buttons and len(new_buttons[-1]) >= 3 and new_buttons[-1][2] == "cancel":
        insert_at = len(new_buttons) - 1
    new_buttons.insert(insert_at, ("Info", "primary", "info"))
    return new_buttons

def add_settings_button(buttons):
    new_buttons = list(buttons or [])
    insert_at = len(new_buttons)
    if new_buttons and len(new_buttons[-1]) >= 3 and new_buttons[-1][2] == "cancel":
        insert_at = len(new_buttons) - 1
    new_buttons.insert(insert_at, ("Einstellungen", "primary", "settings"))
    return new_buttons


# ============================================================
# Hauptprogramm
# ============================================================

def main():
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)

    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(APP_NAME)
    app.setDesktopFileName(APP_NAME.lower())

    mode = "Bundle" if APP_PATHS["is_frozen"] else "Dev"
    print(f"🚀 {APP_NAME} v{APP_VERSION} startet ({mode}-Modus)")
    print(f"   Basis:    {APP_PATHS['base']}")
    print(f"   Settings: {APP_PATHS['settings']}")
    print(f"   Logs:     {APP_PATHS['logs']}")
    print(f"   Berichte: {APP_PATHS['statistics']}")

    migrate_legacy_files()

    try:
        log_path = setup_logging(level=LOG_LEVEL_DEFAULT)
        print(f"📝 Logdatei: {log_path}")
    except Exception as e:
        print(f"⚠️  Logging-Setup fehlgeschlagen: {e}")

    custom_icon_path = APP_PATHS["assets"] / "GitPulseX.png"
    if custom_icon_path.exists():
        try:
            app.setWindowIcon(QIcon(str(custom_icon_path)))
        except Exception:
            pass

    config = Config()
    config.load_from_file()
    _json_verbose = config.verbose
    config.parse_args()
    apply_log_level(config, verbose_override=config.verbose)
    config.verbose = _json_verbose

    cli_owner = config.owner.strip()
    config.owner = ""

    user_mgr = UserManager()
    token_mgr = TokenManager()

    global _RELEASE_INFO_CACHE
    release_info = None
    try:
        release_info = check_latest_release(APP_VERSION)
        _RELEASE_INFO_CACHE = release_info   # ★ NEU: auch für Startup-Dialoge
        if release_info and release_info.get("is_newer"):
            print(f"🎉 Neues Release verfügbar: {release_info['tag']} "
                f"(aktuell: v{APP_VERSION})")
    except Exception:
        pass

    force_user_selection = False
    previous_token = ""

    while True:
        if cli_owner and not force_user_selection:
            user_mgr.add_user(cli_owner, make_current=True)
            selected_user = cli_owner
            cli_owner = ""
        else:
            if not user_mgr.has_users():
                username = ask_username_dialog(
                    None, "", "Erstbenutzung – GitHub-Benutzer anlegen",
                    "Willkommen!<br><br>Bitte geben Sie Ihren "
                    "<b>GitHub-Benutzernamen</b> ein.<br>"
                    "Dieser wird für zukünftige Starts gespeichert.", config=config)
                if not username:
                    print("❌ Kein Benutzer angegeben. Abbruch.")
                    return 1
                user_mgr.add_user(username)
                selected_user = username
            elif len(user_mgr.get_users()) == 1 and not force_user_selection:
                selected_user = user_mgr.get_users()[0]
                user_mgr.set_current(selected_user)
            else:
                selected_user = ask_user_selection(
                    None, user_mgr.get_users(), user_mgr.get_current(), config=config)
                if not selected_user:
                    print("❌ Kein Benutzer ausgewählt. Abbruch.")
                    return 1
                user_mgr.add_user(selected_user)

        config.owner = selected_user
        force_user_selection = False

        exists, api_error = run_with_busy_dialog(
            None, f"Prüfe Benutzer '{config.owner}' bei GitHub",
            lambda: check_github_user_exists(config.owner))
        if not exists:
            show_error_dialog(
                None, "Benutzer nicht gefunden",
                f"Der Benutzer <b>'{config.owner}'</b> existiert nicht auf GitHub.<br><br>"
                "Bitte wählen oder geben Sie einen gültigen Benutzernamen ein.",
                config=config)
            user_mgr.remove_user(config.owner)
            force_user_selection = True
            continue

        if _APP_AVATAR_USER and _APP_AVATAR_USER != config.owner:
            clear_app_avatar()
        avatar_loaded = set_app_avatar(config.owner, config.token)

        if previous_token:
            config.token = previous_token
            previous_token = ""

        saved_token = config.token or token_mgr.get_token(config.owner)
        token_valid = False
        token_owner = ""
        if saved_token:
            is_valid, api_user, err = run_with_busy_dialog(
                None, "Prüfe gespeicherten Token bei GitHub",
                lambda: check_token_valid(saved_token))
            if is_valid:
                token_valid = True
                token_owner = api_user or config.owner
                config.token = saved_token
            else:
                token_mgr.remove_token(config.owner)
                saved_token = ""
                config.token = ""

        rate_limit_hit = (api_error == "GitHub Rate-Limit")
        if not token_valid:
            token_input = ask_token_dialog(
                None, rate_limit_warning=rate_limit_hit,
                initial_token=saved_token, existing_token_valid=False)
            if token_input is None:
                print("❌ Abgebrochen.")
                return 1
            if token_input == "":
                config.token = ""
            else:
                is_valid, api_user, err = run_with_busy_dialog(
                    None, "Prüfe neuen Token bei GitHub",
                    lambda: check_token_valid(token_input))
                if not is_valid:
                    show_error_dialog(None, "Token ungültig",
                                      f"Der eingegebene Token ist ungültig:<br><br>"
                                      f"<b>{err}</b><br><br>Bitte neuen Token erstellen.",
                                      config=config)
                    previous_token = ""
                    continue
                config.token = token_input
                token_mgr.set_token(config.owner, token_input)
        else:
            token_input = ask_token_dialog(
                None, rate_limit_warning=False, initial_token=saved_token,
                existing_token_valid=True,
                existing_token_user=token_owner or config.owner)
            if token_input is None:
                print("❌ Abgebrochen.")
                return 1
            elif token_input == "__DELETE__":
                token_mgr.remove_token(config.owner)
                config.token = ""
                previous_token = ""
                continue
            elif token_input == "":
                token_mgr.remove_token(config.owner)
                config.token = ""
                previous_token = ""
                continue
            elif token_input == saved_token:
                config.token = saved_token
            else:
                is_valid, api_user, err = run_with_busy_dialog(
                    None, "Prüfe neuen Token bei GitHub",
                    lambda: check_token_valid(token_input))
                if not is_valid:
                    show_error_dialog(None, "Token ungültig",
                                      f"Der eingegebene Token ist ungültig:<br><br>"
                                      f"<b>{err}</b><br><br>Bitte neuen Token erstellen.",
                                      config=config)
                    previous_token = ""
                    continue
                config.token = token_input
                token_mgr.set_token(config.owner, token_input)

        if not avatar_loaded and config.token:
            set_app_avatar(config.owner, config.token)

        rl = get_rate_limit_status(config.token)
        if rl:
            remaining = rl.get("remaining", "?")
            limit = rl.get("limit", "?")
            reset_ts = rl.get("reset", 0)
            reset_str = ""
            if reset_ts:
                try:
                    reset_str = datetime.fromtimestamp(reset_ts).strftime("%H:%M:%S")
                except Exception:
                    pass
            if isinstance(remaining, int) and isinstance(limit, int):
                if remaining < 10:
                    print(f"⚠️  GitHub API: nur noch {remaining}/{limit} Anfragen "
                          f"(Reset um {reset_str})")
                else:
                    print(f"✅ GitHub API: {remaining}/{limit} Anfragen verfügbar "
                          f"(Reset um {reset_str})")

        target_dir = ask_save_location(config)
        if target_dir is None:
            print("❌ Abgebrochen durch Benutzer.")
            return 1

        output_name = build_output_filename(config.owner, config.output_file)
        output_path = target_dir / output_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        config.save_to_file()

        print("🚀 Starte Analyse…")
        worker = AnalysisWorker(config)
        progress_dlg = AnalysisProgressDialog(None, config)
        progress_dlg.start(worker)
        exec_result = progress_dlg.exec()

        if progress_dlg.cancelled:
            print("⏹️  Vom Benutzer abgebrochen.")
            return 1

        if progress_dlg.error_message_html or progress_dlg.error_message_plain:
            html_msg = progress_dlg.error_message_html or \
                (progress_dlg.error_message_plain or "").replace("\n", "<br>")
            user_wants_restart = show_error_dialog(
                None, "Analyse fehlgeschlagen", html_msg, config=config)
            print("❌ Analyse fehlgeschlagen:")
            if progress_dlg.error_message_plain:
                print(progress_dlg.error_message_plain)
            if user_wants_restart:
                previous_token = config.token
                continue
            return 1

        if exec_result != QDialog.Accepted or progress_dlg.result_multi is None:
            print("❌ Analyse unerwartet beendet.")
            return 1

        multi_collector = progress_dlg.result_multi
        report_text_ready = progress_dlg.result_report_text

        if multi_collector.rate_limited:
            show_error_dialog(
                None, "Rate-Limit erreicht",
                "GitHub hat die API-Anfragen limitiert.<br><br>"
                "Bitte einen <b>Personal Access Token</b> verwenden – damit steigt "
                "das Limit von 60 auf 5.000 Anfragen/Stunde.<br><br>"
                "<a href='https://github.com/settings/tokens' style='color:#4FC3F7;'>"
                "Token erstellen</a>", config=config)
            previous_token = ""
            continue

        if not multi_collector.collectors:
            total_all = len(multi_collector.repo_metadata)
            reasons = []
            if config.skip_archived:
                reasons.append("Archivierte Repos werden übersprungen (skip_archived = true)")
            if config.skip_forks:
                reasons.append("Forks werden übersprungen (skip_forks = true)")
            if config.skip_private:
                reasons.append("Private Repos werden übersprungen (skip_private = true)")
            if config.only_with_releases:
                reasons.append("Nur Repos mit Releases (only_with_releases = true)")
            if config.repo_filter:
                reasons.append(f"Regex-Filter aktiv: '{config.repo_filter}'")
            msg_parts = [
                f"Für den Benutzer <b>'{config.owner}'</b> wurden "
                f"<b>{total_all}</b> Repositories gefunden, aber <b>keines</b> "
                f"konnte analysiert werden.", ""]
            if reasons:
                msg_parts.append("<b>Aktive Filter:</b>")
                msg_parts.extend(f"&nbsp;&nbsp;• {r}" for r in reasons)
                msg_parts.append("")
            msg_parts.append("<b>Tipp:</b> Öffne die <b>Einstellungen</b> und passe "
                             "die Filter an (z. B. <code>skip_archived → Nein</code>).")
            user_wants_restart = show_error_dialog(
                None, "Keine Repositories zum Analysieren",
                "<br>".join(msg_parts), config=config)
            if user_wants_restart:
                previous_token = config.token
                continue
            force_user_selection = True
            previous_token = config.token
            continue

        class _ReadyReport:
            def __init__(self, text): self._text = text
            def get_report_text(self): return self._text
            def save(self, output_file):
                outfile = Path(output_file)
                with open(outfile, "w", encoding="utf-8") as f:
                    f.write(self._text)
                return outfile

        report = _ReadyReport(report_text_ready)
        try:
            output_path = report.save(str(output_path))
        except Exception as e:
            logger.exception(f"Bericht konnte nicht gespeichert werden: {output_path}")
            show_error_dialog(None, "Speichern fehlgeschlagen",
                              f"Der Bericht konnte nicht gespeichert werden:<br><br>"
                              f"<b>{e}</b><br><br>Pfad: <code>{output_path}</code>",
                              config=config)
            return 1

        stats = multi_collector.get_total_stats()
        print("\n📊 ZUSAMMENFASSUNG:")
        print(f"  Repositories:   {stats['repos_analyzed']}")
        print(f"  Downloads:      {stats['total_downloads']:,}")
        print(f"  Releases:       {stats['total_releases']}")
        print(f"  Assets:         {stats['total_assets']}")
        print(f"  Stars:          {stats['total_stars']:,}")
        print(f"  Forks:          {stats['total_forks']:,}")
        if stats['total_views']:
            print(f"  Seitenaufrufe:  {stats['total_views']:,}")
        if stats['total_clones']:
            print(f"  Clones:         {stats['total_clones']:,}")
        print(f"  Bericht:        {output_path}")

        switch_requested = False
        settings_changed = False
        if config.show_dialog:
            full_report_text = report.get_report_text()
            preview_text = build_report_preview(full_report_text, max_lines=80)
            file_info = (f"{'=' * 78}\n  GitHub-Statistik-Bericht\n{'=' * 78}\n"
                         f"  Datei:      {Path(output_path).name}\n"
                         f"  Vollpfad:   {output_path}\n\n")
            display_text = file_info + preview_text

            def _on_info_clicked():
                show_info_dialog(dialog, release_info)

            def _on_settings_clicked():
                nonlocal settings_changed
                if show_settings_dialog(dialog, config):
                    settings_changed = True
                    dialog.accept()

            dialog = myUniversalDialog(
                None, "GitHub Multi-Repository Statistik", display_text,
                buttons=[("OK", "primary", "accept"),
                         ("Bericht öffnen", "success", "open"),
                         ("Ordner öffnen", "primary", "open_folder"),
                         ("Info", "primary", "info"),
                         ("Einstellungen", "primary", "settings"),
                         ("Benutzer wechseln…", "warning", "switch_user")],
                icon_type="", selectable_text=True, show_copy_button=True,
                text_alignment=Qt.AlignLeft,
                action_callbacks={"info": _on_info_clicked,
                                  "settings": _on_settings_clicked})

            @safe_slot
            def handle_dialog_result(_result=None):
                nonlocal switch_requested
                if dialog.result_value == "open":
                    import subprocess, platform
                    try:
                        if platform.system() == "Windows":
                            os.startfile(str(output_path))
                        elif platform.system() == "Darwin":
                            subprocess.run(["open", str(output_path)])
                        else:
                            subprocess.run(["xdg-open", str(output_path)])
                    except Exception as e:
                        print(f"Fehler beim Öffnen der Datei: {e}")
                elif dialog.result_value == "open_folder":
                    try:
                        open_directory(output_path.parent)
                    except Exception as e:
                        print(f"Fehler beim Öffnen des Ordners: {e}")
                elif dialog.result_value == "switch_user":
                    switch_requested = True

            dialog.finished.connect(handle_dialog_result)
            dialog.exec()

        if settings_changed:
            previous_token = config.token
            apply_log_level(config, verbose_override=False)
            print("⚙️  Einstellungen wurden geändert – Neustart der Analyse.")
            continue
        elif switch_requested:
            force_user_selection = True
            previous_token = config.token
            continue
        else:
            break

    return 0


if __name__ == "__main__":
    sys.exit(main())
