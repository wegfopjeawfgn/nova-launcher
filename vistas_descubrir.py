"""Nova window: Descubrir, Modrinth and CurseForge in one list with a detail panel."""
import threading

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk, Pango

import biblioteca
import catalogo
import credenciales
import curseforge
import descubrir
import errores
import i18n
import inicio
import motor
from iconos import Ico
from widgets import label, button

MODRINTH_TYPES = {"mod": "mod", "modpack": "modpack", "shader": "shader", "resourcepack": "resourcepack"}


class DescubrirMixin:
    def show_discover(self, category=None):
        if self.busy:
            return
        folders = [folder for folder in self.instances]
        target = self.selected if self.selected in self.instances else (folders[0] if folders else None)
        state = {"category": category or "mod", "query": "", "order": "relevance", "tag": None, "compat": True,
                 "sources": {"modrinth": True, "curseforge": True}, "items": [], "chosen": None, "serial": 0,
                 "installed": {}, "versions": [], "version": None, "target": target, "installing": False}
        page = Gtk.Window(title="Descubrir")
        page.bare = True
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        head = Gtk.Box(spacing=10, valign=Gtk.Align.END)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        titles.append(label("Descubrir", "heading"))
        titles.append(label("Modrinth y CurseForge en un solo lugar. Solo se muestra lo que funciona en la instancia elegida.",
                            "page-sub"))
        head.append(titles)
        head.append(label("Instalar en", "page-sub"))
        names = Gtk.StringList()
        for folder in folders:
            names.append(self.instances[folder]["name"])
        picker = Gtk.DropDown(model=names, valign=Gtk.Align.CENTER)
        if target in folders:
            picker.set_selected(folders.index(target))
        picker.update_property([Gtk.AccessibleProperty.LABEL], ["Instalar en"])
        head.append(picker)
        root.append(head)

        tools = Gtk.Box(spacing=10)
        seg = Gtk.Box(css_classes=["seg"], valign=Gtk.Align.CENTER)
        seg_buttons = {}
        for key, title in descubrir.CATEGORIES:
            control = Gtk.Button(label=title, css_classes=["seg-button"])
            control.connect("clicked", lambda _, k=key: (state.update(category=k, tag=None, chosen=None), load()))
            seg.append(control)
            seg_buttons[key] = control
        tools.append(seg)
        query = Gtk.SearchEntry(placeholder_text="Buscar", hexpand=True, valign=Gtk.Align.CENTER)
        tools.append(query)
        order_names = Gtk.StringList()
        for _, title in descubrir.ORDERS:
            order_names.append(f"Orden: {title}")
        order = Gtk.DropDown(model=order_names, valign=Gtk.Align.CENTER)
        tools.append(order)
        root.append(tools)

        chips = Gtk.Box(spacing=8)
        root.append(chips)
        body = Gtk.Box(spacing=16, vexpand=True)
        listing = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["card-box"], hexpand=True)
        scroller = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        scroller.set_child(rows)
        listing.append(scroller)
        body.append(listing)
        detail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["card-box"])
        detail.set_size_request(380, -1)
        detail.set_hexpand(False)
        detail.set_halign(Gtk.Align.END)
        body.append(detail)
        root.append(body)
        page.set_child(root)
        feedback = label("", "page-sub")
        root.append(feedback)

        def instance():
            return self.instances.get(state["target"])

        def chip(title, on, action, icon=None):
            control = Gtk.Button(css_classes=["filter-chip"] + (["on"] if on else []))
            line = Gtk.Box(spacing=6)
            if on and icon:
                line.append(Ico(icon, 12))
            line.append(label(title))
            control.set_child(line)
            control.connect("clicked", lambda _: action())
            return control

        def draw_chips():
            while (child := chips.get_first_child()):
                chips.remove(child)
            mods = state["category"] == "mod"
            for source, title in (("modrinth", "Modrinth"), ("curseforge", "CurseForge")):
                if source == "curseforge" and not mods:
                    continue
                chips.append(chip(title, state["sources"][source], lambda s=source: toggle_source(s), "check"))
            if state["category"] in ("mod", "modpack"):
                chips.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
                for tag in ("optimization", "utility", "decoration", "technology", "adventure"):
                    chips.append(chip(descubrir.TAGS[tag], state["tag"] == tag, lambda t=tag: set_tag(t)))
            chips.append(Gtk.Box(hexpand=True))
            if state["category"] != "modpack":
                chips.append(label("Solo compatibles", "page-sub"))
                switch = Gtk.Switch(active=state["compat"], valign=Gtk.Align.CENTER)
                switch.connect("notify::active", lambda s, _p: (state.update(compat=s.get_active()), load()))
                chips.append(switch)
            for key, control in seg_buttons.items():
                (control.add_css_class if key == state["category"] else control.remove_css_class)("seg-active")

        def toggle_source(source):
            state["sources"][source] = not state["sources"][source]
            if not any(state["sources"].values()):
                state["sources"][source] = True
            load()

        def set_tag(tag):
            state["tag"] = None if state["tag"] == tag else tag
            load()

        def load(*_):
            state["serial"] += 1
            serial = state["serial"]
            category, text, tag = state["category"], query.get_text().strip(), state["tag"]
            current = instance()
            draw_chips()
            if category == "mod" and current and current["loader"] == "vanilla" and state["compat"]:
                show_items(serial, [], {}, "Esta instancia es Vanilla y no admite mods. Elegí otra en «Instalar en» o apagá «Solo compatibles».")
                return
            if category != "modpack" and not current:
                show_items(serial, [], {}, "Creá una instancia para instalar este tipo de contenido.")
                return
            feedback.set_text("Buscando…")
            key = credenciales.load_api_key() if category == "mod" and state["sources"]["curseforge"] else ""
            want_modrinth = state["sources"]["modrinth"]
            folder = state["target"]
            known = {entry["modrinth_pack"] for entry in self.instances.values() if entry.get("modrinth_pack")}

            def worker():
                found, notes, installed = [], [], {}
                if want_modrinth:
                    try:
                        page_ = catalogo.search(text, category, current, order=state["order"], tag=tag,
                                                compatible=state["compat"])
                        found.append([descubrir.from_modrinth(hit) for hit in page_["hits"]])
                        ids = {hit["project_id"] for hit in page_["hits"]}
                        installed = ({i: "Instalado" for i in ids & known} if category == "modpack"
                                     else biblioteca.installed_projects(folder, category, ids))
                    except Exception as error:  # network, JSON or API errors: show them, keep the other source
                        errores.record(error, "vistas_descubrir.modrinth")
                        notes.append(f"Modrinth no respondió: {error}")
                if category == "mod" and state["sources"]["curseforge"]:
                    if not key:
                        notes.append("CurseForge necesita tu clave de API (se guarda en esta computadora): pegala abajo.")
                    elif tag:
                        notes.append("Las categorías solo filtran Modrinth.")
                    else:
                        try:
                            result = curseforge.search(key, text, game_version=current["version"] if current and state["compat"] else None,
                                                       loader=current["loader"] if current and state["compat"] else None)
                            found.append([descubrir.from_curseforge(mod) for mod in result["results"]])
                        except curseforge.CurseForgeError as error:
                            notes.append(f"CurseForge: {error}")
                GLib.idle_add(show_items, serial, descubrir.interleave(*found) if found else [], installed, " ".join(notes))

            threading.Thread(target=worker, daemon=True).start()

        def show_items(serial, items, installed, note):
            if serial != state["serial"]:
                return
            state["items"], state["installed"] = items, installed
            while (child := rows.get_first_child()):
                rows.remove(child)
            feedback.set_text(note or (f"{len(items)} resultados" if items else "Sin resultados. Probá con otro término."))
            if items and (state["chosen"] is None or state["chosen"] not in [(i["source"], i["id"]) for i in items]):
                state["chosen"] = (items[0]["source"], items[0]["id"])
            for item in items:
                rows.append(row(item))
            draw_detail()

        def tile(item, size=44):
            if item["icon"]:
                frame = biblioteca.artwork({"icon_url": item["icon"]})
                frame.set_size_request(size, size)
                return frame
            box = Gtk.Box(css_classes=["thumb", "letter-tile"], valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
            box.set_size_request(size, size)
            box.append(label(item["title"][:1].upper() or "?", "letter"))
            return box

        def row(item):
            chosen = state["chosen"] == (item["source"], item["id"])
            line = Gtk.Box(spacing=14, css_classes=["list-row"] + (["sel"] if chosen else []))
            line.append(tile(item))
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True)
            top = Gtk.Box(spacing=8)
            name = label(item["title"], "catalog-title")
            name.set_ellipsize(Pango.EllipsizeMode.END)
            top.append(name)
            top.append(label(item["source"].upper(), "mono-meta"))
            text.append(top)
            summary = label(item["summary"], "page-sub")
            summary.set_ellipsize(Pango.EllipsizeMode.END)
            summary.set_xalign(0)
            text.append(summary)
            if item["tags"]:
                tags = Gtk.Box(spacing=6)
                for tag in item["tags"]:
                    tags.append(label(tag, "tag"))
                text.append(tags)
            line.append(text)
            done = state["installed"].get(item["id"]) if item["source"] == "modrinth" else None
            if done:
                line.append(Gtk.Label(label=done, css_classes=["chip", "state-ok"], valign=Gtk.Align.CENTER))
            elif instance() or state["category"] == "modpack":
                quick = button("Instalar", lambda: pick_and_install(item))
                quick.set_valign(Gtk.Align.CENTER)
                line.append(quick)
            click = Gtk.GestureClick()
            click.connect("released", lambda *_: (state.update(chosen=(item["source"], item["id"]), versions=[], version=None, auto=False),
                                                  refresh_rows(), draw_detail()))
            line.add_controller(click)
            return line

        def pick_and_install(item):
            state.update(chosen=(item["source"], item["id"]), auto=True)
            if item["source"] == "curseforge" or (state["versions"] and state["versions"][0] == item["id"]):
                state["auto"] = False
                install(item)
                return
            state.update(versions=[], version=None)
            refresh_rows()
            draw_detail()

        def refresh_rows():
            while (child := rows.get_first_child()):
                rows.remove(child)
            for item in state["items"]:
                rows.append(row(item))

        def chosen_item():
            return next((i for i in state["items"] if (i["source"], i["id"]) == state["chosen"]), None)

        def draw_detail():
            while (child := detail.get_first_child()):
                detail.remove(child)
            item = chosen_item()
            if not item:
                detail.append(label("Elegí un resultado para ver sus versiones.", "page-sub"))
                return
            current = instance()
            head_ = Gtk.Box(spacing=12, css_classes=["list-row"])
            head_.append(tile(item, 52))
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
            texts.append(label(item["title"], "section-title"))
            kind = dict(descubrir.CATEGORIES)[state["category"]]
            texts.append(label(f"{item['source'].capitalize()} · {kind}" + (f" · {item['author']}" if item["author"] else ""), "page-sub"))
            head_.append(texts)
            detail.append(head_)
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=14,
                            margin_start=16, margin_end=16, margin_bottom=14)
            summary = label(item["summary"])
            summary.set_wrap(True)
            summary.set_max_width_chars(40)
            inner.append(summary)
            inner.append(label("VERSIONES" + (f" PARA {motor.LOADERS[current['loader']].upper()} {current['version']}"
                                              if current and state["category"] == "mod" else ""), "nav-caption-flat"))
            versions = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            inner.append(versions)
            inner.append(label_note("Nova comprueba el hash del archivo antes de copiarlo y no reemplaza nada sin preguntar."))
            detail.append(Gtk.ScrolledWindow(child=inner, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER))
            actions = Gtk.Box(spacing=10, margin_start=16, margin_end=16, margin_bottom=16)
            web = self.discover_web_url(item)
            if web:
                actions.append(button("", lambda: Gio.AppInfo.launch_default_for_uri(web, None), "quiet-button"))
                actions.get_first_child().set_child(Ico("ext", 16))
                actions.get_first_child().update_property([Gtk.AccessibleProperty.LABEL], ["Abrir en la web"])
            go = Gtk.Button(css_classes=["primary", "play-button"], hexpand=True)
            is_pack = state["category"] == "modpack"
            go.set_child(label("Instalar como instancia nueva" if is_pack else
                               f"Instalar en {current['name']}" if current else "Instalar"))
            installed_already = state["installed"].get(item["id"]) and not is_pack
            go.set_sensitive(bool(current or is_pack) and not installed_already and not state["installing"])
            go.connect("clicked", lambda _: install(item))
            actions.append(go)
            detail.append(actions)
            fill_versions(item, versions)

        def label_note(text):
            box = Gtk.Box(spacing=10, css_classes=["note"])
            box.append(Ico("shield", 16))
            note = label(text)
            note.set_wrap(True)
            note.set_max_width_chars(40)
            box.append(note)
            return box

        def fill_versions(item, box):
            if item["source"] == "curseforge":
                box.append(label("Se instala el archivo más reciente compatible con la instancia.", "page-sub"))
                return
            if state["versions"] and state["versions"][0] == item["id"]:
                draw_versions(box, state["versions"][1])
                return
            box.append(label("Buscando versiones…", "page-sub"))
            serial = state["serial"]
            chosen = state["chosen"]

            def worker():
                try:
                    found = catalogo.releases(item["id"], state["category"], instance())
                except Exception as error:
                    errores.record(error, "vistas_descubrir.versions")
                    found = None
                GLib.idle_add(got_versions, serial, chosen, item["id"], found)

            threading.Thread(target=worker, daemon=True).start()

        def got_versions(serial, chosen, project, found):
            if serial != state["serial"] or chosen != state["chosen"]:
                return
            state["versions"] = [project, found or []]
            if found:
                state["version"] = next((v["id"] for v in found if v["version_type"] == "release"), found[0]["id"])
            draw_detail()
            if state.pop("auto", False) and found:
                install(chosen_item())

        def draw_versions(box, found):
            if not found:
                box.append(label("No hay versiones compatibles con esta instancia.", "page-sub"))
                return
            group = None
            recommended = next((v["id"] for v in found if v["version_type"] == "release"), found[0]["id"])
            for release in found[:5]:
                line = Gtk.Box(spacing=10, css_classes=["kv-row"])
                radio = Gtk.CheckButton(active=state["version"] == release["id"])
                if group is None:
                    group = radio
                else:
                    radio.set_group(group)
                radio.connect("toggled", lambda r, rid=release["id"]: r.get_active() and state.update(version=rid))
                line.append(radio)
                line.append(label(release["version_number"], "catalog-title"))
                if release["id"] == recommended:
                    line.append(label("Recomendada", "chip"))
                line.append(Gtk.Box(hexpand=True))
                age = descubrir.age_seconds(release.get("date_published"))
                if age is not None:
                    line.append(label(inicio.ago(age), "page-sub"))
                box.append(line)

        def install(item):
            current = instance()
            if state["installing"]:
                return
            if item["source"] == "curseforge":
                key = credenciales.load_api_key()
                if key and current:
                    self.submit("curseforge", f"CurseForge · {item['title']}",
                                lambda entry: self.run_curseforge_install(
                                    entry, key, {"id": item["id"], "name": item["title"]}, state["target"], current),
                                lambda: install(item))
                    feedback.set_text(f"«{item['title']}» se agregó a Descargas.")
                return
            release = next((v for v in state["versions"][1] if v["id"] == state["version"]), None) if state["versions"] else None
            if not release or self.cancel_download:
                feedback.set_text("Elegí una versión para instalar.")
                return
            cancel = threading.Event()
            self.cancel_download = cancel
            state["installing"] = True
            draw_detail()
            self.set_download_progress(f"Descargando {item['title']} de Modrinth…")
            category = state["category"]

            def progress(message):
                if cancel.is_set():
                    raise InterruptedError("Descarga cancelada.")
                GLib.idle_add(self.set_download_progress, message)

            def done(folder, error):
                self.cancel_download = None
                state["installing"] = False
                self.set_download_progress(error or "Contenido de Modrinth instalado.")
                if folder:
                    self.selected = folder
                self.refresh()
                if not error:
                    state["installed"] = {**state["installed"], item["id"]: "Instalado"}
                else:
                    feedback.set_text(f"No se completó la descarga: {error}")
                refresh_rows()
                draw_detail()

            def worker():
                try:
                    if category == "modpack":
                        folder = catalogo.install_pack(release, self.preferences["memory"], progress=progress)
                    else:
                        catalogo.install_content(state["target"], current, category, release, progress=progress)
                        folder = None
                except InterruptedError:
                    GLib.idle_add(done, None, "Descarga cancelada.")
                except Exception as error:
                    errores.record(error, "vistas_descubrir.install")
                    GLib.idle_add(done, None, str(error))
                else:
                    GLib.idle_add(done, folder, None)

            threading.Thread(target=worker, daemon=True).start()

        def change_target(*_):
            index = picker.get_selected()
            if 0 <= index < len(folders):
                state.update(target=folders[index], versions=[], version=None)
                load()

        picker.connect("notify::selected", change_target)
        query.connect("activate", lambda _: load())
        query.connect("search-changed", lambda _: (GLib.source_remove(state["timer"]) if state.get("timer") else None,
                                                   state.update(timer=GLib.timeout_add(500, lambda: (state.update(timer=0), load(), False)[1]))))
        order.connect("notify::selected", lambda o, _p: (state.update(order=descubrir.ORDERS[o.get_selected()][0]), load()))
        key_row = Gtk.Box(spacing=8)
        key_entry = Gtk.PasswordEntry(placeholder_text="Clave de API de CurseForge", hexpand=True, show_peek_icon=True)
        key_entry.update_property([Gtk.AccessibleProperty.LABEL], ["Clave de API de CurseForge"])
        key_row.append(key_entry)

        def save_key():
            value = key_entry.get_text().strip()
            if not curseforge.api_key_ok(value):
                feedback.set_text("La clave no tiene un formato válido.")
                return
            try:
                credenciales.save_api_key(value)
            except OSError as error:
                feedback.set_text(f"No se pudo guardar la clave: {error}")
                return
            key_entry.set_text("")
            key_row.set_visible(False)
            load()

        key_row.append(button("Guardar clave", save_key))
        key_row.set_visible(not credenciales.load_api_key())
        root.append(key_row)
        self.show_page(page)
        load()

    @staticmethod
    def discover_web_url(item):
        if item["source"] == "curseforge":
            return item.get("url") or ""
        if item.get("slug"):
            return f"https://modrinth.com/{item.get('type', 'mod')}/{item['slug']}"
        return ""
