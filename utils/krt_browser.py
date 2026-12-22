"""KRT Browser - a small Chrome-style web browser page inside KRT.

Tabs, back / forward / reload / home, an address bar that also searches, and a
persistent profile (cookies / logins survive restarts).  Opens YouTube by
default.  Needs Qt WebEngine; if this Maya's Qt doesn't ship it the page shows
a message and a button that opens the site in the normal system browser.
"""
import os
import webbrowser

from ..compat import QtWidgets, QtCore, QtGui, IS_PYSIDE6

_PROFILE = None
HOME_URL = "https://www.youtube.com"
SEARCH_URL = "https://www.google.com/search?q="

try:
    if IS_PYSIDE6:
        from PySide6.QtWebEngineWidgets import QWebEngineView
        from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEnginePage, QWebEngineSettings
    else:
        from PySide2.QtWebEngineWidgets import (QWebEngineView, QWebEngineProfile,
                                                QWebEnginePage, QWebEngineSettings)
    HAS_WEBENGINE = True
except Exception:                       # not shipped / failed to load
    HAS_WEBENGINE = False
    QWebEngineView = None


def _url_from_text(text):
    """Address-bar text -> URL (plain words become a Google search)."""
    text = (text or "").strip()
    if not text:
        return HOME_URL
    if "://" in text:
        return text
    if " " not in text and ("." in text or text.startswith("localhost")):
        return "https://" + text
    return SEARCH_URL + QtCore.QUrl.toPercentEncoding(text).data().decode("ascii")


if HAS_WEBENGINE:
    class _View(QWebEngineView):
        """Web view that opens target=_blank / window.open in a new tab."""
        def __init__(self, browser, parent=None):
            super().__init__(parent)
            self._browser = browser

        def createWindow(self, _type):
            return self._browser.new_tab(None).view


class _Tab(QtWidgets.QWidget):
    def __init__(self, browser, profile):
        super().__init__()
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.view = _View(browser, self)
        self.view.setPage(QWebEnginePage(profile, self.view))
        lay.addWidget(self.view)


class KrtBrowser(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._started = False
        self._profile = None
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)

        if not HAS_WEBENGINE:
            msg = QtWidgets.QLabel("This Maya's Qt has no WebEngine, so the built-in browser "
                                   "can't be shown here.")
            msg.setWordWrap(True)
            btn = QtWidgets.QPushButton("Open YouTube in the system browser")
            btn.clicked.connect(lambda: webbrowser.open(HOME_URL))
            lay.addWidget(msg)
            lay.addWidget(btn)
            lay.addStretch()
            return

        bar = QtWidgets.QHBoxLayout()
        bar.setSpacing(4)
        self.btn_back = self._tool("\u25C0", "Back", lambda: self.view().back())
        self.btn_fwd = self._tool("\u25B6", "Forward", lambda: self.view().forward())
        self.btn_reload = self._tool("\u21BB", "Reload", lambda: self.view().reload())
        self.btn_home = self._tool("\u2302", "Home (YouTube)", lambda: self.view().setUrl(QtCore.QUrl(HOME_URL)))
        self.btn_newtab = self._tool("+", "New tab (Ctrl+T)", lambda: self.new_tab(HOME_URL))
        self.address = QtWidgets.QLineEdit()
        self.address.setPlaceholderText("Search or type a web address")
        self.address.returnPressed.connect(self._go)
        self.btn_ext = self._tool("\u2197", "Open this page in the system browser",
                                  lambda: webbrowser.open(self.view().url().toString()))
        for w in (self.btn_back, self.btn_fwd, self.btn_reload, self.btn_home, self.btn_newtab):
            bar.addWidget(w)
        bar.addWidget(self.address, 1)
        bar.addWidget(self.btn_ext)
        lay.addLayout(bar)

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setExpanding(False)
        self.tabs.tabBar().setElideMode(QtCore.Qt.ElideRight)
        self.tabs.tabBar().setMinimumHeight(28)
        self.tabs.tabBar().setTabsClosable(True)
        self.tabs.tabBar().setMouseTracking(True)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        self.tabs.currentChanged.connect(self._current_changed)
        plus = QtWidgets.QToolButton()
        plus.setText("+")
        plus.setToolTip("New tab")
        plus.clicked.connect(lambda: self.new_tab(HOME_URL))
        self.tabs.setCornerWidget(plus, QtCore.Qt.TopRightCorner)
        lay.addWidget(self.tabs, 1)
        # Chrome-style shortcuts (only while the browser page is in focus)
        for keys, fn in (("Ctrl+T", lambda: self.new_tab(HOME_URL)),
                         ("Ctrl+W", lambda: self._close_tab(self.tabs.currentIndex())),
                         ("Ctrl+L", lambda: (self.address.setFocus(), self.address.selectAll())),
                         ("Ctrl+Tab", lambda: self.tabs.setCurrentIndex((self.tabs.currentIndex() + 1) % max(1, self.tabs.count())))):
            sc = QtGui.QShortcut(QtGui.QKeySequence(keys), self) if hasattr(QtGui, "QShortcut") else \
                QtWidgets.QShortcut(QtGui.QKeySequence(keys), self)
            sc.setContext(QtCore.Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)

    # -- helpers ---------------------------------------------------------
    def _tool(self, text, tip, fn):
        b = QtWidgets.QPushButton(text)
        b.setFixedSize(30, 28)
        b.setToolTip(tip)
        b.clicked.connect(fn)
        return b

    def view(self):
        t = self.tabs.currentWidget()
        return t.view if t else None

    def _get_profile(self):
        # one shared profile for every KRT session tab (a named profile must exist once)
        global _PROFILE
        if _PROFILE is None:
            _PROFILE = QWebEngineProfile("KRTBrowser")      # named = persistent
            try:
                _PROFILE.setPersistentCookiesPolicy(QWebEngineProfile.ForcePersistentCookies)
            except Exception:
                pass
        if not getattr(_PROFILE, "_krt_dl", False):
            _PROFILE.downloadRequested.connect(self._download)
            _PROFILE._krt_dl = True
        return _PROFILE

    def _download(self, item):
        try:
            name = item.downloadFileName() if hasattr(item, "downloadFileName") else \
                os.path.basename(item.path())
            start = os.path.join(os.path.expanduser("~"), "Downloads", name)
            path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save download", start)
            if not path:
                item.cancel()
                return
            if hasattr(item, "setDownloadDirectory"):
                item.setDownloadDirectory(os.path.dirname(path))
                item.setDownloadFileName(os.path.basename(path))
            else:
                item.setPath(path)
            item.accept()
        except Exception:
            try:
                item.cancel()
            except Exception:
                pass

    # -- tabs ------------------------------------------------------------
    def ensure_started(self):
        """Called when the page is first shown: opens YouTube."""
        if HAS_WEBENGINE and not self._started:
            self._started = True
            self.new_tab(HOME_URL)

    def new_tab(self, url):
        tab = _Tab(self, self._get_profile())
        v = tab.view
        idx = self.tabs.addTab(tab, "New tab")
        v.titleChanged.connect(lambda t, tb=tab: self._set_title(tb, t))
        v.iconChanged.connect(lambda ic, tb=tab: self._set_icon(tb, ic))
        v.urlChanged.connect(lambda u, tb=tab: self._url_changed(tb, u))
        self.tabs.setCurrentIndex(idx)
        if url:
            v.setUrl(QtCore.QUrl(url))
        return tab

    def _set_title(self, tab, title):
        i = self.tabs.indexOf(tab)
        if i >= 0:
            self.tabs.setTabText(i, (title or "New tab")[:24])
            self.tabs.setTabToolTip(i, title or "")

    def _set_icon(self, tab, icon):
        i = self.tabs.indexOf(tab)
        if i >= 0:
            self.tabs.setTabIcon(i, icon)

    def _url_changed(self, tab, url):
        if tab is self.tabs.currentWidget():
            self.address.setText(url.toString())

    def _current_changed(self, _i):
        v = self.view()
        if v:
            self.address.setText(v.url().toString())

    def _close_tab(self, i):
        w = self.tabs.widget(i)
        self.tabs.removeTab(i)
        if w:
            try:
                w.view.setPage(None)       # stop media
            except Exception:
                pass
            w.deleteLater()
        if self.tabs.count() == 0:
            self.new_tab(HOME_URL)

    def _go(self):
        v = self.view()
        if v:
            v.setUrl(QtCore.QUrl(_url_from_text(self.address.text())))
            v.setFocus()

    def shutdown(self):
        """Stop all pages (and their audio) - called when KRT closes."""
        if not HAS_WEBENGINE:
            return
        while self.tabs.count():
            self._close_tab_silent(0)

    def _close_tab_silent(self, i):
        w = self.tabs.widget(i)
        self.tabs.removeTab(i)
        if w:
            try:
                w.view.setPage(None)
            except Exception:
                pass
            w.deleteLater()
