"""Генерація PDF з HTML-шаблонів (Jinja2 + Chromium через Playwright).

Три режими:
  1. вбудовані шаблони  : create_pdf(cv, template="profile")
  2. свій фон (картинка): create_pdf(cv, template="overlay", bg_path=...)
  3. свій HTML          : create_pdf(cv, custom_html="...")   <- пісочниця

Додаткові розділи (about, education, languages, references) і фото передаються
через extra= та photo_path=; усе необов'язкове.
"""
import base64
import re
import threading
from pathlib import Path
from uuid import uuid4

from jinja2 import Environment, FileSystemLoader, select_autoescape
from jinja2.sandbox import SandboxedEnvironment
from playwright.sync_api import sync_playwright

BASE_DIR = Path(__file__).parent
TEMPLATES_DIR = BASE_DIR / "templates"
CUSTOM_DIR = BASE_DIR / "custom"
PHOTO_DIR = BASE_DIR / "photos"
CUSTOM_DIR.mkdir(exist_ok=True)
PHOTO_DIR.mkdir(exist_ok=True)

# Наші шаблони: звичайний Jinja2 з автоекрануванням
env = Environment(
    loader=FileSystemLoader(TEMPLATES_DIR),
    autoescape=select_autoescape(["html"]),
)
# Чужі шаблони: пісочниця (блокує __class__, __globals__ тощо)
sandbox_env = SandboxedEnvironment(autoescape=True)

# Не більше 2 одночасних екземплярів Chromium
_sem = threading.Semaphore(2)

# Нейтральний аватар для прев'ю шаблонів
DEMO_PHOTO = "data:image/svg+xml;base64," + base64.b64encode(
    b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">'
    b'<rect width="200" height="200" fill="#cfcfcf"/>'
    b'<circle cx="100" cy="78" r="38" fill="#8d8d8d"/>'
    b'<path d="M26 200c0-46 33-76 74-76s74 30 74 76z" fill="#8d8d8d"/></svg>'
).decode()

DEMO = {
    "name": "Олена Коваленко",
    "position": "Frontend-розробниця",
    "contacts": "+380 67 123 45 67\nolena.kovalenko@example.com\nЛьвів, Україна\nt.me/olena_dev",
    "skills": "Python, JavaScript, React\nSQL, Git, Docker\nFigma\nТестування UI",
    "experience": (
        "Frontend-розробниця | 2023 – тепер\nТОВ «Софтлайн»\n"
        "• Розробила особистий кабінет клієнта\n• Скоротила час завантаження на 40%\n"
        "• Налаштувала автотести та CI\n\n"
        "Junior-розробниця | 2021 – 2023\nСтудія «Піксель»\n"
        "• Верстка лендінгів і email-розсилок\n• Підтримка WordPress-сайтів"
    ),
    "about": (
        "Розробниця з 4-річним досвідом у веб-інтерфейсах. Люблю чистий код, "
        "уважна до деталей і добре працюю в команді."
    ),
    "education": (
        "Львівська політехніка\n2017 – 2021\nБакалавр, Комп'ютерні науки\n\n"
        "IT STEP Academy\n2021\nКурс Frontend-розробки"
    ),
    "languages": "Українська: рідна\nАнглійська: B2\nПольська: A2",
    "references": (
        "Андрій Мельник\nCTO, ТОВ «Софтлайн»\nТел.: +380 50 000 00 00\nEmail: a.melnyk@example.com\n\n"
        "Ірина Бойко\nКерівниця студії «Піксель»\nТел.: +380 63 000 00 00\nEmail: i.boyko@example.com"
    ),
}


# ---------- розбір вільного тексту на структуру ----------

_BULLET = re.compile(r"^\s*[•▪●◦·*\-–—]+\s*")
_YEAR = re.compile(r"\b(19|20)\d{2}\b")


def _lines(text):
    return [l.strip() for l in (text or "").splitlines() if l.strip()]


def _items(text):
    """Список із рядків і ком/крапок із комою: «Python, SQL» -> ['Python', 'SQL']."""
    out = []
    for line in _lines(text):
        out.extend(p.strip() for p in re.split(r"[,;]", line) if p.strip())
    return out


def _blocks(text):
    """Блоки, розділені порожнім рядком; кожен блок -> список непорожніх рядків."""
    parts = re.split(r"\n\s*\n", (text or "").strip())
    return [b for b in (_lines(p) for p in parts) if b]


def _job(lines):
    if len(lines) == 1:
        return {"title": "", "company": "", "items": [], "text": lines[0]}
    if all(_BULLET.match(l) for l in lines):
        return {"title": "", "company": "", "items": [_BULLET.sub("", l) for l in lines], "text": ""}
    title, rest, company = lines[0], lines[1:], ""
    if len(lines) >= 3 and not _BULLET.match(lines[1]):
        company, rest = lines[1], lines[2:]
    return {"title": title, "company": company,
            "items": [_BULLET.sub("", l) for l in rest], "text": ""}


def _initials(name):
    parts = (name or "").split()
    return "".join(p[0] for p in parts[:2]).upper()


def _enrich(data, photo=""):
    """Додає до плоских полів готові списки/блоки для шаблонів."""
    return {
        **data,
        "photo": photo,
        "initials": _initials(data.get("name")),
        "contacts_list": _lines(data.get("contacts")),
        "skills_list": _items(data.get("skills")),
        "languages_list": _items(data.get("languages")),
        "experience_blocks": [_job(b) for b in _blocks(data.get("experience"))],
        "education_blocks": [
            [{"t": l, "b": i == 0 or bool(_YEAR.search(l))} for i, l in enumerate(b)]
            for b in _blocks(data.get("education"))
        ],
        "reference_blocks": [
            {"name": b[0], "company": b[1] if len(b) > 1 else "", "lines": b[2:]}
            for b in _blocks(data.get("references"))
        ],
    }


def _cv_dict(cv, extra=None, photo_path=None):
    """ORM-об'єкти -> плоский словник (шаблон не бачить сесію БД)."""
    def g(obj, name):
        return (getattr(obj, name, "") or "") if obj is not None else ""

    data = {
        "name": g(cv, "name"), "position": g(cv, "position"), "contacts": g(cv, "contacts"),
        "skills": g(cv, "skills"), "experience": g(cv, "experience"),
        "about": g(extra, "about"), "education": g(extra, "education"),
        "languages": g(extra, "languages"), "references": g(extra, "refs"),
    }
    photo = ""
    if photo_path and Path(photo_path).exists():
        photo = _data_uri(photo_path)
    return _enrich(data, photo)


def _data_uri(path):
    b64 = base64.b64encode(Path(path).read_bytes()).decode()
    return f"data:image/jpeg;base64,{b64}"


# ---------- друк ----------

def _print_trusted(html, template, pdf_path):
    """Наші шаблони: HTML лежить поруч із шаблоном, щоб працювали відносні шляхи до шрифтів."""
    html_path = TEMPLATES_DIR / template / f"_render_{uuid4().hex}.html"
    html_path.write_text(html, encoding="utf-8")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.goto(html_path.as_uri())
            page.evaluate("document.fonts.ready")
            page.pdf(path=str(pdf_path), format="A4", print_background=True)
            browser.close()
    finally:
        html_path.unlink(missing_ok=True)


def _print_sandboxed(html, pdf_path):
    """Чужий HTML: без JS, без мережі та файлової системи, з таймаутом."""
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(java_script_enabled=False)
        context.set_default_timeout(15000)
        # Дозволені лише data: та about: (вбудовані картинки/шрифти)
        context.route(
            "**/*",
            lambda route: route.continue_()
            if route.request.url.startswith(("data:", "about:"))
            else route.abort(),
        )
        page = context.new_page()
        page.set_content(html)
        page.pdf(path=str(pdf_path), format="A4", print_background=True)
        browser.close()


def create_pdf(cv, template="modern", bg_path=None, custom_html=None, extra=None, photo_path=None):
    """Повертає шлях до згенерованого PDF. Видаляти файл після відправки має викликач."""
    pdf_path = BASE_DIR / f"cv_{cv.chat_id}_{uuid4().hex[:8]}.pdf"
    data = _cv_dict(cv, extra, photo_path)

    with _sem:
        if custom_html is not None:
            html = sandbox_env.from_string(custom_html).render(cv=data)
            _print_sandboxed(html, pdf_path)
        else:
            ctx = {"cv": data}
            if template == "overlay":
                ctx["bg"] = _data_uri(bg_path)
            html = env.get_template(f"{template}/template.html").render(**ctx)
            _print_trusted(html, template, pdf_path)

    return str(pdf_path)


def validate_custom_html(html: str) -> None:
    """Пробний рендер із демо-даними. Кидає виняток, якщо шаблон не працює."""
    pdf_path = BASE_DIR / f"_check_{uuid4().hex}.pdf"
    try:
        with _sem:
            rendered = sandbox_env.from_string(html).render(cv=_enrich(DEMO, DEMO_PHOTO))
            _print_sandboxed(rendered, pdf_path)
    finally:
        pdf_path.unlink(missing_ok=True)


def render_preview(template: str, out_path, bg_path=None):
    """PNG-прев'ю шаблону з демо-даними (для галереї у боті)."""
    ctx = {"cv": _enrich(DEMO, DEMO_PHOTO)}
    if template == "overlay":
        ctx["bg"] = _data_uri(bg_path)
    html = env.get_template(f"{template}/template.html").render(**ctx)

    html_path = TEMPLATES_DIR / template / f"_preview_{uuid4().hex}.html"
    html_path.write_text(html, encoding="utf-8")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            context = browser.new_context(
                viewport={"width": 794, "height": 1123},  # A4 при 96 dpi
                device_scale_factor=1.5,
            )
            page = context.new_page()
            page.goto(html_path.as_uri())
            page.evaluate("document.fonts.ready")
            page.screenshot(path=str(out_path))
            browser.close()
    finally:
        html_path.unlink(missing_ok=True)
