"""One command for setup: roles, databases, migrations, demo data. Safe to re-run.

With --keep-demo, demo data that is already there stays. Hosted starts use it to save time.
"""

import asyncio
import sys

import asyncpg
from alembic import command

from app.core.config import AdminSettings, get_admin_settings
from app.db.migrations import alembic_config
from app.devtools.provision import provision
from app.devtools.seed_demo import has_demo, seed_demo


def run_setup(settings: AdminSettings, *, keep_demo: bool = False) -> dict[str, int]:
    if not asyncio.run(provision(settings)):
        print("Note: this admin is not a superuser, so two extra locks are off.")
        print("docs/DEPLOY.md, 'What is different', explains what that means.")
    command.upgrade(alembic_config(), "head")
    if keep_demo and asyncio.run(has_demo(settings)):
        return {}
    return asyncio.run(seed_demo(settings))


def main() -> None:
    settings = get_admin_settings()
    try:
        counts = run_setup(settings, keep_demo="--keep-demo" in sys.argv[1:])
    except asyncpg.InvalidPasswordError:
        sys.exit("PostgreSQL refused the login. See docs/TROUBLESHOOTING.md, 'Wrong password'.")
    except (OSError, TimeoutError):
        sys.exit(
            f"No PostgreSQL at {settings.db_host}:{settings.db_port}. "
            "Is it running? See docs/TROUBLESHOOTING.md"
        )
    print("Setup finished. Demo rows:" if counts else "Setup finished. Demo data kept.")
    for table, count in counts.items():
        print(f"  {table:<12} {count:>7,}")


if __name__ == "__main__":
    main()
