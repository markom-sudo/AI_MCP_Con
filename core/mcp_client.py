import os
import json
from pathlib import Path
from datetime import datetime
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class ConcatMCPClient:
    MUTATING_TOOLS = {
        "project_set_video",
        "edit_apply",
        "clip_add",
        "clips_add_sequence",
        "clip_trim",
        "clips_split",
        "clips_move",
        "clips_move_to_new_lane",
        "clips_remove",
        "clip_update",
        "clip_masks",
        "mask_key_set",
        "clip_stabilize",
        "timeline_background",
        "timeline_linkage",
        "clip_transform",
        "clip_speed",
        "title_add",
        "title_style_words",
        "title_clear_word_styles",
        "captions_add",
        "keyframe_set",
        "keyframe_clear",
        "effect_layer_add",
        "effect_key_set",
        "track_add",
        "template_instantiate",
    }

    def __init__(self, config_path):
        self.config_path = Path(config_path)
        self.config = json.loads(
            self.config_path.read_text(encoding="utf-8-sig")
        )

        self.stack = AsyncExitStack()
        self.session = None
        self.connected = False

        self.project_path = None
        self.dirty = False
        self.last_saved_at = None
        self.last_autosave_error = None

    async def connect(self):
        if self.connected:
            return

        settings = self.config["concat"]

        env = os.environ.copy()
        env.update(settings.get("environment", {}))

        server = StdioServerParameters(
            command=settings["executable"],
            args=settings["arguments"],
            env=env,
            cwd=settings.get("working_directory")
        )

        read_stream, write_stream = await self.stack.enter_async_context(
            stdio_client(server)
        )

        self.session = await self.stack.enter_async_context(
            ClientSession(read_stream, write_stream)
        )

        await self.session.initialize()
        self.connected = True

        print("[OK] Connected to Concat MCP")

    async def list_tools(self):
        if not self.connected:
            raise RuntimeError("Concat MCP belum terhubung")

        result = await self.session.list_tools()
        return result.tools

    async def call_tool(self, name, arguments):
        if not self.connected:
            raise RuntimeError("Concat MCP belum terhubung")

        result = await self.session.call_tool(name, arguments)

        if result.isError:
            return result

        if name == "project_open":
            self.project_path = arguments.get("path")
            self.dirty = False
            self.last_autosave_error = None

        elif name == "project_save":
            self.dirty = False
            self.last_saved_at = datetime.now().astimezone().isoformat()
            self.last_autosave_error = None

        elif name == "project_close":
            self.project_path = None
            self.dirty = False

        elif name in self.MUTATING_TOOLS:
            self.dirty = True

        return result

    async def autosave(self):
        if not self.connected:
            return {"saved": False, "reason": "MCP tidak terhubung"}

        if not self.project_path:
            return {"saved": False, "reason": "Belum ada project aktif"}

        if not self.dirty:
            return {"saved": False, "reason": "Tidak ada perubahan"}

        result = await self.session.call_tool(
            "project_save",
            {"path": self.project_path}
        )

        if result.isError:
            self.last_autosave_error = str(result.content)
            return {
                "saved": False,
                "reason": self.last_autosave_error
            }

        self.dirty = False
        self.last_saved_at = datetime.now().astimezone().isoformat()
        self.last_autosave_error = None

        print(f"[AUTO SAVE] Project saved: {self.project_path}")

        return {
            "saved": True,
            "project": self.project_path,
            "saved_at": self.last_saved_at
        }

    async def disconnect(self):
        if self.connected:
            await self.stack.aclose()
            self.session = None
            self.connected = False
            print("[OK] Disconnected from Concat MCP")
