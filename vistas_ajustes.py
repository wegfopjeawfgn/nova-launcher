"""Nova window: Ajustes as a page with an index, search and instant save (with Deshacer in the dock)."""
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk

import actualizaciones
import errores
import i18n
import motor
import uso
import widgets
from vistas_java import java_picker
from widgets import label, button, resolution_field

THEMES = (("dark", "Oscuro"), ("light", "Claro"), ("system", "Sistema"))
SPEEDS = (("soft", "Lentas"), ("medium", "Normales"), ("fast", "Rápidas"), ("off", "Apagadas"))
REFRESH = {"compact", "alphabetical"}
RELEASE = {"release_repo", "auto_update", "beta"}


class AjustesMixin:
    def global_settings(self, query=""):
        page = Gtk.Window(title="Ajustes")
        page.bare = True
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        head = Gtk.Box(spacing=10, valign=Gtk.Align.END)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        titles.append(label("Ajustes", "heading"))
        titles.append(label("Los cambios se guardan al instante. Si te arrepentís, usá Deshacer abajo.", "page-sub"))
        head.append(titles)
        search = Gtk.SearchEntry(placeholder_text="Buscar un ajuste", width_chars=22, valign=Gtk.Align.CENTER)
        head.append(search)
        root.append(head)
        body = Gtk.Box(spacing=24, vexpand=True)
        index = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.START)
        index.set_size_request(180, -1)
        body.append(index)
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True)
        scroller = Gtk.ScrolledWindow(vexpand=True, hexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroller.set_child(column)
        body.append(scroller)
        root.append(body)
        page.set_child(root)
        sections, rows = [], []
        error = label("", "form-error")
        error.set_wrap(True)
        root.insert_child_after(error, head)
        timers = {}

        def section(title):
            heading = label(title, "form-section")
            heading.set_margin_top(10)
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["form-card"])
            column.append(heading)
            column.append(card)
            sections.append((title, heading, card))
            link = button(title, lambda h=heading: jump(h), "nav-button")
            link.get_child().set_xalign(0)
            index.append(link)
            return card

        def jump(heading):
            ok, _, y = heading.translate_coordinates(column, 0, 0)
            if ok:
                scroller.get_vadjustment().set_value(max(0, y - 6))

        def field(card, title, control, hint=None, width=None):
            line = Gtk.Box(spacing=18, css_classes=["form-row"])
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
            text.append(label(title, "form-label"))
            if hint:
                note = label(hint, "opt-hint")
                note.set_wrap(True)
                note.set_max_width_chars(46)
                text.append(note)
            line.append(text)
            if width:
                control.set_size_request(width, -1)
            control.set_halign(Gtk.Align.END)
            control.set_valign(Gtk.Align.CENTER)
            line.append(control)
            card.append(line)
            rows.append((line, f"{title} {hint or ''}".lower(), card))
            return control

        def choice(options, current, key):
            box = Gtk.Box(css_classes=["seg"], valign=Gtk.Align.CENTER)
            buttons = {}

            def mark(value):
                for name, control in buttons.items():
                    (control.add_css_class if name == value else control.remove_css_class)("seg-active")

            for value, title in options:
                control = Gtk.Button(label=title, css_classes=["seg-button"])
                control.connect("clicked", lambda _, v=value, t=title: (mark(v), save({key: v}, t)))
                box.append(control)
                buttons[value] = control
            mark(current if current in buttons else options[0][0])
            return box

        def save(changes, title, undo=True):
            try:
                if "java" in changes:
                    changes["java"] = self.java_path(changes["java"])
                if "release_repo" in changes:
                    changes["release_repo"] = actualizaciones.repository(changes["release_repo"])
            except ValueError as exc:
                error.set_text(str(exc))
                return
            error.set_text("")
            previous = dict(self.preferences)
            settings = {**previous, **changes}
            if settings == previous:
                return
            try:
                motor.save(motor.ROOT / "settings.json", settings)
            except OSError as exc:
                error.set_text(f"No se pudo guardar: {exc}")
                return
            self.apply_preferences(settings, previous)
            if undo:
                self.offer_undo(previous, title)

        def delayed(key, entry):
            """Entries save a moment after the last keystroke, so a half-typed path is never applied."""
            def changed(*_):
                if key in timers:
                    GLib.source_remove(timers[key])
                timers[key] = GLib.timeout_add(900, lambda: (timers.pop(key, None), save({key: entry.get_text()}, entry.get_placeholder_text() or key), False)[1])
            entry.connect("notify::text", changed)

        def switches(card, items):
            for key, title, hint in items:
                control = Gtk.Switch(active=bool(self.preferences.get(key)))
                control.update_property([Gtk.AccessibleProperty.LABEL], [title])
                control.connect("notify::active", lambda c, _p, k=key, t=title: save({k: c.get_active()}, t))
                field(card, title, control, hint)

        minecraft = section("Minecraft")
        java = field(minecraft, "Ejecutable de Java", Gtk.Entry(text=self.preferences["java"],
                     placeholder_text="Java administrado por Nova"), width=260)
        delayed("java", java)
        picker_row = Gtk.Box(css_classes=["form-row"])
        picker_row.append(java_picker(java, lambda: motor.VERSION))
        minecraft.append(picker_row)
        rows.append((picker_row, "elegir un java instalado", minecraft))
        memory = Gtk.SpinButton.new_with_range(2, 32, 1)
        memory.set_value(self.preferences["memory"])
        memory.connect("value-changed", lambda c: save({"memory": c.get_value_as_int()}, "Memoria"))
        field(minecraft, "Memoria para nuevas instancias", memory, "En GB.")
        resolution = field(minecraft, "Tamaño de ventana", resolution_field(self.preferences["resolution"],
                           "Elegido por Minecraft"), "Se usa en las instancias nuevas.")
        resolution.connect("changed", lambda c: save({"resolution": c.get_active_id()}, "Tamaño de ventana"))
        behavior = Gtk.ComboBoxText()
        behavior.append("keep", "Mantener Nova abierto")
        behavior.append("minimize", "Minimizar Nova hasta que se cierre Minecraft")
        behavior.append("close", "Cerrar Nova")
        if not behavior.set_active_id(self.preferences["launch_behavior"]):
            behavior.set_active_id("keep")
        behavior.connect("changed", lambda c: save({"launch_behavior": c.get_active_id()}, "Al iniciar Minecraft"))
        field(minecraft, "Al iniciar Minecraft", behavior, "El registro se guarda aunque cierres Nova.")
        library = section("Biblioteca y diagnóstico")
        switches(library, (
            ("compact", "Lista compacta", "Usarla incluso con pocas instancias."),
            ("alphabetical", "Ordenar por nombre", "Si no, se muestran en el orden de creación."),
            ("console", "Abrir la consola al iniciar", "Útil para depurar mods."),
            ("launch_screen", "Mostrar el avance al jugar", "Muestra los pasos (preparar, archivos, Java, en juego) mientras Minecraft se abre."),
            ("beta", "Versiones beta de Nova", "Pruebas anticipadas, pueden tener errores."),
            ("usage", "Contar esta instalación", "Envía una vez al día un número al azar, la versión y el sistema. Nada más."),
        ))
        backups = section("Respaldos")
        days = Gtk.SpinButton.new_with_range(0, 90, 1)
        days.set_value(self.preferences.get("auto_backup_days", 0))
        days.connect("value-changed", lambda c: save({"auto_backup_days": c.get_value_as_int()}, "Copia automática"))
        field(backups, "Copia automática cada cuántos días", days,
              "0 la apaga. Se hace al abrir Nova para las instancias sin respaldo reciente y no borra respaldos viejos.")
        look = section("Idioma y apariencia")
        language = Gtk.ComboBoxText()
        for code in i18n.available():
            language.append(code, {"es": "Español", "en": "English"}.get(code, code))
        language.set_active_id(self.preferences.get("language", "es"))
        language.connect("changed", lambda c: save({"language": c.get_active_id() or "es"}, "Idioma"))
        field(look, "Idioma", language, "Se aplica al reiniciar Nova. Los textos sin traducción siguen en español.")
        field(look, "Tema", choice(THEMES, self.preferences.get("theme", "dark"), "theme"),
              "Sistema sigue el modo claro u oscuro de tu escritorio.")
        field(look, "Animaciones", choice(SPEEDS, self.preferences.get("animations", "medium"), "animations"),
              "Lentas: más fluidas. Rápidas: casi instantáneas. Apagadas: sin movimiento. Si tu sistema tiene las animaciones apagadas, no se nota ningún cambio.")
        updates = section("Actualizaciones")
        repo = field(updates, "Repositorio público de GitHub", Gtk.Entry(
            text=self.preferences.get("release_repo", self.release_repo), placeholder_text="usuario/repositorio"), width=260)
        delayed("release_repo", repo)
        switches(updates, (("auto_update", "Actualizar Nova en segundo plano",
                            "Descarga y verifica (SHA-256) las versiones nuevas mientras usás Nova. Instalarlas es un clic: no instala nada solo."),))
        help_card = section("Ayuda")
        field(help_card, "Reporte de errores", button("Copiar", lambda: (
            page.get_clipboard().set(errores.report()),
            self.status.set_text("Reporte copiado. Pegalo en la página de reportes de GitHub."))),
            "Copia los datos útiles para pegarlos en la página de reportes.")
        field(help_card, "Página de reportes", button("Abrir", lambda: Gio.AppInfo.launch_default_for_uri(errores.ISSUES_URL, None)))

        def filter_rows(entry):
            needle = entry.get_text().strip().lower()
            shown = set()
            for line, text, card in rows:
                visible = not needle or needle in text
                line.set_visible(visible)
                if visible:
                    shown.add(id(card))
            for _, heading, card in sections:
                heading.set_visible(id(card) in shown)
                card.set_visible(id(card) in shown)

        search.connect("search-changed", filter_rows)
        search.set_text(query)
        self.show_page(page)

    def apply_preferences(self, settings, previous):
        """Put a saved change to work right away (theme, speed, library, updates)."""
        changed = {key for key in settings if settings.get(key) != previous.get(key)}
        self.preferences = settings
        if "usage" in changed and not settings["usage"]:
            uso.forget()
        if "theme" in changed:
            self.apply_theme()
        if "animations" in changed:
            self.apply_speed()
        if changed & REFRESH or "launch_screen" in changed:
            self.refresh()
        if changed & RELEASE:
            self.check_release()

    def offer_undo(self, previous, title):
        """Dock message with a Deshacer link that restores the preferences from before the change."""
        self.status.set_text(f"{title}: guardado")
        self.dock_undo.set_visible(True)
        self.undo_previous = previous
        self.undo_serial = getattr(self, "undo_serial", 0) + 1
        serial = self.undo_serial
        GLib.timeout_add_seconds(10, lambda: (self.undo_serial == serial and self.dock_undo.set_visible(False), False)[1])

    def undo_settings(self):
        previous, current = self.undo_previous, dict(self.preferences)
        self.dock_undo.set_visible(False)
        try:
            motor.save(motor.ROOT / "settings.json", previous)
        except OSError as exc:
            self.status.set_text(f"No se pudo deshacer: {exc}")
            return
        self.apply_preferences(previous, current)
        self.status.set_text("Cambio deshecho")
        if self.current_page and self.current_page[0].get_title() == "Ajustes":
            self.leave_page(self.current_page[0], force=True)
            self.global_settings()
