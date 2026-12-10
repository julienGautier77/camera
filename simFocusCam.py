"""
Test launcher : CamFocusCalib with a simulated camera that follows the motors
chosen in the window (Cam Lat, Cam Vert, Cam Focus).
5 um/pixel ; waist X at +152 um, waist Y at +122 um (best focus +137 um).
usage : python simFocusCam.py   (zmq motor server needed : the dummy one of serveurMoteurZMQ works)
"""
import sys
import pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import numpy as np
from PyQt6.QtWidgets import QApplication
import qdarkstyle
import dummyGaussianCam
from CamFocusCalib import CAMERAFOCUS

UM_PER_PX = 5.0
ZFX, ZFY = 152.0, 122.0
SIG0, ZR = 3.0, 80.0
rng = np.random.default_rng()
win = None

def pos(role):
    try:
        return win.MOTs[role].position() / win.hub.stepPerUm.get(role, 1)
    except Exception:
        return 0.

def frame(shape=(2048, 1024), **k):
    lat, vert, foc = pos('Lat'), pos('Vert'), pos('Focus')
    x0 = 1024 + lat / UM_PER_PX
    y0 = 512 + vert / UM_PER_PX
    sx = SIG0 * np.sqrt(1 + ((foc - ZFX) / ZR)**2)
    sy = SIG0 * np.sqrt(1 + ((foc - ZFY) / ZR)**2)
    img = rng.normal(50, 4, shape)
    amp = 3000 * SIG0**2 / (sx * sy)
    hx, hy = int(8 * sx) + 2, int(8 * sy) + 2
    i0, i1 = max(int(x0) - hx, 0), min(int(x0) + hx, shape[0])
    j0, j1 = max(int(y0) - hy, 0), min(int(y0) + hy, shape[1])
    if i1 > i0 and j1 > j0:
        X, Y = np.meshgrid(np.arange(i0, i1), np.arange(j0, j1), indexing='ij')
        img[i0:i1, j0:j1] += amp * np.exp(-(X - x0)**2 / (2 * sx**2) - (Y - y0)**2 / (2 * sy**2))
    return np.clip(img, 0, 4095).astype(np.uint16)

dummyGaussianCam.generate_gaussian_frame = frame

appli = QApplication(sys.argv)
appli.setStyleSheet(qdarkstyle.load_stylesheet(qt_api='pyqt6'))
win = CAMERAFOCUS(cam='dummyGauss')
win.show()
appli.exec()
