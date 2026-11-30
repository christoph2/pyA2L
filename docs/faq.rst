Frequently Asked Questions
==========================

Where to start?
---------------

``pya2ldb`` uses a `SQLite <http://www.sqlite3.org/>`__ database to
store your A2L files to make the contained information easily accessible
for your project work. You may start with the command-line script
``a2ldb-imex``. There are two use-cases:

- Read an A2L file and store it to an A2LDB (import). Use the ``-i``
  option in this case. Optionally you may want to specify an encoding
  (see next question) with the ``-E`` option, like ascii, latin-1,
  utf-8, …

.. code:: bash

   $ a2ldb-imex -i XCPlite-0002E248-5555.A2L -E latin-1

- Read an A2lDB file and write A2L data (export).

.. code:: bash

   $ a2ldb-imex -e XCPlite-0002E248-5555   # A2L data gets written to standard output.

File extensions can be omitted, then automatic addition happens:
``.a2l`` (while importing), ``.a2ldb`` (export). Note: Depending on your
operating system, ``A2L`` and ``a2l`` may be different (Unix-like OSes)!
There’s also a ``-h``, resp. ``--help`` option, giving you some more
details.

While importing my A2L file I’m getting strange Unicode decode errors, what can I do?
-------------------------------------------------------------------------------------

By default ``pya2ldb`` does its best to guess the encoding of your A2L
file (by means of `chardet <https://github.com/chardet/chardet>`__), but
this may not work in any case. Then you need to specify an encoding:

.. code:: python

   from pya2l import DB

   db = DB()
   session = db.import_a2l("", encoding="latin-1")

Note: There are also two command-line utilities to play around with,
``file`` and ``chardetect``.

In action:

.. code:: bash

   $ file examples/tst.a2l
   examples/tst.a2l: UTF-8 Unicode (with BOM) text

   $ chardetect examples/tst.a2l
   examples/tst.a2l: UTF-8-SIG with confidence 1.0

   $ file XCPlite-0002E248-5555.A2L
   XCPlite-0002E248-5555.A2L: ASCII text, with very long lines

   $ chardetect XCPlite-0002E248-5555.A2L
   XCPlite-0002E248-5555.A2L: ascii with confidence 1.0

My A2L file includes tons of files… Do I have to copy all of them to my current working directory?
--------------------------------------------------------------------------------------------------

No. Pass an ordered list of directories with ``include_dirs`` when importing:

.. code:: python

   from pathlib import Path
   from pya2l import import_a2l

   session = import_a2l("my_ecu.a2l", include_dirs=[Path("shared/includes")])

The current working directory and the directory of the including file are
searched first, followed by ``include_dirs`` and the platform-separated
``ASAP_INCLUDE`` environment variable. Relative API paths are resolved
against the current working directory. This also applies to AML includes.

How do I work with IF_DATA sections in A2L files?
-------------------------------------------------

IF_DATA sections contain vendor-specific information in A2L files. pyA2L
parses these blocks automatically (when an AML schema is present) and
wraps the result in an ``IfData`` dataclass with three access paths:

- ``if_data.if_data_parsed`` — structured dicts produced by the AML parser
- ``if_data.if_data_raw`` — original model objects with verbatim ``.raw`` text
- ``if_data.flatmap`` — lazily built flat index for quick tag look-ups

Using the inspect API (recommended):

.. code:: python

   from pya2l import DB
   from pya2l.api.inspect import Project

   db = DB()
   session = db.open_create("ASAP2_Demo_V161.a2l")
   project = Project(session)
   module = project.module[0]

   # Access module IF_DATA
   ifd = module.if_data
   print(ifd.if_data_parsed)        # list of parsed dicts
   print(len(ifd.if_data_raw))      # number of raw blocks

   # Quick tag look-up
   if "PROTOCOL_LAYER" in ifd.flatmap:
       print(ifd.flatmap["PROTOCOL_LAYER"])

   # IF_DATA on measurements
   for meas in module.measurement.query():
       if meas.if_data.if_data_parsed:
           print(meas.name, meas.if_data.if_data_parsed)

   # Raw text for debugging
   for raw_obj in module.if_data.if_data_raw:
       print(raw_obj.raw)

Manual parsing with ``IfDataParser``:

.. code:: python

   from pya2l import DB
   from pya2l.aml.ifdata_parser import IfDataParser

   db = DB()
   session = db.open_create("ASAP2_Demo_V161.a2l")

   # Create an IF_DATA parser
   ifdata_parser = IfDataParser(session)

   # Parse an IF_DATA section
   ifdata_text = """/begin IF_DATA XCP
   /begin SEGMENT 0x01 0x02 0x00 0x00 0x00
   /begin CHECKSUM XCP_ADD_44 MAX_BLOCK_SIZE 0xFFFF EXTERNAL_FUNCTION "" /end CHECKSUM
   /end SEGMENT
   /end IF_DATA"""

   result = ifdata_parser.parse(ifdata_text)
   print(result)

See :doc:`ifdata` for a comprehensive guide with XCP, CCP, and KWP2000
examples.

How do I create new A2L elements programmatically?
--------------------------------------------------

pyA2L provides creator classes in the ``pya2l.api.create`` module for
creating new A2L elements:

.. code:: python

   from pya2l import DB
   from pya2l.api.create import CompuMethodCreator, MeasurementCreator

   db = DB()
   session = db.create("new_database")

   # Create a computation method
   cm_creator = CompuMethodCreator(session)
   compu_method = cm_creator.create_compu_method(
       name="CM_LINEAR",
       long_identifier="Linear conversion",
       conversion_type="LINEAR",
       format_str="%.2f",
       unit="km/h"
   )
   cm_creator.add_coeffs_linear(compu_method, a=0.1, b=0.0)

   # Create a measurement
   meas_creator = MeasurementCreator(session)
   measurement = meas_creator.create_measurement(
       name="ENGINE_SPEED",
       long_identifier="Engine speed",
       datatype="UWORD",
       compu_method="CM_LINEAR",
       lower_limit=0,
       upper_limit=8000,
       unit="rpm"
   )

   # Commit changes
   session.commit()

See the examples in ``pya2l/examples`` for a more comprehensive
demonstration.

How do I filter query results when working with A2L elements?
-------------------------------------------------------------

When querying A2L elements, you can use lambda functions to filter the
results:

.. code:: python

   from pya2l import DB
   from pya2l.api.inspect import Project

   db = DB()
   session = db.open_create("ASAP2_Demo_V161.a2l")
   project = Project(session)
   module = project.module[0]

   # Get all measurements with FLOAT32_IEEE data type
   float_measurements = list(module.measurement.query(
       lambda x: x.datatype == "FLOAT32_IEEE"
   ))

   # Get all characteristics with names starting with "ENGINE_"
   engine_chars = list(module.characteristic.query(
       lambda x: x.name.startswith("ENGINE_")
   ))

Can SYMBOL_LINK have a missing offset?
--------------------------------------

**Yes**, as of v0.10.2+. The ``SymbolLink.offset`` attribute is **optional**
and can be ``None``.

**Why optional?** Some A2L files reference symbols without explicit offsets,
relying on the symbol table alone. pyA2L now tolerates this pattern.

**Behavior**:

- **Creator API**: ``add_symbol_link()`` accepts ``offset=None``
- **Exporter**: Issues a warning if offset is ``None`` and uses ``0`` as
  fallback to ensure valid A2L syntax
- **Inspector API**: ``SymbolLink.offset`` may return ``None``

**Example** (creating a measurement with symbol link but no offset):

.. code:: python

   from pya2l import DB
   from pya2l.api.create import MeasurementCreator

   db = DB()
   session = db.open_create("MyProject.a2ldb")

   mc = MeasurementCreator(session)
   meas = mc.create_measurement(
       "SignalName", "Signal via symbol only",
       "FLOAT32_IEEE", "NO_COMPU_METHOD", 1, 0.01,
       0.0, 100.0, module_name="MyModule"
   )
   # Add symbol link WITHOUT offset
   mc.add_symbol_link(meas, symbol_name="g_my_signal", offset=None)
   mc.commit()
   db.close()

**Export behavior**: When exporting, pyA2L logs a warning and uses ``0`` as
the offset value to produce syntactically valid A2L:

.. code:: text

   WARNING: SymbolLink 'g_my_signal' missing offset; using 0 as fallback.

**Recommendation**: Provide explicit offsets when known; use ``None`` only
when the symbol table alone is sufficient for your toolchain.

What performance can I expect for large A2L files?
--------------------------------------------------

**Import performance** (v0.10.2+, with adaptive flush optimization):

- Small files (<1 MB): ~0.03 MB/s (dominated by session setup)
- Medium files (5-10 MB): ~0.22 MB/s
- Large files (15-20 MB): ~0.21 MB/s
- Very large files (50+ MB): ~0.20 MB/s, ~4 GiB memory

**Key insights**:

1. **C++ parser is fast**: The ANTLR4-based C++ parser runs at 2.5 MB/s,
   accounting for only 10% of total import time.

2. **Python DB insertion is the bottleneck**: SQLAlchemy object creation and
   database insertion take 90% of the time.

3. **Adaptive flush strategy**: pyA2L automatically adjusts database flush
   frequency based on file size:

   - Small files (<10k keywords): flush every 100 objects
   - Medium files (10k-100k keywords): scale from 200-500 objects
   - Large files (>100k keywords): flush every 1000 or 1% of total

   This provides a 10% speedup for large files compared to fixed percentage
   flushing.

4. **Memory scales linearly**: For files >1MB, memory usage scales predictably
   (~60-70 KiB per object).

**Best practices for large files**:

- Import once, reuse the ``.a2ldb`` (opening existing DB is instant)
- Use ``progress_bar=False`` to avoid rendering overhead
- Use selective queries with filters instead of loading entire tables
- Consider JSON export for downstream processing (20-30% faster)

**Export performance**:

- A2L text export: dominated by lazy loading (93% of time)
- JSON export: 20-30% faster than A2L
- Concurrent exports supported (WAL mode allows multiple readers)

See the :doc:`howto` section on "Performance & Best Practices" for detailed
optimization techniques and code examples.

Does the exporter preserve all A2L attributes during roundtrip?
---------------------------------------------------------------

**Yes**, as of v0.10.2+. The A2L and JSON exporters have been systematically
audited to export **all** model attributes with no data loss.

**Comprehensive coverage includes**:

- All optional keywords (ECU_ADDRESS_EXTENSION, EXTENDED_LIMITS, FORMAT,
  GUARD_RAILS, MAX_REFRESH, MODEL_LINK, SYMBOL_LINK, etc.)
- Boolean flags (DISCRETE, GUARD_RAILS, READ_ONLY, etc.)
- Complex relationships (DEPENDENT_CHARACTERISTIC, VIRTUAL_CHARACTERISTIC,
  COMPARISON_QUANTITY)
- Nested structures (BIT_OPERATION with left/right shifts, AXIS_DESCR,
  structure components)
- Annotations, IF_DATA sections, and comments

**Roundtrip guarantee**: ``original.a2l`` → import → export → ``output.a2l``
preserves all semantic content (whitespace and comment formatting may differ).

**Testing**: Use the validator to compare before/after:

.. code:: python

   from pya2l import DB
   from pya2l.api.validate import Validator

   # Import and export
   db = DB()
   session = db.import_a2l("original.a2l")
   db.close()
   from pya2l import export_a2l
   export_a2l("original", "roundtrip.a2l")

   # Validate both
   session1 = DB().open_existing("original")
   session2 = DB().import_a2l("roundtrip.a2l")

   for sess in [session1, session2]:
       vd = Validator(sess)
       issues = list(vd())
       print(f"Issues found: {len(issues)}")

Any missing questions and answers?
----------------------------------

There’s a discussion on GitHub:
https://github.com/christoph2/pyA2L/discussions/33 — feel free to ask or
propose additions!
