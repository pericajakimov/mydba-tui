"""
The help module's content model, placeholders and search.

Help text lives in Markdown files under ``mydba_tui/help/`` (one file per topic).
This package reads those files (``topics``), fills in the key tables from the key
map (``keys``) and searches them (``search``). It has no Textual widgets; the
browser is in ``mydba_tui.ui.screens.help_browser``.
"""
