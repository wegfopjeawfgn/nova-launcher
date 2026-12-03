"""Nova window: cuentas."""
import re

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import GLib, Gtk

import cuenta_instancia
import i18n
import motor
from iconos import Ico
from widgets import label, button, thumb


class CuentasMixin:
    def update_accounts(self):
        name = self.microsoft[1]["name"] if self.microsoft_active else self.profile
        account = Gtk.Box(spacing=8)
        account.append(Ico("user", 16))
        account.append(label(name or "Cuentas"))
        if name:
            account.append(label("Microsoft" if self.microsoft_active else "Offline", "kind"))
        account.append(Ico("down", 14))
        self.accounts.set_child(account)
        self.accounts.update_property([Gtk.AccessibleProperty.LABEL],
                                      [f"Cuentas · {name}" if name else "Cuentas"])
        popover = Gtk.Popover()
        options = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        options.add_css_class("menu")
        options.append(button("Administrar cuentas…", lambda: (self.accounts.popdown(), self.show_accounts())))
        options.append(label("Cuenta Nova", "subheading"))
        nova = getattr(self, "nova_account", None)
        if nova:
            user = nova["usuario"]
            options.append(label(f"{user['avatar_emoji']}  {user['username']}", "muted"))
            options.append(button("Cerrar sesión de Nova", self.disconnect_nova, "quiet-button"))
        else:
            options.append(button("Iniciar sesión con Nova", self.connect_nova))
        options.append(Gtk.Separator())
        options.append(label("Cuentas de Minecraft", "subheading"))
        if name:
            options.append(button("Ver mi perfil", self.show_profile))
        if self.profiles:
            profiles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                        max_content_height=230, propagate_natural_height=True,
                                        propagate_natural_width=True)
            scroll.set_child(profiles)
            options.append(scroll)
            for profile in self.profiles:
                style = "primary" if profile == self.profile and not self.microsoft_active else None
                row = Gtk.Box(spacing=6)
                select = button(f"{profile} · Offline", lambda name=profile: self.select_profile(name), style)
                select.set_hexpand(True)
                row.append(select)
                remove = button("Quitar", lambda name=profile: self.confirm_remove_profile(name), "quiet-button")
                remove.update_property([Gtk.AccessibleProperty.LABEL], [f"Quitar perfil {profile}"])
                row.append(remove)
                profiles.append(row)
        if self.microsoft:
            options.append(button(f"{self.microsoft[1]['name']}    ·    Microsoft", self.select_microsoft,
                                  "primary" if self.microsoft_active else None))
            options.append(button("Quitar cuenta Microsoft", self.disconnect_microsoft, "quiet-button"))
        else:
            options.append(button("+  Conectar Microsoft", self.connect_microsoft))
            try:
                import cuentas
                has_own_id = bool(cuentas.default_client_id())
            except ImportError:   # the sign-in library is missing: the list of accounts must still open
                has_own_id = False
            if has_own_id:
                options.append(button("Conectar con mi propio ID…", lambda: self.connect_microsoft(own=True), "quiet-button"))
        options.append(button("+  Agregar cuenta offline", self.edit_profile))
        popover.set_child(options)
        self.accounts.set_popover(popover)

    def confirm_remove_profile(self, profile):
        self.accounts.popdown()
        dialog = Gtk.Dialog(title="Quitar perfil offline", transient_for=self.window, modal=True)
        dialog.add_button("Cancelar", Gtk.ResponseType.CANCEL)
        dialog.add_button("Quitar perfil", Gtk.ResponseType.OK).add_css_class("danger")
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        box = dialog.get_content_area()
        box.add_css_class("menu")
        message = label(f"¿Querés quitar «{profile}» de la lista de cuentas de Nova?")
        message.set_wrap(True)
        box.append(message)

        def respond(_, response):
            if response == Gtk.ResponseType.OK:
                try:
                    remaining = [name for name in self.profiles if name != profile]
                    active = self.profile if self.profile in remaining else next(iter(remaining), "")
                    motor.save(motor.ROOT / "accounts.json", {"active": active, "profiles": remaining})
                except OSError as error:
                    message.set_text(f"No se pudo quitar el perfil: {error}")
                    return
                self.profiles = remaining
                self.profile = active
                self.update_accounts()
                self.status.set_text(f"Perfil offline «{profile}» quitado.")
            dialog.destroy()

        dialog.connect("response", respond)
        dialog.present()

    def show_profile(self):
        self.accounts.popdown()
        online = self.microsoft_active
        name = self.microsoft[1]["name"] if online else self.profile
        dialog = Gtk.Window(title="Mi perfil", transient_for=self.window, modal=True,
                            default_width=420)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, css_classes=["menu"])
        box.append(label(name, "subheading"))
        box.append(label("Microsoft · Sesión activa" if online else "Perfil offline · Guardado en este equipo",
                         "muted"))
        count = sum(1 for _ in (motor.ROOT / "skins" / name).glob("*.png"))
        box.append(label(f"{count} skins guardadas · {len(self.profiles)} perfiles offline"))
        box.append(button("Copiar nombre", lambda: dialog.get_clipboard().set(name)))
        box.append(button("Abrir mis skins", lambda: (dialog.destroy(), self.open_skins())))
        box.append(button("Cambiar de cuenta", lambda: (dialog.destroy(), self.accounts.popup())))
        dialog.set_child(box)
        self.show_page(dialog)

    def open_skins(self):
        from skins import Editor
        Editor(self)

    # ---- Cuenta Nova: the shared Nova Studios account (name and avatar only; no plan here) ----

    def connect_nova(self):
        import threading
        import nova_cuenta
        from gi.repository import Gio
        self.accounts.popdown()
        cancelled = threading.Event()
        dialog = Gtk.Window(title="Iniciar sesión con Nova", transient_for=self.window, modal=True,
                            default_width=420)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, css_classes=["menu"])
        title = label("Conectando con Nova Studios…", "subheading")
        detail = label("Usá la misma cuenta que en Nova Music. Tu contraseña se escribe solo en la web.", "muted")
        detail.set_wrap(True)
        code = label("", "subheading")
        code.set_selectable(True)
        code.set_visible(False)
        reopen = button("Abrir el navegador de nuevo", lambda: None)
        reopen.set_visible(False)
        close = button("Cancelar", lambda: dialog.close(), "quiet-button")
        for widget in (title, detail, code, reopen, close):
            box.append(widget)
        dialog.set_child(box)
        dialog.connect("close-request", lambda *_: cancelled.set() or False)

        def failed(message):
            title.set_text("No se pudo conectar")
            detail.set_text(message)
            code.set_visible(False)
            reopen.set_visible(False)
            close.set_label("Cerrar")

        def waiting(connection):
            if cancelled.is_set():
                return
            title.set_text("Aprobá este código en tu navegador")
            detail.set_text("Se abrió la página de Nova Studios. Comprobá que el código coincide y pulsá «Conectar».")
            code.set_text(connection["codigo"])
            code.set_visible(True)
            reopen.connect("clicked", lambda *_: Gio.AppInfo.launch_default_for_uri(connection["pagina"], None))
            reopen.set_visible(True)
            Gio.AppInfo.launch_default_for_uri(connection["pagina"], None)

        def finished(result):
            if cancelled.is_set():
                return
            if result[0] == "aprobado":
                try:
                    nova_cuenta.save(result[1], result[2])
                except (OSError, nova_cuenta.CuentaError) as error:
                    failed(f"No se pudo guardar la sesión: {error}")
                    return
                self.nova_account = nova_cuenta.load()
                self.update_accounts()
                self.status.set_text(f"Cuenta Nova conectada · {self.nova_account['usuario']['username']}")
                dialog.destroy()
            elif result[0] == "rechazado":
                failed("La conexión se canceló desde la web. No se conectó nada.")
            elif result[0] == "expirado":
                failed("El código venció. Volvé a intentarlo desde Cuentas.")

        def worker():
            try:
                connection = nova_cuenta.start()
                GLib.idle_add(waiting, connection)
                result = nova_cuenta.wait_for_approval(connection, cancelled.is_set)
            except nova_cuenta.CuentaError as error:
                GLib.idle_add(failed, str(error))
                return
            GLib.idle_add(finished, result)

        threading.Thread(target=worker, daemon=True).start()
        self.show_page(dialog)

    def disconnect_nova(self):
        import threading
        import nova_cuenta
        self.accounts.popdown()
        account = getattr(self, "nova_account", None)
        nova_cuenta.clear()
        self.nova_account = None
        self.update_accounts()
        self.status.set_text("Sesión de Nova cerrada en este equipo.")
        if account:
            threading.Thread(target=nova_cuenta.revoke, args=(account["token"],), daemon=True).start()

    def refresh_nova(self):
        """At startup, refresh name and avatar; forget the session if it was revoked on the web."""
        import threading
        import nova_cuenta
        account = getattr(self, "nova_account", None)
        if not account:
            return

        def apply(user):
            if self.nova_account is not account:
                return
            if user is None:
                nova_cuenta.clear()
                self.nova_account = None
                self.status.set_text("La sesión de Nova venció. Volvé a iniciarla desde Cuentas.")
            elif user != account["usuario"]:
                try:
                    nova_cuenta.save(account["token"], user)
                except (OSError, nova_cuenta.CuentaError):
                    return
                self.nova_account = nova_cuenta.load()
            self.update_accounts()

        def worker():
            try:
                user = nova_cuenta.profile(account["token"])
            except nova_cuenta.CuentaError:
                return  # Offline: keep the saved name; never sign out for a network problem.
            GLib.idle_add(apply, user)

        threading.Thread(target=worker, daemon=True).start()

    def connect_microsoft(self, own=False):
        import cuentas
        cuentas.connect(self, own=own)

    def microsoft_guide(self, then):
        """Explain how to get an application ID, then continue to the form that asks for it."""
        import cuentas
        dialog = Gtk.Dialog(title="Conectar Microsoft", transient_for=self.window, modal=True, default_width=520)
        dialog.add_button("Cancelar", Gtk.ResponseType.CANCEL)
        dialog.add_button("Ya tengo el ID", Gtk.ResponseType.OK).add_css_class("primary")
        box = dialog.get_content_area()
        box.add_css_class("menu")
        box.set_spacing(8)
        box.append(label("Para conectar tu cuenta hace falta una aplicación de Microsoft", "subheading"))
        steps = ("1. Entrá a Azure con tu cuenta Microsoft (es gratis) y abrí «Registros de aplicaciones» → «Nuevo registro».",
                 "2. Tipos de cuenta: cuentas personales de Microsoft.",
                 f"3. URI de redirección: plataforma «Cliente público / nativo» y exactamente {cuentas.REDIRECT}",
                 "4. Registrá y copiá el «ID de aplicación (cliente)».",
                 "5. En «Autenticación» activá «Permitir flujos de cliente público».",
                 "6. Mojang tiene que aprobar la aplicación para usar los servicios de Minecraft; sin esa aprobación el inicio de sesión falla.")
        for step in steps:
            line = label(step, "muted")
            line.set_wrap(True)
            box.append(line)
        link = Gtk.LinkButton.new_with_label("https://portal.azure.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade",
                                             "Abrir los registros de aplicaciones de Azure")
        link.set_halign(Gtk.Align.START)
        box.append(link)

        def respond(_, response):
            dialog.destroy()
            if response == Gtk.ResponseType.OK:
                then()

        dialog.connect("response", respond)
        dialog.present()

    def use_microsoft(self, client_id, session):
        self.microsoft = (client_id, session)
        import credenciales
        credenciales.save_session(client_id, session)
        self.select_microsoft()
        self.status.set_text(f"Cuenta Microsoft conectada · {session['name']}")

    def select_microsoft(self):
        self.accounts.popdown()
        self.microsoft_active = True
        self.update_accounts()

    def disconnect_microsoft(self):
        self.accounts.popdown()
        self.microsoft = None
        self.microsoft_active = False
        import credenciales
        credenciales.clear_session()
        self.update_accounts()

    def edit_profile(self, after_save=None):
        self.accounts.popdown()

        def submit(name, _):
            if not re.fullmatch(r"[A-Za-z0-9_]{3,16}", name):
                raise ValueError("Usá entre 3 y 16 letras, números o guiones bajos.")
            profiles = self.profiles if name in self.profiles else [*self.profiles, name]
            self.save_accounts(name, profiles)
            if after_save:
                GLib.idle_add(after_save)

        self.form("Cuenta offline", "Nombre de jugador", "", submit)

    def save_accounts(self, name, profiles):
        motor.save(motor.ROOT / "accounts.json", {"active": name, "profiles": profiles})
        self.profile = name
        self.microsoft_active = False
        self.profiles = profiles
        self.update_accounts()

    def select_profile(self, name):
        self.accounts.popdown()
        try:
            self.save_accounts(name, self.profiles)
        except OSError as exc:
            self.status.set_text(str(exc))

    def show_accounts(self):
        """Página Cuentas: con qué cuenta juega cada instancia, perfiles offline, Microsoft, Nova y Roblox."""
        page = Gtk.Window(title="Cuentas")
        page.bare = True
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        root.append(label("Cuentas", "heading"))
        root.append(label("Con qué cuenta juega cada instancia. La sesión de Microsoft se guarda en un archivo que "
                          "solo tu usuario puede leer.", "page-sub"))
        columns = Gtk.Box(spacing=20)
        root.append(columns)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, css_classes=["side-column"])
        columns.append(left)
        columns.append(right)

        def row(title, detail, chips=(), actions=(), active=False):
            line = Gtk.Box(spacing=14, css_classes=["list-row"] + (["sel"] if active else []))
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
            head = Gtk.Box(spacing=8)
            head.append(label(title, "row-title"))
            for text, css in chips:
                head.append(Gtk.Label(label=i18n.tr(text), css_classes=["state", css]))
            texts.append(head)
            texts.append(label(detail, "card-meta-row"))
            line.append(texts)
            for action in actions:
                line.append(action)
            return line

        head = Gtk.Box(spacing=10)
        head.append(label("Minecraft", "section-title"))
        head.append(Gtk.Box(hexpand=True))
        head.append(button("Conectar Microsoft", lambda: (self.leave_page(), self.connect_microsoft()))
                    if not self.microsoft else Gtk.Box())
        head.append(button("Perfil offline", lambda: (self.leave_page(), self.edit_profile())))
        left.append(head)
        accounts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["card-box"])
        if self.microsoft:
            using = self.microsoft_active
            accounts.append(row(self.microsoft[1]["name"], "Microsoft · Java Edition",
                                [("Sesión activa", "state-ok")] if using else [],
                                [button("Usar", lambda: (self.select_microsoft(), self.show_accounts_again()))
                                 if not using else button("Mi perfil", self.show_profile),
                                 button("Quitar", lambda: (self.disconnect_microsoft(), self.show_accounts_again()),
                                        "quiet-button")], using))
        for name in self.profiles:
            using = name == self.profile and not self.microsoft_active
            accounts.append(row(name, "Perfil offline · guardado en este equipo",
                                [("Sesión activa", "state-ok"), ("Offline", "state-plain")] if using
                                else [("Offline", "state-plain")],
                                [button("Usar", lambda n=name: (self.select_profile(n), self.show_accounts_again()))
                                 if not using else Gtk.Box(),
                                 button("Quitar", lambda n=name: self.confirm_remove_profile(n), "quiet-button")], using))
        if not self.microsoft and not self.profiles:
            accounts.append(label("Todavía no hay cuentas. Conectá Microsoft o creá un perfil offline.", "empty-row"))
        left.append(accounts)
        note = Gtk.Box(spacing=12, css_classes=["note"])
        note.append(Ico("info", 18))
        text = label("Los perfiles offline sirven para jugar solo o en servidores sin verificación. No reemplazan "
                     "una cuenta comprada.", "muted")
        text.set_wrap(True)
        note.append(text)
        left.append(note)
        left.append(label("Por instancia", "section-title"))
        per = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["card-box"])
        choices = cuenta_instancia.options(self.profiles, self.microsoft[1]["name"] if self.microsoft else None)
        for folder, instance in self.instances.items():
            line = Gtk.Box(spacing=14, css_classes=["list-row"])
            line.append(thumb(instance, 36))
            line.append(label(instance["name"], "row-title"))
            line.get_last_child().set_hexpand(True)
            menu = Gtk.DropDown.new_from_strings([i18n.tr(text) for _, text in choices])
            current = instance.get("account", "")
            menu.set_selected(next((i for i, (value, _) in enumerate(choices) if value == current), 0))
            menu.connect("notify::selected", lambda m, _, f=folder: self.set_instance_account(f, choices[m.get_selected()][0]))
            line.append(menu)
            per.append(line)
        if not self.instances:
            per.append(label("Todavía no hay instancias.", "empty-row"))
        left.append(per)
        # --- derecha: Nova Studios, Roblox, seguridad
        right.append(label("Nova Studios", "section-title"))
        nova = getattr(self, "nova_account", None)
        right.append(self.service_card(
            "Cuenta Nova", f"{nova['usuario']['avatar_emoji']}  {nova['usuario']['username']}" if nova else
            "Solo nombre y avatar, compartidos con las apps de Nova Studios. El launcher no tiene planes ni pagos.",
            button("Cerrar sesión", lambda: (self.disconnect_nova(), self.show_accounts_again()), "quiet-button") if nova
            else button("Iniciar sesión", self.connect_nova)))
        right.append(label("Roblox", "section-title"))
        person = getattr(self, "roblox_person", None)
        right.append(self.service_card(
            "Roblox", person["display"] if person else
            "Podés explorar y abrir juegos sin iniciar sesión. Con sesión ves tus amigos y favoritos.",
            button("Cerrar sesión", lambda: (self.roblox_sign_out(), self.show_accounts_again()), "quiet-button") if person
            else button("Iniciar sesión", self.roblox_sign_in)))
        safety = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["card-box", "data-card"])
        safety.append(label("Seguridad", "section-title"))
        for key, value in (("Sesión", "Archivo privado de tu usuario"), ("Telemetría", "Ninguna · conteo anónimo opcional"),
                           ("Al cerrar sesión", "Se borra el token de este equipo")):
            line = Gtk.Box(spacing=12, css_classes=["kv-row"])
            name = label(key, "kv-key")
            name.set_size_request(110, -1)
            line.append(name)
            line.append(label(value, "kv-value"))
            safety.append(line)
        right.append(safety)
        scroller = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroller.set_child(root)
        page.set_child(scroller)
        self.show_page(page)

    def show_accounts_again(self):
        self.leave_page()
        self.show_accounts()

    @staticmethod
    def service_card(title, text, action):
        card = Gtk.Box(spacing=14, css_classes=["card-box", "data-card"])
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        head = Gtk.Box(spacing=8)
        head.append(label(title, "row-title"))
        head.append(Gtk.Label(label=i18n.tr("Opcional"), css_classes=["state", "state-plain"]))
        texts.append(head)
        body = label(text, "muted")
        body.set_wrap(True)
        body.set_max_width_chars(36)
        texts.append(body)
        card.append(texts)
        action.set_valign(Gtk.Align.CENTER)
        card.append(action)
        return card

    def set_instance_account(self, folder, value):
        try:
            with motor.instance_lock(folder):
                settings = motor.read(folder / "instance.json", {})
                if (settings.get("account") or "") == value:
                    return
                settings["account"] = value
                motor.save(folder / "instance.json", settings)
        except (OSError, RuntimeError) as error:
            self.status.set_text(f"No se pudo guardar la cuenta de la instancia: {error}")
            return
        self.refresh()
