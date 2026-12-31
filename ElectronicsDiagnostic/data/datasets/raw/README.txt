EDS dataset directory
======================

Place your EXISTING dataset files and folders HERE, in this directory:

    <EDS_PROJECT_ROOT>/data/datasets/raw/

The application scans this directory (recursively) when you run a dataset
index from the Dataset Manager (TUI screen 9) or the `dataset index` command.
Original files are NEVER modified or deleted.

Supported formats (by extension): pdf, epub, html/htm, md/markdown, txt,
csv/tsv, json, xml, yaml/yml, docx, bin/rom/fd/ima/fw/spi/hex (firmware),
asc/brd2/bvr (boardview), png/jpg/jpeg/gif/bmp/webp/svg (images). Unsupported
formats are reported, not silently dropped.

To use a DIFFERENT dataset location (without editing source code), set the
EDS_DATA_DIR environment variable to point at your dataset root. The app
then reads from $EDS_DATA_DIR/datasets/raw/ .

    Linux/macOS:  export EDS_DATA_DIR=/path/to/your/data
    Windows:      setx EDS_DATA_DIR "D:\your\data"

After placing files, run `dataset index` (or press `index` in the Dataset
Manager screen) and check `dataset status` to confirm the counts.

NOTE: This catalog is reference material only. Board-specific schematics,
firmware and case attachments belong in their case storage, NOT here, and
are never auto-ingested into the shared knowledge base.
