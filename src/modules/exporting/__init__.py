"""Any screen as a PDF, Word, Excel or CSV file (ADR 0038).

A screen describes what it shows as one `ExportDocument`: a title, the filters
in force, and an ordered list of blocks (figures, tables, charts, prose). One
renderer per format draws that description, so the four files cannot disagree
with each other, and a new screen needs no renderer of its own.

    ExportDocument ─▶ render.render() ─▶ pdf / word / sheet

Nothing here measures anything and nothing is stored: the numbers are the ones
the screen already holds, and the bytes go straight back to the browser.

Import direction: this package uses `core` only. `control_plane` imports it.
"""
