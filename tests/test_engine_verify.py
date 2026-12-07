import unittest
from unittest.mock import patch

from sqlalchemy import Column, MetaData, String, Table, create_engine, insert, inspect
from sqlalchemy.dialects.mysql import dialect as mysql_dialect

from altium_dblib_manager.engine import (
    DEFAULT_COMPANY_NAME,
    MPN_COLUMN,
    REVIEW_AUDIT_COLUMNS,
    ComponentEngine,
    baseline_schema_for_company,
    company_part_number_column,
    default_component_comment,
    is_valid_new_table_name,
    resolve_company_part_number_column,
)


class VerifyComponentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.database = create_engine("sqlite:///:memory:")
        metadata = MetaData()
        columns = [Column(MPN_COLUMN, String(150), primary_key=True)]
        columns.extend(
            Column(name, String(255)) for name in sorted(REVIEW_AUDIT_COLUMNS)
        )
        columns.append(Column("Voltage Rating", String(255)))
        columns.extend(
            Column(name, String(255))
            for name in (
                "Library Path",
                "Library Ref",
                "Footprint Path",
                "Footprint Ref",
                "Manufacturer",
                "Lifecycle",
            )
        )
        self.table = Table("microcontrollers", metadata, *columns)
        metadata.create_all(self.database)
        with self.database.begin() as connection:
            connection.execute(
                insert(self.table).values(
                    {
                        MPN_COLUMN: "STM32H745ZIT6",
                        "Notes": "Existing note",
                        "Excelitas Part Number": "EX-OLD",
                    }
                )
            )
        self.component_engine = ComponentEngine.__new__(ComponentEngine)
        self.component_engine.engine = self.database
        self.component_engine.user = "Martin Mwila"
        self.component_engine.company_name = "Excelitas"
        self.component_engine.company_part_number_column = company_part_number_column(
            "Excelitas"
        )
        self.addCleanup(self.database.dispose)

    def test_verify_saves_manual_fields_and_checked_audit_when_invalid(self) -> None:
        result = self.component_engine.verify_component(
            "microcontrollers",
            "STM32H745ZIT6",
            ["Manufacturer"],
            {
                "Notes": "Reviewed and verified",
                "Excelitas Part Number": "EX-MANUAL",
            },
        )

        self.assertEqual(result["record"]["Notes"], "Reviewed and verified")
        self.assertEqual(result["record"]["Excelitas Part Number"], "EX-MANUAL")
        self.assertEqual(result["record"]["Checked User"], "Martin Mwila")
        self.assertIsNotNone(result["record"]["Checked Time"])
        self.assertIsNone(result["record"]["Modified User"])
        self.assertIsNone(result["record"]["Modified Time"])
        self.assertFalse(result["valid"])
        self.assertEqual(result["missing_fields"], ["Manufacturer"])

    def test_verify_stores_empty_editable_values_as_null(self) -> None:
        result = self.component_engine.verify_component(
            "microcontrollers",
            "STM32H745ZIT6",
            [],
            {
                "Notes": "  ",
                "Excelitas Part Number": "",
            },
        )

        self.assertIsNone(result["record"]["Notes"])
        self.assertIsNone(result["record"]["Excelitas Part Number"])

    def test_add_preserves_modified_audit_and_update_sets_it(self) -> None:
        class CaptureTransaction:
            statement = None

            def __enter__(self):
                return self

            def __exit__(self, *_args: object) -> bool:
                return False

            def execute(self, statement) -> None:
                self.statement = statement

        component = {
            MPN_COLUMN: "STM32H745ZIT6",
            "_table_name": "microcontrollers",
            "_company_part_number_column": "Company Part Number",
            "Company Part Number": "EX-MANUAL",
            "Notes": "   ",
            "_removed_parameters": ["Voltage Rating"],
            "Supplier 1": "Digi-Key",
            "Supplier Part Number 1": "STM32-DK",
            "Supplier 2": "LCSC",
            "Supplier Part Number 2": "C123456",
        }
        add_transaction = CaptureTransaction()
        with patch.object(
            self.database, "begin", return_value=add_transaction
        ):
            self.component_engine._upsert(
                "microcontrollers",
                component,
                {},
                update_existing=False,
                overwrite_existing=True,
                log=lambda _message: None,
            )
        add_statement = add_transaction.statement.compile(dialect=mysql_dialect())
        add_update_sql = str(add_statement).split("ON DUPLICATE KEY UPDATE", 1)[1]
        self.assertNotIn("Modified User", add_update_sql)
        self.assertIn("Modified Time", add_update_sql)
        self.assertIn("microcontrollers.`Modified Time`", add_update_sql)
        self.assertIn("CURRENT_TIMESTAMP", str(add_statement).split(
            "ON DUPLICATE KEY UPDATE", 1
        )[0])
        self.assertNotIn("Create Time", add_update_sql)
        self.assertEqual(add_statement.params["Create_User"], "Martin Mwila")
        self.assertIsNone(add_statement.params["Modified_User"])
        self.assertIsNone(add_statement.params["Modified_Time"])
        self.assertIsNone(add_statement.params["Notes"])
        self.assertEqual(add_statement.params["Excelitas_Part_Number"], "EX-MANUAL")
        self.assertEqual(add_statement.params["Supplier_1"], "Digi-Key")
        self.assertEqual(
            add_statement.params["Supplier_Part_Number_1"], "STM32-DK"
        )
        self.assertEqual(add_statement.params["Supplier_2"], "LCSC")
        self.assertEqual(
            add_statement.params["Supplier_Part_Number_2"], "C123456"
        )

        update_transaction = CaptureTransaction()
        with patch.object(
            self.database, "begin", return_value=update_transaction
        ):
            self.component_engine._upsert(
                "microcontrollers",
                component,
                {},
                update_existing=True,
                overwrite_existing=False,
                log=lambda _message: None,
            )
        update_statement = update_transaction.statement.compile(
            dialect=mysql_dialect()
        )
        update_sql = str(update_statement).split("ON DUPLICATE KEY UPDATE", 1)[1]
        self.assertIn("Modified User", update_sql)
        self.assertIn("Modified Time", update_sql)
        self.assertIn("CURRENT_TIMESTAMP", update_sql)
        self.assertEqual(update_statement.params["Modified_User"], "Martin Mwila")
        self.assertIn("Voltage Rating", update_sql)
        self.assertIsNone(update_statement.params["Voltage_Rating"])

    def test_add_without_overwrite_uses_plain_insert(self) -> None:
        class CaptureTransaction:
            statement = None

            def __enter__(self):
                return self

            def __exit__(self, *_args: object) -> bool:
                return False

            def execute(self, statement) -> None:
                self.statement = statement

        transaction = CaptureTransaction()
        component = {
            MPN_COLUMN: "NEW-PART-1",
            "_table_name": "microcontrollers",
        }
        with patch.object(self.database, "begin", return_value=transaction):
            self.component_engine._upsert(
                "microcontrollers",
                component,
                {},
                update_existing=False,
                overwrite_existing=False,
                log=lambda _message: None,
            )

        statement = transaction.statement.compile(dialect=mysql_dialect())
        self.assertNotIn("ON DUPLICATE KEY UPDATE", str(statement))

    def test_digikey_temperature_and_supply_voltage_ranges_are_split(self) -> None:
        parameters = ComponentEngine._parameters(
            {
                "Parameters": [
                    {
                        "ParameterText": "Operating Temperature",
                        "ValueText": "-40°C ~ 85°C (TA)",
                    },
                    {
                        "ParameterText": "Voltage - Supply (Vcc/Vdd)",
                        "ValueText": "1.62 ~ 3.6V",
                    },
                    {
                        "ParameterText": "Package / Case",
                        "ValueText": "144-LQFP",
                    },
                ]
            }
        )

        self.assertEqual(parameters["Min Operating Temperature"], "-40°C")
        self.assertEqual(parameters["Max Operating Temperature"], "85°C")
        self.assertEqual(parameters["Min Supply Voltage"], "1.62V")
        self.assertEqual(parameters["Max Supply Voltage"], "3.6V")
        self.assertNotIn("Operating Temperature", parameters)
        self.assertNotIn("Voltage - Supply (Vcc/Vdd)", parameters)
        self.assertEqual(parameters["Package / Case"], "144-LQFP")

    def test_default_comment_uses_capacitor_and_resistor_specs(self) -> None:
        capacitor_comment = default_component_comment(
            "C123",
            "Ceramic Capacitors",
            {
                "Capacitance": "10 uF",
                "Voltage - Rated": "16 V",
                "Package / Case": "0805 (2012 Metric)",
            },
        )
        resistor_comment = default_component_comment(
            "R123",
            "Chip Resistor - Surface Mount",
            {
                "Resistance": "10 kOhms",
                "Tolerance": "1%",
                "Package / Case": "0603 (1608 Metric)",
            },
        )

        self.assertEqual(
            capacitor_comment, "10 uF/16 V - 0805 (2012 Metric)"
        )
        self.assertEqual(
            resistor_comment, "10 kOhms, 1% - 0603 (1608 Metric)"
        )
        self.assertEqual(
            default_component_comment("D123", "Diodes", {},),
            "D123",
        )

    def test_ensure_table_adds_creation_audit_fields_without_faking_history(self) -> None:
        metadata = MetaData()
        old_table = Table(
            "old_parts",
            metadata,
            Column(MPN_COLUMN, String(150), primary_key=True),
            Column("Modified Time", String(255)),
        )
        metadata.create_all(self.database)

        self.component_engine._ensure_table(
            "old_parts", {"Hand Entered Parameter": ""}, lambda _message: None
        )

        columns = {
            column["name"]: column
            for column in inspect(self.database).get_columns("old_parts")
        }
        self.assertIn("Create User", columns)
        self.assertIn("Create Time", columns)
        self.assertTrue(columns["Create Time"]["nullable"])
        self.assertIn("Supplier 2", columns)
        self.assertIn("Supplier Part Number 2", columns)
        self.assertIn("Hand Entered Parameter", columns)

    def test_close_component_lookup_returns_selectable_candidates(self) -> None:
        with self.database.begin() as connection:
            connection.execute(
                insert(self.table).values({MPN_COLUMN: "UNRELATED-PART"})
            )

        exact = self.component_engine.find_components("STM32H745ZIT8")
        close = self.component_engine.find_close_components("STM32H745ZIT8")

        self.assertEqual(exact, [])
        self.assertEqual(len(close), 1)
        self.assertEqual(close[0][MPN_COLUMN], "STM32H745ZIT6")
        self.assertGreaterEqual(close[0]["_match_score"], 0.9)
        self.assertTrue(
            self.component_engine.component_exists(
                "microcontrollers", "STM32H745ZIT6"
            )
        )
        self.assertFalse(
            self.component_engine.component_exists(
                "microcontrollers", "UNLISTED-PART"
            )
        )

    def test_component_exists_only_checks_the_selected_table(self) -> None:
        other_table = Table(
            "other_parts",
            MetaData(),
            Column(MPN_COLUMN, String(150), primary_key=True),
        )
        other_table.create(self.database)

        self.assertTrue(
            self.component_engine.component_exists(
                "microcontrollers", "STM32H745ZIT6"
            )
        )
        self.assertFalse(
            self.component_engine.component_exists(
                "other_parts", "STM32H745ZIT6"
            )
        )

    def test_close_lookup_includes_manufacturer_numbers_containing_query(self) -> None:
        with self.database.begin() as connection:
            connection.execute(
                insert(self.table),
                [
                    {MPN_COLUMN: "PCA9306DCUR"},
                    {MPN_COLUMN: "PCA9306DCT"},
                    {MPN_COLUMN: "UNRELATED-PART"},
                ],
            )

        matches = self.component_engine.find_close_components("PCA9306")

        self.assertEqual(
            {record[MPN_COLUMN] for record in matches},
            {"PCA9306DCUR", "PCA9306DCT"},
        )
        for record in matches:
            self.assertLess(record["_match_score"], 0.9)
            self.assertTrue(record["_match_contains_query"])

    def test_component_browser_returns_paginated_summary_records(self) -> None:
        result = self.component_engine.browse_components(
            "microcontrollers", offset=0, page_size=10
        )

        self.assertEqual(result["table_name"], "microcontrollers")
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["records"][0][MPN_COLUMN], "STM32H745ZIT6")
        self.assertEqual(result["records"][0]["_table_name"], "microcontrollers")

    def test_manual_context_finds_dynamic_fields_shared_by_all_tables(self) -> None:
        metadata = MetaData()
        first = Table(
            "first_parts",
            metadata,
            Column(MPN_COLUMN, String(150), primary_key=True),
            Column("Voltage Rating", String(100)),
            Column("Description", String(255)),
            Column("First-only field", String(100)),
        )
        second = Table(
            "second_parts",
            metadata,
            Column(MPN_COLUMN, String(150), primary_key=True),
            Column("Voltage Rating", String(100)),
            Column("Description", String(255)),
            Column("Second-only field", String(100)),
        )
        metadata.create_all(self.database)
        with self.database.begin() as connection:
            connection.exec_driver_sql(
                'ALTER TABLE microcontrollers ADD COLUMN "Description" VARCHAR(255)'
            )
        self.component_engine.company_name = "Excelitas"

        context = self.component_engine.manual_entry_context()

        self.assertEqual(
            context["available_tables"],
            ["first_parts", "microcontrollers", "second_parts"],
        )
        self.assertEqual(context["common_parameter_fields"], ["Voltage Rating"])
        self.assertIn("Description", context["common_component_fields"])

    def test_new_table_uses_configured_company_column(self) -> None:
        schema = baseline_schema_for_company(DEFAULT_COMPANY_NAME)
        column_names = {name for name, _definition in schema}

        self.assertIn("Company Part Number", column_names)
        self.assertNotIn("Excelitas Part Number", column_names)
        self.assertEqual(len(schema), 37)
        self.assertEqual(
            resolve_company_part_number_column(
                {"Excelitas Part Number"}, DEFAULT_COMPANY_NAME
            ),
            "Excelitas Part Number",
        )

    def test_new_table_names_allow_single_internal_spaces(self) -> None:
        self.assertTrue(is_valid_new_table_name("Power Management ICs"))
        self.assertFalse(is_valid_new_table_name("Power  Management"))
        self.assertFalse(is_valid_new_table_name(" Power"))
        self.assertFalse(is_valid_new_table_name("Power "))

    def test_existing_company_column_is_not_renamed_or_duplicated(self) -> None:
        metadata = MetaData()
        columns = [
            Column(
                name,
                String(255),
                primary_key=name == MPN_COLUMN,
                nullable=name != MPN_COLUMN,
            )
            for name, _definition in baseline_schema_for_company("Acme")
        ]
        table = Table("existing_parts", metadata, *columns)
        metadata.create_all(self.database)
        component_engine = ComponentEngine.__new__(ComponentEngine)
        component_engine.engine = self.database
        component_engine.company_name = "Acme"
        component_engine.company_part_number_column = company_part_number_column(
            "Acme"
        )
        component_engine.user = "Martin Mwila"
        with self.database.begin() as connection:
            connection.execute(insert(table).values({MPN_COLUMN: "ACME-1"}))

        component_engine._ensure_table("existing_parts", {}, lambda _message: None)
        result = component_engine.verify_component(
            "existing_parts",
            "ACME-1",
            [],
            {"Acme Part Number": "ACME-001"},
        )

        column_names = {
            column["name"]
            for column in inspect(self.database).get_columns("existing_parts")
        }
        self.assertIn("Acme Part Number", column_names)
        self.assertNotIn("Excelitas Part Number", column_names)
        self.assertEqual(result["record"]["Acme Part Number"], "ACME-001")


if __name__ == "__main__":
    unittest.main()
