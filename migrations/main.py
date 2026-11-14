
import os

from alembic import command
from alembic.config import Config


def main():
    alembic_cfg = Config("alembic.ini")

    database_url = os.getenv("DATABASE_URL")

    if database_url:
        alembic_cfg.set_main_option(
            "sqlalchemy.url",
            database_url.replace("%", "%%")
        )

    command.upgrade(alembic_cfg, "head")

    print("Database migrations applied successfully!")


if __name__ == "__main__":
    main()
