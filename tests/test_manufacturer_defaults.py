import unittest

from altium_dblib_manager.manufacturer_defaults import (
    DEFAULT_MANUFACTURER_NAMES,
    merge_default_manufacturers,
)


class ManufacturerDefaultsTests(unittest.TestCase):
    def test_starter_list_contains_unique_names_from_supplied_image(self) -> None:
        normalized_names = [name.casefold() for name in DEFAULT_MANUFACTURER_NAMES]

        self.assertGreaterEqual(len(DEFAULT_MANUFACTURER_NAMES), 150)
        self.assertEqual(len(normalized_names), len(set(normalized_names)))
        self.assertIn("Excelitas", DEFAULT_MANUFACTURER_NAMES)
        self.assertIn("STMicroelectronics", DEFAULT_MANUFACTURER_NAMES)
        self.assertIn("Texas Instruments", DEFAULT_MANUFACTURER_NAMES)

    def test_initial_seed_merges_existing_names_without_case_duplicates(self) -> None:
        names = merge_default_manufacturers(
            ["Custom Manufacturer", "stmicroelectronics"]
        )

        self.assertIn("Custom Manufacturer", names)
        self.assertIn("stmicroelectronics", names)
        self.assertEqual(
            sum(name.casefold() == "stmicroelectronics" for name in names), 1
        )


if __name__ == "__main__":
    unittest.main()
