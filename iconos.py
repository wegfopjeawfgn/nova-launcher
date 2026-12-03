"""Íconos de Nova: los trazos de las maquetas (24×24, línea de 1,8 px) pintados con el color CSS del widget.
Así siguen al tema y a los estados (lateral activo, botón deshabilitado) sin archivos por color."""
from functools import lru_cache

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gdk, GdkPixbuf, Graphene, Gsk, Gtk

PATHS = {
    'grid': '<path d="M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z"/>',
    'compass': '<circle cx="12" cy="12" r="8.5"/><path d="m15.5 8.5-2 5-5 2 2-5z"/>',
    'search': '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4.2-4.2"/>',
    'brush': '<path d="M14 4l6 6-8.5 8.5a3 3 0 0 1-4.2 0L6 17.2a3 3 0 0 1 0-4.2z"/><path d="M11 7l6 6"/>',
    'shirt': '<path d="M8 4 4 7l2 4 2-1v10h8V10l2 1 2-4-4-3c0 2-1.8 3-4 3S8 6 8 4z"/>',
    'server': '<rect x="4" y="4" width="16" height="7" rx="2"/><rect x="4" y="13" width="16" height="7" rx="2"/><path d="M8 7.5h.01M8 16.5h.01"/>',
    'globe': '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.5 2.6 3.5 5.4 3.5 8.5s-1 5.9-3.5 8.5c-2.5-2.6-3.5-5.4-3.5-8.5s1-5.9 3.5-8.5z"/>',
    'pulse': '<path d="M3 12h4l2.5-6 5 12 2.5-6H21"/>',
    'shield': '<path d="M12 3 5 6v5c0 4.5 3 8 7 10 4-2 7-5.5 7-10V6z"/><path d="m9 12 2 2 4-4"/>',
    'download': '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
    'upload': '<path d="M12 20V9M7 14l5-5 5 5M5 4h14"/>',
    'chart': '<path d="M5 20V10M12 20V4M19 20v-7"/>',
    'folder': '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    'plus': '<path d="M12 5v14M5 12h14"/>',
    'dots': '<path d="M12 5h.01M12 12h.01M12 19h.01" stroke-width="2.8"/>',
    'hdots': '<path d="M5 12h.01M12 12h.01M19 12h.01" stroke-width="2.8"/>',
    'play': '<path d="M8 5.5v13l10.5-6.5z"/>',
    'stop': '<rect x="6" y="6" width="12" height="12" rx="2"/>',
    'gear': '<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1"/>',
    'back': '<path d="m15 5-7 7 7 7"/>',
    'chev': '<path d="m9 6 6 6-6 6"/>',
    'down': '<path d="m6 9 6 6 6-6"/>',
    'star': '<path d="M12 3.5l2.6 5.4 5.9.7-4.4 4.1 1.2 5.8L12 16.6l-5.3 2.9 1.2-5.8-4.4-4.1 5.9-.7z"/>',
    'check': '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    'x': '<path d="M6 6l12 12M18 6 6 18"/>',
    'alert': '<path d="M12 4 2.8 19.5h18.4z"/><path d="M12 10v4.5M12 17.2h.01"/>',
    'info': '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5M12 7.8h.01"/>',
    'refresh': '<path d="M20 11a8 8 0 0 0-14.6-4.5M4 4v3.5h3.5M4 13a8 8 0 0 0 14.6 4.5M20 20v-3.5h-3.5"/>',
    'copy': '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
    'terminal': '<rect x="3" y="4.5" width="18" height="15" rx="2"/><path d="m7 10 3 2.5L7 15M12.5 15H17"/>',
    'user': '<circle cx="12" cy="8.5" r="3.8"/><path d="M4.5 20c.8-3.8 3.8-6 7.5-6s6.7 2.2 7.5 6"/>',
    'users': '<circle cx="9" cy="9" r="3.4"/><path d="M3 19.5c.6-3.3 3-5.2 6-5.2s5.4 1.9 6 5.2M15.5 5.8a3.4 3.4 0 0 1 0 6.4M17.5 14.6c1.8.7 3 2.4 3.4 4.9"/>',
    'home': '<path d="M4 11 12 4l8 7v8.5a.5.5 0 0 1-.5.5H15v-6H9v6H4.5a.5.5 0 0 1-.5-.5z"/>',
    'heart': '<path d="M12 19.5s-7.5-4.6-7.5-10a4.2 4.2 0 0 1 7.5-2.6 4.2 4.2 0 0 1 7.5 2.6c0 5.4-7.5 10-7.5 10z"/>',
    'trash': '<path d="M5 7h14M10 4h4M7 7l1 13h8l1-13M10.5 11v5.5M13.5 11v5.5"/>',
    'ext': '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    'filter': '<path d="M4 6h16M7 12h10M10 18h4"/>',
    'sun': '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M18.7 5.3l-1.4 1.4M6.7 17.3l-1.4 1.4"/>',
    'moon': '<path d="M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10z"/>',
    'cpu': '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9.5 9.5h5v5h-5zM9 2.5V6M15 2.5V6M9 18v3.5M15 18v3.5M2.5 9H6M2.5 15H6M18 9h3.5M18 15h3.5"/>',
    'cup': '<path d="M5 9h11v5a5 5 0 0 1-5 5h-1a5 5 0 0 1-5-5zM16 10.5h1.5a2.5 2.5 0 0 1 0 5H16M8 3.5c-.8 1 .8 2 0 3M11.5 3.5c-.8 1 .8 2 0 3"/>',
    'box': '<path d="M12 3 4 7v10l8 4 8-4V7zM4 7l8 4 8-4M12 11v10"/>',
    'archive': '<rect x="3.5" y="4" width="17" height="5" rx="1.5"/><path d="M5 9v9.5A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5V9M10 13h4"/>',
    'clock': '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    'signal': '<path d="M5 19v-3M10 19v-6M15 19v-9M20 19V6"/>',
    'lock': '<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5"/>',
    'pick': '<path d="M14 4.5c2.2-.6 4.4 0 5.5 1.5-1.8-.3-3.7.2-5 1.2M14.5 7.5 4.5 19.5M10 5c-1.9.3-3.6 1.5-4.5 3 1.5-.6 3.4-.6 5 0"/>',
    'eraser': '<path d="M8.5 19.5H20M4.6 14.6l8.8-8.8a2 2 0 0 1 2.8 0l2.6 2.6a2 2 0 0 1 0 2.8l-7.4 7.4a3 3 0 0 1-4.2 0l-2.6-2.6a1 1 0 0 1 0-1.4zM9 10l6 6"/>',
    'drop': '<path d="M12 3.5s-6 6.5-6 10.5a6 6 0 0 0 12 0c0-4-6-10.5-6-10.5z"/>',
    'undo': '<path d="M9 14 4 9l5-5M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>',
    'rotate': '<path d="M20 12a8 8 0 1 1-2.3-5.6M20 4v4.5h-4.5"/>',
    'image': '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><circle cx="9" cy="10" r="1.8"/><path d="m20.5 16-5-5-9 8.5"/>',
    'send': '<path d="M4 12 20 4l-4 16-4-6.5zM12 13.5 20 4"/>',
    'sparkle': '<path d="M12 3c.6 4.7 4.3 8.4 9 9-4.7.6-8.4 4.3-9 9-.6-4.7-4.3-8.4-9-9 4.7-.6 8.4-4.3 9-9z"/>',
    'gamepad': '<path d="M7 8h10a4 4 0 0 1 4 4v1.5a3.5 3.5 0 0 1-6.3 2.1L14 14.5h-4l-.7 1.1A3.5 3.5 0 0 1 3 13.5V12a4 4 0 0 1 4-4zM7.5 11v3M6 12.5h3M15.5 12h.01M17.5 13.5h.01"/>',
    'key': '<circle cx="8" cy="15" r="3.8"/><path d="m10.8 12.2 8.7-8.7M16.5 6.5l2.5 2.5M14 9l2 2"/>',
    'mem': '<rect x="3" y="7" width="18" height="10" rx="1.5"/><path d="M7 7V5M11 7V5M15 7V5M7 17v2M17 17v2M7 10.5v3M11 10.5v3M15 10.5v3"/>',
    'wifi': '<path d="M3.5 9.5a12 12 0 0 1 17 0M6.5 12.8a7.5 7.5 0 0 1 11 0M9.5 16a3 3 0 0 1 5 0M12 19h.01"/>',
}


def svg(name, width=1.8):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="96" height="96" fill="none" '
            f'stroke="#000" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round">'
            f'{PATHS.get(name, "")}</svg>').encode()


@lru_cache(maxsize=256)
def mask(name, pixels, solid=False):
    data = svg(name).replace(b'fill="none"', b'fill="#000"') if solid else svg(name)
    loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
    loader.set_size(pixels, pixels)
    loader.write(data)
    loader.close()
    return Gdk.Texture.new_for_pixbuf(loader.get_pixbuf())


class Ico(Gtk.Widget):
    """Icono de línea. `solid` rellena la forma (Jugar). El color es el `color` de CSS del widget."""

    def __init__(self, name, size=18, solid=False, css=None):
        super().__init__(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, can_target=False)
        self.name, self.size, self.solid = name, size, solid
        self.set_size_request(size, size)
        self.add_css_class("ico")
        for item in css or ():
            self.add_css_class(item)

    def do_measure(self, orientation, for_size):
        return self.size, self.size, -1, -1

    def do_snapshot(self, snapshot):
        scale = max(1, int(self.get_scale_factor()))
        rect = Graphene.Rect().init(0, 0, self.size, self.size)
        snapshot.push_mask(Gsk.MaskMode.ALPHA)
        snapshot.append_texture(mask(self.name, self.size * scale, self.solid), rect)
        snapshot.pop()
        snapshot.append_color(self.get_color(), rect)
        snapshot.pop()
