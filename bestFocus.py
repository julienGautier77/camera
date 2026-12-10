# -*- coding: utf-8 -*-
"""
Search of the best focus with a focus motor (RSAI motor through the zmq server).

The focus motor is scanned around its current position (start - range ...
start + range). To avoid hysteresis the motor goes first below the first
point, so all points are reached in the same direction (increasing position).
At each point one or more images are averaged and the spot is measured :
    - second moment diameters D4sigma along X and Y (ISO 11146)
    - peak intensity (image smoothed over 1 pixel)
Best focus :
    - 'Min spot size' : sigma²(z) = a + b z + c z² fitted along X and Y
      (exact for any beam), best focus = middle of the two waists
      (circle of least confusion if the beam is astigmatic)
    - 'Max peak' : parabola fitted on the points around the maximum
The motor can then be sent to the best focus (same approach direction as
during the scan).

Waist from the fit, for X and Y : position, radius w0 (1/e², = D4sigma/2),
Rayleigh length zR, divergence (half angle) and M² = pi w0 theta / lambda. The motor displacement is
taken as the displacement along the beam.

The current spot (each image received) is displayed : D4sigma, w (1/e²
radius) and FWHM in pixel and um (visu calibration).

@author: juliengautier
"""

from PyQt6 import QtCore
from PyQt6.QtWidgets import QApplication, QWidget, QFileDialog
from PyQt6.QtWidgets import QVBoxLayout, QHBoxLayout, QGridLayout
from PyQt6.QtWidgets import QPushButton, QDoubleSpinBox, QSpinBox
from PyQt6.QtWidgets import QCheckBox, QLabel, QComboBox
from PyQt6.QtGui import QIcon
import sys
import time
import threading
import pathlib
import os
import qdarkstyle
import numpy as np
import pyqtgraph as pg
from scipy import ndimage
from phaseRetrieval import noiseLevel, spotOnly

CRITERIA = ('Min spot size (D4sigma)', 'Max peak intensity')


def fwhm1D(p):
    '''
    full width at half maximum (pixel, linear interpolation) of the profile p
    '''
    p = np.asarray(p, dtype=float)
    k = int(np.argmax(p))
    half = p[k] / 2
    if half <= 0:
        return np.nan
    i = k
    while i > 0 and p[i - 1] > half:
        i -= 1
    j = k
    while j < len(p) - 1 and p[j + 1] > half:
        j += 1
    if i == 0 or j == len(p) - 1:
        return np.nan
    left = i - 1 + (half - p[i - 1]) / (p[i] - p[i - 1])
    right = j + (p[j] - half) / (p[j] - p[j + 1])
    return right - left


def spotMetrics(img):
    '''
    img : 2D image (axis 0 = X, axis 1 = Y)
    return a dict :
        DX, DY : D4sigma diameters (pixel)
        FX, FY : FWHM (pixel) of the cuts through the maximum
        peak : peak intensity, image smoothed over 1 pixel (focus criterion)
    '''
    img = np.asarray(img, dtype=float)
    if img.ndim == 3:  # color image
        img = img.sum(axis=2)
    bg, sig = noiseLevel(img)
    d = spotOnly(img - bg, sig)
    tot = d.sum()
    if tot <= 0:
        raise ValueError('no spot found')
    res = {}
    for axis, name in ((0, 'X'), (1, 'Y')):
        p = d.sum(axis=1 - axis)
        x = np.arange(len(p))
        m = (p * x).sum() / tot
        res['D' + name] = 4 * np.sqrt((p * (x - m)**2).sum() / tot)
    sm = ndimage.gaussian_filter(img - bg, 1)
    i0, i1 = np.unravel_index(np.argmax(sm), sm.shape)
    # cuts (mean of 3 lines) through the maximum of the smoothed image
    res['FX'] = fwhm1D(sm[:, max(i1 - 1, 0):i1 + 2].mean(axis=1))
    res['FY'] = fwhm1D(sm[max(i0 - 1, 0):i0 + 2, :].mean(axis=0))
    res['peak'] = sm[i0, i1]
    return res


def fitSize(z, D):
    '''
    D4sigma² = a + b z + c z² -> waist position z0, waist diameter D0,
    coefficients, Rayleigh length zR (same unit as z, D must be in the same
    unit as z for zR) and full divergence angle sqrt(c) (D/z unit)
    return None if the fit has no minimum
    '''
    a, b, c = np.polyfit(z, np.asarray(D)**2, 2)[::-1]
    if c <= 0:
        return None
    z0 = -b / (2 * c)
    D0 = np.sqrt(max(a - b**2 / (4 * c), 0))
    return z0, D0, (a, b, c), D0 / np.sqrt(c), np.sqrt(c)


def fitPeak(z, peak):
    '''
    parabola on the points around the maximum (above 50 % of the maximum,
    at least 3 points) : return z of the maximum and the coefficients
    '''
    z = np.asarray(z)
    peak = np.asarray(peak)
    k = int(np.argmax(peak))
    sel = np.where(peak >= 0.5 * peak[k])[0]
    lo, hi = sel.min(), sel.max()
    # contiguous points around the max, at least 3
    while hi - lo < 2 and (lo > 0 or hi < len(z) - 1):
        lo = max(lo - 1, 0)
        hi = min(hi + 1, len(z) - 1)
    zz, pp = z[lo:hi + 1], peak[lo:hi + 1]
    if len(zz) >= 3:
        c2, c1, c0 = np.polyfit(zz, pp, 2)
        if c2 < 0:
            zm = -c1 / (2 * c2)
            if zz.min() <= zm <= zz.max():
                return zm, (c2, c1, c0), (zz.min(), zz.max())
    return z[k], None, None


class BESTFOCUS(QWidget):
    '''
    Best focus widget
    CAM : CAMERA widget (camera.py) used to take the images
    the focus motor (zmq_client_RSAI.MOTORRSAI) is given by setMotor
    '''
    acqMain = QtCore.pyqtSignal()  # ask one image to the camera

    def __init__(self, CAM=None, parent=None):
        super(BESTFOCUS, self).__init__()
        self.isWinOpen = False
        self.parent = parent
        self.CAM = CAM
        self.MOT = None
        self.motorText = 'no focus motor'
        self.setStyleSheet(qdarkstyle.load_stylesheet(qt_api='pyqt6'))
        p = pathlib.Path(__file__)
        sepa = os.sep
        self.icon = str(p.parent) + sepa + 'icons' + sepa
        self.setWindowIcon(QIcon(self.icon + 'LOA.png'))
        self.setWindowTitle('Best focus')
        self.imageEvent = threading.Event()
        self.lastImage = None
        self.points = []  # (z um, DX px, DY px, peak, motor position step)
        self.best = None  # best focus (um)
        self.bestInRange = False
        self.startPos = None  # motor position (um) before the scan
        self.lastLive = 0  # time of the last current spot measurement
        self.setup()
        self.thread = ThreadFocus(self)
        self.thread.acqFocus.connect(self.acqMain.emit)
        self.thread.info.connect(self.infoLabel.setText)
        self.thread.newPoint.connect(self.newPoint)
        self.thread.finished.connect(self.threadDone)
        self.actionButton()

    def confValue(self, key, default):
        # parameters saved in the camera ini file
        try:
            v = self.CAM.conf.value(self.CAM.nbcam + '/focus' + key)
            return default if v is None else type(default)(v)
        except Exception:
            return default

    def setConf(self, key, value):
        if self.CAM is not None:
            self.CAM.conf.setValue(self.CAM.nbcam + '/focus' + key, value)

    def setup(self):
        vbox = QVBoxLayout()
        self.motorLabel = QLabel(self.motorText)
        self.motorLabel.setStyleSheet('font: bold 10pt')
        vbox.addWidget(self.motorLabel)
        grid = QGridLayout()
        self.rangeBox = QDoubleSpinBox()
        self.rangeBox.setRange(0.1, 1e6)
        self.rangeBox.setDecimals(1)
        self.rangeBox.setPrefix('± ')
        self.rangeBox.setSuffix(' um')
        self.rangeBox.setValue(self.confValue('Range', 200.))
        self.rangeBox.setToolTip('scan from start - range to start + range (start = current position)')
        self.stepBox = QDoubleSpinBox()
        self.stepBox.setRange(0.1, 1e6)
        self.stepBox.setDecimals(1)
        self.stepBox.setSuffix(' um')
        self.stepBox.setValue(self.confValue('Step', 20.))
        self.nbPointLabel = QLabel('')
        self.avgBox = QSpinBox()
        self.avgBox.setRange(1, 100)
        self.avgBox.setValue(self.confValue('Avg', 1))
        self.waitBox = QDoubleSpinBox()
        self.waitBox.setRange(0, 10)
        self.waitBox.setSuffix(' s')
        self.waitBox.setValue(self.confValue('Wait', 0.3))
        self.criterionBox = QComboBox()
        self.criterionBox.addItems(CRITERIA)
        self.criterionBox.setCurrentText(self.confValue('Criterion', CRITERIA[0]))
        self.goBestCheck = QCheckBox('Go to best focus at the end of the scan')
        self.goBestCheck.setChecked(self.confValue('GoBest', 'true') == 'true')
        self.goBestCheck.setToolTip('otherwise the motor goes back to its start position')
        grid.addWidget(QLabel('Range'), 0, 0)
        grid.addWidget(self.rangeBox, 0, 1)
        grid.addWidget(QLabel('Step'), 0, 2)
        grid.addWidget(self.stepBox, 0, 3)
        grid.addWidget(self.nbPointLabel, 0, 4)
        grid.addWidget(QLabel('Images/point'), 1, 0)
        grid.addWidget(self.avgBox, 1, 1)
        grid.addWidget(QLabel('Wait after move'), 1, 2)
        grid.addWidget(self.waitBox, 1, 3)
        grid.addWidget(QLabel('Best focus'), 2, 0)
        grid.addWidget(self.criterionBox, 2, 1, 1, 2)
        grid.addWidget(self.goBestCheck, 3, 0, 1, 5)
        self.lamBox = QDoubleSpinBox()
        self.lamBox.setRange(1, 100000)
        self.lamBox.setDecimals(1)
        self.lamBox.setSuffix(' nm')
        self.lamBox.setValue(self.confValue('Wavelength', 820.))
        self.lamBox.setToolTip('wavelength for M² = pi w0 theta / lambda')
        grid.addWidget(QLabel('Wavelength (M²)'), 2, 3)
        grid.addWidget(self.lamBox, 2, 4)
        vbox.addLayout(grid)

        self.liveLabel = QLabel('current spot : -')
        self.liveLabel.setStyleSheet('font: 10pt "Monospace"; color: #4fc3f7')
        self.liveLabel.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        vbox.addWidget(self.liveLabel)

        hbox = QHBoxLayout()
        self.playButton = QPushButton('Play')
        self.stopButton = QPushButton('STOP')
        self.stopButton.setStyleSheet("background-color: red")
        self.stopButton.setEnabled(False)
        self.goBestButton = QPushButton('Go to best focus')
        self.goBestButton.setEnabled(False)
        self.goStartButton = QPushButton('Back to start')
        self.goStartButton.setEnabled(False)
        self.saveButton = QPushButton('Save data')
        self.saveButton.setEnabled(False)
        for b in (self.playButton, self.stopButton, self.goBestButton, self.goStartButton, self.saveButton):
            hbox.addWidget(b)
        vbox.addLayout(hbox)

        self.infoLabel = QLabel('')
        vbox.addWidget(self.infoLabel)
        self.resultLabel = QLabel('')
        self.resultLabel.setStyleSheet('font: bold 11pt')
        self.resultLabel.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        vbox.addWidget(self.resultLabel)

        self.plotSize = pg.PlotWidget()
        self.plotSize.setLabel('bottom', 'focus motor position', units='um')
        self.plotSize.setLabel('left', 'D4sigma (px)')
        self.plotSize.showGrid(x=True, y=True)
        self.plotSize.addLegend()
        self.plotPeak = pg.PlotWidget()
        self.plotPeak.setLabel('bottom', 'focus motor position', units='um')
        self.plotPeak.setLabel('left', 'peak intensity')
        self.plotPeak.showGrid(x=True, y=True)
        self.plotPeak.setXLink(self.plotSize)
        for pl in (self.plotSize, self.plotPeak):
            pl.setMinimumHeight(200)
            vbox.addWidget(pl)
        self.setLayout(vbox)
        self.resize(650, 800)
        self.updateNbPoint()

    def actionButton(self):
        self.playButton.clicked.connect(self.startScan)
        self.stopButton.clicked.connect(self.stopScan)
        self.goBestButton.clicked.connect(lambda: self.moveTo(self.best, 'best focus'))
        self.goStartButton.clicked.connect(lambda: self.moveTo(self.startPos, 'start position'))
        self.saveButton.clicked.connect(self.saveData)
        self.rangeBox.valueChanged.connect(self.updateNbPoint)
        self.stepBox.valueChanged.connect(self.updateNbPoint)
        self.criterionBox.currentTextChanged.connect(self.criterionChanged)
        self.lamBox.valueChanged.connect(self.lamChanged)
        if self.CAM is not None:
            self.CAM.signalData.connect(self.imageReceived)

    def setMotor(self, MOT, text):
        '''
        focus motor : MOTORRSAI (None if not connected), text displayed
        '''
        if self.thread.isRunning():
            self.stopScan()
            self.thread.wait(3000)
        self.MOT = MOT
        self.motorText = text
        self.motorLabel.setText('Focus motor : ' + text)

    def showSpot(self, m):
        '''
        current spot : m = spotMetrics dict
        '''
        sx, sy, unit = self.pxUnit()
        line = '%-6s D4sigma X %6.1f  Y %6.1f   w (1/e²) X %6.1f  Y %6.1f   FWHM X %6.1f  Y %6.1f'
        txt = 'current spot :\n' + line % ('px', m['DX'], m['DY'], m['DX'] / 2, m['DY'] / 2, m['FX'], m['FY'])
        if unit == 'um':
            txt += '\n' + line % ('um', m['DX'] * sx, m['DY'] * sy, m['DX'] * sx / 2, m['DY'] * sy / 2,
                                  m['FX'] * sx, m['FY'] * sy)
        else:
            txt += '\nno calibration (um/pixel) : sizes in pixel only'
        self.liveLabel.setText(txt)

    def liveSpot(self, data):
        '''
        measure of the current spot (at most every 0.3 s)
        '''
        if time.time() - self.lastLive < 0.3:
            return
        self.lastLive = time.time()
        try:
            self.showSpot(spotMetrics(self.rotated(data)))
        except Exception as e:
            self.liveLabel.setText('current spot : %s' % e)

    def rotated(self, data):
        # same rotation as visu display so that X and Y match the screen
        try:
            rot = self.CAM.visualisation.winPref.rotateValue
        except Exception:
            rot = 0
        return np.rot90(np.array(data, dtype=float), rot)

    def updateNbPoint(self):
        n = int(round(self.rangeBox.value() / self.stepBox.value()))
        self.nbPointLabel.setText('%d points' % (2 * n + 1))

    def pxUnit(self):
        '''
        um/pixel along X and Y from visu preferences (calibration) ; 1 if not
        calibrated (then the sizes are in pixel)
        '''
        try:
            pref = self.CAM.visualisation.winPref
            sx, sy = float(pref.stepX), float(pref.stepY)
            if sx > 0 and sy > 0 and (sx != 1 or sy != 1):
                return sx, sy, 'um'
        except Exception:
            pass
        return 1., 1., 'px'

    def imageReceived(self, data):
        if self.thread.isRunning() and self.thread.waitImage:
            self.lastImage = self.rotated(data)
            self.imageEvent.set()
        elif self.isVisible() and not self.thread.isRunning():
            self.liveSpot(data)

    def stopCamera(self):
        '''
        stop the continuous acquisition of the camera (the images are then
        taken one by one) : acquiring while running makes the camera crash
        '''
        if self.CAM is None:
            return
        stopButton = getattr(self.CAM, 'stopButton', None)
        running = (stopButton is not None and stopButton.isEnabled()) or \
            getattr(getattr(self.CAM, 'CAM', None), 'camIsRunning', False)
        if running:
            self.infoLabel.setText('stop camera ...')
            self.CAM.stopAcq()
            t0 = time.time()
            while time.time() - t0 < 0.5:  # let the camera thread finish
                QApplication.processEvents()

    def setRunning(self, state):
        widgets = [self.rangeBox, self.stepBox, self.avgBox, self.waitBox,
                   self.criterionBox, self.goBestCheck, self.playButton]
        for w in widgets:
            w.setEnabled(not state)
        self.stopButton.setEnabled(state)
        self.goBestButton.setEnabled(not state and self.best is not None)
        self.goStartButton.setEnabled(not state and self.startPos is not None)
        self.saveButton.setEnabled(not state and len(self.points) > 0)

    def startScan(self):
        if self.MOT is None:
            self.infoLabel.setText('no focus motor : choose the motors in the main window')
            return
        self.stopCamera()
        for key, w in (('Range', self.rangeBox), ('Step', self.stepBox), ('Wait', self.waitBox)):
            self.setConf(key, w.value())
        self.setConf('Avg', self.avgBox.value())
        self.setConf('Criterion', self.criterionBox.currentText())
        self.setConf('GoBest', 'true' if self.goBestCheck.isChecked() else 'false')
        self.points = []
        self.best = None
        self.resultLabel.setText('')
        self.plotSize.clear()
        self.plotPeak.clear()
        self.thread.mode = 'scan'
        self.thread.MOT = self.MOT
        self.thread.rangeUm = self.rangeBox.value()
        self.thread.stepUm = self.stepBox.value()
        self.thread.nbAvg = self.avgBox.value()
        self.thread.wait_s = self.waitBox.value()
        self.setRunning(True)
        self.thread.start()

    def moveTo(self, um, text):
        '''
        move the focus motor to um, approaching from below (as during the scan)
        '''
        if um is None or self.MOT is None or self.thread.isRunning():
            return
        self.thread.mode = 'move'
        self.thread.MOT = self.MOT
        self.thread.target = um
        self.thread.targetText = text
        self.thread.backlash = self.stepBox.value()
        self.setRunning(True)
        self.thread.start()

    def stopScan(self):
        self.thread.stopThread()
        if self.MOT is not None:
            self.MOT.stopMotor()

    def newPoint(self, point):
        self.points.append(point[:5])
        self.showSpot(point[5])
        self.plotPoints()

    def threadDone(self):
        mode = self.thread.mode
        if mode == 'scan':
            if self.thread.startUm is not None:
                self.startPos = self.thread.startUm
            self.analyse()
            self.setRunning(False)
            if self.thread.error:
                return
            if self.thread.stop:
                self.infoLabel.setText('scan stopped : the motor stays where it is')
            elif self.best is not None and self.goBestCheck.isChecked() and self.bestInRange:
                self.moveTo(self.best, 'best focus')
            else:
                self.moveTo(self.startPos, 'start position')
        else:
            self.setRunning(False)

    def lamChanged(self):
        self.setConf('Wavelength', self.lamBox.value())
        self.criterionChanged()

    def criterionChanged(self):
        if self.points and not self.thread.isRunning():
            self.analyse()
            self.setRunning(False)

    def plotPoints(self, fits=None):
        sx, sy, unit = self.pxUnit()
        self.plotSize.clear()
        self.plotPeak.clear()
        self.plotSize.setLabel('left', 'D4sigma (%s)' % unit)
        if not self.points:
            return
        P = np.array(self.points)
        z = P[:, 0]
        self.plotSize.plot(z, P[:, 1] * sx, pen=None, symbol='o', symbolBrush='r', name='X')
        self.plotSize.plot(z, P[:, 2] * sy, pen=None, symbol='o', symbolBrush='c', name='Y')
        self.plotPeak.plot(z, P[:, 3], pen=None, symbol='o', symbolBrush='y')
        if fits is None:
            return
        zf = np.linspace(z.min(), z.max(), 200)
        for key, col in (('X', 'r'), ('Y', 'c')):
            if fits.get(key) is not None:
                a, b, c = fits[key][2]
                self.plotSize.plot(zf, np.sqrt(np.clip(a + b * zf + c * zf**2, 0, None)),
                                   pen=pg.mkPen(col, width=2))
        if fits.get('peak') is not None:
            (c2, c1, c0), (z1, z2) = fits['peak']
            zp = np.linspace(z1, z2, 100)
            self.plotPeak.plot(zp, c2 * zp**2 + c1 * zp + c0, pen=pg.mkPen('y', width=2))
        if self.best is not None:
            for pl in (self.plotSize, self.plotPeak):
                pl.addItem(pg.InfiniteLine(self.best, angle=90, pen=pg.mkPen('g', width=2, style=QtCore.Qt.PenStyle.DashLine)))

    def analyse(self):
        '''
        best focus from the measured points
        '''
        self.best = None
        self.bestInRange = False
        if self.thread.error:
            self.infoLabel.setText('error : ' + self.thread.errorText)
        if len(self.points) < 3:
            self.plotPoints()
            if not self.thread.error:
                self.infoLabel.setText('not enough points')
            return
        sx, sy, unit = self.pxUnit()
        P = np.array(self.points)
        z = P[:, 0]
        # sizes in um (or px if not calibrated) for the fit
        fits = {'X': fitSize(z, P[:, 1] * sx), 'Y': fitSize(z, P[:, 2] * sy)}
        zm, coef, zr = fitPeak(z, P[:, 3])
        fits['peak'] = (coef, zr) if coef is not None else None
        txt = ''
        for key in ('X', 'Y'):
            f = fits[key]
            if f is None:
                txt += 'waist %s : no minimum in the scan\n' % key
            elif unit == 'um':
                # w0 = D0/2, half angle divergence of w = sqrt(c)/2
                M2 = np.pi * (f[1] / 2) * (f[4] / 2) / (self.lamBox.value() / 1000)
                txt += 'waist %s : at %.1f um   w0 %.2f um (D4sigma %.2f)   zR %.0f um   divergence %.2f mrad   M² %.2f\n' % (
                    key, f[0], f[1] / 2, f[1], f[3], 1000 * f[4] / 2, M2)
            else:
                txt += 'waist %s : at %.1f um   w0 %.2f px (D4sigma %.2f)   no calibration : no zR\n' % (
                    key, f[0], f[1] / 2, f[1])
        if fits['X'] is not None and fits['Y'] is not None:
            txt += 'astigmatism (waist X - waist Y) : %.1f um\n' % (fits['X'][0] - fits['Y'][0])
        txt += 'max peak : %.1f um\n' % zm
        if self.criterionBox.currentText() == CRITERIA[0]:
            if fits['X'] is not None and fits['Y'] is not None:
                self.best = 0.5 * (fits['X'][0] + fits['Y'][0])
            else:
                k = int(np.argmin(P[:, 1] * sx + P[:, 2] * sy))
                self.best = z[k]
                txt += 'size fit failed : smallest measured spot used\n'
        else:
            self.best = zm
        self.bestInRange = z.min() <= self.best <= z.max()
        txt += 'BEST FOCUS : %.1f um (%s)' % (self.best, self.criterionBox.currentText())
        if self.startPos is not None:
            txt += '   = start %+.1f um' % (self.best - self.startPos)
        if not self.bestInRange:
            txt += '\nbest focus outside the scan range : increase the range or move the motor'
        self.resultLabel.setText(txt)
        self.plotPoints(fits)

    def saveData(self):
        if not self.points:
            return
        fileName, _ = QFileDialog.getSaveFileName(self, 'Save focus scan', 'focusScan.txt', 'Text (*.txt *.csv)')
        if not fileName:
            return
        sx, sy, unit = self.pxUnit()
        P = np.array(self.points)
        data = np.column_stack((P[:, 0], P[:, 1] * sx, P[:, 2] * sy, P[:, 3], P[:, 4]))
        header = 'focus motor : %s\nposition_um\tD4sigmaX_%s\tD4sigmaY_%s\tpeak\tmotor_step\n' % (
            self.motorText, unit, unit)
        header += self.resultLabel.text()
        np.savetxt(fileName, data, delimiter='\t', header=header, fmt='%.4f')
        self.infoLabel.setText('saved : ' + fileName)

    def closeEvent(self, event):
        if self.thread.isRunning():
            self.stopScan()
            self.thread.wait(3000)
        self.isWinOpen = False
        event.accept()


class ThreadFocus(QtCore.QThread):
    '''
    mode 'scan' : focus scan, one point (newPoint) per position
    mode 'move' : move to target (um) approaching from below
    '''
    acqFocus = QtCore.pyqtSignal()
    info = QtCore.pyqtSignal(str)
    newPoint = QtCore.pyqtSignal(object)

    def __init__(self, parent=None):
        super(ThreadFocus, self).__init__(parent)
        self.parent = parent
        self.MOT = None
        self.mode = 'scan'
        self.stop = False
        self.error = False
        self.errorText = ''
        self.waitImage = False
        self.startUm = None

    def moveAndWait(self, pos, tol, timeout=120):
        '''
        pos in motor step
        '''
        self.MOT.move(pos)
        t0 = time.time()
        while not self.stop:
            b = self.MOT.position()
            if abs(b - pos) <= tol:
                return True
            if time.time() - t0 > timeout:
                raise TimeoutError('motor did not reach %d (pos %s)' % (pos, b))
            time.sleep(0.1)
        return False

    def takeImage(self, timeout=30):
        # clear before asking the image, in this thread, so that an old image
        # already received can not be taken for the new one
        self.parent.imageEvent.clear()
        self.waitImage = True
        try:
            self.acqFocus.emit()
            t0 = time.time()
            while not self.stop:
                if self.parent.imageEvent.wait(0.1):
                    return self.parent.lastImage
                if time.time() - t0 > timeout:
                    raise TimeoutError('no image received from camera')
        finally:
            self.waitImage = False
        return None

    def scan(self, stepPerUm):
        p0 = self.MOT.position()
        self.startUm = p0 / stepPerUm
        n = int(round(self.rangeUm / self.stepUm))
        offsets = np.arange(-n, n + 1) * self.stepUm
        tol = max(1, min(10, 0.2 * self.stepUm * stepPerUm))
        # hysteresis : go below the first point
        pre = int(round(p0 + (offsets[0] - self.stepUm) * stepPerUm))
        self.info.emit('pre-position %.1f um ...' % (pre / stepPerUm))
        if not self.moveAndWait(pre, tol):
            return
        for k, off in enumerate(offsets):
            if self.stop:
                return
            pos = int(round(p0 + off * stepPerUm))
            self.info.emit('point %d/%d : moving to %.1f um ...' % (k + 1, len(offsets), pos / stepPerUm))
            if not self.moveAndWait(pos, tol):
                return
            time.sleep(self.wait_s)
            acc = None
            for i in range(self.nbAvg):
                self.info.emit('point %d/%d : image %d/%d' % (k + 1, len(offsets), i + 1, self.nbAvg))
                img = self.takeImage()
                if img is None:
                    return
                acc = img if acc is None else acc + img
            m = spotMetrics(acc / self.nbAvg)
            posMot = self.MOT.position()
            self.newPoint.emit((posMot / stepPerUm, m['DX'], m['DY'], m['peak'], posMot, m))
        self.info.emit('scan done')

    def move(self, stepPerUm):
        target = int(round(self.target * stepPerUm))
        tol = max(1, min(10, 0.2 * self.backlash * stepPerUm))
        pre = int(round((self.target - self.backlash) * stepPerUm))
        self.info.emit('going to %s %.1f um ...' % (self.targetText, self.target))
        if self.moveAndWait(pre, tol) and self.moveAndWait(target, tol):
            self.info.emit('motor at %s : %.1f um' % (self.targetText, self.MOT.position() / stepPerUm))

    def run(self):
        # self.stop is reset by start() (a stop asked just after start is kept)
        self.error = False
        self.errorText = ''
        if self.mode == 'scan':
            self.startUm = None
        try:
            stepPerUm = self.MOT.getStepValue()
            if stepPerUm == 0:
                stepPerUm = 1
            if self.mode == 'scan':
                self.scan(stepPerUm)
            else:
                self.move(stepPerUm)
        except Exception as e:
            self.error = True
            self.errorText = str(e)
            print('best focus error :', e)
            self.info.emit('error : %s' % e)

    def start(self):
        self.stop = False
        super(ThreadFocus, self).start()

    def stopThread(self):
        self.stop = True


if __name__ == '__main__':
    appli = QApplication(sys.argv)
    s = BESTFOCUS()
    s.show()
    appli.exec()
