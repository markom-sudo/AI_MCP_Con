import json
import asyncio
from datetime import datetime
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from core.mcp_client import ConcatMCPClient
from core.executor import JSONExecutor
from core.validator import PlanValidator


ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config" / "config.json"
WEB_DIR = ROOT / "web"
LOG_DIR = ROOT / "logs"
HISTORY_FILE = LOG_DIR / "history.jsonl"
LAST_LOG = LOG_DIR / "last_execution.json"

AUTOSAVE_INTERVAL = 300

client = None
executor = None
validator = None

execution_lock = asyncio.Lock()
autosave_task = None

execution_state = {
    "run_id": None,
    "status": "idle",
    "total_actions": 0,
    "completed_actions": 0,
    "percent": 0,
    "current_action": None,
    "elapsed_seconds": 0,
    "actions": [],
    "started_at": None,
    "finished_at": None
}



def now():
    return datetime.now().astimezone().isoformat()


def write_history(entry):
    LOG_DIR.mkdir(exist_ok=True)

    with HISTORY_FILE.open("a", encoding="utf-8") as f:
        f.write(
            json.dumps(entry, ensure_ascii=False, default=str) + "\n"
        )


async def perform_autosave(reason="scheduled"):
    if not client or not client.connected:
        return {"saved": False, "reason": "MCP tidak terhubung"}

    async with execution_lock:
        result = await client.autosave()

        if result.get("saved"):
            entry = {
                "type": "autosave",
                "status": "success",
                "reason": reason,
                "project": result.get("project"),
                "saved_at": result.get("saved_at")
            }
            write_history(entry)

        elif result.get("reason") not in (
            "Tidak ada perubahan",
            "Belum ada project aktif"
        ):
            entry = {
                "type": "autosave",
                "status": "failed",
                "reason": reason,
                "error": result.get("reason"),
                "timestamp": now()
            }
            write_history(entry)

        return result


async def autosave_loop():
    print("[AUTO SAVE] Scheduler aktif: interval 5 menit")

    while True:
        await asyncio.sleep(AUTOSAVE_INTERVAL)

        try:
            result = await perform_autosave("interval_5_minutes")

            if result.get("saved"):
                print("[AUTO SAVE] Berhasil")
            else:
                print(f"[AUTO SAVE] {result.get('reason')}")

        except asyncio.CancelledError:
            raise

        except Exception as error:
            print(f"[AUTO SAVE ERROR] {error}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    global client, executor, validator, autosave_task

    LOG_DIR.mkdir(exist_ok=True)

    client = ConcatMCPClient(CONFIG)
    executor = JSONExecutor(client)

    try:
        await client.connect()
        tools = await client.list_tools()

        validator = PlanValidator(tools, client.config)

        print(f"[OK] Concat MCP connected: {len(tools)} tools")

        autosave_task = asyncio.create_task(autosave_loop())

        yield

    finally:
        if autosave_task:
            autosave_task.cancel()

            try:
                await autosave_task
            except asyncio.CancelledError:
                pass

        if client and client.connected:
            try:
                result = await perform_autosave("server_shutdown")
                print(f"[SHUTDOWN SAVE] {result}")
            except Exception as error:
                print(f"[SHUTDOWN SAVE ERROR] {error}")

            await client.disconnect()


app = FastAPI(
    title="Gemini-JSON-MCP",
    version="0.3.0",
    lifespan=lifespan
)

app.mount(
    "/static",
    StaticFiles(directory=WEB_DIR),
    name="static"
)


class PlanRequest(BaseModel):
    plan: dict


class ExecuteRequest(BaseModel):
    plan: dict
    confirmed: bool = False


@app.get("/")
async def home():
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/status")
async def status():
    if not client or not client.connected:
        return {
            "connected": False,
            "tools": 0,
            "version": "0.3.0"
        }

    tools = await client.list_tools()

    return {
        "connected": True,
        "tools": len(tools),
        "application": "Gemini-JSON-MCP",
        "version": "0.3.0"
    }



@app.get("/api/progress")
async def get_execution_progress():
    return json.loads(json.dumps(execution_state, default=str))

@app.get("/api/autosave")
async def autosave_status():
    return {
        "enabled": True,
        "interval_seconds": AUTOSAVE_INTERVAL,
        "interval_minutes": AUTOSAVE_INTERVAL // 60,
        "project": client.project_path if client else None,
        "dirty": client.dirty if client else False,
        "last_saved_at": client.last_saved_at if client else None,
        "last_error": client.last_autosave_error if client else None
    }


@app.post("/api/autosave")
async def autosave_now():
    if not client or not client.connected:
        raise HTTPException(503, "Concat MCP belum terhubung")

    try:
        result = await perform_autosave("manual")
        return result
    except Exception as error:
        raise HTTPException(500, detail=str(error))


@app.get("/api/tools")
async def get_tools():
    if not client or not client.connected:
        raise HTTPException(503, "Concat MCP belum terhubung")

    tools = await client.list_tools()

    return {
        "count": len(tools),
        "tools": [
            {
                "name": tool.name,
                "description": tool.description or "",
                "inputSchema": tool.inputSchema or {}
            }
            for tool in tools
        ]
    }


@app.get("/api/history")
async def get_history():
    entries = []

    if HISTORY_FILE.exists():
        with HISTORY_FILE.open("r", encoding="utf-8") as f:
            for line in f:
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    continue

    return {
        "count": len(entries),
        "history": list(reversed(entries[-100:]))
    }


@app.get("/api/config")
async def get_config():
    settings = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    security = settings.get("security", {})

    return {
        "application": settings.get("application", {}),
        "server": settings.get("server", {}),
        "concat": {
            "executable": settings.get("concat", {}).get("executable"),
            "arguments": settings.get("concat", {}).get("arguments"),
            "working_directory": settings.get("concat", {}).get("working_directory")
        },
        "security": {
            "require_confirmation": security.get("require_confirmation", True),
            "allow_delete": security.get("allow_delete", False),
            "allow_export_overwrite": security.get("allow_export_overwrite", False),
            "allowed_paths": security.get("allowed_paths", [])
        }
    }


@app.post("/api/validate")
async def validate_plan(request: PlanRequest):
    if not validator:
        raise HTTPException(503, "Concat MCP belum terhubung")

    errors = validator.validate(request.plan)

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "actions": len(request.plan.get("actions", []))
        if isinstance(request.plan.get("actions"), list) else 0
    }


@app.post("/api/execute")
async def execute_plan(request: ExecuteRequest):
    global execution_state

    if not client or not client.connected:
        raise HTTPException(503, "Concat MCP belum terhubung")

    if client.config.get("security", {}).get(
        "require_confirmation", True
    ) and request.confirmed is not True:
        raise HTTPException(403, "Konfirmasi eksekusi wajib diberikan")

    async with execution_lock:
        errors = validator.validate(request.plan)

        if errors:
            raise HTTPException(
                400,
                detail={
                    "message": "JSON gagal validasi",
                    "errors": errors
                }
            )

        started = now()
        started_clock = asyncio.get_running_loop().time()

        execution_state = {
            "run_id": started,
            "status": "running",
            "total_actions": len(request.plan["actions"]),
            "completed_actions": 0,
            "percent": 0,
            "current_action": None,
            "elapsed_seconds": 0,
            "actions": [],
            "started_at": started,
            "finished_at": None
        }

        async def progress_callback(state):
            execution_state.update(state)
            execution_state["run_id"] = started
            execution_state["started_at"] = started
            execution_state["finished_at"] = None

        try:
            results = await executor.execute(
                request.plan,
                progress_callback=progress_callback
            )

            finished = now()

            execution_state["status"] = "success"
            execution_state["percent"] = 100
            execution_state["current_action"] = None
            execution_state["finished_at"] = finished
            execution_state["elapsed_seconds"] = round(
                asyncio.get_running_loop().time() - started_clock, 2
            )

            entry = {
                "started_at": started,
                "finished_at": finished,
                "status": "success",
                "actions": len(results),
                "actions_detail": execution_state["actions"],
                "duration_seconds": execution_state["elapsed_seconds"],
                "project": request.plan.get("project", ""),
                # Hasil lengkap ada di actions_detail[].result
                "results": [
                    {"tool": r["tool"], "status": r["status"]}
                    for r in results
                ]
            }

            LAST_LOG.write_text(
                json.dumps(
                    entry, indent=2, ensure_ascii=False, default=str
                ),
                encoding="utf-8"
            )

            write_history(entry)

            save_result = {
                "saved": False,
                "reason": "Tidak ada perubahan"
            }

            if client.dirty:
                save_result = await client.autosave()

                if save_result.get("saved"):
                    write_history({
                        "type": "autosave",
                        "status": "success",
                        "reason": "after_editing",
                        "project": save_result.get("project"),
                        "saved_at": save_result.get("saved_at")
                    })
                else:
                    write_history({
                        "type": "autosave",
                        "status": "failed",
                        "reason": "after_editing",
                        "error": save_result.get("reason"),
                        "timestamp": now()
                    })

            return {
                "success": True,
                "actions": len(results),
                "results": results,
                "autosave": save_result,
                "progress": execution_state,
                "log": str(LAST_LOG)
            }

        except Exception as error:
            finished = now()

            execution_state["status"] = "failed"
            execution_state["finished_at"] = finished
            execution_state["elapsed_seconds"] = round(
                asyncio.get_running_loop().time() - started_clock, 2
            )

            save_result = {
                "saved": False,
                "reason": "Tidak ada perubahan"
            }

            if client.dirty:
                try:
                    save_result = await client.autosave()
                except Exception as save_error:
                    save_result = {
                        "saved": False,
                        "reason": str(save_error)
                    }

            entry = {
                "started_at": started,
                "finished_at": finished,
                "status": "failed",
                "actions_detail": execution_state["actions"],
                "duration_seconds": execution_state["elapsed_seconds"],
                "project": request.plan.get("project", ""),
                "error": str(error),
                "autosave": save_result
            }

            write_history(entry)

            try:
                LAST_LOG.write_text(
                    json.dumps(
                        entry, indent=2, ensure_ascii=False, default=str
                    ),
                    encoding="utf-8"
                )
            except Exception:
                pass

            raise HTTPException(500, detail=str(error))
if __name__ == "__main__":
    settings = json.loads(CONFIG.read_text(encoding="utf-8-sig"))

    import uvicorn

    uvicorn.run(
        app,
        host=settings["server"]["host"],
        port=settings["server"]["port"]
    )
