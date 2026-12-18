import os
from pathlib import Path


class PlanValidator:
    PATH_KEYS = {
        "path",
        "file",
        "filepath",
        "directory",
        "output",
        "outputpath",
        "output_path",
    }

    def __init__(self, tools, config):
        self.tools = {tool.name: tool for tool in tools}
        self.config = config
        self.security = config.get("security", {})

        self.allowed_paths = [
            Path(p).resolve()
            for p in self.security.get("allowed_paths", [])
        ]

    def validate(self, plan):
        errors = []

        if not isinstance(plan, dict):
            return ["Plan harus berupa JSON object"]

        actions = plan.get("actions")

        if not isinstance(actions, list) or not actions:
            return ["Field actions harus berupa list yang tidak kosong"]

        for index, action in enumerate(actions, start=1):
            prefix = f"Action {index}"

            if not isinstance(action, dict):
                errors.append(f"{prefix}: harus berupa object")
                continue

            tool_name = action.get("tool")
            arguments = action.get("arguments", {})

            if not isinstance(tool_name, str):
                errors.append(f"{prefix}: nama tool tidak valid")
                continue

            if tool_name not in self.tools:
                errors.append(f"{prefix}: tool '{tool_name}' tidak dikenal")
                continue

            if not isinstance(arguments, dict):
                errors.append(f"{prefix}: arguments harus berupa object")
                continue

            if not self._check_permission(tool_name, arguments):
                errors.append(
                    f"{prefix}: tool '{tool_name}' ditolak kebijakan keamanan"
                )
                continue

            schema = self.tools[tool_name].inputSchema or {}

            errors.extend(
                self._validate_schema(arguments, schema, prefix)
            )

            errors.extend(
                self._validate_paths(arguments, prefix)
            )

        return errors

    def _check_permission(self, tool_name, arguments):
        if tool_name == "project_close":
            return arguments.get("save") is True

        if not self.security.get("allow_delete", False):
            if tool_name == "clips_remove":
                return False

        return True

    def _validate_paths(self, arguments, prefix):
        errors = []

        for key, value in arguments.items():
            normalized_key = key.lower()

            if normalized_key in self.PATH_KEYS and isinstance(value, str):
                if not self.allowed_paths:
                    errors.append(
                        f"{prefix}: tidak ada allowed_paths yang dikonfigurasi"
                    )
                    continue

                try:
                    candidate = Path(value)

                    if not candidate.is_absolute():
                        errors.append(
                            f"{prefix}: path '{key}' harus berupa absolute path"
                        )
                        continue

                    candidate = candidate.resolve()

                    allowed = False

                    for root in self.allowed_paths:
                        try:
                            if os.path.commonpath(
                                [str(candidate), str(root)]
                            ).lower() == str(root).lower():
                                allowed = True
                                break
                        except ValueError:
                            continue

                    if not allowed:
                        errors.append(
                            f"{prefix}: akses ke lokasi di luar allowed_paths "
                            f"ditolak: {value}"
                        )

                except (OSError, ValueError) as error:
                    errors.append(
                        f"{prefix}: path '{key}' tidak valid: {error}"
                    )

            elif isinstance(value, dict):
                errors.extend(self._validate_paths(value, prefix))

            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        errors.extend(self._validate_paths(item, prefix))

        return errors

    def _validate_schema(self, value, schema, path):
        errors = []
        expected_type = schema.get("type")

        if expected_type == "object":
            if not isinstance(value, dict):
                return [f"{path}: harus berupa object"]

            for key in schema.get("required", []):
                if key not in value:
                    errors.append(
                        f"{path}: parameter wajib '{key}' belum diisi"
                    )

            properties = schema.get("properties", {})

            for key, item in value.items():
                if key not in properties:
                    if schema.get("additionalProperties") is False:
                        errors.append(
                            f"{path}: parameter '{key}' tidak dikenal"
                        )
                    continue

                errors.extend(
                    self._validate_schema(
                        item,
                        properties[key],
                        f"{path}.{key}"
                    )
                )

        elif expected_type == "array":
            if not isinstance(value, list):
                return [f"{path}: harus berupa array"]

            for i, item in enumerate(value):
                errors.extend(
                    self._validate_schema(
                        item,
                        schema.get("items", {}),
                        f"{path}[{i}]"
                    )
                )

        elif expected_type == "string":
            if not isinstance(value, str):
                errors.append(f"{path}: harus berupa string")

        elif expected_type == "integer":
            if isinstance(value, bool) or not isinstance(value, int):
                errors.append(f"{path}: harus berupa integer")

        elif expected_type == "number":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                errors.append(f"{path}: harus berupa angka")

        elif expected_type == "boolean":
            if not isinstance(value, bool):
                errors.append(f"{path}: harus berupa boolean")

        if "enum" in schema and value not in schema["enum"]:
            errors.append(f"{path}: nilai harus salah satu dari {schema['enum']}")

        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if "minimum" in schema and value < schema["minimum"]:
                errors.append(f"{path}: nilai di bawah minimum {schema['minimum']}")

            if "maximum" in schema and value > schema["maximum"]:
                errors.append(f"{path}: nilai melebihi maksimum {schema['maximum']}")

        if isinstance(value, str):
            if "minLength" in schema and len(value) < schema["minLength"]:
                errors.append(f"{path}: teks terlalu pendek")

            if "maxLength" in schema and len(value) > schema["maxLength"]:
                errors.append(f"{path}: teks terlalu panjang")

        return errors
