"""Digi-Key/LCSC component ingestion and Altium DbLib table management."""

from __future__ import annotations

import difflib
import hashlib
import re
from typing import Any, Callable

import requests
from sqlalchemy import (
    MetaData,
    Table,
    create_engine,
    func,
    inspect,
    select,
    text,
)
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.engine import Engine


BASELINE_SCHEMA: tuple[tuple[str, str], ...] = (
    ("Manufacturer Part Number", "VARCHAR(150) NOT NULL PRIMARY KEY"),
    ("Excelitas Part Number", "VARCHAR(100)"),
    ("Manufacturer", "VARCHAR(150)"),
    ("Description", "TEXT"),
    ("Comment", "VARCHAR(150)"),
    ("Notes", "TEXT"),
    ("Lifecycle", "VARCHAR(50)"),
    ("Package", "VARCHAR(100)"),
    ("Height", "VARCHAR(50)"),
    ("Mounting Type", "VARCHAR(100)"),
    ("Min Operating Temperature", "VARCHAR(50)"),
    ("Max Operating Temperature", "VARCHAR(50)"),
    ("Library Path", "VARCHAR(255)"),
    ("Library Ref", "VARCHAR(150)"),
    ("Footprint Path", "VARCHAR(255)"),
    ("Footprint Ref", "VARCHAR(150)"),
    ("Datasheet Link", "VARCHAR(255)"),
    ("Image Link", "VARCHAR(255)"),
    ("Supplier 1", "VARCHAR(50)"),
    ("Supplier Part Number 1", "VARCHAR(100)"),
    ("Supplier 2", "VARCHAR(50)"),
    ("Supplier Part Number 2", "VARCHAR(100)"),
    ("Create User", "VARCHAR(100)"),
    ("Create Time", "TIMESTAMP DEFAULT CURRENT_TIMESTAMP"),
    ("Modified User", "VARCHAR(100)"),
    (
        "Modified Time",
        "TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP",
    ),
    ("Checked User", "VARCHAR(100)"),
    ("Checked Time", "VARCHAR(100)"),
    ("Sim File", "VARCHAR(255)"),
    ("Sim Kind", "VARCHAR(100)"),
    ("Sim SubKind", "VARCHAR(100)"),
    ("Sim Spice Prefix", "VARCHAR(50)"),
    ("Sim Model Name", "VARCHAR(150)"),
    ("Sim Netlist", "TEXT"),
    ("Sim Description", "TEXT"),
    ("Sim Parameters", "TEXT"),
    ("Sim Excluded Parts", "VARCHAR(100)"),
)

MPN_COLUMN = "Manufacturer Part Number"
DEFAULT_COMPANY_NAME = "Company"
BASELINE_COLUMN_NAMES = {name for name, _definition in BASELINE_SCHEMA}
REVIEW_AUDIT_COLUMNS = {
    "Excelitas Part Number",
    "Notes",
    "Supplier 1",
    "Supplier Part Number 1",
    "Supplier 2",
    "Supplier Part Number 2",
    "Create User",
    "Create Time",
    "Modified User",
    "Modified Time",
    "Checked User",
    "Checked Time",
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
DIGIKEY_TOKEN_URL = "https://api.digikey.com/v1/oauth2/token"
DIGIKEY_SEARCH_URL = "https://api.digikey.com/products/v4/search/keyword"
LCSC_SEARCH_URL = "https://wmsc.lcsc.com/wmsc/product/search"


def is_valid_new_table_name(name: str) -> bool:
    return (
        len(name) <= 64
        and re.fullmatch(r"[A-Za-z0-9_]+(?: [A-Za-z0-9_]+)*", name) is not None
    )


def company_part_number_column(company_name: str) -> str:
    company_name = company_name.strip() or DEFAULT_COMPANY_NAME
    if len(company_name) > 52:
        raise ValueError("Company Short Name cannot exceed 52 characters.")
    column_name = f"{company_name} Part Number"
    if column_name.casefold() in {
        MPN_COLUMN.casefold(),
        "Supplier Part Number 1".casefold(),
        "Supplier Part Number 2".casefold(),
    }:
        raise ValueError(
            "Company Short Name conflicts with a reserved part-number column."
        )
    return column_name


def resolve_company_part_number_column(
    column_names: list[str] | set[str], company_name: str
) -> str:
    columns = {name.casefold(): name for name in column_names}
    configured_column = company_part_number_column(company_name)
    if configured_column.casefold() in columns:
        return columns[configured_column.casefold()]
    if "Excelitas Part Number".casefold() in columns:
        return columns["Excelitas Part Number".casefold()]
    excluded = {
        MPN_COLUMN.casefold(),
        "Supplier Part Number 1".casefold(),
        "Supplier Part Number 2".casefold(),
    }
    other_company_columns = sorted(
        (
            name
            for name in column_names
            if name.casefold().endswith(" part number")
            and name.casefold() not in excluded
        ),
        key=str.casefold,
    )
    return other_company_columns[0] if other_company_columns else configured_column


def baseline_schema_for_company(
    company_name: str,
) -> tuple[tuple[str, str], ...]:
    company_column = company_part_number_column(company_name)
    return tuple(
        (company_column if name == "Excelitas Part Number" else name, definition)
        for name, definition in BASELINE_SCHEMA
    )


def _empty_strings_to_none(values: dict[str, Any]) -> dict[str, Any]:
    return {
        key: None if isinstance(value, str) and not value.strip() else value
        for key, value in values.items()
    }


def default_component_comment(
    mpn: str,
    category: str,
    parameters: dict[str, str],
) -> str:
    normalized_parameters = {
        re.sub(r"[^a-z0-9]+", "", name.casefold()): value.strip()
        for name, value in parameters.items()
        if value and value.strip()
    }
    category_name = category.casefold()
    if "capacitor" in category_name:
        capacitance = next(
            (
                value
                for name, value in normalized_parameters.items()
                if "capacitance" in name
            ),
            "",
        )
        voltage = next(
            (
                value
                for name, value in normalized_parameters.items()
                if "voltage" in name and ("rated" in name or "rating" in name)
            ),
            "",
        )
        voltage = voltage or next(
            (
                value
                for name, value in normalized_parameters.items()
                if name == "voltage"
            ),
            "",
        )
        package_value = next(
            (
                value
                for name, value in normalized_parameters.items()
                if "packagecase" in name
            ),
            "",
        )
        if capacitance and voltage and package_value:
            return f"{capacitance}/{voltage} - {package_value}"
    elif "resistor" in category_name:
        resistance = next(
            (
                value
                for name, value in normalized_parameters.items()
                if "resistance" in name
            ),
            "",
        )
        tolerance = next(
            (
                value
                for name, value in normalized_parameters.items()
                if "tolerance" in name
            ),
            "",
        )
        package_value = next(
            (
                value
                for name, value in normalized_parameters.items()
                if "packagecase" in name
            ),
            "",
        )
        if resistance and tolerance and package_value:
            return f"{resistance}, {tolerance} - {package_value}"
    return mpn.strip()


class ComponentEngine:
    """Fetch component data and upsert it into category-specific MySQL tables."""

    def __init__(
        self,
        database_url: str,
        client_id: str,
        client_secret: str,
        *,
        user: str = "",
        company_name: str = DEFAULT_COMPANY_NAME,
        library_path: str = "",
        footprint_path: str = "",
        timeout: int = 25,
    ) -> None:
        if not database_url.strip():
            raise ValueError("A database connection URL is required.")
        self.engine: Engine = create_engine(
            database_url,
            pool_pre_ping=True,
            connect_args={"connect_timeout": timeout},
        )
        self.client_id = client_id.strip()
        self.client_secret = client_secret.strip()
        self.user = user.strip()
        self.company_name = company_name.strip() or DEFAULT_COMPANY_NAME
        self.company_part_number_column = company_part_number_column(
            self.company_name
        )
        self.library_path = library_path.strip()
        self.footprint_path = footprint_path.strip()
        self.timeout = timeout
        self._token: str | None = None
        self._lcsc_lookup_error: str | None = None

    def close(self) -> None:
        self.engine.dispose()

    def test_database(self) -> None:
        with self.engine.connect() as connection:
            connection.execute(text("SELECT 1"))

    def _access_token(self) -> str:
        if not self.client_id or not self.client_secret:
            raise ValueError("Digi-Key client ID and client secret are required.")
        if self._token:
            return self._token
        response = requests.post(
            DIGIKEY_TOKEN_URL,
            data={
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "grant_type": "client_credentials",
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=self.timeout,
        )
        response.raise_for_status()
        payload = response.json()
        token = payload.get("access_token")
        if not token:
            raise RuntimeError("Digi-Key authentication returned no access token.")
        self._token = token
        return token

    def search_digikey(self, keyword: str) -> list[dict[str, Any]]:
        token = self._access_token()
        response = requests.post(
            DIGIKEY_SEARCH_URL,
            json={"Keywords": keyword, "Limit": 25, "Offset": 0},
            headers={
                "Authorization": f"Bearer {token}",
                "X-DIGIKEY-Client-Id": self.client_id,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        payload = response.json()
        products = payload.get("ExactMatches") or payload.get("Products", [])
        if not isinstance(products, list):
            raise RuntimeError("Digi-Key returned an unexpected product response.")
        return products

    @staticmethod
    def _category_parts(product: dict[str, Any]) -> tuple[str, str]:
        category = product.get("Category") or {}
        if isinstance(category, dict):
            current = category
            leaf_name = ""
            while isinstance(current, dict):
                leaf_name = str(current.get("Name") or leaf_name).strip()
                children = current.get("ChildCategories")
                current = (
                    next(
                        (child for child in children if isinstance(child, dict)),
                        None,
                    )
                    if isinstance(children, list)
                    else None
                )
            if leaf_name:
                return leaf_name, ""

            parent = category.get("ParentProductCategoryName") or category.get(
                "ParentCategoryName", ""
            )
            child = category.get("ProductCategoryName") or category.get(
                "CategoryName", ""
            )
            name = child or category.get("Name")
            if parent:
                return str(parent), str(name or "")
            if name:
                return str(name), ""
            return "", ""
        return str(category), str(product.get("SubCategory") or "")

    @staticmethod
    def _parameters(product: dict[str, Any]) -> dict[str, str]:
        params: dict[str, str] = {}
        for item in product.get("Parameters") or []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("ParameterText") or "").strip()
            value = item.get("ValueText")
            if name and value is not None and str(value).strip():
                value_text = str(value).strip()
                normalized_name = re.sub(r"[^a-z0-9]+", "", name.casefold())
                if "operatingtemperature" in normalized_name:
                    min_column, max_column = (
                        "Min Operating Temperature",
                        "Max Operating Temperature",
                    )
                elif "supplyvoltage" in normalized_name or normalized_name.startswith(
                    "voltagesupply"
                ):
                    min_column, max_column = "Min Supply Voltage", "Max Supply Voltage"
                else:
                    params[name] = value_text
                    continue
                bounds = re.split(
                    r"\s*(?:~|–|—|\bto\b)\s*",
                    value_text,
                    maxsplit=1,
                    flags=re.IGNORECASE,
                )
                if len(bounds) != 2 or not all(bound.strip() for bound in bounds):
                    params[name] = value_text
                    continue
                minimum, maximum = (bound.strip() for bound in bounds)
                maximum = re.sub(r"\s*\([^)]*\)\s*$", "", maximum).strip()
                unit = re.search(r"([^\d\s]+)$", maximum)
                if unit and minimum[-1:].isdigit():
                    minimum += unit.group(1)
                params[min_column] = minimum
                params[max_column] = maximum
        return params

    def lookup_lcsc(self, mpn: str) -> str:
        response = requests.get(
            LCSC_SEARCH_URL,
            params={"keyword": mpn},
            headers={"Accept": "application/json"},
            timeout=self.timeout,
        )
        response.raise_for_status()
        payload = response.json()
        result_data = payload.get("resultData") or {}
        products = result_data.get("productList") or []
        normalized_mpn = mpn.casefold()
        for item in products:
            if not isinstance(item, dict):
                continue
            candidates = (
                item.get("productModel"),
                item.get("manufacturerPartNumber"),
                item.get("mpn"),
            )
            if any(
                candidate and str(candidate).strip().casefold() == normalized_mpn
                for candidate in candidates
            ):
                code = item.get("productCode") or item.get("product_code")
                if code:
                    return str(code).strip()
        return ""

    @staticmethod
    def category_table_name(category: str, subcategory: str) -> str:
        raw_name = "_".join(part for part in (category, subcategory) if part)
        normalized = re.sub(r"[^a-zA-Z0-9]+", "_", raw_name).strip("_").lower()
        normalized = normalized or "uncategorized"
        max_length = 64
        if len(normalized) > max_length:
            suffix = hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:8]
            normalized = f"{normalized[: max_length - 9]}_{suffix}"
        return normalized

    def _category_tables(self) -> list[str]:
        inspector = inspect(self.engine)
        return sorted(
            table_name
            for table_name in inspector.get_table_names()
            if any(
                str(column["name"]) == MPN_COLUMN
                for column in inspector.get_columns(table_name)
            )
        )

    def component_tables(self) -> list[str]:
        self.test_database()
        return self._category_tables()

    def manual_entry_context(self) -> dict[str, Any]:
        self.test_database()
        available_tables = self._category_tables()
        inspector = inspect(self.engine)
        column_sets = [
            {
                str(column["name"])
                for column in inspector.get_columns(table_name)
            }
            for table_name in available_tables
        ]
        common_columns = set.intersection(*column_sets) if column_sets else set()
        excluded_fields = {name.casefold() for name in BASELINE_COLUMN_NAMES}
        excluded_fields.add(
            company_part_number_column(self.company_name).casefold()
        )
        common_parameter_fields = sorted(
            (
                name
                for name in common_columns
                if name.casefold() not in excluded_fields
                and not name.casefold().endswith(" part number")
            ),
            key=str.casefold,
        )
        audit_fields = {
            "create user",
            "create time",
            "modified user",
            "modified time",
            "checked user",
            "checked time",
        }
        baseline_fields = {name.casefold() for name in BASELINE_COLUMN_NAMES}
        common_component_fields = sorted(
            (
                name
                for name in common_columns
                if name.casefold() in baseline_fields
                and name.casefold() not in audit_fields
                and name.casefold() != MPN_COLUMN.casefold()
            ),
            key=str.casefold,
        )
        table_company_columns: dict[str, str] = {}
        for table_name in available_tables:
            columns = {
                str(column["name"])
                for column in inspector.get_columns(table_name)
            }
            company_column = resolve_company_part_number_column(
                columns, self.company_name
            )
            if company_column.casefold() not in {
                name.casefold() for name in columns
            }:
                company_column = "Excelitas Part Number"
            table_company_columns[table_name] = company_column
        return {
            "available_tables": available_tables,
            "common_parameter_fields": common_parameter_fields,
            "common_component_fields": common_component_fields,
            "table_company_columns": table_company_columns,
        }

    def browse_components(
        self, table_name: str, *, offset: int = 0, page_size: int = 200
    ) -> dict[str, Any]:
        if table_name not in self._category_tables():
            raise LookupError(f"Component table `{table_name}` was not found.")
        if offset < 0:
            raise ValueError("The component page offset cannot be negative.")
        metadata = MetaData()
        table = Table(table_name, metadata, autoload_with=self.engine)
        display_columns = [
            name for name in (MPN_COLUMN, "Description", "Package") if name in table.c
        ]
        with self.engine.connect() as connection:
            total = int(connection.scalar(select(func.count()).select_from(table)) or 0)
            rows = connection.execute(
                select(*(table.c[name] for name in display_columns))
                .order_by(table.c[MPN_COLUMN])
                .offset(offset)
                .limit(page_size)
            ).mappings()
            records = [
                {
                    MPN_COLUMN: row.get(MPN_COLUMN),
                    "Description": row.get("Description"),
                    "Package": row.get("Package"),
                }
                for row in rows
            ]
        for record in records:
            record["_table_name"] = table_name
        return {
            "table_name": table_name,
            "offset": offset,
            "page_size": page_size,
            "total": total,
            "records": records,
        }

    def get_component(self, table_name: str, mpn: str) -> dict[str, Any]:
        record = self._get_record(table_name, mpn)
        if record is None:
            raise LookupError(f"{mpn} was not found in `{table_name}`.")
        return record

    def component_exists(self, table_name: str, mpn: str) -> bool:
        normalized_mpn = mpn.strip()
        if not normalized_mpn:
            raise ValueError("Enter a manufacturer part number to check.")
        return self._get_record(table_name, normalized_mpn) is not None

    def _ensure_table(
        self,
        table_name: str,
        parameters: dict[str, str],
        log: Callable[[str], None],
    ) -> None:
        inspector = inspect(self.engine)
        existing_tables = set(inspector.get_table_names())
        if table_name not in existing_tables:
            preparer = self.engine.dialect.identifier_preparer
            definitions = [
                f"{preparer.quote_identifier(name)} {definition}"
                for name, definition in baseline_schema_for_company(
                    self.company_name
                )
            ]
            quoted_table = preparer.quote_identifier(table_name)
            with self.engine.begin() as connection:
                connection.exec_driver_sql(
                    f"CREATE TABLE {quoted_table} ({', '.join(definitions)})"
                )
            log(f"Created category table `{table_name}` with baseline schema.")

        inspector = inspect(self.engine)
        existing_names = {
            str(column["name"]).casefold()
            for column in inspector.get_columns(table_name)
        }
        preparer = self.engine.dialect.identifier_preparer
        quoted_table = preparer.quote_identifier(table_name)
        existing_company_column = resolve_company_part_number_column(
            {
                str(column["name"])
                for column in inspector.get_columns(table_name)
            },
            self.company_name,
        )
        for name, definition in BASELINE_SCHEMA:
            if name in REVIEW_AUDIT_COLUMNS and name.casefold() not in existing_names:
                if (
                    name == "Excelitas Part Number"
                    and existing_company_column.casefold() in existing_names
                ):
                    continue
                if name == "Create Time":
                    definition = "TIMESTAMP NULL"
                quoted_column = preparer.quote_identifier(name)
                with self.engine.begin() as connection:
                    connection.exec_driver_sql(
                        f"ALTER TABLE {quoted_table} ADD COLUMN "
                        f"{quoted_column} {definition}"
                    )
                existing_names.add(name.casefold())
                log(f"Added `{name}` column to `{table_name}`.")

        inspector = inspect(self.engine)
        modified_time = next(
            (
                column
                for column in inspector.get_columns(table_name)
                if str(column["name"]) == "Modified Time"
            ),
            None,
        )
        if (
            self.engine.dialect.name == "mysql"
            and modified_time is not None
            and not modified_time.get("nullable", True)
        ):
            preparer = self.engine.dialect.identifier_preparer
            quoted_table = preparer.quote_identifier(table_name)
            quoted_column = preparer.quote_identifier("Modified Time")
            with self.engine.begin() as connection:
                connection.exec_driver_sql(
                    f"ALTER TABLE {quoted_table} MODIFY COLUMN {quoted_column} "
                    "TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP "
                    "ON UPDATE CURRENT_TIMESTAMP"
                )
            log(f"Allowed empty `Modified Time` values in `{table_name}`.")

        inspector = inspect(self.engine)
        existing_columns = {
            str(column["name"]).casefold()
            for column in inspector.get_columns(table_name)
        }
        preparer = self.engine.dialect.identifier_preparer
        for parameter_name in parameters:
            name = parameter_name.strip()
            if not name:
                continue
            if len(name) > 64:
                log(
                    f"Skipped parameter column longer than MySQL's 64-character "
                    f"limit: {name!r}."
                )
                continue
            if name.casefold() in existing_columns:
                continue
            quoted_table = preparer.quote_identifier(table_name)
            quoted_column = preparer.quote_identifier(name)
            with self.engine.begin() as connection:
                connection.exec_driver_sql(
                    f"ALTER TABLE {quoted_table} ADD COLUMN {quoted_column} TEXT"
                )
            existing_columns.add(name.casefold())
            log(f"Added parameter column `{name}` to `{table_name}`.")

    def _upsert(
        self,
        table_name: str,
        component: dict[str, Any],
        parameters: dict[str, str],
        *,
        update_existing: bool,
        overwrite_existing: bool,
        log: Callable[[str], None],
    ) -> None:
        mpn = str(component.get(MPN_COLUMN) or "").strip()
        if not mpn:
            raise ValueError("Manufacturer Part Number is required.")
        if len(mpn) > 150:
            raise ValueError("Manufacturer Part Number cannot exceed 150 characters.")
        if not table_name or len(table_name) > 64:
            raise ValueError("The destination table name is invalid.")
        inspector = inspect(self.engine)
        table_exists = inspector.has_table(table_name)
        if update_existing and not table_exists:
            raise LookupError(f"Category table `{table_name}` no longer exists.")
        if table_exists:
            column_names = {
                str(column["name"]) for column in inspector.get_columns(table_name)
            }
            if MPN_COLUMN not in column_names:
                raise ValueError(
                    f"Destination table `{table_name}` does not contain "
                    f"`{MPN_COLUMN}`."
                )
        elif not is_valid_new_table_name(table_name):
            raise ValueError("The destination table name is invalid.")

        self._ensure_table(table_name, parameters, log)
        inspector = inspect(self.engine)
        column_names = {str(c["name"]) for c in inspector.get_columns(table_name)}
        company_column = resolve_company_part_number_column(
            list(column_names), self.company_name
        )
        input_company_column = str(
            component.get("_company_part_number_column")
            or self.company_part_number_column
        )
        company_part_number = next(
            (
                component[name]
                for name in (
                    input_company_column,
                    self.company_part_number_column,
                    "Excelitas Part Number",
                )
                if name in component
            ),
            "",
        )
        payload = {
            MPN_COLUMN: mpn,
            company_column: company_part_number,
            "Manufacturer": "",
            "Description": component.get("Description") or "",
            "Comment": "",
            "Notes": "",
            "Lifecycle": component.get("Lifecycle") or "",
            "Package": component.get("Package") or "",
            "Height": "",
            "Mounting Type": "",
            "Min Operating Temperature": "",
            "Max Operating Temperature": "",
            "Library Path": "",
            "Library Ref": "",
            "Footprint Path": "",
            "Footprint Ref": "",
            "Datasheet Link": component.get("Datasheet Link") or "",
            "Image Link": component.get("Image Link") or "",
            "Supplier 1": "Digi-Key",
            "Supplier Part Number 1": component.get("Supplier Part Number 1") or "",
            "Supplier 2": "LCSC",
            "Supplier Part Number 2": component.get("Supplier Part Number 2") or "",
            "Create User": self.user if not update_existing else "",
            "Create Time": func.current_timestamp(),
            "Modified User": self.user if update_existing else "",
            "Modified Time": None,
        }
        payload.update(
            {
                key: value
                for key, value in component.items()
                if key in column_names and not key.startswith("_")
            }
        )
        payload.update(parameters)
        if update_existing:
            for name in component.get("_removed_parameters") or []:
                if name in column_names and name not in payload:
                    payload[name] = None
        payload = {key: value for key, value in payload.items() if key in column_names}
        payload = _empty_strings_to_none(payload)

        metadata = MetaData()
        table = Table(table_name, metadata, autoload_with=self.engine)
        statement = mysql_insert(table).values(**payload)
        update_values = {
            key: statement.inserted[key]
            for key in payload
            if key != MPN_COLUMN
            and key
            not in {
                "Create User",
                "Create Time",
                "Modified User",
                "Modified Time",
                "Checked User",
                "Checked Time",
            }
        }
        if update_existing:
            if "Modified User" in column_names:
                update_values["Modified User"] = self.user
            if "Modified Time" in column_names:
                update_values["Modified Time"] = func.current_timestamp()
        elif overwrite_existing and "Modified Time" in column_names:
            update_values["Modified Time"] = table.c["Modified Time"]
        elif not update_existing and not overwrite_existing:
            with self.engine.begin() as connection:
                connection.execute(statement)
            return
        statement = statement.on_duplicate_key_update(**update_values)
        with self.engine.begin() as connection:
            connection.execute(statement)

    def fetch_components(
        self, keyword: str, log: Callable[[str], None]
    ) -> list[dict[str, Any]]:
        keyword = keyword.strip()
        if not keyword:
            raise ValueError("Enter a manufacturer part number or search keyword.")
        self.test_database()
        log("Database connection verified.")
        products = self.search_digikey(keyword)
        exact_products = [
            product
            for product in products
            if str(product.get("ManufacturerProductNumber") or "")
            .strip()
            .casefold()
            == keyword.casefold()
        ]
        products = exact_products
        if not products:
            log(f"No exact Digi-Key manufacturer part number match for “{keyword}”.")
            return []

        available_tables = self._category_tables()
        manual_context = self.manual_entry_context()
        inspector = inspect(self.engine)
        table_company_columns: dict[str, str] = {}
        for existing_table in available_tables:
            existing_columns = {
                str(column["name"])
                for column in inspector.get_columns(existing_table)
            }
            company_column = resolve_company_part_number_column(
                list(existing_columns), self.company_name
            )
            if company_column.casefold() not in {
                name.casefold() for name in existing_columns
            }:
                company_column = "Excelitas Part Number"
            table_company_columns[existing_table] = company_column
        results: list[dict[str, Any]] = []
        for product in products:
            mpn = str(product.get("ManufacturerProductNumber") or "").strip()
            if not mpn:
                log("Skipped a Digi-Key result without a manufacturer part number.")
                continue
            category, subcategory = self._category_parts(product)
            table_name = self.category_table_name(category, subcategory)
            category_folder = subcategory or category
            parameters = self._parameters(product)
            lcsc_code = ""
            if self._lcsc_lookup_error is None:
                try:
                    lcsc_code = self.lookup_lcsc(mpn)
                except requests.RequestException as exc:
                    self._lcsc_lookup_error = str(exc)
                    log(
                        "LCSC lookup is unavailable; continuing without an "
                        f"automatic LCSC match. You can enter it manually. ({exc})"
                    )
            manufacturer = product.get("Manufacturer") or {}
            if isinstance(manufacturer, dict):
                source_manufacturer = str(
                    manufacturer.get("Value") or manufacturer.get("Name") or ""
                )
            else:
                source_manufacturer = str(manufacturer)
            lifecycle = product.get("ProductStatus") or ""
            if isinstance(lifecycle, dict):
                lifecycle = lifecycle.get("Status") or lifecycle.get("Value") or ""
            elif not lifecycle:
                if product.get("EndOfLife"):
                    lifecycle = "End of Life"
                elif product.get("Discontinued"):
                    lifecycle = "Discontinued"
            variations = product.get("ProductVariations") or []
            variation = next(
                (item for item in variations if isinstance(item, dict)), {}
            )
            package = variation.get("PackageType") or product.get("PackageType") or {}
            if isinstance(package, dict):
                package = package.get("Name") or ""
            description = product.get("Description") or ""
            if isinstance(description, dict):
                description = (
                    description.get("ProductDescription")
                    or description.get("DetailedDescription")
                    or ""
                )
            category_label = " ".join(part for part in (category, subcategory) if part)
            company_column = self.company_part_number_column
            component = {
                MPN_COLUMN: mpn,
                company_column: "",
                "Comment": default_component_comment(
                    mpn, category_label, parameters
                ),
                "Manufacturer": "",
                "Description": str(description),
                "Lifecycle": str(lifecycle),
                "Package": str(package),
                "Datasheet Link": product.get("DatasheetUrl") or "",
                "Image Link": product.get("PhotoUrl") or "",
                "Supplier 1": "Digi-Key",
                "Supplier Part Number 1": (
                    variation.get("DigiKeyProductNumber")
                    or product.get("DigiKeyPartNumber")
                    or ""
                ),
                "Supplier 2": "LCSC",
                "Supplier Part Number 2": lcsc_code,
                "Library Path": "",
                "Library Ref": "",
                "Footprint Path": "",
                "Footprint Ref": "",
                "_table_name": table_name,
                "_category_folder": category_folder,
                "_company_part_number_column": company_column,
                "_table_company_columns": {
                    **table_company_columns,
                    table_name: table_company_columns.get(
                        table_name, self.company_part_number_column
                    ),
                },
                "_available_tables": sorted(set(available_tables + [table_name])),
                "_common_parameter_fields": manual_context[
                    "common_parameter_fields"
                ],
                "_common_component_fields": manual_context[
                    "common_component_fields"
                ],
                "_parameters": parameters,
                "_digikey_manufacturer": source_manufacturer,
            }
            log(
                f"Fetched {mpn} for review → `{table_name}` "
                f"(Digi-Key {component['Supplier Part Number 1'] or '—'}, "
                f"LCSC {lcsc_code or ('unavailable' if self._lcsc_lookup_error else 'not found')})."
            )
            results.append(component)
        return results

    def _get_record(self, table_name: str, mpn: str) -> dict[str, Any] | None:
        if not table_name or len(table_name) > 64:
            raise ValueError("The table name is invalid.")
        inspector = inspect(self.engine)
        if not inspector.has_table(table_name):
            return None
        metadata = MetaData()
        table = Table(table_name, metadata, autoload_with=self.engine)
        if MPN_COLUMN not in table.c:
            return None
        with self.engine.connect() as connection:
            row = connection.execute(
                table.select().where(table.c[MPN_COLUMN] == mpn)
            ).mappings().first()
        if row is None:
            return None
        record = dict(row)
        record["_table_name"] = table_name
        return record

    def find_components(self, mpn: str) -> list[dict[str, Any]]:
        mpn = mpn.strip()
        if not mpn:
            raise ValueError("Enter a manufacturer part number to check.")
        self.test_database()
        matches: list[dict[str, Any]] = []
        for table_name in self._category_tables():
            record = self._get_record(table_name, mpn)
            if record is not None:
                matches.append(record)
        return matches

    def find_close_components(
        self, mpn: str, *, limit: int = 15, cutoff: float = 0.90
    ) -> list[dict[str, Any]]:
        mpn = mpn.strip()
        if not mpn:
            raise ValueError("Enter a manufacturer part number to check.")
        self.test_database()
        normalized_query = re.sub(r"[^a-z0-9]", "", mpn.casefold())
        candidates: list[tuple[float, str, str, bool]] = []
        for table_name in self._category_tables():
            table = Table(table_name, MetaData(), autoload_with=self.engine)
            with self.engine.connect() as connection:
                values = connection.execute(
                    select(table.c[MPN_COLUMN])
                ).scalars()
                for value in values:
                    candidate_mpn = str(value or "").strip()
                    normalized_candidate = re.sub(
                        r"[^a-z0-9]", "", candidate_mpn.casefold()
                    )
                    if (
                        not normalized_candidate
                        or normalized_candidate == normalized_query
                    ):
                        continue
                    score = difflib.SequenceMatcher(
                        None, normalized_query, normalized_candidate
                    ).ratio()
                    contains_query = bool(normalized_query) and (
                        normalized_query in normalized_candidate
                    )
                    if score >= cutoff or contains_query:
                        candidates.append(
                            (score, table_name, candidate_mpn, contains_query)
                        )
        candidates.sort(key=lambda item: (-item[0], item[1], item[2].casefold()))
        matches: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for score, table_name, candidate_mpn, contains_query in candidates:
            key = (table_name, candidate_mpn.casefold())
            if key in seen:
                continue
            seen.add(key)
            record = self._get_record(table_name, candidate_mpn)
            if record is not None:
                record["_match_score"] = score
                record["_match_contains_query"] = contains_query
                matches.append(record)
            if len(matches) >= limit:
                break
        return matches

    def verify_component(
        self,
        table_name: str,
        mpn: str,
        required_fields: list[str],
        editable_values: dict[str, str] | None = None,
        log: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        normalized_mpn = mpn.strip()
        record = self._get_record(table_name, normalized_mpn)
        if record is None:
            raise LookupError(f"{mpn} was not found in `{table_name}`.")
        self._ensure_table(table_name, {}, log or (lambda _message: None))
        record = self._get_record(table_name, normalized_mpn)
        if record is None:
            raise RuntimeError(
                f"Could not read `{mpn}` after preparing `{table_name}` for verification."
            )
        table = Table(table_name, MetaData(), autoload_with=self.engine)
        update_values: dict[str, Any] = {}
        company_column = resolve_company_part_number_column(
            list(table.c.keys()), self.company_name
        )
        if editable_values is not None:
            if "Notes" in table.c and "Notes" in editable_values:
                update_values["Notes"] = editable_values["Notes"]
            for field, value in editable_values.items():
                if (
                    field.casefold().endswith(" part number")
                    and field
                    not in {
                        MPN_COLUMN,
                        "Supplier Part Number 1",
                        "Supplier Part Number 2",
                    }
                ):
                    update_values[company_column] = value
        if "Checked User" in table.c:
            update_values["Checked User"] = self.user
        if "Checked Time" in table.c:
            update_values["Checked Time"] = func.current_timestamp()
        if update_values:
            update_values = _empty_strings_to_none(update_values)
            with self.engine.begin() as connection:
                connection.execute(
                    table.update()
                    .where(table.c[MPN_COLUMN] == normalized_mpn)
                    .values(**update_values)
                )
            record = self._get_record(table_name, normalized_mpn)
            if record is None:
                raise RuntimeError(
                    f"Verification updated `{table_name}`, but the component "
                    "could not be read back."
                )
            if log is not None:
                log(f"Saved verification notes and checked audit for {normalized_mpn}.")
        missing_fields = [
            field
            for field in required_fields
            if not str(record.get(field) or "").strip()
        ]
        return {
            "record": record,
            "missing_fields": missing_fields,
            "valid": not missing_fields,
        }

    def save_component(
        self,
        component: dict[str, Any],
        *,
        update_existing: bool = False,
        overwrite_existing: bool = False,
        log: Callable[[str], None],
    ) -> dict[str, Any]:
        table_name = str(component.get("_table_name") or "")
        parameters = component.get("_parameters") or {}
        self._upsert(
            table_name,
            component,
            parameters,
            update_existing=update_existing,
            overwrite_existing=overwrite_existing,
            log=log,
        )
        record = self._get_record(table_name, str(component[MPN_COLUMN]))
        if record is None:
            raise RuntimeError("The component write completed, but it could not be read back.")
        log(
            f"{'Updated' if update_existing else 'Saved'} "
            f"{component[MPN_COLUMN]} in `{table_name}`."
        )
        return record

    def delete_component(self, table_name: str, mpn: str) -> bool:
        if not table_name or len(table_name) > 64:
            raise ValueError("The table name is invalid.")
        metadata = MetaData()
        if not inspect(self.engine).has_table(table_name):
            return False
        table = Table(table_name, metadata, autoload_with=self.engine)
        if MPN_COLUMN not in table.c:
            return False
        with self.engine.begin() as connection:
            result = connection.execute(
                table.delete().where(table.c[MPN_COLUMN] == mpn.strip())
            )
        return result.rowcount > 0
