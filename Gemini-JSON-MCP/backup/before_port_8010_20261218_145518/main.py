import asyncio
import sys
import json
from pathlib import Path

from core.mcp_client import ConcatMCPClient
from core.executor import JSONExecutor
from core.validator import PlanValidator

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config" / "config.json"
LOG_DIR = ROOT / "logs"


async def main():
    LOG_DIR.mkdir(exist_ok=True)

    plan_path = (
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else ROOT / "temp" / "test_plan.json"
    )

    client = ConcatMCPClient(CONFIG)
    executor = JSONExecutor(client)

    try:
        plan = executor.load_plan(plan_path)

        print("\n========== GEMINI-JSON-MCP ==========")
        print(f"Project : {plan.get('project', 'Unknown')}")
        print(f"Actions : {len(plan['actions'])}")
        print("====================================\n")

        await client.connect()

        tools = await client.list_tools()
        validator = PlanValidator(
            tools,
            client.config
        )

        print("[VALIDATION] Memeriksa JSON plan...")

        errors = validator.validate(plan)

        if errors:
            print("\n[REJECTED] JSON tidak lolos validasi:\n")

            for error in errors:
                print(f"- {error}")

            return

        print("[OK] Semua tindakan lolos validasi.\n")

        for i, action in enumerate(plan["actions"], 1):
            print(f"{i}. {action.get('tool')}")
            print(
                json.dumps(
                    action.get("arguments", {}),
                    indent=2,
                    ensure_ascii=False
                )
            )

        confirm = input(
            "\nJalankan semua tindakan? (y/n): "
        )

        if confirm.lower() != "y":
            print("[CANCELLED] Tidak ada tindakan dijalankan.")
            return

        results = await executor.execute(plan)

        log_file = LOG_DIR / "last_execution.json"

        log_file.write_text(
            json.dumps(
                results,
                indent=2,
                ensure_ascii=False
            ),
            encoding="utf-8"
        )

        print("\n[SUCCESS] Semua tindakan selesai.")
        print(f"Log: {log_file}")

    except Exception as error:
        print(f"\n[ERROR] {type(error).__name__}: {error}")

    finally:
        await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
