import unittest

from export_digikey_categories import flatten_categories


class DigiKeyCategoryExportTests(unittest.TestCase):
    def test_flatten_categories_includes_hierarchy_and_counts(self) -> None:
        rows = flatten_categories(
            [
                {
                    "CategoryId": 10,
                    "Name": "Semiconductors",
                    "ProductCount": 100,
                    "Children": [
                        {
                            "CategoryId": 11,
                            "Name": "Integrated Circuits",
                            "ProductCount": 50,
                            "Children": [
                                {
                                    "CategoryId": 12,
                                    "Name": "Interface",
                                    "ProductCount": 20,
                                }
                            ],
                        }
                    ],
                }
            ]
        )

        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["Category Path"], "Semiconductors")
        self.assertEqual(rows[1]["Category Path"], "Semiconductors > Integrated Circuits")
        self.assertEqual(rows[2]["Category Path"], "Semiconductors > Integrated Circuits > Interface")
        self.assertEqual(rows[2]["Parent Category"], "Integrated Circuits")
        self.assertEqual(rows[2]["Product Count"], 20)


if __name__ == "__main__":
    unittest.main()
