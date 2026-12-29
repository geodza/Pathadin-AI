# Import QuPath polygons

1. Open the slide used for the QuPath export. QuPath files may lack slide identifiers, so check that the image, origin and full-resolution dimensions match.
2. Open **Annotations**, then choose **Import** under **QuPath · GeoJSON**. Select a local `.geojson` or `.json` file with Polygon or MultiPolygon annotations.
3. Review **Ready to import** and **Skipped**. Each MultiPolygon part counts separately. The report lists each skipped item by feature number, part number where applicable, name if available, and reason. Numbering starts at 1 in file order. You can select and copy the report before closing it.
4. Choose **Import** to add the valid polygons or **Cancel** to leave the workspace unchanged. If every item failed, only **Close** is available.

## What happens to fine detail

The workspace stores coordinates in whole pixels at full resolution (level zero). Import checks the source contours and their rounded geometry. Consecutive duplicate points and repeated closing points are removed. A narrow notch can close when the two sides round to the same pixel. A hole can also shrink to a line or touch the outer boundary.

**After rounding to whole pixels** identifies an issue introduced by rounding. If any hole fails, the whole polygon is skipped to avoid filling an excluded area. Other valid polygons in the same file remain available. The importer does not smooth outlines, cut loops or remove holes to force a fit.

Check imported boundaries, exclusions and labels against the original before measuring. To retry skipped items, inspect them in QuPath and export the corrected items separately. Import appends new regions, so reimporting the entire file can create duplicates.

The file limit is 16 MiB, 5,000 items and 100,000 vertices across polygons. An individual polygon can contain up to 8,192 vertices across all rings and up to 128 holes. A file over the overall limits, an unreadable document or a conflicting slide signature, coordinate frame or dimensions stops the import.
