#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Created on Tue Mar 22 11:24:01 2022

Create a message with the list of camera connected (Basler allied vision imaging source, pixelink)
Add in the config file the parameter for the cam choosed
Generate a .py to run the new camera and a shortcut on the desktop
Three kinds of program can be generated (APP_TYPES) :
    - camera only (camera.CAMERA)
    - camera for focal spot : 3 motors Lat, Vert, Focus, calibration and
      best focus (CamFocusCalib.CAMERAFOCUS)
    - camera with one motor and scan (CamMoteurScan.CAMERAONEMOTOR)
@author: gautier
"""

from PyQt6.QtWidgets import QApplication,QWidget,QMessageBox
from PyQt6.QtWidgets import QInputDialog, QDialog, QVBoxLayout, QHBoxLayout, QLabel
from PyQt6.QtWidgets import QListWidget, QPushButton, QTextBrowser
import importlib.util
from PyQt6 import QtCore
from PyQt6.QtGui import QIcon
import sys
import pathlib
import os
import subprocess
import time
import qdarkstyle

# (text of the choice, module, class, arguments of the class)
APP_TYPES = (
    ('Camera only', 'camera', 'CAMERA', ",scan=False,motRSAI = False"),
    ('Camera for focal spot (3 motors : calibration and best focus)', 'CamFocusCalib', 'CAMERAFOCUS', ''),
    ('Camera with one motor (scan)', 'CamMoteurScan', 'CAMERAONEMOTOR', ''),
)

# proposed when no camera is connected : (text, camType of camera.py)
DUMMY_CAMS = (
    ('dummy Gaussian camera (simulated spot)', 'dummyGauss'),
    ('dummy camera (random noise)', 'dummy'),
)


HELP_TEXT = """
<h3>The camera is not in the list ?</h3>
<p><b>First :</b></p>
<ul>
<li>Close every program that uses the camera (pylon Viewer, Vimba X Viewer, uEye Cockpit,
another camera program) : a camera can be opened by only one program at a time.</li>
<li>Check the cable and the power : GigE camera powered by PoE (switch or injector on),
USB3 camera on a USB3 port (blue), no long passive hub.</li>
<li>After each change, restart createNewCam.</li>
</ul>

<h3>Basler &nbsp; <small>(python module pypylon : %(pypylon)s)</small></h3>
<ol>
<li>Open <b>pylon Viewer</b>. If the camera is visible there, it works : close pylon Viewer
and restart createNewCam.</li>
<li>Not visible (GigE camera) : open <b>pylon IP Configurator</b>. The camera must be in the
same subnet as the network card of the PC (ex : network card 10.0.2.1 / 255.255.255.0 &rarr;
camera 10.0.2.x, x from 2 to 254 and not used by another device). If the camera is shown in red (not reachable) : give it a fixed IP
address in this subnet, click <b>Save</b> (persistent IP), then look again in pylon Viewer.</li>
<li>USB camera : check that the USB support of pylon is installed (pylon installer).</li>
</ol>

<h3>Allied Vision &nbsp; <small>(python module vmbpy : %(vmbpy)s)</small></h3>
<ol>
<li>Open <b>Vimba X Viewer</b>. If the camera is visible there, it works : close Vimba X Viewer
and restart createNewCam.</li>
<li>Not visible (GigE camera) : the camera must be in the same subnet as the network card.
In Vimba X Viewer use <b>Force IP</b> / IP configuration to give it an address in this subnet.
On Windows, check with <b>Vimba X Driver Installer</b> that the GigE filter driver is installed
on the network card.</li>
<li>USB camera : the USB transport layer of Vimba X must be installed
(VimbaUSBTL ; on Linux run the Install script of the transport layer).</li>
</ol>

<h3>IDS &nbsp; <small>(python module pyueye : %(pyueye)s)</small></h3>
<ol>
<li>Open <b>IDS uEye Cockpit</b> (or IDS peak Cockpit). If the camera is visible there, it works :
close the cockpit and restart the camera program.</li>
<li>Not visible (GigE camera) : open <b>IDS Camera Manager</b>. The camera must have an IP address
in the same subnet as the network card (ETH settings, automatic configuration), and the
uEye service / daemon must run.</li>
<li>In the list the IDS cameras are shown with their camera ID (set in IDS Camera Manager,
1 to 254) : two cameras must not have the same ID.</li>
</ol>

<h3>No camera at all ?</h3>
<p>Without camera, createNewCam proposes simulated cameras (dummy Gaussian camera, dummy camera)
to test the programs.</p>
"""


def moduleStatus(name):
    return 'installed' if importlib.util.find_spec(name) is not None else '<span style="color:#ff6b6b">NOT installed</span>'


class CAMERACHOICE(QDialog):
    '''
    list of the cameras with a Help button (what to check if the camera is
    not in the list)
    '''

    def __init__(self, label, items, parent=None):
        super(CAMERACHOICE, self).__init__(parent)
        self.setWindowTitle('Select a camera')
        self.setWindowFlags(self.windowFlags() | QtCore.Qt.WindowType.WindowStaysOnTopHint)
        vbox = QVBoxLayout(self)
        vbox.addWidget(QLabel(label))
        self.listWidget = QListWidget()
        self.listWidget.addItems([str(i) for i in items])
        if items:
            self.listWidget.setCurrentRow(0)
        self.listWidget.itemDoubleClicked.connect(self.accept)
        vbox.addWidget(self.listWidget)
        hbox = QHBoxLayout()
        helpButton = QPushButton('Help')
        helpButton.setToolTip('the camera is not in the list ?')
        helpButton.clicked.connect(self.showHelp)
        okButton = QPushButton('OK')
        okButton.setDefault(True)
        okButton.clicked.connect(self.accept)
        cancelButton = QPushButton('Cancel')
        cancelButton.clicked.connect(self.reject)
        hbox.addWidget(helpButton)
        hbox.addStretch(1)
        hbox.addWidget(cancelButton)
        hbox.addWidget(okButton)
        vbox.addLayout(hbox)
        self.resize(420, 260)

    def showHelp(self):
        dlg = QDialog(self)
        dlg.setWindowTitle('Help : camera not found')
        v = QVBoxLayout(dlg)
        text = QTextBrowser()
        text.setHtml(HELP_TEXT % {'pypylon': moduleStatus('pypylon'), 'vmbpy': moduleStatus('vmbpy'),
                                  'pyueye': moduleStatus('pyueye')})
        v.addWidget(text)
        close = QPushButton('Close')
        close.clicked.connect(dlg.accept)
        v.addWidget(close)
        dlg.resize(650, 650)
        dlg.exec()

    @staticmethod
    def getCamera(parent, label, items):
        '''
        return (chosen item, ok) as QInputDialog.getItem
        '''
        dlg = CAMERACHOICE(label, items, parent)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.listWidget.currentRow() >= 0:
            return items[dlg.listWidget.currentRow()], True
        return None, False


class NEWCAM(QWidget):
    
    def __init__(self,motRSAI=False):
        '''
        motRSAI : True -> 'Camera with one motor' is the default choice
        '''
        
        super(NEWCAM, self).__init__()
        p = pathlib.Path(__file__)
        sepa = os.sep
        self.icon = str(p.parent) + sepa+'icons'+sepa
        self.setWindowIcon(QIcon(self.icon+'LOA.png'))
        self.setStyleSheet(qdarkstyle.load_stylesheet(qt_api='pyqt6'))

        try :
            import alliedCam
            self.itemsGuppy = alliedCam.camAvailable()
            # print(self.itemsGuppy)
            self.lenGuppy = len(self.itemsGuppy)
            
        except:
            #print('No allied vision camera connected')
            self.itemsGuppy = []
            self.lenGuppy = 0
            pass
        try :
            import baslerCam
            self.itemsBasler = baslerCam.camAvailable()
            self.lenBasler = len(self.itemsBasler)
            
        except:
            #print('No Basler camera connected')
            self.itemsBasler = []
            self.lenBasler = 0
            pass 
        
        try :
            import ImgSourceCamCallBack
            self.itemsImgSource = ImgSourceCamCallBack.camAvailable()
            self.lenImgSource = len(self.itemsImgSource)
            
        except:
            #print('No ImagingSource camera connected')
            self.itemsImgSource = []
            self.lenImgSource = 0
            pass 
        
        try :
            import pixelinkCam
            self.itemsPixelink = pixelinkCam.PIXELINK.camAvailable()
            self.lenPixelink = len(self.itemsPixelink)
            
        except:
            #print('No pixelink camera connected')
            self.itemsPixelink = []
            self.lenPixelink = 0
            pass 
        
        try :
            import idsCam
            self.itemsIds = idsCam.camAvailable()
            self.lenIds = len(self.itemsIds)
        except:
            #print('No IDS camera connected or pyueye not installed')
            self.itemsIds = []
            self.lenIds = 0
            pass

        items = self.itemsGuppy+list(self.itemsBasler)+self.itemsImgSource+self.itemsPixelink+self.itemsIds
        label = "List of avaible camera"
        dummyNames = [d[0] for d in DUMMY_CAMS]
        if not items:
            # no camera connected : simulated cameras (to test without camera)
            items = list(dummyNames)
            label = "No camera connected : simulated camera"

        item, ok = CAMERACHOICE.getCamera(self, label, items)
        
        if ok and item:
            
            indexItem = items.index(item)
        
            if item in dummyNames:
                self.cameraType = DUMMY_CAMS[dummyNames.index(item)][1]
                self.camID = 1
                self.isConnected = True
            elif indexItem < self.lenGuppy :
                indexItem = indexItem
                self.cameraType = "allied"
                self.camID = alliedCam.getCamID(indexItem)
                self.isConnected = True
            elif indexItem >= self.lenGuppy  and indexItem<self.lenBasler+self.lenGuppy:
                indexItem = indexItem-self.lenGuppy
                self.cameraType = "basler"
                self.camID = baslerCam.getCamID(indexItem)
                self.isConnected = True
                
            elif indexItem >= self.lenBasler + self.lenGuppy  and indexItem < self.lenBasler + self.lenGuppy + self.lenImgSource:
                indexItem = indexItem - self.lenGuppy - self.lenBasler
                self.cameraType = "imgSource"
                self.camID = ImgSourceCamCallBack.getCamID(indexItem)
                self.camID = self.camID.decode()
                self.isConnected = True
                
            elif indexItem >= self.lenBasler+self.lenGuppy + self.lenImgSource and indexItem < self.lenBasler + self.lenGuppy + self.lenImgSource + self.lenPixelink:
                indexItem = indexItem - self.lenGuppy - self.lenBasler  -self.lenImgSource
                self.cameraType = "pixelink"
                self.camID = pixelinkCam.getCamID(indexItem)
                self.isConnected = True

            elif indexItem >= self.lenBasler + self.lenGuppy + self.lenImgSource + self.lenPixelink and indexItem < len(items):
                indexItem = indexItem - self.lenGuppy - self.lenBasler - self.lenImgSource - self.lenPixelink
                self.cameraType = "ids"
                self.camID = idsCam.getCamID(indexItem)
                self.isConnected = True

            else:
                self.isConnected = False
                print('No camera choosen')
                self.ccdName = "no camera"
                self.nbcam = 'camDefault'
                messError = QMessageBox()
                messError.setWindowIcon(QIcon(self.icon+'LOA.png'))
                messError.setIcon(QMessageBox.Icon.Critical)
                messError.setText(' No camera connected or choosed')
                messError.setWindowTitle(" Warning ")
                messError.exec()
        else :
            self.isConnected = False
            print('No camera choose')
            self.ccdName = "no camera"
            self.cameraType = ""
            self.camID = ""
            self.nbcam = 'camDefault'
            messError = QMessageBox()
            messError.setWindowIcon(QIcon(self.icon+'LOA.png'))
            messError.setIcon(QMessageBox.Icon.Critical)
            messError.setText(' No camera connected or choosed')
            messError.setWindowTitle(" Warning ")
            messError.exec()
            
        if self.isConnected is True :
            item, ok = QInputDialog.getText(self, "Choose a camera name","Name ?: ",flags=QtCore.Qt.WindowType.WindowStaysOnTopHint)
            if not ok or not item.strip():
                print('No camera name : nothing created')
                return
            p = pathlib.Path(__file__)
            self.nbcam = item.strip()
            # kind of program to generate
            texts = [t[0] for t in APP_TYPES]
            typ, ok = QInputDialog.getItem(self, "Type of camera program", "Program for " + self.nbcam + " :",
                                           texts, 2 if motRSAI else 0, False,
                                           flags=QtCore.Qt.WindowType.WindowStaysOnTopHint)
            if not ok:
                print('No type chosen : nothing created')
                return
            appText, appModule, appClass, appArgs = APP_TYPES[texts.index(typ)]
            self.confpath = str(p.parent / 'confCamera.ini') # ini file with global path
            from camera import copyExampleIni
            copyExampleIni(self.confpath)  # first start : created from confCamera-SOURCE.ini
            self.conf = QtCore.QSettings(self.confpath, QtCore.QSettings.Format.IniFormat) # ini file 
        
            # create a new camera in the config file 
            if self.cameraType == "allied":
                self.conf.setValue(self.nbcam+"/LineTrigger","Lines")
            if self.cameraType in ("basler", "dummy", "dummyGauss"):
                self.conf.setValue(self.nbcam+"/LineTrigger","Line1")
                
            self.conf.setValue(self.nbcam+"/bgPath","C:/Users/loa/Dropbox (LOA)/Programmes Python/acquisitionPrinceton/data")
            self.conf.setValue(self.nbcam+"/bloqKeyboard","true")
            self.conf.setValue(self.nbcam+"/camId",self.camID)
            self.conf.setValue(self.nbcam+"/camType",self.cameraType)
            self.conf.setValue(self.nbcam+"/gain",float(0))
            self.conf.setValue(self.nbcam+"/lastFichier"," ")
            self.conf.setValue(self.nbcam+"/loqKeyboard","false")

            self.conf.setValue(self.nbcam+"/nameBg","bg")
            
            self.conf.setValue(self.nbcam+"/nameCDD",self.nbcam)
            
            self.conf.setValue(self.nbcam+"/nameFile","Tir")
            self.conf.setValue(self.nbcam+"/pathAutoSave"," ")
                               
            self.conf.setValue(self.nbcam+"/pathBg","")

            self.conf.setValue(self.nbcam+"/rotation",0)
            self.conf.setValue(self.nbcam+"/rx",50)
            self.conf.setValue(self.nbcam+"/ry",50)
            self.conf.setValue(self.nbcam+"/shutter",10)
            self.conf.setValue(self.nbcam+"/stepX",1)
            self.conf.setValue(self.nbcam+"/stepY",1)
            self.conf.setValue(self.nbcam+"/tirNumber",1)
            self.conf.setValue(self.nbcam+"/xc",1)
            self.conf.setValue(self.nbcam+"/yc",2)
            
            self.conf.setValue(self.nbcam+"/r1x",10)
            self.conf.setValue(self.nbcam+"/r1y",11)
            self.conf.setValue(self.nbcam+"/r2x",20)
            self.conf.setValue(self.nbcam+"/r2y",20)
            
            self.conf.setValue(self.nbcam+"/xec",10)
            self.conf.setValue(self.nbcam+"/yec",10)
            self.conf.setValue(self.nbcam+"/server","10.0.1.57")
            self.conf.setValue(self.nbcam+"/serverPort",5009)

            self.conf.sync()      
        
            # create a .py file named namecamera.py to run the camera 
            path = pathlib.Path(__file__)
            path = str(path.parent)
            fichierName = path + '/' + self.nbcam + '.py'
            # the Python running createNewCam (it has PyQt6), whatever its version (3.12, 3.14 ...)
            env = sys.executable
            print ('path',pathlib.Path(__file__).parent.parent.parent.parent)
            print(fichierName)
            top = '#!'+env
            strCam = "     e = " + appClass + "(cam='" + self.nbcam + "'" + appArgs + ")"
            lines = [top, '# ' + appText, 'from PyQt6.QtWidgets import QApplication',
                     'from ' + appModule + ' import ' + appClass, 'import sys', 'import qdarkstyle', '']
            lines2 = ['if __name__ == "__main__":','     appli = QApplication(sys.argv) ',"     appli.setStyleSheet(qdarkstyle.load_stylesheet(qt_api='pyqt6'))",""]
            lines3 = [strCam,"     e.show()","     appli.exec()"]
            
            with open(fichierName, "w") as fichier:
                fichier.write('\n'.join(lines))
                fichier.write('\n'.join(lines2))
                fichier.write('\n'.join(lines3))
                fichier.write('\n')
                fichier.close()

            messError = QMessageBox(self)
            messError.setWindowIcon(QIcon(self.icon+'LOA.png'))
            messError.setWindowTitle("Python file created ")
            messError.setText("The python file to run the camera has been created:   click right on desktop file to autoriser execution")#+str(p.parent)+"/"+fichierName+"   double click on it to run ")
            messError.exec()

            # creation de raccourcci

            if sys.platform == 'linux': 
                print('linux sytem')

                # creation racourci linux
                fichierRacourci =  path + '/' + self.nbcam + '.desktop'
                print('fichierRacourci ',fichierRacourci )
                with open(fichierRacourci, "w") as fichierR:
                    l = ['[Desktop Entry]']
                    fichierR.write('\n'.join(l))
                    fichierR.write('\n')
                    ll = ['Version=1.0']
                    fichierR.write('\n'.join(ll))
                    fichierR.write('\n')
                    l2 = ['Type=Application']
                    fichierR.write('\n'.join(l2))
                    fichierR.write('\n')
                    l6 = ['Terminal=false']
                    fichierR.write('\n'.join(l6))
                    fichierR.write('\n')
                    path = pathlib.Path(__file__)
                    path = str(path.parent)
                    l3 = ['Exec='+env+ ' ' + fichierName]
                    fichierR.write('\n'.join(l3))
                    fichierR.write('\n')
                    l4 = ['Name='+ self.nbcam]
                    fichierR.write('\n'.join(l4))
                    fichierR.write('\n')
                    lll = ['StartupNotify=true']
                    fichierR.write('\n'.join(lll))
                    fichierR.write('\n')
                    l5 = ['Icon='+path+'/icons/camera.png']
                    fichierR.write('\n'.join(l5))
                    fichierR.write('\n')
                    
                    fichierR.close()
                    
                    cmd = ['chmod', '+x', fichierName] # autorisation fichier.py
                    subprocess.run(cmd)
                    print(cmd)
                    bureauPath = str(pathlib.Path(__file__).parent.parent.parent.parent)+'/'+'Bureau'
                    cmd = ['cp', fichierRacourci, bureauPath]
                    subprocess.run(cmd)
                    print(cmd)
                    cmd = ['chmod', '+x', fichierRacourci]
                    subprocess.run(cmd)
                    print(cmd)
            else : 
                print('system' , sys.platform)
                import win32com.client  # pip install pywin32
                target_path = fichierName
                icon_path = str(p.parent)+"/" + 'icons' + "/" + 'camera.ico'
                desktop = os.path.join(os.environ['USERPROFILE'], 'Desktop')
                shortcutName = self.nbcam + ".lnk"
                shorcutPath = os.path.join(desktop,shortcutName )
                shell = win32com.client.Dispatch("WScript.Shell")
                shortcut = shell.CreateShortCut(shorcutPath)
                # the shortcut starts the Python running createNewCam (ex C:\ProgramData\miniforge3),
                # pythonw : no console window ; it does not depend on the .py file association
                exe = pathlib.Path(sys.executable)
                pythonw = exe.with_name('pythonw.exe')
                shortcut.Targetpath = str(pythonw if pythonw.exists() else exe)
                shortcut.Arguments = '"' + str(pathlib.Path(target_path)) + '"'
                shortcut.WorkingDirectory = os.path.dirname(target_path)
                shortcut.IconLocation = icon_path
                shortcut.save() 

        # else :
        #     messError = QMessageBox()
        #     messError.setWindowIcon(QIcon(self.icon+'LOA.png'))
        #     messError.setIcon(QMessageBox.Icon.Critical)
        #     messError.setText(' No camera connected')
        #     messError.setWindowTitle(" Warning ")
        #     messError.exec()
        
if __name__ == "__main__":       
    appli = QApplication(sys.argv) 
    appli.setStyleSheet(qdarkstyle.load_stylesheet(qt_api='pyqt6'))
    e = NEWCAM(motRSAI=False)
    # e.show()
    # appli.exec()       
