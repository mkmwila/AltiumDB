"""Background processing worker for the desktop application."""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import QThread, pyqtSignal

from .engine import MPN_COLUMN, ComponentEngine


class ProcessingThread(QThread):
    log_message = pyqtSignal(str)
    result_ready = pyqtSignal(str, object)
    failed = pyqtSignal(str, str)

    def __init__(
        self, config: dict[str, Any], operation: str, payload: dict[str, Any]
    ) -> None:
        super().__init__()
        self.config = config
        self.operation = operation
        self.payload = payload

    def run(self) -> None:
        engine: ComponentEngine | None = None
        try:
            engine = ComponentEngine(
                database_url=self.config["database_url"],
                client_id=self.config["client_id"],
                client_secret=self.config["client_secret"],
                user=self.config["user"],
                company_name=self.config["company_name"],
                library_path=self.config["library_path"],
                footprint_path=self.config["footprint_path"],
            )
            if self.operation in {"search", "refresh"}:
                result = engine.fetch_components(
                    self.payload["keyword"], self.log_message.emit
                )
            elif self.operation == "manual_context":
                result = engine.manual_entry_context()
            elif self.operation == "lookup":
                mpn = self.payload["mpn"]
                exact = engine.find_components(mpn)
                result = {
                    "exact": exact,
                    "similar": (
                        [] if exact else engine.find_close_components(mpn)
                    ),
                    "query": mpn,
                }
            elif self.operation == "check_duplicate":
                component = self.payload["component"]
                result = engine.component_exists(
                    str(component.get("_table_name") or ""),
                    str(component.get(MPN_COLUMN) or ""),
                )
            elif self.operation == "browse_tables":
                result = engine.component_tables()
            elif self.operation == "browse_page":
                result = engine.browse_components(
                    self.payload["table_name"],
                    offset=self.payload["offset"],
                    page_size=self.payload["page_size"],
                )
            elif self.operation == "browse_record":
                result = engine.get_component(
                    self.payload["table_name"], self.payload["mpn"]
                )
            elif self.operation == "verify":
                result = engine.verify_component(
                    self.payload["table_name"],
                    self.payload["mpn"],
                    self.payload["required_fields"],
                    self.payload["editable_values"],
                    self.log_message.emit,
                )
            elif self.operation in {"save", "update"}:
                result = engine.save_component(
                    self.payload["component"],
                    update_existing=self.operation == "update",
                    overwrite_existing=bool(
                        self.payload.get("overwrite_existing", False)
                    ),
                    log=self.log_message.emit,
                )
            elif self.operation == "delete":
                table_name = self.payload["table_name"]
                mpn = self.payload["mpn"]
                result = {
                    "deleted": engine.delete_component(table_name, mpn),
                    "table_name": table_name,
                    "mpn": mpn,
                }
            else:
                raise ValueError(f"Unknown processing operation: {self.operation}")
            self.result_ready.emit(self.operation, result)
        except Exception as exc:
            self.failed.emit(self.operation, str(exc))
        finally:
            if engine is not None:
                engine.close()
