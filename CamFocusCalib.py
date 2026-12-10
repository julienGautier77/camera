# -*- coding: utf-8 -*-
"""
Camera with three RSAI motors (zmq server) : Cam Lat, Cam Vert and Cam Focus.
Tools :
    - Calibration pixel/um with the Lat (X) and Vert (Y) motors
      (calibrationMotor.CALIBRATION)
    - Search of the best focus with the Focus motor (bestFocus.BESTFOCUS)

The motors are chosen with the 'Motors ...' button (rack and motor lists
read from the zmq server). The choice is saved in the camera ini file.

usage : python CamFocusCalib.py [camera name]

@author: juliengautier
"""

from PyQt6.QtWidgets import QApplication, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QDockWidget
from PyQt6.QtWidgets import QGroupBox, QPushButton, QLabel, QDoubleSpinBox, QComboBox, QDialog, QCheckBox
from PyQt6.QtWidgets import QDialogButtonBox, QToolButton
from PyQt6.QtCore import Qt
from PyQt6 import QtCore
from PyQt6.QtGui import QIcon
import sys
import os
import ast
import time
import uuid
import pathlib
import qdarkstyle
import zmq
from camera import CAMERA
from calibrationMotor import CALIBRATION
from bestFocus import BESTFOCUS
import zmq_client_RSAI

ROLES = ('Lat', 'Vert', 'Focus')
ROLE_TEXT = {'Lat': 'Cam Lat', 'Vert': 'Cam Vert', 'Focus': 'Cam Focus'}


def serverAddress():
    p = pathlib.Path(zmq_client_RSAI.__file__).parent
    conf = QtCore.QSettings(str(p / 'confServer.ini'), QtCore.QSettings.Format.IniFormat)
    return 'tcp://%s:%s' % (conf.value('MAIN/server_host'), conf.value('MAIN/serverPort'))


def askServer(messages, timeout=2000):
    '''
    send messages (list of str, or a function ask -> result) to the zmq motor
    server and return the answers. raise an exception if the server does not
    answer within timeout (ms)
    '''
    context = zmq.Context()
    socket = context.socket(zmq.DEALER)
    socket.setsockopt(zmq.RCVTIMEO, timeout)
    socket.setsockopt(zmq.SNDTIMEO, timeout)
    socket.setsockopt(zmq.LINGER, 0)
    # the server needs a text identity
    socket.setsockopt(zmq.IDENTITY, ('%s_motorList' % uuid.uuid4()).encode())
    socket.connect(serverAddress())

    def ask(msg):
        socket.send(b'', zmq.SNDMORE)
        socket.send_string(msg)
        socket.recv()
        return socket.recv_string().strip()

    try:
        if callable(messages):
            return messages(ask)
        return [ask(m) for m in messages]
    finally:
        socket.close()
        context.term()


def serverOk(timeout=1000):
    try:
        return askServer(['ping'], timeout)[0] == 'pong'
    except Exception:
        return False


def serverInventory(timeout=2000):
    '''
    racks and motors known by the zmq motor server :
    [(ip, rack name, [(motor n°, motor name), ...]), ...]
    raise an exception if the server does not answer
    '''
    def inventory(ask):
        racks = ast.literal_eval(ask('listRack'))
        nbMot = ast.literal_eval(ask('nbMotRack'))
        res = []
        for ip, nb in zip(racks, nbMot):
            rackName = ask('%s, 1, nomRack' % ip)
            motors = [(n, ask('%s, %d, name' % (ip, n))) for n in range(1, int(nb) + 1)]
            res.append((ip, rackName, motors))
        return res
    return askServer(inventory, timeout)


class MOTORCHOICE(QDialog):
    '''
    choice of the three motors : rack and motor for each role
    motors : {role: (ip, n°)}
    '''

    def __init__(self, motors, parent=None):
        super(MOTORCHOICE, self).__init__(parent)
        self.setWindowTitle('Motors')
        self.inventory = []
        vbox = QVBoxLayout(self)
        self.infoLabel = QLabel('')
        grid = QGridLayout()
        grid.addWidget(QLabel('Rack'), 0, 1)
        grid.addWidget(QLabel('Motor'), 0, 2)
        self.rackBox = {}
        self.motBox = {}
        for i, role in enumerate(ROLES):
            grid.addWidget(QLabel(ROLE_TEXT[role]), i + 1, 0)
            self.rackBox[role] = QComboBox()
            self.rackBox[role].setEditable(True)  # an IP can be typed if the server does not answer
            self.rackBox[role].setMinimumWidth(220)
            self.motBox[role] = QComboBox()
            self.motBox[role].setEditable(True)
            self.motBox[role].setMinimumWidth(220)
            grid.addWidget(self.rackBox[role], i + 1, 1)
            grid.addWidget(self.motBox[role], i + 1, 2)
            self.rackBox[role].currentIndexChanged.connect(lambda _, r=role: self.fillMotors(r))
        vbox.addLayout(grid)
        hbox = QHBoxLayout()
        refresh = QPushButton('Read the server lists again')
        refresh.clicked.connect(lambda: self.readServer(self.current()))
        hbox.addWidget(refresh)
        hbox.addStretch(1)
        vbox.addLayout(hbox)
        vbox.addWidget(self.infoLabel)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        vbox.addWidget(buttons)
        self.readServer(motors)

    def readServer(self, motors):
        self.infoLabel.setText('reading the server ...')
        QApplication.processEvents()
        try:
            self.inventory = serverInventory()
            self.infoLabel.setText('%d rack(s) on the server' % len(self.inventory))
        except Exception as e:
            self.inventory = []
            self.infoLabel.setText('server does not answer (%s) : type the rack IP and the motor n°' % e)
        for role in ROLES:
            ip, no = motors.get(role, ('', 1))
            box = self.rackBox[role]
            box.blockSignals(True)
            box.clear()
            for rip, rname, _ in self.inventory:
                box.addItem('%s   (%s)' % (rip, rname), rip)
            k = box.findData(ip)
            if k >= 0:
                box.setCurrentIndex(k)
            else:
                box.setEditText(ip)
            box.blockSignals(False)
            self.fillMotors(role, no)

    def fillMotors(self, role, no=None):
        box = self.motBox[role]
        if no is None:
            no = self.motorNo(role)
        box.clear()
        ip = self.rackIp(role)
        motors = [m for rip, _, m in self.inventory if rip == ip]
        if motors:
            for n, name in motors[0]:
                box.addItem('%d   %s' % (n, name), n)
        k = box.findData(no)
        if k >= 0:
            box.setCurrentIndex(k)
        else:
            box.setEditText(str(no))

    def rackIp(self, role):
        box = self.rackBox[role]
        txt = box.currentText().strip()
        if box.currentIndex() >= 0 and box.itemText(box.currentIndex()) == box.currentText():
            return box.currentData()
        return txt.split()[0] if txt else ''

    def motorNo(self, role):
        txt = self.motBox[role].currentText().strip()
        try:
            return int(txt.split()[0])
        except Exception:
            return 1

    def current(self):
        return {role: (self.rackIp(role), self.motorNo(role)) for role in ROLES}


class MOTORHUB(QtCore.QThread):
    '''
    connection to the three motors and position reading (in this thread : the
    zmq calls can be long if the server does not answer)
    '''
    connected = QtCore.pyqtSignal(object)  # {role: (MOTORRSAI or None, name, details)}
    positions = QtCore.pyqtSignal(object)  # {role: position um}

    def __init__(self, parent=None):
        super(MOTORHUB, self).__init__(parent)
        self.config = {}
        self.motors = {}
        self.stepPerUm = {}
        self.stop = False

    def run(self):
        # self.stop is reset before start() (not here : a close() called just
        # after start() must not be lost)
        self.motors = {}
        # the server must answer before creating the motor clients (otherwise
        # each request waits for the zmq timeout)
        first = True
        while not self.stop and not serverOk():
            if first:
                self.connected.emit({role: (None, 'server not available',
                                            'no answer from ' + serverAddress() + ' : new try every 3 s')
                                     for role in ROLES})
                first = False
            for i in range(30):
                if self.stop:
                    return
                time.sleep(0.1)
        if self.stop:
            return
        infos = {}
        clients = {}  # same motor used for two roles : one client
        for role in ROLES:
            ip, no = self.config.get(role, ('', 0))
            if not ip:
                infos[role] = (None, 'not chosen', 'choose the motor with Motors ...')
                continue
            try:
                if (ip, no) not in clients:
                    clients[(ip, no)] = zmq_client_RSAI.MOTORRSAI(ip, no)
                MOT = clients[(ip, no)]
                step = MOT.getStepValue()
                self.stepPerUm[role] = step if step else 1
                self.motors[role] = MOT
                infos[role] = (MOT, MOT.getName(), 'rack %s  motor n°%s' % (ip, no))
            except Exception as e:
                infos[role] = (None, 'error', str(e))
        self.connected.emit(infos)
        while not self.stop:
            pos = {}
            for role, MOT in self.motors.items():
                try:
                    pos[role] = MOT.position() / self.stepPerUm[role]
                except Exception:
                    pos[role] = None
            self.positions.emit(pos)
            for i in range(3):
                if self.stop:
                    break
                time.sleep(0.1)

    def close(self):
        '''
        stop the thread and close the connections
        '''
        self.stop = True
        if not self.wait(30000):
            print('motor thread does not stop')
        for MOT in set(self.motors.values()):
            try:
                MOT.closeConnexion()
            except Exception as e:
                print('close motor', e)
        self.motors = {}


class CAMERAFOCUS(QWidget):
    '''
    camera + motors Lat, Vert, Focus + calibration and best focus tools
    '''

    def __init__(self, cam=None, confFile='confCamera.ini', parent=None, **kwds):
        super(CAMERAFOCUS, self).__init__(parent)
        self.parent = parent
        self.CAM = CAMERA(cam=cam, configFile=confFile, separate=True, motRSAI=True, **kwds)
        p = pathlib.Path(__file__)
        self.icon = str(p.parent) + os.sep + 'icons' + os.sep
        self.setWindowIcon(QIcon(self.icon + 'LOA.png'))
        self.MOTs = {}  # role : MOTORRSAI
        self.config = self.readConfig()
        self.calibWidget = CALIBRATION(CAM=self.CAM, parent=self)
        self.focusWidget = BESTFOCUS(CAM=self.CAM, parent=self)
        self.hub = MOTORHUB(self)
        self.hub.connected.connect(self.motorsConnected)
        self.hub.positions.connect(self.showPositions)
        self.setup()
        self.actButton()
        self.connectMotors()

    def confKey(self, role, what):
        return self.CAM.nbcam + '/motor' + role + what

    def readConfig(self):
        conf = {}
        for role in ROLES:
            ip = self.CAM.conf.value(self.confKey(role, 'Ip'))
            no = self.CAM.conf.value(self.confKey(role, 'No'))
            conf[role] = (str(ip) if ip else '', int(no) if no else 1)
        return conf

    def setup(self):
        CAM = self.CAM
        for dock in (CAM.dockControl, CAM.dockTrig, CAM.dockShutter, CAM.dockGain):
            CAM.visualisation.removeDockWidget(dock)

        panel = QWidget()
        panel.setFixedWidth(270)
        vPanel = QVBoxLayout(panel)
        vPanel.setContentsMargins(6, 6, 6, 6)
        vPanel.setSpacing(10)

        # camera (same as CamPhaseRetrieval)
        groupCam = QGroupBox('Camera')
        gridCam = QGridLayout(groupCam)
        gridCam.setVerticalSpacing(8)
        hAcq = QHBoxLayout()
        for but in (CAM.runButton, CAM.snapButton, CAM.stopButton):
            but.setFixedSize(40, 40)
            hAcq.addWidget(but)
        gridCam.addLayout(hAcq, 0, 0, 1, 3)
        CAM.labelTrigger.setText('Trigger')
        CAM.labelTrigger.setMaximumWidth(16777215)
        CAM.labelTrigger.setStyleSheet('')
        CAM.trigg.setMaximumWidth(16777215)
        CAM.trigg.setStyleSheet('')
        gridCam.addWidget(CAM.labelTrigger, 1, 0)
        gridCam.addWidget(CAM.trigg, 1, 1, 1, 2)
        CAM.labelExp.setText('Exposure')
        CAM.labelGain.setText('Gain')
        row = 2
        for lab, box, slider, unit in ((CAM.labelExp, CAM.shutterBox, CAM.hSliderShutter, ' ms'),
                                       (CAM.labelGain, CAM.gainBox, CAM.hSliderGain, '')):
            lab.setStyleSheet('')
            lab.setMaximumWidth(16777215)
            lab.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            box.setStyleSheet('')
            box.setMaximumWidth(16777215)
            box.setSuffix(unit)
            slider.setMaximumWidth(16777215)
            gridCam.addWidget(lab, row, 0)
            gridCam.addWidget(box, row, 1, 1, 2)
            gridCam.addWidget(slider, row + 1, 0, 1, 3)
            row += 2
        vPanel.addWidget(groupCam)

        # motors
        groupMot = QGroupBox('Motors')
        vMot = QVBoxLayout(groupMot)
        vMot.setSpacing(6)
        self.nameLabel = {}
        self.posLabel = {}
        self.jogBox = {}
        self.moinsButton = {}
        self.plusButton = {}
        for role in ROLES:
            self.nameLabel[role] = QLabel(ROLE_TEXT[role])
            self.nameLabel[role].setStyleSheet('font: bold 9pt')
            self.posLabel[role] = QLabel('-')
            self.posLabel[role].setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.posLabel[role].setStyleSheet('font: bold 11pt; color: #4fc3f7')

        # Lat and Vert : 4 arrows around the jog step (as TiltGuiLight of motorsRSAI)
        # right/left = Lat +/-   up/down = Vert +/-
        vMot.addWidget(self.nameLabel['Lat'])
        vMot.addWidget(self.nameLabel['Vert'])
        hPos = QHBoxLayout()
        for role in ('Lat', 'Vert'):
            lab = QLabel(role)
            lab.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            hPos.addWidget(lab)
            hPos.addWidget(self.posLabel[role], 1)
        vMot.addLayout(hPos)
        arrows = {}
        for name, tip in (('haut', 'Vert +'), ('bas', 'Vert -'), ('gauche', 'Lat -'), ('droite', 'Lat +')):
            but = QToolButton()
            icon = pathlib.PurePosixPath(pathlib.Path(self.icon + 'fleche' + name + '.png'))
            but.setStyleSheet("QToolButton:!pressed{border-image: url(%s);background-color: transparent;border-color: gray;}"
                              "QToolButton:pressed{image: url(%s);background-color: gray;border-color: gray}" % (icon, icon))
            but.setFixedSize(32, 32)
            but.setToolTip(tip)
            arrows[name] = but
        self.plusButton['Vert'], self.moinsButton['Vert'] = arrows['haut'], arrows['bas']
        self.moinsButton['Lat'], self.plusButton['Lat'] = arrows['gauche'], arrows['droite']
        tiltJog = QDoubleSpinBox()
        tiltJog.setRange(0.1, 1e6)
        tiltJog.setDecimals(1)
        tiltJog.setSuffix(' um')
        tiltJog.setAlignment(Qt.AlignmentFlag.AlignCenter)
        jog = self.CAM.conf.value(self.confKey('Lat', 'Jog'))
        tiltJog.setValue(float(jog) if jog else 10.)
        tiltJog.setToolTip('jog step Lat and Vert')
        self.jogBox['Lat'] = self.jogBox['Vert'] = tiltJog
        cross = QGridLayout()
        cross.addWidget(arrows['haut'], 0, 1, Qt.AlignmentFlag.AlignCenter)
        cross.addWidget(arrows['gauche'], 1, 0, Qt.AlignmentFlag.AlignRight)
        cross.addWidget(tiltJog, 1, 1)
        cross.addWidget(arrows['droite'], 1, 2, Qt.AlignmentFlag.AlignLeft)
        cross.addWidget(arrows['bas'], 2, 1, Qt.AlignmentFlag.AlignCenter)
        cross.setColumnStretch(0, 1)
        cross.setColumnStretch(2, 1)
        vMot.addLayout(cross)
        # inversion of the arrows (depends on the mounting of the camera)
        hInv = QHBoxLayout()
        self.invCheck = {}
        for role in ('Lat', 'Vert'):
            self.invCheck[role] = QCheckBox('invert ' + role)
            self.invCheck[role].setToolTip('reverse the direction of the %s arrows' % role)
            self.invCheck[role].setChecked(str(self.CAM.conf.value(self.confKey(role, 'Inv'))).lower() == 'true')
            self.invCheck[role].toggled.connect(
                lambda state, r=role: self.CAM.conf.setValue(self.confKey(r, 'Inv'), state))
            hInv.addWidget(self.invCheck[role])
        vMot.addLayout(hInv)

        # Focus : - jog +
        vMot.addSpacing(6)
        vMot.addWidget(self.nameLabel['Focus'])
        h = QHBoxLayout()
        self.posLabel['Focus'].setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.posLabel['Focus'].setMinimumWidth(85)
        self.moinsButton['Focus'] = QPushButton('-')
        self.plusButton['Focus'] = QPushButton('+')
        for but in (self.moinsButton['Focus'], self.plusButton['Focus']):
            but.setFixedSize(30, 28)
            but.setStyleSheet('font: bold 13pt')
        self.jogBox['Focus'] = QDoubleSpinBox()
        self.jogBox['Focus'].setRange(0.1, 1e6)
        self.jogBox['Focus'].setDecimals(1)
        self.jogBox['Focus'].setSuffix(' um')
        jog = self.CAM.conf.value(self.confKey('Focus', 'Jog'))
        self.jogBox['Focus'].setValue(float(jog) if jog else 10.)
        self.jogBox['Focus'].setToolTip('jog step Focus')
        h.addWidget(self.posLabel['Focus'], 1)
        h.addWidget(self.moinsButton['Focus'])
        h.addWidget(self.jogBox['Focus'])
        h.addWidget(self.plusButton['Focus'])
        vMot.addLayout(h)
        hb = QHBoxLayout()
        self.choiceButton = QPushButton('Motors ...')
        self.choiceButton.setToolTip('choose the Lat, Vert and Focus motors')
        self.stopMotButton = QPushButton('STOP')
        self.stopMotButton.setMinimumHeight(30)
        self.stopMotButton.setStyleSheet('background-color: #d32f2f; color: white; font: bold 11pt; border-radius: 4px')
        hb.addWidget(self.choiceButton)
        hb.addWidget(self.stopMotButton)
        vMot.addLayout(hb)
        vPanel.addWidget(groupMot)

        # tools
        groupTools = QGroupBox('Tools')
        hTools = QHBoxLayout(groupTools)
        self.buttonCalib = QPushButton('Calibration')
        self.buttonCalib.setToolTip('pixel/um calibration with the Lat (X) and Vert (Y) motors')
        self.buttonFocus = QPushButton('Best focus')
        self.buttonFocus.setToolTip('focus scan with the Focus motor')
        for but in (self.buttonCalib, self.buttonFocus):
            but.setMinimumHeight(30)
            hTools.addWidget(but)
        vPanel.addWidget(groupTools)
        vPanel.addStretch(1)

        self.dockMotor = QDockWidget(self)
        self.dockMotor.setTitleBarWidget(QWidget())
        self.dockMotor.setWidget(panel)
        CAM.visualisation.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dockMotor)
        vbox = QVBoxLayout()
        vbox.addWidget(self.CAM)
        self.setLayout(vbox)
        self.setMotorsEnabled(False)

    def actButton(self):
        self.buttonCalib.clicked.connect(lambda: self.open_widget(self.calibWidget))
        self.calibWidget.acqMain.connect(self.acquireOne)
        self.buttonFocus.clicked.connect(lambda: self.open_widget(self.focusWidget))
        self.focusWidget.acqMain.connect(self.acquireOne)
        self.choiceButton.clicked.connect(self.chooseMotors)
        self.stopMotButton.clicked.connect(self.stopMotors)
        for role in ROLES:
            self.moinsButton[role].clicked.connect(lambda _, r=role: self.jog(r, -1))
            self.plusButton[role].clicked.connect(lambda _, r=role: self.jog(r, 1))
            self.jogBox[role].valueChanged.connect(
                lambda v, r=role: self.CAM.conf.setValue(self.confKey(r, 'Jog'), v))

    def acquireOne(self):
        self.CAM.acquireOneImage()

    def setMotorsEnabled(self, state):
        for role in ROLES:
            ok = state and role in self.MOTs
            for w in (self.moinsButton[role], self.plusButton[role]):
                w.setEnabled(ok)

    def connectMotors(self):
        '''
        (re)connect the motors of self.config in the hub thread
        '''
        if self.hub.isRunning():
            self.hub.close()
        self.MOTs = {}
        self.setMotorsEnabled(False)
        self.choiceButton.setEnabled(False)
        for role in ROLES:
            self.nameLabel[role].setText('%s : connecting ...' % ROLE_TEXT[role])
            self.posLabel[role].setText('-')
        self.hub.config = dict(self.config)
        self.hub.stop = False
        self.hub.start()

    def motorsConnected(self, infos):
        for role in ROLES:
            MOT, name, details = infos[role]
            self.nameLabel[role].setText('%s : %s' % (ROLE_TEXT[role], name))
            self.nameLabel[role].setToolTip(details)
            if MOT is not None:
                self.MOTs[role] = MOT
        self.choiceButton.setEnabled(True)
        self.setMotorsEnabled(True)
        # calibration : X = Lat, Y = Vert
        for ax, role in (('X', 'Lat'), ('Y', 'Vert')):
            ip, no = self.config[role]
            self.calibWidget.ipBox[ax].setText(ip)
            self.calibWidget.ipBox[ax].setReadOnly(True)
            self.calibWidget.noMotorBox[ax].setValue(no)
            self.calibWidget.noMotorBox[ax].setReadOnly(True)
            self.calibWidget.axisCheck[ax].setText('%s (%s)' % (ax, ROLE_TEXT[role]))
            self.calibWidget.axisCheck[ax].setChecked(bool(ip))
        self.focusWidget.setMotor(self.MOTs.get('Focus'), '%s  (%s)' % infos['Focus'][1:])

    def showPositions(self, pos):
        for role, p in pos.items():
            self.posLabel[role].setText('-' if p is None else '%.1f um' % p)

    def jog(self, role, sign):
        MOT = self.MOTs.get(role)
        if MOT is None:
            return
        step = self.hub.stepPerUm.get(role, 1)
        if role in self.invCheck and self.invCheck[role].isChecked():
            sign = -sign
        MOT.rmove(int(round(sign * self.jogBox[role].value() * step)))

    def stopMotors(self):
        for MOT in set(self.MOTs.values()):
            MOT.stopMotor()
        self.calibWidget.stopCalib()
        self.focusWidget.stopScan()

    def chooseMotors(self):
        dlg = MOTORCHOICE(self.config, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self.config = dlg.current()
        for role, (ip, no) in self.config.items():
            self.CAM.conf.setValue(self.confKey(role, 'Ip'), ip)
            self.CAM.conf.setValue(self.confKey(role, 'No'), no)
        self.CAM.conf.sync()
        self.connectMotors()

    def open_widget(self, fene):
        if fene.isWinOpen is False:
            fene.show()
            fene.isWinOpen = True
        else:
            fene.raise_()
            fene.showNormal()

    def closeEvent(self, event):
        for fene in (self.calibWidget, self.focusWidget):
            if fene.isWinOpen is True:
                fene.close()
        self.hub.close()
        event.accept()


if __name__ == "__main__":
    appli = QApplication(sys.argv)
    appli.setStyleSheet(qdarkstyle.load_stylesheet(qt_api='pyqt6'))
    cam = sys.argv[1] if len(sys.argv) > 1 else 'Foc P1'
    e = CAMERAFOCUS(cam=cam)
    e.show()
    appli.exec()
