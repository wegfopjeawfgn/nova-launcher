"""Biblioteca (inicio) del rediseño 1.18: encabezado, portada de «Seguí donde dejaste», filtros y grilla o lista."""
import os
from pathlib import Path
import threading
import time

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk, Pango

import atajos
import biblioteca
import errores
import i18n
import inicio
import integraciones
import modanalisis
import motor
import pantalla_carga
import reparacion
import servidor_local
import respaldos
import tiempo
from iconos import Ico
from widgets import button, enter, hero_art, instance_art, label, thumb

FILTERS = (("all", "Todas"), ("favorites", "Favoritas"), ("mods", "Con mods"), ("vanilla", "Vanilla"))


def icon_button(name, action, tip, css=None, size=18):
    control = Gtk.Button(css_classes=["icon-button", *(css or [])], tooltip_text=tip, valign=Gtk.Align.CENTER)
    control.set_child(Ico(name, size))
    control.connect("clicked", lambda _: action())
    control.update_property([Gtk.AccessibleProperty.LABEL], [i18n.tr(tip)])
    return control


def icon_text_button(name, text, action, css=None):
    row = Gtk.Box(spacing=8)
    row.append(Ico(name, 16))
    row.append(label(text))
    control = button("", action, css)
    control.set_child(row)
    control.set_valign(Gtk.Align.CENTER)
    control.update_property([Gtk.AccessibleProperty.LABEL], [i18n.tr(text)])
    return control


def loader_label(instance):
    if instance.get("client") == "pomme":
        return "Cliente Pomme"
    return motor.LOADERS[instance["loader"]]


class BibliotecaMixin:
    # ---- construcción ----
    def build_library(self, main):
        self.library_mode = "all"
        head = Gtk.Box(spacing=10, valign=Gtk.Align.END)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        titles.append(label("Biblioteca", "heading"))
        self.library_count = label("", "page-sub")
        titles.append(self.library_count)
        head.append(titles)
        head.append(icon_text_button("upload", "Importar", lambda: self.add_instance(import_only=True)))
        head.append(icon_text_button("plus", "Nueva instancia", self.add_instance))
        main.append(head)
        self.details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)  # la portada
        main.append(self.details)
        section = Gtk.Box(spacing=16, margin_top=6)
        section.append(label("Tus instancias", "section-title"))
        self.filter_buttons = {}
        chips = Gtk.Box(css_classes=["seg", "filter-seg"], valign=Gtk.Align.CENTER)
        for key, title in FILTERS:
            chip = Gtk.Button(css_classes=["seg-button"])
            row = Gtk.Box(spacing=6)
            row.append(label(title))
            count = label("", "seg-count")
            row.append(count)
            chip.set_child(row)
            chip.connect("clicked", lambda _, k=key: self.set_library_mode(k))
            chip.update_property([Gtk.AccessibleProperty.LABEL], [i18n.tr(title)])
            chips.append(chip)
            self.filter_buttons[key] = (chip, count)
        section.append(chips)
        section.append(Gtk.Box(hexpand=True))
        self.order_menu = Gtk.DropDown.new_from_strings([i18n.tr("Orden: Última partida"), i18n.tr("Orden: Nombre")])
        self.order_menu.add_css_class("order-menu")
        self.order_menu.set_valign(Gtk.Align.CENTER)
        self.order_menu.set_selected(1 if self.preferences["alphabetical"] else 0)
        self.order_menu.connect("notify::selected", self.order_changed)
        section.append(self.order_menu)
        view = Gtk.Box(css_classes=["seg", "view-seg"], valign=Gtk.Align.CENTER)
        self.view_buttons = {}
        for key, icon, tip in (("grid", "grid", "Ver en grilla"), ("list", "filter", "Ver en lista")):
            toggle = Gtk.Button(css_classes=["seg-button", "seg-icon"], tooltip_text=tip)
            toggle.set_child(Ico(icon, 16))
            toggle.connect("clicked", lambda _, k=key: self.set_library_view(k))
            toggle.update_property([Gtk.AccessibleProperty.LABEL], [i18n.tr(tip)])
            view.append(toggle)
            self.view_buttons[key] = toggle
        section.append(view)
        self.library_section = section
        main.append(section)
        self.cards = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4,
                                 min_children_per_line=4, homogeneous=True, column_spacing=16, row_spacing=16,
                                 valign=Gtk.Align.START)
        main.append(self.cards)
        self.compact = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        main.append(self.compact)
        self.library_layout = None
        self.hero_folder = None
        self.health = {}
        return head, self.details, section

    def set_library_mode(self, key):
        self.library_mode = key
        self.refresh()

    def set_library_view(self, key):
        self.preferences = {**self.preferences, "compact": key == "list"}
        motor.save(motor.ROOT / "settings.json", self.preferences)
        self.refresh()

    def order_changed(self, dropdown, _):
        alphabetical = dropdown.get_selected() == 1
        if alphabetical != bool(self.preferences["alphabetical"]):
            self.preferences = {**self.preferences, "alphabetical": alphabetical}
            motor.save(motor.ROOT / "settings.json", self.preferences)
            self.refresh()

    # ---- datos ----
    def last_played_folder(self, instances):
        recent = self.library.get("recent", {})
        stamped = [(when, folder) for folder, entry in instances.items()
                   for when in [recent.get(folder.name)]
                   if isinstance(when, (int, float)) and not isinstance(when, bool)]
        return max(stamped, key=lambda item: item[0])[1] if stamped else None

    def refresh(self):
        self.instances = {
            config.parent: {**motor.DEFAULTS, **motor.read(config, {})}
            for config in sorted((motor.ROOT / "instances").glob("*/instance.json"))
        }
        favorites = self.library.get("favorites", [])
        recent = self.library.get("recent", {})
        query = self.library_query.get_text().strip().casefold()
        mode = self.library_mode

        def count_mods(folder):
            return len(biblioteca.content_files(folder, "mod"))

        matches = {folder: entry for folder, entry in self.instances.items() if query in entry["name"].casefold()}
        counts = {"all": len(matches),
                  "favorites": sum(1 for folder in matches if folder.name in favorites),
                  "mods": sum(1 for folder in matches if count_mods(folder)),
                  "vanilla": sum(1 for folder, entry in matches.items() if entry["loader"] == "vanilla"
                                 and entry.get("client") != "pomme" and not count_mods(folder))}
        for key, (chip, number) in self.filter_buttons.items():
            number.set_text(str(counts[key]))
            (chip.add_css_class if key == mode else chip.remove_css_class)("seg-active")
        visible = {folder: entry for folder, entry in matches.items()
                   if mode == "all"
                   or (mode == "favorites" and folder.name in favorites)
                   or (mode == "mods" and count_mods(folder))
                   or (mode == "vanilla" and entry["loader"] == "vanilla" and entry.get("client") != "pomme"
                       and not count_mods(folder))}
        if self.preferences["alphabetical"]:
            visible = dict(sorted(visible.items(), key=lambda item: item[1]["name"].casefold()))
        else:  # última partida primero; lo que nunca se jugó va después, por nombre
            visible = dict(sorted(visible.items(), key=lambda item: (-(recent.get(item[0].name) or 0)
                                                                      if isinstance(recent.get(item[0].name), (int, float)) else 0,
                                                                      item[1]["name"].casefold())))
        self.visible_instances = visible
        total = len(self.instances)
        played = tiempo.total(self.library)
        warnings = sum(self.health.values())
        self.library_count.set_text(
            i18n.tr("1 instancia" if total == 1 else f"{total} instancias")
            + (i18n.tr(f" · {tiempo.short(played)} jugadas") if played else "")
            + (i18n.tr(f" · {warnings} avisos en Salud" if warnings != 1 else " · 1 aviso en Salud") if warnings else ""))
        if self.selected not in self.instances:
            self.selected = next((folder for folder in self.instances
                                  if folder.name == self.library.get("selected")), next(iter(self.instances), None))
        # la portada sigue la última partida; sin partidas, la instancia elegida
        self.hero_target = self.last_played_folder(self.instances) or self.selected
        compact = bool(self.preferences["compact"]) or len(visible) > 12
        for key, toggle in self.view_buttons.items():
            (toggle.add_css_class if (key == "list") == compact else toggle.remove_css_class)("seg-active")
        layout = (compact, self.hero_target, tuple(
            (folder, entry["name"], entry["version"], entry["loader"], entry["artwork"], entry.get("cover"),
             folder.name in favorites) for folder, entry in visible.items()))
        if layout != self.library_layout:
            for container in (self.cards, self.compact):
                while child := container.get_first_child():
                    container.remove(child)
            self.library_layout = layout
            self.cards.set_visible(bool(visible) and not compact)
            self.compact.set_visible(bool(visible) and compact)
            if compact:
                self.render_list()
            else:
                self.render_cards()
        self.render_hero(self.details)
        self.library_section.set_visible(bool(self.instances))
        self.update_home()

    # ---- portada ----
    def render_hero(self, details):
        details.remove_css_class("empty-state")
        while child := details.get_first_child():
            details.remove(child)
        folder = self.hero_target
        if folder is None or folder not in self.instances:
            details.add_css_class("empty-state")
            details.append(label("Tu biblioteca está vacía", "subheading"))
            hint = label("Creá una instancia de Minecraft Java o importá un modpack.", "muted")
            hint.set_wrap(True)
            details.append(hint)
            actions = Gtk.Box(spacing=8, margin_top=8)
            actions.append(button("Crear mi primera instancia", self.add_instance, "primary"))
            actions.append(button("Importar un modpack", lambda: self.add_instance(import_only=True)))
            details.append(actions)
            return
        instance = self.instances[folder]
        hero = Gtk.Overlay(css_classes=["hero"])
        hero.set_overflow(Gtk.Overflow.HIDDEN)
        hero.set_child(hero_art(instance, 232))
        hero.add_overlay(Gtk.Box(css_classes=["hero-shade"]))
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, valign=Gtk.Align.CENTER,
                          halign=Gtk.Align.START, css_classes=["hero-content"])
        hero.add_overlay(content)
        recent = self.library.get("recent", {}).get(folder.name)
        if isinstance(recent, (int, float)) and not isinstance(recent, bool):
            chip = Gtk.Box(spacing=6, css_classes=["chip", "chip-dark"], halign=Gtk.Align.START, margin_bottom=4)
            chip.append(Ico("clock", 13))
            chip.append(label(i18n.tr("Seguí donde dejaste") + " · " + inicio.when_text(time.time(), recent)))
            content.append(chip)
        name = label(instance["name"], "hero-title")
        name.set_ellipsize(Pango.EllipsizeMode.END)
        name.set_tooltip_text(instance["name"])
        content.append(name)
        content.append(label(self.meta_line(folder, instance), "hero-meta"))
        actions = Gtk.Box(spacing=10, css_classes=["hero-actions"])
        play = Gtk.Button(css_classes=["primary", "play-button"], valign=Gtk.Align.CENTER)
        play_content = Gtk.Box(spacing=10)
        play_content.append(Ico("play", 20, solid=True))
        self.play_label = label(self.launch_stage or "Jugar")
        play_content.append(self.play_label)
        play.set_child(play_content)
        play.connect("clicked", lambda _: self.play_instance(folder))
        if self.launch_stage:
            play.add_css_class("launching")
        play.update_property([Gtk.AccessibleProperty.LABEL], ["Jugar"])
        play.set_sensitive(not self.busy and not self.parallel)
        actions.append(play)
        actions.append(button("Abrir instancia", lambda: self.open_instance(folder)))
        actions.append(self.menu_button(folder, instance))
        content.append(actions)
        backup = self.backup_chip(folder)
        if backup:
            backup.set_halign(Gtk.Align.END)
            backup.set_valign(Gtk.Align.END)
            backup.add_css_class("hero-backup")
            hero.add_overlay(backup)
        details.append(hero)
        if self.hero_folder != folder:  # escribir en la búsqueda reconstruye la portada: solo anima una nueva
            enter(hero)
        self.hero_folder = folder

    def meta_line(self, folder, instance):
        parts = [f"Minecraft {instance['version']}"]
        if instance.get("client") == "pomme":
            parts = [f"Minecraft {instance['version']}", "Pomme · Rust"]
        elif instance["loader"] != "vanilla":
            parts.append(f"{motor.LOADERS[instance['loader']]} {instance['loader_version']}".strip())
        else:
            parts.append("Vanilla")
        mods = 0 if instance.get("client") == "pomme" else len(biblioteca.content_files(folder, "mod"))
        if mods:
            parts.append(i18n.tr("1 mod" if mods == 1 else f"{mods} mods"))
        parts.append(f"{instance['memory']} GB")
        return "  ·  ".join(parts)

    def backup_chip(self, folder):
        """Último respaldo de esta instancia. «Íntegro» solo si la página de Respaldos ya lo verificó en esta sesión."""
        found = self.last_backups().get(folder.name)
        if not found:
            return None
        verified = self.backup_state.get(found["folder"].name)
        chip = Gtk.Box(spacing=6, css_classes=["chip", "chip-dark"])
        chip.append(Ico("shield", 13))
        when = respaldos_ago(found["created"])
        text = {"ok": "Respaldo íntegro", "dañado": "Respaldo dañado"}.get(verified, "Último respaldo")
        chip.append(label(f"{i18n.tr(text)} · {when}" if when else i18n.tr(text)))
        return chip

    def last_backups(self):
        """{id de instancia de origen: respaldo más reciente}, con un minuto de caché."""
        now = time.monotonic()
        cache = getattr(self, "backup_cache", None)
        if cache and now - cache[0] < 60:
            return cache[1]
        found = {}
        for item in respaldos.list_backups():
            found.setdefault(Path(item["source"]).name if item["source"] else "", item)
        self.backup_cache = (now, found)
        return found

    # ---- grilla y lista ----
    def render_cards(self):
        for index, (folder, instance) in enumerate(self.visible_instances.items()):
            self.cards.append(self.instance_card(folder, instance, index))
        create = Gtk.Button(css_classes=["card-new"])
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, halign=Gtk.Align.CENTER,
                          valign=Gtk.Align.CENTER)
        content.append(Ico("plus", 22))
        content.append(label("Nueva instancia", "card-new-title"))
        content.append(label("o soltá un .mrpack o .zip acá", "card-meta"))
        create.set_child(content)
        create.connect("clicked", lambda _: self.add_instance())
        create.update_property([Gtk.AccessibleProperty.LABEL], ["Nueva instancia"])
        self.cards.append(create)

    def instance_card(self, folder, instance, index):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["inst-card"], focusable=True)
        if folder == self.hero_target:
            card.add_css_class("selected")
        art = Gtk.Overlay()
        art.set_child(instance_art(instance, -1, 118))
        if folder.name in self.library.get("favorites", []):
            chip = Gtk.Box(spacing=5, css_classes=["chip", "chip-dark"], halign=Gtk.Align.START,
                           valign=Gtk.Align.START, margin_start=10, margin_top=10)
            chip.append(Ico("star", 12))
            chip.append(label("Favorita"))
            art.add_overlay(chip)
        play = icon_button("play", lambda: self.play_instance(folder), "Jugar", ["card-play"], 14)
        play.get_child().solid = True
        play.set_halign(Gtk.Align.END)
        play.set_valign(Gtk.Align.END)
        play.set_margin_end(10)
        play.set_margin_bottom(10)
        play.set_sensitive(not self.busy and not self.parallel)
        art.add_overlay(play)
        card.append(art)
        info = Gtk.Box(spacing=6, css_classes=["inst-info"])
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1, hexpand=True, valign=Gtk.Align.CENTER)
        title = label(instance["name"], "card-label")
        title.set_ellipsize(Pango.EllipsizeMode.END)
        texts.append(title)
        mods = 0 if instance.get("client") == "pomme" else len(biblioteca.content_files(folder, "mod"))
        meta = f"{instance['version']} · {loader_label(instance)}" + (f" · {mods} mods" if mods else "")
        meta_label = label(meta, "card-meta")
        meta_label.set_ellipsize(Pango.EllipsizeMode.END)
        texts.append(meta_label)
        info.append(texts)
        info.append(self.menu_button(folder, instance, flat=True))
        card.append(info)
        click = Gtk.GestureClick()
        click.connect("released", lambda *_: self.open_instance(folder))
        card.add_controller(click)
        card.update_property([Gtk.AccessibleProperty.LABEL], [instance["name"]])
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", lambda _c, key, *_: (self.open_instance(folder), True)[1]
                     if key in (65293, 32) else False)
        card.add_controller(keys)
        if not self.library_query.get_text().strip():
            enter(card, min(index, 12) * 45)
        return card

    def render_list(self):
        for folder, instance in self.visible_instances.items():
            row = Gtk.Box(spacing=12, css_classes=["list-instance"], focusable=True)
            if folder == self.hero_target:
                row.add_css_class("selected")
            row.append(thumb(instance, 40))
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
            texts.append(label(instance["name"], "card-label-row"))
            texts.append(label(f"{instance['version']} · {loader_label(instance)}", "card-meta-row"))
            row.append(texts)
            played = tiempo.of(self.library, folder.name)
            if played:
                row.append(label(tiempo.short(played), "muted"))
            play = icon_text_button("play", "Jugar", lambda f=folder: self.play_instance(f), "tint")
            play.set_sensitive(not self.busy and not self.parallel)
            row.append(play)
            row.append(self.menu_button(folder, instance, flat=True))
            click = Gtk.GestureClick()
            click.connect("released", lambda *_, f=folder: self.open_instance(f))
            row.add_controller(click)
            row.update_property([Gtk.AccessibleProperty.LABEL], [instance["name"]])
            self.compact.append(row)

    def play_instance(self, folder):
        if self.busy or self.parallel:
            return
        self.selected = folder
        self.library["selected"] = folder.name
        self.save_library()
        self.play()

    # ---- inicio: subtítulo y dock ----
    def update_home(self):
        if not getattr(self, "dock_pulse", None):
            return
        names = {folder.name: data["name"] for folder, data in self.instances.items()}
        release = getattr(self, "available_release", None)
        cards = {item["key"]: item["text"] for item in inicio.summary(
            recent=self.library.get("recent", {}), names=names, now=time.time(),
            downloading=self.cancel_download is not None, queued=len(self.queue), account=None,
            update=release[0] if release else None)}
        self.dock_downloads.set_text(cards["downloads"].replace("Sin descargas", "Sin descargas en curso"))
        state = "run" if (self.busy or self.parallel or self.cancel_download is not None) else "ok"
        for key in ("run", "ok"):
            (self.dock_pulse.add_css_class if key == state else self.dock_pulse.remove_css_class)("pulse-" + key)
        last = self.last_backups()
        newest = max(last.values(), key=lambda item: item["created"], default=None)
        text = ""
        if newest:
            when = respaldos_ago(newest["created"])
            text = i18n.tr("Último respaldo") + f" · {newest['name']}" + (f", {when}" if when else "")
        self.dock_backup.set_text(text)
        self.dock_backup.set_visible(bool(text))
        self.library_badge.set_text(str(len(self.instances)))
        self.library_badge.set_visible(bool(self.instances))
        live = bool(servidor_local.running())
        self.server_badge.set_text("●" if live else "")
        self.server_badge.set_visible(live)

    # ---- salud: avisos reales por instancia ----
    def scan_health(self):
        """Cuenta en segundo plano los problemas confirmados de cada instancia (la misma revisión de Salud)."""
        def worker():
            found = {}
            for folder, instance in dict(self.instances).items():
                if instance.get("client") == "pomme":
                    continue
                try:
                    mods = modanalisis.analyze(folder / "game" / "mods", instance)
                    repairs = reparacion.diagnose(folder, instance)
                except Exception as error:  # una instancia dañada no debe romper el inicio
                    errores.record(error, "vistas_biblioteca.scan_health")
                    continue
                count = (sum(1 for item in mods if item["severity"] == "confirmado")
                         + sum(1 for item in repairs if item["severity"] != "info"))
                if count:
                    found[folder] = count
            GLib.idle_add(self.set_health, found)
        threading.Thread(target=worker, daemon=True).start()

    def set_health(self, found):
        self.health = found
        total = sum(found.values())
        self.health_badge.set_text(str(total) if total else "")
        self.health_badge.set_visible(bool(total))
        self.refresh()
        return False

    # ---- menú de acciones de la instancia ----
    def menu_button(self, folder, instance, flat=False):
        more = Gtk.MenuButton(css_classes=["icon-button", "menu-trigger"] + (["flat-menu"] if flat else []),
                              tooltip_text="Más acciones", valign=Gtk.Align.CENTER)
        more.set_child(Ico("dots", 18))
        more.update_property([Gtk.AccessibleProperty.LABEL], [i18n.tr("Más acciones")])
        popover = Gtk.Popover()
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
                                      max_content_height=420, min_content_width=270)
        menu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, css_classes=["action-menu"])
        scroller.set_child(menu)
        popover.set_child(scroller)
        popover.connect("show", lambda *_: scroller.set_max_content_height(
            max(220, min(560, self.window.get_height() - 190))))
        more.set_popover(popover)
        self.fill_menu(menu, popover, folder, instance)
        return more

    def fill_menu(self, menu, popover, folder, instance):
        def group(title):
            if menu.get_first_child() is not None:
                menu.append(Gtk.Separator(css_classes=["menu-separator"]))
            menu.append(label(title, "menu-caption"))

        def add_item(control):
            child = control.get_child()
            if isinstance(child, Gtk.Label):
                child.set_xalign(0)
                child.set_hexpand(True)
            menu.append(control)

        def add_action(title, action, style=None):
            def activate():
                popover.popdown()
                action()
            control = button(title, activate, style)
            control.set_sensitive(not self.busy)
            add_item(control)

        favorite = folder.name in self.library.get("favorites", [])
        group("JUGAR")
        add_action("Quitar de favoritas" if favorite else "Marcar como favorita",
                   lambda: self.toggle_favorite(folder))
        if instance.get("client") == "pomme":
            add_action("Actualizar o reinstalar Pomme", self.install_pomme)
        alternate = button("Jugar con otra cuenta", lambda: (popover.popdown(), self.play_parallel(folder)))
        alternate.set_sensitive(not self.parallel and (not self.busy or
                                (self.running and self.running[0] == folder)))
        add_item(alternate)
        add_action("Sesiones de juego", self.show_sessions)
        add_action("Jugar con cuenta offline", lambda: (self.select(folder), self.play(offline=True)))
        group("CONTENIDO")
        add_action("Salud y mods", lambda: self.show_health(folder))
        add_action("Contenido instalado", lambda: biblioteca.open_installed(self, folder))
        add_action("Importar archivos del equipo", lambda: self.import_files(folder=folder))
        add_action("Mundos", lambda: self.show_worlds(folder))
        add_action("Java y memoria", lambda: self.show_java(folder, instance))
        add_action("Ver registro", lambda: self.open_log(folder))
        add_action("Abrir carpeta", lambda: motor.open_folder(folder))
        group("INSTANCIA")
        add_action("Duplicar instancia", lambda: self.copy_instance(folder, "duplicate"))
        add_action("Crear respaldo", lambda: self.copy_instance(folder, "backup"))
        add_action("Exportar instancia", lambda: self.export_instance(folder))
        add_action("Exportar perfil", lambda: self.export_profile(folder))
        if not Path("/.flatpak-info").exists():  # un sandbox no puede exportar lanzadores
            add_action("Crear atajo en el menú Inicio" if os.name == "nt" else "Crear atajo en el menú",
                       lambda: self.create_shortcut(folder, instance["name"]))
        add_action("Reparar instalación", lambda: self.repair_instance(folder, instance))
        if instance["loader"] in ("fabric", "quilt"):
            full_branding = pantalla_carga.logo_supported(instance)
            if pantalla_carga.status(folder) == "on":
                add_action("Quitar pantalla de carga Nova", lambda: integraciones.run(
                    self, self.window, "Pantalla de carga",
                    lambda: integraciones.remove_colors(folder),
                    "Listo: la pantalla de carga vuelve a como estaba antes de Nova."))
            else:
                title = "Pantalla de carga Nova" if full_branding else "Colores Nova en la carga"
                add_action(title, lambda: integraciones.run(
                    self, self.window, "Pantalla de carga",
                    lambda: integraciones.apply_colors(folder, instance),
                    "Pantalla Nova preparada para el próximo inicio de Minecraft." if full_branding else
                    "Colores de Nova aplicados. Se ven al iniciar Minecraft."))
        menu.append(Gtk.Separator(css_classes=["menu-separator"]))
        add_action("Eliminar instancia", lambda: self.remove_instance(folder, instance["name"]), "danger")


def respaldos_ago(created):
    """«hace 3 días» desde la fecha de un respaldo (texto ISO de backup.json); vacío si no se puede leer."""
    from datetime import datetime
    try:
        stamp = datetime.fromisoformat(created).timestamp()
    except (TypeError, ValueError):
        return ""
    return inicio.ago(time.time() - stamp)
