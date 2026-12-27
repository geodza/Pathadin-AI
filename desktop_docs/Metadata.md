# Slide metadata

Open **Library → Metadata**. Each row represents one slide. The first three columns show its existing identifier, name and case. These columns are read-only here. Use **Assign case** in the Library to change case membership.

## Set up the table

1. Choose **Add variable**. Select **Text** for labels and identifiers, **Number** for measurements or **Choice** for a controlled vocabulary. Put each choice on its own line. Include the unit in the variable name when appropriate.
2. Double-click a value to edit it. A blank cell means missing data. Enter zero explicitly where applicable. Use a decimal point for numbers.
3. Filter all columns or a specific variable. **Missing only** shows rows missing that variable, or any missing variable when all columns are selected. Sort by clicking a heading.
4. Select a variable in the filter menu to rename it, change its type or remove it. A change of type checks all its existing values first.
5. Choose **Save** to apply the table to this workspace. Save the workspace file to retain it on disk. Cancelling the table discards pending edits after confirmation.

A workspace supports 64 variables. Names are unique without regard to case. A choice list takes 2–64 distinct entries. Text values accept up to 512 characters on a single line.

## Exchange data by CSV

Export a template with **CSV**. The file includes the visible rows in their current order, including pending table edits. It uses UTF-8. Preserve the exact `slide_id` as text. Pathadin prefixes text that could start a spreadsheet formula with an apostrophe and reverses this protection on import. Keep sensitive names, case codes and study variables private.

To update the table, include `slide_id` and at least one existing variable name. Use each slide ID at most once. The optional `slide_name` and `case` columns provide context only. Omitted slides and columns stay unchanged. **A blank cell in a supplied column clears its value.**

Choose **Import CSV** and inspect the old and new values. The preview checks the entire file before accepting any changes. Unknown slide IDs, repeated IDs, invalid numbers and unrecognised choices stop the import. **Apply to table** updates the pending edits. Choose **Save** to commit them. Split files exceeding 8 MiB or 200,000 changes.

## Use metadata in Results

The **Metadata ·** prefix identifies slide variables in the measurement selectors. Quantitative plots accept numeric variables. Agreement can compare text and choice labels. The values come from the current workspace and do not rewrite previous results.

For ordinary plots, the slide value repeats for each eligible saved region. A slide with many regions therefore contributes more rows. These rows are related observations. Select one region per case for a case-level comparison. A slide with no saved region contributes no rows. Use a smaller study draft if the selection would generate more than 200,000 metadata values.

Kaplan–Meier uses only numeric metadata from slides with an explicit case ID. The first eligible region per case represents the case. Repeated slides with identical numeric data count once. Conflicting numeric values or different sets of recorded numeric variables within a case block that metadata comparison. Resolve discrepancies or select one slide per case in a study draft. Enter a non-negative follow-up time and code the event as 1 or censoring as 0. Check sample counts and unmatched fields before interpretation.
