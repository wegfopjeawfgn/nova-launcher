"""Nova window: local statistics (Nova Insights) and the news page."""
import threading

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gio, Gtk, Pango

import actualizaciones
import i18n
import estadisticas
import tiempo
from progreso import size_text
from widgets import label, button


class EstadisticasMixin:
    def show_statistics(self):
        page = Gtk.Window(title="Estadísticas")
        page.bare = True
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        head = Gtk.Box(spacing=10, valign=Gtk.Align.END)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        titles.append(label("Estadísticas", "heading"))
        titles.append(label("Se calculan en esta computadora y no salen de acá.", "page-sub"))
        head.append(titles)
        period = {"days": 30}
        periods = Gtk.Box(css_classes=["seg"], valign=Gtk.Align.CENTER)
        period_buttons = {}
        for days, title in ((7, "7 días"), (30, "30 días"), (None, "Todo")):
            control = Gtk.Button(label=title, css_classes=["seg-button"])
            control.connect("clicked", lambda _, d=days: (period.update(days=d), render()))
            periods.append(control)
            period_buttons[days] = control
        head.append(periods)
        head.append(button("Borrar estadísticas", lambda: clear(), "quiet-button"))
        root.append(head)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        root.append(body)
        scroller = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroller.set_child(root)
        page.set_child(scroller)

        def card(title, hint=None):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, css_classes=["card-box", "data-card"])
            top = Gtk.Box(spacing=10)
            top.append(label(title, "section-title"))
            if hint:
                top.append(label(hint, "card-meta-row"))
            box.append(top)
            return box

        def tile(title, value, detail="", warn=False):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, css_classes=["shelf-tile", "shelf-stat"])
            box.append(label(title, "shelf-title"))
            box.append(label(value, "shelf-count"))
            if detail:
                box.append(label(detail, "card-meta-row warm" if warn else "card-meta-row"))
            return box

        def render():
            while (child := body.get_first_child()):
                body.remove(child)
            for key, control in period_buttons.items():
                (control.add_css_class if key == period["days"] else control.remove_css_class)("seg-active")
            names = {folder.name: data["name"] for folder, data in self.instances.items()}
            data = estadisticas.summary(names, days=period["days"])
            launch = data["average_launch"]
            tiles = Gtk.Box(spacing=12, homogeneous=True)
            tiles.append(tile("Tiempo total", tiempo.short(data["total_seconds"])))
            average = tiempo.short(data["total_seconds"] // data["sessions"]) if data["sessions"] else ""
            tiles.append(tile("Sesiones", str(data["sessions"]), f"Promedio {average}" if average else ""))
            tiles.append(tile("Arranque promedio", f"{launch:.0f} s" if launch is not None else "sin datos",
                              "De jugar a la ventana del juego" if launch is not None else ""))
            worst = next((i["name"] for i in data["per_instance"] if i["instance"] in
                          {s["instance"] for s in data["recent"] if not s["ok"]}), "")
            tiles.append(tile("Con error", str(data["failed"]), f"Sobre todo en {worst}" if worst and data["failed"] else "",
                              warn=True))
            body.append(tiles)
            columns = Gtk.Box(spacing=20)
            left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, hexpand=True)
            right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, css_classes=["side-column"])
            columns.append(left)
            columns.append(right)
            body.append(columns)
            per = card("Por instancia", "tiempo jugado")
            top = max((i["seconds"] for i in data["per_instance"]), default=1) or 1
            for item in data["per_instance"][:8]:
                row = Gtk.Box(spacing=14, css_classes=["bar-row"])
                name = label(item["name"], "kv-value")
                name.set_size_request(150, -1)
                name.set_ellipsize(Pango.EllipsizeMode.END)
                row.append(name)
                bar = Gtk.ProgressBar(css_classes=["neutral-bar"], hexpand=True, valign=Gtk.Align.CENTER)
                bar.set_fraction(item["seconds"] / top)
                row.append(bar)
                total = label(tiempo.short(item["seconds"]), "kv-value")
                total.set_size_request(90, -1)
                total.set_xalign(1)
                row.append(total)
                per.append(row)
            if not data["per_instance"]:
                per.append(label("Todavía no hay sesiones en este período.", "empty-row"))
            left.append(per)
            series = estadisticas.daily(14)
            seconds = [value for _, value in series]
            chart = card("Últimos 14 días", "horas por día")
            if any(seconds):
                best = max(range(len(seconds)), key=seconds.__getitem__)
                chart.get_first_child().append(Gtk.Box(hexpand=True))
                chart.get_first_child().append(label(f"máx. {tiempo.short(seconds[best])} · {series[best][0]:%d/%m}",
                                                     "card-meta-row"))
                area = Gtk.DrawingArea(content_height=120, hexpand=True, css_classes=["chart"])
                area.set_draw_func(self.draw_daily, seconds)
                chart.append(area)
                days = Gtk.Box(homogeneous=True)
                for day, _ in series:
                    days.append(label(("lun", "mar", "mié", "jue", "vie", "sáb", "dom")[day.weekday()], "card-meta-row"))
                chart.append(days)
            else:
                chart.append(label("Sin partidas en los últimos 14 días.", "empty-row"))
            left.append(chart)
            last = card("Últimas sesiones")
            for item in data["recent"][:5]:
                row = Gtk.Box(spacing=10, css_classes=["bar-row"])
                texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
                texts.append(label(names.get(item["instance"], item["instance"]), "kv-value"))
                texts.append(label(item["start"][:16].replace("T", " "), "card-meta-row"))
                row.append(texts)
                if not item["ok"]:
                    row.append(Gtk.Label(label=i18n.tr("Se cerró con error"), css_classes=["state", "state-warn"]))
                row.append(label(tiempo.short(item["seconds"]), "kv-value"))
                last.append(row)
            if not data["recent"]:
                last.append(label("Todavía no hay sesiones.", "empty-row"))
            right.append(last)
            memory = estadisticas.system_memory_mb()
            if memory["total"]:
                box = card("Memoria del sistema", f"total {size_text(memory['total'] * 1024**2)}")
                if memory["available"] is not None:
                    used = memory["total"] - memory["available"]
                    bar = Gtk.ProgressBar(css_classes=["neutral-bar"])
                    bar.set_fraction(used / memory["total"])
                    box.append(bar)
                    line = Gtk.Box()
                    line.append(label(f"En uso {size_text(used * 1024**2)}", "card-meta-row"))
                    line.append(Gtk.Box(hexpand=True))
                    line.append(label(f"Libre {size_text(memory['available'] * 1024**2)}", "card-meta-row"))
                    box.append(line)
                right.append(box)
            errors = estadisticas.recent_errors()
            if errors:
                box = card("Errores recientes de Nova")
                for line in errors:
                    text = label(line, "muted")
                    text.set_wrap(True)
                    box.append(text)
                right.append(box)

        def clear():
            def run():
                estadisticas.clear()
                self.status.set_text("Las estadísticas locales se borraron.")
                render()

            self.confirm("Borrar estadísticas", "Se borra el historial de sesiones guardado en esta computadora. "
                         "El tiempo jugado de cada instancia no cambia.", "Borrar", run, danger=True)

        render()
        self.show_page(page)

    @staticmethod
    def draw_daily(area, cr, width, height, seconds):
        """Barras de horas por día en gris neutro (`bar`): el cian no decora los datos."""
        color = area.get_color()
        top = max(seconds) or 1
        slot = width / len(seconds)
        cr.set_source_rgba(color.red, color.green, color.blue, color.alpha)
        for index, value in enumerate(seconds):
            tall = max(3, (height - 4) * value / top) if value else 3
            x = index * slot + slot * 0.18
            cr.rectangle(x, height - tall, slot * 0.64, tall)
            cr.fill()

    def show_news(self):
        page = Gtk.Window(title="Novedades")
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, css_classes=["menu"])
        content.append(label("Novedades de Nova", "subheading"))
        status = label("Consultando GitHub…", "muted")
        content.append(status)
        scroller = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        scroller.set_child(body)
        content.append(scroller)
        page.set_child(content)
        repo = self.preferences.get("release_repo", self.release_repo)

        def render(releases, failure):
            if failure:
                status.set_text(failure)
                return
            status.set_text("" if releases else "Todavía no hay versiones publicadas.")
            for item in releases:
                card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, css_classes=["job"])
                card.append(label(f"{item['name']}  ·  {item['date']}", "job-title"))
                text = label(item["body"] or "Sin notas.", "muted")
                text.set_wrap(True)
                text.set_selectable(True)
                card.append(text)
                card.append(button("Ver en GitHub", lambda url=item["url"]: Gio.AppInfo.launch_default_for_uri(url, None),
                                   "quiet-button"))
                body.append(card)

        def worker():
            try:
                releases = actualizaciones.recent_releases(repo)
            except (OSError, ValueError, KeyError, actualizaciones.requests.RequestException) as error:
                GLib.idle_add(render, [], f"No se pudieron consultar las novedades: {error}")
            else:
                GLib.idle_add(render, releases, None)

        threading.Thread(target=worker, daemon=True).start()
        self.show_page(page)
