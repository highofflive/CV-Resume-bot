# Імпорт бібліотек
import os
import telebot
import traceback
# Завантажує налаштування та секретні дані (паролі, API-ключі) з файлу .env
from dotenv import load_dotenv

# Імпорт ДБ, кнопок, тексту та іншого
from database import CV, SessionLocal, init_db
from keyboards import get_cv_actions_keyboard, get_main_keyboard, get_generate_pdf_keyboard, get_template_resume
from pdf_maker import create_pdf
from texts import HELP_TEXT, SURVEY_STEPS, format_cv_card, format_welcome, format_ats_result
from ats_service import analyze_resume_ats, fetch_job_text_from_url

load_dotenv()
bot = telebot.TeleBot(os.getenv("BOT_TOKEN"))

# Створення таблиці в базі даних при запуску бота
init_db()

# Тимчасове сховище відповідей під час проходження кроків
user_drafts = {}

# Команда /start
@bot.message_handler(commands=['start'])
def start_command(message):
    text = format_welcome(message.from_user.first_name)
    bot.send_message(message.chat.id, text ,reply_markup=get_main_keyboard())

# Команда /help
@bot.message_handler(commands=['help'])
def help_command(message):
    bot.send_message(
        message.chat.id,
        HELP_TEXT,
        parse_mode='html',
        reply_markup=get_main_keyboard()
    )

# - ПОКРОКОВЕ ОПИТУВАННЯ -

@bot.callback_query_handler(func=lambda call: call.data == "start_cv")
def start_cv_flow(call):
    # унікальний номер чату, щоб бот знав, кому саме відповідати.
    chat_id = call.message.chat.id
    user_drafts[chat_id] = {}
    bot.answer_callback_query(call.id)

    msg = bot.send_message(chat_id, SURVEY_STEPS[1], parse_mode='html')
    bot.register_next_step_handler(msg, process_name)

def is_valid_text(message, retry_func) -> bool:
    if not message.text:
        msg = bot.send_message(message.chat.id, "⚠️ Будь ласка, надішли відповідь текстом:")
        bot.register_next_step_handler(msg, retry_func)
        return False

    if message.text.strip() == "/cancel":
        user_drafts.pop(message.chat.id, None)
        bot.send_message(
            message.chat.id,
            "❌ Заповнення скасовано. Повертаю в меню:",
            reply_markup=get_main_keyboard()
        )
        return False

    return True

def process_name(message):
    if not is_valid_text(message, process_name):
        return
    user_drafts[message.chat.id]['name'] = message.text.strip()

    msg = bot.send_message(message.chat.id, SURVEY_STEPS[2], parse_mode='html')
    bot.register_next_step_handler(msg, process_position)

def process_position(message):
    if not is_valid_text(message, process_position):
        return
    user_drafts[message.chat.id]['position'] = message.text.strip()

    msg = bot.send_message(message.chat.id, SURVEY_STEPS[3], parse_mode='html')
    bot.register_next_step_handler(msg, process_contacts)

def process_contacts(message):
    if not is_valid_text(message, process_contacts):
        return
    user_drafts[message.chat.id]['contacts'] = message.text.strip()

    msg = bot.send_message(message.chat.id, SURVEY_STEPS[4], parse_mode='html')
    bot.register_next_step_handler(msg, process_skills)

def process_skills(message):
    if not is_valid_text(message, process_skills):
        return
    user_drafts[message.chat.id]['skills'] = message.text.strip()

    msg = bot.send_message(message.chat.id, SURVEY_STEPS[5], parse_mode='html')
    bot.register_next_step_handler(msg, finish_cv)

def finish_cv(message):
    if not is_valid_text(message, finish_cv):
        return

    chat_id = message.chat.id
    user_drafts[chat_id]['experience'] = message.text.strip()
    draft = user_drafts[chat_id]

    with SessionLocal() as session:
        cv_record = CV(
            chat_id=chat_id,
            name=draft['name'],
            position=draft['position'],
            contacts=draft['contacts'],
            skills=draft['skills'],
            experience=draft['experience']  
        )
        session.merge(cv_record)
        session.commit()
    user_drafts.pop(chat_id, None)

    # Одразу після опитування вибір шаблону
    bot.send_message(
        chat_id,
        "✅ <b>Твоє резюме збережено!</b>\nОбери дизайн оформлення:",
        parse_mode='html',
        reply_markup=get_template_resume()
    )

# - ПЕРЕГЛЯД ТА ГЕНЕРАЦІЯ PDF -

@bot.callback_query_handler(func=lambda call: call.data == "view_cv")
def view_saved_cv(call):
    chat_id = call.message.chat.id
    bot.answer_callback_query(call.id)

    with SessionLocal() as session:
        cv = session.get(CV, chat_id)

    if not cv:
        bot.send_message(
            chat_id,
            "📭 У базі даних ще немає твого резюме. Створи його кнопкою нижче:",
            reply_markup=get_main_keyboard()
        )
        return

    bot.send_message(
        chat_id,
        format_cv_card(cv),
        parse_mode='html',
        reply_markup=get_cv_actions_keyboard()
    )

# Які стилі існують (ключі = назви папок у app/templates і callback_data кнопок)
TEMPLATE_NAMES = {
    "modern": "З фото (двоколонковий)",
    "classic": "З темною колонкою",
    "minimal": "Мінімалістичний",
}


def show(call, text, markup):
    """Змінює текст повідомлення; якщо не вийшло, надсилає нове."""
    try:
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id,
                              reply_markup=markup)
    except Exception:
        bot.send_message(call.message.chat.id, text, reply_markup=markup)


# Крок 1: кнопка «Створити PDF» (make_pdf) або «Обрати інший шаблон» (choose_template)
@bot.callback_query_handler(func=lambda call: call.data in ("make_pdf", "choose_template"))
def choose_template(call):
    bot.answer_callback_query(call.id)
    show(call, "Оберіть стиль оформлення PDF:", get_template_resume())


# Крок 2: користувач натиснув на стиль (pdf:modern, pdf:classic, ...)
@bot.callback_query_handler(func=lambda call: call.data.startswith("pdf:"))
def template_selected(call):
    template = call.data.split(":", 1)[1]
    bot.answer_callback_query(call.id)
    if template not in TEMPLATE_NAMES:
        return
    show(call,
         f"Обрано стиль «{TEMPLATE_NAMES[template]}». Натисни кнопку, щоб створити PDF.",
         get_generate_pdf_keyboard(template))


# Крок 3: натиснули «Згенерувати PDF-файл» (generate_pdf:modern, ...)
@bot.callback_query_handler(func=lambda call: call.data.startswith("generate_pdf:"))
def generate_pdf(call):
    template = call.data.split(":", 1)[1]
    chat_id = call.message.chat.id

    if template not in TEMPLATE_NAMES:
        bot.answer_callback_query(call.id)
        return

    with SessionLocal() as session:
        cv = session.get(CV, chat_id)

    if not cv:
        bot.answer_callback_query(call.id, "Спочатку створи резюме!", show_alert=True)
        return

    bot.answer_callback_query(call.id, "Генерую PDF...")
    bot.send_chat_action(chat_id, "upload_document")

    pdf_path = None
    try:
        pdf_path = create_pdf(cv, template=template)   # тепер функція сама повертає шлях
        with open(pdf_path, "rb") as pdf_file:
            bot.send_document(
                chat_id,
                pdf_file,
                caption="🎉 Твоє резюме готове! Успіхів на співбесідах.",
                visible_file_name="CV.pdf"
            )
    except Exception:
        traceback.print_exc()   # повну причину побачиш у терміналі
        bot.send_message(chat_id, "⚠️ Не вдалося створити PDF. Спробуй інший стиль.")
    finally:
        # Видаляємо тимчасовий PDF з диска
        if pdf_path and os.path.exists(pdf_path):
            os.remove(pdf_path)

# - ПЕРЕВІРКА РЕЗЮМЕ ЧЕРЕЗ ATS -

@bot.callback_query_handler(func=lambda call: call.data == "check_ats")
def ask_job_description(call):
    chat_id = call.message.chat.id
    bot.answer_callback_query(call.id)  # прибирає ефект завантаження з кнопки

    with SessionLocal() as session:
        cv = session.get(CV, chat_id)

    if not cv:
        bot.send_message(
            chat_id, 
            "📭 У базі даних ще немає твого резюме. Створи його кнопкою нижче:",
            reply_markup=get_main_keyboard()
        )
        return

    msg = bot.send_message(
        chat_id, 
        "Надішли **посилання на вакансію** або встав її **текст**, під який хочеш перевірити резюме:",
        parse_mode="Markdown"
    )
    bot.register_next_step_handler(msg, process_ats_step, cv)

def process_ats_step(message, cv):
    chat_id = message.chat.id
    if not message.text:
        msg = bot.send_message(chat_id, "Будь ласка, надішли текстове повідомлення або посилання.")
        bot.register_next_step_handler(msg, process_ats_step, cv)
        return

    user_input = message.text.strip()
    is_url = user_input.startswith(("http://", "https://"))

    if is_url:
        wait_msg = bot.send_message(chat_id, "🌐 Завантажую опис вакансії за посиланням...")
        try:
            job_description = fetch_job_text_from_url(user_input)
            bot.edit_message_text(
                "⏳ Текст отримано! Аналізую резюме за алгоритмами ATS...", 
                chat_id, 
                wait_msg.message_id
            )
        except Exception:
            bot.delete_message(chat_id, wait_msg.message_id)
            retry_msg = bot.send_message(
                chat_id,
                "⚠️ Не вдалося відкрити це посилання (сайт може вимагати вхід або блокувати ботів).\n\n"
                "Будь ласка, **скопіюй текст вакансії блоком** і надішли його сюди:",
                parse_mode="Markdown"
            )
            bot.register_next_step_handler(retry_msg, process_ats_step, cv)
            return
    else:
        job_description = user_input
        wait_msg = bot.send_message(chat_id, "⏳ Аналізую резюме за алгоритмами ATS...")

    try:
        resume_text = format_cv_card(cv)
        analysis = analyze_resume_ats(resume_text, job_description)
        result_text = format_ats_result(analysis)
        
        bot.delete_message(chat_id, wait_msg.message_id)
        bot.send_message(chat_id, result_text, parse_mode="HTML", reply_markup=get_main_keyboard())
    except Exception:
        traceback.print_exc()
        bot.delete_message(chat_id, wait_msg.message_id)
        bot.send_message(
            chat_id, 
            "Сталася помилка під час аналізу. Спробуйте пізніше.",
            reply_markup=get_main_keyboard()
        )
if __name__ == "__main__":
    print("Бот запустився...")
    bot.infinity_polling()