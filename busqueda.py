"""Ctrl K global search: instances, installed mods and settings that match a text. No GTK here."""

SETTINGS = ("Ejecutable de Java", "Elegir un Java instalado", "Memoria para nuevas instancias", "Tamaño de ventana",
            "Al iniciar Minecraft", "Lista compacta", "Ordenar por nombre", "Abrir la consola al iniciar",
            "Mostrar el avance al jugar", "Versiones beta de Nova", "Contar esta instalación",
            "Copia automática cada cuántos días", "Idioma", "Tema", "Animaciones",
            "Repositorio público de GitHub", "Actualizar Nova en segundo plano", "Reporte de errores")


def find(query, instances, mods, settings=SETTINGS, limit=4):
    """instances: {folder: name}; mods: iterable of (folder, file name). Returns [(kind, title, detail, target)]."""
    needle = query.strip().casefold()
    if not needle:
        return []
    found = [("instance", name, "Instancia", folder) for folder, name in instances.items() if needle in name.casefold()]
    mine = [("mod", file, instances.get(folder, ""), folder) for folder, file in mods if needle in file.casefold()]
    options = [("setting", title, "Ajuste", title) for title in settings if needle in title.casefold()]
    return found[:limit] + mine[:limit] + options[:limit]
