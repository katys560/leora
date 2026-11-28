# -*- coding: utf-8 -*-
"""
Единый источник всех текстовых строк бота LEORA.
Все хендлеры должны импортировать и использовать константы из этого модуля.
"""

# ─── Главное меню ────────────────────────────────────────────────────
TEXT_START = "Привет! Я LEORA — бот для заработка и продвижения в Telegram."
TEXT_MAIN_MENU = "Что сделаем?"
TEXT_EARN_SECTION = "Что будем зарабатывать?"
TEXT_PROMO_SECTION = "Что будем продвигать?"
TEXT_PROFILE_TITLE = "Профиль"
TEXT_PROFILE_BALANCE = "Баланс: {balance} L"
TEXT_CHECKS_STUB = "Раздел «Чеки» скоро будет — следите за обновлениями."

# ─── Профиль ─────────────────────────────────────────────────────────
TEXT_PROFILE_HEADER = "Профиль"
TEXT_PROFILE_NAME = "Имя: {name}"
TEXT_PROFILE_BALANCE_LINE = "Баланс: {balance} L"
TEXT_PROFILE_FULL = "{header}\n{name}\n{balance}"

# ─── Категории (названия) ───────────────────────────────────────────
CAT_CHANNEL = "Каналы"
CAT_GROUP = "Группы"
CAT_VIEWS = "Просмотры"
CAT_REACTIONS = "Реакции"
CAT_BOTS = "Боты"
CAT_BOOST = "Telegram Boost"

# ─── Общее: пустое состояние, навигация ──────────────────────────────
TEXT_NO_JOBS = "Заданий пока нет — загляните позже или создайте своё"
TEXT_BACK_TO_CATEGORIES = "К категориям"
TEXT_PAGE_BACK = "◀ Назад"
TEXT_PAGE_FORWARD = "Вперёд ▶"
TEXT_NAVIGATION_ERROR = "Не удалось загрузить страницу."

# ─── Проверка подписки (channel / group) ─────────────────────────────
TEXT_CHECK_NOT_FOUND = "Задание не найдено."
TEXT_NO_OWN_JOBS = "Нельзя выполнять свои задания — выберите другое."
TEXT_ALREADY_EXECUTING = "Задание уже в процессе выполнения."
TEXT_ALREADY_EXECUTED = "Это задание уже выполнено."
TEXT_TEMP_ERROR = "Что-то пошло не так. Попробуйте ещё раз."
TEXT_SUB_NOT_FOUND = "Подписка не найдена. Подпишитесь и отправьте запрос ещё раз."
TEXT_SUB_CONFIRMED = "Готово! Начислено {reward} Leor."
TEXT_ALREADY_MEMBER = "Вы уже выполняете это задание. Ожидайте завершения."

# ─── Просмотры ───────────────────────────────────────────────────────
TEXT_VIEWS_HEADER = "Просмотры"
TEXT_VIEWS_REWARD = "Награда: {reward} L"
TEXT_VIEWS_INSTRUCTIONS = "Откройте публикацию и отправьте скриншот."
TEXT_VIEWS_NO_JOBS = "{cat}\n{no_jobs}"
TEXT_VIEWS_OPEN = "Открыть публикацию"
TEXT_VIEWS_SCREENSHOT = "Отправить скриншот"
TEXT_VIEWS_NEXT = "Следующее"
TEXT_SCREENSHOT_SENT = "Скриншот отправлен на проверку."
TEXT_SCREENSHOT_WAITING = "Скриншот отправлен. Ожидайте решения заказчика."
TEXT_SCREENSHOT_WAITING_12H = "Скриншот на проверке. Ответ в течение 12 часов."
TEXT_SCREENSHOT_TIMEOUT = "Скриншот на проверке. Срок ответа — 12 часов."
TEXT_SCREENSHOT_FIRST = "Сначала откройте задание из ленты."
TEXT_SCREENSHOT_PROMPT = "Отправьте скриншот в этот чат."

# ─── Реакции ─────────────────────────────────────────────────────────
TEXT_REACTIONS_HEADER = "Реакции"
TEXT_NEXT_REACTION = "Следующее"
TEXT_AUTO_WAITING = "Ожидание реакции. Поставьте одну из допустимых реакций в публикации."
TEXT_AUTO_DONE = "Реакция добавлена — ждите подтверждения."
TEXT_SCREENSHOT_REACTION = "Отправьте скриншот с поставленной реакцией."
TEXT_SCREENSHOT_REACTION_EXISTS = "Скриншот по этому заданию уже отправлен."
TEXT_REACTION_CONFIRMED = "Реакция подтверждена!\nНачислено: {reward} Leor"

# ─── Боты ────────────────────────────────────────────────────────────
TEXT_BOT_TYPES = "Выберите тип задания:"
TEXT_BOT_SIMPLE = "Просто /start"
TEXT_BOT_TASK = "/start + задание"
TEXT_BOT_TYPES_HEADER = "Боты · {bot_type}"
TEXT_BOT_CHECK_PROMPT = "Нажмите /start в боте и отправьте скриншот."
TEXT_BOT_INSTRUCTION = "Введите инструкцию для исполнителя.\nПосле отправки она будет добавлена к заданию."
TEXT_BOT_SCREENSHOT = "Скриншот отправлен на проверку."
TEXT_BOT_TIME_EXPIRED = "Время на выполнение истекло."

# ─── Boost ───────────────────────────────────────────────────────────
TEXT_BOOST_HEADER = "Telegram Boost"
TEXT_BOOST_CHECK_NOT_FOUND = "Буст не найден. Добавьте бота в список бустов и повторите попытку."
TEXT_BOOST_CONFIRMED = "Буст подтверждён!\nНачислено: {reward} Leor. Контроль 7 дней."

# ─── Продвижение: создание задания ───────────────────────────────────
TEXT_PROMO_CATEGORY = "Выберите категорию:"
TEXT_PROMO_SELECT_CHANNEL = "Выберите канал из списка Telegram."
TEXT_PROMO_SELECT_GROUP = "Выберите группу из списка Telegram."
TEXT_PROMO_SELECT_BOT = "Выберите бота из списка Telegram."
TEXT_PROMO_LINK_VIEWS = "Отправьте ссылку на канал и публикацию.\nФормат: https://t.me/channel/123"
TEXT_PROMO_LINK_REACTIONS = "Отправьте ссылку на чат и публикацию.\nФормат: https://t.me/chat/123\nЗатем укажите допустимые реакции через запятую."
TEXT_PROMO_LINK_BOOST = "Отправьте ссылку на канал или группу для Boost."
TEXT_PROMO_CHAT_ERROR = (
    "Не удалось получить информацию о чате: {error}.\n\n"
    "Проверьте, что бот LEORA добавлен в этот канал/группу и является администратором.\n"
    "Попробуйте выбрать другой объект."
)
TEXT_PROMO_NAME_FILTER = "Название не прошло проверку. Выберите другой чат."
TEXT_PROMO_OBJECT_ERROR = "Целевой объект не указан. Попробуйте снова."
TEXT_PROMO_BOT_ACCESS = (
    "Нет доступа к этому чату.\n"
    "Убедитесь, что бот LEORA является участником и администратором."
)

# ─── Шаг 1: Награда ──────────────────────────────────────────────────
TEXT_REWARD_TITLE = "Награда"
TEXT_REWARD_AVG = "Средняя по категории: {avg}"
TEXT_REWARD_AVG_NO_DATA = "Нет данных"
TEXT_REWARD_REC = "Рекомендуем: {rec}"
TEXT_REWARD_PROMPT = "Введите сумму награды в Leor или нажмите кнопку с рекомендуемой суммой."
TEXT_REWARD_POSITIVE = "Награда должна быть больше нуля."
TEXT_REWARD_INVALID = "Введите корректное число."

# ─── Шаг 2: Количество ───────────────────────────────────────────────
TEXT_COUNT_TITLE = "Количество выполнений"
TEXT_COUNT_MAX = "Максимум: {max} (при награде {reward} L за каждое)"
TEXT_COUNT_POSITIVE = "Количество должно быть больше нуля."
TEXT_COUNT_INVALID = "Введите корректное число."
TEXT_COUNT_INSUFFICIENT = (
    "Недостаточно средств. Максимум: {max} выполнений при {reward} L за каждое."
)

# ─── Шаг 3: Предпросмотр ─────────────────────────────────────────────
TEXT_CREATE_HEADER = "Предпросмотр задания"
TEXT_CREATE_CATEGORY = "Категория: {category}"
TEXT_CREATE_OBJECT = "Объект: {obj}"
TEXT_CREATE_COUNT = "Выполнений: {count}"
TEXT_CREATE_REWARD = "Награда за каждое: {reward} L"
TEXT_CREATE_BUDGET = "Общий бюджет: {budget} L"
TEXT_CREATE_CONFIRM = "Нажмите «Опубликовать» для запуска кампании."
TEXT_CREATE_BUDGET_INSUFFICIENT = (
    "Недостаточно средств. Нужно: {budget} Leor.\n"
    "На балансе: {balance} Leor.\n"
    "Не хватает: {diff} Leor."
)

# ─── Публикация ──────────────────────────────────────────────────────
TEXT_PUBLISH_SUCCESS = "Кампания #{id} опубликована!\nБюджет {budget} Leor зарезервирован."
TEXT_PUBLISH_INSUFFICIENT = "Недостаточно средств для публикации."
TEXT_PUBLISH_NAME_FILTER = "Название не прошло проверку. Выберите другой чат."
TEXT_PUBLISH_NO_OBJECT = "Целевой объект не указан. Попробуйте снова."
TEXT_PUBLISH_ERROR = "Не удалось опубликовать: {error}."

# ─── Редактирование ──────────────────────────────────────────────────
TEXT_EDIT_PARAMS = "Изменить параметры"
TEXT_EDIT_ACTION = "Выберите действие:\n\n1 — Изменить количество\n2 — Изменить награду\n3 — Назад"
TEXT_EDIT_CANCELLED = "Редактирование отменено."
TEXT_EDIT_INVALID_ACTION = "Неизвестное действие."
TEXT_EDIT_EDIT_COUNT = "Введите новое значение:"
TEXT_EDIT_COUNT_LESS = "Новое количество ({new}) меньше уже выполненных ({done})."
TEXT_EDIT_ACTIVE_EXEC_COUNT = "Нельзя изменить количество — есть активные выполнения."
TEXT_EDIT_ACTIVE_EXEC_REWARD = "Нельзя изменить награду — есть активные выполнения."
TEXT_EDIT_COUNT_CHANGED = "Количество изменено на {count}."
TEXT_EDIT_COUNT_CHANGED_DEBIT = "Количество изменено на {count}. Списано {amount} Leor."
TEXT_EDIT_COUNT_CHANGED_CREDIT = "Количество изменено на {count}. Возвращено {amount} Leor."
TEXT_EDIT_COUNT_NO_CHANGE = "Количество осталось {count}. Бюджет без изменений."
TEXT_EDIT_REWARD_CHANGED = "Награда изменена на {reward} L."

# ─── Мои кампании ────────────────────────────────────────────────────
TEXT_MY_CAMPAIGNS = "Мои кампании"
TEXT_NO_CAMPAIGNS = "Кампаний пока нет — создайте первую!"
TEXT_CAMPAIGN_MANAGE_TITLE = "Кампания #{id}"
TEXT_CAMPAIGN_MANAGE_CAT = "Категория: {cat}"
TEXT_CAMPAIGN_MANAGE_OBJ = "Объект: {obj}"
TEXT_CAMPAIGN_MANAGE_DONE = "Выполнено: {done}/{total}"
TEXT_CAMPAIGN_MANAGE_REWARD = "Награда: {reward} L"
TEXT_CAMPAIGN_MANAGE_BUDGET = "Бюджет: {used}/{total} L"
TEXT_CAMPAIGN_MANAGE_STATUS = "Статус: {status}"
TEXT_CAMPAIGN_PAUSED = "Кампания приостановлена."
TEXT_CAMPAIGN_RESUMED = "Кампания продолжена."
TEXT_CAMPAIGN_DELETED = "Кампания удалена. Возвращено {amount} Leor."
TEXT_CAMPAIGN_STOPPED = "Кампания остановлена. Бюджет вернётся после завершения проверок."
TEXT_CAMPAIGN_STOPPED_OLD = "Кампания остановлена. Ожидающие проверки будут завершены."
TEXT_CAMPAIGN_BACK = "К списку кампаний"

# ─── Уведомления о завершении кампании ───────────────────────────────
TEXT_CAMPAIGN_COMPLETE = (
    "Кампания #{id} завершена!\n"
    "Объект: {obj}\n"
    "Категория: {cat}\n"
    "Выполнено: {done}/{total}"
)

# ─── Одобрение / Отклонение ──────────────────────────────────────────
TEXT_APPROVE_DONE = "Выполнение засчитано."
TEXT_APPROVE_UNHANDLED = "Выполнение уже обработано."
TEXT_APPROVE_OWNER_ONLY = "Только заказчик может проверять выполнения."
TEXT_APPROVE_NOTIFICATION = "Выполнение засчитано!\nНачислено: {reward} Leor."
TEXT_REJECT_PROMPT = "Введите причину отклонения."
TEXT_REJECT_SAVED = "Причина сохранена. Исполнитель уведомлён."
TEXT_REJECT_REASON_HEADER = "Выполнение отклонено.\nПричина: {reason}"

# ─── Доказательства: истечение срока ─────────────────────────────────
TEXT_EVIDENCE_EXPIRED = (
    "Доказательство не проверено за 12 часов. Выполнение истекло.\n\n"
    "Если кампания ещё активна, можно выполнить задание заново."
)

# ─── Подписка: контроль ──────────────────────────────────────────────
TEXT_SUB_UNSUB_WARNING = (
    "Вы отписались от {obj}.\n"
    "Награда {reward} Leor заморожена.\n"
    "У вас 24 часа на повторную подписку."
)
TEXT_SUB_RECOVERED = "Подписка восстановлена. Награда разблокирована.\nНовый контроль 7 дней."
TEXT_SUB_REVOKED = "24 часа истекли. Награда {reward} Leor отозвана."

# ─── Покупка Leor ────────────────────────────────────────────────────
TEXT_BUY_HEADER = "Покупка Leor за Telegram Stars"
TEXT_BUY_RATE = "Курс: {rate} Stars / 1000 Leor"
TEXT_BUY_SELECT = "Выберите пакет или введите свою сумму:"
TEXT_BUY_CUSTOM_PROMPT = "Введите сумму в Leor (минимум {min} Leor):"
TEXT_BUY_MIN_ERROR = "Минимальная сумма: {min:,} Leor."
TEXT_BUY_INVALID_FORMAT = "Неверный формат суммы."
TEXT_BUY_TOO_LARGE = "Сумма слишком большая."
TEXT_BUY_CONFIRM = "Оплатить"
TEXT_BUY_ERROR = "Не удалось оплатить. Попробуйте ещё раз."
TEXT_BUY_CONFIRMED = "Оплата прошла!\nНачислено: {total} Leor (бонус {bonus} Leor)."
TEXT_BUY_PARAMS = (
    "Покупка: {leor:,} Leor\n"
    "Курс: {rate} Stars / 1000 Leor\n"
    "Точная стоимость: {exact:.2f} Stars\n"
    "К оплате: {stars} Stars\n"
    "Бонус: {bonus:,} Leor\n"
    "Итого получите: {total:,} Leor"
)
TEXT_BUY_CANCEL = "Что сделаем?"

# ─── Спецкурс ────────────────────────────────────────────────────────
TEXT_SPECIAL_RATE_ACTIVE = "🔥 Спецкурс! {rate} Stars / 1000 Leor (осталось {minutes} мин)"
TEXT_SPECIAL_RATE_START = "🔥 Специальный курс: {rate} Stars / 1000 Leor! Действует 40 минут."

# ─── Заглушки ────────────────────────────────────────────────────────
TEXT_STUB = "в разработке"

# ─── Общие ошибки и уведомления ────────────────────────────────────
TEXT_ERROR_GENERAL = "Произошла ошибка: {error}"
TEXT_CHECK_NOT_FOUND = "Задание не найдено."
TEXT_TEMP_ERROR_CHECK = "Ошибка при проверке. Попробуйте ещё раз."
TEXT_TEMP_ERROR = "Что-то пошло не так. Попробуйте ещё раз."
TEXT_BOT_ACCESS_ERROR = (
    "Нет доступа к этому чату.\n"
    "Проверьте, что бот является участником и администратором."
)
TEXT_CHAT_FETCH_ERROR = (
    "Не удалось получить информацию о чате: {error}.\n\n"
    "Проверьте, что бот LEORA добавлен в этот канал/группу и является администратором.\n"
    "Попробуйте выбрать другой объект."
)
TEXT_INSUFFICIENT_FOR_PUBLISH = "Недостаточно средств для публикации."
TEXT_INSUFFICIENT_DETAIL = (
    "Недостаточно средств. Нужно: {budget:,} Leor.\n"
    "На балансе: {balance:,} Leor.\n"
    "Не хватает: {diff:,} Leor."
)
TEXT_INVALID_BOT_TYPE = "Неверный тип задания."
TEXT_SEND_SCREENSHOT_FIRST = "Сначала откройте задание из ленты."
TEXT_SEND_SCREENSHOT_PROMPT = "Отправьте скриншот в этот чат."
TEXT_CHECKS_BUTTON = "Чеки"
TEXT_OPEN_PUBLISH_TEXT = "Открыть публикацию"
TEXT_SCREENSHOT_BUTTON = "Отправить скриншот"
TEXT_NEXT_BUTTON = "Следующее"
TEXT_EDIT_COUNT_OR_REWARD = "Введите новое значение:"

# ─── Текст для скриншотов (уведомления заказчику) ───────────────────
TEXT_NEW_EVIDENCE = "Новое доказательство"
TEXT_EVIDENCE_CAMPAIGN = "Кампания: {campaign_title}"
TEXT_EVIDENCE_CATEGORY = "Категория: {category}"
TEXT_EVIDENCE_EXECUTOR = "Исполнитель: @{username}"
TEXT_SCREENSHOT_REACTION_TITLE = "Скриншот реакции"
TEXT_SCREENSHOT_BOT_TITLE = "Скриншот бота"
TEXT_BOT_TYPE_LABEL = "Тип: {bot_type}"
TEXT_PAYMENT_ERROR = "Ошибка оплаты. Обратитесь в поддержку."
TEXT_INSTRUCTION_EMPTY = "Инструкция не может быть пустой."
TEXT_CAMPAIGN_NOT_FOUND = "Кампания не найдена или у вас нет к ней доступа."
TEXT_CAMPAIGNS_LIST_HEADER = "Мои кампании:"
