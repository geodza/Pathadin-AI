# Slide layers, commands and bookmarks

## Compare results in the same coordinates

1. Open a slide and choose the stack icon in the viewer or press **Ctrl+Shift+L**. The first time you open it with a result selected, one of that result's components is ready to preview.
2. Select a source and click **Add layer**. You can combine up to eight point, mask and uncertainty layers from the same slide. The result ID helps distinguish repeated runs. Hover over the row to read its full label.
3. Double-click a row to centre the view on its region. Use the wheel to zoom and drag to pan. Zoom in above 8% to see individual points. The first row is drawn last, above the others.
4. Toggle a checkbox to hide a layer. Use the arrows to reorder layers, choose a tint, or change opacity. **Original colours** restores the palette. **Remove layer** leaves the source measurement intact. Region outlines have their own visibility switch.
5. For a PNG of the current preview, wait for the image to load and choose **Export view**. This captures the displayed viewport, including the scale and any visible labels or overview. It can contain sensitive information. Use the result exports for numerical analysis.
6. **Save layers** applies these settings to this slide. Save the workspace to keep them on disk. **Cancel** discards layer changes.

Saved layers remain visible as you move between regions. The selected result can also display components that are missing from the list. A saved component is drawn only once. The result panel's overlay switch, class selection and mask strength affect the active result in Workspace. The layer manager previews the saved stack independently.

## Navigate without leaving the keyboard

Press **Ctrl+D** to name the current view. Each slide can hold up to 200 bookmarks. A bookmark remembers the centre and zoom, or the fitted view. Annotations, filters and active results remain independent. Save the workspace to persist bookmarks.

Press **Ctrl+K** or choose **Tools → Commands and navigation**. Search by bookmark, case, slide, region, result or command. You can type English command names in any interface language. Enter several words to narrow the first 150 matches. Use the arrow keys and **Enter** to open a match. To delete a bookmark, select its row and choose **Remove**.

| Shortcut | Opens |
|---|---|
| Ctrl+Shift+E | [Cell gallery](Cell-gallery.md) for a point result |
| Ctrl+Shift+T | [Experimental tubule outlines](Tubules.md) for a single full V9 field |
| Ctrl+Shift+B | [Cells by structure](Compartments.md) for a point result or saved measurement |
| Ctrl+Shift+L | Layer manager |
| Ctrl+Shift+A | Annotations |
| Ctrl+Shift+C | Slide comparison |
| F10 / F11 | Hide panels / full screen |
