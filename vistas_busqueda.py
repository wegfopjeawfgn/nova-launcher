"""Nova window: results popover under the top search box (Ctrl K)."""
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

import biblioteca
import busqueda
from iconos import Ico
from widgets import label, button


class BusquedaMixin:
    def setup_search(self):
        entry = self.library_query
        self.search_popover = Gtk.Popover(autohide=False, has_arrow=False, halign=Gtk.Align.START)
        self.search_popover.set_parent(entry)
        self.search_results = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, css_classes=["action-menu"])
        self.search_results.set_size_request(420, -1)
        self.search_popover.set_child(self.search_results)
        entry.connect("search-changed", lambda _: self.show_search_results())
        entry.connect("stop-search", lambda _: self.search_popover.popdown())
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", lambda _: GLib.timeout_add(250, lambda: (self.search_popover.popdown(), False)[1]))
        entry.add_controller(focus)

    def focus_search(self):
        self.library_query.grab_focus()
        self.show_search_results()

    def show_search_results(self):
        while (child := self.search_results.get_first_child()):
            self.search_results.remove(child)
        instances = {folder: entry["name"] for folder, entry in self.instances.items()}
        text = self.library_query.get_text()
        mods = [(folder, file.name.removesuffix(".disabled")) for folder in instances
                for file in biblioteca.content_files(folder, "mod")] if text.strip() else []
        found = busqueda.find(text, instances, mods)
        for kind, title, detail, target in found:
            row = button("", lambda k=kind, t=target: self.open_result(k, t), "nav-button")
            line = Gtk.Box(spacing=10)
            line.append(Ico({"instance": "grid", "mod": "box", "setting": "gear"}.get(kind, "search"), 16))
            line.append(label(title))
            line.append(label(detail, "card-meta-row"))
            row.set_child(line)
            self.search_results.append(row)
        (self.search_popover.popup if found else self.search_popover.popdown)()

    def open_result(self, kind, target):
        self.search_popover.popdown()
        self.library_query.set_text("")
        if kind == "setting":
            if self.current_page:
                self.leave_page(force=True)
            self.global_settings(target)
        else:
            self.open_instance(target, "contenido" if kind == "mod" else "resumen")
