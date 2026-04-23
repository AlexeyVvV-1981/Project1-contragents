import logging
import os
from telegram import (
    Update,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ConversationHandler,
    CallbackQueryHandler,
    filters,
    ContextTypes,
)
import gspread
from google.oauth2.service_account import Credentials

# ─── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# ─── Config ────────────────────────────────────────────────────────────────────
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "YOUR_BOT_TOKEN_HERE")
SPREADSHEET_ID = os.getenv("SPREADSHEET_ID", "YOUR_SPREADSHEET_ID_HERE")
SHEET_NAME = os.getenv("SHEET_NAME", "Контрагенты")
SERVICE_ACCOUNT_FILE = os.getenv("SERVICE_ACCOUNT_FILE", "service_account.json")

# Column order in the Google Sheet (A → G)
COLUMNS = ["Название", "Вид", "Товар", "Адрес", "Фото адреса", "Менеджер", "Телефон", "Компания"]

# ─── Conversation states ────────────────────────────────────────────────────────
(
    SEARCH,
    ASK_ADD,
    ADD_NAME,
    ADD_TYPE,
    ADD_PRODUCT,
    ADD_ADDRESS,
    ADD_PHOTO,
    ADD_MANAGER,
    ADD_PHONE,
    ADD_COMPANY,
    CONFIRM,
) = range(11)

# ─── Google Sheets helpers ──────────────────────────────────────────────────────

def get_sheet():
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    creds = Credentials.from_service_account_file(SERVICE_ACCOUNT_FILE, scopes=scopes)
    client = gspread.authorize(creds)
    return client.open_by_key(SPREADSHEET_ID).worksheet(SHEET_NAME)


def search_contractor(name: str):
    """Return row dict if found (case-insensitive partial match), else None."""
    sheet = get_sheet()
    records = sheet.get_all_records()
    name_lower = name.strip().lower()
    matches = [r for r in records if name_lower in str(r.get("Название", "")).lower()]
    return matches


def add_contractor(data: dict):
    """Append a new row to the sheet."""
    sheet = get_sheet()
    row = [data.get(col, "") for col in COLUMNS]
    sheet.append_row(row)


def ensure_header():
    """Make sure the first row contains the column headers."""
    sheet = get_sheet()
    first_row = sheet.row_values(1)
    if first_row != COLUMNS:
        sheet.insert_row(COLUMNS, index=1)

# ─── Formatting ─────────────────────────────────────────────────────────────────

def format_contractor(record: dict) -> str:
    lines = ["📋 <b>Контрагент найден:</b>\n"]
    emoji = {
        "Название":    "🏷",
        "Вид":         "🔖",
        "Товар":       "📦",
        "Адрес":       "📍",
        "Фото адреса": "🖼",
        "Менеджер":    "👤",
        "Телефон":     "📞",
        "Компания":    "🏢",
    }
    for col in COLUMNS:
        val = record.get(col, "—") or "—"
        lines.append(f"{emoji.get(col, '•')} <b>{col}:</b> {val}")
    return "\n".join(lines)

# ─── Keyboards ──────────────────────────────────────────────────────────────────

def yes_no_keyboard():
    return ReplyKeyboardMarkup([["✅ Да", "❌ Нет"]], resize_keyboard=True, one_time_keyboard=True)


def type_keyboard():
    return ReplyKeyboardMarkup([["Клиент", "Поставщик"]], resize_keyboard=True, one_time_keyboard=True)


def product_keyboard():
    return ReplyKeyboardMarkup([["Трёшка", "Орига"]], resize_keyboard=True, one_time_keyboard=True)


def company_keyboard():
    return ReplyKeyboardMarkup(
        [["Карпартс", "КаЗ", "Эверон"]], resize_keyboard=True, one_time_keyboard=True
    )


def photo_keyboard():
    return ReplyKeyboardMarkup(
        [["⏭ Пропустить фото"]], resize_keyboard=True, one_time_keyboard=True
    )

# ─── Handlers ───────────────────────────────────────────────────────────────────

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text(
        "👋 Привет! Я бот для работы с контрагентами.\n\n"
        "🔍 Введите <b>название</b> контрагента для поиска:",
        parse_mode="HTML",
        reply_markup=ReplyKeyboardRemove(),
    )
    return SEARCH


async def search(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.message.text.strip()
    context.user_data["search_query"] = query

    try:
        matches = search_contractor(query)
    except Exception as e:
        logger.error(f"Sheet error: {e}")
        await update.message.reply_text(
            "⚠️ Ошибка подключения к Google Sheets. Попробуйте позже.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return ConversationHandler.END

    if matches:
        # Show all matches
        for record in matches:
            await update.message.reply_text(
                format_contractor(record),
                parse_mode="HTML",
            )
        await update.message.reply_text(
            f"✅ Найдено совпадений: <b>{len(matches)}</b>\n\nДля нового поиска — /start",
            parse_mode="HTML",
            reply_markup=ReplyKeyboardRemove(),
        )
        return ConversationHandler.END
    else:
        await update.message.reply_text(
            f"❌ Контрагент <b>«{query}»</b> не найден.\n\n"
            "Хотите добавить нового контрагента?",
            parse_mode="HTML",
            reply_markup=yes_no_keyboard(),
        )
        return ASK_ADD


async def ask_add(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    answer = update.message.text.strip()
    if answer == "✅ Да":
        await update.message.reply_text(
            "📝 Начинаем добавление нового контрагента.\n\n"
            "Шаг 1/8 — Введите <b>название</b> контрагента:",
            parse_mode="HTML",
            reply_markup=ReplyKeyboardRemove(),
        )
        # Pre-fill name from search query
        context.user_data["new"] = {"Название": context.user_data.get("search_query", "")}
        await update.message.reply_text(
            f"(Подставлено из поиска: <i>{context.user_data['new']['Название']}</i>)\n"
            "Можете ввести другое название или нажать /same чтобы оставить это.",
            parse_mode="HTML",
        )
        return ADD_NAME
    else:
        await update.message.reply_text(
            "Хорошо. Для нового поиска — /start",
            reply_markup=ReplyKeyboardRemove(),
        )
        return ConversationHandler.END


async def add_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip()
    if text == "/same":
        name = context.user_data["new"].get("Название", "")
    else:
        name = text
    context.user_data["new"]["Название"] = name
    await update.message.reply_text(
        "Шаг 2/8 — Выберите <b>вид</b> контрагента:",
        parse_mode="HTML",
        reply_markup=type_keyboard(),
    )
    return ADD_TYPE


async def add_type(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    val = update.message.text.strip()
    if val not in ("Клиент", "Поставщик"):
        await update.message.reply_text("Пожалуйста, выберите из кнопок.", reply_markup=type_keyboard())
        return ADD_TYPE
    context.user_data["new"]["Вид"] = val
    await update.message.reply_text(
        "Шаг 3/8 — Выберите <b>товар</b>:",
        parse_mode="HTML",
        reply_markup=product_keyboard(),
    )
    return ADD_PRODUCT


async def add_product(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    val = update.message.text.strip()
    if val not in ("Трёшка", "Орига"):
        await update.message.reply_text("Пожалуйста, выберите из кнопок.", reply_markup=product_keyboard())
        return ADD_PRODUCT
    context.user_data["new"]["Товар"] = val
    await update.message.reply_text(
        "Шаг 4/8 — Введите <b>адрес</b>:",
        parse_mode="HTML",
        reply_markup=ReplyKeyboardRemove(),
    )
    return ADD_ADDRESS


async def add_address(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["new"]["Адрес"] = update.message.text.strip()
    await update.message.reply_text(
        "Шаг 5/8 — Отправьте <b>фото адреса</b> или нажмите «Пропустить»:",
        parse_mode="HTML",
        reply_markup=photo_keyboard(),
    )
    return ADD_PHOTO


async def add_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if update.message.photo:
        # Save the file_id of the largest photo
        file_id = update.message.photo[-1].file_id
        context.user_data["new"]["Фото адреса"] = file_id
        await update.message.reply_text("📸 Фото сохранено.")
    else:
        context.user_data["new"]["Фото адреса"] = ""

    await update.message.reply_text(
        "Шаг 6/8 — Введите имя <b>менеджера</b>:",
        parse_mode="HTML",
        reply_markup=ReplyKeyboardRemove(),
    )
    return ADD_MANAGER


async def add_manager(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["new"]["Менеджер"] = update.message.text.strip()
    await update.message.reply_text(
        "Шаг 7/8 — Введите <b>телефон</b>:",
        parse_mode="HTML",
    )
    return ADD_PHONE


async def add_phone(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["new"]["Телефон"] = update.message.text.strip()
    await update.message.reply_text(
        "Шаг 8/8 — Выберите <b>компанию</b>:",
        parse_mode="HTML",
        reply_markup=company_keyboard(),
    )
    return ADD_COMPANY


async def add_company(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    val = update.message.text.strip()
    if val not in ("Карпартс", "КаЗ", "Эверон"):
        await update.message.reply_text("Пожалуйста, выберите из кнопок.", reply_markup=company_keyboard())
        return ADD_COMPANY
    context.user_data["new"]["Компания"] = val

    # Show summary for confirmation
    data = context.user_data["new"]
    summary = format_contractor(data)
    await update.message.reply_text(
        f"{summary}\n\n✅ Всё верно? Сохранить контрагента?",
        parse_mode="HTML",
        reply_markup=yes_no_keyboard(),
    )
    return CONFIRM


async def confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    answer = update.message.text.strip()
    if answer == "✅ Да":
        try:
            ensure_header()
            add_contractor(context.user_data["new"])
            await update.message.reply_text(
                "🎉 Контрагент успешно добавлен в таблицу!\n\nДля нового поиска — /start",
                reply_markup=ReplyKeyboardRemove(),
            )
        except Exception as e:
            logger.error(f"Failed to add contractor: {e}")
            await update.message.reply_text(
                "⚠️ Ошибка при сохранении. Попробуйте позже.",
                reply_markup=ReplyKeyboardRemove(),
            )
    else:
        await update.message.reply_text(
            "Добавление отменено. Для нового поиска — /start",
            reply_markup=ReplyKeyboardRemove(),
        )
    context.user_data.clear()
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text(
        "🚫 Операция отменена. Для начала — /start",
        reply_markup=ReplyKeyboardRemove(),
    )
    context.user_data.clear()
    return ConversationHandler.END


# ─── Main ────────────────────────────────────────────────────────────────────────

def main():
    app = Application.builder().token(TELEGRAM_TOKEN).build()

    conv = ConversationHandler(
        entry_points=[CommandHandler("start", start)],
        states={
            SEARCH:      [MessageHandler(filters.TEXT & ~filters.COMMAND, search)],
            ASK_ADD:     [MessageHandler(filters.TEXT & ~filters.COMMAND, ask_add)],
            ADD_NAME:    [MessageHandler(filters.TEXT, add_name)],
            ADD_TYPE:    [MessageHandler(filters.TEXT & ~filters.COMMAND, add_type)],
            ADD_PRODUCT: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_product)],
            ADD_ADDRESS: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_address)],
            ADD_PHOTO: [
                MessageHandler(filters.PHOTO, add_photo),
                MessageHandler(filters.TEXT & ~filters.COMMAND, add_photo),
            ],
            ADD_MANAGER: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_manager)],
            ADD_PHONE:   [MessageHandler(filters.TEXT & ~filters.COMMAND, add_phone)],
            ADD_COMPANY: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_company)],
            CONFIRM:     [MessageHandler(filters.TEXT & ~filters.COMMAND, confirm)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True,
    )

    app.add_handler(conv)
    logger.info("Bot started. Press Ctrl+C to stop.")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
