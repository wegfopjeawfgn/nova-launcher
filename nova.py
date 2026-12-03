"""Nova Launcher desktop window for GTK 4."""
import hashlib
import os
from pathlib import Path
import re
import sys
import threading
import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import GLib, Gdk, GdkPixbuf, Gio, Gtk, Pango

import errores
import actualizaciones
import atajos
import biblioteca
import consola
import historial
import cuenta_instancia
import integraciones
import lanzamiento
import motor
import plantillas
import pantalla_carga
import estadisticas
import i18n
import inicio
import reparacion
import respaldos
import servidor_gestion
import servidor_local
import tiempo
import uso
import widgets
from iconos import Ico
from widgets import (resolution_field, instance_art, hero_art, enter, label, button, feature_button,
                     content_tile, stat_tile, default_cover, HERE)
from vistas_biblioteca import BibliotecaMixin
from vistas_instancia import InstanciaMixin
from vistas_cuentas import CuentasMixin
from vistas_paginas import PaginasMixin
from vistas_juegos import JuegosMixin
from vistas_lanzamiento import LanzamientoMixin
from vistas_salud import SaludMixin
from vistas_java import java_picker
from vistas_perfiles import PerfilesMixin
from vistas_curseforge import CurseForgeMixin
from vistas_estadisticas import EstadisticasMixin
from vistas_importar import ImportarMixin
from vistas_archivos import ArchivosMixin
from vistas_pomme import PommeMixin
from vistas_servidores import ServidoresMixin
from vistas_servidor_local import ServidorLocalMixin
from vistas_servidor_extra import ServidorExtraMixin
from vistas_descargas import DescargasMixin
from vistas_sesiones import SesionesMixin
from vistas_actualizar import ActualizarMixin
from vistas_respaldos import RespaldosMixin


class Nova(
    BibliotecaMixin,
    InstanciaMixin,
    PaginasMixin,
    JuegosMixin,
    LanzamientoMixin,
    SaludMixin,
    PerfilesMixin,
    CurseForgeMixin,
    EstadisticasMixin,
    CuentasMixin,
    ImportarMixin,
    ArchivosMixin,
    PommeMixin,
    ServidoresMixin,
    ServidorLocalMixin,
    ServidorExtraMixin,
    DescargasMixin,
    SesionesMixin,
    ActualizarMixin,
    RespaldosMixin,
    Gtk.Application,
):
    def __init__(self):
        super().__init__(application_id="io.nova.launcher",
                         flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.add_main_option("jugar", 0, GLib.OptionFlags.NONE, GLib.OptionArg.STRING,
                             "Iniciar una instancia por su identificador", "ID")
        self.window = None
        self.selected = None
        self.busy = False
        self.parallel = False
        self.running = None
        self.second_session = None
        self.download_progress = "Sin descargas recientes."
        self.cancel_download = None
        self.download_view = None
        self.history = historial.History(motor.ROOT / "downloads-history.json")
        self.retries = {}
        self.queue = []
        self.history_view = None
        self.launch_stage = ""
        self.backup_state = {}
        self.versions = []
        self.microsoft = None
        self.microsoft_active = False

    def do_command_line(self, command_line):
        options = command_line.get_options_dict().end().unpack()
        self.activate()
        target = options.get("jugar")
        if target:
            GLib.timeout_add(600, self.play_from_shortcut, target)
        return 0

    def play_from_shortcut(self, instance_id):
        folder = motor.ROOT / "instances" / instance_id
        if not atajos.valid_instance_id(instance_id) or folder not in getattr(self, "instances", {}):
            self.status.set_text("El atajo apunta a una instancia que ya no existe.")
        elif self.busy or self.parallel:
            self.status.set_text("Nova está ocupada. Esperá a que termine la operación actual.")
        else:
            self.choose_game("minecraft", save=False)
            self.selected = folder
            self.refresh()
            self.play()
        return False

    def do_activate(self):
        if self.window:
            self.window.present()
            return
        if os.name == "nt":  # Windows no trae Noto Sans; sin ella GTK cae en una «Sans» genérica
            try:
                gi.require_version("PangoCairo", "1.0")
                from gi.repository import PangoCairo
                PangoCairo.FontMap.get_default().add_font_file(str(HERE / "fonts" / "NotoSans.ttf"))
            except (AttributeError, ValueError, GLib.Error):
                pass  # Pango viejo o falta el archivo: el CSS cae en la fuente de respaldo
        self.css_provider = Gtk.CssProvider()
        self.css_provider.load_from_path(str(HERE / "nova.css"))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), self.css_provider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1
        )
        self.light_provider = Gtk.CssProvider()
        self.light_provider.load_from_path(str(HERE / "nova-light.css"))
        self.light_active = False
        self.window = Gtk.ApplicationWindow(application=self, title="Nova Launcher",
                                            default_width=1150, default_height=730)
        self.window.add_css_class("nova-main")
        self.window.set_icon_name("io.nova.launcher")
        keys = Gtk.ShortcutController(scope=Gtk.ShortcutScope.MANAGED)
        keys.add_shortcut(Gtk.Shortcut.new(
            Gtk.ShortcutTrigger.parse_string("<Control>f"),
            Gtk.CallbackAction.new(lambda *_: self.library_query.grab_focus()),
        ))
        keys.add_shortcut(Gtk.Shortcut.new(
            Gtk.ShortcutTrigger.parse_string("<Control>o"),
            Gtk.CallbackAction.new(lambda *_: self.import_files()),
        ))
        keys.add_shortcut(Gtk.Shortcut.new(
            Gtk.ShortcutTrigger.parse_string("Escape"),
            Gtk.CallbackAction.new(lambda *_: self.current_page is not None and self.leave_page()),
        ))
        self.window.add_controller(keys)
        self.window.connect("close-request", lambda _: self.busy or self.parallel or self.servers_block_close())
        accounts = motor.read(motor.ROOT / "accounts.json", {"active": "", "profiles": []})
        self.preferences = {
            "memory": 4, "java": "", "resolution": "default", "console": False,
            "compact": False, "alphabetical": False, "launch_behavior": "keep", "launch_screen": True, "beta": False, "auto_backup_days": 0, "theme": "dark", "language": "es",
            **motor.read(motor.ROOT / "settings.json", {}),
        }
        i18n.set_language(self.preferences.get("language", "es"))
        i18n.install_gtk()
        self.apply_speed()
        self.release_repo = actualizaciones.repository(
            motor.read(HERE / "canal.json", {}).get("repository", "")
        )
        self.checking_release = False
        self.library = motor.read(motor.ROOT / "library.json", {})
        last = self.library.get("selected")
        if isinstance(last, str) and Path(last).name == last:
            self.selected = motor.ROOT / "instances" / last
        self.profile = accounts["active"]
        self.profiles = accounts["profiles"]
        import credenciales
        self.microsoft = credenciales.load_session()
        import nova_cuenta
        self.nova_account = nova_cuenta.load()
        titlebar = Gtk.HeaderBar(decoration_layout=":minimize,maximize,close")
        titlebar.add_css_class("nova-titlebar")
        self.library_query = Gtk.SearchEntry(placeholder_text="Buscar instancias, mods y ajustes", width_chars=40,
                                             max_width_chars=40, css_classes=["top-search"])
        search = Gtk.Overlay(css_classes=["search-box"], child=self.library_query)
        shortcut_hint = label("Ctrl K", "kbd")
        shortcut_hint.set_halign(Gtk.Align.END)
        shortcut_hint.set_valign(Gtk.Align.CENTER)
        shortcut_hint.set_margin_end(10)
        shortcut_hint.set_can_target(False)
        search.add_overlay(shortcut_hint)
        self.library_query.bind_property("visible", shortcut_hint, "visible")
        titlebar.set_title_widget(search)
        identity = Gtk.Box(spacing=10, css_classes=["brand-box"])
        logo = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(HERE / "nova-logo.svg"), 26, 26, True)
        identity.append(Gtk.Image.new_from_pixbuf(logo))
        identity.append(label("Nova Launcher", "brand"))
        titlebar.pack_start(identity)
        switch = Gtk.Box()
        self.game_switch = {}
        for key, name in (("minecraft", "Minecraft"), ("roblox", "Roblox")):
            tab = button("", lambda k=key: self.switch_game(k), "seg-button")
            row = Gtk.Box(spacing=7)
            row.append(Gtk.Box(css_classes=["game-dot", "dot-" + key], valign=Gtk.Align.CENTER))
            row.append(label(name))
            tab.set_child(row)
            tab.update_property([Gtk.AccessibleProperty.LABEL], [name])
            self.game_switch[key] = tab
            switch.append(tab)
        self.switch_pill = Gtk.Box(css_classes=["seg-pill"], halign=Gtk.Align.START, valign=Gtk.Align.CENTER,
                                   can_target=False)
        # the pill is the base layer and the buttons sit on top of it
        pill_frame = Gtk.Overlay(valign=Gtk.Align.CENTER, css_classes=["seg", "game-switch"], child=self.switch_pill)
        pill_frame.add_overlay(switch)
        pill_frame.set_measure_overlay(switch, True)
        self.switch_box = pill_frame
        self.pill_now = None
        titlebar.pack_start(pill_frame)
        self.accounts = Gtk.MenuButton(css_classes=["account-switcher"])
        titlebar.pack_end(self.accounts)
        self.window.set_titlebar(titlebar)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        frame = Gtk.Overlay()
        frame.set_child(outer)
        drop_hint = self.drop_hint()
        self.frame_overlay = frame
        frame.add_overlay(drop_hint)
        self.setup_launch_screen(frame)
        self.window.set_child(frame)
        self.setup_drop(self.window, drop_hint)
        shell = Gtk.Box(vexpand=True)
        outer.append(shell)
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, css_classes=["sidebar"])
        nav = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, vexpand=True)
        self.nav_box = nav
        sidebar.append(nav)
        self.nav_items = []

        def add(title, icon, action, active=False):
            item = self.nav_button(title, icon, action, active=active)
            self.nav_items.append(item)
            nav.append(item)
            return item.badge

        def caption(text):
            nav.append(label(i18n.tr(text), "nav-caption"))

        # Nueve filas, siempre a la vista: Biblioteca, Descubrir y Skins; Multijugador; Cuidado.
        self.library_badge = add("Biblioteca", "grid", lambda: (self.leave_page(), scroll.get_vadjustment().set_value(0)), True)
        add("Descubrir", "compass", self.browse)
        add("Skins", "shirt", self.open_skins)
        caption("MULTIJUGADOR")
        add("Servidores", "globe", self.open_servers)
        self.server_badge = add("Mi servidor", "server", self.show_local_servers)
        caption("CUIDADO")
        self.health_badge = add("Salud", "pulse", lambda: self.show_health(self.health_target()))
        self.health_badge.add_css_class("alert")
        add("Respaldos", "shield", self.show_backups)
        add("Descargas", "download", self.show_downloads)
        add("Estadísticas", "chart", self.show_statistics)
        # One card: version and update state on the left, settings gear on the right.
        self.release_card = Gtk.Box(spacing=4, css_classes=["me-card"])
        info = Gtk.Box(spacing=10)
        logo_tile = Gtk.Box(css_classes=["me-logo"], halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        logo_tile.append(Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(
            str(HERE / "nova-logo.svg"), 22, 22, True)))
        logo_tile.get_first_child().set_hexpand(True)
        info.append(logo_tile)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        texts.append(label(f"Nova {actualizaciones.VERSION}", "me-title"))
        note_row = Gtk.Box(spacing=4)
        self.release_note = label("Al día", "me-note")
        note_row.append(self.release_note)
        note_row.append(label("·", "me-note"))
        news = Gtk.Button(label="Novedades", css_classes=["me-link"], valign=Gtk.Align.CENTER)
        news.connect("clicked", lambda _: self.show_news())
        note_row.append(news)
        texts.append(note_row)
        info.append(texts)
        info.set_hexpand(True)
        tap = Gtk.GestureClick()
        tap.connect("released", lambda *_: self.release_details())
        info.add_controller(tap)
        self.release_card.append(info)
        gear = Gtk.Button(css_classes=["me-gear"], tooltip_text="Ajustes", valign=Gtk.Align.CENTER)
        gear.set_child(Ico("gear", 18))
        gear.connect("clicked", lambda _: self.global_settings())
        gear.update_property([Gtk.AccessibleProperty.LABEL], ["Ajustes"])
        self.release_card.append(gear)
        sidebar.append(self.release_card)
        self.sidebar = sidebar
        sidebar.set_hexpand(False)  # the footer card expands; the sidebar must not
        # 224 px fijos: sin este marco, el ancho natural de las filas ensancha el lateral
        shell.append(Gtk.ScrolledWindow(child=sidebar, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                        vscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_width=True,
                                        min_content_width=224, max_content_width=224, hexpand=False))
        scroll = Gtk.ScrolledWindow(hexpand=True, vexpand=True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        panel = Gtk.Box(hexpand=True, css_classes=["content-panel"])
        panel.set_overflow(Gtk.Overflow.HIDDEN)
        panel.append(self.setup_pages(scroll))
        shell.append(panel)
        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        main.add_css_class("main")
        scroll.set_child(main)
        library_header, hero_box, section = self.build_library(main)
        # Dock de actividad (40 px): lo que pasa ahora, descargas y el último respaldo. Reemplaza la barra de estado.
        self.status = label("Listo", "dock-text")
        self.status.set_ellipsize(Pango.EllipsizeMode.END)
        self.dock_pulse = Gtk.Box(css_classes=["dock-pulse", "pulse-ok"], valign=Gtk.Align.CENTER)
        statusbar = Gtk.Box(spacing=14, css_classes=["statusbar"])
        statusbar.append(self.dock_pulse)
        statusbar.append(self.status)
        self.dock_step = label("", "dock-text")
        self.dock_step.set_visible(False)
        statusbar.append(self.dock_step)
        self.dock_progress = Gtk.ProgressBar(css_classes=["dock-bar"], valign=Gtk.Align.CENTER, visible=False)
        statusbar.append(self.dock_progress)
        statusbar.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL, css_classes=["dock-sep"]))
        self.dock_downloads = label("Sin descargas en curso", "dock-text")
        statusbar.append(self.dock_downloads)
        self.queue_label = label("", "dock-text")
        statusbar.append(self.queue_label)
        self.failure_log = button("Ver registro", lambda: consola.open_console(self.window, self.failed_log),
                                  "dock-link")
        self.failure_log.set_visible(False)
        statusbar.append(self.failure_log)
        self.failure_fix = button("Corregir", self.fix_failure, "dock-link")
        self.failure_fix.set_visible(False)
        self.failure_action = None
        statusbar.append(self.failure_fix)
        statusbar.append(Gtk.Box(hexpand=True))
        self.dock_backup = label("", "dock-text")
        statusbar.append(self.dock_backup)
        self.dock = statusbar
        outer.append(statusbar)
        self.library_query.connect("search-changed", lambda _: self.refresh())
        self.update_accounts()
        if widgets.motion_enabled():
            widgets.intro_delay[0] = widgets.ms(1750)
            GLib.timeout_add(widgets.ms(3200), lambda: (widgets.intro_delay.__setitem__(0, 0), False)[1])
        self.refresh()
        self.scan_health()
        self.apply_theme()
        self.setup_games()
        self.play_intro(frame, nav, [library_header, hero_box, section])
        self.window.present()
        servidor_local.adopt_all()
        servidor_local.STOP_HOOKS.append(lambda sid: threading.Thread(target=servidor_gestion.on_stopped, args=(sid,), daemon=True).start())
        GLib.timeout_add_seconds(60, self.server_backups_tick)
        self.refresh_nova()
        GLib.timeout_add_seconds(30, self.auto_backup)
        self.versions = motor.read(motor.ROOT / "versions.json", [])
        threading.Thread(target=self.load_versions, daemon=True).start()
        if self.preferences.get("release_repo", self.release_repo):
            self.check_release()
        self.usage_count()

    def server_backups_tick(self):
        """Every minute, make the scheduled world backups of local servers that are running."""
        threading.Thread(target=servidor_gestion.auto_backups, daemon=True).start()
        return True

    def usage_count(self):
        """Ask once whether to join the anonymous usage count; if yes, send at most one ping a day."""
        if self.preferences.get("usage") is None:
            GLib.timeout_add_seconds(3, self.ask_usage)
        elif self.preferences["usage"]:
            ping = uso.due()
            if ping:
                threading.Thread(target=uso.send, args=(ping,), daemon=True).start()

    def ask_usage(self):
        dialog = Gtk.Dialog(title="Contar esta instalación", transient_for=self.window, modal=True, default_width=460)
        dialog.add_button("No, gracias", Gtk.ResponseType.CANCEL)
        dialog.add_button("Sí, contar", Gtk.ResponseType.OK).add_css_class("primary")
        box = dialog.get_content_area()
        box.add_css_class("menu")
        box.set_spacing(10)
        box.append(label("¿Ayudás a contar cuánta gente usa Nova?", "subheading"))
        for text in ("Una vez al día Nova envía un número al azar, su versión y tu sistema (Linux o Windows). "
                     "Nada más: ni tu nombre, ni tu cuenta, ni tus instancias.",
                     "Podés cambiarlo cuando quieras en Ajustes."):
            line = label(text, "muted")
            line.set_wrap(True)
            box.append(line)

        def respond(_, response):
            dialog.destroy()
            self.set_usage(response == Gtk.ResponseType.OK)

        dialog.connect("response", respond)
        dialog.present()
        return False

    def set_usage(self, enabled):
        self.preferences = {**self.preferences, "usage": enabled}
        motor.save(motor.ROOT / "settings.json", self.preferences)
        if enabled:
            self.usage_count()
        else:
            uso.forget()

    def create_shortcut(self, folder, name):
        try:
            atajos.create(folder, name)
        except (OSError, RuntimeError, ValueError) as error:
            self.status.set_text(f"No se pudo crear el atajo: {error}")
        else:
            self.status.set_text(f"Atajo creado · buscá «{name} · Nova» en el menú Inicio." if os.name == "nt" else
                                 f"Atajo creado · buscá «{name} · Nova» en el menú de aplicaciones.")

    def copy_instance(self, folder, mode):
        def task():
            result = respaldos.copy_instance(folder, mode)
            if mode != "backup":
                GLib.idle_add(setattr, self, "selected", result)

        title, message = {
            "duplicate": ("Duplicar instancia", "Instancia duplicada."),
            "backup": ("Crear respaldo", "Respaldo guardado. Podés abrirlo desde Respaldos."),
            "restore": ("Restaurar respaldo", "Respaldo restaurado como instancia nueva."),
        }[mode]
        integraciones.run(self, self.window, title, task, message)





    def apply_speed(self):
        """Animation speed from Ajustes: soft, medium or fast. The CSS durations are rewritten, the code ones use widgets.ms()."""
        key = self.preferences.get("animations")
        widgets.speed[0] = widgets.SPEEDS.get(key, 1.0)
        if widgets.speed[0] != 1.0 or getattr(self, "speed_applied", False):
            css = widgets.scale_css((HERE / "nova.css").read_text(encoding="utf-8"))
            if hasattr(self.css_provider, "load_from_string"):  # GTK 4.12+
                self.css_provider.load_from_string(css)
            else:
                self.css_provider.load_from_data(css.encode("utf-8"))
            self.speed_applied = True
        if hasattr(self, "page_stack"):
            self.page_stack.set_transition_duration(widgets.ms(200))

    def apply_theme(self):
        light = self.preferences.get("theme") == "light"
        Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", not light)
        if light and not self.light_active:
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(), self.light_provider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 2)
        elif not light and self.light_active:
            Gtk.StyleContext.remove_provider_for_display(Gdk.Display.get_default(), self.light_provider)
        self.light_active = light

    @staticmethod
    def header_button(title, icon, action, style=None):
        content = Gtk.Box(spacing=8)
        content.append(Gtk.Image.new_from_icon_name(icon))
        content.append(label(title))
        control = button("", action, style)
        control.set_child(content)
        control.set_valign(Gtk.Align.CENTER)
        control.update_property([Gtk.AccessibleProperty.LABEL], [title])
        return control

    @staticmethod
    def nav_button(title, icon, action, active=False):
        control = button("", action, "nav-button")
        row = Gtk.Box(spacing=12)
        row.append(Ico(icon, 18))
        row.append(label(i18n.tr(title)))
        badge = label("", "nav-badge")
        badge.set_hexpand(True)
        badge.set_xalign(1)
        badge.set_visible(False)
        row.append(badge)
        control.set_child(row)
        control.badge = badge
        control.update_property([Gtk.AccessibleProperty.LABEL], [i18n.tr(title)])
        if active:
            control.add_css_class("nav-active")
        return control

    def health_target(self):
        """La instancia con más avisos de Salud; sin avisos, la elegida."""
        worst = max(self.health, key=self.health.get, default=None) if self.health else None
        return worst or self.selected

    def form(self, title, field, value, submit, memory=None):
        dialog = Gtk.Dialog(title=title, transient_for=self.window, modal=True)
        dialog.add_button("Cancelar", Gtk.ResponseType.CANCEL)
        save = dialog.add_button("Guardar", Gtk.ResponseType.OK)
        save.add_css_class("primary")
        if isinstance(save.get_parent(), Gtk.Box):
            save.get_parent().set_spacing(8)
        dialog.set_default_response(Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.add_css_class("menu")
        box.set_spacing(10)
        box.append(label(field, "form-label"))
        entry = Gtk.Entry(text=value, width_chars=32, activates_default=True)
        box.append(entry)
        if memory is not None:
            entry.set_placeholder_text("Java administrado por Nova")
            box.append(label("Dejá el campo vacío para usar la versión que pide el juego.", "muted"))
            memory_row = Gtk.Box(spacing=16, css_classes=["settings-row"])
            memory_label = label("Memoria para nuevas instancias", "form-label")
            memory_label.set_hexpand(True)
            memory_row.append(memory_label)
            ram = Gtk.SpinButton.new_with_range(2, 32, 1)
            ram.set_value(memory)
            memory_row.append(ram)
            memory_row.append(label("GB", "muted"))
            box.append(memory_row)
        error = label("", "form-error")
        error.set_wrap(True)
        error.set_visible(False)
        box.append(error)

        def respond(_, response):
            if response == Gtk.ResponseType.OK:
                try:
                    submit(entry.get_text().strip(), ram.get_value_as_int() if memory is not None else None)
                except (OSError, ValueError) as exc:
                    error.set_text(str(exc))
                    error.set_visible(True)
                    return
            dialog.destroy()

        dialog.connect("response", respond)
        dialog.present()




    def add_instance(self, *, import_only=False):
        title = "Importar" if import_only else "Nueva instancia"
        chooser = Gtk.Window(title=title, transient_for=self.window,
                             modal=True, default_width=510, resizable=False)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, css_classes=["menu"])
        content.append(label(title, "subheading"))
        content.append(label("Elegí qué querés importar" if import_only else
                             "Elegí cómo querés empezar", "muted"))

        def choose(action):
            chooser.destroy()
            action()

        options = (
            ("◇   Personalizada", "Elegí la versión de Minecraft y el cargador.",
             lambda: self.instance_form(None)),
            ("↓   Buscar un modpack", "Descargá un pack completo desde Modrinth.",
             self.browse_packs),
            ("Importar Modrinth (.mrpack)", "Elegí un archivo .mrpack de Modrinth.",
             lambda: self.import_pack("mrpack")),
            ("Importar ZIP", "Abrí un ZIP de CurseForge o exportado desde Nova.",
             lambda: self.import_pack("zip")),
            ("Archivos del equipo", "Mods, texturas, shaders, paquetes de datos o un modpack. "
             "También podés arrastrarlos a la ventana.", self.import_files),
        )
        options += (("Importar desde Prism Launcher", "Copiá la instancia, sus mods y sus mundos.",
                     self.choose_prism),
                    ("Desde una plantilla", "Supervivencia, PvP, rendimiento y más, con ajustes razonables.",
                     self.show_templates),
                    ("Importar un perfil de Nova", "Archivo .json exportado desde otra instancia.",
                     self.import_profile))
        # Archivos del equipo (4), Prism (5) and perfil (7) when importing; everything but the files option otherwise.
        shown = (options[4], options[5], options[7]) if import_only else options[:4] + options[5:]
        for name, detail, action in shown:
            content.append(feature_button(name, detail, lambda run=action: choose(run)))
        chooser.set_child(content)
        self.show_page(chooser)


    def edit_settings(self):
        if self.selected:
            self.instance_form(self.selected)

    def instance_form(self, folder, preset=None):
        values = self.instances[folder] if folder else {
            **motor.DEFAULTS, "name": "", "memory": self.preferences["memory"], **(preset or {}),
        }
        dialog = Gtk.Dialog(title="Editar instancia" if folder else "Nueva instancia",
                            transient_for=self.window, modal=True)
        dialog.add_button("Cancelar", Gtk.ResponseType.CANCEL)
        dialog.add_button("Guardar", Gtk.ResponseType.OK).add_css_class("primary")
        box = dialog.get_content_area()
        box.set_spacing(0)
        scroller = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=22, css_classes=["form-page"])
        form.set_halign(Gtk.Align.START)
        card_width = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)  # every section card is as wide as the widest
        scroller.set_child(form)
        box.append(scroller)
        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        head.append(label("Editar instancia" if folder else "Nueva instancia", "subheading"))
        head.append(label("Nombre, versión, memoria y portada de esta instancia." if folder else
                          "Elegí cómo se llama y con qué versión de Minecraft juega.", "muted"))
        form.append(head)

        def section(title):
            group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            group.append(label(title, "form-section"))
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["form-card"])
            card_width.add_widget(card)
            group.append(card)
            form.append(group)
            return card

        def row(card, title, control, hint=None, width=None):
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
            return control

        identity = section("Instancia")
        game = section("Minecraft")
        performance = section("Rendimiento")
        java_card = section("Java")

        name = row(identity, "Nombre", Gtk.Entry(text=values["name"], max_length=40, placeholder_text="Mi instancia"), width=300)
        name.connect("activate", lambda _: dialog.response(Gtk.ResponseType.OK))
        notes = row(identity, "Nota", Gtk.Entry(text=values.get("notes", ""), max_length=160,
                                                 placeholder_text="Ej. Mundo cooperativo con amigos"),
                    hint="Un recordatorio corto. Se ve debajo del banner.", width=300)
        cover = values.get("cover", "")
        pending = None
        preview = instance_art({**values, "artwork": values.get("artwork", 0)}, width=192, height=108)
        cover_controls = Gtk.Box(spacing=14)
        cover_controls.append(preview)
        cover_buttons = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, valign=Gtk.Align.CENTER)
        cover_controls.append(cover_buttons)
        row(identity, "Portada", cover_controls, hint="Se ve en la biblioteca y en el banner.")

        client = row(game, "Cliente", Gtk.ComboBoxText(), width=300,
                     hint="Pomme es no oficial y está hecho en Rust: no usa mods de Java y tiene su propio inicio de sesión.")
        client.append("java", "Java (Minecraft normal)")
        client.append("pomme", "Pomme · cliente Rust (experimental)")
        client.set_active_id("pomme" if values.get("client") == "pomme" else "java")
        versions = row(game, "Versión de Minecraft", Gtk.ComboBoxText.new_with_entry(), width=300)
        for item in self.versions:
            versions.append(item["id"], item["id"])
        if not versions.set_active_id(values["version"]):
            versions.get_child().set_text(values["version"])
        loader = row(game, "Cargador", Gtk.ComboBoxText(), hint="Fabric, Forge, NeoForge o Quilt para usar mods.",
                     width=300)
        for key, title in motor.LOADERS.items():
            loader.append(key, title)
        loader.set_active_id(values["loader"])
        build_row = Gtk.Box(spacing=8)
        builds = Gtk.ComboBoxText.new_with_entry()
        builds.set_hexpand(True)
        loader_build = builds.get_child()
        loader_build.set_text(values["loader_version"])
        loader_build.set_placeholder_text("Automática")
        build_row.append(builds)
        row(game, "Versión del cargador", build_row, hint="Opcional. Vacía, Nova elige la más reciente compatible.",
            width=300)
        build_row.set_sensitive(values["loader"] != "vanilla")

        def load_builds():
            version = versions.get_child().get_text().strip()
            loader_id = loader.get_active_id()
            lookup.set_sensitive(False)
            error.set_text("Consultando versiones del cargador…")

            def finish(entries, message):
                lookup.set_sensitive(True)
                if loader_id != loader.get_active_id() or version != versions.get_child().get_text().strip():
                    error.set_text("")
                    return
                previous = loader_build.get_text()
                builds.remove_all()
                for entry in entries:
                    builds.append(entry, entry)
                loader_build.set_text(previous)
                error.set_text(message)

            def worker():
                try:
                    from minecraft_launcher_lib.mod_loader import get_mod_loader
                    available = get_mod_loader(loader_id).get_loader_versions(version, False)
                except Exception as exc:
                    errores.record(exc, "nova.worker")
                    GLib.idle_add(finish, [], f"No se pudieron consultar las versiones: {exc}")
                else:
                    message = "Abrí la lista para elegir una versión." if available else "Sin builds compatibles."
                    GLib.idle_add(finish, available, message)

            threading.Thread(target=worker, daemon=True).start()

        lookup = button("Consultar", load_builds)
        lookup.set_tooltip_text("Buscar las versiones del cargador compatibles con esta versión de Minecraft")
        build_row.append(lookup)

        def loader_changed(_):
            builds.remove_all()
            loader_build.set_text("")
            build_row.set_sensitive(loader.get_active_id() != "vanilla")

        loader.connect("changed", loader_changed)
        fixed = folder and (values.get("pack") or (folder / "game" / "saves").exists()
                            or (folder / "game" / "mods").exists())
        if fixed:
            for widget in (versions, loader, build_row):
                widget.set_sensitive(False)
            lock_note = label("Esta instancia tiene un pack, mods o mundos: la versión y el cargador no se pueden "
                              "cambiar. Creá otra instancia si necesitás otra versión.", "form-note")
            lock_note.set_wrap(True)
            game.append(lock_note)

        memory = row(performance, "Memoria máxima", Gtk.SpinButton.new_with_range(1, 32, 1),
                     hint="En GB. Los modpacks grandes suelen pedir 6 u 8.", width=120)
        memory.set_value(values["memory"])
        memory_min = row(performance, "Memoria mínima", Gtk.SpinButton.new_with_range(0, 32, 1),
                         hint="En GB. 0 deja que Java decida.", width=120)
        memory_min.set_value(values.get("memory_min", 0))
        profile = row(performance, "Perfil de rendimiento", Gtk.ComboBoxText(), width=300,
                      hint="Rellena la memoria y los argumentos de Java; después podés ajustarlos.")
        for key, title in (("manual", "Manual"), ("ahorro", "Ahorro"), ("equilibrado", "Equilibrado"),
                           ("maximo", "Máximo")):
            profile.append(key, title)
        profile.set_active_id(plantillas.valid_profile(values.get("performance_profile")))  # shows it, fills nothing
        applying = False

        def profile_changed(_):
            nonlocal applying
            chosen = plantillas.performance_profile(profile.get_active_id(), reparacion.physical_memory_mb())
            if chosen:
                applying = True
                try:
                    memory.set_value(chosen["memory"])
                    jvm_args.set_text(chosen["jvm_args"])
                finally:
                    applying = False

        def edited_by_hand(_):
            if not applying:
                profile.set_active_id("manual")

        profile.connect("changed", profile_changed)
        sodium_tip = label("Para más FPS, instalá Sodium y Lithium desde el catálogo", "opt-hint")
        sodium_tip.set_wrap(True)
        sodium_tip.set_halign(Gtk.Align.START)
        sodium_tip.set_visible(loader.get_active_id() in ("fabric", "quilt"))
        loader.connect("changed", lambda _: sodium_tip.set_visible(loader.get_active_id() in ("fabric", "quilt")))
        performance.append(sodium_tip)
        resolution = row(performance, "Tamaño de la ventana", resolution_field(
            values.get("resolution"), "Usar ajuste de Nova"), width=300)

        java = row(java_card, "Ruta de Java", Gtk.Entry(text=values["java"], placeholder_text="Administrado por Nova"),
                   hint="Opcional. Para usar un Java que ya tenés instalado.", width=300)
        row(java_card, "Java instalado", java_picker(java, lambda: versions.get_child().get_text().strip()),
            hint="Buscá los que ya hay en este equipo.")
        jvm_args = row(java_card, "Argumentos extra", Gtk.Entry(text=values.get("jvm_args", ""),
                                                                 placeholder_text="-XX:+UseG1GC"),
                       hint="Opcional. Para usuarios avanzados.", width=300)
        memory.connect("value-changed", edited_by_hand)
        jvm_args.connect("changed", edited_by_hand)

        def choose_cover():
            picker = Gtk.FileChooserNative(title="Elegir portada", transient_for=dialog,
                                           action=Gtk.FileChooserAction.OPEN)
            images = Gtk.FileFilter(name="Imágenes")
            images.add_pixbuf_formats()
            picker.add_filter(images)

            def chosen(window, response):
                nonlocal pending, cover
                if response == Gtk.ResponseType.ACCEPT:
                    path = window.get_file().get_path()
                    try:
                        if not path:
                            raise ValueError("Elegí una imagen guardada en el equipo.")
                        info, width, height = GdkPixbuf.Pixbuf.get_file_info(path)
                        if not info or width * height > 40_000_000:
                            raise ValueError("Elegí una imagen válida de hasta 40 megapíxeles.")
                        pixels = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 960, 540, True)
                        _, pending = pixels.save_to_bufferv("png", [], [])
                        cover = hashlib.sha256(pending).hexdigest() + ".png"
                        preview.set_paintable(Gdk.Texture.new_for_pixbuf(pixels))
                        error.set_text("")
                    except (GLib.Error, OSError, ValueError) as exc:
                        error.set_text(str(exc))
                window.destroy()

            picker.connect("response", chosen)
            picker.show()

        def clear_cover():
            nonlocal pending, cover
            pending, cover = None, ""
            preview.set_paintable(default_cover(values.get("artwork", 0)))

        cover_buttons.append(button("Elegir imagen", choose_cover))
        cover_buttons.append(button("Usar la original", clear_cover, "quiet-button"))

        error = label("", "form-status")
        error.set_wrap(True)
        box.append(error)

        def submit(_, response):
            if response == Gtk.ResponseType.OK:
                try:
                    title = name.get_text().strip()
                    if not 1 <= len(title) <= 40:
                        raise ValueError("Ingresá un nombre de 1 a 40 caracteres.")
                    version = versions.get_child().get_text().strip()
                    build = loader_build.get_text().strip() if loader.get_active_id() != "vanilla" else ""
                    if any(not re.fullmatch(r"[A-Za-z0-9._+-]+", value) or value in {".", ".."}
                           for value in (version, build) if value) or not version:
                        raise ValueError("Elegí una versión válida.")
                    java_path = self.java_path(java.get_text())
                    extra_args = jvm_args.get_text().strip()
                    motor.parse_jvm_args(extra_args)
                    settings = {"version": version, "loader": loader.get_active_id(), "client": client.get_active_id(),
                                "loader_version": build, "java": java_path, "cover": cover,
                                "jvm_args": extra_args,
                                "performance_profile": plantillas.valid_profile(profile.get_active_id()),
                                "notes": notes.get_text().strip(),
                                "resolution": resolution.get_active_id()}
                    if pending:
                        self.store_cover(cover, pending)
                    ram = memory.get_value_as_int()
                    ram_min = memory_min.get_value_as_int()
                    if ram_min > ram:
                        raise ValueError("La memoria mínima no puede superar la máxima.")
                    settings["memory_min"] = ram_min
                    if folder:
                        with motor.instance_lock(folder):
                            motor.save(folder / "instance.json", {
                                **values, **settings, "name": title, "memory": ram,
                            })
                    else:
                        self.selected = motor.create(title, ram, len(self.instances) % 3, **settings)
                    self.refresh()
                except (OSError, RuntimeError, ValueError) as exc:
                    error.set_text(str(exc))
                    return
            dialog.destroy()

        dialog.connect("response", submit)
        self.show_page(dialog)

    @staticmethod
    def store_cover(name, data):
        from tempfile import NamedTemporaryFile
        target = motor.ROOT / "covers" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            return
        with NamedTemporaryFile(dir=target.parent, delete=False) as file:
            temporary = Path(file.name)
            file.write(data)
        try:
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)

    @staticmethod
    def java_path(value):
        value = value.strip()
        if not value:
            return ""
        path = Path(value).expanduser().resolve()
        if not path.is_file() or not os.access(path, os.X_OK):
            raise ValueError("La ruta de Java debe apuntar a un ejecutable.")
        return str(path)

    def global_settings(self):
        dialog = Gtk.Dialog(title="Ajustes de Nova", transient_for=self.window, modal=True,
                            default_width=540, default_height=580)
        dialog.add_button("Cancelar", Gtk.ResponseType.CANCEL)
        dialog.add_button("Guardar", Gtk.ResponseType.OK).add_css_class("primary")
        scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        dialog.get_content_area().append(scroll)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8,
                      css_classes=["menu", "preferences"])
        scroll.set_child(box)

        def section(title):
            heading = label(title, "form-section")
            heading.set_margin_top(10)
            box.append(heading)
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["form-card"])
            box.append(card)
            return card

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
            return control

        minecraft = section("Minecraft")
        java = field(minecraft, "Ejecutable de Java", Gtk.Entry(text=self.preferences["java"],
                     placeholder_text="Java administrado por Nova"), width=260)
        picker = java_picker(java, lambda: motor.VERSION)
        picker_row = Gtk.Box(css_classes=["form-row"])
        picker_row.append(picker)
        minecraft.append(picker_row)
        memory = Gtk.SpinButton.new_with_range(2, 32, 1)
        memory.set_value(self.preferences["memory"])
        field(minecraft, "Memoria para nuevas instancias", memory, "En GB.")
        resolution = field(minecraft, "Tamaño de ventana", resolution_field(self.preferences["resolution"],
                           "Elegido por Minecraft"), "Se usa en las instancias nuevas.")
        behavior = Gtk.ComboBoxText()
        behavior.append("keep", "Mantener Nova abierto")
        behavior.append("minimize", "Minimizar Nova hasta que se cierre Minecraft")
        behavior.append("close", "Cerrar Nova")
        if not behavior.set_active_id(self.preferences["launch_behavior"]):
            behavior.set_active_id("keep")
        field(minecraft, "Al iniciar Minecraft", behavior, "El registro se guarda aunque cierres Nova.")
        toggles = {}

        def switches(card, items):
            for key, title, hint in items:
                control = Gtk.Switch(active=bool(self.preferences.get(key)))
                control.update_property([Gtk.AccessibleProperty.LABEL], [title])
                toggles[key] = control
                field(card, title, control, hint)

        library = section("Biblioteca y diagnóstico")
        switches(library, (
            ("compact", "Lista compacta", "Usarla incluso con pocas instancias."),
            ("alphabetical", "Ordenar por nombre", "Si no, se muestran en el orden de creación."),
            ("console", "Abrir la consola al iniciar", "Útil para depurar mods."),
            ("launch_screen", "Pantalla de inicio al jugar", "Muestra el avance (preparar, archivos, Java, en juego) mientras Minecraft se abre."),
            ("beta", "Versiones beta de Nova", "Pruebas anticipadas, pueden tener errores."),
            ("usage", "Contar esta instalación", "Envía una vez al día un número al azar, la versión y el sistema. Nada más."),
        ))
        backups = section("Respaldos")
        backup_days = Gtk.SpinButton.new_with_range(0, 90, 1)
        backup_days.set_value(self.preferences.get("auto_backup_days", 0))
        field(backups, "Copia automática cada cuántos días", backup_days,
              "0 la apaga. Se hace al abrir Nova para las instancias sin respaldo reciente y no borra respaldos viejos.")
        look = section("Idioma y apariencia")
        language = Gtk.ComboBoxText()
        for code in i18n.available():
            language.append(code, {"es": "Español", "en": "English"}.get(code, code))
        language.set_active_id(self.preferences.get("language", "es"))
        field(look, "Idioma", language, "Se aplica al reiniciar Nova. Los textos sin traducción siguen en español.")
        theme = Gtk.ComboBoxText()
        theme.append("dark", "Oscuro")
        theme.append("light", "Claro")
        theme.set_active_id(self.preferences.get("theme", "dark") if self.preferences.get("theme") in ("dark", "light")
                            else "dark")
        field(look, "Apariencia", theme)
        animations = Gtk.ComboBoxText()
        for key, title in (("soft", "Lentas y suaves"), ("medium", "Normales"), ("fast", "Rápidas"), ("off", "Apagadas")):
            animations.append(key, title)
        animations.set_active_id(self.preferences.get("animations") if self.preferences.get("animations") in widgets.SPEEDS
                                 else "medium")
        field(look, "Animaciones", animations, "Lentas: más fluidas. Rápidas: casi instantáneas. Apagadas: sin movimiento. Si tu sistema tiene las animaciones apagadas, no se nota ningún cambio.")
        updates = section("Actualizaciones")
        repo = field(updates, "Repositorio público de GitHub", Gtk.Entry(
            text=self.preferences.get("release_repo", self.release_repo), placeholder_text="usuario/repositorio"), width=260)
        switches(updates, (("auto_update", "Actualizar Nova en segundo plano",
                            "Descarga y verifica (SHA-256) las versiones nuevas mientras usás Nova. Instalarlas es un clic: no instala nada solo."),))
        help_card = section("Ayuda")
        field(help_card, "Reporte de errores", button("Copiar", lambda: (
            dialog.get_clipboard().set(errores.report()),
            self.status.set_text("Reporte copiado. Pegalo en la página de reportes de GitHub."))),
            "Copia los datos útiles para pegarlos en la página de reportes.")
        field(help_card, "Página de reportes", button("Abrir", lambda: Gio.AppInfo.launch_default_for_uri(errores.ISSUES_URL, None)))
        error = label("", "form-error")
        error.set_wrap(True)
        box.append(error)

        def respond(_, response):
            if response == Gtk.ResponseType.OK:
                try:
                    settings = {**self.preferences, "java": self.java_path(java.get_text()),
                                "memory": memory.get_value_as_int(), "resolution": resolution.get_active_id(),
                                "release_repo": actualizaciones.repository(repo.get_text()),
                                "launch_behavior": behavior.get_active_id(),
                                "auto_backup_days": backup_days.get_value_as_int(),
                                "theme": theme.get_active_id(),
                                "animations": animations.get_active_id() or "medium",
                                "language": language.get_active_id() or "es",
                                **{key: control.get_active() for key, control in toggles.items()}}
                    motor.save(motor.ROOT / "settings.json", settings)
                    self.preferences = settings
                    if not settings["usage"]:
                        uso.forget()
                    self.apply_theme()
                    self.apply_speed()
                    self.refresh()
                    self.check_release()
                except (OSError, ValueError) as exc:
                    error.set_text(str(exc))
                    return
            dialog.destroy()

        dialog.connect("response", respond)
        self.show_page(dialog)






    def save_file(self, title, filename, action):
        picker = Gtk.FileChooserNative(title=title, transient_for=self.window,
                                       action=Gtk.FileChooserAction.SAVE)
        picker.set_current_name(filename)

        def respond(dialog, response):
            file = dialog.get_file() if response == Gtk.ResponseType.ACCEPT else None
            path = file.get_path() if file else None
            dialog.destroy()
            if path:
                action(Path(path))

        picker.connect("response", respond)
        picker.show()

    def background_file(self, message, task, success, *, after_save=None):
        if self.busy:
            return
        self.busy = True
        self.status.set_text(message)
        self.refresh()

        def saved():
            self.finished(success)
            if after_save:
                after_save()

        def worker():
            try:
                task()
            except Exception as exc:
                errores.record(exc, "nova.worker")
                GLib.idle_add(self.finished, f"No se pudo completar: {exc}")
            else:
                GLib.idle_add(saved)

        threading.Thread(target=worker, daemon=True).start()





    def remove_instance(self, folder, name):
        if self.parallel:
            self.status.set_text("Cerrá la segunda sesión antes de eliminar instancias.")
            return
        dialog = Gtk.Dialog(title="Eliminar instancia", transient_for=self.window, modal=True)
        dialog.add_button("Cancelar", Gtk.ResponseType.CANCEL)
        dialog.add_button("Mover a la Papelera", Gtk.ResponseType.OK).add_css_class("danger")
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        box = dialog.get_content_area()
        box.add_css_class("menu")
        message = label(f"«{name}» se moverá a la Papelera junto con sus mundos, mods y ajustes.")
        message.set_wrap(True)
        message.set_max_width_chars(48)
        box.append(message)

        def respond(_, response):
            if response == Gtk.ResponseType.OK:
                try:
                    with motor.instance_lock(folder):
                        Gio.File.new_for_path(str(folder)).trash(None)
                except (GLib.Error, OSError, RuntimeError) as error:
                    self.status.set_text(f"No se pudo eliminar la instancia: {error}")
                else:
                    atajos.remove(folder)
                    self.status.set_text(f"«{name}» se movió a la Papelera.")
                    self.refresh()
            dialog.destroy()

        dialog.connect("response", respond)
        dialog.present()

    def open_log(self, folder):
        consola.open_console(self.window, folder / "minecraft.log")

    def select(self, folder):
        if self.selected == folder:
            return
        self.selected = folder
        self.library["selected"] = folder.name
        self.save_library()
        self.refresh()









    def save_library(self):
        try:
            motor.save(motor.ROOT / "library.json", self.library)
        except OSError as error:
            self.status.set_text(f"No se pudo guardar la biblioteca: {error}")

    def toggle_favorite(self, folder):
        favorites = self.library.setdefault("favorites", [])
        if folder.name in favorites:
            favorites.remove(folder.name)
        else:
            favorites.append(folder.name)
        self.save_library()
        self.refresh()

    def play(self, server=None, *, offline=False):
        if self.busy or self.parallel or self.selected is None:
            return
        if self.instances[self.selected].get("client") == "pomme":
            self.play_pomme()
            return
        # cuenta de la instancia (Cuentas → Por instancia) o, si no eligió, la predeterminada de Nova
        use_microsoft, profile = cuenta_instancia.resolve(
            self.instances[self.selected].get("account", ""), self.profiles, bool(self.microsoft),
            bool(self.microsoft_active and not offline), self.profile)
        if not profile and (offline or not use_microsoft):
            self.edit_profile(after_save=lambda: self.play(server, offline=offline))
            self.status.set_text("Elegí el nombre con el que querés jugar.")
            return
        folder = self.selected
        microsoft = self.microsoft if use_microsoft and not offline else None
        instance = dict(self.instances[folder])
        instance["java"] = instance["java"] or self.preferences["java"]
        if instance.get("resolution", "default") == "default":
            instance["resolution"] = self.preferences["resolution"]
        behavior = self.preferences["launch_behavior"]
        if behavior == "close" and servidor_local.running():
            behavior = "minimize"  # closing Nova would leave a running server without control
        if self.preferences["console"] and behavior != "close":
            self.open_log(folder)
        self.busy = True
        self.launching_folder = folder
        self.failure_log.set_visible(False)
        self.failure_fix.set_visible(False)
        self.launch_stage = "Preparando…"
        self.status.set_text("Preparando Minecraft…")
        self.refresh()
        if behavior != "close":
            self.launch_screen_show(folder, instance, microsoft[1]["name"] if microsoft else profile)

        minimized = False
        failure_fix = []
        began = []
        clicked = time.monotonic()
        wall = []

        def started(player):
            nonlocal minimized
            began.append(time.monotonic())
            wall.append(time.time())
            self.running = folder, player, server
            self.library["selected"] = folder.name
            self.library.setdefault("recent", {})[folder.name] = time.time()
            self.save_library()
            if behavior == "close" and not self.parallel:
                self.quit()
                return
            if behavior == "minimize":
                self.window.minimize()
                minimized = True
            self.refresh()
            self.launch_screen_started(minimized)

        def finish(message, failed):
            self.running = None
            self.launching_folder = None
            self.launch_stage = ""
            if began:
                seconds = time.monotonic() - began[0]
                tiempo.add(self.library, folder.name, seconds)
                self.save_library()
                estadisticas.record_session(folder.name, started_at=wall[0], seconds=seconds,
                                            launch_seconds=began[0] - clicked, ok=not failed)
            self.finished(message)
            self.failed_log = folder / "minecraft.log"
            self.failure_log.set_visible(failed)
            self.failure_action = (folder, failure_fix[0]) if failed and failure_fix else None
            self.failure_fix.set_visible(bool(self.failure_action))
            self.launch_screen_finished(failed, message)
            if minimized:
                self.window.unminimize()
                self.window.present()

        def show_stage(message):
            self.status.set_text(message)
            self.launch_screen_update(message)
            self.launch_stage = ("Descargando…" if message.startswith("Descargando") else
                                 "En juego" if message.startswith("Minecraft abierto") else
                                 "Iniciando…" if message.startswith("Iniciando") else "Preparando…")
            for name in ("play_label", "page_play_label"):  # los botones Jugar de la biblioteca y de la página
                widget = getattr(self, name, None)
                if widget is not None and widget.get_mapped():
                    widget.set_text(self.launch_stage)

        def worker():
            def status(message):
                lanzamiento.check_cancel(self.launch_cancel, message)
                GLib.idle_add(show_stage, message)
            try:
                failed = False
                session = None
                if microsoft:
                    status("Verificando la cuenta de Microsoft…")
                    import cuentas
                    session = cuentas.refresh(*microsoft)
                if session:
                    GLib.idle_add(self.store_session, microsoft, session)
                result = motor.launch(
                    folder, profile, instance, status, session=session,
                    on_started=lambda: GLib.idle_add(started, session["name"] if session else profile),
                    detach=behavior == "close", server=server, offline=offline,
                )
                message = "Minecraft cerrado."
                if result != 0:
                    failed = True
                    try:
                        cause = consola.analyze(consola.read_log(folder / "minecraft.log"), folder / "game")
                    except OSError:
                        cause = {"advice": "", "mod": "", "action": None}
                    if cause["action"]:
                        failure_fix.append(cause["action"])
                    message = consola.failure_message(result, cause)
            except lanzamiento.Cancelled:
                failed = False
                message = "Inicio cancelado."
            except Exception as exc:
                errores.record(exc, "nova.worker")
                failed = True
                message = f"Error al iniciar Minecraft: {exc}"
            GLib.idle_add(finish, message, failed)

        threading.Thread(target=worker, daemon=True).start()

    def fix_failure(self):
        if not self.failure_action:
            return
        folder, action = self.failure_action
        title, text = (("Usar el Java de Nova", "Se vaciará la ruta de Java de esta instancia para que Nova use el compatible. Antes guarda una copia de instance.json.")
                       if action == "use_nova_java" else
                       ("Corregir ajustes", "Nova restablecerá solo los valores inválidos de RAM y argumentos de Java. Antes guarda una copia de instance.json."))

        def run():
            try:
                changes = reparacion.apply(action, folder)
            except (OSError, ValueError) as error:
                self.status.set_text(f"No se pudo corregir: {error}")
                return
            self.refresh()
            self.failure_fix.set_visible(False)
            self.failure_action = None
            self.status.set_text("Corregido · " + ("; ".join(changes) or "no había nada que cambiar") + ". Probá jugar de nuevo.")

        self.confirm(title, text, "Corregir", run)

    def store_session(self, previous, session):
        if self.microsoft is previous:
            self.microsoft = (previous[0], session)
            import credenciales
            credenciales.save_session(previous[0], session)

    def finished(self, message):
        self.busy = False
        self.status.set_text(message)
        self.refresh()
        GLib.idle_add(self.run_queue)


if __name__ == "__main__":
    sys.exit(Nova().run(sys.argv))
