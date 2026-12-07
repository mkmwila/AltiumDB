# Altium DbLib Manager

A standalone PyQt6 desktop application that searches Digi-Key, attempts an
exact manufacturer-part-number match in LCSC, and saves reviewed component
data into category-specific MySQL/MariaDB tables for an Altium Database
Library.

## Run from source

Requires Python 3.10 or 3.11 and network access to the configured database.
The pinned PyQtDarkTheme 2.x release does not support Python 3.12. Digi-Key API
credentials are required only for supplier search.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m altium_dblib_manager
```

In the app, provide Digi-Key API credentials and optionally default Altium
symbol/footprint paths and user metadata. Create a database profile in
**Manage Connections** using the server address, port, username, and password
fields. New installations have no preset database server. Settings, including
credentials, are persisted in the current user's `QSettings` store. Protect
the Windows user account accordingly.
HTTPS requests use the operating system certificate store through Truststore;
certificate verification remains enabled. If a corporate inspection
certificate is not trusted by Windows, use a network with a trusted Digi-Key
TLS certificate or configure a trusted CA bundle.

Database profiles are managed from the **Saved database** dropdown. In
**Manage Connections**, use **Add** or **Modify** to enter a connection name,
MySQL/MariaDB server address, port (default `3306`), username, and password.
Test the connection and select an available schema before saving. Select a
profile to switch databases, use **Set as default** to choose the profile
selected automatically at startup, or **Delete** to remove a profile. The
last remaining profile cannot be deleted. Existing single-URL settings are
migrated into the initial **Default** profile.

The database user must be allowed to create/alter tables and insert/update
records in the selected schema. Digi-Key API access is required for supplier
search; database check, verify, update, and delete actions use the selected
database connection and do not require Digi-Key credentials.

## Review and maintain components

The application displays its source-controlled release version in the main
window header. Update `__version__` in `altium_dblib_manager/__init__.py` when
preparing a release.

The manufacturer list shown in the supplied image is loaded as the initial
canonical list on first startup and can be edited with **Manage Manufacturers**
(Add/Remove). Existing saved manufacturer names are retained and merged into
the initial list without case-insensitive duplicates. The Manufacturer dropdown
also offers **Add new manufacturer...** so a name can be created and selected
without closing the component form; the new name is saved to the canonical list.
The Digi-Key manufacturer label is shown as a reference, not copied into the
database's `Manufacturer` field. **Add Part** prompts for
an exact manufacturer part number, performs the Digi-Key and optional LCSC
lookups in the background, and opens the component review directly without a
search-results table. If Digi-Key has no exact result, its lookup fails, or it
returns no parameters, the app offers manual entry or cancellation. Manual
entry includes database component fields shared across category tables and
editable parameter rows. Digi-Key-backed reviews also let you add/remove
parameter fields. The review form shows the proposed category table and asks
you to confirm it; choose a different existing table from the dropdown or
select **Create new table...** and enter a table name. New tables are created
with the standard component schema when the component is saved. New table
names may contain single spaces between letters, numbers, or underscores.
Symbol
`Library Path` and `Library Ref`, footprint `Footprint Path` and `Footprint Ref`,
`Manufacturer`, and `Lifecycle` must be populated before saving. Default symbol
and footprint paths are prefilled but can be changed for each component.
Before saving a new component or variant, the app warns if Lifecycle is
Obsolete or NRND and requires an explicit **Continue**; **Cancel** returns to
the form without saving. This warning does not interrupt updates to existing
records.
Before saving, the app checks whether the same manufacturer part number already
exists in the selected table and asks before overwriting it. The check is scoped
to that table, so the same part number can be added to another table selected
from the destination dropdown. Unconfirmed duplicate inserts are rejected by
the database rather than overwriting a record.
After a component is saved, the form reopens with the saved database values so
you can create another package/manufacturer-part-number variant without
restarting the entry workflow. The variant save stays disabled until its
Manufacturer Part Number or destination table changes; once enabled, all form
edits are saved. **Update from Digi-Key** retrieves the
current part's supplier data and parameters into the open form; manually
maintained library paths, references, manufacturer, and company part number
are preserved.

Connection and library metadata controls are not shown on the main window.
**Manage Connections** opens a manager where database profiles can be added,
modified, deleted, selected for use, or marked as the startup default.
Creating or modifying a profile uses separate MySQL fields for the connection
name, server address, port (default `3306`), username, and password. **Test
connection** checks the server and loads the schemas available to that user;
select a schema before saving. Connection details must be tested again after
they change.
**Advanced Settings** opens Digi-Key credentials, one **User** value, and
default paths. It also provides a company-logo picker with a live preview; the
selected image is saved in the current user's application-data folder. The
selected and generic oval logos can be
toggled at any time. Selecting a replacement logo prompts before overwriting
the saved image. That per-PC User value is written to Create User on Add, Modified User
on Update, and Checked User on Verify. Existing installations migrate the
first non-empty legacy user value (Create, then Modified, then Checked) into
the single setting. **Company Short Name** defaults to `Company` and names the
company part-number column in newly created tables. **Company Full Name** is
optional and appears inside the generic badge. A checkbox controls whether it
appears beneath a selected custom logo. The generic oval stays a consistent
size, while its text automatically shrinks and wraps to fit longer company
names. Existing installations use their previous company name for both values
until they are changed in Advanced Settings. **Sim File
Path** is a default value copied into the existing `Sim File` component field
on Add Part and Update.
The app also shows a copyright notice at the bottom-right of the main window.

The Add Part and Update forms include an editable company part number, Notes,
Comment, and all nine simulation fields. Comment defaults to the manufacturer
part number; Digi-Key capacitor and resistor results use available electrical
specifications and package/case information instead. The comment remains
editable before saving. The company part-number label reflects the
selected table's company column when available. Supplier 1 and Supplier 2
default to Digi-Key and LCSC; their names and corresponding supplier part
numbers are editable. Saving adds any missing supplier columns to legacy
tables. Notes, Sim Netlist, Sim
Description, and Sim Parameters use multiline editors. These fields are
optional and do not block saving. Verify also opens an editor for Notes and the
company part number and saves them while recording Checked User/Checked Time.

**Check Component** searches category tables for an exact Manufacturer Part
Number match and shows all matches, the saved table, full component
parameters, and create/modified user and time. From that result window,
**Verify** lets you edit Notes and the company part number and checks the
required fields, **Update** opens the edit form and records Modified
User/Modified Time, and **Delete** removes the selected record after
confirmation. If no exact MPN exists, Check Component offers close matches
scoring at least 90%, plus any MPN that contains the complete searched MPN;
contained matches are identified in the chooser. Choose a record to continue to
its review/update actions.
**Browse Components** lets you select a category table and page through its
records, displaying MPN, description, and package. Verification checks required
database values only; it does not inspect the contents of library files.

## Database behavior

Category names are normalized to lowercase SQL table names without a `cat_`
prefix, preserving Digi-Key's plural category names and staying within MySQL's
64-character identifier limit. For example, `Microcontrollers` routes to
`microcontrollers`. Existing singular tables such as `microcontroller` are
left unchanged and remain searchable/selectable; they are not renamed or
migrated automatically. The review form
appends the category folder name (for example, `Microcontrollers`) to the
configured symbol Library Path unless that path already ends with the folder.
Digi-Key's Product Information v4 response nests the description, category,
package, and Digi-Key part number in different objects; the app reads those
documented fields and routes by the deepest category name in the returned
category tree.
New tables are created with the explicitly supplied baseline fields and types.
The baseline list in the request contains **37 columns** (not 36); this app
keeps all 37, including `Sim Excluded Parts`. For new tables, the baseline
`Excelitas Part Number` column is named `{Company Short Name} Part Number` instead
(default: `Company Part Number`). Existing tables retain their column names,
including `Excelitas Part Number`, and remain searchable/selectable if they
contain the primary-key column. The app adds missing notes, company part-number,
simulation, and audit columns needed by the workflows. Digi-Key parameters are
added as `TEXT` columns as needed. Existing tables are not renamed or broadly
migrated; legacy `cat_...` tables remain supported.
All identifiers are quoted using SQLAlchemy's MySQL dialect, including names
containing spaces or backticks. Component writes use MySQL's
atomic `ON DUPLICATE KEY UPDATE` against the exact primary key
`Manufacturer Part Number`.

New Add Part saves leave Modified User and Modified Time empty. Adding to an
existing MPN does not overwrite its Modified or Checked audit values; only an
explicit Update sets Modified User/Time. Verify sets Checked User/Time whether
or not required fields are populated. The app also makes a non-nullable
Modified Time nullable so new records can keep it empty.
New component inserts explicitly record Create Time, and empty or whitespace-only
values are stored as SQL `NULL`. For legacy tables missing creation audit fields,
the app adds Create User and a nullable Create Time column so existing rows are
not assigned a fabricated historical timestamp.

Digi-Key Operating Temperature ranges are saved to Min/Max Operating Temperature,
and Supply Voltage ranges (including Voltage - Supply (Vcc/Vdd)) are saved to
Min/Max Supply Voltage. Range endpoints are separated on `~`, en/em dash, or
`to`; a trailing parenthetical annotation such as `(TA)` is omitted from the
maximum value, and a unit present only on the maximum is copied to the minimum.

The LCSC lookup uses LCSC's product search endpoint and stores a code only when
the returned manufacturer/model field exactly matches the Digi-Key MPN. An
empty match or an HTTP/network failure is logged and does not block review or
save; enter the LCSC supplier part number manually when automatic lookup is
unavailable.

## Build a standalone Windows executable

Run from the folder containing `altium_dblib_manager`:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onefile --windowed `
  --name "Altium DbLib Manager" `
  --collect-all qdarktheme `
  --collect-all certifi `
  --collect-all requests `
  --collect-all truststore `
  --hidden-import pymysql `
  --hidden-import sqlalchemy.dialects.mysql `
  --hidden-import sqlalchemy.dialects.mysql.pymysql `
  run_app.py
```

The generated executable is placed under `dist\`.
