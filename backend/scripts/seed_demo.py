"""Create the demo workspace, or restore it. Usage: python -m scripts.seed_demo [--if-missing]"""

import argparse
import asyncio

from app.db.session import dispose_engine, session_factory
from app.models import Organization
from app.services.catalog import sync_metric_definitions
from app.services.demo import DEMO_ORG_ID, reset_demo


async def main(*, if_missing: bool) -> None:
    async with session_factory()() as session:
        await sync_metric_definitions(session)
        existing = await session.get(Organization, DEMO_ORG_ID)
        if if_missing and existing:
            print("The demo workspace already exists.")
            return
    await reset_demo()
    await dispose_engine()
    print("Demo workspace ready. Choose “Open the demo” on the sign-in page.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--if-missing", action="store_true", help="do nothing when the workspace exists")
    asyncio.run(main(if_missing=parser.parse_args().if_missing))
