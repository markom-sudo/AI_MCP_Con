import asyncio
from pathlib import Path
from mcp_client import ConcatMCPClient

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "config.json"

async def main():
    client = ConcatMCPClient(CONFIG)

    try:
        await client.connect()

        tools = await client.list_tools()

        print(f"\nBerhasil membaca {len(tools)} tools:\n")

        for tool in tools:
            print(f"- {tool.name}: {tool.description or 'No description'}")

    except Exception as e:
        print(f"\n[ERROR] {type(e).__name__}: {e}")

    finally:
        await client.disconnect()

if __name__ == "__main__":
    asyncio.run(main())
