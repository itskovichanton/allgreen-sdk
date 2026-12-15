"""Gallery of reusable components. First card is the file explorer."""

from pathlib import Path

import flet as ft

from src.allgreen.adminui.components.file_explorer import FileExplorer
from src.allgreen.adminui.components.sqlite_table import SqliteTable
from src.allgreen.adminui.theme import AppColors

SAMPLES_DIR = Path(__file__).resolve().parent / "gallery_samples"


def component_gallery() -> ft.Control:
    """Live component catalog. Products add their own examples here over time."""
    return ft.Column(
        expand=True,
        scroll=ft.ScrollMode.AUTO,
        spacing=12,
        controls=[
            ft.Text(
                "Component gallery",
                size=22,
                weight=ft.FontWeight.W_700,
                color=AppColors.text_primary,
            ),
            ft.Text(
                "File explorer",
                size=16,
                weight=ft.FontWeight.W_600,
                color=AppColors.text_primary,
            ),
            ft.Text(
                "Folders and files: name, size, modified date. Open a folder by clicking it. "
                "root_dir blocks navigating above it. The arrow button downloads a file. "
                "file_filter and folder_filter are regular expressions on the name. "
                "Search below the list narrows by substring; regex filters still apply. "
                "The list is paginated; sort by name or date.",
                size=13,
                color=AppColors.text_secondary,
            ),
            FileExplorer(root_dir=SAMPLES_DIR, searching_enabled=True, height=420, expand=False),
            ft.Text(
                "SQLite table",
                size=16,
                weight=ft.FontWeight.W_600,
                color=AppColors.text_primary,
            ),
            ft.Text(
                "One table from a SQLite file. Pass the database path and the table name. "
                "can_insert, can_update, and can_delete turn Add, Edit, and Delete on or off. "
                "can_clear deletes every row after a warning. can_sql adds a field that runs SQL. "
                "A page shows at most max_rows_per_page rows (100). Click a column header to sort. "
                "Search ranks rows by how many column values contain the text you type. "
                "The sample file is gallery_samples/sample.db, table items.",
                size=13,
                color=AppColors.text_secondary,
            ),
            SqliteTable(SAMPLES_DIR / "sample.db", "items", height=360, can_sql=True),
        ],
    )
