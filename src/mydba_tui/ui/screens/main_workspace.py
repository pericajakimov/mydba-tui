"""
Main workspace screen.

The primary interface after connecting to a database.
Split-pane layout: object browser tree on the left,
tabbed metadata/content area on the right.
"""

from __future__ import annotations

import logging
from typing import Any

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Footer, Header, Static, TabbedContent, TabPane, TextArea, Tree
from textual.widgets.tree import TreeNode

from mydba_tui.logging import log_error
from mydba_tui.logging.nav import LoggedScreen, log_tab_shown
from mydba_tui.logging.timing import timed
from mydba_tui.services.browser import get_schemas
from mydba_tui.services.errors import DbError, ErrorCategory, classify
from mydba_tui.ui.background import BackgroundLoad
from mydba_tui.ui.errors import error_markup, notify_failure, reconnect_hint, report_view_error
from mydba_tui.ui.widgets import StatusBar

# Object Browser metadata loads (tables, DDL, ...) still run on the UI thread over the
# UI connection; the schema list and the dependency graph run in the background.
_UI_ROLE = "ui"


class MainWorkspaceScreen(LoggedScreen, Screen[None]):
    """Main workspace with split-pane layout."""

    BINDINGS = [
        Binding("c", "open_profiles", "Connections", key_display="C"),
        Binding("w", "open_workspace", "SQL Workspace", key_display="W"),
        Binding("a", "open_administration", "Administration", key_display="A"),
        Binding("m", "open_monitoring", "Monitoring", key_display="M"),
        Binding("r", "refresh", "Refresh", key_display="R"),
        Binding("x", "reconnect", "Reconnect", key_display="X"),
        Binding("f6", "switch_focus", "Switch Panel", key_display="F6"),
        Binding("f10", "quit", "Exit", key_display="F10"),
    ]

    CSS = """
    #workspace-layout {
        layout: horizontal;
        height: 1fr;
    }

    #browser-panel {
        width: 48;
        min-width: 30;
        border-right: solid $panel-darken-1;
        overflow-y: auto;
    }

    #browser-tree {
        width: 100%;
    }

    #content-panel {
        width: 1fr;
    }

    #metadata-tabs {
        height: 1fr;
    }

    ContentSwitcher {
        height: 1fr;
    }

    TabPane {
        height: 1fr;
    }

    TabPane > VerticalScroll {
        height: 100%;
    }

    .tab-content {
        padding: 1 2;
    }

    #object-header {
        padding: 0 1;
        height: 1;
    }

    .sample-buttons {
        height: 3;
        padding: 0 1;
    }

    #sample-scroll {
        height: 1fr;
    }

    .sample-buttons Button {
        margin-right: 1;
    }
    """

    def __init__(self) -> None:
        """Initialize the workspace."""
        super().__init__()
        self._selected_schema: str = ""
        self._selected_object: str = ""
        self._selected_category: str = ""
        self._focus_on_tree: bool = True
        # Cached metadata for the currently selected table
        self._table_info: Any = None
        self._table_columns: Any = None
        self._table_indexes: Any = None
        self._table_index_sizes: dict[str, int] = {}
        self._table_fk_outgoing: Any = None
        self._table_fk_incoming: Any = None
        self._table_triggers: Any = None
        self._table_partitions: Any = None
        self._table_grants: Any = None
        self._table_ddl: str = ""
        self._table_ddl_error: DbError | None = None
        self._table_grants_error: DbError | None = None
        # Dependency graph (schema-wide, persists across table selections)
        self._dep_graph: Any = None
        # Background reads (Monitoring connection, worker thread). The "epoch" is the
        # ConnectionSet a piece of data belongs to: a new set (connect, reconnect)
        # reloads everything, the same set only merges the schema list.
        self._tree_epoch: object | None = None
        self._graph_epoch: object | None = None
        self._dep_state: str = "idle"  # idle, building, ready, error
        self._dep_error: DbError | None = None
        self._schema_load: BackgroundLoad[list[str]] = BackgroundLoad(self, "browser.schemas")
        self._graph_load: BackgroundLoad[Any] = BackgroundLoad(self, "browser.dependency_graph")

    def compose(self) -> ComposeResult:
        """Build the split-pane layout."""
        yield Header()
        yield StatusBar(id="status-bar")

        with Horizontal(id="workspace-layout"):
            with Vertical(id="browser-panel"):
                yield Tree("Schemas", id="browser-tree")
            with Vertical(id="content-panel"):
                yield Static(
                    "[dim]Select an object from the browser to view its metadata.[/dim]",
                )

        yield Footer()

    def on_mount(self) -> None:
        """Focus the tree; the data loads when the screen is first shown (resume)."""
        self._sync_status_bar()
        self.query_one("#browser-tree", Tree).focus()

    def on_screen_resume(self) -> None:
        """Show the screen: load or refresh in the background, never on the UI thread."""
        self._refresh_on_show()

    def _connection_set(self) -> object | None:
        """The current ConnectionSet (the epoch), or None when not connected."""
        if getattr(self.app, "db_connection", None) is None:
            return None
        return getattr(self.app, "connections", None)

    def _refresh_on_show(self) -> None:
        """Bring the tree and the dependency graph up to date, in the background.

        A new connection set (first show, connect, reconnect) reloads the tree and
        resets the content. An ordinary return leaves the tree and content as they
        are and only merges the schema list when it changed. The graph is built
        once per set.
        """
        self._sync_status_bar()
        epoch = self._connection_set()
        if epoch is None:
            return
        if epoch is not self._tree_epoch:
            self._full_reload(epoch)
        else:
            self._schema_load.start(
                get_schemas,
                self._merge_schemas,
                self._on_schemas_failed,
                rows=len,
                fallback_ui_connection=True,
            )
        if epoch is not self._graph_epoch:
            self._start_graph_build(manual=False)

    def _full_reload(self, epoch: object) -> None:
        """Clear the tree and content and load the schema list in the background."""
        self._tree_epoch = epoch
        self._reset_content_panel()
        tree = self.query_one("#browser-tree", Tree)
        tree.clear()
        tree.root.expand()
        tree.root.add_leaf("Loading schemas ...")
        started = self._schema_load.start(
            get_schemas,
            self._fill_tree,
            self._on_schemas_failed,
            rows=len,
            fallback_ui_connection=True,
        )
        if not started:
            tree.clear()
            tree.root.add_leaf("Not connected")

    def _sync_status_bar(self) -> None:
        """Sync status bar with current connection state."""
        status = getattr(self.app, "connection_status", "")
        if status:
            self.query_one("#status-bar", StatusBar).status_text = status

    def _reset_content_panel(self) -> None:
        """Reset the content panel to initial state and clear cached data."""
        self._selected_schema = ""
        self._selected_object = ""
        self._selected_category = ""
        self._table_info = None
        self._table_columns = None
        self._table_indexes = None
        self._table_index_sizes = {}
        self._table_fk_outgoing = None
        self._table_fk_incoming = None
        self._table_triggers = None
        self._table_partitions = None
        self._table_grants = None
        self._table_grants_error = None
        self._table_ddl = ""
        self._table_ddl_error = None
        self._dep_graph = None

        content_panel = self.query_one("#content-panel", Vertical)
        content_panel.remove_children()
        content_panel.mount(
            Static(
                "[dim]Select an object from the browser to view its metadata.[/dim]",
            )
        )

    def _add_schema_node(self, schema: str, **position: Any) -> TreeNode[Any]:
        """Add one schema node to the tree root and return it."""
        tree = self.query_one("#browser-tree", Tree)
        node = tree.root.add(
            schema, data={"type": "schema", "name": schema, "loaded": False}, **position
        )
        node.allow_expand = True
        return node

    def _fill_tree(self, schemas: list[str]) -> None:
        """Replace the tree's content with the schema list (full reload; UI thread)."""
        if self._connection_set() is not self._tree_epoch:
            return  # an answer for a connection that is gone
        tree = self.query_one("#browser-tree", Tree)
        tree.clear()
        tree.root.expand()
        for schema in schemas:
            self._add_schema_node(schema)

    def _merge_schemas(self, schemas: list[str]) -> None:
        """Update the schema list in place: expanded nodes and their children stay."""
        if self._connection_set() is not self._tree_epoch:
            return
        tree = self.query_one("#browser-tree", Tree)
        existing = {
            node.data["name"]: node
            for node in tree.root.children
            if isinstance(node.data, dict) and node.data.get("type") == "schema"
        }
        if not existing:
            self._fill_tree(schemas)  # an earlier load failed or the list was empty
            return
        if list(existing) == schemas:
            return
        for gone_name, gone in existing.items():
            if gone_name not in schemas:
                gone.remove()
        if self._selected_schema and self._selected_schema not in schemas:
            self._reset_content_panel()
        previous: TreeNode[Any] | None = None
        for name in schemas:
            node = existing.get(name)
            if node is None:
                if previous is None:
                    node = self._add_schema_node(name, before=0)
                else:
                    node = self._add_schema_node(name, after=previous)
            previous = node

    def _on_schemas_failed(self, exc: BaseException) -> None:
        """The schema list could not be loaded (UI thread)."""
        tree = self.query_one("#browser-tree", Tree)
        if not any(isinstance(n.data, dict) for n in tree.root.children):
            tree.clear()
            tree.root.add_leaf("Could not load schemas (R to retry)")
        notify_failure(self, "Failed to load schemas", exc, "browser.schemas")

    def on_tree_node_expanded(self, event: Tree.NodeExpanded[object]) -> None:
        """Handle expansion of a tree node — lazy load children."""
        node = event.node
        data = node.data
        if not isinstance(data, dict):
            return

        if data.get("type") == "schema" and not data.get("loaded"):
            self._load_object_types(node)
        elif data.get("type") == "category" and not data.get("loaded"):
            self._load_objects(node)

    def _load_object_types(self, schema_node: TreeNode[object]) -> None:
        """Load object type categories for a schema node."""
        from mydba_tui.connection import ConnectionResult
        from mydba_tui.services.browser import get_object_counts

        data = schema_node.data
        if not isinstance(data, dict):
            return

        schema_name = data["name"]
        conn_result = getattr(self.app, "db_connection", None)
        if conn_result is None or not isinstance(conn_result, ConnectionResult):
            return

        try:
            with timed("browser.object_counts", _UI_ROLE):
                counts = get_object_counts(conn_result.connection, schema_name)
        except Exception as exc:
            notify_failure(
                self, f"Failed to load objects for {schema_name}", exc, "browser.object_counts"
            )
            return

        data["loaded"] = True

        categories = [
            ("Tables", counts.tables, "tables"),
            ("Views", counts.views, "views"),
            ("Procedures", counts.procedures, "procedures"),
            ("Functions", counts.functions, "functions"),
            ("Events", counts.events, "events"),
            ("Triggers", counts.triggers, "triggers"),
        ]
        for label, count, category in categories:
            cat_node = schema_node.add(
                f"{label} ({count})",
                data={
                    "type": "category",
                    "category": category,
                    "schema": schema_name,
                    "loaded": False,
                },
            )
            cat_node.allow_expand = True

    def _load_objects(self, category_node: TreeNode[object]) -> None:
        """Load individual objects for a category node."""
        from mydba_tui.connection import ConnectionResult
        from mydba_tui.services.browser import get_objects

        data = category_node.data
        if not isinstance(data, dict):
            return

        schema = data["schema"]
        category = data["category"]

        conn_result = getattr(self.app, "db_connection", None)
        if conn_result is None or not isinstance(conn_result, ConnectionResult):
            return

        try:
            with timed("browser.objects", _UI_ROLE) as load:
                objects = get_objects(conn_result.connection, schema, category)
                load.rows = len(objects)
        except Exception as exc:
            notify_failure(self, f"Failed to load {category}", exc, "browser.objects")
            return

        data["loaded"] = True

        for obj_name in objects:
            category_node.add_leaf(
                obj_name,
                data={
                    "type": "object",
                    "category": category,
                    "schema": schema,
                    "name": obj_name,
                },
            )

    def on_tree_node_selected(self, event: Tree.NodeSelected[object]) -> None:
        """Handle selection of a tree node."""
        node = event.node
        data = node.data
        if not isinstance(data, dict):
            return

        if data.get("type") == "schema":
            schema_name = data["name"]
            self._show_placeholder(
                f"[bold cyan]{schema_name}[/bold cyan]\n\n[dim]Expand to browse objects.[/dim]"
            )
        elif data.get("type") == "category":
            schema = data["schema"]
            category = data["category"]
            self._show_placeholder(
                f"[bold cyan]{schema}[/bold cyan] — {category.capitalize()}\n\n"
                f"[dim]Expand to list objects.[/dim]"
            )
        elif data.get("type") == "object":
            schema = data["schema"]
            category = data["category"]
            name = data["name"]
            self._selected_schema = schema
            self._selected_object = name
            self._selected_category = category
            if category == "tables":
                self._show_table_tabs(schema, name)
            elif category == "views":
                self._show_view_tabs(schema, name)
            elif category == "procedures":
                self._show_routine_tabs(schema, name, "PROCEDURE")
            elif category == "functions":
                self._show_routine_tabs(schema, name, "FUNCTION")
            elif category == "triggers":
                self._show_trigger_tabs(schema, name)
            elif category == "events":
                self._show_event_tabs(schema, name)
            else:
                self._show_placeholder(
                    f"[bold cyan]{schema}.{name}[/bold cyan]"
                    f" [dim]({category[:-1]})[/dim]\n\n"
                    f"[dim]Metadata view not available.[/dim]"
                )

    def _load_optional(self, source: str, loader: Any, default: Any) -> tuple[Any, DbError | None]:
        """Run an optional metadata read that may legitimately be denied.

        Access and unavailable errors (for example no SELECT on the mysql grant
        tables) are logged and returned with the default value so the rest of
        the metadata still shows. Anything else, including a lost connection,
        is raised to the caller.
        """
        try:
            with timed(source, _UI_ROLE) as load:
                value = loader()
                try:
                    load.rows = len(value)
                except TypeError:
                    pass
            return value, None
        except Exception as exc:
            err = classify(exc, source)
            if err.category in (ErrorCategory.ACCESS_DENIED, ErrorCategory.UNAVAILABLE):
                log_error(err)
                return default, err
            raise

    def _show_load_error(self, exc: BaseException, source: str) -> None:
        """Show a metadata load failure in the content panel with the reason."""
        err = report_view_error(self, exc, source)
        self._show_placeholder(error_markup(err, reconnect=reconnect_hint(self)))

    def _show_placeholder(self, text: str) -> None:
        """Show simple text in the content panel (no tabs)."""
        content_panel = self.query_one("#content-panel", Vertical)
        content_panel.remove_children()
        content_panel.mount(Static(text))

    def _show_table_tabs(self, schema: str, table: str) -> None:
        """Load all table metadata and show tabbed view."""
        from mydba_tui.connection import ConnectionResult
        from mydba_tui.services.browser import (
            get_index_sizes,
            get_table_columns,
            get_table_fk_incoming,
            get_table_fk_outgoing,
            get_table_grants,
            get_table_indexes,
            get_table_info,
            get_table_partitions,
            get_table_triggers,
        )

        conn_result = getattr(self.app, "db_connection", None)
        if conn_result is None or not isinstance(conn_result, ConnectionResult):
            return

        # Load all metadata at once
        try:
            self._table_info = get_table_info(conn_result.connection, schema, table)
            self._table_columns = get_table_columns(conn_result.connection, schema, table)
            self._table_indexes = get_table_indexes(conn_result.connection, schema, table)
            self._table_index_sizes, _ = self._load_optional(
                "browser.index_sizes",
                lambda: get_index_sizes(conn_result.connection, schema, table),
                {},
            )
            self._table_fk_outgoing = get_table_fk_outgoing(conn_result.connection, schema, table)
            self._table_fk_incoming = get_table_fk_incoming(conn_result.connection, schema, table)
            self._table_triggers = get_table_triggers(conn_result.connection, schema, table)
            self._table_partitions = get_table_partitions(conn_result.connection, schema, table)
            self._table_grants, self._table_grants_error = self._load_optional(
                "browser.table_grants",
                lambda: get_table_grants(conn_result.connection, schema, table),
                [],
            )
        except Exception as exc:
            self._show_load_error(exc, "browser.table_metadata")
            return

        self._load_ddl(conn_result, f"SHOW CREATE TABLE `{schema}`.`{table}`")

        # Show tabs and render the first one
        content_panel = self.query_one("#content-panel", Vertical)
        content_panel.remove_children()
        container = _TableMetadataTabs(schema, table)
        content_panel.mount(container)

        # Render the General tab immediately
        self.call_after_refresh(self._render_general_tab)

    def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        """Render tab content from cached data."""
        log_tab_shown(self, "main_workspace", event.pane.id or "-")
        if not self._selected_schema or not self._selected_object:
            return

        pane_id = event.pane.id

        if pane_id == "tab-general":
            self._render_general_tab()
        elif pane_id == "tab-columns":
            self._render_columns_tab()
        elif pane_id == "tab-indexes":
            self._render_indexes_tab()
        elif pane_id == "tab-fk":
            self._render_fk_tab()
        elif pane_id == "tab-triggers":
            self._render_triggers_tab()
        elif pane_id == "tab-partitions":
            self._render_partitions_tab()
        elif pane_id == "tab-grants":
            self._render_grants_tab()
        elif pane_id == "tab-deps":
            self._render_dependencies_tab()
        elif pane_id == "tab-params":
            self._render_params_tab()
        elif pane_id == "tab-sample":
            self._update_sample_results("[dim]Click a button above to load sample data.[/dim]")
        elif pane_id == "tab-ddl":
            self._render_ddl_tab()

    def _render_general_tab(self) -> None:
        """Render general info from cached data — dispatches by object type."""
        category = self._selected_category
        if category == "tables":
            self._render_table_general()
        elif category == "views":
            self._render_view_general()
        elif category in ("procedures", "functions"):
            self._render_routine_general()
        elif category == "triggers":
            self._render_trigger_general()
        elif category == "events":
            self._render_event_general()

    def _render_table_general(self) -> None:
        """Render general info for a table."""
        from mydba_tui.services.browser import TableInfo

        info = self._table_info
        if not isinstance(info, TableInfo):
            return

        total_size = info.data_size + info.index_size
        frag_pct = f"{(info.data_free / total_size * 100):.1f}%" if total_size > 0 else "0%"

        lines: list[str] = []
        lines.append(f"        [dim]Engine:[/dim] {info.engine}")
        lines.append(f"    [dim]Row Format:[/dim] {info.row_format}")
        lines.append(f"[dim] Rows (approx):[/dim] {info.row_count:,}")
        lines.append(f"[dim]Avg Row Length:[/dim] {info.avg_row_length:,} bytes")
        lines.append(f"     [dim]Data Size:[/dim] {_format_bytes(info.data_size):>10}")
        lines.append(f"    [dim]Index Size:[/dim] {_format_bytes(info.index_size):>10}")
        lines.append(f"    [dim]Total Size:[/dim] {_format_bytes(total_size):>10}")
        lines.append(f"    [dim]Free Space:[/dim] {_format_bytes(info.data_free):>10}")
        lines.append(f" [dim]Fragmentation:[/dim] {frag_pct}")
        lines.append(
            f"[dim]Auto Increment:[/dim] {info.auto_increment:,}"
            if info.auto_increment is not None
            else "[dim]Auto Increment:[/dim]"
        )
        lines.append(f"     [dim]Collation:[/dim] {info.collation}")
        lines.append(f"[dim]Create Options:[/dim] {info.create_options or ''}")
        lines.append(f"       [dim]Created:[/dim] {info.create_time}")
        lines.append(f"       [dim]Updated:[/dim] {info.update_time or ''}")
        lines.append(f"       [dim]Checked:[/dim] {info.check_time or ''}")
        lines.append(f"       [dim]Comment:[/dim] {info.comment or ''}")

        self._update_tab("tab-general", "\n".join(lines))

    def _render_columns_tab(self) -> None:
        """Render columns from cached data."""
        columns = self._table_columns
        if columns is None:
            return

        if not columns:
            self._update_tab("tab-columns", "[dim]No columns found.[/dim]")
            return

        from mydba_tui.services.browser import ColumnInfo

        cols = [c for c in columns if isinstance(c, ColumnInfo)]

        # Dynamic column width for Type
        max_type_len = max(len(col.col_type) for col in cols)
        type_width = max(max_type_len + 2, 15)

        lines: list[str] = []
        lines.append(
            f"[bold]{'#':<4}{'Name':<32}{'Type':<{type_width}}{'Null':<6}{'Key':<5}{'Extra'}[/bold]"
        )
        lines.append(f"{'─' * 4}{'─' * 32}{'─' * type_width}{'─' * 6}{'─' * 5}{'─' * 20}")
        for col in cols:
            nullable = "YES" if col.nullable == "YES" else "NO"
            if col.key == "PRI":
                key_display = "[bold green]PRI[/bold green]"
            elif col.key == "UNI":
                key_display = "[green]UNI[/green]"
            elif col.key == "MUL":
                key_display = "[cyan]MUL[/cyan]"
            else:
                key_display = ""
            lines.append(
                f"{col.position:<4}{col.name:<32}"
                f"[dim]{col.col_type:<{type_width}}[/dim]"
                f"{nullable:<6}{key_display:<5} {col.extra}"
            )

        self._update_tab("tab-columns", "\n".join(lines))

    def _render_indexes_tab(self) -> None:
        """Render indexes from cached data."""
        from mydba_tui.services.browser import IndexInfo, TableInfo

        indexes = self._table_indexes
        info = self._table_info
        index_sizes = self._table_index_sizes

        if indexes is None:
            return
        if not indexes:
            self._update_tab("tab-indexes", "[dim]No indexes.[/dim]")
            return

        idxs = [i for i in indexes if isinstance(i, IndexInfo)]
        row_count = info.row_count if isinstance(info, TableInfo) else 0

        lines: list[str] = []

        # Group by index name, PRIMARY first
        index_names: list[str] = []
        seen: set[str] = set()
        for idx in idxs:
            if idx.name not in seen:
                seen.add(idx.name)
                index_names.append(idx.name)

        index_names.sort(key=lambda n: (0 if n == "PRIMARY" else 1, n))

        for idx_name in index_names:
            idx_entries = [i for i in idxs if i.name == idx_name]
            first = idx_entries[0]

            # Build columns list
            cols_parts = []
            for entry in idx_entries:
                col_display = entry.expression if entry.expression else entry.column
                cols_parts.append(col_display)
            cols_str = ", ".join(cols_parts)

            # Index header
            if idx_name == "PRIMARY":
                prefix = "[bold green]PRIMARY[/bold green]"
            elif first.non_unique == 0:
                prefix = f"[green]UNIQUE[/green] {idx_name}"
            else:
                prefix = idx_name

            vis_flag = " — [dim]INVISIBLE[/dim]" if first.visible == "NO" else ""
            lines.append(f"{prefix} [dim]({first.index_type}){vis_flag}[/dim]")
            lines.append(f"  Columns: [cyan]{cols_str}[/cyan]")

            # Cardinality and selectivity
            last_entry = idx_entries[-1]
            if last_entry.cardinality > 0:
                card_str = f"{last_entry.cardinality:,}"
                if row_count > 0:
                    selectivity = last_entry.cardinality / row_count * 100
                    sel_str = f"{selectivity:.1f}%"
                    if selectivity < 1.0 and idx_name != "PRIMARY":
                        card_str += f" [dim](selectivity: {sel_str})[/dim] [yellow]⚠ low[/yellow]"
                    else:
                        card_str += f" [dim](selectivity: {sel_str})[/dim]"
                lines.append(f"  Cardinality: {card_str}")

            # Index size (from innodb_index_stats)
            if idx_name in index_sizes:
                size_str = _format_bytes(index_sizes[idx_name])
                lines.append(f"  Size: {size_str}")

            if first.comment:
                lines.append(f"  Comment: {first.comment}")

            lines.append("")

        self._update_tab("tab-indexes", "\n".join(lines))

    def _render_fk_tab(self) -> None:
        """Render foreign keys from cached data."""
        from mydba_tui.services.browser import ForeignKeyInfo

        outgoing = self._table_fk_outgoing
        incoming = self._table_fk_incoming
        table = self._selected_object

        if outgoing is None and incoming is None:
            return

        out_fks = [fk for fk in (outgoing or []) if isinstance(fk, ForeignKeyInfo)]
        in_fks = [fk for fk in (incoming or []) if isinstance(fk, ForeignKeyInfo)]

        if not out_fks and not in_fks:
            self._update_tab("tab-fk", "[dim]No foreign keys.[/dim]")
            return

        lines: list[str] = []

        # --- Outgoing: this table's FK constraints ---
        if out_fks:
            lines.append("[bold]References[/bold]\n")

            # Group by constraint name
            constraint_names: list[str] = []
            seen: set[str] = set()
            for fk in out_fks:
                if fk.constraint_name not in seen:
                    seen.add(fk.constraint_name)
                    constraint_names.append(fk.constraint_name)

            for cname in constraint_names:
                entries = [fk for fk in out_fks if fk.constraint_name == cname]
                first = entries[0]

                # Arrow line: col1, col2 → target(col1, col2)
                src_cols = ", ".join(e.column for e in entries)
                ref_cols = ", ".join(e.referenced_column for e in entries)
                lines.append(
                    f"[cyan]{src_cols}[/cyan] → [cyan]{first.referenced_table}[/cyan]({ref_cols})"
                )

                # DDL-style breakdown (dimmed)
                fk_cols = ", ".join(f"`{e.column}`" for e in entries)
                ref_cols_q = ", ".join(f"`{e.referenced_column}`" for e in entries)
                lines.append(f"  [dim]CONSTRAINT `{cname}`[/dim]")
                lines.append(f"    [dim]FOREIGN KEY ({fk_cols})[/dim]")
                lines.append(f"    [dim]REFERENCES `{first.referenced_table}` ({ref_cols_q})[/dim]")
                lines.append(
                    f"    [dim]ON DELETE {first.delete_rule} ON UPDATE {first.update_rule}[/dim]"
                )
                lines.append("")

        # --- Incoming: other tables referencing this table ---
        if in_fks:
            if out_fks:
                lines.append("")
            lines.append("[bold]Referenced By[/bold]\n")

            # Group by constraint name
            constraint_names = []
            seen = set()
            for fk in in_fks:
                if fk.constraint_name not in seen:
                    seen.add(fk.constraint_name)
                    constraint_names.append(fk.constraint_name)

            for cname in constraint_names:
                entries = [fk for fk in in_fks if fk.constraint_name == cname]
                first = entries[0]

                # Arrow line: source_table(col1, col2) → this_col1, this_col2
                src_cols = ", ".join(e.column for e in entries)
                ref_cols = ", ".join(e.referenced_column for e in entries)
                lines.append(
                    f"[cyan]{first.source_table}[/cyan]({src_cols}) → [cyan]{ref_cols}[/cyan]"
                )

                # DDL-style breakdown (dimmed)
                fk_cols = ", ".join(f"`{e.column}`" for e in entries)
                ref_cols_q = ", ".join(f"`{e.referenced_column}`" for e in entries)
                lines.append(f"  [dim]CONSTRAINT `{cname}`[/dim]")
                lines.append(f"    [dim]FOREIGN KEY ({fk_cols})[/dim]")
                lines.append(f"    [dim]REFERENCES `{table}` ({ref_cols_q})[/dim]")
                lines.append(
                    f"    [dim]ON DELETE {first.delete_rule} ON UPDATE {first.update_rule}[/dim]"
                )
                lines.append("")

        self._update_tab("tab-fk", "\n".join(lines))

    def _render_triggers_tab(self) -> None:
        """Render triggers from cached data with syntax-highlighted bodies."""
        from mydba_tui.services.browser import TriggerInfo
        from mydba_tui.ui.mysql_highlight import highlight_mysql

        triggers = self._table_triggers

        if triggers is None:
            return
        if not triggers:
            self._update_tab("tab-triggers", "[dim]No triggers.[/dim]")
            return

        trigs = [t for t in triggers if isinstance(t, TriggerInfo)]

        try:
            pane = self.query_one("#tab-triggers", TabPane)
            pane.remove_children()

            for i, trg in enumerate(trigs):
                if i > 0:
                    pane.mount(Static("[dim]─────────────────────────────────────────[/dim]\n"))

                # Header with markup
                header = (
                    f"[bold cyan]{trg.name}[/bold cyan]"
                    f" [dim]({trg.timing} {trg.event})[/dim]\n"
                    f"  [dim]Definer:[/dim] {trg.definer}\n"
                    f"  [dim]Created:[/dim] {trg.created}\n"
                )
                pane.mount(Static(header))

                # Body with SQL highlighting
                if trg.body:
                    highlighted = highlight_mysql(trg.body)
                    pane.mount(Static(highlighted, classes="tab-content"))
        except Exception:
            pass

    def _render_partitions_tab(self) -> None:
        """Render partitions from cached data."""
        from mydba_tui.services.browser import PartitionInfo

        partitions = self._table_partitions

        if partitions is None:
            return
        if not partitions:
            self._update_tab("tab-partitions", "[dim]Table is not partitioned.[/dim]")
            return

        parts = [p for p in partitions if isinstance(p, PartitionInfo)]
        if not parts:
            self._update_tab("tab-partitions", "[dim]Table is not partitioned.[/dim]")
            return

        lines: list[str] = []

        # Method and expression (table-level, same for all partitions)
        first = parts[0]
        lines.append(f"    [dim]Method:[/dim] {first.method}")
        lines.append(f"[dim]Expression:[/dim] {first.expression}")
        lines.append("")

        # Dynamic column widths
        max_name = max(len(p.name) for p in parts)
        name_w = max(max_name + 2, 10)
        max_desc = max(len(p.description) for p in parts)
        desc_w = max(max_desc + 2, 13)

        # Table header
        hdr = (
            f"{'#':<4}{'Name':<{name_w}}{'Description':<{desc_w}}"
            f"{'Rows':>10}  {'Data Size':>10}  {'Index Size':>10}  {'Total':>10}"
        )
        lines.append(f"[bold]{hdr}[/bold]")
        sep = (
            f"{'─' * 3} {'─' * (name_w - 1)} {'─' * (desc_w - 1)}"
            f" {'─' * 10}  {'─' * 10}  {'─' * 10}  {'─' * 10}"
        )
        lines.append(sep)

        # Rows
        for p in parts:
            total = p.data_size + p.index_size
            lines.append(
                f"{p.ordinal:<4}{p.name:<{name_w}}{p.description:<{desc_w}}"
                f"{p.row_count:>10,}  {_format_bytes(p.data_size):>10}"
                f"  {_format_bytes(p.index_size):>10}  {_format_bytes(total):>10}"
            )

        self._update_tab("tab-partitions", "\n".join(lines))

    def _render_grants_tab(self) -> None:
        """Render table grants from cached data."""
        from mydba_tui.services.browser import GrantInfo

        if self._table_grants_error is not None:
            self._update_tab(
                "tab-grants", error_markup(self._table_grants_error, reconnect=reconnect_hint(self))
            )
            return
        grants = self._table_grants
        if grants is None:
            return
        if not grants:
            self._update_tab("tab-grants", "[dim]No grants.[/dim]")
            return

        grs = [g for g in grants if isinstance(g, GrantInfo)]
        if not grs:
            self._update_tab("tab-grants", "[dim]No grants.[/dim]")
            return

        lines: list[str] = []

        # Dynamic column widths
        max_user_len = max(len(f"{g.user}@{g.host}") for g in grs)
        user_w = max(max_user_len + 2, 20)
        level_w = 8  # "GLOBAL" is longest at 6 + padding

        # Header
        lines.append(f"[bold]{'User':<{user_w}}{'Level':<{level_w}}Privileges[/bold]")
        lines.append(f"{'─' * (user_w - 1)} {'─' * (level_w - 1)} {'─' * 40}")

        # Rows
        for g in grs:
            user_display = f"{g.user}@{g.host}"
            level = g.grant_level
            privs = g.privileges.upper() if g.privileges else ""
            lines.append(f"{user_display:<{user_w}}[dim]{level:<{level_w}}[/dim]{privs}")

        self._update_tab("tab-grants", "\n".join(lines))

    def _render_dependencies_tab(self) -> None:
        """Render dependencies from the cached dependency graph."""
        from mydba_tui.services.dependencies import (
            DependencyGraph,
            ObjectRef,
            ObjectType,
        )

        graph = self._dep_graph
        schema = self._selected_schema
        table = self._selected_object

        if not schema or not table:
            return

        if not isinstance(graph, DependencyGraph):
            if self._dep_state == "building":
                text = "[dim]The dependency graph is being built ...\nIt will appear here.[/dim]"
            elif self._dep_state == "error" and self._dep_error is not None:
                text = (
                    error_markup(self._dep_error)
                    + "\n\n[dim]Press R to build the dependency graph again.[/dim]"
                )
            else:
                text = "[dim]Dependency graph not built yet.\n\nUse Refresh (r) to build it.[/dim]"
            self._update_tab("tab-deps", text)
            return

        # Find this object in the graph
        current_ref: ObjectRef | None = None
        category = self._selected_category
        # Map category to possible ObjectTypes
        type_candidates = {
            "tables": [ObjectType.TABLE],
            "views": [ObjectType.VIEW],
            "procedures": [ObjectType.PROCEDURE],
            "functions": [ObjectType.FUNCTION],
            "triggers": [ObjectType.TRIGGER],
            "events": [ObjectType.EVENT],
        }.get(category, [ObjectType.TABLE, ObjectType.VIEW])

        for otype in type_candidates:
            key = f"{otype.value}:{schema}.{table}"
            if key in graph.objects:
                current_ref = graph.objects[key]
                break

        lines: list[str] = []

        # --- Section 1: Objects that this object depends on (forward) ---
        depends_on: list[ObjectRef] = []
        if current_ref:
            depends_on = graph.get_dependencies(current_ref)

        if depends_on:
            lines.append(
                f"[bold][yellow]{schema}[/yellow].[cyan]{table}[/cyan] depends on:[/bold]\n"
            )

            # Group by type
            fwd_by_type: dict[str, list[tuple[str, str, str]]] = {}
            for dep in depends_on:
                type_label = dep.obj_type.value
                if type_label not in fwd_by_type:
                    fwd_by_type[type_label] = []
                label = ""
                if current_ref:
                    label = graph.get_edge_label(current_ref, dep)
                entry = (dep.schema, dep.name, label)
                if entry not in fwd_by_type[type_label]:
                    fwd_by_type[type_label].append(entry)

            type_order = ["TABLE", "VIEW", "PROCEDURE", "FUNCTION", "TRIGGER", "EVENT"]
            for type_label in sorted(
                fwd_by_type.keys(),
                key=lambda t: type_order.index(t) if t in type_order else 99,
            ):
                entries = sorted(fwd_by_type[type_label])
                lines.append(f"  [bold]{type_label}[/bold] ({len(entries)})")
                for dep_schema, dep_name, label in entries:
                    line = f"    [yellow]{dep_schema}[/yellow].[cyan]{dep_name}[/cyan]"
                    if label:
                        line += f" [dim]({label})[/dim]"
                    lines.append(line)
                lines.append("")

        # --- Section 2: Objects depending on this object (reverse) ---
        dependents = graph.get_dependents_by_name(schema, table)

        if dependents:
            if depends_on:
                lines.append("")
            lines.append(
                f"[bold]Objects depending on "
                f"[yellow]{schema}[/yellow].[cyan]{table}[/cyan]:[/bold]\n"
            )

            rev_by_type: dict[str, list[tuple[str, str, str]]] = {}
            for dep in dependents:
                type_label = dep.obj_type.value
                if type_label not in rev_by_type:
                    rev_by_type[type_label] = []
                label = ""
                if current_ref:
                    label = graph.get_edge_label(dep, current_ref)
                entry = (dep.schema, dep.name, label)
                if entry not in rev_by_type[type_label]:
                    rev_by_type[type_label].append(entry)

            type_order = ["VIEW", "PROCEDURE", "FUNCTION", "TRIGGER", "EVENT", "TABLE"]
            for type_label in sorted(
                rev_by_type.keys(),
                key=lambda t: type_order.index(t) if t in type_order else 99,
            ):
                entries = sorted(rev_by_type[type_label])
                lines.append(f"  [bold]{type_label}[/bold] ({len(entries)})")
                for dep_schema, dep_name, label in entries:
                    line = f"    [yellow]{dep_schema}[/yellow].[cyan]{dep_name}[/cyan]"
                    if label:
                        line += f" [dim]({label})[/dim]"
                    lines.append(line)
                lines.append("")

        if not depends_on and not dependents:
            self._update_tab(
                "tab-deps",
                f"[dim]No dependencies found for [/dim]"
                f"[yellow]{schema}[/yellow].[cyan]{table}[/cyan]",
            )
            return

        self._update_tab("tab-deps", "\n".join(lines))

    def _render_ddl_tab(self) -> None:
        """Render DDL from cached data with MySQL syntax highlighting."""
        if self._table_ddl_error is not None:
            self._update_tab(
                "tab-ddl", error_markup(self._table_ddl_error, reconnect=reconnect_hint(self))
            )
            return
        ddl = self._table_ddl
        if not ddl:
            self._update_tab("tab-ddl", "[dim]No DDL available.[/dim]")
            return
        self._update_tab_sql("tab-ddl", ddl)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle sample data button clicks."""
        if event.button.id not in ("btn-sample-first", "btn-sample-last"):
            return

        from mydba_tui.connection import ConnectionResult
        from mydba_tui.services.browser import ColumnInfo, get_sample_data

        conn_result = getattr(self.app, "db_connection", None)
        if conn_result is None or not isinstance(conn_result, ConnectionResult):
            return

        schema = self._selected_schema
        table = self._selected_object
        if not schema or not table:
            return

        # Get cached column metadata for smart SQL generation
        columns = [c for c in (self._table_columns or []) if isinstance(c, ColumnInfo)]

        order = "ASC" if event.button.id == "btn-sample-first" else "DESC"

        try:
            col_names, rows = get_sample_data(
                conn_result.connection,
                schema,
                table,
                columns=columns,
                order=order,
                limit=5,
            )
        except Exception as exc:
            err = report_view_error(self, exc, "browser.sample_data")
            self._update_sample_results(error_markup(err, reconnect=reconnect_hint(self)))
            return

        if not rows:
            self._update_sample_results("[dim]No rows returned.[/dim]")
            return

        # Build colored vertical \G-style output
        from rich.style import Style
        from rich.text import Text

        label = "First" if order == "ASC" else "Last"
        max_name_len = max(len(name) for name in col_names)

        _s_null = Style(color="#666666", italic=True)
        _s_binary = Style(color="#c586c0")
        _s_number = Style(color="#b5cea8")
        _s_date = Style(color="#4ec9b0")
        _s_string = Style(color="#ce9178")
        _s_border = Style(color="#555555")
        _s_header = Style(bold=True)

        text = Text()
        text.append(f"{label} {len(rows)} rows:\n\n", style=Style(dim=True))

        for row_num, row in enumerate(rows, 1):
            text.append(
                f"{'*' * 27} {row_num}. row {'*' * 27}\n",
                style=_s_border,
            )
            for i, val in enumerate(row):
                name = col_names[i]
                text.append(f"{name:>{max_name_len}}: ", style=_s_header)
                if val == "NULL":
                    text.append("NULL\n", style=_s_null)
                elif val == "<binary>":
                    text.append("<binary>\n", style=_s_binary)
                elif val.startswith("0x"):
                    text.append(val + "\n", style=_s_binary)
                elif _is_numeric_string(val):
                    text.append(val + "\n", style=_s_number)
                elif _is_date_string(val):
                    text.append(val + "\n", style=_s_date)
                else:
                    text.append(val + "\n", style=_s_string)
            text.append("\n")

        self._update_sample_results_rich(text)

    def _update_sample_results(self, content: str) -> None:
        """Update the sample data results area with markup string."""
        try:
            results = self.query_one("#sample-results", Static)
            results.update(content)
        except Exception:
            pass

    def _update_sample_results_rich(self, content: Any) -> None:
        """Update the sample data results area with Rich Text object."""
        try:
            results = self.query_one("#sample-results", Static)
            results.update(content)
        except Exception:
            pass

    def _update_tab(self, tab_id: str, content: str) -> None:
        """Update the content of a tab pane by ID."""
        try:
            pane = self.query_one(f"#{tab_id}", TabPane)
            pane.remove_children()
            scroll = VerticalScroll(Static(content, classes="tab-content"))
            scroll.styles.height = "100%"
            pane.mount(scroll)
        except Exception:
            pass

    def _update_tab_sql(self, tab_id: str, sql_content: str) -> None:
        """Update a tab pane with syntax-highlighted SQL using custom highlighter."""
        from mydba_tui.ui.mysql_highlight import highlight_mysql

        try:
            pane = self.query_one(f"#{tab_id}", TabPane)
            pane.remove_children()
            highlighted = highlight_mysql(sql_content)
            widget = Static(highlighted, classes="tab-content")
            widget.styles.overflow_x = "auto"
            scroll = VerticalScroll(widget)
            scroll.styles.height = "100%"
            pane.mount(scroll)
        except Exception:
            pass

    def _update_tab_plain_sql(self, tab_id: str, sql_content: str) -> None:
        """Update a tab with SQL in a TextArea (no highlighting, but selectable)."""
        from mydba_tui.ui.sql_theme import SQL_THEME, SQL_THEME_NAME

        try:
            pane = self.query_one(f"#{tab_id}", TabPane)
            pane.remove_children()
            editor = TextArea(
                sql_content,
                read_only=True,
                show_line_numbers=True,
                soft_wrap=False,
            )
            editor.register_theme(SQL_THEME)
            editor.theme = SQL_THEME_NAME
            editor.styles.height = "100%"
            pane.mount(editor)
        except Exception:
            pass

    def _update_tab_with_body(self, tab_id: str, metadata: str, body: str) -> None:
        """Update a tab with metadata (Rich markup) + SQL body (highlighted)."""
        from mydba_tui.ui.mysql_highlight import highlight_mysql

        try:
            pane = self.query_one(f"#{tab_id}", TabPane)
            pane.remove_children()

            # Metadata section
            pane.mount(Static(metadata, classes="tab-content"))

            # SQL body section (custom MySQL highlighter)
            if body.strip():
                highlighted = highlight_mysql(body)
                body_widget = Static(highlighted, classes="tab-content")
                body_widget.styles.overflow_x = "auto"
                pane.mount(body_widget)
        except Exception:
            pass

    def action_switch_focus(self) -> None:
        """Switch focus between browser tree and content panel."""
        self._focus_on_tree = not self._focus_on_tree
        if self._focus_on_tree:
            self.query_one("#browser-tree", Tree).focus()
        else:
            try:
                tabs = self.query_one("#metadata-tabs", TabbedContent)
                tabs.focus()
            except Exception:
                pass

    def action_open_profiles(self) -> None:
        """Navigate to Connection Profiles."""
        self.app.push_screen("profiles")

    def action_open_workspace(self) -> None:
        """Navigate to SQL Workspace."""
        self.app.push_screen("workspace")

    def action_open_administration(self) -> None:
        """Navigate to the Administration Process List."""
        self.app.push_screen("administration")

    def action_open_monitoring(self) -> None:
        """Navigate to the Monitoring dashboard."""
        self.app.push_screen("monitoring")

    def action_reconnect(self) -> None:
        """Reconnect to the current profile and reload the browser."""
        self.app.reconnect()  # type: ignore[attr-defined]

    def reload_after_reconnect(self) -> None:
        """Bring the browser up to date after a (re)connect or a restored connection.

        A new connection set reloads the tree and rebuilds the graph (once, even if
        the screen was also resumed); a restored connection of the same set only
        merges the schema list.
        """
        self._refresh_on_show()

    def action_refresh(self) -> None:
        """Reload the schema list and rebuild the dependency graph (in the background)."""
        epoch = self._connection_set()
        if epoch is None:
            self.notify("Not connected to a database.", severity="warning")
            return
        self._full_reload(epoch)
        self._start_graph_build(manual=True)

    def _start_graph_build(self, *, manual: bool) -> None:
        """Build the dependency graph on a worker over the Monitoring connection.

        At connect it is built in the background and only when a Monitoring
        connection exists. ``R`` also falls back to the UI connection (the UI
        answers "connection busy" to its own queries while the build holds it).
        """
        from mydba_tui.services.dependencies import build_dependency_graph

        epoch = self._connection_set()
        self._graph_epoch = epoch
        self._dep_graph = None
        self._dep_error = None
        started = self._graph_load.start(
            build_dependency_graph,
            lambda graph: self._on_graph_built(graph, epoch, manual),
            lambda exc: self._on_graph_failed(exc, epoch),
            rows=lambda graph: len(graph.objects),
            fallback_ui_connection=manual,
        )
        if started:
            self._dep_state = "building"
            if manual:
                self.notify("Building dependency graph...", severity="information")
        else:
            self._dep_state = "idle"
            logging.getLogger("mydba.load").debug("Graph build skipped: no background connection")
        self._render_dependencies_if_shown()

    def _on_graph_built(self, graph: Any, epoch: object | None, manual: bool) -> None:
        """The graph is ready (UI thread)."""
        if epoch is not self._connection_set():
            return  # built for a connection that is gone
        self._dep_graph = graph
        self._dep_state = "ready"
        if manual:
            dep_count = sum(len(v) for v in graph.forward.values())
            self.notify(
                f"Dependency graph built: {len(graph.objects)} objects, {dep_count} dependencies.",
                severity="information",
            )
        self._render_dependencies_if_shown()

    def _on_graph_failed(self, exc: BaseException, epoch: object | None) -> None:
        """The graph build failed (UI thread); the rest of the browser keeps working."""
        if epoch is not self._connection_set():
            return
        self._dep_state = "error"
        self._dep_error = classify(exc, "browser.dependencies")
        notify_failure(self, "Failed to build dependency graph", exc, "browser.dependencies")
        self._render_dependencies_if_shown()

    def _render_dependencies_if_shown(self) -> None:
        """Redraw the Dependencies tab (when an object with that tab is selected)."""
        if self._selected_schema and self._selected_object:
            self._render_dependencies_tab()

    # --- View metadata loading and rendering ---

    def _show_view_tabs(self, schema: str, name: str) -> None:
        """Load view metadata and show tabbed view."""
        from mydba_tui.connection import ConnectionResult
        from mydba_tui.services.browser import get_table_columns, get_view_info

        conn_result = getattr(self.app, "db_connection", None)
        if conn_result is None or not isinstance(conn_result, ConnectionResult):
            return

        try:
            self._table_info = get_view_info(conn_result.connection, schema, name)
            self._table_columns = get_table_columns(conn_result.connection, schema, name)
        except Exception as exc:
            self._show_load_error(exc, "browser.metadata")
            return

        self._load_ddl(conn_result, f"SHOW CREATE VIEW `{schema}`.`{name}`", col=1)

        content_panel = self.query_one("#content-panel", Vertical)
        content_panel.remove_children()
        content_panel.mount(_ViewMetadataTabs(schema, name))
        self.call_after_refresh(self._render_general_tab)

    def _render_view_general(self) -> None:
        """Render general info for a view."""
        from mydba_tui.services.browser import ViewInfo

        info = self._table_info
        if not isinstance(info, ViewInfo):
            return

        lines: list[str] = []
        lines.append(f"       [dim]Definer:[/dim] {info.definer}")
        lines.append(f"      [dim]Security:[/dim] {info.security_type}")
        lines.append(f"    [dim]Updatable:[/dim] {info.is_updatable}")
        lines.append(f" [dim]Check Option:[/dim] {info.check_option}")
        lines.append(f"       [dim]Charset:[/dim] {info.charset}")
        lines.append(f"     [dim]Collation:[/dim] {info.collation}")

        if info.definition:
            self._update_tab_with_body("tab-general", "\n".join(lines), info.definition)
        else:
            self._update_tab("tab-general", "\n".join(lines))

    # --- Routine (Procedure/Function) metadata loading and rendering ---

    def _show_routine_tabs(self, schema: str, name: str, routine_type: str) -> None:
        """Load routine metadata and show tabbed view."""
        from mydba_tui.connection import ConnectionResult
        from mydba_tui.services.browser import get_routine_info, get_routine_params

        conn_result = getattr(self.app, "db_connection", None)
        if conn_result is None or not isinstance(conn_result, ConnectionResult):
            return

        try:
            self._table_info = get_routine_info(conn_result.connection, schema, name, routine_type)
            self._table_columns = get_routine_params(
                conn_result.connection, schema, name, routine_type
            )
        except Exception as exc:
            self._show_load_error(exc, "browser.metadata")
            return

        ddl_cmd = "PROCEDURE" if routine_type == "PROCEDURE" else "FUNCTION"
        self._load_ddl(conn_result, f"SHOW CREATE {ddl_cmd} `{schema}`.`{name}`", col=2)

        content_panel = self.query_one("#content-panel", Vertical)
        content_panel.remove_children()
        content_panel.mount(_RoutineMetadataTabs(schema, name, routine_type))
        self.call_after_refresh(self._render_general_tab)

    def _render_routine_general(self) -> None:
        """Render general info for a procedure or function."""
        from mydba_tui.services.browser import RoutineInfo

        info = self._table_info
        if not isinstance(info, RoutineInfo):
            return

        lines: list[str] = []
        lines.append(f"          [dim]Type:[/dim] {info.routine_type}")
        if info.return_type:
            lines.append(f"       [dim]Returns:[/dim] {info.return_type}")
        lines.append(f"       [dim]Definer:[/dim] {info.definer}")
        lines.append(f"      [dim]Security:[/dim] {info.security_type}")
        lines.append(f" [dim]Deterministic:[/dim] {info.is_deterministic}")
        lines.append(f"   [dim]Data Access:[/dim] {info.data_access}")
        lines.append(f"       [dim]Created:[/dim] {info.created}")
        lines.append(f"      [dim]Modified:[/dim] {info.last_altered}")
        if info.comment:
            lines.append(f"       [dim]Comment:[/dim] {info.comment}")

        if info.definition:
            self._update_tab_with_body("tab-general", "\n".join(lines), info.definition)
        else:
            self._update_tab("tab-general", "\n".join(lines))

    def _render_params_tab(self) -> None:
        """Render parameters for a procedure or function."""
        from mydba_tui.services.browser import RoutineParam

        params = self._table_columns
        if params is None:
            return

        if not params:
            self._update_tab("tab-params", "[dim]No parameters.[/dim]")
            return

        prms = [p for p in params if isinstance(p, RoutineParam)]
        if not prms:
            self._update_tab("tab-params", "[dim]No parameters.[/dim]")
            return

        # Filter out ordinal 0 (function return type, not a real param)
        prms = [p for p in prms if p.ordinal > 0]
        if not prms:
            self._update_tab("tab-params", "[dim]No parameters.[/dim]")
            return

        max_name = max(len(p.name) for p in prms)
        name_w = max(max_name + 2, 15)
        max_type = max(len(p.data_type) for p in prms)
        type_w = max(max_type + 2, 15)

        lines: list[str] = []
        lines.append(f"[bold]{'#':<4}{'Mode':<8}{'Name':<{name_w}}{'Type':<{type_w}}[/bold]")
        lines.append(f"{'─' * 3} {'─' * 6} {'─' * (name_w - 1)} {'─' * (type_w - 1)}")

        for p in prms:
            mode = p.mode or ""
            lines.append(f"{p.ordinal:<4}{mode:<8}{p.name:<{name_w}}[dim]{p.data_type}[/dim]")

        self._update_tab("tab-params", "\n".join(lines))

    # --- Trigger metadata loading and rendering ---

    def _show_trigger_tabs(self, schema: str, name: str) -> None:
        """Load trigger metadata and show tabbed view."""
        from mydba_tui.connection import ConnectionResult
        from mydba_tui.services.browser import get_trigger_detail

        conn_result = getattr(self.app, "db_connection", None)
        if conn_result is None or not isinstance(conn_result, ConnectionResult):
            return

        try:
            self._table_info = get_trigger_detail(conn_result.connection, schema, name)
        except Exception as exc:
            self._show_load_error(exc, "browser.metadata")
            return

        self._load_ddl(conn_result, f"SHOW CREATE TRIGGER `{schema}`.`{name}`", col=2)

        content_panel = self.query_one("#content-panel", Vertical)
        content_panel.remove_children()
        content_panel.mount(_TriggerMetadataTabs(schema, name))
        self.call_after_refresh(self._render_general_tab)

    def _render_trigger_general(self) -> None:
        """Render general info for a trigger."""
        from mydba_tui.services.browser import TriggerDetailInfo

        info = self._table_info
        if not isinstance(info, TriggerDetailInfo):
            return

        lines: list[str] = []
        lines.append(f"         [dim]Event:[/dim] {info.event}")
        lines.append(f"        [dim]Timing:[/dim] {info.timing}")
        lines.append(f"         [dim]Table:[/dim] {info.table_schema}.{info.table_name}")
        lines.append(f"  [dim]Action Order:[/dim] {info.action_order}")
        lines.append(f"       [dim]Definer:[/dim] {info.definer}")
        lines.append(f"       [dim]Created:[/dim] {info.created}")

        if info.body:
            self._update_tab_with_body("tab-general", "\n".join(lines), info.body)
        else:
            self._update_tab("tab-general", "\n".join(lines))

    # --- Event metadata loading and rendering ---

    def _show_event_tabs(self, schema: str, name: str) -> None:
        """Load event metadata and show tabbed view."""
        from mydba_tui.connection import ConnectionResult
        from mydba_tui.services.browser import get_event_info

        conn_result = getattr(self.app, "db_connection", None)
        if conn_result is None or not isinstance(conn_result, ConnectionResult):
            return

        try:
            self._table_info = get_event_info(conn_result.connection, schema, name)
        except Exception as exc:
            self._show_load_error(exc, "browser.metadata")
            return

        self._load_ddl(conn_result, f"SHOW CREATE EVENT `{schema}`.`{name}`", col=3)

        content_panel = self.query_one("#content-panel", Vertical)
        content_panel.remove_children()
        content_panel.mount(_EventMetadataTabs(schema, name))
        self.call_after_refresh(self._render_general_tab)

    def _render_event_general(self) -> None:
        """Render general info for an event."""
        from mydba_tui.services.browser import EventInfo

        info = self._table_info
        if not isinstance(info, EventInfo):
            return

        lines: list[str] = []
        lines.append(f"          [dim]Type:[/dim] {info.event_type}")
        lines.append(f"       [dim]Definer:[/dim] {info.definer}")
        lines.append(f"        [dim]Status:[/dim] {info.status}")
        if info.event_type == "ONE TIME":
            lines.append(f"    [dim]Execute At:[/dim] {info.execute_at}")
        else:
            interval = f"EVERY {info.interval_value} {info.interval_field}"
            lines.append(f"      [dim]Schedule:[/dim] {interval}")
            if info.starts:
                lines.append(f"        [dim]Starts:[/dim] {info.starts}")
            if info.ends:
                lines.append(f"          [dim]Ends:[/dim] {info.ends}")
        lines.append(f" [dim]On Completion:[/dim] {info.on_completion}")
        lines.append(f"       [dim]Created:[/dim] {info.created}")
        lines.append(f"      [dim]Modified:[/dim] {info.last_altered}")
        if info.comment:
            lines.append(f"       [dim]Comment:[/dim] {info.comment}")

        if info.definition:
            self._update_tab_with_body("tab-general", "\n".join(lines), info.definition)
        else:
            self._update_tab("tab-general", "\n".join(lines))

    # --- Shared DDL loader ---

    def _load_ddl(self, conn_result: Any, sql: str, col: int = 1) -> None:
        """Load DDL via SHOW CREATE and store in self._table_ddl.

        Args:
            conn_result: Connection result with .connection attribute.
            sql: The SHOW CREATE ... SQL statement.
            col: Column index (0-based) containing the DDL text.
        """
        import time

        from mydba_tui.logging import log_sql
        from mydba_tui.services.sql_loader import tag_sql

        sql = tag_sql(sql)
        start = time.perf_counter()
        try:
            with timed("browser.ddl", _UI_ROLE) as load:
                cursor = conn_result.connection.cursor(buffered=True)
                cursor.execute(sql)
                row = cursor.fetchone()
                cursor.close()
                load.rows = 1 if row else 0
            duration = time.perf_counter() - start
            log_sql(sql, duration, "browser.ddl")
            self._table_ddl_error = None
            if row and len(row) > col and row[col]:
                self._table_ddl = str(row[col])
            else:
                self._table_ddl = ""
        except Exception as exc:
            self._table_ddl = ""
            self._table_ddl_error = report_view_error(self, exc, "browser.ddl")

    def action_quit(self) -> None:
        """Exit the application."""
        self.app.exit()


class _TableMetadataTabs(Vertical):
    """Widget containing the tabbed metadata view for a table."""

    def __init__(self, schema: str, table: str) -> None:
        super().__init__()
        self._schema = schema
        self._table = table
        self.styles.height = "1fr"

    def compose(self) -> ComposeResult:
        yield Static(
            f"[yellow]{self._schema}[/yellow]"
            f".[bold cyan]{self._table}[/bold cyan] [dim](table)[/dim]",
            id="object-header",
        )
        with TabbedContent(id="metadata-tabs"):
            with TabPane("General", id="tab-general"):
                yield Static("Loading...", classes="tab-content")
            with TabPane("Columns", id="tab-columns"):
                yield Static("", classes="tab-content")
            with TabPane("Indexes", id="tab-indexes"):
                yield Static("", classes="tab-content")
            with TabPane("Partitions", id="tab-partitions"):
                yield Static("", classes="tab-content")
            with TabPane("Foreign Keys", id="tab-fk"):
                yield Static("", classes="tab-content")
            with TabPane("Triggers", id="tab-triggers"):
                yield Static("", classes="tab-content")
            with TabPane("Grants", id="tab-grants"):
                yield Static("", classes="tab-content")
            with TabPane("Dependencies", id="tab-deps"):
                yield Static("", classes="tab-content")
            with TabPane("DDL", id="tab-ddl"):
                yield Static("", classes="tab-content")
            with TabPane("Sample Data", id="tab-sample"):
                yield Horizontal(
                    Button("First 5 rows", id="btn-sample-first", variant="primary"),
                    Button("Last 5 rows", id="btn-sample-last", variant="primary"),
                    classes="sample-buttons",
                )
                with VerticalScroll(id="sample-scroll"):
                    yield Static("", id="sample-results", classes="tab-content")


class _ViewMetadataTabs(Vertical):
    """Widget containing the tabbed metadata view for a view."""

    def __init__(self, schema: str, name: str) -> None:
        super().__init__()
        self._schema = schema
        self._name = name
        self.styles.height = "1fr"

    def compose(self) -> ComposeResult:
        yield Static(
            f"[yellow]{self._schema}[/yellow]"
            f".[bold cyan]{self._name}[/bold cyan] [dim](view)[/dim]",
            id="object-header",
        )
        with TabbedContent(id="metadata-tabs"):
            with TabPane("General", id="tab-general"):
                yield Static("Loading...", classes="tab-content")
            with TabPane("Columns", id="tab-columns"):
                yield Static("", classes="tab-content")
            with TabPane("Dependencies", id="tab-deps"):
                yield Static("", classes="tab-content")
            with TabPane("DDL", id="tab-ddl"):
                yield Static("", classes="tab-content")


class _RoutineMetadataTabs(Vertical):
    """Widget containing the tabbed metadata view for a procedure or function."""

    def __init__(self, schema: str, name: str, routine_type: str) -> None:
        super().__init__()
        self._schema = schema
        self._name = name
        self._routine_type = routine_type
        self.styles.height = "1fr"

    def compose(self) -> ComposeResult:
        label = self._routine_type.lower()
        yield Static(
            f"[yellow]{self._schema}[/yellow].[bold cyan]{self._name}[/bold cyan]"
            f" [dim]({label})[/dim]",
            id="object-header",
        )
        with TabbedContent(id="metadata-tabs"):
            with TabPane("General", id="tab-general"):
                yield Static("Loading...", classes="tab-content")
            with TabPane("Parameters", id="tab-params"):
                yield Static("", classes="tab-content")
            with TabPane("Dependencies", id="tab-deps"):
                yield Static("", classes="tab-content")
            with TabPane("DDL", id="tab-ddl"):
                yield Static("", classes="tab-content")


class _TriggerMetadataTabs(Vertical):
    """Widget containing the tabbed metadata view for a trigger."""

    def __init__(self, schema: str, name: str) -> None:
        super().__init__()
        self._schema = schema
        self._name = name
        self.styles.height = "1fr"

    def compose(self) -> ComposeResult:
        yield Static(
            f"[yellow]{self._schema}[/yellow].[bold cyan]{self._name}[/bold cyan]"
            f" [dim](trigger)[/dim]",
            id="object-header",
        )
        with TabbedContent(id="metadata-tabs"):
            with TabPane("General", id="tab-general"):
                yield Static("Loading...", classes="tab-content")
            with TabPane("Dependencies", id="tab-deps"):
                yield Static("", classes="tab-content")
            with TabPane("DDL", id="tab-ddl"):
                yield Static("", classes="tab-content")


class _EventMetadataTabs(Vertical):
    """Widget containing the tabbed metadata view for an event."""

    def __init__(self, schema: str, name: str) -> None:
        super().__init__()
        self._schema = schema
        self._name = name
        self.styles.height = "1fr"

    def compose(self) -> ComposeResult:
        yield Static(
            f"[yellow]{self._schema}[/yellow].[bold cyan]{self._name}[/bold cyan]"
            f" [dim](event)[/dim]",
            id="object-header",
        )
        with TabbedContent(id="metadata-tabs"):
            with TabPane("General", id="tab-general"):
                yield Static("Loading...", classes="tab-content")
            with TabPane("Dependencies", id="tab-deps"):
                yield Static("", classes="tab-content")
            with TabPane("DDL", id="tab-ddl"):
                yield Static("", classes="tab-content")


def _format_bytes(size: int) -> str:
    """Format byte size into human-readable string."""
    if size == 0:
        return "0 B"
    units = ["B", "KB", "MB", "GB", "TB"]
    i = 0
    fsize = float(size)
    while fsize >= 1024 and i < len(units) - 1:
        fsize /= 1024
        i += 1
    if i == 0:
        return f"{size} B"
    return f"{fsize:.1f} {units[i]}"


def _is_numeric_string(s: str) -> bool:
    """Check if a string looks like a number."""
    try:
        float(s)
        return True
    except (ValueError, TypeError):
        return False


def _is_date_string(s: str) -> bool:
    """Check if a string looks like a date/datetime/time."""
    if len(s) >= 10 and s[4:5] == "-" and s[7:8] == "-":
        return True  # YYYY-MM-DD...
    if len(s) == 8 and s[2:3] == ":" and s[5:6] == ":":
        return True  # HH:MM:SS
    return False
