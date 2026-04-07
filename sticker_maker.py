#!/usr/bin/env python3
"""
Telegram Sticker Maker v2.1
Конвертирует изображения в формат стикеров Telegram (512x512 PNG)
"""

import os
import sys
import json
import hashlib
import shutil
from pathlib import Path

# ─── Цвета (только если терминал поддерживает) ────────────
def _supports_color():
    if sys.platform == "win32":
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            # Включаем ENABLE_VIRTUAL_TERMINAL_PROCESSING
            kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), 7)
            return True
        except Exception:
            return False
    return hasattr(sys.stdout, "isatty") and sys.stdout.isatty()

USE_COLOR = _supports_color()

class C:
    R  = "\033[0m"   if USE_COLOR else ""
    B  = "\033[1m"   if USE_COLOR else ""
    G  = "\033[92m"  if USE_COLOR else ""
    Y  = "\033[93m"  if USE_COLOR else ""
    RE = "\033[91m"  if USE_COLOR else ""
    CY = "\033[96m"  if USE_COLOR else ""
    GR = "\033[90m"  if USE_COLOR else ""
    PU = "\033[95m"  if USE_COLOR else ""

def co(text, color): return f"{color}{text}{C.R}" if USE_COLOR else str(text)
def hr(char="─", n=54): print(co(char * n, C.GR))

# ─── Зависимости ──────────────────────────────────────────
try:
    from PIL import Image, ImageFilter
except ImportError:
    print("Pillow не установлен. Устанавливаю...")
    os.system(f'"{sys.executable}" -m pip install Pillow --quiet')
    from PIL import Image, ImageFilter

# ─── Константы ────────────────────────────────────────────
STICKER_SIZE     = 512
MAX_FILE_SIZE_KB = 512
OUTPUT_DIR       = "stickers_output"
CACHE_FILE       = ".sticker_cache.json"

SUPPORTED_FORMATS = {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp",
    ".webp", ".tiff", ".tif", ".ico", ".heic",
    ".avif", ".jfif", ".ppm", ".pgm"
}

# ─── Кэш ──────────────────────────────────────────────────
def load_cache(base_dir: Path) -> dict:
    p = base_dir / CACHE_FILE
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except Exception:
        return {}

def save_cache(base_dir: Path, cache: dict):
    (base_dir / CACHE_FILE).write_text(
        json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8"
    )

def file_hash(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()

# ─── Режимы квадратизации ─────────────────────────────────

def mode_stretch(img: Image.Image) -> Image.Image:
    """Растягивает картинку прямо до 512x512"""
    return img.resize((STICKER_SIZE, STICKER_SIZE), Image.LANCZOS)

def mode_crop(img: Image.Image) -> Image.Image:
    """Обрезает по центру до квадрата, затем масштабирует"""
    w, h = img.size
    m = min(w, h)
    left, top = (w - m) // 2, (h - m) // 2
    return img.crop((left, top, left + m, top + m)).resize(
        (STICKER_SIZE, STICKER_SIZE), Image.LANCZOS
    )

def mode_fit(img: Image.Image) -> Image.Image:
    """Вписывает в квадрат без деформации, края прозрачные"""
    img = img.convert("RGBA")
    w, h = img.size
    m = max(w, h)
    canvas = Image.new("RGBA", (m, m), (0, 0, 0, 0))
    canvas.paste(img, ((m - w) // 2, (m - h) // 2), img)
    return canvas.resize((STICKER_SIZE, STICKER_SIZE), Image.LANCZOS)

def mode_blur_bg(img: Image.Image) -> Image.Image:
    """Вписывает в квадрат, пустые края — размытое изображение"""
    img = img.convert("RGBA")
    w, h = img.size
    m = max(w, h)
    bg = img.resize((m, m), Image.LANCZOS)
    bg = bg.filter(ImageFilter.GaussianBlur(radius=m // 8))
    dark = Image.new("RGBA", (m, m), (0, 0, 0, 90))
    bg = Image.alpha_composite(bg, dark)
    bg.paste(img, ((m - w) // 2, (m - h) // 2), img)
    return bg.resize((STICKER_SIZE, STICKER_SIZE), Image.LANCZOS)

# ─── Оптимизация PNG ──────────────────────────────────────
def optimize_png(path: Path):
    if path.stat().st_size <= MAX_FILE_SIZE_KB * 1024:
        return
    img = Image.open(path).convert("RGBA")
    for colors in [256, 128, 64]:
        img.quantize(colors=colors).save(path, optimize=True)
        if path.stat().st_size <= MAX_FILE_SIZE_KB * 1024:
            return
    for size in [480, 448, 400]:
        img.resize((size, size), Image.LANCZOS).save(path, optimize=True)
        if path.stat().st_size <= MAX_FILE_SIZE_KB * 1024:
            return

# ─── Обработка одного файла ───────────────────────────────
def process_image(src: Path, out_dir: Path, mode: str) -> tuple[bool, str]:
    try:
        img = Image.open(src)
        if getattr(img, "is_animated", False) or img.format == "GIF":
            img.seek(0)
        img = img.convert("RGBA")

        if   mode == "stretch": result = mode_stretch(img)
        elif mode == "crop":    result = mode_crop(img)
        elif mode == "fit":     result = mode_fit(img)
        elif mode == "blur":    result = mode_blur_bg(img)
        else:                   result = mode_stretch(img)

        out_name = src.stem + ".png"
        out_path = out_dir / out_name
        result.save(out_path, "PNG", optimize=True)
        optimize_png(out_path)

        size_kb = out_path.stat().st_size / 1024
        return True, f"{out_name} ({size_kb:.0f} KB)"
    except Exception as e:
        return False, str(e)

# ─── Поиск файлов ─────────────────────────────────────────
def find_images(base_dir: Path) -> list[Path]:
    images = []
    for f in base_dir.rglob("*"):
        if (f.is_file()
                and f.suffix.lower() in SUPPORTED_FORMATS
                and OUTPUT_DIR not in f.parts
                and not f.name.startswith(".")):
            images.append(f)
    return sorted(images)

# ─── Прогресс-бар ─────────────────────────────────────────
def progress_bar(cur: int, total: int, w: int = 30) -> str:
    filled = int(w * cur / total) if total else 0
    bar = "#" * filled + "." * (w - filled)
    pct = int(100 * cur / total) if total else 0
    return f"[{bar}] {pct}% ({cur}/{total})"

# ─── Вопросы ──────────────────────────────────────────────
def ask_choice(prompt: str, options: list[tuple[str, str]], default: int = 0) -> str:
    print()
    print(f"  {prompt}")
    for i, (key, desc) in enumerate(options):
        marker = ">" if i == default else " "
        dflt   = "  <- по умолчанию" if i == default else ""
        print(f"  {marker} [{i+1}] {key} -- {desc}{dflt}")
    print()
    while True:
        try:
            raw = input(f"  Выбор [1-{len(options)}], Enter = [{default+1}]: ").strip()
            if raw == "":
                return options[default][0]
            idx = int(raw) - 1
            if 0 <= idx < len(options):
                return options[idx][0]
        except (ValueError, KeyboardInterrupt):
            pass
        print("  Введите число из списка!")

def ask_yes(prompt: str, default: bool = False) -> bool:
    hint = "Y/n" if default else "y/N"
    dflt = "y" if default else "n"
    try:
        raw = input(f"  {prompt} [{hint}]: ").strip().lower() or dflt
        return raw in ("y", "yes", "да", "д", "1")
    except KeyboardInterrupt:
        return default

# ══════════════════════════════════════════════════════════
#  ГЛАВНАЯ ФУНКЦИЯ
# ══════════════════════════════════════════════════════════
def main():
    base_dir = Path(__file__).parent.resolve()
    out_dir  = base_dir / OUTPUT_DIR

    print()
    print("=" * 54)
    print("       TELEGRAM STICKER MAKER  v2.1")
    print("=" * 54)
    print(f"  Папка: {base_dir}")

    # ── Поиск файлов ────────────────────────────────────
    images = find_images(base_dir)
    if not images:
        print("\n  Изображения не найдены в папке скрипта!")
        return

    cache      = load_cache(base_dir)
    to_process = []
    skipped    = []
    for img_path in images:
        rel = str(img_path.relative_to(base_dir))
        h   = file_hash(img_path)
        if cache.get(rel) == h:
            skipped.append((img_path, rel, h))
        else:
            to_process.append((img_path, rel, h))

    print()
    print(f"  Найдено файлов:  {len(images)}")
    print(f"  Уже готово:      {len(skipped)}  (будут пропущены)")
    print(f"  К обработке:     {len(to_process)}")

    # ══════════════════════════════════════════════════
    #  НАСТРОЙКИ
    # ══════════════════════════════════════════════════
    print()
    print("=" * 54)
    print("  НАСТРОЙКИ")
    print("=" * 54)

    # 1. Режим масштабирования
    mode = ask_choice(
        "Как квадратизировать изображение?",
        [
            ("stretch", "растянуть до 512x512 (ничего не теряется)"),
            ("crop",    "обрезать по центру (без деформации, теряются края)"),
            ("fit",     "вписать целиком (прозрачные края)"),
            ("blur",    "вписать + размытый фон (красиво, без прозрачных полос)"),
        ],
        default=0
    )

    # 2. Пересоздать уже готовые?
    if skipped:
        print()
        reprocess = ask_yes(
            f"Пересоздать уже готовые файлы ({len(skipped)} шт.)?",
            default=False
        )
        if reprocess:
            to_process = skipped + to_process
            cache      = {}
            skipped    = []

    # 3. Очистить папку вывода?
    clear_out = False
    if out_dir.exists() and any(out_dir.iterdir()):
        print()
        clear_out = ask_yes(
            "Очистить папку stickers_output/ перед запуском?",
            default=False
        )

    # ── Итог настроек ───────────────────────────────────
    print()
    print("-" * 54)
    print(f"  Режим:       {mode}")
    print(f"  Файлов:      {len(to_process)}")
    print(f"  Пропустить:  {len(skipped)}")
    print(f"  Очистить:    {'да' if clear_out else 'нет'}")
    print(f"  Результат:   {out_dir}")
    print("-" * 54)

    if not to_process:
        print("\n  Все файлы уже готовы, нечего обрабатывать!")
        print(f"  Стикеры: {out_dir}")
        return

    # ── Подтверждение ───────────────────────────────────
    print()
    try:
        if not ask_yes("Запустить конвертацию?", default=True):
            print("  Отменено.")
            return
    except KeyboardInterrupt:
        print("\n  Отменено.")
        return

    # ── Очистка папки ───────────────────────────────────
    if clear_out and out_dir.exists():
        shutil.rmtree(out_dir)
        print("  Папка очищена.")
    out_dir.mkdir(exist_ok=True)

    # ── Конвертация ─────────────────────────────────────
    print()
    print("  Конвертирую...")
    print()

    ok_count  = 0
    err_count = 0
    errors    = []
    total     = len(to_process)

    for i, (img_path, rel, h) in enumerate(to_process, 1):
        name = img_path.name
        success, msg = process_image(img_path, out_dir, mode)

        if success:
            ok_count += 1
            cache[rel] = h
            print(f"  OK  {name}  ->  {msg}")
        else:
            err_count += 1
            errors.append((name, msg))
            print(f"  !!  {name}  --  {msg}")

        print(f"  {progress_bar(i, total)}", end="\r", flush=True)
        save_cache(base_dir, cache)

    # ── Итог ────────────────────────────────────────────
    print()
    print()
    print("=" * 54)
    print(f"  Готово!  {ok_count} стикеров создано", end="")
    if err_count:
        print(f"  |  {err_count} ошибок", end="")
    if skipped:
        print(f"  |  {len(skipped)} пропущено", end="")
    print()
    print(f"  Результат: {out_dir}")
    print("=" * 54)

    if errors:
        print("\n  Ошибки:")
        for name, msg in errors:
            print(f"    {name}: {msg}")

    print()
    print("  Как загрузить стикеры в Telegram:")
    print("    1. Откройте бота @Stickers в Telegram")
    print("    2. Напишите /newpack и следуйте инструкциям")
    print("    3. Загружайте PNG файлы из папки stickers_output/")
    print("    Все файлы уже 512x512 PNG -- готово к загрузке!")
    print()

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n  Прервано пользователем.")
