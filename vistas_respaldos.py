"""Nova window: respaldos."""
from datetime import datetime, timedelta
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import GLib, Gio, Gtk, Pango

import hashlib

import errores
import motor
import respaldos
from progreso import size_text
from iconos import Ico
from vistas_biblioteca import respaldos_ago
from widgets import thumb, label, button


class RespaldosMixin:
    def show_backups(self):
        dialog = Gtk.Window(title="Respaldos", transient_for=self.window, modal=True,
                            default_width=540, default_height=350)
        dialog.bare = True
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        head = Gtk.Box(spacing=10, valign=Gtk.Align.END)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        titles.append(label("Respaldos", "heading"))
        titles.append(label("Copias completas de cada instancia, con suma SHA-256. Restaurar crea una instancia "
                            "aparte: nunca pisa la original.", "page-sub"))
        head.append(titles)
        head.append(button("Exportar instancia", lambda: self.selected and self.export_instance(self.selected)))
        make = button("", lambda: self.selected and self.copy_instance(self.selected, "backup"), "primary")
        name = self.instances[self.selected]["name"] if self.selected in self.instances else ""
        make.set_child(self.icon_label("shield", f"Respaldar {name}".strip()))
        make.set_sensitive(self.selected in self.instances)
        head.append(make)
        page.append(head)
        backups = respaldos.list_backups()
        self.backup_items = backups
        tiles = Gtk.Box(spacing=12, homogeneous=True)
        names = {item["source"] for item in backups}
        total = sum(item["size"] for item in backups)
        days = self.preferences.get("auto_backup_days", 0)
        tiles.append(self.number_tile("Respaldos guardados", str(len(backups)),
                                      f"en {len(names)} instancia" + ("" if len(names) == 1 else "s")))
        tiles.append(self.number_tile("Espacio usado", size_text(total) if total else "0 B", "en .../nova/respaldos"))
        tiles.append(self.number_tile("Copia automática", f"Cada {days} días" if days else "Desactivada",
                                      "Al abrir Nova · no borra copias viejas" if days else "Se activa en Ajustes"))
        page.append(tiles)
        body = Gtk.Box(spacing=20, vexpand=True)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["card-box"], hexpand=True, valign=Gtk.Align.START)
        bar = Gtk.Box(spacing=10, css_classes=["card-head"])
        bar.append(label("Por instancia", "section-title"))
        bar.append(Gtk.Box(hexpand=True))
        query = Gtk.SearchEntry(placeholder_text="Filtrar", width_chars=16)
        bar.append(query)
        check_all = self.icon_label_button("check", "Verificar todos", lambda: verify_all())
        bar.append(check_all)
        card.append(bar)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card.append(rows)
        body.append(card)
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, css_classes=["side-column"],
                       valign=Gtk.Align.START)
        body.append(side)
        page.append(body)
        chips = {}
        selected = [backups[0] if backups else None]

        def paint(key, widget):
            state = self.backup_state.get(key)
            text, css = {"ok": ("Íntegro", "state-ok"), "dañado": ("Dañado", "state-err")}.get(
                state, ("Sin verificar", "state-plain"))
            for name_ in ("state-ok", "state-err", "state-plain", "state-run"):
                widget.remove_css_class(name_)
            widget.add_css_class(css)
            widget.set_text(text)

        def render_side():
            while child := side.get_first_child():
                side.remove(child)
            item = selected[0]
            if not item:
                side.append(label("Todavía no tenés respaldos. Creá uno con «Respaldar».", "muted"))
                return
            when = respaldos_ago(item["created"])
            panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, css_classes=["card-box", "data-card"])
            panel.append(label(f"Restaurar «{when}»" if when else "Restaurar", "section-title"))
            text = label(f"Se crea {item['name']} (restaurada) con los mundos, mods y ajustes de ese momento. "
                         "La instancia actual queda igual.", "muted")
            text.set_wrap(True)
            panel.append(text)
            for key, value in (("Mundos", str(item["worlds"])), ("Mods", str(item["mods"]))):
                line = Gtk.Box(spacing=12, css_classes=["kv-row"])
                key_label = label(key, "kv-key")
                key_label.set_size_request(84, -1)
                line.append(key_label)
                line.append(label(value, "kv-value"))
                panel.append(line)
            panel.append(button("Restaurar como instancia nueva", lambda: self.restore_backup(dialog, item["folder"])))
            side.append(panel)
            if self.backup_state.get(item["folder"].name) == "dañado":
                warn = Gtk.Box(spacing=12, css_classes=["note", "note-err"])
                warn.append(Ico("alert", 18))
                message = label("Este respaldo está dañado. Su suma SHA-256 ya no coincide con la que se guardó. "
                                "No lo uses para restaurar; hacé uno nuevo.", "muted")
                message.set_wrap(True)
                message.set_max_width_chars(34)
                warn.append(message)
                side.append(warn)
            loose = respaldos.worlds(self.selected, backups=True) if self.selected in self.instances else []
            if loose:
                box = Gtk.Box(spacing=12, css_classes=["note"])
                box.append(label("Mundos sueltos", "note-title"))
                box.append(Gtk.Box(hexpand=True))
                box.append(button("Ver " + str(len(loose)), lambda: self.show_worlds(self.selected)))
                side.append(box)

        def render():
            while child := rows.get_first_child():
                rows.remove(child)
            chips.clear()
            needle = query.get_text().strip().casefold()
            groups = {}
            for item in backups:
                if needle in item["name"].casefold():
                    groups.setdefault(item["source"], []).append(item)
            for source, items in groups.items():
                folder = motor.ROOT / "instances" / source
                head_row = Gtk.Box(spacing=10, css_classes=["group-row"])
                if folder in self.instances:
                    head_row.append(thumb(self.instances[folder], 24))
                head_row.append(label(items[0]["name"], "row-title"))
                gsize = sum(i["size"] for i in items)
                head_row.append(label(f"{len(items)} respaldo" + ("" if len(items) == 1 else "s")
                                      + (f" · {size_text(gsize)}" if gsize else ""), "card-meta-row"))
                rows.append(head_row)
                for item in items:
                    rows.append(self.backup_row(item, selected, chips, paint, render_side, render))
            if not groups:
                rows.append(label("Todavía no tenés respaldos. Creá uno desde el panel de una instancia.", "empty-row"))

        def verify_all():
            check_all.set_sensitive(False)

            def worker():
                for item in backups:
                    outcome = respaldos.verify_backup(item["folder"])
                    GLib.idle_add(done, item, outcome[0])
                GLib.idle_add(check_all.set_sensitive, True)

            def done(item, result):
                self.backup_state[item["folder"].name] = result if result in ("ok", "dañado") else "sin_manifiesto"
                if item["folder"].name in chips:
                    paint(item["folder"].name, chips[item["folder"].name])
                render_side()
                self.refresh()

            threading.Thread(target=worker, daemon=True).start()

        query.connect("search-changed", lambda _: render())
        render()
        render_side()
        scroller = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroller.set_child(page)
        dialog.set_child(scroller)
        self.show_page(dialog)

    def backup_row(self, item, selected, chips, paint, render_side, render):
        key = item["folder"].name
        row = Gtk.Box(spacing=14, css_classes=["list-row", "backup-row"])
        if selected[0] is item:
            row.add_css_class("sel")
        when = respaldos_ago(item["created"]) or item["created"][:16].replace("T", " ")
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        texts.append(label(when + (" · automático" if item["auto"] else ""), "row-title"))
        manifest = item["folder"] / respaldos.MANIFEST
        try:
            digest = hashlib.sha256(manifest.read_bytes()).hexdigest()
            texts.append(label(f"sha256 {digest[:4]}…{digest[-4:]}", "mono-meta"))
        except OSError:
            texts.append(label("sin suma de control", "mono-meta"))
        row.append(texts)
        row.append(label(size_text(item["size"]) if item["size"] else "—", "row-title"))
        state = Gtk.Label(css_classes=["state"], valign=Gtk.Align.CENTER)
        chips[key] = state
        paint(key, state)
        row.append(state)
        broken = self.backup_state.get(key) == "dañado"
        act = button("Borrar" if broken else "Restaurar",
                     (lambda: self.trash_backup(item, render)) if broken else
                     (lambda: self.restore_backup(None, item["folder"])), "danger" if broken else None)
        row.append(act)
        click = Gtk.GestureClick()

        def pick(*_):
            selected[0] = item
            render()
            render_side()

        click.connect("released", pick)
        row.add_controller(click)
        return row

    def trash_backup(self, item, render):
        def run():
            try:
                Gio.File.new_for_path(str(item["folder"])).trash(None)
            except (GLib.Error, OSError) as error:
                self.status.set_text(f"No se pudo mover el respaldo a la Papelera: {error}")
                return
            self.status.set_text("Respaldo movido a la Papelera.")
            self.show_backups()
        self.confirm("Borrar respaldo", "El respaldo se moverá a la Papelera. Podés recuperarlo desde ahí.",
                     "Mover a la Papelera", run, danger=True)

    @staticmethod
    def icon_label(icon, text):
        row = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        row.append(Ico(icon, 16))
        row.append(label(text))
        return row

    def icon_label_button(self, icon, text, action):
        control = button("", action)
        control.set_child(self.icon_label(icon, text))
        return control

    @staticmethod
    def number_tile(title, value, detail):
        tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, css_classes=["shelf-tile", "shelf-stat"])
        tile.append(label(title, "shelf-title"))
        tile.append(label(value, "shelf-count"))
        tile.append(label(detail, "card-meta-row"))
        return tile

    def auto_backup(self):
        """Once per start: back up instances that have none newer than the chosen number of days."""
        days = self.preferences.get("auto_backup_days", 0)
        if not isinstance(days, int) or days <= 0 or self.busy or self.parallel:
            return False
        limit = (datetime.now().astimezone() - timedelta(days=days)).isoformat(timespec="minutes")
        newest = {}
        for item in respaldos.list_backups():
            newest[item["source"]] = max(newest.get(item["source"], ""), item["created"])
        due = [folder for folder in self.instances if newest.get(folder.name, "") < limit]
        if not due:
            return False

        def worker():
            for folder in due:
                try:
                    respaldos.copy_instance(folder, "backup", auto=True)
                except (OSError, ValueError, RuntimeError) as error:
                    errores.record(error, "vistas_respaldos.auto_backup")
                else:
                    GLib.idle_add(self.status.set_text, f"Copia automática de «{self.instances[folder]['name']}» lista.")

        threading.Thread(target=worker, daemon=True).start()
        return False

    def restore_backup(self, dialog, folder):
        if dialog is not None:
            dialog.destroy()
        self.copy_instance(folder, "restore")

    def export_instance(self, folder):
        dialog = Gtk.Dialog(title="Exportar instancia", transient_for=self.window, modal=True)
        dialog.add_button("Cancelar", Gtk.ResponseType.CANCEL)
        dialog.add_button("Guardar archivo", Gtk.ResponseType.OK).add_css_class("primary")
        box = dialog.get_content_area()
        box.add_css_class("menu")
        format_choice = Gtk.ComboBoxText()
        format_choice.append("zip", "ZIP · Configuración y mundos opcionales")
        format_choice.append("mrpack", "Modrinth (.mrpack) · Con referencias de descarga")
        format_choice.set_active_id("zip")
        box.append(format_choice)
        info = label("El .mrpack incluye referencias para los archivos activos que coinciden "
                     "con Modrinth. Los archivos sin coincidencia y la carpeta config se guardan dentro "
                     "del archivo (hasta 512 MiB). Revisá que la config no tenga claves o contraseñas antes de compartirlo.", "muted")
        info.set_wrap(True)
        info.set_max_width_chars(48)
        box.append(info)
        worlds = Gtk.CheckButton(label="Incluir mis mundos")
        box.append(worlds)

        def respond(_, response):
            extension = format_choice.get_active_id()
            include_worlds = worlds.get_active()
            dialog.destroy()
            if response == Gtk.ResponseType.OK:
                result = {}

                def done():
                    if result.get("referenced") or result.get("included") or result.get("config"):
                        self.status.set_text(
                            f"Instancia exportada · {result['referenced']} mods referenciados, "
                            f"{result['included']} archivos incluidos, {result['config']} de config.")

                self.save_file("Exportar instancia", f"instancia-nova.{extension}", lambda path:
                               self.background_file("Exportando instancia…",
                                   lambda: result.update(respaldos.export_instance(folder, path, include_worlds)),
                                   f"Instancia exportada en {path}.", after_save=done))

        dialog.connect("response", respond)
        dialog.present()

    def show_java(self, folder, instance):
        dialog = Gtk.Window(title="Java y memoria", transient_for=self.window, modal=True, default_width=500)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, css_classes=["menu"])
        box.append(label("Java y memoria", "subheading"))
        box.append(label(f"RAM asignada · {instance['memory']} GB", "form-label"))
        status = label("Comprobando Java…", "muted")
        status.set_wrap(True)
        status.set_selectable(True)
        box.append(status)

        def reset():
            try:
                with motor.instance_lock(folder):
                    settings = motor.read(folder / "instance.json", {})
                    settings.update(java="", memory=self.preferences["memory"])
                    motor.save(folder / "instance.json", settings)
            except (OSError, RuntimeError) as error:
                status.set_text(str(error))
                return
            dialog.destroy()
            self.refresh()
            self.status.set_text("La instancia usa el Java y la memoria predeterminados de Nova.")

        box.append(button("Usar valores predeterminados de Nova", reset))
        dialog.set_child(box)
        self.show_page(dialog)
        settings = {**instance, "java": instance["java"] or self.preferences["java"]}

        def worker():
            try:
                executable, required, found = motor.java_report(settings)
                lines = [executable]
                if required:
                    lines.append(f"Minecraft requiere Java {required}.")
                if found:
                    lines.append(f"Java detectado · {found}")
                if found and required and found < required:
                    lines.append("Este Java es demasiado antiguo para la instancia.")
            except (OSError, ValueError, KeyError, motor.subprocess.SubprocessError) as error:
                lines = [f"No se pudo comprobar Java: {error}"]
            GLib.idle_add(status.set_text, "\n".join(lines))

        threading.Thread(target=worker, daemon=True).start()

    def repair_instance(self, folder, instance):
        settings = {**instance, "java": instance["java"] or self.preferences["java"]}

        def task():
            with motor.instance_lock(folder):
                motor.prepare(settings, lambda message: GLib.idle_add(self.status.set_text, message), repair=True)

        self.background_file("Verificando la instalación…", task, "Instalación revisada.")

    def show_worlds(self, folder):
        dialog = Gtk.Window(title="Mundos", transient_for=self.window, modal=True,
                            default_width=520, default_height=400)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, css_classes=["menu"])
        box.append(label(f"Mundos de {self.instances[folder]['name']}", "subheading"))
        scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        scroll.set_child(rows)
        box.append(scroll)
        status = label("", "muted")
        status.set_wrap(True)
        box.append(status)

        def render():
            while child := rows.get_first_child():
                rows.remove(child)
            for backup in (False, True):
                paths = respaldos.worlds(folder, backups=backup)
                if not paths:
                    continue
                rows.append(label("Respaldos" if backup else "Mundos guardados", "form-label"))
                for path in paths:
                    row = Gtk.Box(spacing=8, css_classes=["catalog-row"])
                    title = label(path.name)
                    title.set_ellipsize(Pango.EllipsizeMode.END)
                    title.set_hexpand(True)
                    row.append(title)
                    row.append(button("Restaurar copia" if backup else "Respaldar",
                                      lambda path=path, restore=backup: copy_world(path, restore)))
                    rows.append(row)
            if not rows.get_first_child():
                rows.append(label("Todavía no hay mundos guardados.", "muted"))

        def copy_world(path, restore):
            rows.set_sensitive(False)
            status.set_text("Copiando mundo…")

            def finish(message):
                status.set_text(message)
                render()
                rows.set_sensitive(True)

            def worker():
                try:
                    target = respaldos.copy_world(folder, path, restore=restore)
                except (OSError, ValueError, RuntimeError) as error:
                    GLib.idle_add(finish, f"No se pudo copiar el mundo: {error}")
                else:
                    GLib.idle_add(finish, f"Copia guardada como «{target.name}».")

            threading.Thread(target=worker, daemon=True).start()

        render()
        dialog.set_child(box)
        self.show_page(dialog)
