from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    bot_token: str
    database_url: str = "sqlite+aiosqlite:///./leora.db"

    rate_algo: str = "default"
    special_rate_start_hour: int = 12
    special_rate_timezone: str = "Europe/Moscow"
    preset_packages: list[tuple[int, str]] = [
        (10_000, "10 000"),
        (50_000, "50 000"),
        (100_000, "100 000"),
        (500_000, "500 000"),
    ]
    bonus_rounding: str = "round"
    subscription_renewal_policy: str = "continue"
    negative_balance_policy: str = "freeze_to_zero"

    base_rate: float = 2.20
    min_rate: float = 2.20
    max_rate: float = 2.80
    rate_update_interval_hours: int = 72

    special_rate: float = 1.30
    special_rate_duration_minutes: int = 40
    special_rate_frequency_days: int = 30

    stars_currency: str = "XTR"
    min_purchase: int = 10_000

    subscription_control_days: int = 7
    subscription_recovery_hours: int = 24
    bot_task_max_minutes: int = 60
    bot_simple_start_max_minutes: int = 10

    items_per_page: int = 8

    # Рекомендуемые награды по категориям (Leor за выполнение)
    recommended_rewards: dict[str, int] = {
        "channel": 500,
        "group": 400,
        "views": 300,
        "reactions": 350,
        "bots": 500,
        "bot_task": 600,
        "boost": 800,
    }

    class Config:
        env_file = ".env"


settings = Settings()


def get_preset_packages() -> list[tuple[int, str]]:
    return settings.preset_packages
