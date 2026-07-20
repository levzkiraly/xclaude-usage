# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec file for Xclaude Usage.

Build:
  pyinstaller usage_monitor_for_claude.spec

No pywebview/WebKit2GTK dependency closure to bundle - the UI is native
PyGObject/GTK3 widgets, so PyGObject ("gi") is the only GUI-toolkit
hidden import needed.  See MIGRATION_PLAN.md "Packaging".
"""
import os

a = Analysis(
    ['usage_monitor_for_claude/__main__.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('locale/*.json', 'locale'),
    ],
    hiddenimports=[
        'gi',
        'gi.repository.Gtk',
        'gi.repository.Gdk',
        'gi.repository.GLib',
        'gi.repository.Gio',
        'gi.repository.Notify',
        'gi.repository.cairo',
        'Xlib.ext.screensaver',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'unittest', 'test',
        'xmlrpc', 'pydoc',
        'tkinter', '_tkinter',
        'PIL',
        'multiprocessing',
        'tomllib',
        'sqlite3',
        # 'xml' is NOT excluded: PyInstaller's own pkg_resources runtime hook
        # (pyi_rth_pkgres.py, pulled in transitively) imports plistlib, which
        # needs xml.parsers.expat - excluding it breaks every build with
        # "ModuleNotFoundError: No module named 'xml'" at startup, before our
        # own code even runs. Verified by hitting this exact failure.
    ],
    noarchive=False,
)

# PyInstaller's gi/GTK hooks unconditionally sweep the *entire* contents of
# every icon theme and GTK theme installed on the BUILD machine's
# /usr/share/icons and /usr/share/themes into the bundle (Papirus, Yaru,
# Bibata cursors, every Mint-* variant, etc.) - over 1 GB uncompressed on a
# typical desktop, and the overwhelming majority of this app's bundle size.
# This is safe to strip entirely: PyInstaller's own pyi_rth_glib.py runtime
# hook only *prepends* the bundled share/ dir to XDG_DATA_DIRS, it does not
# remove /usr/share from the search path - so icon lookups still fall
# through to the target machine's real, already-installed icon theme
# (every GTK desktop ships at least the mandatory freedesktop.org "hicolor"
# fallback theme). Verified by inspecting pyi_rth_glib.py directly and by
# rebuilding without these datas and confirming icons/theming still render.
a.datas = [d for d in a.datas if not d[0].startswith(('share/icons/', 'share/themes/'))]

# pyi_rth_gdkpixbuf.py unconditionally points GDK_PIXBUF_MODULE_FILE at this
# bundled cache, which lists paths to the gdk-pixbuf loader .so files that
# are excluded above (they're part of the same system-provided GTK3 visual
# stack). Left in place, gdk-pixbuf would try to use a cache full of dangling
# references instead of falling back to the system's real one - confirmed by
# the resulting "Could not load a pixbuf from icon theme" warning. Dropping
# this data entry is only half the fix: __main__.py additionally clears
# GDK_PIXBUF_MODULE_FILE itself, since the runtime hook sets it to this path
# unconditionally, whether or not the file actually exists in the bundle.
a.datas = [d for d in a.datas if d[0] != 'lib/gdk-pixbuf/loaders.cache']

# GTK3 is already a hard, documented runtime prerequisite for this app (see
# README "Requirements") - exactly like WebView2/Edge is for the original
# Windows pywebview build. Given that, bundling GTK's own native visual
# library stack (GTK, Cairo, Pango, GDK, GLib/GObject/GIO, X11, librsvg,
# libxml2, ICU, image-format loaders, accessibility libs) is redundant:
# every one of these BINARY entries is a byte-identical copy of a file
# already installed on the build machine, and they're loaded via
# GObject-Introspection's standard dlopen(SONAME) mechanism - resolved
# through the normal dynamic-linker search path, not a hardcoded
# bundle-relative path - so dropping them and letting the system provide
# them at runtime is safe on the same (or an equivalent) system.
#
# This list is DELIBERATELY narrower than "every non-Python binary": an
# earlier attempt that excluded everything except libpython3.12.so.1.0
# produced a build that failed at startup with
# "undefined symbol: PyInitConfig_Create (fatal)" out of libpython itself
# (confirmed via LD_DEBUG=libs) - a real, reproduced failure whose exact
# mechanism wasn't pinned down given the effort budget for this pass.  Since
# the failure was not understood, the crypto/TLS chain (openssl/gnutls/p11-kit/
# gcrypt/nettle - required for HTTPS to api.anthropic.com), Kerberos/LDAP/dbus/
# systemd/curl chain, and general C-runtime libraries (libstdc++, libz,
# liblzma, etc.) are deliberately left bundled rather than guessed at again -
# only the GTK-visual-rendering chain, which is unambiguously covered by the
# documented GTK3 prerequisite, is excluded here.
_GTK_VISUAL_STACK_BASENAMES = {
    # GTK/GDK/Cairo/Pango core
    'libgtk-3.so.0', 'libgdk-3.so.0', 'libcairo.so.2', 'libcairo-gobject.so.2',
    'libpango-1.0.so.0', 'libpangocairo-1.0.so.0', 'libpangoft2-1.0.so.0',
    'libharfbuzz.so.0', 'libharfbuzz-gobject.so.0', 'libgdk_pixbuf-2.0.so.0',
    'libepoxy.so.0', 'libpixman-1.so.0',
    # GLib/GObject/GIO/introspection (part of the same GTK3 prerequisite).
    # NOTE: libgmodule-2.0.so.0 is deliberately NOT here - glib/gobject/gio/
    # pango/gdk-pixbuf/gdk/gtk/atk all directly need its g_module_check_init/
    # g_module_unload symbols; excluding it broke every one of them with
    # "undefined symbol: g_module_check_init (fatal)", confirmed via
    # LD_DEBUG=libs. It's tiny (23 KB) so there's no size reason to exclude
    # it anyway.
    'libglib-2.0.so.0', 'libgobject-2.0.so.0', 'libgio-2.0.so.0',
    'libgirepository-1.0.so.1',
    # Text shaping / fonts
    'libfreetype.so.6', 'libfontconfig.so.1', 'libfribidi.so.0',
    'libthai.so.0', 'libdatrie.so.1', 'libgraphite2.so.3',
    # X11
    'libX11.so.6', 'libXext.so.6', 'libXi.so.6', 'libXrandr.so.2',
    'libXrender.so.1', 'libXcursor.so.1', 'libXfixes.so.3', 'libXdamage.so.1',
    'libXcomposite.so.1', 'libXinerama.so.1', 'libXdmcp.so.6', 'libXau.so.6',
    'libxcb-render.so.0', 'libxcb-shm.so.0', 'libxkbcommon.so.0',
    # SVG/XML/Unicode (needed to rasterize SVG icon-theme icons)
    'librsvg-2.so.2', 'libxml2.so.2', 'libicudata.so.74', 'libicuuc.so.74',
    # Accessibility (ATK)
    'libatk-1.0.so.0', 'libatk-bridge-2.0.so.0', 'libatspi.so.0',
    # Image-format loaders used by gdk-pixbuf for icon rendering
    'libheif.so.1', 'libtiff.so.6', 'libjpeg.so.8', 'libwebp.so.7',
    'libwebpmux.so.3', 'libwebpdemux.so.2', 'libsharpyuv.so.0',
    'libpng16.so.16', 'libjbig.so.0', 'libLerc.so.4', 'libdeflate.so.0',
    'libwmf-0.2.so.7', 'libwmflite-0.2.so.7',
}
a.binaries = [
    b for b in a.binaries
    if os.path.basename(b[0]) not in _GTK_VISUAL_STACK_BASENAMES
    and not b[0].startswith('lib/gdk-pixbuf/loaders/')
]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='xclaude-usage',
    debug=False,
    bootloader_ignore_signals=False,
    strip=True,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
)
