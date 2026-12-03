"""Página propia de cada instancia (rediseño 1.18): portada con Jugar y pestañas Resumen, Contenido, Mundos,
Servidores, Capturas, Salud y Ajustes. Las pestañas que ya existían como ventanas se incrustan con `embed()`."""
from pathlib import Path
import time

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk, Pango

import biblioteca
from vistas_contenido import content_view
import estadisticas
import i18n
import motor
import respaldos
import servidores
import tiempo
from iconos import Ico
from vistas_biblioteca import icon_button, icon_text_button, loader_label, respaldos_ago
from widgets import button, hero_art, label, instance_art

TABS = (("resumen", "Resumen"), ("contenido", "Contenido"), ("mundos", "Mundos"), ("servidores", "Servidores"),
        ("capturas", "Capturas"), ("salud", "Salud"), ("ajustes", "Ajustes"))
SHOT_TYPES = (".png", ".jpg", ".jpeg")


def screenshots(folder):
    """Capturas de pantalla del juego (carpeta screenshots de la instancia), las más nuevas primero."""
    directory = folder / "game" / "screenshots"
    if not directory.is_dir() or directory.is_symlink():
        return []
    files = [p for p in directory.iterdir() if p.suffix.lower() in SHOT_TYPES and p.is_file() and not p.is_symlink()]
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)


def saved_count(folder):
    try:
        return len(servidores.saved_servers(folder / "nova-servers.json"))
    except (OSError, ValueError):
        return 0


class InstanciaMixin:
    def embed(self, build):
        """Corre `build` (que termina en show_page(ventana)) y devuelve el contenido de esa ventana sin mostrarla."""
        captured = []
        original = self.show_page
        self.show_page = lambda win: captured.append(win)
        try:
            build()
        finally:
            self.show_page = original
        if not captured:
            return None
        win = captured[0]
        child = win.get_child()
        win.set_child(None)
        win.destroy = win.close = lambda *_: None  # los botones que cerraban la ventana ya no tienen qué cerrar
        child.set_vexpand(True)
        child.set_hexpand(True)
        child.add_css_class("embedded")
        return child

    def open_instance(self, folder, tab="resumen"):
        if folder not in self.instances:
            return
        self.selected = folder
        self.library["selected"] = folder.name
        self.save_library()
        if self.current_page and self.current_page[0].get_title() == getattr(self, "instance_page_title", None):
            self.leave_page(switch=False)
        instance = self.instances[folder]
        holder = Gtk.Window(title=instance["name"])
        holder.bare = True
        holder.nav_title = "Biblioteca"
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, css_classes=["instance-page"])
        page.append(self.instance_banner(folder, instance))
        self.instance_slot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)  # aquí va el panel de lanzamiento
        page.append(self.instance_slot)
        tabs = Gtk.Box(spacing=22, css_classes=["page-tabs"])
        stack = Gtk.Stack(vexpand=True, hexpand=True)
        scroller = Gtk.ScrolledWindow(vexpand=True, hexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroller.set_child(stack)
        buttons = {}
        built = set()

        def show(key):
            if key not in built:
                built.add(key)
                stack.add_named(self.instance_tab(folder, instance, key, show), key)
            stack.set_visible_child_name(key)
            for name, control in buttons.items():
                (control.add_css_class if name == key else control.remove_css_class)("tab-on")

        counts = self.instance_counts(folder)
        for key, title in TABS:
            control = Gtk.Button(css_classes=["page-tab"])
            row = Gtk.Box(spacing=7)
            row.append(label(title))
            number = counts.get(key)
            if number:
                row.append(label(str(number), "tab-count"))
            control.set_child(row)
            control.connect("clicked", lambda _, k=key: show(k))
            control.update_property([Gtk.AccessibleProperty.LABEL], [i18n.tr(title)])
            tabs.append(control)
            buttons[key] = control
        page.append(tabs)
        page.append(scroller)
        self.instance_body = (tabs, scroller)
        holder.set_child(page)
        self.instance_page_title = instance["name"]
        self.show_page(holder)
        self.instance_show = show
        show(tab)
        self.launch_mount(folder)

    def instance_counts(self, folder):
        return {"mundos": len(respaldos.worlds(folder)), "servidores": saved_count(folder),
                "capturas": len(screenshots(folder))}

    def instance_banner(self, folder, instance):
        banner = Gtk.Overlay(css_classes=["hero", "page-banner"])
        banner.set_overflow(Gtk.Overflow.HIDDEN)
        banner.set_child(hero_art(instance, 190))
        banner.add_overlay(Gtk.Box(css_classes=["hero-shade"]))
        row = Gtk.Box(spacing=16, css_classes=["banner-row"])
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, hexpand=True, valign=Gtk.Align.CENTER)
        crumb = Gtk.Box(spacing=6, css_classes=["crumb"])
        back = Gtk.Button(css_classes=["crumb-back"])
        back_row = Gtk.Box(spacing=6)
        back_row.append(Ico("back", 14))
        back_row.append(label("Biblioteca"))
        back.set_child(back_row)
        back.connect("clicked", lambda _: self.leave_page())
        back.update_property([Gtk.AccessibleProperty.LABEL], [i18n.tr("Volver a la biblioteca")])
        crumb.append(back)
        crumb.append(label("/"))
        crumb.append(label(instance["name"], "crumb-now"))
        left.append(crumb)
        title = label(instance["name"], "hero-title")
        title.set_ellipsize(Pango.EllipsizeMode.END)
        left.append(title)
        chips = Gtk.Box(spacing=8)
        for text in self.instance_chips(folder, instance):
            chips.append(Gtk.Label(label=text, css_classes=["chip", "chip-dark"]))
        left.append(chips)
        row.append(left)
        actions = Gtk.Box(spacing=10, valign=Gtk.Align.END, css_classes=["banner-actions"])
        favorite = folder.name in self.library.get("favorites", [])
        star = icon_button("star", lambda: (self.toggle_favorite(folder), self.open_instance(folder)),
                           "Quitar de favoritas" if favorite else "Marcar como favorita",
                           ["star-on"] if favorite else [])
        actions.append(star)
        actions.append(icon_text_button("folder", "Carpeta", lambda: motor.open_folder(folder)))
        actions.append(self.menu_button(folder, instance))
        self.page_play = self.play_button(folder)
        actions.append(self.page_play)
        row.append(actions)
        banner.add_overlay(row)
        return banner

    def play_button(self, folder):
        play = Gtk.Button(css_classes=["primary", "play-button"], valign=Gtk.Align.CENTER)
        content = Gtk.Box(spacing=10)
        if self.launch_stage and self.running_folder() == folder:
            content.append(Ico("sparkle", 18))
            self.page_play_label = label(self.launch_stage)
            play.add_css_class("launching")
        else:
            content.append(Ico("play", 20, solid=True))
            self.page_play_label = label("Jugar")
        content.append(self.page_play_label)
        play.set_child(content)
        play.connect("clicked", lambda _: self.play_instance(folder))
        play.set_sensitive(not self.busy and not self.parallel)
        play.update_property([Gtk.AccessibleProperty.LABEL], ["Jugar"])
        return play

    def running_folder(self):
        return getattr(self, "launching_folder", None)

    def instance_chips(self, folder, instance):
        chips = [f"Minecraft {instance['version']}"]
        if instance.get("client") == "pomme":
            chips.append("Pomme · Rust")
        elif instance["loader"] != "vanilla":
            chips.append(f"{motor.LOADERS[instance['loader']]} {instance['loader_version']}".strip())
        chips.append(f"{instance['memory']} GB")
        played = tiempo.of(self.library, folder.name)
        if played:
            chips.append("⏱ " + tiempo.short(played))
        return chips

    # ---- pestañas ----
    def instance_tab(self, folder, instance, key, show):
        if key == "resumen":
            return self.tab_summary(folder, instance, show)
        if key == "capturas":
            return self.tab_screenshots(folder)
        builder = {
            "contenido": lambda: content_view(self, folder),
            "mundos": lambda: self.embed(lambda: self.show_worlds(folder)),
            "servidores": lambda: self.embed(lambda: self.open_servers(folder)),
            "salud": lambda: self.embed(lambda: self.show_health(folder)),
            "ajustes": lambda: self.embed(lambda: self.instance_form(folder)),
        }[key]
        view = builder()
        wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["tab-body"])
        wrap.append(view or label("No se pudo abrir esta pestaña ahora.", "muted"))
        return wrap

    def tab_summary(self, folder, instance, show):
        body = Gtk.Box(spacing=20, css_classes=["tab-body"], valign=Gtk.Align.START)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, hexpand=True)
        if instance.get("client") == "pomme":
            about = label("Pomme es un cliente aparte: no usa los mods, shaders ni texturas de Java de esta instancia. "
                          "Se inicia con Jugar y tiene su propio inicio de sesión.", "muted")
            about.set_wrap(True)
            left.append(about)
        else:
            tiles = Gtk.Box(spacing=12, homogeneous=True)
            for category, title, second in (("mod", "Mods", "Revisar"), ("shader", "Shaders", "Importar"),
                                            ("resourcepack", "Texturas", "Importar")):
                tiles.append(self.content_shelf(folder, instance, category, title, second, show))
            left.append(tiles)
        left.append(self.worlds_card(folder, show))
        if instance.get("notes"):
            note = label(instance["notes"], "muted")
            note.set_wrap(True)
            left.append(note)
        body.append(left)
        body.append(self.data_column(folder, instance))
        return body

    def content_shelf(self, folder, instance, category, title, second, show):
        from widgets import content_tile
        count = len(biblioteca.content_files(folder, category))
        second_action = ((lambda: show("contenido")) if category == "mod"
                         else (lambda kind=category: self.import_files(category=kind, folder=folder)))
        tile = content_tile(title, count,
                            lambda: show("contenido"),
                            lambda kind=category: (setattr(self, "selected", folder), self.show_discover(kind)),
                            second_action)
        actions = tile.get_last_child()
        last = actions.get_last_child()
        last.set_label(i18n.tr(second))
        tile.set_sensitive(not self.busy)
        return tile

    def worlds_card(self, folder, show):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["card-box"])
        head = Gtk.Box(spacing=10, css_classes=["card-head"])
        head.append(label("Mundos", "section-title"))
        head.append(Gtk.Box(hexpand=True))
        head.append(button("Abrir carpeta", lambda: motor.open_folder(folder / "game" / "saves"
                                                                         if (folder / "game" / "saves").is_dir() else folder),
                           "quiet-button"))
        head.append(button("Ver todos", lambda: show("mundos")))
        card.append(head)
        saved = {p.name for p in respaldos.worlds(folder, backups=True)}
        worlds = respaldos.worlds(folder)
        for path in worlds[:3]:
            row = Gtk.Box(spacing=14, css_classes=["list-row"])
            row.append(self.world_icon(path))
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
            texts.append(label(path.name, "row-title"))
            when = time.time() - (path / "level.dat").stat().st_mtime
            texts.append(label(i18n.tr("jugado ") + __import__("inicio").ago(when), "card-meta-row"))
            row.append(texts)
            state = Gtk.Label(label=i18n.tr("Respaldado" if path.name in saved else "Sin respaldo"),
                              css_classes=["state", "state-ok" if path.name in saved else "state-plain"])
            row.append(state)
            row.append(button("Copiar mundo", lambda p=path: self.copy_one_world(folder, p)))
            card.append(row)
        if not worlds:
            card.append(label("Todavía no hay mundos guardados.", "empty-row"))
        return card

    @staticmethod
    def world_icon(path):
        icon = path / "icon.png"
        box = Gtk.Box(css_classes=["thumb"], valign=Gtk.Align.CENTER)
        if icon.is_file():
            picture = Gtk.Picture.new_for_filename(str(icon))
            picture.set_size_request(40, 40)
            picture.set_content_fit(Gtk.ContentFit.COVER)
            picture.set_can_shrink(True)
            box.append(picture)
        else:
            box.append(Ico("globe", 20))
        return box

    def copy_one_world(self, folder, path):
        def task():
            respaldos.copy_world(folder, path)
        from integraciones import run
        run(self, self.window, "Copiar mundo", task, f"Copia de «{path.name}» guardada en world-backups.")

    def data_column(self, folder, instance):
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, css_classes=["side-column"])
        data = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["card-box", "data-card"])
        data.append(label("Datos", "section-title"))
        total = estadisticas.system_memory_mb()["total"]
        memory = f"{instance['memory']} GB" + (f" de {round(total / 1024)} GB" if total else "")
        java = "Administrado por Nova" if not instance.get("java") else Path(instance["java"]).name
        account = self.microsoft[1]["name"] + " · Microsoft" if self.microsoft_active and self.microsoft \
            else (self.profile + " · Offline" if self.profile else "Sin cuenta")
        loader = "Cliente Pomme" if instance.get("client") == "pomme" else (
            f"{motor.LOADERS[instance['loader']]} {instance['loader_version']}".strip())
        rows = [("Versión", instance["version"]), ("Cargador", loader), ("Java", java), ("Memoria", memory),
                ("Cuenta", account), ("Carpeta", ".../instances/" + folder.name)]
        for key, value in rows:
            row = Gtk.Box(spacing=12, css_classes=["kv-row"])
            title = label(key, "kv-key")
            title.set_size_request(84, -1)
            row.append(title)
            text = label(value, "kv-value")
            text.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            text.set_hexpand(True)
            text.set_tooltip_text(value)
            row.append(text)
            data.append(row)
        column.append(data)
        backup = self.last_backups().get(folder.name)
        note = Gtk.Box(spacing=12, css_classes=["note"])
        note.append(Ico("shield", 18))
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        if backup:
            when = respaldos_ago(backup["created"])
            texts.append(label(i18n.tr("Último respaldo") + (f" · {when}" if when else ""), "note-title"))
        else:
            texts.append(label("Sin respaldos de esta instancia", "note-title"))
        row = Gtk.Box(spacing=6)
        link = Gtk.Button(label=i18n.tr("Respaldar ahora"), css_classes=["note-link"])
        link.connect("clicked", lambda _: self.copy_instance(folder, "backup"))
        row.append(link)
        texts.append(row)
        note.append(texts)
        column.append(note)
        count = self.health.get(folder, 0)
        if count:
            warn = Gtk.Box(spacing=12, css_classes=["note", "note-warn"])
            warn.append(Ico("alert", 18))
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            texts.append(label(i18n.tr("1 aviso de Salud") if count == 1 else i18n.tr(f"{count} avisos de Salud"),
                               "note-title"))
            link = Gtk.Button(label=i18n.tr("Ver"), css_classes=["note-link"], halign=Gtk.Align.START)
            link.connect("clicked", lambda _: self.instance_show("salud"))
            texts.append(link)
            warn.append(texts)
            column.append(warn)
        return column

    def tab_screenshots(self, folder):
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, css_classes=["tab-body"])
        head = Gtk.Box(spacing=10)
        files = screenshots(folder)
        head.append(label(i18n.tr("1 captura") if len(files) == 1 else i18n.tr(f"{len(files)} capturas"), "muted"))
        head.append(Gtk.Box(hexpand=True))
        directory = folder / "game" / "screenshots"
        head.append(button("Abrir carpeta", lambda: motor.open_folder(directory if directory.is_dir() else folder)))
        body.append(head)
        if not files:
            body.append(label("Todavía no hay capturas. En el juego, apretá F2 para sacar una.", "empty-row"))
            return body
        grid = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4, min_children_per_line=4,
                           homogeneous=True, column_spacing=12, row_spacing=12, valign=Gtk.Align.START)
        for path in files[:60]:
            picture = Gtk.Picture.new_for_filename(str(path))
            picture.set_content_fit(Gtk.ContentFit.COVER)
            picture.set_can_shrink(True)
            picture.set_size_request(-1, 120)
            picture.set_overflow(Gtk.Overflow.HIDDEN)
            tile = Gtk.Button(css_classes=["shot"], tooltip_text=path.name)
            tile.set_child(picture)
            tile.connect("clicked", lambda _, p=path: Gio.AppInfo.launch_default_for_uri(p.as_uri(), None))
            tile.update_property([Gtk.AccessibleProperty.LABEL], [path.name])
            grid.append(tile)
        body.append(grid)
        return body

