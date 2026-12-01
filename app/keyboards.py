from telebot import types

# Головне меню бота.
def get_main_keyboard() -> types.InlineKeyboardMarkup:
    markup = types.InlineKeyboardMarkup(row_width=1)
    btn_create = types.InlineKeyboardButton(
        text="🚀 Створити / оновити резюме",
        callback_data="start_cv"
    )
    btn_view = types.InlineKeyboardButton(
        text="📋 Переглянути моє резюме",
        callback_data="view_cv"
    )
    markup.add(btn_create, btn_view)
    return markup

# Кнопки дій під переглядом збереженого резюме.
def get_cv_actions_keyboard() -> types.InlineKeyboardMarkup:
    """Кнопки під переглядом резюме (ведуть на вибір шаблону)."""
    markup = types.InlineKeyboardMarkup(row_width=1)
    btn_pdf = types.InlineKeyboardButton(
        text="🎨 Завантажити PDF",
        callback_data="choose_template"
    )
    btn_ats = types.InlineKeyboardButton(
        text="📊 Перевірити через ATS",
        callback_data="check_ats"
    )

    btn_refill = types.InlineKeyboardButton(
        text="🔄 Заповнити заново",
        callback_data="start_cv"
    )
    markup.add(btn_pdf, btn_ats, btn_refill)
    return markup

def get_template_resume() -> types.InlineKeyboardMarkup:
    """Клавіатура вибору стилю оформлення PDF."""
    markup = types.InlineKeyboardMarkup(row_width=1)
    btn_modern = types.InlineKeyboardButton(
        text = "🎨 Сучасний стиль (modern)",
        callback_data = "pdf:modern"
    )
    btn_classic = types.InlineKeyboardButton(
        text = "🤵 Класичний стиль (classic)",
        callback_data = "pdf:classic"
    )
    btn_minimal = types.InlineKeyboardButton(
        text = "👀 Мінімалістичний стиль (minimal)",
        callback_data = "pdf:minimal"
    )
    btn_back = types.InlineKeyboardButton(
        text = "🔙 Назад",
        callback_data= "view_cv"
    )
    markup.add(btn_modern, btn_classic, btn_minimal, btn_back)
    return markup

def get_generate_pdf_keyboard(template_name: str) -> types.InlineKeyboardMarkup:
    """КРОК 2: Кнопка генерації, яка з'являється ПІСЛЯ вибору шаблону."""
    markup = types.InlineKeyboardMarkup(row_width=1)
    btn_generate = types.InlineKeyboardButton(
        text="📥 Згенерувати PDF-файл",
        callback_data=f"generate_pdf:{template_name}"
    )
    btn_change = types.InlineKeyboardButton(
        text="🔄 Обрати інший шаблон",
        callback_data="choose_template"
    )
    markup.add(btn_generate, btn_change)
    return markup