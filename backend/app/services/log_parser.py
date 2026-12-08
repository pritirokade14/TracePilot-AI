
import json
import re
from datetime import datetime, timezone
from typing import Any

from app.schemas.log import ParsedLog


LOG_PATTERN = re.compile(
    r"^(?P<timestamp>\d{4}-\d{2}-\d{2}[T ][\d:.]+(?:Z|[+-]\d{2}:\d{2})?)"
    r"\s+(?P<level>TRACE|DEBUG|INFO|WARN|WARNING|ERROR|CRITICAL|FATAL)"
    r"\s+(?:(?:\[(?P<bracket_service>[^\]]+)\])|(?P<service>\S+))"
    r"\s*[-:]?\s*(?P<message>.*)$",
    re.IGNORECASE,
)

LEVEL_MAP = {
    "WARNING": "WARN",
    "FATAL": "CRITICAL",
}


def normalize_level(level: str) -> str:
    normalized = level.strip().upper()
    return LEVEL_MAP.get(normalized, normalized)


def parse_timestamp(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ValueError("Timestamp must be a string")

    normalized = value.strip()

    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"

    parsed = datetime.fromisoformat(normalized)

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)

    return parsed


def parse_json_line(line: str) -> ParsedLog:
    data = json.loads(line)

    if not isinstance(data, dict):
        raise ValueError("JSON log entry must be an object")

    timestamp = data.get("timestamp") or data.get("@timestamp")
    level = data.get("level") or data.get("severity")
    message = data.get("message")

    if not timestamp or not level or not message:
        raise ValueError(
            "JSON log requires timestamp, level, and message"
        )

    if not isinstance(level, str) or not isinstance(message, str):
        raise ValueError("Level and message must be strings")

    service = data.get("service_name") or data.get("service")

    if service is not None and not isinstance(service, str):
        raise ValueError("Service name must be a string")

    return ParsedLog(
        timestamp=parse_timestamp(timestamp),
        level=normalize_level(level),
        service_name=service,
        message=message.strip(),
    )


def parse_text_line(line: str) -> ParsedLog:
    match = LOG_PATTERN.match(line.strip())

    if not match:
        raise ValueError("Unrecognized log format")

    values = match.groupdict()

    timestamp = parse_timestamp(values["timestamp"])
    service = values["bracket_service"] or values["service"]

    return ParsedLog(
        timestamp=timestamp,
        level=normalize_level(values["level"]),
        service_name=service,
        message=values["message"].strip(),
    )


def parse_log_content(
    content: str,
    file_extension: str,
) -> tuple[list[ParsedLog], list[dict[str, Any]], int]:
    extension = file_extension.lower().lstrip(".")

    if extension not in {"log", "txt", "json"}:
        raise ValueError("Only .log, .txt, and .json files are supported")

    lines = content.splitlines()
    parsed_logs: list[ParsedLog] = []
    rejected_lines: list[dict[str, Any]] = []

    if extension == "json":
        stripped = content.strip()

        if not stripped:
            return [], [], 0

        try:
            document = json.loads(stripped)
        except json.JSONDecodeError:
            document = None

        if isinstance(document, list):
            records = document
        elif isinstance(document, dict):
            records = [document]
        else:
            records = lines

        for index, record in enumerate(records, start=1):
            try:
                if isinstance(record, dict):
                    record = json.dumps(record)

                parsed_logs.append(parse_json_line(record))
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                rejected_lines.append(
                    {"line": index, "reason": str(exc)}
                )

        return parsed_logs, rejected_lines, len(lines)

    for index, line in enumerate(lines, start=1):
        if not line.strip():
            continue

        try:
            parsed_logs.append(parse_text_line(line))
        except (ValueError, TypeError) as exc:
            rejected_lines.append(
                {"line": index, "reason": str(exc)}
            )

    return parsed_logs, rejected_lines, len(lines)
