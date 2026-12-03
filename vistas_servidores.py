"""Nova window: servidores."""


import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
import threading

from gi.repository import GLib, Gtk, Pango

import time

import estado
import motor
import servidor_gestion
import servidor_local as sl
import servidores
from iconos import Ico
from widgets import label, button


class ServidoresMixin:
    def open_servers(self, folder=None):
        folder = folder or self.selected
        if folder is None:
            self.status.set_text("Elegí una instancia para ver sus servidores.")
            return
        if self.busy:
            return
        instance = self.instances[folder]
        dialog = Gtk.Window(title="Servidores")
        dialog.bare = True
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, css_classes=["tab-body"])
        head = Gtk.Box(spacing=10, valign=Gtk.Align.END)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        titles.append(label("Servidores", "heading"))
        titles.append(label("Guardados en Minecraft y en Nova, por instancia. «Entrar» abre el juego directo ahí.", "page-sub"))
        head.append(titles)
        head.append(label("Instancia", "page-sub"))
        folders = list(self.instances)
        names = Gtk.StringList()
        for item in folders:
            names.append(f"{self.instances[item]['name']} · {self.instances[item]['version']}")
        chooser = Gtk.DropDown(model=names, valign=Gtk.Align.CENTER)
        chooser.set_selected(folders.index(folder))
        chooser.connect("notify::selected", lambda c, _p: (self.leave_page(force=True), self.open_servers(folders[c.get_selected()]))
                        if folders[c.get_selected()] != folder else None)
        head.append(chooser)
        add_button = Gtk.Button(valign=Gtk.Align.CENTER)
        add_row = Gtk.Box(spacing=8)
        add_row.append(Ico("plus", 16))
        add_row.append(label("Agregar servidor"))
        add_button.set_child(add_row)
        head.append(add_button)
        box.append(head)
        local = Gtk.Box(spacing=16, css_classes=["card-box", "list-row"], visible=False)
        box.append(local)
        bar = Gtk.Box(spacing=10)
        self.server_count = label("", "page-sub")
        bar.append(label(f"Guardados en {instance['name']}", "section-title"))
        bar.append(self.server_count)
        bar.append(Gtk.Box(hexpand=True))
        filter_entry = Gtk.SearchEntry(placeholder_text="Filtrar", valign=Gtk.Align.CENTER)
        bar.append(filter_entry)
        check_all = Gtk.Button(valign=Gtk.Align.CENTER)
        check_row = Gtk.Box(spacing=8)
        check_row.append(Ico("refresh", 16))
        check_row.append(label("Comprobar todos"))
        check_all.set_child(check_row)
        bar.append(check_all)
        box.append(bar)
        form = Gtk.Box(spacing=8, visible=False)
        address = Gtk.Entry(placeholder_text="ejemplo.net:25565", hexpand=True)
        address.update_property([Gtk.AccessibleProperty.LABEL], ["Dirección del servidor"])
        name = Gtk.Entry(placeholder_text="Nombre opcional", hexpand=True)
        name.update_property([Gtk.AccessibleProperty.LABEL], ["Nombre del servidor"])
        form.append(name)
        form.append(address)
        form.append(button("Guardar", lambda: add_server(), "primary"))
        add_button.connect("clicked", lambda _: (form.set_visible(not form.get_visible()), address.grab_focus()))
        box.append(form)
        table = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["card-box"])
        scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER, child=table)
        box.append(scroll)
        feedback = label("", "page-sub")
        feedback.set_wrap(True)
        box.append(feedback)
        path = folder / "nova-servers.json"
        preferences_path = folder / "server-preferences.json"
        editing = None
        probes = []  # one entry per row: (target, set_answer)
        checked_at = [None]

        def join(target):
            try:
                servidores.address_parts(target)
            except ValueError as error:
                feedback.set_text(str(error))
                return
            self.leave_page(force=True)
            self.select(folder)
            self.play(target)

        def show_local():
            from vistas_servidor_extra import duration
            running = sl.running()
            local.set_visible(bool(running))
            while child := local.get_first_child():
                local.remove(child)
            for sid in running[:1]:
                meta = sl.load(sid)
                if not meta:
                    continue
                state = servidor_gestion.status(sid)
                port = state["port"]
                tile = Gtk.Box(css_classes=["thumb"], halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
                tile.set_size_request(48, 48)
                tile.append(Ico("server", 22))
                local.append(tile)
                texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True, valign=Gtk.Align.CENTER)
                line = Gtk.Box(spacing=8)
                line.append(label(meta["name"], "section-title"))
                line.append(Gtk.Label(label="Encendido" + (f" · {duration(state['uptime'])}" if state["uptime"] else ""),
                                      css_classes=["chip", "state-ok"]))
                line.append(Gtk.Label(label=f"Mi servidor · {meta['kind'].capitalize()} {meta['version']}", css_classes=["chip"]))
                texts.append(line)
                texts.append(label("Corre en esta computadora: si cerrás Nova, se apaga.", "page-sub"))
                local.append(texts)
                for title, value in (("JUGADORES", f"{len(state['players'])} de {state['max_players']}"),
                                     ("EN TU RED", sl.local_address(port))):
                    cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
                    cell.append(label(title, "nav-caption-flat"))
                    cell.append(label(value, "mono-meta" if title == "EN TU RED" else "catalog-title"))
                    local.append(cell)
                local.append(button("Administrar", lambda: (self.leave_page(force=True), self.show_local_servers())))
                enter_button = button("Entrar", lambda p=port: (self.leave_page(force=True), self.select(folder),
                                                                  self.play(f"localhost:{p}")), "primary")
                enter_button.set_sensitive(state["state"] == "running")
                local.append(enter_button)

        def ping_bars(ms):
            bars = Gtk.Box(spacing=2, valign=Gtk.Align.END)
            level = 0 if ms is None else 4 if ms < 60 else 3 if ms < 120 else 2 if ms < 250 else 1
            for index, height in enumerate((6, 10, 14, 18)):
                bar_ = Gtk.Box(css_classes=["ping-bar"] + (["on"] if index < level else []) + (["warm"] if level == 2 else []))
                bar_.set_size_request(4, height)
                bar_.set_valign(Gtk.Align.END)
                bars.append(bar_)
            return bars

        def populate():
            probes.clear()
            while child := table.get_first_child():
                table.remove(child)
            try:
                saved = servidores.saved_servers(folder / "game" / "servers.dat")
            except (OSError, ValueError, EOFError) as error:
                saved = []
                feedback.set_text(f"No se pudo leer la lista de Minecraft: {error}")
            extra = motor.read(path, {})
            preferences = motor.read(preferences_path, {})
            hidden = set(preferences.get("hidden", []))
            favorites = set(preferences.get("favorites", []))
            servers = {target.casefold(): (title, target) for title, target in saved}
            servers.update({target.casefold(): (title, target) for target, title in extra.items()})
            needle = filter_entry.get_text().strip().casefold()
            shown = 0
            for title, target in sorted(servers.values(),
                                        key=lambda entry: (entry[1].casefold() not in favorites,
                                                           entry[0].casefold())):
                key = target.casefold()
                if key in hidden or (needle and needle not in f"{title} {target}".casefold()):
                    continue
                shown += 1
                table.append(server_row(title, target, key, key in favorites))
            if not shown:
                empty = label("Agregá un servidor para entrar desde Nova." if not needle else "Sin coincidencias.", "page-sub")
                empty.set_margin_top(16)
                empty.set_margin_bottom(16)
                empty.set_margin_start(16)
                table.append(empty)
            self.server_count.set_text(f"{shown} servidores" if shown != 1 else "1 servidor")

        def server_row(title, target, key, starred):
            row = Gtk.Box(spacing=14, css_classes=["list-row"])
            star = Gtk.Button(css_classes=["flat"], valign=Gtk.Align.CENTER, tooltip_text="Favorito")
            star.set_child(Ico("star", 16, solid=starred))
            star.connect("clicked", lambda _, k=key: change_preference("favorites", k))
            row.append(star)
            tile = Gtk.Box(css_classes=["thumb", "letter-tile"], halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
            tile.set_size_request(44, 44)
            tile.append(label((title or target)[:1].upper(), "letter"))
            row.append(tile)
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
            top = Gtk.Box(spacing=8)
            name_label = label(title, "catalog-title")
            name_label.set_ellipsize(Pango.EllipsizeMode.END)
            top.append(name_label)
            if title != target:
                top.append(label(target, "mono-meta"))
            info.append(top)
            detail = label("", "page-sub")
            detail.set_wrap(True)
            detail.set_max_width_chars(48)
            info.append(detail)
            row.append(info)
            version = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1, valign=Gtk.Align.CENTER)
            version.set_size_request(110, -1)
            version_main, version_sub = label("—", "catalog-title"), label("sin datos", "page-sub")
            version.append(version_main)
            version.append(version_sub)
            row.append(version)
            players = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1, valign=Gtk.Align.CENTER)
            players.set_size_request(100, -1)
            players_main, players_sub = label("—", "catalog-title"), label("jugadores", "page-sub")
            players.append(players_main)
            players.append(players_sub)
            row.append(players)
            ping = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
            ping.set_size_request(100, -1)
            ping_slot = Gtk.Box()
            ping_slot.append(ping_bars(None))
            ping.append(ping_slot)
            ping_label = label("—", "page-sub")
            ping.append(ping_label)
            row.append(ping)
            go = button("Entrar", lambda t=target: join(t))
            go.set_valign(Gtk.Align.CENTER)
            go.set_sensitive(False)
            row.append(go)
            menu = Gtk.MenuButton(icon_name="view-more-symbolic", tooltip_text="Acciones del servidor", css_classes=["flat"],
                                  valign=Gtk.Align.CENTER)
            popover = Gtk.Popover()
            options = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=["action-menu"])
            popover.set_child(options)
            menu.set_popover(popover)
            options.append(button("Editar", lambda title=title, target=target, popover=popover:
                                  (popover.popdown(), edit_server(title, target))))
            options.append(button("Copiar dirección", lambda target=target, popover=popover:
                                  (popover.popdown(), popover.get_clipboard().set(target))))
            options.append(button("Quitar de Nova", lambda key=key, popover=popover:
                                  (popover.popdown(), change_preference("hidden", key))))
            row.append(menu)

            def answer(result):
                state = result.get("state")
                if state == "online":
                    software, number = estado.split_version(result.get("version"))
                    version_main.set_text(number or result.get("version") or "—")
                    version_sub.set_text(software or "")
                    players_main.set_text(f"{result.get('players_online', 0)} / {result.get('players_max', 0)}")
                    ping_label.set_text(f"{result.get('latency_ms', 0)} ms")
                    ping_slot.remove(ping_slot.get_first_child())
                    ping_slot.append(ping_bars(result.get("latency_ms", 0)))
                    fits = estado.compatible(result.get("version"), instance["version"])
                    if fits is False:
                        others = [item["name"] for item in self.instances.values() if item["version"] == number]
                        hint = f" Probá con «{others[0]}»." if others else ""
                        detail.set_text(f"Usa {number}: esta instancia es {instance['version']}.{hint}")
                        detail.add_css_class("warm")
                    else:
                        detail.set_text(result.get("motd") or "")
                    go.set_sensitive(fits is not False)
                else:
                    reason = {"no_verificable": "No se puede comprobar desde Nova (red local o privada)."}.get(
                        state, result.get("reason") or "No responde. ¿Está encendido?")
                    detail.set_text(reason)
                    detail.add_css_class("warm" if state == "no_verificable" else "danger-text")
                    go.set_sensitive(state == "no_verificable")  # a private address cannot be pinged, but joining it is fine

            probes.append((target, answer))
            return row

        def probe_all():
            checked_at[0] = time.monotonic()
            self.server_count.set_text(self.server_count.get_text().split(" · ")[0] + " · comprobando…")
            for target, answer in list(probes):
                def worker(target=target, answer=answer):
                    result = estado.check_server(target)
                    GLib.idle_add(answer, result)

                threading.Thread(target=worker, daemon=True).start()
            GLib.timeout_add_seconds(4, lambda: (self.server_count.set_text(
                self.server_count.get_text().split(" · ")[0] + " · comprobados ahora"), False)[1])

        def edit_server(title, target):
            nonlocal editing
            editing = target.casefold()
            name.set_text(title)
            address.set_text(target)
            address.grab_focus()
            feedback.set_text("Editá los datos y presioná Guardar.")

        def change_preference(field, key):
            try:
                with motor.instance_lock(folder):
                    preferences = motor.read(preferences_path, {})
                    values = set(preferences.get(field, []))
                    values.symmetric_difference_update({key})
                    preferences[field] = sorted(values)
                    motor.save(preferences_path, preferences)
            except (OSError, RuntimeError) as error:
                feedback.set_text(str(error))
                return
            populate()
            probe_all()

        def add_server():
            nonlocal editing
            target = address.get_text().strip()
            try:
                servidores.address_parts(target)
                with motor.instance_lock(folder):
                    extra = motor.read(path, {})
                    key = target.casefold()
                    extra = {address: title for address, title in extra.items()
                             if address.casefold() not in {key, editing}}
                    extra[target] = name.get_text().strip()[:80] or target
                    preferences = motor.read(preferences_path, {})
                    hidden = set(preferences.get("hidden", []))
                    hidden.discard(key)
                    if editing and editing != key:
                        hidden.add(editing)
                        favorites = set(preferences.get("favorites", []))
                        if editing in favorites:
                            favorites.remove(editing)
                            favorites.add(key)
                            preferences["favorites"] = sorted(favorites)
                    preferences["hidden"] = sorted(hidden)
                    motor.save(path, extra)
                    motor.save(preferences_path, preferences)
            except (OSError, ValueError, RuntimeError) as error:
                feedback.set_text(str(error))
                return
            editing = None
            address.set_text("")
            name.set_text("")
            feedback.set_text("Servidor guardado en Nova.")
            form.set_visible(False)
            populate()
            probe_all()

        address.connect("activate", lambda _: add_server())
        filter_entry.connect("search-changed", lambda _: (populate(), probe_all()))
        check_all.connect("clicked", lambda _: probe_all())
        populate()
        show_local()
        dialog.set_child(box)
        self.show_page(dialog)
        probe_all()
