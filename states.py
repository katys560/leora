from aiogram.fsm.state import State, StatesGroup


class MainStates(StatesGroup):
    WAITING_CATEGORY = State()
    WAITING_REJECTION = State()


class CreateCampaignStates(StatesGroup):
    WAITING_OBJECT = State()
    WAITING_TOTAL_COUNT = State()
    WAITING_REACTIONS = State()
    WAITING_REWARD = State()
    WAITING_INSTRUCTION = State()
    WAITING_CONFIRMATION = State()


class ViewsStates(StatesGroup):
    WAITING_SCREENSHOT = State()


class ReactionStates(StatesGroup):
    WAITING_SCREENSHOT = State()


class BotTaskStates(StatesGroup):
    WAITING_SCREENSHOT = State()


class PurchaseStates(StatesGroup):
    WAITING_CUSTOM_AMOUNT = State()
    CONFIRMING = State()


class EditCampaignStates(StatesGroup):
    WAITING_EDIT_ACTION = State()
    WAITING_NEW_COUNT = State()
    WAITING_NEW_REWARD = State()
