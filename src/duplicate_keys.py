"""Detect, report and remove duplicate keys in lang files."""
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from src.config import settings
from src.log import logger


@dataclass
class DuplicateKeyInfo:
	key: str
	occurrences: list[tuple[int, str]]  # (0-based line index, value)


def _is_normal_line(stripped: str) -> bool:
	return bool(stripped) and not stripped.startswith("#") and "=" in stripped


def find_duplicate_keys(lines: list[str]) -> list[DuplicateKeyInfo]:
	"""Return duplicate normal keys with all of their occurrences."""
	occurrences: dict[str, list[tuple[int, str]]] = {}
	for idx, line in enumerate(lines):
		stripped = line.strip()
		if not _is_normal_line(stripped):
			continue
		key, value = stripped.split("=", 1)
		occurrences.setdefault(key, []).append((idx, value))

	return [
		DuplicateKeyInfo(key=key, occurrences=items)
		for key, items in occurrences.items()
		if len(items) > 1
	]


def deduplicate_lines(lines: list[str], duplicates: list[DuplicateKeyInfo]) -> list[str]:
	"""Keep only the last occurrence (largest line index) of each duplicate key."""
	keep_last = {
		info.key: max(idx for idx, _ in info.occurrences)
		for info in duplicates
	}

	result: list[str] = []
	for idx, line in enumerate(lines):
		stripped = line.strip()
		if _is_normal_line(stripped):
			key = stripped.split("=", 1)[0]
			if key in keep_last and keep_last[key] != idx:
				continue
		result.append(line)
	return result


class DuplicateKeyReporter:
	"""Log duplicate key summaries and write the detailed report file."""

	def __init__(self):
		self._file_reports: list[tuple[str, list[str]]] = []

	@staticmethod
	def _format_lines(indices: list[int]) -> str:
		lines = [idx + 1 for idx in indices]
		if len(lines) == 2:
			return f"line {lines[0]} and line {lines[1]}"
		return f"lines {', '.join(str(_) for _ in lines)}"

	def add(self, source: str, duplicates: list[DuplicateKeyInfo]) -> None:
		report_messages: list[str] = []
		for info in duplicates:
			items = info.occurrences
			unique_values = list(dict.fromkeys(value for _, value in items))

			if len(unique_values) == 1:
				lines_text = "/".join(str(idx + 1) for idx, _ in items)
				logger.bind(filepath=source).info(
					f"Auto-removed duplicate key '{info.key}' at line {lines_text} "
					f"('{unique_values[0]}')"
				)
				report_messages.append(
					f"[INFO] Auto-removed duplicate key '{info.key}' duplicated at "
					f"{self._format_lines([idx for idx, _ in items])}; "
					f"all texts are identical ('{unique_values[0]}')"
				)
			else:
				lines_text = "/".join(str(idx + 1) for idx, _ in items)
				logger.bind(filepath=source).warning(
					f"Auto-removed duplicate key '{info.key}' at line {lines_text} "
					f"with {len(unique_values)} different texts; see duplicate-key report"
				)
				report_messages.append("\n".join([
					f"[WARNING] Auto-removed duplicate key '{info.key}' with {len(unique_values)} different texts:",
					*[
						f"  - Line {idx + 1}: {value}"
						for idx, value in items
					],
				]))

		if report_messages:
			self._file_reports.append((source, report_messages))

	def flush(self, name: str | None = None) -> Path | None:
		if not self._file_reports:
			return None

		now = datetime.now()
		report_dir = settings.filepath.root / settings.filepath.data / "duplicate-keys"
		report_dir.mkdir(parents=True, exist_ok=True)
		stem = "duplicate-keys"
		if name:
			safe_name = re.sub(r'[<>:"/\\|?*]', "_", name).strip()
			if safe_name:
				stem = f"duplicate-keys-{safe_name}"
		timestamp = now.strftime('%Y%m%d-%H%M%S')
		report_path = report_dir / f"{stem}-{timestamp}.txt"
		index = 1
		while report_path.exists():
			report_path = report_dir / f"{stem}-{timestamp}-{index}.txt"
			index += 1

		report_lines = [
			"Duplicate key report",
			f"Generated at: {now.strftime('%Y-%m-%d %H:%M:%S')}",
			"",
		]
		for source, messages in self._file_reports:
			report_lines.append(f"[{source}]")
			report_lines.extend(messages)
			report_lines.append("")
		report_path.write_text("\n".join(report_lines), encoding="utf-8")

		logger.info(
			f"All duplicate key information has been additionally written to {report_path}; "
			f"please submit it to the mod author manually to help fix it."
		)
		self._file_reports.clear()
		return report_path

	def finish(self) -> Path | None:
		return self.flush()


def preprocess_lang_file(filepath: Path, lines: list[str], source: str, reporter: DuplicateKeyReporter) -> list[str]:
	"""Detect duplicates, report them and rewrite the source file without duplicate lines."""
	duplicates = find_duplicate_keys(lines)
	if not duplicates:
		return lines

	reporter.add(source, duplicates)
	cleaned = deduplicate_lines(lines, duplicates)

	try:
		raw = filepath.read_bytes()
		newline = "\r\n" if b"\r\n" in raw else "\n"
		content = (
			[line.replace("\r\n", "\n").replace("\n", newline) for line in cleaned]
			if newline == "\r\n" else cleaned
		)
		with open(filepath, "w", encoding="utf-8", newline="") as fp:
			fp.writelines(content)
	except OSError as e:
		logger.bind(filepath=source).error(f"Failed to write deduplicated file: {e}")

	return cleaned


__all__ = [
	"DuplicateKeyInfo",
	"find_duplicate_keys",
	"deduplicate_lines",
	"DuplicateKeyReporter",
	"preprocess_lang_file",
]
