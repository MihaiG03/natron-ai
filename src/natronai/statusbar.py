"""A live watcher indicator in Natron's own status bar.

Natron's Python API does not expose the status bar, but Natron is a Qt
application and PySide2 is bundled, so the main window can be reached through
QApplication and a label added to its status bar directly.

That is a reach across an API boundary, so every step is defensive: if the
window cannot be found, or the Qt build does not hand back a usable wrapper,
the indicator is silently skipped and the watcher runs exactly as before. The
panel remains the supported place to read status.
"""

from . import log, watcher

try:
    from PySide2.QtWidgets import QApplication, QLabel, QMainWindow
except Exception:                       # pragma: no cover - PySide2 is bundled
    QApplication = QLabel = QMainWindow = None

# Natron's stylesheet themes child widgets, so the colours are set explicitly.
COLOURS = {
    watcher.WATCHING: "#28C940",        # green - armed and idle
    watcher.RENDERING: "#FFB800",       # solar - working
    watcher.COMPLETED: "#28C940",
    watcher.ERROR: "#EF4444",           # coral - failed
    watcher.IDLE: "#8A8A8A",            # grey - stopped
}

_label = None


def _main_window():
    if QApplication is None:
        return None
    application = QApplication.instance()
    if application is None:
        return None
    for widget in application.topLevelWidgets():
        try:
            if isinstance(widget, QMainWindow) and widget.isVisible():
                return widget
        except Exception:
            continue
    return None


def install(service):
    """Add the indicator and keep it in step with the service."""
    global _label
    if _label is not None:
        return _label
    if QLabel is None:
        log.warn("PySide2 unavailable; no status bar indicator")
        return None

    window = _main_window()
    if window is None:
        log.warn("could not reach Natron's main window; no status bar indicator")
        return None

    try:
        bar = window.statusBar()
        if bar is None:
            return None
        _label = QLabel()
        _label.setContentsMargins(8, 0, 8, 0)
        bar.addPermanentWidget(_label)
    except Exception as exc:
        log.warn("could not add the status bar indicator: %s" % exc)
        _label = None
        return None

    service.add_status_listener(_update)
    return _label


def _update(state, detail, service):
    if _label is None:
        return
    colour = COLOURS.get(state, COLOURS[watcher.IDLE])

    if not service.running:
        text = "Watcher off"
    elif state == watcher.RENDERING:
        text = "Rendering %s" % detail
    elif state == watcher.ERROR:
        text = "Watcher error - %s" % detail
    else:
        done, failed = service.counters()
        text = "Watcher Active: %s" % service.queue_dir
        if done or failed:
            text += "   (%d done, %d failed)" % (done, failed)

    try:
        # A filled circle reads as a lamp in any font the theme happens to use.
        _label.setText(
            '<span style="color:%s; font-size:14px;">&#9679;</span> '
            '<span style="color:#D0D0D0;">%s</span>' % (colour, text))
        _label.setToolTip(service.status_text())
    except Exception:
        pass
