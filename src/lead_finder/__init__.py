"""Finds local businesses around a place from OpenStreetMap, dedupes and scores them as
sales leads, and writes them to CSV and Google Sheets

Import contract, enforced by tests/test_import_surface.py: importing this
package must not pull any optional dependency. Heavy deps are declared in
[project.optional-dependencies] and imported inside the function that uses them.
"""

__all__ = []
