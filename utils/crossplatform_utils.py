from pathlib import Path
import sys, os, re, tempfile


def get_resource_path(relative_path: str) -> str:
    """
    Возвращает абсолютный путь к ресурсу.
    Работает и при запуске из исходников, и при запуске из PyInstaller exe.
    Для exe ищет файлы рядом с exe (не внутри _MEIPASS), чтобы data/ была редактируемой.
    """
    if getattr(sys, 'frozen', False):
        # Запуск из PyInstaller exe - ищем рядом с exe файлом
        base_path = os.path.dirname(sys.executable)
    else:
        # Запуск из исходников - берём директорию главного скрипта
        base_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_path, relative_path)


def get_user_data_dir(app_name: str = "GeneratorGCodes") -> Path:
    """
    Возвращает пользовательскую папку приложения для создаваемых им файлов
    (логи, визуализация). Используется, когда папка рядом с exe недоступна
    для записи (например, exe распакован в C:\\Program Files).
    """
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        base = Path(base) if base else Path.home()
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share")))
    return base / app_name


def _is_dir_writable(directory: Path) -> bool:
    """Проверяет, можно ли реально создать файл в директории."""
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / ".write_test"
        probe.write_text("", encoding="utf-8")
        probe.unlink()
        return True
    except Exception:
        return False


def get_writable_path(relative_path: str) -> str:
    """
    Возвращает путь для ЗАПИСИ файла, создаваемого приложением.

    Сначала пробуем положить файл рядом с exe/скриптом (как раньше).
    Если директория недоступна для записи - используем пользовательскую папку
    приложения, а в крайнем случае - системную временную папку.
    """
    preferred = Path(get_resource_path(relative_path))
    if _is_dir_writable(preferred.parent):
        return str(preferred)

    fallback_dir = get_user_data_dir()
    if not _is_dir_writable(fallback_dir):
        fallback_dir = Path(tempfile.gettempdir())
    return str(fallback_dir / preferred.name)


LOG_FILENAME = "generator.log"


def get_log_path() -> str:
    """Путь к лог-файлу приложения. Едина точка правды для main.py и GUI."""
    return get_writable_path(LOG_FILENAME)


def get_desktop_path() -> Path:
    """
    Возвращает путь к рабочему столу текущего пользователя.
    Работает на Windows/macOS/Linux без знания имени пользователя.
    Если create=True — создаёт папку, если её нет (тихо игнорирует ошибки).
    """
    home = Path.home()

    if sys.platform.startswith("win"):
        # 1) Спросить у Windows «известную папку» Desktop
        try:
            # Простое решение:
            # os.path.join(r'C:\Users', os.getlogin(), 'Desktop')
            # Сложное решение:
            from ctypes import windll, wintypes, create_unicode_buffer
            CSIDL_DESKTOPDIRECTORY = 0x0010  # физическая папка Desktop (не виртуальная)
            SHGFP_TYPE_CURRENT = 0
            buf = create_unicode_buffer(wintypes.MAX_PATH)
            rv = windll.shell32.SHGetFolderPathW(
                None, CSIDL_DESKTOPDIRECTORY, None, SHGFP_TYPE_CURRENT, buf
            )
            if rv == 0:
                p = Path(buf.value)
            else:
                raise OSError(rv)
        except Exception:
            # 2) Фоллбэк: OneDrive Desktop → %USERPROFILE%\Desktop
            p = None
            for var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
                od = os.environ.get(var)
                if od:
                    cand = Path(od) / "Desktop"
                    if cand.exists():
                        p = cand
                        break
            if p is None:
                p = Path(os.environ.get("USERPROFILE", str(home))) / "Desktop"

    elif sys.platform == "darwin":
        # macOS: стандартно ~/Desktop
        p = home / "Desktop"

    else:
        # Linux/*BSD: XDG сначала
        xdg = os.environ.get("XDG_DESKTOP_DIR")
        if xdg:
            p = Path(os.path.expandvars(xdg.replace("$HOME", str(home)))).expanduser()
        else:
            cfg = home / ".config" / "user-dirs.dirs"
            if cfg.exists():
                try:
                    txt = cfg.read_text(encoding="utf-8", errors="ignore")
                    m = re.search(r'XDG_DESKTOP_DIR=(?:"|\')(.+?)(?:"|\')', txt)
                    if m:
                        val = m.group(1).replace("$HOME", str(home))
                        p = Path(os.path.expandvars(val)).expanduser()
                    else:
                        p = home / "Desktop"
                except Exception:
                    p = home / "Desktop"
            else:
                p = home / "Desktop"

    return p
