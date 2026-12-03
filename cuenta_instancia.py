"""Qué cuenta usa cada instancia: la predeterminada de Nova o una elegida en Cuentas → Por instancia.
Se guarda en instance.json como "account": "" (predeterminada), "microsoft" o "offline:<nombre>"."""


def options(profiles, microsoft_name):
    """[(valor guardado, texto)] para el selector: Predeterminada, la cuenta Microsoft (si hay) y cada perfil offline."""
    found = [("", "Predeterminada")]
    if microsoft_name:
        found.append(("microsoft", f"{microsoft_name} · Microsoft"))
    found.extend((f"offline:{name}", f"{name} · Offline") for name in profiles)
    return found


def resolve(choice, profiles, has_microsoft, default_microsoft, default_profile):
    """(usar_microsoft, nombre_offline). Una elección que ya no existe (se quitó la cuenta) cae en la predeterminada."""
    if choice == "microsoft" and has_microsoft:
        return True, default_profile
    if isinstance(choice, str) and choice.startswith("offline:") and choice[8:] in profiles:
        return False, choice[8:]
    return default_microsoft, default_profile
