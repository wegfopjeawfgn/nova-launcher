"""Nova window: the start screen shown while Minecraft opens (animated logo, steps and the real progress message)."""
import math
import threading
import time

import cairo
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk, Pango

import i18n
import lanzamiento
import motor
from widgets import button, cascade, instance_art, label, ms, tween


def star_path(cr, cx, cy, radius):
    """The four-point star of Nova's logo: curved sides pulled toward the centre."""
    tips = ((0, -1), (1, 0), (0, 1), (-1, 0))
    controls = ((0.18, -0.18), (0.18, 0.18), (-0.18, 0.18), (-0.18, -0.18))
    cr.move_to(cx + tips[0][0] * radius, cy + tips[0][1] * radius)
    for i in range(4):
        p0, p1, c = tips[i], tips[(i + 1) % 4], controls[i]
        # a quadratic curve as a cubic one
        c1 = (p0[0] + 2 / 3 * (c[0] - p0[0]), p0[1] + 2 / 3 * (c[1] - p0[1]))
        c2 = (p1[0] + 2 / 3 * (c[0] - p1[0]), p1[1] + 2 / 3 * (c[1] - p1[1]))
        cr.curve_to(cx + c1[0] * radius, cy + c1[1] * radius, cx + c2[0] * radius, cy + c2[1] * radius,
                    cx + p1[0] * radius, cy + p1[1] * radius)
    cr.close_path()


class LanzamientoMixin:
    def setup_launch_screen(self, frame):
        """Estado del lanzamiento. Desde la 1.18 no hay velo sobre la ventana: el avance se ve en la página de la
        instancia (panel con pasos y registro en vivo) y en el dock de actividad."""
        self.launch_step = 0
        self.launch_failed = False
        self.launch_active = False
        self.launch_lines = []
        self.launch_hide_id = 0
        self.launch_folder = None
        self.launch_info = {}
        self.launch_cancel = threading.Event()
        self.launch_panel = {}

    # ---- start veil
    def play_intro(self, frame, nav, blocks):
        """Nova's star blooms over the canvas with rings of light, then the veil dissolves and the interface builds up."""
        from widgets import motion_enabled
        if not motion_enabled():
            return
        accent = (14 / 255, 116 / 255, 144 / 255) if self.light_active else (143 / 255, 214 / 255, 232 / 255)
        state = {"p": 0.0}

        R = 46
        # (start, length, height of the hop in px): the star falls, then bounces three times, each lower
        hops = ((0.30, 0.22, 150), (0.52, 0.14, 62), (0.66, 0.09, 22))
        impacts = (0.30, 0.52, 0.66, 0.75)

        def offset(p, drop):
            """How far above the ground the star is, and how fast it moves (for stretch)."""
            if p < 0.30:
                u = p / 0.30
                return drop * (1 - u * u), u
            for start, length, height in hops:
                if start <= p < start + length:
                    u = (p - start) / length
                    return height * 4 * u * (1 - u), abs(1 - 2 * u) * 0.5
            return 0.0, 0.0

        def draw(_area, cr, width, height, *_):
            p, cx = state["p"], width / 2
            ground = height / 2 + R - 6
            high, speed_now = offset(p, ground + 80)
            # squash on every landing, stretch while moving fast
            hit = min((p - i for i in impacts if p >= i), default=9.0)
            squash = 0.3 * math.exp(-hit * 38) * math.cos(hit * 60) * (1.0 if p < 0.75 else 0.6)
            sy = 1 - squash + 0.18 * speed_now
            sx = 1 + squash * 0.9 - 0.08 * speed_now
            spin = 4 * math.pi * (1 - min(p / 0.75, 1.0)) ** 2
            star_y = ground - high - R * sy
            glow = cairo.RadialGradient(cx, ground - R, 0, cx, ground - R, 230)
            glow.add_color_stop_rgba(0, *accent, 0.22 * min(p * 3, 1.0))
            glow.add_color_stop_rgba(1, *accent, 0)
            cr.set_source(glow)
            cr.paint()
            # shadow on the ground: tight when the star is low, wide and faint when it is high
            near = max(0.0, 1 - high / 260)
            cr.save()
            cr.translate(cx, ground + 8)
            cr.scale(1, 0.16)
            cr.arc(0, 0, R * (0.5 + 0.9 * near), 0, 2 * math.pi)
            cr.restore()
            cr.set_source_rgba(0, 0, 0, 0.10 + 0.22 * near)
            cr.fill()
            # a ring and a burst of tiny stars at each landing
            for k, at in enumerate(impacts):
                u = (p - at) / (0.34 if k == 0 else 0.22)
                if 0 < u < 1:
                    strength = (1.0, 0.6, 0.4, 0.9)[k]
                    cr.set_source_rgba(*accent, 0.55 * (1 - u) ** 2 * strength)
                    cr.set_line_width(2.4 - 1.4 * u)
                    cr.save()
                    cr.translate(cx, ground + 4)
                    cr.scale(1, 0.32)
                    cr.arc(0, 0, 30 + (260 if k in (0, 3) else 120) * (1 - (1 - u) ** 3), 0, 2 * math.pi)
                    cr.restore()
                    cr.stroke()
                    if k in (0, 3):
                        for i in range(12 if k else 9):
                            angle = i * 2 * math.pi / (12 if k else 9) + k
                            dist = (60 + 70 * ((i * 7) % 5) / 4) * (1 - (1 - u) ** 3) * (1.3 if k else 1)
                            px, py = cx + dist * math.cos(angle), ground - 10 - dist * abs(math.sin(angle)) * 0.9 + 80 * u * u
                            cr.set_source_rgba(*accent, (1 - u) * 0.95)
                            star_path(cr, px, py, 3 + 3 * ((i * 3) % 3) * (1 - u))
                            cr.fill()
            cr.save()
            cr.translate(cx, star_y)
            cr.scale(sx, sy)
            cr.rotate(spin)
            star_path(cr, 0, 0, R)
            cr.set_source_rgba(*accent, 1)
            cr.fill()
            cr.restore()

        area = Gtk.DrawingArea(hexpand=True, vexpand=True, can_target=False)
        area.set_draw_func(draw)
        word = label("NOVA", "boot-word")
        word.set_halign(Gtk.Align.CENTER)
        word.set_valign(Gtk.Align.CENTER)
        word.set_margin_top(200)
        word.add_css_class("boot-logo")
        word.add_css_class("entering")
        veil = Gtk.Overlay(css_classes=["boot-veil"], child=area)
        veil.add_overlay(word)
        frame.add_overlay(veil)
        releases = [cascade(nav, start=0, step=26, kind="left", cap=14, later=True),
                    cascade(blocks, start=120, step=80, kind="below", later=True)]

        def begin(*_):
            tween(area, ms(1650), lambda t: (state.__setitem__("p", t), area.queue_draw()), curve=None)
            GLib.timeout_add(ms(1250), lambda: (word.remove_css_class("entering"), False)[1])
            GLib.timeout_add(ms(1650), leave)

        def leave():
            veil.add_css_class("leaving")
            veil.set_can_target(False)
            for release in releases:
                release()
            GLib.timeout_add(ms(620), lambda: (frame.remove_overlay(veil), False)[1])
            return False

        if veil.get_mapped():
            begin()
        else:
            veil.connect("map", begin)

    # ---- drawing
    def launch_ink(self):
        """Text colour on the start card: it follows the theme, the card does."""
        return (0.07, 0.08, 0.10) if self.light_active else (0.93, 0.94, 0.96)

    @staticmethod
    def animations_on():
        from widgets import motion_enabled
        return bool(motion_enabled())

    def draw_orbit(self, area, cr, width, height):
        t = GLib.get_monotonic_time() / 1e6 if self.animations_on() else 0.0
        cr.scale(width / 150, height / 150)   # drawn on a 150 x 150 board, shown smaller
        cx, cy = 75, 75
        accent = (0.56, 0.84, 0.91)
        for radius, alpha in ((66, 0.20), (52, 0.32), (38, 0.5)):
            cr.set_source_rgba(*accent, alpha)
            cr.set_line_width(1.5)
            cr.arc(cx, cy, radius, 0, 2 * math.pi)
            cr.stroke()
        glow = 0.5 + 0.5 * math.sin(t * 2.4)
        cr.set_source_rgba(*accent, 0.10 + 0.10 * glow)
        cr.arc(cx, cy, 46, 0, 2 * math.pi)
        cr.fill()
        for index, (radius, speed, size) in enumerate(((66, 0.9, 4.5), (52, -1.4, 3.2))):
            angle = t * speed + index * 2.1
            cr.set_source_rgba(*self.launch_ink(), 0.95)
            cr.arc(cx + radius * math.cos(angle), cy + radius * math.sin(angle), size, 0, 2 * math.pi)
            cr.fill()
        cr.set_source_rgb(*accent)
        star_path(cr, cx, cy, 30 + 2 * glow)
        cr.fill()

    # ---- life cycle
    def launch_screen_enabled(self):
        return self.preferences.get("launch_screen", True)

    def launch_screen_show(self, folder, instance, profile):
        """Empieza a mostrar el avance: el dock siempre; el panel de la página, si la pantalla de inicio está activa."""
        if self.launch_hide_id:
            GLib.source_remove(self.launch_hide_id)
            self.launch_hide_id = 0
        self.launch_step, self.launch_failed, self.launch_active = 0, False, True
        self.launch_folder = folder
        self.launch_lines = []
        self.launch_cancel.clear()
        loader = motor.LOADERS.get(instance.get("loader"), instance.get("loader", ""))
        self.launch_info = {"name": instance["name"], "profile": profile,
                            "sub": f"Minecraft {instance['version']} · {loader} · {profile}"}
        self.launch_log_line("Preparando Minecraft…", nova=True)
        self.launch_dock()
        if self.launch_screen_enabled():
            if not (self.current_page and self.current_page[0].get_title() == instance["name"]):
                self.open_instance(folder)
            else:
                self.launch_mount(folder)

    def launch_log_line(self, text, nova=False):
        stamp = time.strftime("%H:%M:%S")
        if not self.launch_lines or self.launch_lines[-1][1] != text:
            self.launch_lines.append((stamp, text, nova))
            del self.launch_lines[:-200]

    def launch_screen_update(self, message):
        if not self.launch_active or self.launch_failed:
            return
        step, text = lanzamiento.stage(message)
        self.launch_step = max(self.launch_step, step)
        self.launch_info["message"] = text
        self.launch_log_line(text, nova=True)
        self.launch_dock()
        self.launch_render()

    def launch_screen_started(self, minimized):
        """La ventana de Minecraft está abierta: se muestra el último paso y el panel se retira."""
        if not self.launch_active:
            return
        self.launch_step = len(lanzamiento.STEPS) - 1
        self.launch_info["message"] = "Minecraft se abrió. ¡A jugar!"
        self.launch_log_line("Minecraft se abrió. ¡A jugar!", nova=True)
        self.launch_dock()
        self.launch_render()
        self.launch_hide_id = GLib.timeout_add(150 if minimized else ms(1400), self._launch_fade)

    def _launch_fade(self):
        self.launch_hide_id = 0
        self.launch_screen_hide()
        return False

    def launch_screen_failed(self, message):
        self.launch_failed = True
        self.launch_info["message"] = message
        self.launch_dock()
        self.launch_render()

    def launch_screen_hide(self):
        if self.launch_hide_id:
            GLib.source_remove(self.launch_hide_id)
            self.launch_hide_id = 0
        self.launch_active = False
        panel = self.launch_panel.get("root")
        if panel is not None and panel.get_parent() is not None:
            panel.get_parent().remove(panel)
        self.launch_panel = {}
        for part in getattr(self, "instance_body", ()):
            part.set_visible(True)
        self.launch_dock()

    def launch_screen_finished(self, failed, message):
        """El proceso terminó: un inicio fallido deja el panel con el motivo; un final normal lo retira."""
        if not self.launch_active:
            self.launch_dock()
            return
        if failed and self.launch_step < len(lanzamiento.STEPS) - 1:
            self.launch_screen_failed(message)
        else:
            self.launch_screen_hide()

    def launch_cancel_now(self):
        """Cancelar: corta en el próximo aviso del lanzador, antes de que Minecraft abra su ventana."""
        if self.launch_active and self.launch_step < len(lanzamiento.STEPS) - 1:
            self.launch_cancel.set()
            self.launch_info["message"] = "Cancelando… termina el paso actual."
            self.launch_log_line("Cancelando… termina el paso actual.", nova=True)
            self.launch_render()
            self.status.set_text("Cancelando el inicio…")

    def launch_open_log(self):
        folder = getattr(self, "failed_log", None) or (self.launch_folder / "minecraft.log" if self.launch_folder else None)
        if folder:
            import consola
            consola.open_console(self.window, folder)

    # ---- dock
    def launch_dock(self):
        running = self.launch_active and not self.launch_failed
        self.dock_progress.set_visible(running)
        self.dock_step.set_visible(running)
        if running:
            step = self.launch_step
            self.dock_progress.set_fraction(min(1.0, (step + 0.5) / len(lanzamiento.STEPS)) if step < 3 else 1.0)
            self.dock_step.set_text(f"{i18n.tr(lanzamiento.STEPS[step])} · " + i18n.tr(f"paso {step + 1} de {len(lanzamiento.STEPS)}"))
            self.status.set_text(i18n.tr(f"Iniciando {self.launch_info.get('name', '')}") if step < 3
                                 else i18n.tr(f"En juego · {self.launch_info.get('name', '')}"))
        self.update_home()

    # ---- panel de la página de instancia
    def launch_mount(self, folder):
        """Pone el panel de avance en la página de esa instancia (si es la que está abierta)."""
        slot = getattr(self, "instance_slot", None)
        if slot is None or not self.launch_active or self.launch_folder != folder:
            return
        old = self.launch_panel.get("root")
        if old is not None and old.get_parent() is not None:
            old.get_parent().remove(old)
        self.launch_panel = self.build_launch_panel(folder)
        slot.append(self.launch_panel["root"])
        for part in getattr(self, "instance_body", ()):  # durante el inicio la página muestra solo el avance
            part.set_visible(False)
        self.launch_render()

    def build_launch_panel(self, folder):
        info = self.launch_info
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, css_classes=["launch-box"])
        card = Gtk.Box(spacing=24, css_classes=["launch-card"])
        orbit = Gtk.DrawingArea(content_width=110, content_height=110, valign=Gtk.Align.CENTER)
        orbit.set_draw_func(self.draw_orbit)
        orbit.add_tick_callback(lambda w, _c: (w.queue_draw(), GLib.SOURCE_CONTINUE)[1]
                                if w.get_mapped() and self.animations_on() else GLib.SOURCE_CONTINUE)
        card.append(orbit)
        middle = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, hexpand=True, valign=Gtk.Align.CENTER)
        head = Gtk.Box(spacing=10)
        title = label("Iniciando Minecraft", "launch-title")
        head.append(title)
        chip = Gtk.Label(label="", css_classes=["state", "state-run"])
        head.append(chip)
        middle.append(head)
        sub = label(info.get("sub", ""), "muted")
        sub.set_ellipsize(Pango.EllipsizeMode.END)
        middle.append(sub)
        steps = Gtk.Box(spacing=14, homogeneous=True, margin_top=8)
        widgets = []
        for name in lanzamiento.STEPS:
            column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            top = Gtk.Box(spacing=8)
            mark = Gtk.Box(css_classes=["step-mark"], valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
            top.append(mark)
            top.append(label(name, "step-name"))
            column.append(top)
            bar = Gtk.ProgressBar(css_classes=["step-bar"])
            column.append(bar)
            caption = label("", "step-caption")
            caption.set_ellipsize(Pango.EllipsizeMode.END)
            column.append(caption)
            steps.append(column)
            widgets.append((mark, bar, caption))
        middle.append(steps)
        card.append(middle)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, valign=Gtk.Align.CENTER,
                        css_classes=["launch-side"])
        note = Gtk.Box(spacing=10, css_classes=["note"])
        note_text = label("Cuando se abra el juego, Nova queda abierto. Lo cambiás en Ajustes → Juego.", "muted")
        note_text.set_wrap(True)
        note_text.set_max_width_chars(34)
        note.append(note_text)
        right.append(note)
        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        log_button = button("Ver registro", self.launch_open_log)
        cancel = button("Cancelar", self.launch_cancel_now, "danger")
        close = button("Cerrar", self.launch_screen_hide)
        buttons.append(log_button)
        buttons.append(cancel)
        buttons.append(close)
        right.append(buttons)
        card.append(right)
        root.append(card)
        lower = Gtk.Box(spacing=20)
        log_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True)
        log_head = Gtk.Box(spacing=10)
        log_head.append(label("Registro en vivo", "section-title"))
        log_head.append(label("últimas líneas", "card-meta-row"))
        log_head.append(Gtk.Box(hexpand=True))
        log_head.append(button("Copiar", self.launch_copy_log, "quiet-button"))
        log_card.append(log_head)
        console = Gtk.Label(xalign=0, yalign=0, selectable=True, css_classes=["console"], wrap=True,
                            wrap_mode=Pango.WrapMode.WORD_CHAR)
        console.set_size_request(-1, 150)
        log_card.append(console)
        lower.append(log_card)
        match = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, css_classes=["side-column"])
        match.append(label("Esta partida", "section-title"))
        facts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["card-box", "data-card"])
        values = {}
        backup = self.last_backups().get(folder.name)
        from vistas_biblioteca import respaldos_ago
        mods = 0 if self.instances.get(folder, {}).get("client") == "pomme" else len(
            __import__("biblioteca").content_files(folder, "mod"))
        for key, text in (("Cuenta", info.get("profile", "")),
                          ("Respaldo", (i18n.tr("Último respaldo") + " · " + respaldos_ago(backup["created"])) if backup
                           else i18n.tr("Sin respaldos")),
                          ("Mods", i18n.tr(f"{mods} instalados"))):
            row = Gtk.Box(spacing=12, css_classes=["kv-row"])
            name = label(key, "kv-key")
            name.set_size_request(84, -1)
            row.append(name)
            value = label(text, "kv-value")
            value.set_ellipsize(Pango.EllipsizeMode.END)
            row.append(value)
            facts.append(row)
        match.append(facts)
        lower.append(match)
        root.append(lower)
        return {"root": root, "title": title, "chip": chip, "sub": sub, "steps": widgets, "console": console,
                "cancel": cancel, "close": close, "log": log_button}

    def launch_copy_log(self):
        text = "\n".join(f"{stamp} {line}" for stamp, line, _ in self.launch_lines)
        self.window.get_clipboard().set(text)

    def launch_render(self):
        panel = self.launch_panel
        if not panel or panel["root"].get_parent() is None:
            return
        failed = self.launch_failed
        names = [i18n.tr(n) for n in lanzamiento.STEPS]
        panel["title"].set_text(i18n.tr("No se pudo iniciar Minecraft") if failed else i18n.tr("Iniciando Minecraft"))
        panel["chip"].set_text(("Error" if failed else lanzamiento.STEPS[self.launch_step]))
        for index, (mark, bar, caption) in enumerate(panel["steps"]):
            state = lanzamiento.state_of(index, self.launch_step, failed)
            for key in ("done", "active", "failed", "pending"):
                (mark.add_css_class if key == state else mark.remove_css_class)("step-" + key)
            bar.set_fraction({"done": 1.0, "active": 0.5, "failed": 0.5, "pending": 0.0}[state])
            caption.set_text(self.launch_info.get("message", "") if state in ("active", "failed") else "")
        playing = self.launch_step >= len(lanzamiento.STEPS) - 1
        panel["cancel"].set_visible(not failed and not playing)
        panel["close"].set_visible(failed)
        panel["log"].set_visible(failed or playing)
        # registro: las líneas de Nova y, cuando ya existe, el final del registro del juego
        lines = [f"{stamp}  [Nova] {text}" for stamp, text, _ in self.launch_lines[-12:]]
        log = (self.launch_folder / "minecraft.log") if self.launch_folder else None
        try:
            if log and log.is_file():
                with log.open("rb") as handle:
                    handle.seek(max(0, log.stat().st_size - 4000))
                    tail = handle.read().decode("utf-8", "replace").splitlines()[-8:]
                lines += [line[:160] for line in tail]
        except OSError:
            pass
        panel["console"].set_text("\n".join(lines[-14:]))
        panel["console"].set_label("\n".join(lines[-14:]))
