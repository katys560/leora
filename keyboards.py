# -*- coding: utf-8 -*-
"""
Клавиатуры (Reply / Inline) для всех экранов бота LEORA.
"""

from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton


def get_main_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text="Заработок"),
                KeyboardButton(text="Продвижение"),
            ],
            [
                KeyboardButton(text="Профиль"),
                KeyboardButton(text="Купить Leor"),
            ],
        ],
        resize_keyboard=True,
        one_time_keyboard=False,
    )


CATEGORY_NAMES = {
    "channel": "Каналы",
    "group": "Группы",
    "views": "Просмотры",
    "reactions": "Реакции",
    "bots": "Боты",
    "boost": "Telegram Boost",
}

EARNEING_CATEGORIES = ["channel", "group", "views", "reactions", "bots", "boost"]
PROMOTION_CATEGORIES = ["channel", "group", "views", "reactions", "bots", "boost"]


def get_earning_categories_keyboard() -> InlineKeyboardMarkup:
    rows = []
    for i in range(0, len(EARNEING_CATEGORIES), 2):
        row = []
        cat1 = EARNEING_CATEGORIES[i]
        row.append(InlineKeyboardButton(
            text=CATEGORY_NAMES[cat1], callback_data=f"earn_cat:{cat1}"
        ))
        if i + 1 < len(EARNEING_CATEGORIES):
            cat2 = EARNEING_CATEGORIES[i + 1]
            row.append(InlineKeyboardButton(
                text=CATEGORY_NAMES[cat2], callback_data=f"earn_cat:{cat2}"
            ))
        rows.append(row)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def get_promotion_categories_keyboard() -> InlineKeyboardMarkup:
    rows = []
    for i in range(0, len(PROMOTION_CATEGORIES), 2):
        row = []
        cat1 = PROMOTION_CATEGORIES[i]
        row.append(InlineKeyboardButton(
            text=CATEGORY_NAMES[cat1], callback_data=f"promo_cat:{cat1}"
        ))
        if i + 1 < len(PROMOTION_CATEGORIES):
            cat2 = PROMOTION_CATEGORIES[i + 1]
            row.append(InlineKeyboardButton(
                text=CATEGORY_NAMES[cat2], callback_data=f"promo_cat:{cat2}"
            ))
        rows.append(row)
    rows.append([
        InlineKeyboardButton(text="Мои задания", callback_data="my_campaigns"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def get_pagination_keyboard(page: int, total_pages: int) -> InlineKeyboardMarkup:
    buttons = []
    if total_pages > 1:
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton(
                text="◀ Назад", callback_data=f"page:{page-1}:{total_pages}"
            ))
        else:
            nav.append(InlineKeyboardButton(text="◀ Назад", callback_data=f"page:0:{total_pages}"))
        if page < total_pages - 1:
            nav.append(InlineKeyboardButton(
                text="Вперёд ▶", callback_data=f"page:{page+1}:{total_pages}"
            ))
        else:
            nav.append(InlineKeyboardButton(text="Вперёд ▶", callback_data=f"page:{page}:{total_pages}"))
        buttons.append(nav)

    buttons.append([InlineKeyboardButton(text="К категориям", callback_data="back_to_categories")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def make_job_row_kb(url: str, reward: int, callback_prefix: str) -> list[InlineKeyboardButton]:
    return [
        InlineKeyboardButton(text=f"{reward} L", url=url),
        InlineKeyboardButton(text="🔄", callback_data=f"check:{callback_prefix}"),
    ]


def get_views_keyboard(current_index: int = 0, total: int = 0) -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(text="Открыть публикацию", url="https://t.me/")],
        [
            InlineKeyboardButton(text="Отправить скриншот", callback_data="send_screenshot"),
            InlineKeyboardButton(text="Следующее", callback_data="next_view"),
        ],
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_reactions_keyboard(reactions_info: str, campaign_id: int) -> InlineKeyboardMarkup:
    row = [
        InlineKeyboardButton(text=reactions_info, url=None),
        InlineKeyboardButton(text="🔄", callback_data=f"reaction_check:{campaign_id}"),
    ]
    return InlineKeyboardMarkup(inline_keyboard=[row])


def get_bot_keyboard(bot_type: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Отправить скриншот", callback_data="send_screenshot")],
    ])


def get_campaign_management_keyboard(
    campaign_id: int,
    has_executions: bool = False,
    status: str = "Активно",
) -> InlineKeyboardMarkup:
    # status — это значение CampaignStatus.value: "Активно" / "На паузе"
    pause_text = "Пауза" if status == "Активно" else "Продолжить"
    
    buttons = []
    # Если есть выполнения — редактирование запрещено (ТЗ §4.3)
    if not has_executions:
        buttons.append([InlineKeyboardButton(text="Редактировать", callback_data=f"edit_campaign:{campaign_id}")])
    else:
        buttons.append([InlineKeyboardButton(text="Редактировать ⛔", callback_data=f"edit_campaign:{campaign_id}", disabled=True)])
    buttons.extend([
        [InlineKeyboardButton(text=pause_text, callback_data=f"pause_campaign:{campaign_id}")],
        [InlineKeyboardButton(text="Удалить", callback_data=f"delete_campaign:{campaign_id}")],
        [InlineKeyboardButton(text="Назад к моим заданиям", callback_data="my_campaigns")],
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_profile_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Чеки", callback_data="stub_checks")],
    ])


def get_approval_keyboard(execution_id: int, campaign_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="Засчитать", callback_data=f"approve:{execution_id}:{campaign_id}"),
            InlineKeyboardButton(text="Отклонить", callback_data=f"reject:{execution_id}:{campaign_id}"),
        ],
    ])


def get_boost_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Подтвердить буст", callback_data="confirm_boost")],
    ])


def get_buy_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✓ Оплатить", callback_data="confirm_purchase")],
    ])


def get_packages_keyboard(packages: list[tuple[int, str]]) -> InlineKeyboardMarkup:
    rows = []
    for i in range(0, len(packages), 2):
        row = []
        leor, label = packages[i]
        row.append(InlineKeyboardButton(text=label, callback_data=f"buy_pkg:{leor}"))
        if i + 1 < len(packages):
            leor2, label2 = packages[i + 1]
            row.append(InlineKeyboardButton(text=label2, callback_data=f"buy_pkg:{leor2}"))
        rows.append(row)
    rows.append([InlineKeyboardButton(text="Своя сумма", callback_data="buy_custom")])
    rows.append([InlineKeyboardButton(text="Назад", callback_data="buy_back")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
