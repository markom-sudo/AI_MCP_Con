import json
import math
import time
import base64
import inspect
from pathlib import Path
from datetime import datetime


def to_jsonable(value):
    """Ubah objek apa pun (termasuk model pydantic milik MCP SDK) menjadi
    struktur yang aman untuk json.dumps dan JSONResponse."""
    if value is None or isinstance(value, (bool, int, str)):
        return value

    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)

    if isinstance(value, (bytes, bytearray)):
        return base64.b64encode(bytes(value)).decode("ascii")

    if hasattr(value, "model_dump"):
        try:
            return to_jsonable(
                value.model_dump(mode="json", by_alias=True)
            )
        except Exception:
            pass

    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}

    if isinstance(value, (list, tuple, set)):
        return [to_jsonable(v) for v in value]

    return str(value)


def serialize_tool_result(result):
    """Salin hasil asli CallToolResult dengan nama field aslinya:
    isError, content, structuredContent."""
    serialized = {
        "isError": bool(getattr(result, "isError", False)),
        "content": to_jsonable(getattr(result, "content", None)),
    }

    structured = getattr(result, "structuredContent", None)

    if structured is not None:
        serialized["structuredContent"] = to_jsonable(structured)

    try:
        json.dumps(serialized, allow_nan=False)
    except (TypeError, ValueError) as error:
        serialized = {
            "isError": serialized["isError"],
            "content": [{"type": "text", "text": str(
                getattr(result, "content", "")
            )}],
            "serializationWarning": str(error)
        }

    return serialized


def result_text(serialized):
    """Gabungkan semua blok teks dari hasil yang sudah diserialisasi."""
    content = serialized.get("content")

    if not isinstance(content, list):
        return ""

    return "\n".join(
        block["text"] for block in content
        if isinstance(block, dict)
        and block.get("type") == "text"
        and isinstance(block.get("text"), str)
    )


class JSONExecutor:

    def __init__(self, mcp_client):
        self.client = mcp_client
        self.last_progress = {}

    @staticmethod
    def timestamp():
        return datetime.now().astimezone().isoformat()

    async def notify(self, callback, state):
        self.last_progress = state.copy()

        if callback:
            result = callback(state.copy())
            if inspect.isawaitable(result):
                await result

    def load_plan(self, file_path):
        path = Path(file_path)

        with path.open("r", encoding="utf-8-sig") as f:
            plan = json.load(f)

        if not isinstance(plan, dict):
            raise ValueError("JSON plan harus berupa object")

        if not isinstance(plan.get("actions"), list):
            raise ValueError("Field actions harus berupa list")

        return plan

    async def execute(self, plan, progress_callback=None):
        actions = plan["actions"]
        total = len(actions)
        results = []

        tracker = [
            {
                "index": i,
                "tool": action.get("tool", "unknown"),
                "status": "pending",
                "started_at": None,
                "finished_at": None,
                "duration_seconds": None,
                "error": None,
                "result": None
            }
            for i, action in enumerate(actions, start=1)
        ]

        started = time.monotonic()

        def snapshot(status, current_action=None):
            completed = sum(
                1 for item in tracker
                if item["status"] == "success"
            )

            return {
                "status": status,
                "total_actions": total,
                "completed_actions": completed,
                "percent": 100 if total == 0 else round(
                    completed / total * 100
                ),
                "current_action": current_action,
                "elapsed_seconds": round(
                    time.monotonic() - started, 2
                ),
                "actions": [item.copy() for item in tracker]
            }

        await self.notify(
            progress_callback,
            snapshot("running")
        )

        for index, action in enumerate(actions):
            item = tracker[index]
            tool = action.get("tool")
            arguments = action.get("arguments", {})

            item["status"] = "running"
            item["started_at"] = self.timestamp()

            await self.notify(
                progress_callback,
                snapshot("running", tool)
            )

            action_started = time.monotonic()

            try:
                if not isinstance(tool, str):
                    raise ValueError(
                        f"Action {index + 1}: nama tool tidak valid"
                    )

                if not isinstance(arguments, dict):
                    raise ValueError(
                        f"Action {index + 1}: arguments harus object"
                    )

                print(
                    f"[{index + 1}/{total}] Executing: {tool}"
                )

                result = await self.client.call_tool(
                    tool, arguments
                )

                serialized = serialize_tool_result(result)

                # Hasil disimpan SEBELUM status/progress dikirim,
                # termasuk ketika tool mengembalikan isError.
                item["result"] = serialized

                if result.isError:
                    detail = result_text(serialized) or str(
                        serialized["content"]
                    )
                    raise RuntimeError(
                        f"Tool {tool} gagal: {detail}"
                    )

                results.append({
                    "tool": tool,
                    "status": "success",
                    "result": serialized
                })

                item["status"] = "success"

            except Exception as error:
                item["status"] = "failed"
                item["error"] = str(error)
                raise

            finally:
                item["finished_at"] = self.timestamp()
                item["duration_seconds"] = round(
                    time.monotonic() - action_started, 2
                )

                await self.notify(
                    progress_callback,
                    snapshot(
                        "failed" if item["status"] == "failed"
                        else "running",
                        tool
                    )
                )

        await self.notify(
            progress_callback,
            snapshot("success")
        )

        return results
