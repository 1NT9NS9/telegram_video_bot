import os
import io
import asyncio
from dotenv import load_dotenv
from i18n import tr
from telegram import Update, ReplyKeyboardMarkup, ReplyKeyboardRemove
from telegram.constants import ChatAction
from telegram.ext import Application, MessageHandler, CommandHandler, ContextTypes, filters
from text import generate_video
from text_image import generate_video_from_image_bytes
from text_image_first_last import generate_video_from_two_images_bytes
from text_image_reference import generate_video_from_reference_images_bytes
from text_video_extend import generate_video_extend_from_video_bytes

load_dotenv()

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
REQUIRED_GENERATION_ENV = ("PROJECT_ID", "LOCATION")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    print("/start received", flush=True)
    # Сброс состояний и конфигов
    context.user_data.clear()
    context.user_data["awaiting_prompt"] = False
    context.user_data["mode"] = None  # "text" | "text_image" | "text_two_images" | "text_reference" | "text_video_extend"

    # Выбор языка
    context.user_data["awaiting_language"] = True
    lang_keyboard = [[tr("en", "lang_ru")], [tr("en", "lang_en")], [tr("en", "lang_zh")], [tr("en", "lang_hi")], [tr("en", "lang_es")], [tr("en", "lang_fr")], [tr("en", "lang_ar")], [tr("en", "lang_bn")], [tr("en", "lang_pt")], [tr("en", "lang_id")]]
    await update.message.reply_text(tr("en", "select_language"), reply_markup=ReplyKeyboardMarkup(lang_keyboard, resize_keyboard=True))


def get_allowed_models_for_mode(mode: str | None):
    if mode in {"text"}:
        return [
            "veo-3.0-fast-generate-preview",
            "veo-3.0-fast-generate-001",
            "veo-3.0-generate-001",
            "veo-3.0-generate-preview",
            "veo-2.0-generate-001",
        ]
    if mode in {"text_image"}:
        return [
            "veo-3.0-generate-preview",
            "veo-2.0-generate-001",
        ]
    if mode in {"text_two_images", "text_reference", "text_video_extend"}:
        return ["veo-2.0-generate-exp"]
    return []


# Модели, для которых пользователь может настраивать качество (resolution)
RESOLUTION_CONFIGURABLE_MODELS = {
    "veo-3.0-fast-generate-preview",
    "veo-3.0-generate-preview",
    "veo-3.0-fast-generate-001",
    "veo-3.0-generate-001",
}


def supports_resolution(model_id: str | None) -> bool:
    return bool(model_id) and model_id in RESOLUTION_CONFIGURABLE_MODELS


# Модели, для которых пользователь может настраивать аудио (generateAudio)
AUDIO_CONFIGURABLE_MODELS = {
    "veo-3.0-fast-generate-preview",
    "veo-3.0-generate-preview",
    "veo-3.0-fast-generate-001",
    "veo-3.0-generate-001",
}


def supports_audio(model_id: str | None) -> bool:
    return bool(model_id) and model_id in AUDIO_CONFIGURABLE_MODELS


def missing_generation_env():
    return [name for name in REQUIRED_GENERATION_ENV if not os.getenv(name)]


def build_main_keyboard(mode: str | None, config: dict | None = None, lang: str | None = None):
    rows = []
    if mode == "text_reference":
        rows.append([tr(lang or "ru", "add_asset_btn")])  # верхняя кнопка
        rows.append([tr(lang or "ru", "add_style_btn")])   # верхняя кнопка
    if mode == "text_video_extend":
        rows.append([tr(lang or "ru", "add_video_btn")])  # верхняя кнопка
    # Кнопка выбора модели показывается только если доступно >1 моделей для текущего режима
    allowed = get_allowed_models_for_mode(mode)
    if len(allowed) > 1:
        rows.append([tr(lang or "ru", "model_btn")])
    # Определяем, нужно ли показывать кнопки аудио/качества для текущей модели
    model_id = (config or {}).get("model_id") if config else None
    feature_rows = [[tr(lang or "ru", "samples_btn")], [tr(lang or "ru", "aspect_btn")]]
    if supports_audio(model_id):
        feature_rows.append([tr(lang or "ru", "audio_btn")])
    if supports_resolution(model_id):
        feature_rows.append([tr(lang or "ru", "quality_btn")])
    feature_rows.extend([[tr(lang or "ru", "create_btn")], [tr(lang or "ru", "choose_mode_btn")]])
    rows.extend(feature_rows)
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


def build_mode_keyboard(lang: str):
    return ReplyKeyboardMarkup(
        [
            [tr(lang, "mode_text")],
            [tr(lang, "mode_text_image")],
            [tr(lang, "mode_text_two_images")],
            [tr(lang, "mode_text_reference")],
            [tr(lang, "mode_text_video_extend")],
            [tr(lang, "choose_language_btn")],
        ],
        resize_keyboard=True,
    )


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    print(f"Incoming text: {text}", flush=True)

    # Выбор языка
    if context.user_data.get("awaiting_language"):
        if text in {tr("en", "lang_ru"), tr("ru", "lang_ru"), tr("zh", "lang_ru"), tr("hi", "lang_ru"), tr("es", "lang_ru"), tr("fr", "lang_ru"), tr("ar", "lang_ru"), tr("bn", "lang_ru"), tr("pt", "lang_ru"), tr("id", "lang_ru")}:
            context.user_data["lang"] = "ru"
            context.user_data.pop("awaiting_language", None)
        elif text in {tr("en", "lang_en"), tr("ru", "lang_en"), tr("zh", "lang_en"), tr("hi", "lang_en"), tr("es", "lang_en"), tr("fr", "lang_en"), tr("ar", "lang_en"), tr("bn", "lang_en"), tr("pt", "lang_en"), tr("id", "lang_en")}:
            context.user_data["lang"] = "en"
            context.user_data.pop("awaiting_language", None)
        elif text in {tr("en", "lang_zh"), tr("ru", "lang_zh"), tr("zh", "lang_zh"), tr("hi", "lang_zh"), tr("es", "lang_zh"), tr("fr", "lang_zh"), tr("ar", "lang_zh"), tr("bn", "lang_zh"), tr("pt", "lang_zh"), tr("id", "lang_zh")}:
            context.user_data["lang"] = "zh"
            context.user_data.pop("awaiting_language", None)
        elif text in {tr("en", "lang_hi"), tr("ru", "lang_hi"), tr("zh", "lang_hi"), tr("hi", "lang_hi"), tr("es", "lang_hi"), tr("fr", "lang_hi"), tr("ar", "lang_hi"), tr("bn", "lang_hi"), tr("pt", "lang_hi"), tr("id", "lang_hi")}:
            context.user_data["lang"] = "hi"
            context.user_data.pop("awaiting_language", None)
        elif text in {tr("en", "lang_es"), tr("ru", "lang_es"), tr("zh", "lang_es"), tr("hi", "lang_es"), tr("es", "lang_es"), tr("fr", "lang_es"), tr("ar", "lang_es"), tr("bn", "lang_es"), tr("pt", "lang_es"), tr("id", "lang_es")}:
            context.user_data["lang"] = "es"
            context.user_data.pop("awaiting_language", None)
        elif text in {tr("en", "lang_fr"), tr("ru", "lang_fr"), tr("zh", "lang_fr"), tr("hi", "lang_fr"), tr("es", "lang_fr"), tr("fr", "lang_fr"), tr("ar", "lang_fr"), tr("bn", "lang_fr"), tr("pt", "lang_fr"), tr("id", "lang_fr")}:
            context.user_data["lang"] = "fr"
            context.user_data.pop("awaiting_language", None)
        elif text in {tr("en", "lang_ar"), tr("ru", "lang_ar"), tr("zh", "lang_ar"), tr("hi", "lang_ar"), tr("es", "lang_ar"), tr("fr", "lang_ar"), tr("ar", "lang_ar"), tr("bn", "lang_ar"), tr("pt", "lang_ar"), tr("id", "lang_ar")}:
            context.user_data["lang"] = "ar"
            context.user_data.pop("awaiting_language", None)
        elif text in {tr("en", "lang_bn"), tr("ru", "lang_bn"), tr("zh", "lang_bn"), tr("hi", "lang_bn"), tr("es", "lang_bn"), tr("fr", "lang_bn"), tr("ar", "lang_bn"), tr("bn", "lang_bn"), tr("pt", "lang_bn"), tr("id", "lang_bn")}:
            context.user_data["lang"] = "bn"
            context.user_data.pop("awaiting_language", None)
        elif text in {tr("en", "lang_pt"), tr("ru", "lang_pt"), tr("zh", "lang_pt"), tr("hi", "lang_pt"), tr("es", "lang_pt"), tr("fr", "lang_pt"), tr("ar", "lang_pt"), tr("bn", "lang_pt"), tr("pt", "lang_pt"), tr("id", "lang_pt")}:
            context.user_data["lang"] = "pt"
            context.user_data.pop("awaiting_language", None)
        elif text in {tr("en", "lang_id"), tr("ru", "lang_id"), tr("zh", "lang_id"), tr("hi", "lang_id"), tr("es", "lang_id"), tr("fr", "lang_id"), tr("ar", "lang_id"), tr("bn", "lang_id"), tr("pt", "lang_id"), tr("id", "lang_id")}:
            context.user_data["lang"] = "id"
            context.user_data.pop("awaiting_language", None)
        else:
            lang_keyboard = [[tr("en", "lang_ru")], [tr("en", "lang_en")], [tr("en", "lang_zh")], [tr("en", "lang_hi")], [tr("en", "lang_es")], [tr("en", "lang_fr")], [tr("en", "lang_ar")], [tr("en", "lang_bn")], [tr("en", "lang_pt")], [tr("en", "lang_id")]]
            await update.message.reply_text(tr("en", "select_language"), reply_markup=ReplyKeyboardMarkup(lang_keyboard, resize_keyboard=True))
            return

        lang = context.user_data.get("lang", "ru")
        await update.message.reply_text(tr(lang, "select_mode"), reply_markup=build_mode_keyboard(lang))
        return

    # Кнопка выбора языка из меню режимов
    if text in {tr("ru", "choose_language_btn"), tr("en", "choose_language_btn"), tr("zh", "choose_language_btn"), tr("hi", "choose_language_btn"), tr("es", "choose_language_btn"), tr("fr", "choose_language_btn"), tr("ar", "choose_language_btn"), tr("bn", "choose_language_btn"), tr("pt", "choose_language_btn"), tr("id", "choose_language_btn")}:
        context.user_data["awaiting_language"] = True
        lang_keyboard = [[tr("en", "lang_ru")], [tr("en", "lang_en")], [tr("en", "lang_zh")], [tr("en", "lang_hi")], [tr("en", "lang_es")], [tr("en", "lang_fr")], [tr("en", "lang_ar")], [tr("en", "lang_bn")], [tr("en", "lang_pt")], [tr("en", "lang_id")]]
        await update.message.reply_text(tr("en", "select_language"), reply_markup=ReplyKeyboardMarkup(lang_keyboard, resize_keyboard=True))
        return

    # --- Выбор режима ---
    if text in {tr("ru", "mode_text"), tr("ru", "mode_text_image"), tr("ru", "mode_text_two_images"), tr("ru", "mode_text_reference"), tr("ru", "mode_text_video_extend"), tr("en", "mode_text"), tr("en", "mode_text_image"), tr("en", "mode_text_two_images"), tr("en", "mode_text_reference"), tr("en", "mode_text_video_extend"), tr("zh", "mode_text"), tr("zh", "mode_text_image"), tr("zh", "mode_text_two_images"), tr("zh", "mode_text_reference"), tr("zh", "mode_text_video_extend"), tr("hi", "mode_text"), tr("hi", "mode_text_image"), tr("hi", "mode_text_two_images"), tr("hi", "mode_text_reference"), tr("hi", "mode_text_video_extend"), tr("es", "mode_text"), tr("es", "mode_text_image"), tr("es", "mode_text_two_images"), tr("es", "mode_text_reference"), tr("es", "mode_text_video_extend"), tr("fr", "mode_text"), tr("fr", "mode_text_image"), tr("fr", "mode_text_two_images"), tr("fr", "mode_text_reference"), tr("fr", "mode_text_video_extend"), tr("ar", "mode_text"), tr("ar", "mode_text_image"), tr("ar", "mode_text_two_images"), tr("ar", "mode_text_reference"), tr("ar", "mode_text_video_extend"), tr("bn", "mode_text"), tr("bn", "mode_text_image"), tr("bn", "mode_text_two_images"), tr("bn", "mode_text_reference"), tr("bn", "mode_text_video_extend"), tr("pt", "mode_text"), tr("pt", "mode_text_image"), tr("pt", "mode_text_two_images"), tr("pt", "mode_text_reference"), tr("pt", "mode_text_video_extend"), tr("id", "mode_text"), tr("id", "mode_text_image"), tr("id", "mode_text_two_images"), tr("id", "mode_text_reference"), tr("id", "mode_text_video_extend")}:
        # Инициализация пользовательских настроек (значения по умолчанию)
        context.user_data["config"] = {
            "model_id": "veo-3.0-fast-generate-001",
            "sample_count": 1,
            "aspect_ratio": "16:9",
            "generate_audio": False,
            "resolution": "720p",
        }
        context.user_data["awaiting_prompt"] = False
        context.user_data["image_bytes"] = None
        context.user_data["image_mime"] = None
        context.user_data["first_image_bytes"] = None
        context.user_data["first_image_mime"] = None
        context.user_data["last_image_bytes"] = None
        context.user_data["last_image_mime"] = None
        context.user_data["extend_video_bytes"] = None
        context.user_data["extend_video_mime"] = None
        lang = context.user_data.get("lang", "ru")
        if text == tr(lang, "mode_text"):
            context.user_data["mode"] = "text"
        elif text == tr(lang, "mode_text_image"):
            context.user_data["mode"] = "text_image"
        elif text == tr(lang, "mode_text_two_images"):
            context.user_data["mode"] = "text_two_images"
        else:
            if text == tr(lang, "mode_text_reference"):
                context.user_data["mode"] = "text_reference"
            else:
                context.user_data["mode"] = "text_video_extend"
        # Если для режима доступна только одна модель, или текущая модель не входит в список разрешенных — установим её
        allowed_for_mode = get_allowed_models_for_mode(context.user_data.get("mode"))
        cfg = context.user_data.get("config", {})
        if allowed_for_mode:
            if (cfg.get("model_id") not in allowed_for_mode) or (len(allowed_for_mode) == 1):
                cfg["model_id"] = allowed_for_mode[0]
                context.user_data["config"] = cfg

        # init reference lists
        context.user_data["ref_assets"] = []
        context.user_data["ref_styles"] = []
        context.user_data["awaiting_upload"] = None
        await update.message.reply_text(tr(lang, "setup_tip"), reply_markup=build_main_keyboard(context.user_data.get("mode"), context.user_data.get("config"), lang))
        if context.user_data["mode"] == "text_image":
            await update.message.reply_text(tr(lang, "img_mode_tip"), reply_markup=build_main_keyboard(context.user_data.get("mode"), context.user_data.get("config"), lang))
        if context.user_data["mode"] == "text_two_images":
            await update.message.reply_text(tr(lang, "two_imgs_tip"), reply_markup=build_main_keyboard(context.user_data.get("mode"), context.user_data.get("config"), lang))
        if context.user_data["mode"] == "text_reference":
            await update.message.reply_text(tr(lang, "ref_tip"), reply_markup=build_main_keyboard(context.user_data.get("mode"), context.user_data.get("config"), lang))
        if context.user_data["mode"] == "text_video_extend":
            await update.message.reply_text(tr(lang, "extend_tip"), reply_markup=build_main_keyboard(context.user_data.get("mode"), context.user_data.get("config"), lang))
        return

    # Если режим не выбран — меню режимов
    if not context.user_data.get("mode") and text not in {"/start"}:
        lang = context.user_data.get("lang", "ru")
        await update.message.reply_text(tr(lang, "need_choose_mode"), reply_markup=build_mode_keyboard(lang))
        return

    # --- Настройки ---
    if text in {tr("ru", "model_btn"), tr("en", "model_btn"), tr("zh", "model_btn"), tr("hi", "model_btn"), tr("es", "model_btn"), tr("fr", "model_btn"), tr("ar", "model_btn"), tr("bn", "model_btn")}:
        mode = context.user_data.get("mode")
        allowed = get_allowed_models_for_mode(mode)

        # Если только одна модель — поставить ее и не спрашивать у пользователя
        if len(allowed) <= 1:
            if allowed:
                cfg = context.user_data.get("config", {})
                cfg["model_id"] = allowed[0]
                context.user_data["config"] = cfg
                lang = context.user_data.get("lang", "ru")
                await update.message.reply_text(tr(lang, "model_fixed_fmt", model=allowed[0]), reply_markup=build_main_keyboard(mode, context.user_data.get("config"), lang))
            else:
                await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "no_models"))
            return

        options = [[m] for m in allowed] + [[tr(context.user_data.get("lang", "ru"), "back_btn")]]
        await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "choose_model_prompt"), reply_markup=ReplyKeyboardMarkup(options, resize_keyboard=True))
        context.user_data["awaiting"] = "model_id"
        return

    # Вернуться к меню режимов
    if text in {"Вернуться в главное меню", "Выбор режима", tr("en", "choose_mode_btn"), tr("ru", "choose_mode_btn"), tr("zh", "choose_mode_btn"), tr("hi", "choose_mode_btn"), tr("es", "choose_mode_btn"), tr("fr", "choose_mode_btn"), tr("ar", "choose_mode_btn"), tr("bn", "choose_mode_btn"), tr("pt", "choose_mode_btn"), tr("id", "choose_mode_btn")}:
        # Не сбрасываем язык, просто показываем меню режимов
        lang = context.user_data.get("lang", "ru")
        context.user_data["mode"] = None
        await update.message.reply_text(tr(lang, "select_mode"), reply_markup=build_mode_keyboard(lang))
        return

    # Кнопки управления загрузкой для режима референсов
    if text in {tr("ru", "add_asset_btn"), tr("en", "add_asset_btn"), tr("zh", "add_asset_btn"), tr("hi", "add_asset_btn"), tr("es", "add_asset_btn"), tr("fr", "add_asset_btn"), tr("ar", "add_asset_btn"), tr("bn", "add_asset_btn"), tr("pt", "add_asset_btn"), tr("id", "add_asset_btn")} and context.user_data.get("mode") == "text_reference":
        context.user_data["awaiting_upload"] = "ref_asset"
        await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "ref_tip"), reply_markup=build_main_keyboard("text_reference", context.user_data.get("config"), context.user_data.get("lang", "ru")))
        return
    if text in {tr("ru", "add_style_btn"), tr("en", "add_style_btn"), tr("zh", "add_style_btn"), tr("hi", "add_style_btn"), tr("es", "add_style_btn"), tr("fr", "add_style_btn"), tr("ar", "add_style_btn"), tr("bn", "add_style_btn"), tr("pt", "add_style_btn"), tr("id", "add_style_btn")} and context.user_data.get("mode") == "text_reference":
        context.user_data["awaiting_upload"] = "ref_style"
        await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "ref_tip"), reply_markup=build_main_keyboard("text_reference", context.user_data.get("config"), context.user_data.get("lang", "ru")))
        return


    if text in {tr("ru", "samples_btn"), tr("en", "samples_btn"), tr("zh", "samples_btn"), tr("hi", "samples_btn"), tr("es", "samples_btn"), tr("fr", "samples_btn"), tr("ar", "samples_btn"), tr("bn", "samples_btn"), tr("pt", "samples_btn"), tr("id", "samples_btn")}:
        options = [["1"], ["2"], ["3"], ["4"], ["Назад"]]
        options[-1] = [tr(context.user_data.get("lang", "ru"), "back_btn")]
        await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "choose_samples"), reply_markup=ReplyKeyboardMarkup(options, resize_keyboard=True))
        context.user_data["awaiting"] = "sample_count"
        return

    if text in {tr("ru", "aspect_btn"), tr("en", "aspect_btn"), tr("zh", "aspect_btn"), tr("hi", "aspect_btn"), tr("es", "aspect_btn"), tr("fr", "aspect_btn"), tr("ar", "aspect_btn"), tr("bn", "aspect_btn"), tr("pt", "aspect_btn"), tr("id", "aspect_btn")}:
        options = [["16:9"], ["9:16"], ["Назад"]]
        options[-1] = [tr(context.user_data.get("lang", "ru"), "back_btn")]
        await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "choose_aspect"), reply_markup=ReplyKeyboardMarkup(options, resize_keyboard=True))
        context.user_data["awaiting"] = "aspect_ratio"
        return

    if text in {tr("ru", "audio_btn"), tr("en", "audio_btn"), tr("zh", "audio_btn"), tr("hi", "audio_btn"), tr("es", "audio_btn"), tr("fr", "audio_btn"), tr("ar", "audio_btn"), tr("bn", "audio_btn"), tr("pt", "audio_btn"), tr("id", "audio_btn")}:
        cfg = context.user_data.get("config", {})
        if not supports_audio(cfg.get("model_id")):
            await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "unsupported_audio"), reply_markup=build_main_keyboard(context.user_data.get("mode"), cfg, context.user_data.get("lang", "ru")))
            return
        options = [["False"], ["True"], [tr(context.user_data.get("lang", "ru"), "back_btn")]]
        await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "choose_audio"), reply_markup=ReplyKeyboardMarkup(options, resize_keyboard=True))
        context.user_data["awaiting"] = "generate_audio"
        return

    if text in {tr("ru", "quality_btn"), tr("en", "quality_btn"), tr("zh", "quality_btn"), tr("hi", "quality_btn"), tr("es", "quality_btn"), tr("fr", "quality_btn"), tr("ar", "quality_btn"), tr("bn", "quality_btn"), tr("pt", "quality_btn"), tr("id", "quality_btn")}:
        cfg = context.user_data.get("config", {})
        if not supports_resolution(cfg.get("model_id")):
            await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "unsupported_quality"), reply_markup=build_main_keyboard(context.user_data.get("mode"), cfg, context.user_data.get("lang", "ru")))
            return
        options = [["720p"], ["1080p"], [tr(context.user_data.get("lang", "ru"), "back_btn")]]
        await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "choose_quality"), reply_markup=ReplyKeyboardMarkup(options, resize_keyboard=True))
        context.user_data["awaiting"] = "resolution"
        return

    if text in {"Назад", tr("en", "back_btn"), tr("zh", "back_btn"), tr("hi", "back_btn"), tr("es", "back_btn"), tr("fr", "back_btn"), tr("ar", "back_btn"), tr("bn", "back_btn"), tr("pt", "back_btn"), tr("id", "back_btn")}:
        lang = context.user_data.get("lang", "ru")
        await update.message.reply_text(tr(lang, "settings_prompt"), reply_markup=build_main_keyboard(context.user_data.get("mode"), context.user_data.get("config"), lang))
        context.user_data.pop("awaiting", None)
        return

    # Обработка выбора значения для настройки
    awaiting = context.user_data.get("awaiting")
    if awaiting:
        cfg = context.user_data.get("config", {})
        if awaiting == "model_id" and text in {"veo-3.0-fast-generate-001", "veo-3.0-generate-001", "veo-3.0-fast-generate-preview", "veo-3.0-generate-preview", "veo-2.0-generate-001", "veo-2.0-generate-exp"}:
            cfg["model_id"] = text
        elif awaiting == "sample_count" and text in {"1", "2", "3", "4"}:
            cfg["sample_count"] = int(text)
        elif awaiting == "aspect_ratio" and text in {"16:9", "9:16"}:
            cfg["aspect_ratio"] = text
        elif awaiting == "generate_audio" and text in {"True", "False"}:
            cfg["generate_audio"] = (text == "True")
        elif awaiting == "resolution" and text in {"720p", "1080p"}:
            cfg["resolution"] = text
        else:
            await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "invalid_choice"))
            return

        context.user_data["config"] = cfg
        context.user_data.pop("awaiting", None)
        await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "saved_setting"), reply_markup=build_main_keyboard(context.user_data.get("mode"), context.user_data.get("config"), context.user_data.get("lang", "ru")))
        return

    # Если нажата кнопка "Создать видео" — запросить описание
    if text in {tr("ru", "create_btn"), tr("en", "create_btn"), tr("zh", "create_btn"), tr("hi", "create_btn"), tr("es", "create_btn"), tr("fr", "create_btn"), tr("ar", "create_btn"), tr("bn", "create_btn"), tr("pt", "create_btn"), tr("id", "create_btn")}:
        missing_env = missing_generation_env()
        if missing_env:
            await update.message.reply_text(
                tr(context.user_data.get("lang", "ru"), "not_configured")
            )
            return
        mode = context.user_data.get("mode")
        if mode == "text_image" and not context.user_data.get("image_bytes"):
            await update.message.reply_text(
                tr(context.user_data.get("lang", "ru"), "need_image"),
                reply_markup=build_main_keyboard(mode, context.user_data.get("config"), context.user_data.get("lang", "ru")),
            )
            return
        if mode == "text_two_images" and (not context.user_data.get("first_image_bytes") or not context.user_data.get("last_image_bytes")):
            missing = []
            if not context.user_data.get("first_image_bytes"):
                missing.append("first")
            if not context.user_data.get("last_image_bytes"):
                missing.append("last")
            await update.message.reply_text(
                tr(context.user_data.get("lang", "ru"), "need_two_images_fmt", which=" and ".join(missing)),
                reply_markup=build_main_keyboard(mode, context.user_data.get("config"), context.user_data.get("lang", "ru")),
            )
            return
        if mode == "text_video_extend" and not context.user_data.get("extend_video_bytes"):
            await update.message.reply_text(
                tr(context.user_data.get("lang", "ru"), "need_extend_video"),
                reply_markup=build_main_keyboard(mode, context.user_data.get("config"), context.user_data.get("lang", "ru")),
            )
            return
        if mode == "text_reference":
            assets = context.user_data.get("ref_assets") or []
            styles = context.user_data.get("ref_styles") or []
            if len(assets) < 1 or len(styles) < 1:
                await update.message.reply_text(
                    tr(context.user_data.get("lang", "ru"), "need_refs"),
                    reply_markup=build_main_keyboard(mode, context.user_data.get("config"), context.user_data.get("lang", "ru")),
                )
                return
        context.user_data["awaiting_prompt"] = True
        await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "describe_prompt"), reply_markup=build_main_keyboard(mode, context.user_data.get("config"), context.user_data.get("lang", "ru")))
        return

    # Если ожидаем описания — запускаем генерацию
    if context.user_data.get("awaiting_prompt"):
        user_prompt = text
        context.user_data["awaiting_prompt"] = False

        await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "generation_start"))

        async def process_and_send():
            try:
                print("Starting generation in background thread...", flush=True)
                username = update.effective_user.username or str(update.effective_user.id)
                cfg = context.user_data.get("config", {})
                if context.user_data.get("mode") == "text_image":
                    img_bytes = context.user_data.get("image_bytes")
                    img_mime = context.user_data.get("image_mime")
                    if not img_bytes or not img_mime:
                        raise RuntimeError("Не загружено изображение для режима 'текст + изображение'")
                    video_bytes, filename = await asyncio.to_thread(
                        generate_video_from_image_bytes,
                        user_prompt,
                        img_bytes,
                        img_mime,
                        username,
                        cfg.get("model_id"),
                        cfg.get("sample_count"),
                        cfg.get("aspect_ratio"),
                        cfg.get("generate_audio"),
                        cfg.get("resolution"),
                    )
                elif context.user_data.get("mode") == "text_two_images":
                    first_b = context.user_data.get("first_image_bytes")
                    first_m = context.user_data.get("first_image_mime")
                    last_b = context.user_data.get("last_image_bytes")
                    last_m = context.user_data.get("last_image_mime")
                    if not first_b or not first_m or not last_b or not last_m:
                        raise RuntimeError("Не загружены оба изображения для режима 'текст + начальное/конечное изображение'")
                    video_bytes, filename = await asyncio.to_thread(
                        generate_video_from_two_images_bytes,
                        user_prompt,
                        first_b,
                        first_m,
                        last_b,
                        last_m,
                        username,
                        cfg.get("model_id"),
                        cfg.get("sample_count"),
                        cfg.get("aspect_ratio"),
                        cfg.get("generate_audio"),
                        cfg.get("resolution"),
                    )
                elif context.user_data.get("mode") == "text_reference":
                    assets = context.user_data.get("ref_assets") or []
                    styles = context.user_data.get("ref_styles") or []
                    if len(assets) < 1 or len(styles) < 1:
                        raise RuntimeError("Нужно минимум 1 изображение объекта и 1 изображение стиля")
                    video_bytes, filename = await asyncio.to_thread(
                        generate_video_from_reference_images_bytes,
                        user_prompt,
                        assets,
                        styles,
                        username,
                        cfg.get("model_id"),
                        cfg.get("sample_count"),
                        cfg.get("aspect_ratio"),
                        cfg.get("generate_audio"),
                        cfg.get("resolution"),
                        None,
                    )
                elif context.user_data.get("mode") == "text_video_extend":
                    v_bytes = context.user_data.get("extend_video_bytes")
                    v_mime = context.user_data.get("extend_video_mime")
                    if not v_bytes or not v_mime:
                        raise RuntimeError("Не загружено видео для режима 'расширение видео'")
                    video_bytes, filename = await asyncio.to_thread(
                        generate_video_extend_from_video_bytes,
                        user_prompt,
                        v_bytes,
                        v_mime,
                        username,
                        cfg.get("model_id"),
                        cfg.get("sample_count"),
                        cfg.get("aspect_ratio"),
                        cfg.get("generate_audio"),
                        cfg.get("resolution"),
                    )
                else:
                    video_bytes, filename = await asyncio.to_thread(
                        generate_video,
                        user_prompt,
                        username,
                        cfg.get("model_id"),
                        cfg.get("sample_count"),
                        cfg.get("aspect_ratio"),
                        cfg.get("generate_audio"),
                        cfg.get("resolution"),
                    )
                print("Generation complete. Sending video...", flush=True)
                await update.message.chat.send_action(ChatAction.UPLOAD_VIDEO)
                await update.message.reply_video(video=video_bytes, filename=filename, caption=tr(context.user_data.get("lang", "ru"), "done_caption"))
                print("Video sent successfully", flush=True)
            except Exception as e:
                # Quietly inform the user without verbose logging when generation is not configured or fails.
                await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "generation_error_fmt", error=""))

        # Запуск обработки асинхронно, не блокируя другие запросы
        asyncio.create_task(process_and_send())
        return

    # Нейтральный ответ, если пользователь не в нужном состоянии
    # Если в режиме текст+изображение и изображение не загружено, а пользователь вводит текст — предупредим
    if context.user_data.get("mode") == "text_image" and not context.user_data.get("image_bytes"):
        await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "prompt_add_image_or_switch"), reply_markup=build_main_keyboard(context.user_data.get("mode"), context.user_data.get("config"), context.user_data.get("lang", "ru")))
        return
    if context.user_data.get("mode") == "text_two_images" and (not context.user_data.get("first_image_bytes") or not context.user_data.get("last_image_bytes")):
        await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "prompt_add_two_images_or_switch"), reply_markup=build_main_keyboard(context.user_data.get("mode"), context.user_data.get("config"), context.user_data.get("lang", "ru")))
        return
    if context.user_data.get("mode") == "text_video_extend" and not context.user_data.get("extend_video_bytes"):
        await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "prompt_add_video_or_switch"), reply_markup=build_main_keyboard(context.user_data.get("mode"), context.user_data.get("config"), context.user_data.get("lang", "ru")))
        return
    if context.user_data.get("mode") == "text_reference":
        assets = context.user_data.get("ref_assets") or []
        styles = context.user_data.get("ref_styles") or []
        if len(assets) < 1 or len(styles) < 1:
            await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "prompt_add_refs_or_switch"), reply_markup=build_main_keyboard(context.user_data.get("mode"), context.user_data.get("config"), context.user_data.get("lang", "ru")))
            return

    # Если дошли сюда, показываем меню режима или настроек
    if not context.user_data.get("mode"):
        lang = context.user_data.get("lang", "ru")
        mode_keyboard = [[tr(lang, "mode_text")], [tr(lang, "mode_text_image")], [tr(lang, "mode_text_two_images")], [tr(lang, "mode_text_reference")]]
        await update.message.reply_text(tr(lang, "need_choose_mode"), reply_markup=ReplyKeyboardMarkup(mode_keyboard, resize_keyboard=True))
    else:
        await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "settings_prompt"), reply_markup=build_main_keyboard(context.user_data.get("mode"), context.user_data.get("config"), context.user_data.get("lang", "ru")))


def main():
    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set in environment")

    app = (
        Application
        .builder()
        .token(TELEGRAM_BOT_TOKEN)
        .read_timeout(600)
        .write_timeout(600)
        .get_updates_read_timeout(60)
        .build()
    )
    app.add_handler(CommandHandler("start", start))
    # Обработка фотографий и изображений-документов
    async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if context.user_data.get("mode") not in {"text_image", "text_two_images", "text_reference"}:
            return
        try:
            photo = update.message.photo[-1]
            tg_file = await photo.get_file()
            buf = io.BytesIO()
            await tg_file.download_to_memory(buf)
            buf.seek(0)
            mode = context.user_data.get("mode")
            if mode == "text_image":
                context.user_data["image_bytes"] = buf.getvalue()
                context.user_data["image_mime"] = "image/jpeg"
                await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "image_received"), reply_markup=build_main_keyboard(mode, context.user_data.get("config"), context.user_data.get("lang", "ru")))
            else:
                if not context.user_data.get("first_image_bytes"):
                    context.user_data["first_image_bytes"] = buf.getvalue()
                    context.user_data["first_image_mime"] = "image/jpeg"
                    await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "first_image_received"), reply_markup=build_main_keyboard(mode, context.user_data.get("config"), context.user_data.get("lang", "ru")))
                elif not context.user_data.get("last_image_bytes"):
                    context.user_data["last_image_bytes"] = buf.getvalue()
                    context.user_data["last_image_mime"] = "image/jpeg"
                    await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "last_image_received"), reply_markup=build_main_keyboard(mode, context.user_data.get("config"), context.user_data.get("lang", "ru")))
                else:
                    context.user_data["last_image_bytes"] = buf.getvalue()
                    context.user_data["last_image_mime"] = "image/jpeg"
                    await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "last_image_updated"), reply_markup=build_main_keyboard(mode, context.user_data.get("config"), context.user_data.get("lang", "ru")))
            if mode == "text_reference":
                target = context.user_data.get("awaiting_upload")
                if target not in {"ref_asset", "ref_style"}:
                    await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "select_ref_target_first"), reply_markup=build_main_keyboard(mode, context.user_data.get("config"), context.user_data.get("lang", "ru")))
                    return
                img_tuple = (buf.getvalue(), "image/jpeg")
                if target == "ref_asset":
                    assets = context.user_data.get("ref_assets") or []
                    if len(assets) < 3:
                        assets.append(img_tuple)
                    else:
                        assets[-1] = img_tuple
                    context.user_data["ref_assets"] = assets
                    await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "ref_asset_added_fmt", count=len(assets)), reply_markup=build_main_keyboard(mode, context.user_data.get("config"), context.user_data.get("lang", "ru")))
                else:
                    styles = context.user_data.get("ref_styles") or []
                    if len(styles) < 3:
                        styles.append(img_tuple)
                    else:
                        styles[-1] = img_tuple
                    context.user_data["ref_styles"] = styles
                    await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "ref_style_added_fmt", count=len(styles)), reply_markup=build_main_keyboard(mode, context.user_data.get("config"), context.user_data.get("lang", "ru")))
        except Exception as e:
            await update.message.reply_text(f"Не удалось принять фото: {e}")

    async def handle_image_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if context.user_data.get("mode") not in {"text_image", "text_two_images", "text_reference"}:
            return
    # Обработка видео-документов
    async def handle_video_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if context.user_data.get("mode") != "text_video_extend":
            return
        try:
            doc = update.message.document
            if not doc or not (doc.mime_type or "").startswith("video/"):
                return
            tg_file = await doc.get_file()
            buf = io.BytesIO()
            await tg_file.download_to_memory(buf)
            buf.seek(0)
            context.user_data["extend_video_bytes"] = buf.getvalue()
            context.user_data["extend_video_mime"] = doc.mime_type
            await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "video_received"), reply_markup=build_main_keyboard("text_video_extend", context.user_data.get("config"), context.user_data.get("lang", "ru")))
        except Exception as e:
            await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "failed_video_fmt", error=e))

        try:
            doc = update.message.document
            if not doc or not (doc.mime_type or "").startswith("image/"):
                return
            tg_file = await doc.get_file()
            buf = io.BytesIO()
            await tg_file.download_to_memory(buf)
            buf.seek(0)
            mode = context.user_data.get("mode")
            if mode == "text_image":
                context.user_data["image_bytes"] = buf.getvalue()
                context.user_data["image_mime"] = doc.mime_type
                await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "image_received"), reply_markup=build_main_keyboard(mode, context.user_data.get("config"), context.user_data.get("lang", "ru")))
            else:
                if not context.user_data.get("first_image_bytes"):
                    context.user_data["first_image_bytes"] = buf.getvalue()
                    context.user_data["first_image_mime"] = doc.mime_type
                    await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "first_image_received"), reply_markup=build_main_keyboard(mode, context.user_data.get("config"), context.user_data.get("lang", "ru")))
                elif not context.user_data.get("last_image_bytes"):
                    context.user_data["last_image_bytes"] = buf.getvalue()
                    context.user_data["last_image_mime"] = doc.mime_type
                    await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "last_image_received"), reply_markup=build_main_keyboard(mode, context.user_data.get("config"), context.user_data.get("lang", "ru")))
                else:
                    context.user_data["last_image_bytes"] = buf.getvalue()
                    context.user_data["last_image_mime"] = doc.mime_type
                    await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "last_image_updated"), reply_markup=build_main_keyboard(mode, context.user_data.get("config"), context.user_data.get("lang", "ru")))
            if mode == "text_reference":
                target = context.user_data.get("awaiting_upload")
                if target not in {"ref_asset", "ref_style"}:
                    await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "select_ref_target_first"), reply_markup=build_main_keyboard(mode, context.user_data.get("config"), context.user_data.get("lang", "ru")))
                    return
                img_tuple = (buf.getvalue(), doc.mime_type)
                if target == "ref_asset":
                    assets = context.user_data.get("ref_assets") or []
                    if len(assets) < 3:
                        assets.append(img_tuple)
                    else:
                        assets[-1] = img_tuple
                    context.user_data["ref_assets"] = assets
                    await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "ref_asset_added_fmt", count=len(assets)), reply_markup=build_main_keyboard(mode, context.user_data.get("config"), context.user_data.get("lang", "ru")))
                else:
                    styles = context.user_data.get("ref_styles") or []
                    if len(styles) < 3:
                        styles.append(img_tuple)
                    else:
                        styles[-1] = img_tuple
                    context.user_data["ref_styles"] = styles
                    await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "ref_style_added_fmt", count=len(styles)), reply_markup=build_main_keyboard(mode, context.user_data.get("config"), context.user_data.get("lang", "ru")))
        except Exception as e:
            await update.message.reply_text(tr(context.user_data.get("lang", "ru"), "failed_image_fmt", error=e))

    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(MessageHandler(filters.Document.IMAGE, handle_image_document))
    app.add_handler(MessageHandler(filters.Document.VIDEO, handle_video_document))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    print("Bot is starting polling...", flush=True)
    app.run_polling()


if __name__ == "__main__":
    main()
