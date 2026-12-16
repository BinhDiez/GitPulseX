# Third-Party License Notices

Dieses Projekt (GitPulseX) steht unter der **MIT-Lizenz** (siehe `LICENSE`).

## PySide6, Shiboken6 und Qt

Die GUI-Anwendung verwendet die offiziellen Qt-for-Python-Bindings
(`PySide6-Essentials`) sowie `shiboken6`.

Wir wählen für diese Abhängigkeiten die **LGPLv3-Lizenzoption**.
Die verwendeten Qt-Bibliotheken (QtCore, QtGui, QtWidgets) sind unter
**LGPLv3** verfügbar.

- PySide6 wird **dynamisch** zur Laufzeit aus der Python-Umgebung geladen
  (nicht statisch in den Anwendungscode eingebunden).
- Nutzer können kompatible Versionen von PySide6 installieren oder ersetzen.
- Der Quellcode von PySide6/Qt ist öffentlich verfügbar:
  - https://code.qt.io/cgit/pyside/pyside-setup.git/
  - https://code.qt.io/cgit/qt/qtbase.git/
- Lizenzinformationen: https://doc.qt.io/qtforpython-6/licenses.html

Die LGPLv3 verlangt, dass der Lizenztext mitgeliefert wird.
Der vollständige LGPLv3-Text ist hier abrufbar:
https://www.gnu.org/licenses/lgpl-3.0.txt

## Weitere Abhängigkeiten

- `requests` – Apache License 2.0
- `platformdirs` – MIT License

Für diese Pakete gelten die jeweiligen Lizenzen der Upstream-Projekte.
