from aiogram import Router
from aiogram.enums import ParseMode

from .start import router as start_router
from .earnings import router as earnings_router
from .promotion import router as promotion_router
from .views import router as views_router
from .reactions import router as reactions_router
from .bots import router as bots_router
from .boost import router as boost_router
from .payment import router as payment_router

# Главный роутер
root_router = Router()

# Регистрируем все под-роутеры
root_router.include_routers(
    start_router,
    earnings_router,
    promotion_router,
    views_router,
    reactions_router,
    bots_router,
    boost_router,
    payment_router,
)
