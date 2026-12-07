"""PyQt6 interface for Altium DbLib Manager."""

from __future__ import annotations

import json
import math
import ntpath
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import qdarktheme
from PyQt6.QtCore import QSettings, QRectF, QStandardPaths, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QCloseEvent,
    QFont,
    QFontMetrics,
    QPainter,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QApplication,
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QPlainTextEdit,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import SQLAlchemyError

from . import __version__
from .engine import (
    BASELINE_SCHEMA,
    DEFAULT_COMPANY_NAME,
    MPN_COLUMN,
    company_part_number_column,
    default_component_comment,
    is_valid_new_table_name,
    resolve_company_part_number_column,
)
from .manufacturer_defaults import merge_default_manufacturers
from .worker import ProcessingThread


APP_ORGANIZATION = "AltiumDbLibManager"
APP_NAME = "Altium DbLib Manager"
CREATE_TABLE_OPTION = "Create new table..."
CREATE_TABLE_OPTION_DATA = "__create_new_table__"
ADD_MANUFACTURER_OPTION = "Add new manufacturer..."
ADD_MANUFACTURER_OPTION_DATA = "__add_new_manufacturer__"
DEFAULT_DATABASE_URL = ""
REQUIRED_COMPONENT_FIELDS = (
    "Library Path",
    "Library Ref",
    "Footprint Path",
    "Footprint Ref",
    "Manufacturer",
    "Lifecycle",
)
BASELINE_COLUMN_NAMES = {name for name, _ in BASELINE_SCHEMA}
EDITABLE_COMPONENT_FIELDS = (
    MPN_COLUMN,
    "Manufacturer",
    "Lifecycle",
    "Library Path",
    "Library Ref",
    "Footprint Path",
    "Footprint Ref",
    "Description",
    "Comment",
    "Notes",
    "Package",
    "Height",
    "Mounting Type",
    "Min Operating Temperature",
    "Max Operating Temperature",
    "Datasheet Link",
    "Image Link",
    "Supplier 1",
    "Supplier Part Number 1",
    "Supplier 2",
    "Supplier Part Number 2",
    "Sim File",
    "Sim Kind",
    "Sim SubKind",
    "Sim Spice Prefix",
    "Sim Model Name",
    "Sim Netlist",
    "Sim Description",
    "Sim Parameters",
    "Sim Excluded Parts",
)
ALWAYS_VISIBLE_COMPONENT_FIELDS = {
    "Comment",
    "Supplier 1",
    "Supplier Part Number 1",
    "Supplier 2",
    "Supplier Part Number 2",
    "Notes",
    "Sim File",
    "Sim Kind",
    "Sim SubKind",
    "Sim Spice Prefix",
    "Sim Model Name",
    "Sim Netlist",
    "Sim Description",
    "Sim Parameters",
    "Sim Excluded Parts",
}
MULTILINE_COMPONENT_FIELDS = {
    "Notes",
    "Sim Netlist",
    "Sim Description",
    "Sim Parameters",
}


def _append_category_folder(base_path: str, folder: str) -> str:
    base_path = base_path.strip()
    folder = folder.strip().strip("\\/")
    if not base_path or not folder:
        return base_path
    if ntpath.basename(ntpath.normpath(base_path)).casefold() == folder.casefold():
        return base_path
    return ntpath.join(base_path, folder)


def _company_logo_pixmap(
    path: str, width: int, height: int, company_name: str
) -> QPixmap:
    pixmap = QPixmap(path) if path else QPixmap()
    if pixmap.isNull():
        pixmap = QPixmap(width, height)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = min(width, height)
        border_width = max(2.0, size * 0.055)
        badge_rect = QRectF(
            border_width,
            border_width,
            width - border_width * 2,
            height - border_width * 2,
        )
        painter.setPen(QPen(QColor("#00D9FF"), border_width))
        painter.setBrush(QColor("#173B59"))
        painter.drawEllipse(badge_rect)

        font = QFont("Segoe UI")
        font.setBold(True)
        text_rect = badge_rect.adjusted(
            border_width + 3,
            border_width + 2,
            -border_width - 3,
            -border_width - 2,
        )
        text = company_name.strip() or "Company"
        flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
        words = text.split()
        max_font_size = max(9, int(size * 0.17))
        ellipse_rx = badge_rect.width() / 2
        ellipse_ry = badge_rect.height() / 2
        for font_size in range(max_font_size, 5, -1):
            font.setPixelSize(font_size)
            metrics = QFontMetrics(font)
            lines: list[str] = []
            current_line = ""
            fits_width = True
            for word in words:
                if metrics.horizontalAdvance(word) > text_rect.width():
                    fits_width = False
                    break
                candidate = f"{current_line} {word}".strip()
                if current_line and (
                    metrics.horizontalAdvance(candidate) > text_rect.width()
                ):
                    lines.append(current_line)
                    current_line = word
                else:
                    current_line = candidate
            if current_line:
                lines.append(current_line)
            text_height = len(lines) * metrics.lineSpacing()
            if not fits_width or text_height > text_rect.height():
                continue
            half_height = text_height / 2
            ellipse_ratio = min(1.0, half_height / ellipse_ry)
            max_line_width = max(
                (metrics.horizontalAdvance(line) for line in lines),
                default=0,
            )
            available_width = (
                2
                * ellipse_rx
                * math.sqrt(max(0.0, 1 - ellipse_ratio**2))
            )
            if max_line_width <= available_width:
                break
        painter.setFont(font)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(
            text_rect,
            flags,
            text,
        )
        painter.end()
        return pixmap
    return pixmap.scaled(
        width,
        height,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )


def _lifecycle_warning_status(lifecycle: str) -> str | None:
    normalized = re.sub(r"[^a-z0-9]+", " ", lifecycle.casefold()).strip()
    words = normalized.split()
    if "obsolete" in words:
        return "obsolete"
    if "nrnd" in "".join(words) or "not recommended for new design" in normalized:
        return "NRND (not recommended for new designs)"
    return None


def _record_company_part_number_column(
    record: dict[str, Any], company_short_name: str
) -> str:
    column = resolve_company_part_number_column(list(record), company_short_name)
    return column if column in record else "Excelitas Part Number"


class ManufacturerListDialog(QDialog):
    def __init__(self, names: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Manage manufacturers")
        self.resize(420, 460)
        self.list_widget = QListWidget()
        self.list_widget.addItems(names)
        add_button = QPushButton("Add")
        add_button.clicked.connect(self._add_name)
        remove_button = QPushButton("Remove")
        remove_button.clicked.connect(self._remove_name)
        name_actions = QHBoxLayout()
        name_actions.addWidget(add_button)
        name_actions.addWidget(remove_button)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Canonical manufacturer names"))
        layout.addWidget(self.list_widget, 1)
        layout.addLayout(name_actions)
        layout.addWidget(buttons)

    def _add_name(self) -> None:
        name, accepted = QInputDialog.getText(
            self, "Add manufacturer", "Canonical manufacturer name:"
        )
        name = name.strip()
        if not accepted:
            return
        if not name:
            QMessageBox.information(self, "Manufacturers", "Enter a name.")
            return
        if any(
            self.list_widget.item(index).text().casefold() == name.casefold()
            for index in range(self.list_widget.count())
        ):
            QMessageBox.information(
                self, "Manufacturers", "That manufacturer is already listed."
            )
            return
        self.list_widget.addItem(name)
        items = sorted(
            [
                self.list_widget.item(index).text()
                for index in range(self.list_widget.count())
            ],
            key=str.casefold,
        )
        self.list_widget.clear()
        self.list_widget.addItems(items)

    def _remove_name(self) -> None:
        row = self.list_widget.currentRow()
        if row >= 0:
            self.list_widget.takeItem(row)

    def names(self) -> list[str]:
        return [
            self.list_widget.item(index).text()
            for index in range(self.list_widget.count())
        ]


class ConnectionProfileDialog(QDialog):
    def __init__(
        self, profile: dict[str, str], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Database connection")
        self.resize(500, 300)
        self.name_input = QLineEdit(profile.get("name", ""))
        self.server_input = QLineEdit()
        self.server_input.setPlaceholderText("e.g. 10.0.0.250")
        self.port_input = QSpinBox()
        self.port_input.setRange(1, 65535)
        self.port_input.setValue(3306)
        self.username_input = QLineEdit()
        self.password_input = QLineEdit()
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.schema_input = QComboBox()
        self.schema_input.addItem("Test connection to load schemas", "")
        self.test_button = QPushButton("Test connection")
        self.test_button.clicked.connect(self._test_connection)
        self.status_label = QLabel(
            "Enter the MySQL server details, then test the connection."
        )
        self.status_label.setWordWrap(True)
        self._connection_tested = False
        self._available_schemas: list[str] = []

        self._load_profile_url(profile.get("url", ""))
        form = QFormLayout()
        form.addRow("Connection name", self.name_input)
        form.addRow("Database server address", self.server_input)
        form.addRow("MySQL port", self.port_input)
        form.addRow("Username", self.username_input)
        form.addRow("Password", self.password_input)
        form.addRow("Schema", self.schema_input)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        self.save_button = buttons.button(
            QDialogButtonBox.StandardButton.Save
        )
        self.save_button.setEnabled(False)
        buttons.accepted.connect(self._accept_if_valid)
        buttons.rejected.connect(self.reject)
        actions = QHBoxLayout()
        actions.addWidget(self.test_button)
        actions.addWidget(self.status_label, 1)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(actions)
        layout.addWidget(buttons)
        self.name_input.textChanged.connect(self._refresh_save_button)
        for field in (
            self.server_input,
            self.username_input,
            self.password_input,
        ):
            field.textChanged.connect(self._connection_details_changed)
        self.port_input.valueChanged.connect(self._connection_details_changed)
        self.schema_input.currentIndexChanged.connect(
            self._refresh_save_button
        )
        self.name_input.setFocus()

    def _load_profile_url(self, connection_url: str) -> None:
        if not connection_url.strip():
            return
        try:
            url = make_url(connection_url)
            if url.drivername.split("+", 1)[0] not in {"mysql", "mariadb"}:
                return
            self.server_input.setText(url.host or "")
            self.username_input.setText(url.username or "")
            self.password_input.setText(url.password or "")
            if url.port is not None:
                self.port_input.setValue(url.port)
            if url.database:
                self._available_schemas.append(url.database)
                self.schema_input.addItem(url.database, url.database)
                self.schema_input.setCurrentIndex(1)
        except (SQLAlchemyError, ValueError):
            return

    def _host(self) -> str:
        return self.server_input.text().strip().lstrip("\\/")

    def _connection_details_changed(self, _value: Any = None) -> None:
        self._connection_tested = False
        self._available_schemas.clear()
        self.schema_input.blockSignals(True)
        self.schema_input.clear()
        self.schema_input.addItem("Test connection to load schemas", "")
        self.schema_input.blockSignals(False)
        self.status_label.setText(
            "Connection details changed. Test the connection to load schemas."
        )
        self._refresh_save_button()

    def _refresh_save_button(self, _value: Any = None) -> None:
        self.save_button.setEnabled(
            self._connection_tested
            and bool(self.name_input.text().strip())
            and bool(self._host())
            and bool(self.username_input.text().strip())
            and bool(self.schema_input.currentData())
        )

    def _test_connection(self) -> None:
        host = self._host()
        username = self.username_input.text().strip()
        if not host or not username:
            QMessageBox.information(
                self,
                "Database connection",
                "Enter the server address and username before testing.",
            )
            return

        url = URL.create(
            "mysql+pymysql",
            username=username,
            password=self.password_input.text(),
            host=host,
            port=self.port_input.value(),
        )
        engine = None
        self.test_button.setEnabled(False)
        self.test_button.setText("Testing…")
        self.status_label.setText("Connecting to MySQL and loading schemas…")
        try:
            engine = create_engine(
                url,
                pool_pre_ping=True,
                connect_args={"connect_timeout": 5},
            )
            with engine.connect() as connection:
                schemas = sorted(inspect(connection).get_schema_names())
        except SQLAlchemyError as exc:
            self._connection_tested = False
            self.status_label.setText("Connection failed.")
            QMessageBox.warning(
                self,
                "Database connection failed",
                f"Could not connect to the MySQL server:\n\n{exc}",
            )
            return
        finally:
            if engine is not None:
                engine.dispose()
            self.test_button.setEnabled(True)
            self.test_button.setText("Test connection")

        previous_schema = str(self.schema_input.currentData() or "")
        self._connection_tested = True
        self._available_schemas = schemas
        self.schema_input.blockSignals(True)
        self.schema_input.clear()
        self.schema_input.addItem("Select a schema…", "")
        for schema in schemas:
            self.schema_input.addItem(schema, schema)
        for index in range(1, self.schema_input.count()):
            if (
                self.schema_input.itemText(index).casefold()
                == previous_schema.casefold()
            ):
                self.schema_input.setCurrentIndex(index)
                break
        self.schema_input.blockSignals(False)
        if schemas:
            self.status_label.setText(
                f"Connection successful. Found {len(schemas)} schema(s)."
            )
        else:
            self.status_label.setText(
                "Connected, but no schemas are available to this user."
            )
        self._refresh_save_button()

    def _accept_if_valid(self) -> None:
        if not self.name_input.text().strip():
            QMessageBox.information(self, "Database connection", "Enter a name.")
            return
        if not self._connection_tested:
            QMessageBox.information(
                self,
                "Database connection",
                "Test the connection before saving.",
            )
            return
        if not self.schema_input.currentData():
            QMessageBox.information(
                self,
                "Database connection",
                "Select a schema before saving.",
            )
            return
        self.accept()

    def values(self) -> tuple[str, str]:
        url = URL.create(
            "mysql+pymysql",
            username=self.username_input.text().strip(),
            password=self.password_input.text(),
            host=self._host(),
            port=self.port_input.value(),
            database=str(self.schema_input.currentData()),
        )
        return (
            self.name_input.text().strip(),
            url.render_as_string(hide_password=False),
        )


class ConnectionManagerDialog(QDialog):
    def __init__(
        self,
        profiles: list[dict[str, str]],
        default_profile_id: str,
        selected_profile_id: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Manage database connections")
        self.resize(540, 440)
        self._profiles = [dict(profile) for profile in profiles]
        self._default_profile_id = default_profile_id
        self._selected_profile_id = selected_profile_id
        self.profile_list = QListWidget()
        self.profile_list.currentRowChanged.connect(self._update_actions)
        add_button = QPushButton("Add")
        add_button.clicked.connect(self._add_profile)
        self.modify_button = QPushButton("Modify")
        self.modify_button.clicked.connect(self._modify_profile)
        self.delete_button = QPushButton("Delete")
        self.delete_button.clicked.connect(self._delete_profile)
        self.default_button = QPushButton("Set as default")
        self.default_button.clicked.connect(self._set_default)
        actions = QHBoxLayout()
        actions.addWidget(add_button)
        actions.addWidget(self.modify_button)
        actions.addWidget(self.delete_button)
        actions.addWidget(self.default_button)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel("Select the active database. Add, modify, or remove profiles.")
        )
        layout.addWidget(self.profile_list, 1)
        layout.addLayout(actions)
        layout.addWidget(buttons)
        self._refresh_profiles()

    def _selected_profile(self) -> dict[str, str] | None:
        row = self.profile_list.currentRow()
        return self._profiles[row] if 0 <= row < len(self._profiles) else None

    def _refresh_profiles(self, selected_id: str | None = None) -> None:
        if selected_id is not None:
            self._selected_profile_id = selected_id
        self.profile_list.blockSignals(True)
        self.profile_list.clear()
        selected_row = 0
        for index, profile in enumerate(self._profiles):
            suffix = " (default)" if profile["id"] == self._default_profile_id else ""
            self.profile_list.addItem(profile["name"] + suffix)
            if profile["id"] == self._selected_profile_id:
                selected_row = index
        if self._profiles:
            self.profile_list.setCurrentRow(selected_row)
        self.profile_list.blockSignals(False)
        self._update_actions()

    def _update_actions(self, _row: int = -1) -> None:
        selected = self._selected_profile()
        self.modify_button.setEnabled(selected is not None)
        self.delete_button.setEnabled(
            selected is not None and len(self._profiles) > 1
        )
        self.default_button.setEnabled(
            selected is not None
            and selected["id"] != self._default_profile_id
        )
        if selected is not None:
            self._selected_profile_id = selected["id"]

    def _add_profile(self) -> None:
        profile = {"id": uuid.uuid4().hex, "name": "", "url": ""}
        dialog = ConnectionProfileDialog(profile, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        name, url = dialog.values()
        if any(item["name"].casefold() == name.casefold() for item in self._profiles):
            QMessageBox.information(
                self, "Database connection", "That connection name already exists."
            )
            return
        profile.update({"name": name, "url": url})
        self._profiles.append(profile)
        self._refresh_profiles(profile["id"])

    def _modify_profile(self) -> None:
        profile = self._selected_profile()
        if profile is None:
            return
        dialog = ConnectionProfileDialog(profile, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        name, url = dialog.values()
        if any(
            item["id"] != profile["id"] and item["name"].casefold() == name.casefold()
            for item in self._profiles
        ):
            QMessageBox.information(
                self, "Database connection", "That connection name already exists."
            )
            return
        profile.update({"name": name, "url": url})
        self._refresh_profiles(profile["id"])

    def _delete_profile(self) -> None:
        profile = self._selected_profile()
        if profile is None or len(self._profiles) <= 1:
            return
        answer = QMessageBox.question(
            self,
            "Delete connection",
            f"Delete the saved connection “{profile['name']}”?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._profiles.remove(profile)
        if profile["id"] == self._default_profile_id:
            self._default_profile_id = self._profiles[0]["id"]
        selected_id = self._profiles[0]["id"]
        self._refresh_profiles(selected_id)

    def _set_default(self) -> None:
        profile = self._selected_profile()
        if profile is not None:
            self._default_profile_id = profile["id"]
            self._refresh_profiles(profile["id"])

    def profiles(self) -> list[dict[str, str]]:
        return [dict(profile) for profile in self._profiles]

    def default_profile_id(self) -> str:
        return self._default_profile_id

    def selected_profile_id(self) -> str:
        return self._selected_profile_id


class AdvancedSettingsDialog(QDialog):
    FIELD_KEYS = (
        ("Digi-Key client ID", "client_id", False),
        ("Digi-Key client secret", "client_secret", True),
        ("User", "user", False),
        ("Company Full Name", "company_full_name", False),
        ("Company Short Name", "company_short_name", False),
        ("Sim File Path", "sim_file_path", False),
        ("Library Path", "library_path", False),
        ("Footprint Path", "footprint_path", False),
    )

    def __init__(self, values: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Advanced settings")
        self.resize(600, 660)
        raw_generic_logo = values.get("use_generic_logo", False)
        self.use_generic_logo = (
            raw_generic_logo
            if isinstance(raw_generic_logo, bool)
            else str(raw_generic_logo).strip().casefold() in {"1", "true", "yes"}
        )
        raw_show_full_name = values.get("show_company_full_name", False)
        show_full_name = (
            raw_show_full_name
            if isinstance(raw_show_full_name, bool)
            else str(raw_show_full_name).strip().casefold() in {"1", "true", "yes"}
        )
        self.fields: dict[str, QLineEdit] = {}
        form = QFormLayout()
        for label, key, secret in self.FIELD_KEYS:
            field = QLineEdit(values.get(key, ""))
            if secret:
                field.setEchoMode(QLineEdit.EchoMode.Password)
            if key == "user":
                field.setPlaceholderText("Audit name used for actions on this PC")
            elif key == "company_full_name":
                field.setPlaceholderText("Optional text displayed beneath the logo")
            elif key == "company_short_name":
                field.setPlaceholderText("Used in the company part-number column")
            self.fields[key] = field
            form.addRow(label, field)
        self.logo_path_field = QLineEdit(values.get("logo_path", ""))
        self.logo_path_field.setReadOnly(True)
        logo_row = QHBoxLayout()
        logo_row.addWidget(self.logo_path_field, 1)
        browse_logo_button = QPushButton("Browse...")
        browse_logo_button.clicked.connect(self._browse_logo)
        logo_row.addWidget(browse_logo_button)
        self.use_selected_logo_button = QPushButton("Use selected")
        self.use_selected_logo_button.clicked.connect(self._use_selected_logo)
        logo_row.addWidget(self.use_selected_logo_button)
        generic_logo_button = QPushButton("Use generic")
        generic_logo_button.clicked.connect(self._use_generic_logo)
        logo_row.addWidget(generic_logo_button)
        logo_container = QWidget()
        logo_container.setLayout(logo_row)
        form.addRow("Company logo", logo_container)
        self.show_company_full_name_checkbox = QCheckBox(
            "Show full company name beneath a selected logo"
        )
        self.show_company_full_name_checkbox.setChecked(show_full_name)
        self.show_company_full_name_checkbox.setToolTip(
            "The generic logo includes the company name inside the badge."
        )
        form.addRow("Logo caption", self.show_company_full_name_checkbox)

        self.logo_preview = QLabel()
        self.logo_preview.setFixedSize(220, 150)
        self.logo_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.company_preview = QLabel()
        self.company_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.company_preview.setWordWrap(True)
        self.company_preview.setMinimumWidth(208)
        self.company_preview.setMaximumWidth(260)
        self.company_preview.setObjectName("subtitle")
        self.company_preview.setFont(
            QFont("Segoe UI", 14, QFont.Weight.DemiBold)
        )
        preview_layout = QVBoxLayout()
        preview_layout.setContentsMargins(0, 0, 0, 0)
        preview_layout.addWidget(
            self.logo_preview, 0, Qt.AlignmentFlag.AlignHCenter
        )
        preview_layout.addWidget(
            self.company_preview, 0, Qt.AlignmentFlag.AlignHCenter
        )
        preview = QWidget()
        preview.setLayout(preview_layout)
        self.fields["company_full_name"].textChanged.connect(
            self._update_brand_preview
        )
        self.show_company_full_name_checkbox.toggled.connect(
            self._update_brand_preview
        )
        self._update_brand_preview()
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addStretch(1)
        preview_title = QLabel("Branding preview")
        preview_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(preview_title)
        layout.addWidget(preview, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(1)
        layout.addWidget(buttons)

    def _browse_logo(self) -> None:
        path, _filter = QFileDialog.getOpenFileName(
            self,
            "Choose company logo",
            "",
            "Image files (*.png *.jpg *.jpeg *.bmp *.gif *.svg)",
        )
        if not path:
            return
        if QPixmap(path).isNull():
            QMessageBox.warning(
                self, "Company logo", "The selected file is not a supported image."
            )
            return
        current_path = self.logo_path_field.text().strip()
        if current_path and current_path != path:
            answer = QMessageBox.question(
                self,
                "Replace company logo",
                "A company logo is already selected. Saving this change will "
                "replace the saved logo. Continue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.logo_path_field.setText(path)
        self.use_generic_logo = False
        self._update_brand_preview()

    def _use_generic_logo(self) -> None:
        self.use_generic_logo = True
        self._update_brand_preview()

    def _use_selected_logo(self) -> None:
        if not self.logo_path_field.text().strip():
            return
        self.use_generic_logo = False
        self._update_brand_preview()

    def _update_brand_preview(self, _value: Any = None) -> None:
        full_name = self.fields["company_full_name"].text().strip()
        badge_name = (
            full_name
            or self.fields["company_short_name"].text().strip()
            or DEFAULT_COMPANY_NAME
        )
        selected_path = self.logo_path_field.text().strip()
        custom_logo = (
            bool(selected_path)
            and not self.use_generic_logo
            and not QPixmap(selected_path).isNull()
        )
        logo_path = selected_path if custom_logo else ""
        if custom_logo:
            preview_width, preview_height = 208, 138
            box_width, box_height = 220, 150
        else:
            preview_width, preview_height = 208, 166
            box_width, box_height = 220, 178
        self.logo_preview.setFixedSize(box_width, box_height)
        self.logo_preview.setPixmap(
            _company_logo_pixmap(
                logo_path, preview_width, preview_height, badge_name
            )
        )
        show_caption = (
            custom_logo
            and bool(full_name)
            and self.show_company_full_name_checkbox.isChecked()
        )
        self.company_preview.setText(full_name if show_caption else "")
        self.company_preview.setVisible(show_caption)
        self.use_selected_logo_button.setEnabled(
            bool(selected_path)
        )
        self.show_company_full_name_checkbox.setEnabled(custom_logo)

    def values(self) -> dict[str, Any]:
        values = {key: field.text() for key, field in self.fields.items()}
        values["logo_path"] = self.logo_path_field.text().strip()
        values["use_generic_logo"] = self.use_generic_logo
        values["show_company_full_name"] = (
            self.show_company_full_name_checkbox.isChecked()
        )
        return values

    def _validate_and_accept(self) -> None:
        short_name = self.fields["company_short_name"].text().strip()
        if not short_name:
            QMessageBox.information(
                self, "Advanced settings", "Enter the company's short name."
            )
            self.fields["company_short_name"].setFocus()
            return
        if len(short_name) > 52:
            QMessageBox.information(
                self,
                "Advanced settings",
                "Company Short Name must be 52 characters or fewer so its "
                "part-number column fits MySQL's 64-character identifier limit.",
            )
            self.fields["company_short_name"].setFocus()
            return
        try:
            company_part_number_column(short_name)
        except ValueError as exc:
            QMessageBox.information(self, "Advanced settings", str(exc))
            self.fields["company_short_name"].setFocus()
            return
        self.accept()


class ComponentEditDialog(QDialog):
    refresh_requested = pyqtSignal(str)
    manufacturer_added = pyqtSignal(str)

    def __init__(
        self,
        component: dict[str, Any],
        manufacturers: list[str],
        parent: QWidget | None = None,
        *,
        variant_mode: bool = False,
    ) -> None:
        super().__init__(parent)
        self.variant_mode = variant_mode
        self.original_mpn = str(component.get(MPN_COLUMN) or "")
        if variant_mode:
            title = "Create component variant"
        elif component.get("Create Time"):
            title = "Edit component"
        else:
            title = "Review component"
        self.setWindowTitle(title)
        self.resize(760, 760)
        self.component = dict(component)
        self.parameter_values = dict(component.get("_parameters") or {})
        self.initial_parameter_fields = set(self.parameter_values)
        self.common_parameter_fields = list(
            component.get("_common_parameter_fields") or []
        )
        self.common_component_fields = list(
            component.get("_common_component_fields") or []
        )
        self.common_component_field_keys = {
            name.casefold() for name in self.common_component_fields
        }
        parameter_keys = {name.casefold() for name in self.parameter_values}
        for name in self.common_parameter_fields:
            if name.casefold() not in parameter_keys:
                self.parameter_values[name] = ""
                parameter_keys.add(name.casefold())
        self.table_company_columns = dict(
            component.get("_table_company_columns") or {}
        )
        self.company_part_number_column = str(
            component.get("_company_part_number_column")
            or company_part_number_column(DEFAULT_COMPANY_NAME)
        )
        self.editors: dict[str, QLineEdit | QPlainTextEdit] = {}
        self.table_choice = QComboBox()
        proposed_table = str(component.get("_table_name") or "")
        self.original_table = proposed_table
        available_tables = component.get("_available_tables") or [proposed_table]
        self.allow_table_change = bool(component.get("_available_tables"))
        self.table_choice.addItems(
            sorted({str(name) for name in available_tables if name})
        )
        if self.allow_table_change:
            self.table_choice.addItem(CREATE_TABLE_OPTION)
            self.table_choice.setItemData(
                self.table_choice.count() - 1, CREATE_TABLE_OPTION_DATA
            )
        selected_table_index = self.table_choice.findText(proposed_table)
        if selected_table_index >= 0:
            self.table_choice.setCurrentIndex(selected_table_index)
        self._last_table_index = self.table_choice.currentIndex()
        self.table_choice.setEnabled(self.allow_table_change)
        self.manufacturer_choice = QComboBox()
        self.manufacturer_choice.addItem("")
        self.manufacturer_choice.addItems(manufacturers)
        self.manufacturer_choice.addItem(
            ADD_MANUFACTURER_OPTION, ADD_MANUFACTURER_OPTION_DATA
        )
        current_manufacturer = str(component.get("Manufacturer") or "")
        current_index = self.manufacturer_choice.findText(current_manufacturer)
        if current_index >= 0:
            self.manufacturer_choice.setCurrentIndex(current_index)
        self._last_manufacturer_index = self.manufacturer_choice.currentIndex()
        self.manufacturer_choice.currentIndexChanged.connect(
            self._manufacturer_choice_changed
        )

        if component.get("_digikey_manufacturer"):
            source_label = QLabel(
                "Digi-Key manufacturer label: "
                f"{component['_digikey_manufacturer']}"
            )
            source_label.setWordWrap(True)
        else:
            source_label = None

        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(8)
        form.addRow("Confirm destination table", self.table_choice)
        self._add_field(form, MPN_COLUMN, read_only=not variant_mode)
        form.addRow("Manufacturer", self.manufacturer_choice)

        field_names = [
            self.company_part_number_column,
        ]
        field_names.extend(
            name
            for name in EDITABLE_COMPONENT_FIELDS
            if name not in {MPN_COLUMN, "Manufacturer"}
        )
        field_names.extend(
            name
            for name in sorted(self.common_component_fields, key=str.casefold)
            if name.casefold() not in {
                field.casefold() for field in field_names
            }
        )
        for name in field_names:
            if name.casefold() == "manufacturer":
                continue
            if name in REQUIRED_COMPONENT_FIELDS:
                self._add_field(form, name)
            elif (
                name in self.component
                or name in self.parameter_values
                or name in ALWAYS_VISIBLE_COMPONENT_FIELDS
                or name == self.company_part_number_column
                or name.casefold() in self.common_component_field_keys
            ):
                self._add_field(form, name)
        self.parameter_table = QTableWidget(0, 2)
        self.parameter_table.setHorizontalHeaderLabels(["Parameter", "Value"])
        self.parameter_table.horizontalHeader().setStretchLastSection(True)
        self.parameter_table.setMinimumHeight(150)
        self._populate_parameter_table()
        parameter_actions = QHBoxLayout()
        add_parameter_button = QPushButton("Add field")
        add_parameter_button.clicked.connect(self._add_parameter_field)
        remove_parameter_button = QPushButton("Remove selected field")
        remove_parameter_button.clicked.connect(self._remove_parameter_field)
        parameter_actions.addWidget(add_parameter_button)
        parameter_actions.addWidget(remove_parameter_button)
        parameter_actions.addStretch(1)
        parameter_container = QWidget()
        parameter_layout = QVBoxLayout(parameter_container)
        parameter_layout.setContentsMargins(0, 0, 0, 0)
        parameter_layout.addWidget(self.parameter_table)
        parameter_layout.addLayout(parameter_actions)
        form.addRow("Additional parameter fields", parameter_container)
        self.table_choice.currentIndexChanged.connect(
            self._destination_table_changed
        )
        self._update_company_part_number_label(self.table_choice.currentText())

        scroll_content = QWidget()
        scroll_content.setLayout(form)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(scroll_content)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        self.button_box = buttons
        self.save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        if variant_mode:
            self.save_button.setEnabled(False)
            mpn_editor = self.editors[MPN_COLUMN]
            if isinstance(mpn_editor, QLineEdit):
                mpn_editor.textChanged.connect(self._update_save_enabled)
        self.refresh_button = QPushButton("Update from Digi-Key")
        self.refresh_button.clicked.connect(
            lambda: self.refresh_requested.emit(
                self.editors[MPN_COLUMN].text().strip()
            )
        )

        layout = QVBoxLayout(self)
        if source_label is not None:
            layout.addWidget(source_label)
        layout.addWidget(scroll, 1)
        actions = QHBoxLayout()
        actions.addWidget(self.refresh_button)
        actions.addStretch(1)
        layout.addLayout(actions)
        layout.addWidget(buttons)

    def _manufacturer_choice_changed(self, index: int) -> None:
        if index < 0:
            return
        if (
            self.manufacturer_choice.itemData(index)
            != ADD_MANUFACTURER_OPTION_DATA
        ):
            self._last_manufacturer_index = index
            return
        name, accepted = QInputDialog.getText(
            self, "Add manufacturer", "Canonical manufacturer name:"
        )
        name = name.strip()
        if not accepted or not name:
            if accepted:
                QMessageBox.information(self, APP_NAME, "Enter a manufacturer name.")
            self._restore_manufacturer_choice()
            return
        existing_index = next(
            (
                item_index
                for item_index in range(self.manufacturer_choice.count())
                if self.manufacturer_choice.itemData(item_index)
                != ADD_MANUFACTURER_OPTION_DATA
                and self.manufacturer_choice.itemText(item_index).casefold()
                == name.casefold()
            ),
            -1,
        )
        if existing_index >= 0:
            self.manufacturer_choice.setCurrentIndex(existing_index)
            self._last_manufacturer_index = existing_index
            return
        add_option_index = self.manufacturer_choice.count() - 1
        insert_index = next(
            (
                item_index
                for item_index in range(1, add_option_index)
                if self.manufacturer_choice.itemText(item_index).casefold()
                > name.casefold()
            ),
            add_option_index,
        )
        self.manufacturer_choice.blockSignals(True)
        self.manufacturer_choice.insertItem(insert_index, name)
        new_index = self.manufacturer_choice.findText(name)
        self.manufacturer_choice.setCurrentIndex(new_index)
        self.manufacturer_choice.blockSignals(False)
        self._last_manufacturer_index = new_index
        self.manufacturer_added.emit(name)

    def _restore_manufacturer_choice(self) -> None:
        self.manufacturer_choice.blockSignals(True)
        self.manufacturer_choice.setCurrentIndex(self._last_manufacturer_index)
        self.manufacturer_choice.blockSignals(False)

    def _confirm_lifecycle_warning(self, lifecycle: str) -> bool:
        status = _lifecycle_warning_status(lifecycle)
        if status is None:
            return True
        warning = QMessageBox(self)
        warning.setIcon(QMessageBox.Icon.Warning)
        warning.setWindowTitle("Lifecycle warning")
        warning.setText(f"This component is marked {status}.")
        warning.setInformativeText(
            "It may not be suitable for new designs. Continue saving?"
        )
        continue_button = warning.addButton(
            "Continue", QMessageBox.ButtonRole.AcceptRole
        )
        cancel_button = warning.addButton(QMessageBox.StandardButton.Cancel)
        warning.setDefaultButton(cancel_button)
        warning.exec()
        return warning.clickedButton() is continue_button

    def _update_save_enabled(self, _mpn: str = "") -> None:
        if not self.variant_mode:
            return
        mpn_editor = self.editors[MPN_COLUMN]
        if not isinstance(mpn_editor, QLineEdit):
            return
        mpn = mpn_editor.text().strip()
        destination_changed = (
            self.table_choice.currentText().strip() != self.original_table
        )
        self.save_button.setEnabled(
            bool(mpn)
            and (mpn != self.original_mpn or destination_changed)
        )

    def set_refreshing(self, refreshing: bool) -> None:
        self.setEnabled(not refreshing)
        self.refresh_button.setText(
            "Working…" if refreshing else "Update from Digi-Key"
        )

    def apply_digikey_refresh(self, refreshed: dict[str, Any]) -> None:
        for name, value in refreshed.items():
            if name.startswith("_") or name in {
                MPN_COLUMN,
                "Manufacturer",
                self.company_part_number_column,
                "Library Path",
                "Library Ref",
                "Footprint Path",
                "Footprint Ref",
            }:
                continue
            if value is None or not str(value).strip():
                continue
            self.component[name] = value
            editor = self.editors.get(name)
            if isinstance(editor, QPlainTextEdit):
                editor.setPlainText(str(value))
            elif isinstance(editor, QLineEdit):
                editor.setText(str(value))

        refreshed_parameters = refreshed.get("_parameters") or {}
        for name, value in refreshed_parameters.items():
            if value is None or not str(value).strip():
                continue
            if name in {
                MPN_COLUMN,
                "Manufacturer",
                self.company_part_number_column,
                "Library Path",
                "Library Ref",
                "Footprint Path",
                "Footprint Ref",
            }:
                continue
            self.parameter_values[name] = value
            self.component[name] = value
            editor = self.editors.get(name)
            if isinstance(editor, QPlainTextEdit):
                editor.setPlainText(str(value))
            elif isinstance(editor, QLineEdit):
                editor.setText(str(value))
        self._populate_parameter_table()

    def _populate_parameter_table(self) -> None:
        self.parameter_table.setRowCount(0)
        baseline_names = {name.casefold() for name in BASELINE_COLUMN_NAMES}
        for name in sorted(self.parameter_values, key=str.casefold):
            if name.casefold() in baseline_names:
                continue
            row = self.parameter_table.rowCount()
            self.parameter_table.insertRow(row)
            field_item = QTableWidgetItem(name)
            field_item.setFlags(field_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.parameter_table.setItem(row, 0, field_item)
            self.parameter_table.setItem(
                row, 1, QTableWidgetItem(str(self.parameter_values[name] or ""))
            )

    def _add_parameter_field(self) -> None:
        name, accepted = QInputDialog.getText(
            self, "Add parameter field", "Parameter/column name:"
        )
        name = name.strip()
        if not accepted:
            return
        if not name:
            QMessageBox.information(self, APP_NAME, "Enter a field name.")
            return
        reserved_names = {
            field.casefold()
            for field in BASELINE_COLUMN_NAMES
        }.union(
            field.casefold() for field in self.editors
        )
        if name.casefold() in reserved_names:
            QMessageBox.information(
                self,
                APP_NAME,
                "This field is already part of the standard component form.",
            )
            return
        if len(name) > 64:
            QMessageBox.information(
                self, APP_NAME, "Parameter field names cannot exceed 64 characters."
            )
            return
        existing_names = {
            str(self.parameter_table.item(row, 0).text()).casefold()
            for row in range(self.parameter_table.rowCount())
            if self.parameter_table.item(row, 0) is not None
        }
        if name.casefold() in existing_names:
            QMessageBox.information(
                self, APP_NAME, "That parameter field is already listed."
            )
            return
        row = self.parameter_table.rowCount()
        self.parameter_table.insertRow(row)
        field_item = QTableWidgetItem(name)
        field_item.setFlags(field_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.parameter_table.setItem(row, 0, field_item)
        self.parameter_table.setItem(row, 1, QTableWidgetItem(""))
        self.parameter_table.setCurrentCell(row, 1)
        self.parameter_table.editItem(self.parameter_table.item(row, 1))

    def _remove_parameter_field(self) -> None:
        row = self.parameter_table.currentRow()
        if row >= 0:
            self.parameter_table.removeRow(row)

    def _add_field(
        self,
        form: QFormLayout,
        name: str,
        *,
        read_only: bool = False,
    ) -> None:
        value = self.component.get(name, self.parameter_values.get(name, ""))
        if not value and name == "Supplier 1":
            value = "Digi-Key"
        elif not value and name == "Supplier 2":
            value = "LCSC"
        if name == "Comment" and not value:
            value = default_component_comment(
                str(self.component.get(MPN_COLUMN) or ""),
                str(self.component.get("_category_folder") or ""),
                self.parameter_values,
            )
        if name in MULTILINE_COMPONENT_FIELDS:
            editor: QLineEdit | QPlainTextEdit = QPlainTextEdit()
            editor.setPlainText("" if value is None else str(value))
            editor.setMinimumHeight(72)
        else:
            editor = QLineEdit("" if value is None else str(value))
        editor.setReadOnly(read_only)
        self.editors[name] = editor
        if name == self.company_part_number_column:
            self.company_part_number_label = QLabel(name)
            form.addRow(self.company_part_number_label, editor)
        else:
            form.addRow(name, editor)

    def _update_company_part_number_label(self, table_name: str) -> None:
        if not hasattr(self, "company_part_number_label"):
            return
        self.company_part_number_label.setText(
            self.table_company_columns.get(
                table_name, self.company_part_number_column
            )
        )

    def _destination_table_changed(self, index: int) -> None:
        if index < 0:
            return
        if self.table_choice.itemData(index) == CREATE_TABLE_OPTION_DATA:
            table_name, accepted = QInputDialog.getText(
                self,
                "Create category table",
                "New table name (letters, numbers, underscores, single spaces; max 64):",
            )
            if not accepted:
                self._restore_table_choice()
                return
            table_name = table_name.strip()
            if not is_valid_new_table_name(table_name):
                QMessageBox.warning(
                    self,
                    "Invalid table name",
                    "Use 1-64 letters, numbers, or underscores with single spaces "
                    "between words.",
                )
                self._restore_table_choice()
                return
            existing_index = next(
                (
                    item_index
                    for item_index in range(self.table_choice.count())
                    if self.table_choice.itemData(item_index)
                    != CREATE_TABLE_OPTION_DATA
                    and self.table_choice.itemText(item_index).casefold()
                    == table_name.casefold()
                ),
                -1,
            )
            if existing_index >= 0:
                self.table_choice.setCurrentIndex(existing_index)
                return
            create_option_index = self.table_choice.count() - 1
            self.table_choice.blockSignals(True)
            self.table_choice.insertItem(create_option_index, table_name)
            self.table_choice.setCurrentIndex(create_option_index)
            self.table_choice.blockSignals(False)
            self._last_table_index = create_option_index
            self._update_company_part_number_label(table_name)
            self._update_save_enabled()
            return

        self._last_table_index = index
        self._update_company_part_number_label(self.table_choice.itemText(index))
        self._update_save_enabled()

    def _restore_table_choice(self) -> None:
        self.table_choice.blockSignals(True)
        self.table_choice.setCurrentIndex(self._last_table_index)
        self.table_choice.blockSignals(False)
        self._update_company_part_number_label(self.table_choice.currentText())
        self._update_save_enabled()

    def _validate_and_accept(self) -> None:
        values = {
            name: (
                editor.toPlainText().strip()
                if isinstance(editor, QPlainTextEdit)
                else editor.text().strip()
            )
            for name, editor in self.editors.items()
        }
        if not values.get(MPN_COLUMN, "").strip():
            QMessageBox.warning(
                self, "Manufacturer part number", "Enter a manufacturer part number."
            )
            return
        values["Manufacturer"] = self.manufacturer_choice.currentText().strip()
        missing = [
            name
            for name in REQUIRED_COMPONENT_FIELDS
            if not values.get(name, "").strip()
        ]
        if missing:
            QMessageBox.warning(
                self,
                "Required component fields",
                "Complete these required fields before saving:\n\n"
                + "\n".join(f"• {field}" for field in missing),
            )
            return
        if (
            (self.variant_mode or not self.component.get("Create Time"))
            and not self._confirm_lifecycle_warning(values.get("Lifecycle", ""))
        ):
            return
        selected_table = self.table_choice.currentText().strip()
        if not selected_table:
            QMessageBox.warning(
                self, "Destination table", "Select a category table before saving."
            )
            return
        answer = QMessageBox.question(
            self,
            "Confirm destination table",
            f"Save {values.get(MPN_COLUMN, '')} to `{selected_table}`?",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Yes,
        )
        if answer == QMessageBox.StandardButton.No:
            if self.allow_table_change:
                self.table_choice.setFocus()
                self.table_choice.showPopup()
            return
        if answer != QMessageBox.StandardButton.Yes:
            return
        parameter_values: dict[str, str] = {}
        for row in range(self.parameter_table.rowCount()):
            name_item = self.parameter_table.item(row, 0)
            value_item = self.parameter_table.item(row, 1)
            name = name_item.text().strip() if name_item is not None else ""
            if not name:
                continue
            parameter_values[name] = (
                value_item.text().strip() if value_item is not None else ""
            )
        self.component.update(values)
        self.component["Manufacturer"] = values["Manufacturer"]
        self.component["_table_name"] = selected_table
        self.component["_parameters"] = parameter_values
        self.component["_removed_parameters"] = sorted(
            self.initial_parameter_fields - set(parameter_values)
        )
        self.accept()

    def component_data(self) -> dict[str, Any]:
        return self.component


class ComponentVerificationDialog(QDialog):
    def __init__(
        self,
        record: dict[str, Any],
        company_column: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Verify component")
        self.resize(520, 300)
        self.company_column = company_column
        self.company_part_number = QLineEdit(str(record.get(company_column) or ""))
        self.notes = QPlainTextEdit(str(record.get("Notes") or ""))
        self.notes.setMinimumHeight(120)
        form = QFormLayout()
        form.addRow(company_column, self.company_part_number)
        form.addRow("Notes", self.notes)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText(
            "Save and Verify"
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                f"Review {record.get(MPN_COLUMN, '')}; Notes and {company_column} "
                "are editable."
            )
        )
        layout.addLayout(form)
        layout.addWidget(buttons)

    def values(self) -> dict[str, str]:
        return {
            self.company_column: self.company_part_number.text().strip(),
            "Notes": self.notes.toPlainText().strip(),
        }


class ComponentRecordDialog(QDialog):
    verify_requested = pyqtSignal(object)
    update_requested = pyqtSignal(object)
    delete_requested = pyqtSignal(object)

    def __init__(
        self,
        records: list[dict[str, Any]],
        parent: QWidget | None = None,
        *,
        match_description: str = "Exact Manufacturer Part Number matches",
    ) -> None:
        super().__init__(parent)
        self.records = records
        self.setWindowTitle("Component database record")
        self.resize(760, 700)
        self.record_choice = QComboBox()
        self.record_choice.currentIndexChanged.connect(self._show_selected_record)
        self.record_table = QTableWidget(0, 2)
        self.record_table.setHorizontalHeaderLabels(["Field", "Value"])
        self.record_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.record_table.horizontalHeader().setStretchLastSection(True)
        self.record_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.audit_label = QLabel()
        self.audit_label.setWordWrap(True)
        self.verify_status = QLabel("Not verified")
        self.verify_button = QPushButton("Verify")
        self.verify_button.clicked.connect(
            lambda: self.verify_requested.emit(self.current_record())
        )
        self.update_button = QPushButton("Update")
        self.update_button.clicked.connect(
            lambda: self.update_requested.emit(self.current_record())
        )
        self.delete_button = QPushButton("Delete")
        self.delete_button.clicked.connect(
            lambda: self.delete_requested.emit(self.current_record())
        )
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.accept)
        actions = QHBoxLayout()
        actions.addWidget(self.verify_button)
        actions.addWidget(self.update_button)
        actions.addWidget(self.delete_button)
        actions.addStretch(1)
        actions.addWidget(close_button)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(match_description))
        layout.addWidget(self.record_choice)
        layout.addWidget(self.audit_label)
        layout.addWidget(self.verify_status)
        layout.addWidget(self.record_table, 1)
        layout.addLayout(actions)
        self._populate_choices()

    def _populate_choices(self) -> None:
        self.record_choice.blockSignals(True)
        self.record_choice.clear()
        for record in self.records:
            score = record.get("_match_score")
            if record.get("_match_contains_query"):
                suffix = " — contains searched MPN"
            else:
                suffix = (
                    f" — {score:.0%} similar"
                    if isinstance(score, float)
                    else ""
                )
            self.record_choice.addItem(
                f"{record.get(MPN_COLUMN, '')} — {record.get('_table_name', '')}"
                f"{suffix}"
            )
        self.record_choice.blockSignals(False)
        self._show_selected_record(0)

    def current_record(self) -> dict[str, Any]:
        index = self.record_choice.currentIndex()
        if index < 0 or index >= len(self.records):
            return {}
        return self.records[index]

    def _show_selected_record(self, _index: int) -> None:
        record = self.current_record()
        self.verify_status.setText("Not verified")
        self.record_table.setRowCount(0)
        if not record:
            return
        created = f"{record.get('Create User') or 'Unknown'} at {record.get('Create Time') or 'Unknown'}"
        modified = f"{record.get('Modified User') or 'Unknown'} at {record.get('Modified Time') or 'Unknown'}"
        self.audit_label.setText(
            f"Table: {record.get('_table_name', '')} | Created: {created} | Modified: {modified}"
        )
        visible = [
            (name, value)
            for name, value in record.items()
            if not name.startswith("_")
        ]
        self.record_table.setRowCount(len(visible))
        for row, (name, value) in enumerate(visible):
            self.record_table.setItem(row, 0, QTableWidgetItem(str(name)))
            self.record_table.setItem(
                row, 1, QTableWidgetItem("" if value is None else str(value))
            )

    def set_verification(self, result: dict[str, Any]) -> None:
        record = result.get("record")
        if isinstance(record, dict):
            self.replace_record(record)
        missing = result.get("missing_fields") or []
        if missing:
            self.verify_status.setText(
                "Needs attention — missing: " + ", ".join(missing)
            )
        else:
            self.verify_status.setText("Verified — all required fields are populated.")

    def set_verification_error(self, error: str) -> None:
        self.verify_status.setText(f"Verification error: {error}")

    def replace_record(self, record: dict[str, Any]) -> None:
        index = self.record_choice.currentIndex()
        if index >= 0:
            self.records[index] = record
            self._show_selected_record(index)

    def remove_record(self, record: dict[str, Any]) -> None:
        for index, existing in enumerate(self.records):
            if (
                existing.get("_table_name") == record.get("_table_name")
                and existing.get(MPN_COLUMN) == record.get(MPN_COLUMN)
            ):
                del self.records[index]
                break
        if not self.records:
            self.accept()
            return
        self._populate_choices()

    def set_actions_enabled(self, enabled: bool) -> None:
        self.verify_button.setEnabled(enabled)
        self.update_button.setEnabled(enabled)
        self.delete_button.setEnabled(enabled)
        self.record_choice.setEnabled(enabled)


class ComponentBrowseDialog(QDialog):
    page_requested = pyqtSignal(str, int, int)
    component_selected = pyqtSignal(object)
    PAGE_SIZE = 200

    def __init__(self, table_names: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Browse components")
        self.resize(900, 650)
        self.table_choice = QComboBox()
        self.table_choice.addItems(table_names)
        self.table_choice.currentTextChanged.connect(self._table_changed)
        self.page_label = QLabel()
        self.records: list[dict[str, Any]] = []
        self.component_table = QTableWidget(0, 3)
        self.component_table.setHorizontalHeaderLabels(
            [MPN_COLUMN, "Description", "Package"]
        )
        self.component_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.component_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.component_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.component_table.horizontalHeader().setStretchLastSection(True)
        self.component_table.cellDoubleClicked.connect(
            lambda _row, _column: self._open_selected_component()
        )
        self.previous_button = QPushButton("Previous")
        self.previous_button.clicked.connect(self._previous_page)
        self.next_button = QPushButton("Next")
        self.next_button.clicked.connect(self._next_page)
        self.open_button = QPushButton("Open selected")
        self.open_button.clicked.connect(self._open_selected_component)
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.accept)
        actions = QHBoxLayout()
        actions.addWidget(self.previous_button)
        actions.addWidget(self.next_button)
        actions.addStretch(1)
        actions.addWidget(self.open_button)
        actions.addWidget(close_button)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Select a category table"))
        layout.addWidget(self.table_choice)
        layout.addWidget(self.component_table, 1)
        layout.addWidget(self.page_label)
        layout.addLayout(actions)
        self._update_paging(0, 0, 0)

    def _table_changed(self, _table_name: str) -> None:
        self.page_requested.emit(
            self.table_choice.currentText(), 0, self.PAGE_SIZE
        )

    def request_initial_page(self) -> None:
        if self.table_choice.count():
            self.page_requested.emit(
                self.table_choice.currentText(), 0, self.PAGE_SIZE
            )

    def _previous_page(self) -> None:
        if self.current_offset >= self.PAGE_SIZE:
            self.page_requested.emit(
                self.table_choice.currentText(),
                self.current_offset - self.PAGE_SIZE,
                self.PAGE_SIZE,
            )

    def _next_page(self) -> None:
        if self.current_offset + self.PAGE_SIZE < self.total:
            self.page_requested.emit(
                self.table_choice.currentText(),
                self.current_offset + self.PAGE_SIZE,
                self.PAGE_SIZE,
            )

    def set_page(self, result: dict[str, Any]) -> None:
        self.records = list(result.get("records") or [])
        self.current_offset = int(result.get("offset") or 0)
        self.total = int(result.get("total") or 0)
        self.component_table.setRowCount(len(self.records))
        for row, record in enumerate(self.records):
            for column, field in enumerate(
                (MPN_COLUMN, "Description", "Package")
            ):
                value = record.get(field)
                self.component_table.setItem(
                    row,
                    column,
                    QTableWidgetItem("" if value is None else str(value)),
                )
        self.component_table.resizeColumnsToContents()
        self._update_paging(self.current_offset, self.total, len(self.records))

    def _update_paging(self, offset: int, total: int, count: int) -> None:
        self.current_offset = offset
        self.total = total
        first = offset + 1 if count else 0
        last = offset + count
        self.page_label.setText(
            f"Showing {first}-{last} of {total} component(s)"
        )
        self.previous_button.setEnabled(offset > 0)
        self.next_button.setEnabled(offset + count < total)
        self.open_button.setEnabled(bool(self.records))

    def set_loading(self, loading: bool) -> None:
        self.table_choice.setEnabled(not loading)
        self.previous_button.setEnabled(not loading and self.current_offset > 0)
        self.next_button.setEnabled(
            not loading and self.current_offset + self.PAGE_SIZE < self.total
        )
        self.open_button.setEnabled(not loading and bool(self.records))

    def _open_selected_component(self) -> None:
        row = self.component_table.currentRow()
        if 0 <= row < len(self.records):
            self.component_selected.emit(self.records[row])


class ModernAltiumDbApp(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.settings = QSettings(APP_ORGANIZATION, APP_NAME)
        self.worker: ProcessingThread | None = None
        self.database_profiles: list[dict[str, str]] = []
        self.current_database_profile_id = ""
        self.default_database_profile_id = ""
        self._loading_profiles = False
        self.manufacturer_names: list[str] = []
        self.active_record_dialog: ComponentRecordDialog | None = None
        self.active_browse_dialog: ComponentBrowseDialog | None = None
        self.active_edit_dialog: ComponentEditDialog | None = None
        self.pending_operation: tuple[str, dict[str, Any]] | None = None
        self.active_operation_payload: dict[str, Any] = {}
        self.company_logo_path = ""
        self.use_generic_company_logo = False
        self.show_company_full_name = False
        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(820, 650)
        self.resize(1020, 780)
        self._build_ui()
        self._load_settings()
        self._apply_theme(self.theme_choice.currentText())

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(26, 22, 26, 20)
        outer.setSpacing(16)

        header = QHBoxLayout()
        heading = QVBoxLayout()
        title = QLabel(APP_NAME)
        title.setObjectName("appTitle")
        title.setFont(QFont("Segoe UI", 21, QFont.Weight.DemiBold))
        subtitle = QLabel(
            "Enrich component data and route it into Altium-ready category tables."
        )
        subtitle.setObjectName("subtitle")
        version_label = QLabel(f"Version {__version__}")
        version_label.setObjectName("subtitle")
        heading.addWidget(title)
        heading.addWidget(subtitle)
        heading.addWidget(version_label)
        header.addLayout(heading, 1)

        self.company_logo_label = QLabel()
        self.company_logo_label.setFixedSize(148, 102)
        self.company_logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.company_name_display = QLabel()
        self.company_name_display.setObjectName("subtitle")
        self.company_name_display.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.company_name_display.setWordWrap(True)
        self.company_name_display.setMinimumWidth(220)
        self.company_name_display.setMaximumWidth(260)
        self.company_name_display.setFont(
            QFont("Segoe UI", 12, QFont.Weight.DemiBold)
        )

        theme_box = QVBoxLayout()
        theme_box.addWidget(
            self.company_logo_label, 0, Qt.AlignmentFlag.AlignHCenter
        )
        theme_box.addWidget(
            self.company_name_display, 0, Qt.AlignmentFlag.AlignHCenter
        )
        self.theme_choice = QComboBox()
        self.theme_choice.addItems(["Auto / System", "Dark", "Light"])
        self.theme_choice.currentTextChanged.connect(self._apply_theme)
        theme_box.addWidget(self.theme_choice)
        header.addLayout(theme_box)
        outer.addLayout(header)

        search_card = self._card()
        search_layout = QVBoxLayout(search_card)
        search_layout.setContentsMargins(20, 17, 20, 18)
        search_layout.setSpacing(12)
        search_title = self._section_title("Component lookup")
        search_layout.addWidget(search_title)
        search_row = QHBoxLayout()
        self.process_button = QPushButton("Add Part")
        self.process_button.setObjectName("primaryButton")
        self.process_button.setMinimumWidth(142)
        self.process_button.clicked.connect(self._start_search)
        search_row.addWidget(self.process_button)
        self.check_button = QPushButton("Check Component")
        self.check_button.clicked.connect(self._check_component)
        search_row.addWidget(self.check_button)
        self.browse_button = QPushButton("Browse Components")
        self.browse_button.clicked.connect(self._browse_components)
        search_row.addWidget(self.browse_button)
        self.manufacturer_button = QPushButton("Manage Manufacturers")
        self.manufacturer_button.clicked.connect(self._manage_manufacturers)
        search_row.addWidget(self.manufacturer_button)
        self.connections_button = QPushButton("Manage Connections")
        self.connections_button.clicked.connect(self._manage_connections)
        search_row.addWidget(self.connections_button)
        self.advanced_settings_button = QPushButton("Advanced Settings")
        self.advanced_settings_button.clicked.connect(self._manage_advanced_settings)
        search_row.addWidget(self.advanced_settings_button)
        search_layout.addLayout(search_row)
        hint = QLabel(
            "Add a part by manufacturer part number, review it before saving, "
            "or check an exact part number already in the database."
        )
        hint.setObjectName("subtitle")
        search_layout.addWidget(hint)
        outer.addWidget(search_card)

        settings_card = self._card()
        settings_layout = QVBoxLayout(settings_card)
        settings_layout.setContentsMargins(20, 17, 20, 18)
        settings_layout.setSpacing(12)
        settings_layout.addWidget(self._section_title("Connections & library metadata"))

        form = QFormLayout()
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(10)
        self.database_profile = QComboBox()
        self.database_profile.currentIndexChanged.connect(
            self._database_profile_changed
        )
        self.add_profile_button = QPushButton("Add")
        self.add_profile_button.clicked.connect(self._add_database_profile)
        self.delete_profile_button = QPushButton("Delete")
        self.delete_profile_button.clicked.connect(self._delete_database_profile)
        self.set_default_button = QPushButton("Set as default")
        self.set_default_button.clicked.connect(self._set_default_database_profile)
        profile_row = QHBoxLayout()
        profile_row.addWidget(self.database_profile, 1)
        profile_row.addWidget(self.add_profile_button)
        profile_row.addWidget(self.delete_profile_button)
        profile_row.addWidget(self.set_default_button)
        profile_container = QWidget()
        profile_container.setLayout(profile_row)
        form.addRow("Saved database", profile_container)
        self.default_profile_hint = QLabel()
        self.default_profile_hint.setObjectName("subtitle")
        form.addRow("", self.default_profile_hint)
        self.database_url = QLineEdit()
        self.database_url.setPlaceholderText(
            "mysql+pymysql://user:password@host:3306/database"
        )
        self.client_id = QLineEdit()
        self.client_id.setPlaceholderText("Digi-Key API client ID")
        self.client_secret = QLineEdit()
        self.client_secret.setPlaceholderText("Digi-Key API client secret")
        self.client_secret.setEchoMode(QLineEdit.EchoMode.Password)
        self.user = QLineEdit()
        self.user.setPlaceholderText("Audit name used for actions on this PC")
        self.company_short_name = QLineEdit()
        self.company_short_name.setPlaceholderText(
            "Short name used for the company part-number column"
        )
        self.sim_file_path = QLineEdit()
        self.sim_file_path.setPlaceholderText("Default value for the Sim File field")
        self.library_path = QLineEdit()
        self.library_path.setPlaceholderText("Optional Altium library path")
        self.footprint_path = QLineEdit()
        self.footprint_path.setPlaceholderText("Optional footprint library path")
        form.addRow("Connection URL", self.database_url)
        form.addRow("Digi-Key client ID", self.client_id)
        form.addRow("Digi-Key client secret", self.client_secret)
        form.addRow("User", self.user)
        form.addRow("Company Short Name", self.company_short_name)
        form.addRow("Sim File Path", self.sim_file_path)
        form.addRow("Library Path", self.library_path)
        form.addRow("Footprint Path", self.footprint_path)
        settings_layout.addLayout(form)
        settings_actions = QHBoxLayout()
        settings_actions.addStretch(1)
        self.save_button = QPushButton("Save settings")
        self.save_button.clicked.connect(self._save_settings)
        settings_actions.addWidget(self.save_button)
        settings_layout.addLayout(settings_actions)
        outer.addWidget(settings_card)
        self.connection_settings_card = settings_card
        self.connection_settings_card.hide()

        log_card = self._card()
        log_layout = QVBoxLayout(log_card)
        log_layout.setContentsMargins(20, 15, 20, 16)
        log_layout.setSpacing(9)
        log_header = QHBoxLayout()
        log_header.addWidget(self._section_title("Activity"))
        log_header.addStretch(1)
        self.status_label = QLabel("Ready")
        self.status_label.setObjectName("statusLabel")
        log_header.addWidget(self.status_label)
        log_layout.addLayout(log_header)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(1500)
        self.log_view.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self.log_view.setPlaceholderText(
            "Timestamped database, API, and processing messages will appear here."
        )
        log_layout.addWidget(self.log_view, 1)
        outer.addWidget(log_card, 1)
        footer = QHBoxLayout()
        footer.addStretch(1)
        copyright_label = QLabel("Copyright © Martin K. Mwila 2026")
        copyright_label.setObjectName("subtitle")
        copyright_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        footer.addWidget(copyright_label)
        outer.addLayout(footer)

        self.statusBar().showMessage("Ready")

    @staticmethod
    def _card() -> QFrame:
        frame = QFrame()
        frame.setObjectName("card")
        frame.setFrameShape(QFrame.Shape.StyledPanel)
        return frame

    @staticmethod
    def _section_title(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("sectionTitle")
        label.setFont(QFont("Segoe UI", 11, QFont.Weight.DemiBold))
        return label

    def _load_settings(self) -> None:
        self._load_database_profiles()
        raw_manufacturers = self.settings.value(
            "manufacturer_names", "[]", type=str
        )
        try:
            loaded_manufacturers = json.loads(raw_manufacturers)
        except json.JSONDecodeError as exc:
            self._append_log(f"Could not read the manufacturer list: {exc}")
            loaded_manufacturers = []
        if isinstance(loaded_manufacturers, list):
            self.manufacturer_names = sorted(
                {
                    str(name).strip()
                    for name in loaded_manufacturers
                    if str(name).strip()
                },
                key=str.casefold,
            )
        else:
            self._append_log("Saved manufacturer list had an unexpected format.")
        image_list_initialized = self.settings.value(
            "manufacturer_image_list_seeded_v1", False, type=bool
        )
        if not image_list_initialized:
            self.manufacturer_names = merge_default_manufacturers(
                self.manufacturer_names
            )
            self.settings.setValue(
                "manufacturer_names",
                json.dumps(self.manufacturer_names, ensure_ascii=False),
            )
            self._append_log(
                f"Added the provided starter list; "
                f"{len(self.manufacturer_names)} manufacturers are available."
            )
            self.settings.setValue("manufacturer_image_list_seeded_v1", True)
            self.settings.sync()
            if self.settings.status() != QSettings.Status.NoError:
                self._append_log(
                    "Could not save the initial manufacturer list to settings."
                )
        self.client_id.setText(self.settings.value("client_id", "", type=str))
        self.client_secret.setText(
            self.settings.value("client_secret", "", type=str)
        )
        user = self.settings.value("user", "", type=str).strip()
        if not user:
            for key in ("create_user", "modified_user", "checked_user"):
                user = self.settings.value(key, "", type=str).strip()
                if user:
                    break
        self.user.setText(user)
        legacy_company_name = self.settings.value(
            "company_name", DEFAULT_COMPANY_NAME, type=str
        ).strip()
        short_name = self.settings.value(
            "company_short_name",
            legacy_company_name or DEFAULT_COMPANY_NAME,
            type=str,
        ).strip()
        self.company_short_name.setText(
            short_name or legacy_company_name or DEFAULT_COMPANY_NAME
        )
        self.company_full_name = (
            self.settings.value(
                "company_full_name",
                legacy_company_name or short_name or DEFAULT_COMPANY_NAME,
                type=str,
            ).strip()
            or short_name
            or legacy_company_name
            or DEFAULT_COMPANY_NAME
        )
        self.company_logo_path = self.settings.value(
            "company_logo_path", "", type=str
        )
        self.use_generic_company_logo = self.settings.value(
            "use_generic_company_logo", False, type=bool
        )
        self.show_company_full_name = self.settings.value(
            "show_company_full_name", False, type=bool
        )
        if self.company_logo_path and QPixmap(self.company_logo_path).isNull():
            self._append_log(
                "The saved company logo could not be loaded; showing the generic logo."
            )
        self.sim_file_path.setText(
            self.settings.value("sim_file_path", "", type=str)
        )
        self.library_path.setText(self.settings.value("library_path", "", type=str))
        self.footprint_path.setText(
            self.settings.value("footprint_path", "", type=str)
        )
        saved_theme = self.settings.value("theme", "Auto / System", type=str)
        index = self.theme_choice.findText(saved_theme)
        self.theme_choice.setCurrentIndex(index if index >= 0 else 0)
        self._refresh_company_branding()

    def _load_database_profiles(self) -> None:
        raw_profiles = self.settings.value("database_profiles", "", type=str)
        profiles: list[dict[str, str]] = []
        if raw_profiles:
            try:
                decoded = json.loads(raw_profiles)
            except json.JSONDecodeError as exc:
                self._append_log(f"Could not read saved database profiles: {exc}")
                decoded = []
            if isinstance(decoded, list):
                for item in decoded:
                    if not isinstance(item, dict):
                        continue
                    profile_id = str(item.get("id") or "").strip()
                    name = str(item.get("name") or "").strip()
                    if profile_id and name:
                        profiles.append(
                            {
                                "id": profile_id,
                                "name": name,
                                "url": str(item.get("url") or "").strip(),
                            }
                        )
            elif raw_profiles:
                self._append_log(
                    "Saved database profiles had an unexpected format; "
                    "using the legacy connection setting."
                )

        if not profiles:
            legacy_url = self.settings.value(
                "database_url", DEFAULT_DATABASE_URL, type=str
            )
            profiles = [
                {"id": uuid.uuid4().hex, "name": "Default", "url": legacy_url}
            ]
        self.database_profiles = profiles
        stored_default_id = self.settings.value(
            "default_database_profile_id", "", type=str
        )
        profile_ids = {profile["id"] for profile in profiles}
        self.default_database_profile_id = (
            stored_default_id
            if stored_default_id in profile_ids
            else profiles[0]["id"]
        )
        selected_id = self.default_database_profile_id

        self._loading_profiles = True
        self.database_profile.clear()
        for profile in profiles:
            self.database_profile.addItem(profile["name"], profile["id"])
        selected_index = self.database_profile.findData(selected_id)
        self.database_profile.setCurrentIndex(max(selected_index, 0))
        self.current_database_profile_id = str(
            self.database_profile.currentData() or ""
        )
        self.database_url.setText(self._current_profile_url())
        self._loading_profiles = False
        self._refresh_profile_controls()

    def _current_profile(self) -> dict[str, str] | None:
        return next(
            (
                profile
                for profile in self.database_profiles
                if profile["id"] == self.current_database_profile_id
            ),
            None,
        )

    def _current_profile_url(self) -> str:
        profile = self._current_profile()
        return profile["url"] if profile else ""

    def _store_current_profile_url(self) -> None:
        profile = self._current_profile()
        if profile is not None:
            profile["url"] = self.database_url.text().strip()

    def _database_profile_changed(self, index: int) -> None:
        if self._loading_profiles or index < 0:
            return
        self._store_current_profile_url()
        selected_id = str(self.database_profile.itemData(index) or "")
        self.current_database_profile_id = selected_id
        self.database_url.setText(self._current_profile_url())
        self._refresh_profile_controls()
        self._save_settings()

    def _refresh_profile_controls(self) -> None:
        selected = self._current_profile()
        default = next(
            (
                profile
                for profile in self.database_profiles
                if profile["id"] == self.default_database_profile_id
            ),
            None,
        )
        self.default_profile_hint.setText(
            f"Startup default: {default['name']}" if default else ""
        )
        is_default = (
            selected is not None
            and selected["id"] == self.default_database_profile_id
        )
        self.set_default_button.setEnabled(selected is not None and not is_default)
        self.delete_profile_button.setEnabled(len(self.database_profiles) > 1)

    def _add_database_profile(self) -> None:
        name, accepted = QInputDialog.getText(
            self, APP_NAME, "Name for the new database connection:"
        )
        if not accepted:
            return
        name = name.strip()
        if not name:
            QMessageBox.information(self, APP_NAME, "Enter a connection name.")
            return
        if any(
            profile["name"].casefold() == name.casefold()
            for profile in self.database_profiles
        ):
            QMessageBox.information(
                self, APP_NAME, "A connection with that name already exists."
            )
            return

        self._store_current_profile_url()
        profile = {"id": uuid.uuid4().hex, "name": name, "url": ""}
        self.database_profiles.append(profile)
        self._loading_profiles = True
        self.database_profile.addItem(profile["name"], profile["id"])
        self.database_profile.setCurrentIndex(self.database_profile.count() - 1)
        self.current_database_profile_id = profile["id"]
        self.database_url.clear()
        self._loading_profiles = False
        self._refresh_profile_controls()
        self._save_settings()
        self._append_log(
            f"Added “{name}”. Enter its connection URL and save settings."
        )
        self.database_url.setFocus()

    def _delete_database_profile(self) -> None:
        profile = self._current_profile()
        if profile is None or len(self.database_profiles) <= 1:
            return
        answer = QMessageBox.question(
            self,
            APP_NAME,
            f"Delete the saved connection “{profile['name']}”?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self.database_profiles = [
            item
            for item in self.database_profiles
            if item["id"] != profile["id"]
        ]
        if self.default_database_profile_id == profile["id"]:
            self.default_database_profile_id = self.database_profiles[0]["id"]
        selected_id = self.default_database_profile_id
        self._loading_profiles = True
        self.database_profile.clear()
        for item in self.database_profiles:
            self.database_profile.addItem(item["name"], item["id"])
        index = self.database_profile.findData(selected_id)
        self.database_profile.setCurrentIndex(max(index, 0))
        self.current_database_profile_id = str(
            self.database_profile.currentData() or ""
        )
        self.database_url.setText(self._current_profile_url())
        self._loading_profiles = False
        self._refresh_profile_controls()
        self._save_settings()
        self._append_log(f"Deleted saved connection “{profile['name']}”.")

    def _set_default_database_profile(self) -> None:
        profile = self._current_profile()
        if profile is None:
            return
        self.default_database_profile_id = profile["id"]
        self._refresh_profile_controls()
        self._save_settings()
        self._append_log(f"“{profile['name']}” will be selected at startup.")

    def _save_settings(self) -> None:
        self._store_current_profile_url()
        company_short_name = (
            self.company_short_name.text().strip() or DEFAULT_COMPANY_NAME
        )
        values = {
            "database_url": self.database_url.text().strip(),
            "database_profiles": json.dumps(
                self.database_profiles, ensure_ascii=False
            ),
            "default_database_profile_id": self.default_database_profile_id,
            "manufacturer_names": json.dumps(
                self.manufacturer_names, ensure_ascii=False
            ),
            "client_id": self.client_id.text().strip(),
            "client_secret": self.client_secret.text(),
            "user": self.user.text().strip(),
            "company_name": company_short_name,
            "company_short_name": company_short_name,
            "company_full_name": self.company_full_name,
            "company_logo_path": self.company_logo_path,
            "use_generic_company_logo": self.use_generic_company_logo,
            "show_company_full_name": self.show_company_full_name,
            "sim_file_path": self.sim_file_path.text().strip(),
            "library_path": self.library_path.text().strip(),
            "footprint_path": self.footprint_path.text().strip(),
            "theme": self.theme_choice.currentText(),
        }
        for key, value in values.items():
            self.settings.setValue(key, value)
        for key in ("create_user", "modified_user", "checked_user"):
            self.settings.remove(key)
        self.settings.sync()
        if self.settings.status() != QSettings.Status.NoError:
            self._append_log(
                "Could not persist settings. Check the user settings store."
            )
            return
        self.statusBar().showMessage("Settings saved", 3000)
        self._append_log("Settings saved.")

    def _manage_manufacturers(self) -> None:
        dialog = ManufacturerListDialog(self.manufacturer_names, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.manufacturer_names = dialog.names()
        self._save_settings()
        self._append_log(
            f"Manufacturer list saved ({len(self.manufacturer_names)} name(s))."
        )

    def _manage_connections(self) -> None:
        dialog = ConnectionManagerDialog(
            self.database_profiles,
            self.default_database_profile_id,
            self.current_database_profile_id,
            self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.database_profiles = dialog.profiles()
        self.default_database_profile_id = dialog.default_profile_id()
        selected_id = dialog.selected_profile_id()
        self._loading_profiles = True
        self.database_profile.clear()
        for profile in self.database_profiles:
            self.database_profile.addItem(profile["name"], profile["id"])
        selected_index = self.database_profile.findData(selected_id)
        self.database_profile.setCurrentIndex(max(selected_index, 0))
        self.current_database_profile_id = str(
            self.database_profile.currentData() or ""
        )
        self.database_url.setText(self._current_profile_url())
        self._loading_profiles = False
        self._refresh_profile_controls()
        self._save_settings()
        self._append_log(
            f"Database connections saved ({len(self.database_profiles)} profile(s))."
        )

    def _manage_advanced_settings(self) -> None:
        values = {
            "client_id": self.client_id.text(),
            "client_secret": self.client_secret.text(),
            "user": self.user.text(),
            "company_short_name": self.company_short_name.text(),
            "company_full_name": self.company_full_name,
            "logo_path": self.company_logo_path,
            "use_generic_logo": self.use_generic_company_logo,
            "show_company_full_name": self.show_company_full_name,
            "sim_file_path": self.sim_file_path.text(),
            "library_path": self.library_path.text(),
            "footprint_path": self.footprint_path.text(),
        }
        dialog = AdvancedSettingsDialog(values, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        saved = dialog.values()
        try:
            selected_logo_path = saved["logo_path"].strip()
            logo_path = (
                self._persist_company_logo(selected_logo_path)
                if selected_logo_path
                and selected_logo_path != self.company_logo_path
                else self.company_logo_path
            )
        except (OSError, ValueError) as exc:
            QMessageBox.critical(
                self, APP_NAME, f"Could not save the selected company logo:\n\n{exc}"
            )
            return
        self.client_id.setText(saved["client_id"])
        self.client_secret.setText(saved["client_secret"])
        self.user.setText(saved["user"])
        self.company_short_name.setText(saved["company_short_name"])
        self.company_full_name = saved["company_full_name"].strip()
        self.company_logo_path = logo_path
        self.use_generic_company_logo = saved["use_generic_logo"]
        self.show_company_full_name = saved["show_company_full_name"]
        self._refresh_company_branding()
        self.sim_file_path.setText(saved["sim_file_path"])
        self.library_path.setText(saved["library_path"])
        self.footprint_path.setText(saved["footprint_path"])
        self._save_settings()

    @staticmethod
    def _persist_company_logo(source_path: str) -> str:
        if not source_path:
            return ""
        pixmap = QPixmap(source_path)
        if pixmap.isNull():
            raise ValueError("The selected logo image could not be loaded.")
        app_data = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.AppDataLocation
        )
        if not app_data:
            raise OSError("The application data directory is unavailable.")
        logo_directory = Path(app_data)
        logo_directory.mkdir(parents=True, exist_ok=True)
        destination = logo_directory / "company_logo.png"
        pixmap = pixmap.scaled(
            512,
            512,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        if not pixmap.save(str(destination), "PNG"):
            raise OSError(f"Could not write {destination}.")
        return str(destination)

    def _refresh_company_branding(self) -> None:
        full_name = self.company_full_name.strip()
        badge_name = (
            full_name
            or self.company_short_name.text().strip()
            or DEFAULT_COMPANY_NAME
        )
        selected_logo = (
            bool(self.company_logo_path)
            and not self.use_generic_company_logo
            and not QPixmap(self.company_logo_path).isNull()
        )
        if selected_logo:
            logo_width, logo_height = 208, 138
            label_width, label_height = 220, 150
        else:
            logo_width, logo_height = 140, 118
            label_width = 148
            label_height = 126
        self.company_logo_label.setFixedSize(label_width, label_height)
        self.company_logo_label.setPixmap(
            _company_logo_pixmap(
                self.company_logo_path if selected_logo else "",
                logo_width,
                logo_height,
                badge_name,
            )
        )
        show_caption = (
            selected_logo
            and bool(full_name)
            and self.show_company_full_name
        )
        self.company_name_display.setText(full_name if show_caption else "")
        self.company_name_display.setVisible(show_caption)

    def _apply_theme(self, choice: str) -> None:
        theme = {
            "Auto / System": "auto",
            "Dark": "dark",
            "Light": "light",
        }.get(choice, "auto")
        qdarktheme.setup_theme(theme)
        if hasattr(self, "settings"):
            self.settings.setValue("theme", choice)

    def _append_log(self, message: str) -> None:
        timestamp = datetime.now().astimezone().strftime("%H:%M:%S")
        self.log_view.appendPlainText(f"{timestamp}  {message}")

    def _set_busy(self, busy: bool, operation: str = "") -> None:
        self.process_button.setEnabled(not busy)
        self.check_button.setEnabled(not busy)
        self.browse_button.setEnabled(not busy)
        self.manufacturer_button.setEnabled(not busy)
        self.connections_button.setEnabled(not busy)
        self.advanced_settings_button.setEnabled(not busy)
        self.process_button.setText(
            "Working…"
            if busy
            and operation in {
                "search",
                "manual_context",
                "check_duplicate",
                "save",
            }
            else "Add Part"
        )
        self.check_button.setText(
            "Working…" if busy and operation == "lookup" else "Check Component"
        )
        self.browse_button.setText(
            "Working…"
            if busy and operation.startswith("browse_")
            else "Browse Components"
        )
        if self.active_record_dialog is not None:
            self.active_record_dialog.set_actions_enabled(not busy)
        if self.active_browse_dialog is not None:
            self.active_browse_dialog.set_loading(busy)
        self.status_label.setText("Working" if busy else "Ready")
        self.statusBar().showMessage(
            "Processing component request…" if busy else "Ready"
        )

    def _start_search(self) -> None:
        keyword, accepted = QInputDialog.getText(
            self, "Add Part", "Manufacturer part number:"
        )
        if not accepted:
            return
        keyword = keyword.strip()
        if not keyword:
            QMessageBox.information(
                self, APP_NAME, "Enter a manufacturer part number."
            )
            return
        if not self.client_id.text().strip() or not self.client_secret.text():
            answer = QMessageBox.question(
                self,
                "Digi-Key credentials",
                "Digi-Key credentials are not configured. Enter this component "
                "manually instead?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer == QMessageBox.StandardButton.Yes:
                self._start_manual_context(keyword)
            return
        self._run_operation("search", {"keyword": keyword})

    def _start_manual_context(self, mpn: str, *, queue_if_busy: bool = False) -> None:
        self._run_operation(
            "manual_context",
            {"mpn": mpn},
            queue_if_busy=queue_if_busy,
        )

    def _check_component(self) -> None:
        mpn, accepted = QInputDialog.getText(
            self, "Check Component", "Manufacturer part number:"
        )
        if not accepted:
            return
        mpn = mpn.strip()
        if not mpn:
            QMessageBox.information(
                self, APP_NAME, "Enter a manufacturer part number to check."
            )
            return
        self._run_operation("lookup", {"mpn": mpn})

    def _browse_components(self) -> None:
        self._run_operation("browse_tables", {})

    def _request_browse_page(
        self, table_name: str, offset: int, page_size: int
    ) -> None:
        if self.active_browse_dialog is None:
            return
        self.active_browse_dialog.set_loading(True)
        self._run_operation(
            "browse_page",
            {
                "table_name": table_name,
                "offset": offset,
                "page_size": page_size,
            },
            queue_if_busy=True,
        )

    def _open_browsed_component(self, record: dict[str, Any]) -> None:
        self._run_operation(
            "browse_record",
            {
                "table_name": record.get("_table_name", ""),
                "mpn": record.get(MPN_COLUMN, ""),
            },
            queue_if_busy=True,
        )

    def _run_operation(
        self,
        operation: str,
        payload: dict[str, Any],
        *,
        queue_if_busy: bool = False,
    ) -> None:
        if self.worker is not None and self.worker.isRunning():
            if queue_if_busy:
                self.pending_operation = (operation, payload)
            return
        if not self.database_url.text().strip():
            QMessageBox.information(
                self,
                APP_NAME,
                "Choose a saved database connection and enter its connection URL.",
            )
            self.database_url.setFocus()
            return
        if operation == "search" and (
            not self.client_id.text().strip()
            or not self.client_secret.text().strip()
        ):
            QMessageBox.information(
                self, APP_NAME, "Enter your Digi-Key API client ID and client secret."
            )
            self.client_id.setFocus()
            return
        self._save_settings()
        config: dict[str, Any] = {
            "database_url": self.database_url.text().strip(),
            "client_id": self.client_id.text().strip(),
            "client_secret": self.client_secret.text(),
            "user": self.user.text().strip(),
            "company_name": self.company_short_name.text().strip()
            or DEFAULT_COMPANY_NAME,
            "library_path": self.library_path.text().strip(),
            "footprint_path": self.footprint_path.text().strip(),
        }
        self.worker = ProcessingThread(config, operation, payload)
        self.active_operation_payload = dict(payload)
        self.worker.log_message.connect(self._append_log)
        self.worker.result_ready.connect(self._operation_result)
        self.worker.failed.connect(self._operation_failed)
        self.worker.finished.connect(self._worker_finished)
        self._set_busy(True, operation)
        self._append_log(f"Starting {operation} operation.")
        self.worker.start()

    def _operation_result(self, operation: str, result: Any) -> None:
        if operation == "search":
            components = result or []
            self._append_log(
                f"Digi-Key returned {len(components)} exact part match(es)."
            )
            if not components:
                mpn = str(self.active_operation_payload.get("keyword", ""))
                answer = QMessageBox.question(
                    self,
                    APP_NAME,
                    "Digi-Key did not return an exact match for that manufacturer "
                    "part number. Would you like to enter it manually?",
                    QMessageBox.StandardButton.Yes
                    | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes,
                )
                if answer == QMessageBox.StandardButton.Yes and mpn:
                    self._start_manual_context(mpn, queue_if_busy=True)
                return
            component = components[0]
            if len(components) > 1:
                self._append_log(
                    "More than one exact Digi-Key match was returned; opening the "
                    "first match for review."
                )
            if not component.get("_parameters"):
                answer = QMessageBox.question(
                    self,
                    "No Digi-Key parameters",
                    "Digi-Key returned the part but no parameters. Continue to "
                    "the review form and enter the details manually?",
                    QMessageBox.StandardButton.Yes
                    | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
            self._review_component(component)
        elif operation == "manual_context":
            mpn = str(self.active_operation_payload.get("mpn", ""))
            self._append_log(f"Preparing manual entry for {mpn}.")
            available_tables = list(result.get("available_tables") or [])
            table_name = "uncategorized"
            common_fields = list(result.get("common_parameter_fields") or [])
            component = {
                MPN_COLUMN: mpn,
                "Description": "",
                "Comment": mpn,
                "Manufacturer": "",
                "Lifecycle": "",
                "Package": "",
                "Supplier 1": "Digi-Key",
                "Supplier Part Number 1": "",
                "Supplier 2": "LCSC",
                "Supplier Part Number 2": "",
                "Library Path": "",
                "Library Ref": "",
                "Footprint Path": "",
                "Footprint Ref": "",
                "_table_name": table_name,
                "_category_folder": "",
                "_company_part_number_column": company_part_number_column(
                    self.company_short_name.text().strip() or DEFAULT_COMPANY_NAME
                ),
                "_table_company_columns": result.get("table_company_columns") or {},
                "_available_tables": sorted(set(available_tables + [table_name])),
                "_common_parameter_fields": common_fields,
                "_common_component_fields": list(
                    result.get("common_component_fields") or []
                ),
                "_parameters": {name: "" for name in common_fields},
            }
            self._review_component(component)
        elif operation == "lookup":
            exact_records = result.get("exact") or []
            similar_records = result.get("similar") or []
            if exact_records:
                self._append_log(
                    f"Found {len(exact_records)} exact database record(s) for "
                    f"{exact_records[0].get(MPN_COLUMN, '')}."
                )
                self._show_record_dialog(exact_records)
            elif similar_records:
                self._append_log(
                    f"No exact match for {result.get('query', '')}; found "
                    f"{len(similar_records)} close MPN match(es)."
                )
                self._show_record_dialog(
                    similar_records,
                    match_description=(
                        f"No exact match for {result.get('query', '')}. "
                        "Select a close match to review or update."
                    ),
                )
            else:
                QMessageBox.information(
                    self,
                    APP_NAME,
                    "No exact or close Manufacturer Part Number matches were found.",
                )
                self._append_log("Component lookup returned no exact or close matches.")
        elif operation == "browse_tables":
            tables = list(result or [])
            if not tables:
                QMessageBox.information(
                    self, APP_NAME, "No component tables are available to browse."
                )
                return
            dialog = ComponentBrowseDialog(tables, self)
            self.active_browse_dialog = dialog
            dialog.page_requested.connect(self._request_browse_page)
            dialog.component_selected.connect(self._open_browsed_component)
            dialog.finished.connect(
                lambda _result: setattr(self, "active_browse_dialog", None)
            )
            dialog.show()
            dialog.request_initial_page()
        elif operation == "browse_page":
            if self.active_browse_dialog is not None:
                self.active_browse_dialog.set_page(result)
        elif operation == "browse_record":
            if self.active_browse_dialog is not None:
                self.active_browse_dialog.accept()
                self.active_browse_dialog = None
            self._show_record_dialog(
                [result], match_description="Selected component from browser"
            )
        elif operation == "verify":
            if self.active_record_dialog is not None:
                self.active_record_dialog.set_verification(result)
            if result.get("valid"):
                self._append_log("Verification passed: required fields are populated.")
            else:
                missing = ", ".join(result.get("missing_fields") or [])
                self._append_log(f"Verification failed. Missing: {missing}.")
        elif operation == "check_duplicate":
            payload = self.active_operation_payload
            component = payload["component"]
            overwrite_existing = False
            if result:
                answer = QMessageBox.question(
                    self,
                    "Component already exists",
                    f"{component.get(MPN_COLUMN, '')} already exists in "
                    f"`{component.get('_table_name', '')}`. Overwrite the saved "
                    "component fields with these values? Choose No to return to "
                    "the form and select another destination table.",
                    QMessageBox.StandardButton.Yes
                    | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    self._append_log(
                        f"Did not overwrite existing {component.get(MPN_COLUMN, '')}."
                    )
                    self._show_component_editor(
                        component,
                        variant_mode=bool(payload.get("variant_mode")),
                    )
                    return
                overwrite_existing = True
            self._run_operation(
                "save",
                {
                    "component": component,
                    "overwrite_existing": overwrite_existing,
                },
                queue_if_busy=True,
            )
        elif operation == "save":
            component = self.active_operation_payload.get("component") or {}
            available_tables = list(component.get("_available_tables") or [])
            saved_table = str(result.get("_table_name") or "")
            if saved_table and not any(
                name.casefold() == saved_table.casefold()
                for name in available_tables
            ):
                available_tables.append(saved_table)
            result["_available_tables"] = available_tables
            for name in (
                "_table_company_columns",
                "_common_parameter_fields",
                "_common_component_fields",
                "_company_part_number_column",
            ):
                if name in component:
                    result[name] = component[name]
            self._append_log(
                f"Saved {result.get(MPN_COLUMN, '')} in "
                f"`{result.get('_table_name', '')}`."
            )
            self._review_component_variant(result)
        elif operation == "refresh":
            components = result or []
            if self.active_edit_dialog is not None:
                self.active_edit_dialog.set_refreshing(False)
            if not components:
                QMessageBox.information(
                    self,
                    APP_NAME,
                    "Digi-Key did not return an exact match for that part number.",
                )
                return
            if self.active_edit_dialog is not None:
                self.active_edit_dialog.apply_digikey_refresh(components[0])
                self._append_log(
                    f"Updated the review form from Digi-Key for "
                    f"{components[0].get(MPN_COLUMN, '')}."
                )
        elif operation == "update":
            if self.active_record_dialog is not None:
                self.active_record_dialog.replace_record(result)
            self._append_log(
                f"Updated {result.get(MPN_COLUMN, '')} in "
                f"`{result.get('_table_name', '')}`."
            )
            QMessageBox.information(self, APP_NAME, "Component updated.")
        elif operation == "delete":
            if result.get("deleted"):
                if self.active_record_dialog is not None:
                    self.active_record_dialog.remove_record(
                        {
                            "_table_name": result["table_name"],
                            MPN_COLUMN: result["mpn"],
                        }
                    )
                self._append_log("Component deleted.")
            else:
                QMessageBox.information(
                    self, APP_NAME, "The component record was not found to delete."
                )

    def _review_component(self, component: dict[str, Any]) -> None:
        component["Library Path"] = _append_category_folder(
            component.get("Library Path") or self.library_path.text().strip(),
            component.get("_category_folder", ""),
        )
        component["Footprint Path"] = (
            component.get("Footprint Path") or self.footprint_path.text().strip()
        )
        component["Sim File"] = (
            component.get("Sim File") or self.sim_file_path.text().strip()
        )
        if not self.manufacturer_names:
            QMessageBox.information(
                self,
                APP_NAME,
                "Add canonical manufacturer names with Manage Manufacturers "
                "before reviewing a component.",
            )
            return
        self._show_component_editor(component)

    def _review_component_variant(self, record: dict[str, Any]) -> None:
        self._show_component_editor(
            self._edit_data_for_record(record),
            variant_mode=True,
        )

    def _show_component_editor(
        self, component: dict[str, Any], *, variant_mode: bool = False
    ) -> None:
        review = ComponentEditDialog(
            component,
            self.manufacturer_names,
            self,
            variant_mode=variant_mode,
        )
        self.active_edit_dialog = review
        review.refresh_requested.connect(self._refresh_from_digikey)
        review.manufacturer_added.connect(self._add_inline_manufacturer)
        if review.exec() == QDialog.DialogCode.Accepted:
            self.active_edit_dialog = None
            self._check_duplicate_before_save(
                review.component_data(), variant_mode=variant_mode
            )
        elif self.active_edit_dialog is review:
            self.active_edit_dialog = None

    def _check_duplicate_before_save(
        self, component: dict[str, Any], *, variant_mode: bool
    ) -> None:
        self._run_operation(
            "check_duplicate",
            {
                "component": component,
                "variant_mode": variant_mode,
            },
            queue_if_busy=True,
        )

    def _add_inline_manufacturer(self, name: str) -> None:
        if any(
            existing.casefold() == name.casefold()
            for existing in self.manufacturer_names
        ):
            return
        self.manufacturer_names = sorted(
            self.manufacturer_names + [name], key=str.casefold
        )
        self.settings.setValue(
            "manufacturer_names",
            json.dumps(self.manufacturer_names, ensure_ascii=False),
        )
        self._append_log(f"Added manufacturer {name} from the component form.")

    def _refresh_from_digikey(self, mpn: str) -> None:
        if not mpn:
            QMessageBox.information(
                self, APP_NAME, "Enter a manufacturer part number before updating."
            )
            return
        if not self.client_id.text().strip() or not self.client_secret.text():
            QMessageBox.information(
                self,
                APP_NAME,
                "Enter Digi-Key API credentials to update from Digi-Key.",
            )
            return
        if not self.database_url.text().strip():
            QMessageBox.information(
                self, APP_NAME, "Choose a saved database connection first."
            )
            return
        if self.active_edit_dialog is not None:
            self.active_edit_dialog.set_refreshing(True)
        self._run_operation("refresh", {"keyword": mpn})

    def _operation_failed(self, operation: str, error: str) -> None:
        self._append_log(f"ERROR during {operation}: {error}")
        if operation == "refresh" and self.active_edit_dialog is not None:
            self.active_edit_dialog.set_refreshing(False)
        if operation == "search":
            mpn = str(self.active_operation_payload.get("keyword", ""))
            answer = QMessageBox.question(
                self,
                "Digi-Key lookup failed",
                f"Digi-Key could not complete the lookup:\n\n{error}\n\n"
                "Would you like to continue with manual entry?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer == QMessageBox.StandardButton.Yes and mpn:
                self._start_manual_context(mpn, queue_if_busy=True)
            return
        if operation == "verify" and self.active_record_dialog is not None:
            self.active_record_dialog.set_verification_error(error)
        self.status_label.setText("Error")
        QMessageBox.critical(
            self, APP_NAME, f"{operation.capitalize()} failed:\n\n{error}"
        )

    def _show_record_dialog(
        self,
        records: list[dict[str, Any]],
        *,
        match_description: str = "Exact Manufacturer Part Number matches",
    ) -> None:
        dialog = ComponentRecordDialog(
            records, self, match_description=match_description
        )
        self.active_record_dialog = dialog
        dialog.verify_requested.connect(self._verify_record)
        dialog.update_requested.connect(self._update_record)
        dialog.delete_requested.connect(self._delete_record)
        dialog.exec()
        self.active_record_dialog = None

    def _verify_record(self, record: dict[str, Any]) -> None:
        company_column = _record_company_part_number_column(
            record,
            self.company_short_name.text().strip() or DEFAULT_COMPANY_NAME,
        )
        verification = ComponentVerificationDialog(record, company_column, self)
        if verification.exec() != QDialog.DialogCode.Accepted:
            return
        self._run_operation(
            "verify",
            {
                "table_name": record.get("_table_name", ""),
                "mpn": record.get(MPN_COLUMN, ""),
                "required_fields": list(REQUIRED_COMPONENT_FIELDS),
                "editable_values": verification.values(),
            },
        )

    def _edit_data_for_record(
        self, record: dict[str, Any]
    ) -> dict[str, Any]:
        component = dict(record)
        company_column = _record_company_part_number_column(
            component,
            self.company_short_name.text().strip() or DEFAULT_COMPANY_NAME,
        )
        component["_company_part_number_column"] = company_column
        component["Sim File"] = (
            component.get("Sim File") or self.sim_file_path.text().strip()
        )
        parameters = {
            name: value
            for name, value in component.items()
            if name not in BASELINE_COLUMN_NAMES
            and name != company_column
            and not name.startswith("_")
        }
        component["_parameters"] = parameters
        return component

    def _update_record(self, record: dict[str, Any]) -> None:
        if not self.manufacturer_names:
            QMessageBox.information(
                self,
                APP_NAME,
                "Add canonical manufacturer names with Manage Manufacturers "
                "before updating a component.",
            )
            return
        review = ComponentEditDialog(
            self._edit_data_for_record(record), self.manufacturer_names, self
        )
        self.active_edit_dialog = review
        review.refresh_requested.connect(self._refresh_from_digikey)
        review.manufacturer_added.connect(self._add_inline_manufacturer)
        if review.exec() == QDialog.DialogCode.Accepted:
            self.active_edit_dialog = None
            self._run_operation(
                "update",
                {"component": review.component_data()},
                queue_if_busy=True,
            )
        elif self.active_edit_dialog is review:
            self.active_edit_dialog = None

    def _delete_record(self, record: dict[str, Any]) -> None:
        answer = QMessageBox.question(
            self,
            APP_NAME,
            f"Delete {record.get(MPN_COLUMN, '')} from "
            f"`{record.get('_table_name', '')}`? This cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._run_operation(
                "delete",
                {
                    "table_name": record.get("_table_name", ""),
                    "mpn": record.get(MPN_COLUMN, ""),
                },
            )

    def _worker_finished(self) -> None:
        if self.pending_operation is not None:
            operation, payload = self.pending_operation
            self.pending_operation = None
            QTimer.singleShot(
                0, lambda: self._run_operation(operation, payload)
            )
            return
        self._set_busy(False)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.worker is not None and self.worker.isRunning():
            QMessageBox.information(
                self,
                APP_NAME,
                "Wait for the current component operation to finish before closing.",
            )
            event.ignore()
            return
        self._save_settings()
        event.accept()


def main() -> None:
    app = QApplication([])
    app.setOrganizationName(APP_ORGANIZATION)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    window = ModernAltiumDbApp()
    window.show()
    app.exec()
