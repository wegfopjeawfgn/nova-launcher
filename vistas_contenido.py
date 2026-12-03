"""Nova window: «Contenido» tab of an instance, a table of installed mods, shaders and textures with updates."""
import threading

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk, Pango

import biblioteca
import catalogo
import errores
import motor
from iconos import Ico
from widgets import label, button

KINDS = (("mod", "Mods"), ("shader", "Shaders"), ("resourcepack", "Texturas"))
WIDTHS = (190, 120, 70)  # versión, origen, activo


def content_view(app, folder):
    instance = app.instances[folder]
    database = folder / "downloads.json"
    state = {"kind": "mod", "query": "", "checked": set(), "busy": False, "checking": False}
    found = {"updates": {}, "origins": {}, "numbers": {}, "known": set(), "projects": {}}  # filled by the update check
    view = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
    banner = Gtk.Box(spacing=14, css_classes=["note", "note-warn"], visible=False)
    view.append(banner)
    tools = Gtk.Box(spacing=10)
    seg = Gtk.Box(css_classes=["seg"], valign=Gtk.Align.CENTER)
    seg_buttons = {}
    for key, title in KINDS:
        control = Gtk.Button(css_classes=["seg-button"])
        control.connect("clicked", lambda _, k=key: (state.update(kind=k), draw()))
        seg.append(control)
        seg_buttons[key] = (control, title)
    tools.append(seg)
    query = Gtk.SearchEntry(placeholder_text="Filtrar instalados", hexpand=True, valign=Gtk.Align.CENTER)
    tools.append(query)
    check_button = button("Buscar actualizaciones", lambda: check_updates())
    tools.append(check_button)
    tools.append(button("Importar archivo", lambda: app.import_files(
        category=state["kind"], folder=folder, parent=view.get_root(), after=draw)))
    tools.append(button("Explorar más", lambda: (setattr(app, "selected", folder), app.show_discover(state["kind"]))))
    view.append(tools)
    table = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["card-box"])
    view.append(table)
    status = label("", "page-sub")
    view.append(status)

    def entries():
        return motor.read(database, {})

    def files_of(kind):
        return biblioteca.content_files(folder, kind)

    def column(widget, width):
        widget.set_size_request(width, -1)
        widget.set_halign(Gtk.Align.START)
        return widget

    def draw():
        for key, (control, title) in seg_buttons.items():
            control.set_label(f"{title}  {len(files_of(key))}")
            (control.add_css_class if key == state["kind"] else control.remove_css_class)("seg-active")
        draw_banner()
        while (child := table.get_first_child()):
            table.remove(child)
        kind, text = state["kind"], query.get_text().strip().casefold()
        tracked = {(e["category"], e["file"]): (project, e) for project, e in entries().items()}
        rows = []
        for file in files_of(kind):
            disabled = kind == "mod" and file.name.endswith(".disabled")
            plain = file.name.removesuffix(".disabled") if disabled else file.name
            project, entry = tracked.get((kind, plain), (None, None))
            project = project or found["projects"].get(plain)
            title = entry["name"] if entry else plain.removesuffix(".jar").removesuffix(".zip")
            if text and text not in f"{title} {file.name}".casefold():
                continue
            rows.append((file, plain, disabled, project, entry, title))
        head = Gtk.Box(spacing=12, css_classes=["group-row"])
        updatable = [r for r in rows if r[3] in found["updates"]]
        all_box = Gtk.CheckButton(active=bool(updatable) and all(r[3] in state["checked"] for r in updatable),
                                  sensitive=bool(updatable), valign=Gtk.Align.CENTER)
        all_box.connect("toggled", lambda b: (state["checked"].update(r[3] for r in updatable) if b.get_active()
                                              else state["checked"].difference_update(r[3] for r in updatable), draw_banner(), draw_rows_only()))
        head.append(all_box)
        head.append(Gtk.Box(hexpand=True))
        for title, width in zip(("VERSIÓN", "ORIGEN", "ACTIVO"), WIDTHS):
            head.append(column(label(title, "nav-caption-flat"), width))
        head.append(Gtk.Box(width_request=50))
        table.append(head)
        scroller = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER, min_content_height=240)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        scroller.set_child(body)
        table.append(scroller)
        state["body"], state["rows"] = body, rows
        draw_rows_only()
        if not rows:
            body.append(label("Sin coincidencias." if text else "Todavía no hay contenido de este tipo.", "page-sub"))
            body.get_first_child().set_margin_start(16)
            body.get_first_child().set_margin_top(14)
            body.get_first_child().set_margin_bottom(14)

    def draw_rows_only():
        body = state["body"]
        while (child := body.get_first_child()):
            body.remove(child)
        for file, plain, disabled, project, entry, title in state["rows"]:
            body.append(row(file, plain, disabled, project, entry, title))

    def row(file, plain, disabled, project, entry, title):
        update = found["updates"].get(project)
        line = Gtk.Box(spacing=12, css_classes=["list-row"], sensitive=True)
        if disabled:
            line.add_css_class("dim")
        if update:
            box = Gtk.CheckButton(active=project in state["checked"], valign=Gtk.Align.CENTER)
            box.connect("toggled", lambda b, p=project: ((state["checked"].add if b.get_active() else state["checked"].discard)(p),
                                                          draw_banner()))
            line.append(box)
        else:
            line.append(Gtk.Box(width_request=18))
        tile = Gtk.Box(css_classes=["thumb", "letter-tile"], valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        tile.set_size_request(34, 34)
        tile.append(label(title[:1].upper() or "?", "letter"))
        line.append(tile)
        names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1, hexpand=True, valign=Gtk.Align.CENTER)
        name = label(title, "catalog-title")
        name.set_ellipsize(Pango.EllipsizeMode.END)
        names.append(name)
        meta = label(file.name, "mono-meta")
        meta.set_ellipsize(Pango.EllipsizeMode.END)
        names.append(meta)
        line.append(names)
        version = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER)
        number = found["numbers"].get(plain)
        if disabled:
            version.append(Gtk.Label(label="Desactivado", css_classes=["chip"]))
        elif update:
            version.append(label(number or "?", "page-sub"))
            version.append(Ico("chev", 12))
            version.append(label(update["version_number"], "catalog-title"))
        elif plain in found["known"] and number:
            version.append(label(number))
            version.append(Gtk.Label(label="Al día", css_classes=["chip", "state-ok"]))
        else:
            version.append(label("—", "page-sub"))
        line.append(column(version, WIDTHS[0]))
        origin = "Modrinth" if plain in found["known"] or project else ("Archivo local" if found.get("done") else "—")
        line.append(column(label(origin, "page-sub"), WIDTHS[1]))
        switch = Gtk.Switch(active=not disabled, valign=Gtk.Align.CENTER, sensitive=state["kind"] == "mod")
        switch.connect("notify::active", lambda s, _p, f=file, d=disabled: s.get_active() == d and toggle(f))
        line.append(column(switch, WIDTHS[2]))
        menu = Gtk.MenuButton(icon_name="view-more-symbolic", css_classes=["flat"], valign=Gtk.Align.CENTER)
        popover = Gtk.Popover()
        options = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, css_classes=["action-menu"])
        if project and entry and entry.get("rollback"):
            options.append(button("Volver a la versión anterior", lambda p=project: (popover.popdown(), change(
                lambda: catalogo.restore_mod(folder, p), "Versión anterior restaurada."))))
        options.append(button("Mover a la Papelera", lambda f=file, p=project: (popover.popdown(), remove(f, p)), "danger"))
        popover.set_child(options)
        menu.set_popover(popover)
        line.append(menu)
        return line

    def draw_banner():
        count = len([p for p in state["checked"] if p in found["updates"]])
        total = len(found["updates"])
        banner.set_visible(bool(total))
        while (child := banner.get_first_child()):
            banner.remove(child)
        if not total:
            return
        banner.append(Ico("refresh", 20))
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        text.append(label(f"{total} actualizaciones para {motor.LOADERS[instance['loader']]} {instance['version']}", "note-title"))
        text.append(label("Nova guarda la versión anterior de cada mod; la restaurás desde su menú.", "page-sub"))
        banner.append(text)
        go = button(f"Actualizar {count} mods", lambda: apply_updates(), "primary")
        go.set_sensitive(count > 0 and not state["busy"])
        go.set_valign(Gtk.Align.CENTER)
        banner.append(go)

    def toggle(path):
        try:
            with motor.instance_lock(folder):
                target = path.with_suffix("") if path.name.endswith(".disabled") else path.with_name(path.name + ".disabled")
                if target.exists():
                    raise ValueError(f"Ya existe {target.name}.")
                path.rename(target)
        except (OSError, RuntimeError, ValueError) as error:
            status.set_text(str(error))
        else:
            status.set_text("Estado del mod actualizado.")
            app.refresh()
        draw()

    def remove(target, project):
        try:
            with motor.instance_lock(folder):
                data = entries()
                Gio.File.new_for_path(str(target)).trash(None)
                data.pop(project, None)
                motor.save(database, data)
        except (GLib.Error, OSError, RuntimeError) as error:
            status.set_text(str(error))
        else:
            status.set_text("Archivo movido a la Papelera.")
            app.refresh()
        draw()

    def change(task, message):
        state["busy"] = True
        view.set_sensitive(False)
        status.set_text("Preparando cambio…")

        def finish(error):
            state["busy"] = False
            view.set_sensitive(True)
            status.set_text(f"No se pudo completar: {error}" if error else message)
            app.refresh()
            found["updates"].clear()
            check_updates(silent=True)
            draw()

        def worker():
            try:
                task()
            except Exception as error:
                errores.record(error, "vistas_contenido.change")
                GLib.idle_add(finish, str(error))
            else:
                GLib.idle_add(finish, None)

        threading.Thread(target=worker, daemon=True).start()

    def check_updates(silent=False):
        paths = files_of("mod")
        if not paths or state["checking"]:
            if not paths and not silent:
                status.set_text("Todavía no hay mods instalados.")
            return
        state["checking"] = True
        check_button.set_sensitive(False)
        if not silent:
            status.set_text("Buscando actualizaciones compatibles…")

        def finished(result, error):
            state["checking"] = False
            check_button.set_sensitive(True)
            if error:
                status.set_text("No se pudieron consultar las actualizaciones de Modrinth.")
            else:
                found.update(result, done=True)
                state["checked"] = set(result["updates"])
                if not silent:
                    status.set_text(f"{len(result['updates'])} mods con actualización" if result["updates"] else "Mods al día.")
            if view.get_root() is not None:
                draw()

        def worker():
            matches, origins, numbers, known, projects = {}, {}, {}, set(), {}
            try:
                hashes, by_file = {}, {}
                for path in paths:
                    stat = path.stat()
                    digest = biblioteca.content_hash(path, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
                    hashes.setdefault(digest, path)
                    by_file[digest] = path.name.removesuffix(".disabled")
                current = catalogo.versions_by_hash(hashes)
                latest = catalogo.updates_by_hash(current, instance)
                for digest, version in current.items():
                    plain = by_file[digest]
                    known.add(plain)
                    numbers[plain] = version.get("version_number")
                    projects[plain] = version["project_id"]
                    new = latest.get(digest)
                    project = version["project_id"]
                    if (new and new["version_type"] == "release" and new["id"] != version["id"]
                            and new["date_published"] > version["date_published"] and project not in matches):
                        matches[project] = new
                        origins[project] = (version["name"], version["id"], plain, version.get("version_number"))
            except Exception as error:  # network or API problem: report it, do not break the tab
                GLib.idle_add(finished, None, error)
                return
            GLib.idle_add(finished, {"updates": matches, "origins": origins, "numbers": numbers, "known": known, "projects": projects}, None)

        threading.Thread(target=worker, daemon=True).start()

    def apply_updates():
        chosen = [(p, found["origins"][p][0], found["updates"][p]) for p in state["checked"]
                  if p in found["updates"] and p in found["origins"]]
        if not chosen:
            return

        def apply():
            for count, (key, name, release) in enumerate(chosen):
                try:
                    with motor.instance_lock(folder):
                        data = entries()
                        if key not in data:  # mod importado a mano: Nova lo adopta para poder revertirlo
                            _, current_id, file, *_ = found["origins"][key]
                            data[key] = {"id": current_id, "file": file, "category": "mod", "name": name}
                            motor.save(database, data)
                    catalogo.install_content(folder, instance, "mod", release, update=True)
                except Exception as error:
                    errores.record(error, "vistas_contenido.apply")
                    raise ValueError(f"Se actualizaron {count} mods. Falló {name}: {error}") from error

        change(apply, f"{len(chosen)} mods actualizados. Podés revertirlos desde el menú de cada uno.")

    query.connect("search-changed", lambda _: draw())
    draw()
    if instance.get("client") != "pomme" and files_of("mod"):
        check_updates(silent=True)
    return view
