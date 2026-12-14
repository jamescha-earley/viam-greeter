"""Print the machine's resources. Reads the connection settings from the
environment (see .env.example): set -a; source .env; set +a
"""
import asyncio

from greeter import connect


async def main():
    async with await connect() as machine:
        print("Resources:")
        for name in machine.resource_names:
            print(f"  {name.subtype}: {name.name}")


if __name__ == "__main__":
    asyncio.run(main())
