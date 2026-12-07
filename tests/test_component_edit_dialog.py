import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QSettings, Qt
from PyQt6.QtGui import QColor, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
)

from altium_dblib_manager.app import (
    ADD_MANUFACTURER_OPTION_DATA,
    AdvancedSettingsDialog,
    ComponentEditDialog,
    ConnectionProfileDialog,
    ModernAltiumDbApp,
    _company_logo_pixmap,
    _lifecycle_warning_status,
)
from altium_dblib_manager.engine import MPN_COLUMN, company_part_number_column
from sqlalchemy.engine import make_url


class ComponentEditDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QApplication.instance() or QApplication([])

    def test_connection_profile_tests_and_saves_structured_mysql_details(self) -> None:
        dialog = ConnectionProfileDialog({"name": "Office"})
        dialog.server_input.setText(r"\\10.0.0.250")
        dialog.username_input.setText("db_user")
        dialog.password_input.setText("p@ss:word")
        self.assertEqual(dialog.port_input.value(), 3306)
        self.assertFalse(dialog.save_button.isEnabled())

        fake_engine = MagicMock()
        connection = MagicMock()
        fake_engine.connect.return_value.__enter__.return_value = connection
        schema_inspector = MagicMock()
        schema_inspector.get_schema_names.return_value = ["components", "parts"]
        with (
            patch(
                "altium_dblib_manager.app.create_engine",
                return_value=fake_engine,
            ) as create_engine,
            patch(
                "altium_dblib_manager.app.inspect",
                return_value=schema_inspector,
            ),
        ):
            dialog._test_connection()

        test_url = create_engine.call_args.args[0]
        self.assertEqual(test_url.host, "10.0.0.250")
        self.assertEqual(test_url.port, 3306)
        self.assertEqual(schema_inspector.get_schema_names.call_count, 1)
        self.assertEqual(dialog.schema_input.count(), 3)
        dialog.schema_input.setCurrentIndex(
            dialog.schema_input.findData("parts")
        )
        self.assertTrue(dialog.save_button.isEnabled())
        name, saved_url = dialog.values()
        parsed_url = make_url(saved_url)
        self.assertEqual(name, "Office")
        self.assertEqual(parsed_url.username, "db_user")
        self.assertEqual(parsed_url.password, "p@ss:word")
        self.assertEqual(parsed_url.host, "10.0.0.250")
        self.assertEqual(parsed_url.database, "parts")

        dialog.port_input.setValue(3307)
        self.assertFalse(dialog.save_button.isEnabled())
        self.assertEqual(dialog.schema_input.count(), 1)
        dialog.close()

    def test_connection_profile_loads_existing_mysql_url_for_editing(self) -> None:
        dialog = ConnectionProfileDialog(
            {
                "name": "Existing",
                "url": "mysql+pymysql://db_user:p%40ss@db.example:3307/parts",
            }
        )
        self.assertEqual(dialog.server_input.text(), "db.example")
        self.assertEqual(dialog.port_input.value(), 3307)
        self.assertEqual(dialog.username_input.text(), "db_user")
        self.assertEqual(dialog.password_input.text(), "p@ss")
        self.assertEqual(dialog.schema_input.currentData(), "parts")
        self.assertFalse(dialog.save_button.isEnabled())
        dialog.close()

    def test_variant_save_requires_a_changed_manufacturer_part_number(self) -> None:
        dialog = ComponentEditDialog(
            {
                MPN_COLUMN: "PCA9306DCUR",
                "Manufacturer": "Texas Instruments",
                "Description": "Voltage translator",
                "_table_name": "level_shifters",
                "_available_tables": [
                    "level_shifters",
                    "alternate_parts",
                ],
                "_company_part_number_column": "Company Part Number",
                "_parameters": {"Package / Case": "8-VSSOP"},
            },
            ["Texas Instruments"],
            variant_mode=True,
        )
        mpn_editor = dialog.editors[MPN_COLUMN]
        self.assertIsInstance(mpn_editor, QLineEdit)
        self.assertFalse(mpn_editor.isReadOnly())
        self.assertFalse(dialog.save_button.isEnabled())

        dialog.editors["Description"].setText("Updated description")
        self.assertFalse(dialog.save_button.isEnabled())
        mpn_editor.setText("PCA9306DCUT")
        self.assertTrue(dialog.save_button.isEnabled())
        mpn_editor.setText("PCA9306DCUR")
        self.assertFalse(dialog.save_button.isEnabled())

        alternate_table = dialog.table_choice.findText("alternate_parts")
        dialog.table_choice.setCurrentIndex(alternate_table)
        self.assertTrue(dialog.save_button.isEnabled())
        dialog.table_choice.setCurrentIndex(
            dialog.table_choice.findText("level_shifters")
        )
        self.assertFalse(dialog.save_button.isEnabled())
        dialog.close()

    def test_digikey_refresh_updates_fetched_fields_and_parameters(self) -> None:
        dialog = ComponentEditDialog(
            {
                MPN_COLUMN: "PCA9306DCUT",
                "Manufacturer": "Texas Instruments",
                "Description": "Old description",
                "Library Path": "C:\\Symbols",
                "_table_name": "level_shifters",
                "_company_part_number_column": "Company Part Number",
                "_parameters": {"Package / Case": "8-VSSOP"},
            },
            ["Texas Instruments"],
        )

        dialog.set_refreshing(True)
        self.assertEqual(dialog.refresh_button.text(), "Working…")
        self.assertFalse(dialog.isEnabled())
        dialog.set_refreshing(False)
        self.assertEqual(dialog.refresh_button.text(), "Update from Digi-Key")
        self.assertTrue(dialog.isEnabled())

        dialog.apply_digikey_refresh(
            {
                "Description": "Updated description",
                "Library Path": "",
                "_parameters": {
                    "Package / Case": "8-SOIC",
                    "Supply Voltage": "1.2V to 3.6V",
                },
            }
        )

        self.assertEqual(dialog.editors["Description"].text(), "Updated description")
        self.assertEqual(dialog.editors["Library Path"].text(), "C:\\Symbols")
        self.assertEqual(dialog.parameter_values["Package / Case"], "8-SOIC")
        self.assertEqual(
            dialog.parameter_values["Supply Voltage"], "1.2V to 3.6V"
        )
        dialog.close()

    def test_manufacturer_dropdown_can_add_a_name_inline(self) -> None:
        dialog = ComponentEditDialog(
            {
                MPN_COLUMN: "PCA9306DCUT",
                "Manufacturer": "Texas Instruments",
                "_table_name": "level_shifters",
                "_parameters": {},
                "_common_component_fields": ["Manufacturer"],
            },
            ["Texas Instruments"],
        )
        self.assertNotIn("Manufacturer", dialog.editors)
        added_names: list[str] = []
        dialog.manufacturer_added.connect(added_names.append)
        add_option = dialog.manufacturer_choice.findData(
            ADD_MANUFACTURER_OPTION_DATA
        )

        with patch(
            "altium_dblib_manager.app.QInputDialog.getText",
            return_value=("Acme Components", True),
        ):
            dialog.manufacturer_choice.setCurrentIndex(add_option)

        self.assertEqual(
            dialog.manufacturer_choice.currentText(), "Acme Components"
        )
        self.assertEqual(added_names, ["Acme Components"])
        self.assertEqual(
            dialog.manufacturer_choice.findData(ADD_MANUFACTURER_OPTION_DATA),
            dialog.manufacturer_choice.count() - 1,
        )
        dialog.close()

    def test_obsolete_and_nrnd_lifecycles_require_explicit_continue(self) -> None:
        dialog = ComponentEditDialog(
            {
                MPN_COLUMN: "PCA9306DCUT",
                "Manufacturer": "Texas Instruments",
                "_table_name": "level_shifters",
                "_parameters": {},
            },
            ["Texas Instruments"],
        )
        self.assertEqual(_lifecycle_warning_status("Obsolete"), "obsolete")
        self.assertEqual(
            _lifecycle_warning_status(
                "NRND (Not Recommended for New Design)"
            ),
            "NRND (not recommended for new designs)",
        )
        self.assertIsNone(_lifecycle_warning_status("Active"))

        with patch("altium_dblib_manager.app.QMessageBox") as message_box:
            warning = message_box.return_value
            continue_button = object()
            cancel_button = object()
            warning.addButton.side_effect = [
                continue_button,
                cancel_button,
                continue_button,
                cancel_button,
            ]
            warning.clickedButton.side_effect = [cancel_button, continue_button]

            self.assertFalse(dialog._confirm_lifecycle_warning("Obsolete"))
            self.assertTrue(dialog._confirm_lifecycle_warning("NRND"))

        dialog.close()

    def test_logo_picker_previews_selected_image_before_save(self) -> None:
        dialog = AdvancedSettingsDialog(
            {
                "company_short_name": "MKM",
                "company_full_name": "MKM Technologies",
                "logo_path": "",
            }
        )
        self.assertFalse(dialog.logo_preview.pixmap().isNull())
        self.assertEqual(
            dialog.logo_preview.width(),
            dialog.logo_preview.pixmap().width() + 12,
        )
        self.assertEqual(dialog.logo_preview.height(), 178)
        self.assertEqual(dialog.logo_preview.pixmap().height(), 166)
        initial_badge_width = dialog.logo_preview.pixmap().width()
        self.assertEqual(dialog.company_preview.font().pointSize(), 14)
        self.assertEqual(dialog.company_preview.text(), "")
        self.assertTrue(dialog.company_preview.isHidden())
        self.assertFalse(dialog.show_company_full_name_checkbox.isEnabled())
        self.assertEqual(dialog.values()["company_short_name"], "MKM")
        self.assertEqual(
            dialog.values()["company_full_name"], "MKM Technologies"
        )
        dialog.show()
        self.application.processEvents()
        dialog_layout = dialog.layout()
        top_gap = (
            dialog_layout.itemAt(2).geometry().top()
            - dialog_layout.itemAt(0).geometry().bottom()
        )
        bottom_gap = (
            dialog_layout.itemAt(5).geometry().top()
            - dialog_layout.itemAt(3).geometry().bottom()
        )
        self.assertLess(abs(top_gap - bottom_gap), 30)
        self.assertEqual(
            company_part_number_column(dialog.values()["company_short_name"]),
            "MKM Part Number",
        )
        dialog.fields["company_full_name"].setText(
            "MKM Technologies International Holdings Limited"
        )
        self.assertEqual(
            dialog.logo_preview.pixmap().width(), initial_badge_width
        )
        self.assertEqual(dialog.company_preview.text(), "")
        dialog.fields["company_full_name"].clear()
        self.assertEqual(dialog.company_preview.text(), "")
        self.assertTrue(dialog.company_preview.isHidden())
        dialog.fields["company_full_name"].setText("MKM Technologies")

        with tempfile.TemporaryDirectory() as directory:
            logo_path = Path(directory) / "logo.png"
            pixmap = QPixmap(24, 16)
            pixmap.fill(Qt.GlobalColor.blue)
            self.assertTrue(pixmap.save(str(logo_path), "PNG"))

            with patch(
                "altium_dblib_manager.app.QFileDialog.getOpenFileName",
                return_value=(str(logo_path), "Image files"),
            ):
                dialog._browse_logo()

            self.assertEqual(dialog.logo_path_field.text(), str(logo_path))
            self.assertFalse(dialog.logo_preview.pixmap().isNull())
            self.assertEqual(dialog.values()["logo_path"], str(logo_path))
            self.assertFalse(dialog.values()["use_generic_logo"])
            self.assertTrue(dialog.show_company_full_name_checkbox.isEnabled())
            dialog.show_company_full_name_checkbox.setChecked(True)
            self.assertEqual(dialog.company_preview.text(), "MKM Technologies")
            self.assertFalse(dialog.company_preview.isHidden())
            self.assertTrue(dialog.values()["show_company_full_name"])

            with tempfile.TemporaryDirectory() as app_data:
                with patch(
                    "altium_dblib_manager.app.QStandardPaths.writableLocation",
                    return_value=app_data,
                ):
                    saved_path = ModernAltiumDbApp._persist_company_logo(
                        str(logo_path)
                    )
                self.assertEqual(
                    saved_path, str(Path(app_data) / "company_logo.png")
                )
                self.assertFalse(QPixmap(saved_path).isNull())
        dialog.close()

    def test_logo_can_toggle_generic_and_warns_before_replacement(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            previous_logo = Path(directory) / "previous.png"
            replacement_logo = Path(directory) / "replacement.png"
            for path, color in (
                (previous_logo, Qt.GlobalColor.blue),
                (replacement_logo, Qt.GlobalColor.red),
            ):
                pixmap = QPixmap(32, 20)
                pixmap.fill(color)
                self.assertTrue(pixmap.save(str(path), "PNG"))

            dialog = AdvancedSettingsDialog(
                {
                    "company_short_name": "MKM",
                    "company_full_name": "MKM Technologies",
                    "logo_path": str(previous_logo),
                }
            )
            dialog._use_generic_logo()
            self.assertTrue(dialog.values()["use_generic_logo"])
            self.assertEqual(
                dialog.values()["logo_path"], str(previous_logo)
            )
            self.assertTrue(dialog.company_preview.isHidden())
            self.assertEqual(dialog.logo_preview.height(), 178)
            self.assertNotEqual(
                dialog.logo_preview.pixmap().toImage().pixelColor(100, 70),
                QColor(Qt.GlobalColor.blue),
            )

            dialog._use_selected_logo()
            self.assertFalse(dialog.values()["use_generic_logo"])
            self.assertEqual(
                dialog.logo_preview.pixmap().toImage().pixelColor(100, 70),
                QColor(Qt.GlobalColor.blue),
            )
            self.assertTrue(dialog.show_company_full_name_checkbox.isEnabled())
            dialog.show_company_full_name_checkbox.setChecked(True)
            self.assertEqual(dialog.company_preview.text(), "MKM Technologies")

            with (
                patch(
                    "altium_dblib_manager.app.QFileDialog.getOpenFileName",
                    return_value=(str(replacement_logo), "Image files"),
                ),
                patch(
                    "altium_dblib_manager.app.QMessageBox.question",
                    return_value=QMessageBox.StandardButton.No,
                ) as confirm_replace,
            ):
                dialog._browse_logo()

            self.assertEqual(confirm_replace.call_count, 1)
            self.assertEqual(
                dialog.logo_path_field.text(), str(previous_logo)
            )

            with (
                patch(
                    "altium_dblib_manager.app.QFileDialog.getOpenFileName",
                    return_value=(str(replacement_logo), "Image files"),
                ),
                patch(
                    "altium_dblib_manager.app.QMessageBox.question",
                    return_value=QMessageBox.StandardButton.Yes,
                ),
            ):
                dialog._browse_logo()

            self.assertEqual(
                dialog.logo_path_field.text(), str(replacement_logo)
            )
            self.assertFalse(dialog.values()["use_generic_logo"])
            dialog.close()

    def test_header_shows_saved_full_company_name(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            logo_path = Path(directory) / "logo.png"
            pixmap = QPixmap(32, 20)
            pixmap.fill(Qt.GlobalColor.blue)
            self.assertTrue(pixmap.save(str(logo_path), "PNG"))
            settings = QSettings(
                str(Path(directory) / "settings.ini"),
                QSettings.Format.IniFormat,
            )
            settings.setValue("company_short_name", "MKM")
            settings.setValue("company_name", "MKM")
            settings.setValue("company_full_name", "MKM Technologies")
            settings.setValue("company_logo_path", str(logo_path))
            settings.setValue("show_company_full_name", True)
            settings.setValue("manufacturer_image_list_seeded_v1", True)
            settings.sync()
            with patch(
                "altium_dblib_manager.app.QSettings", return_value=settings
            ):
                window = ModernAltiumDbApp()

            try:
                self.assertEqual(
                    window.company_name_display.text(), "MKM Technologies"
                )
                self.assertFalse(window.company_name_display.isHidden())
                self.assertGreaterEqual(window.company_name_display.width(), 220)
                self.assertEqual(window.company_logo_label.width(), 220)
                self.assertEqual(window.company_logo_label.height(), 150)
                self.assertEqual(window.company_logo_label.pixmap().width(), 208)

                long_name = "MKM Technologies International Holdings Limited"
                window.company_full_name = long_name
                window._refresh_company_branding()
                window.show()
                self.application.processEvents()
                self.assertEqual(window.company_name_display.text(), long_name)
                self.assertGreater(
                    window.company_name_display.height(),
                    window.company_name_display.fontMetrics().height(),
                )

                window.company_full_name = ""
                window._refresh_company_branding()
                self.assertTrue(window.company_name_display.isHidden())
                window.company_full_name = "MKM Technologies"
                window.use_generic_company_logo = True
                window._refresh_company_branding()
                self.assertTrue(window.company_name_display.isHidden())
                self.assertEqual(window.company_logo_label.height(), 126)
                self.assertEqual(window.company_logo_label.width(), 148)
                label_texts = {
                    label.text() for label in window.findChildren(QLabel)
                }
                self.assertIn("Copyright © Martin K. Mwila 2026", label_texts)
            finally:
                window.close()

    def test_company_full_name_is_optional_but_short_name_is_required(self) -> None:
        dialog = AdvancedSettingsDialog(
            {"company_short_name": "", "company_full_name": ""}
        )
        with patch("altium_dblib_manager.app.QMessageBox.information") as info:
            dialog._validate_and_accept()
        info.assert_called_once()
        self.assertNotEqual(dialog.result(), QDialog.DialogCode.Accepted)

        dialog.fields["company_short_name"].setText("MKM")
        dialog._validate_and_accept()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)

    def test_generic_logo_is_a_bright_oval_with_company_name(self) -> None:
        pixmap = _company_logo_pixmap("", 132, 92, "MKM Technologies")
        image = pixmap.toImage()
        bright_border_pixels = 0
        white_text_pixels = 0
        for y in range(image.height()):
            for x in range(image.width()):
                color = image.pixelColor(x, y)
                if color == QColor("#00D9FF"):
                    bright_border_pixels += 1
                if (
                    12 < x < image.width() - 12
                    and 12 < y < image.height() - 12
                    and color == QColor("#FFFFFF")
                ):
                    white_text_pixels += 1

        self.assertGreater(bright_border_pixels, 0)
        self.assertGreater(white_text_pixels, 0)

    def test_generic_logo_preview_fits_short_and_long_company_names(self) -> None:
        dialog = AdvancedSettingsDialog(
            {
                "company_short_name": "Inovtech",
                "company_full_name": "Inovtech",
                "logo_path": "",
            }
        )
        widths: list[int] = []
        for company_name in (
            "Inovtech",
            "MKM Technologies",
            "Excelitas Technology Inc.",
        ):
            dialog.fields["company_full_name"].setText(company_name)
            pixmap = dialog.logo_preview.pixmap()
            self.assertFalse(pixmap.isNull())
            widths.append(pixmap.width())
            image = pixmap.toImage()
            white_text_pixels = 0
            for y in range(image.height()):
                for x in range(image.width()):
                    color = image.pixelColor(x, y)
                    if (
                        color.red() > 235
                        and color.green() > 235
                        and color.blue() > 235
                    ):
                        white_text_pixels += 1
            self.assertGreater(
                white_text_pixels,
                0,
                f"The generic badge text should be visible for {company_name}.",
            )

        self.assertEqual(widths, [208, 208, 208])
        dialog.close()


if __name__ == "__main__":
    unittest.main()
