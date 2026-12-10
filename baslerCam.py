# -*- coding: utf-8 -*-
'''
Created on Mon Mar 30 10:23:01 2020
BASLER class : class to control basler camera
        
        Parameters
        ----------
        cam : TYPE, optional
            DESCRIPTION. 
                cam='None' : Choose a camera in a list
                cam='camDefault : the first camera is chossen
                cam='cam1'"' : Take the camId in the confCamera.ini file
            The default is 'camDefault'.
        conf : TYPE, optional
            DESCRIPTION.a QtCore.QSettings  objet : 
                conf=QtCore.QSettings('file.ini', QtCore.QSettings.Format.IniFormat)
                where file is the ini file where camera paremetesr are saved
            The default is None.
        

@author: Julien Gautier (LOA)
'''
try :
    from PyQt6.QtWidgets import QInputDialog
    from PyQt6 import QtCore
    
    from PyQt6.QtCore import QMutex
    from PyQt6.QtCore import pyqtSlot
except ImportError:
    print('error import PyQt6 ')
    

import time
import numpy as np
from pypylon import pylon
from pypylon import genicam
try :
    from pypylon import pylon # pip install pypylon: https://github.com/basler/pypylon

    tlFactory = pylon.TlFactory.GetInstance()
    devices = tlFactory.EnumerateDevices()
    
    cameras = pylon.InstantCameraArray(min(len(devices), 20))
    
except Exception as e:
    print('pypylon is not installed:', e)

def camAvailable() :
    '''list of camera avialable
    '''
    items=()
    for i, cam in enumerate(cameras):
        cam.Attach(tlFactory.CreateDevice(devices[i]))
        items=items+(str(cam.GetDeviceInfo().GetFriendlyName()),)
    return items
    
def getCamID (index):
    '''get serial number
    '''
    id=cameras[index].GetDeviceInfo().GetSerialNumber()
    return(id)
    

class BASLER (QtCore.QThread):
    
    newData = QtCore.pyqtSignal(object) # signal emited when receive image 
    endAcq = QtCore.pyqtSignal(bool)
    signalRunning = QtCore.pyqtSignal(bool)

    def __init__(self,cam='camDefault',**kwds):
        
        super(BASLER,self).__init__()
        
        self.nbcam = cam
        self.itrig = 'off'
        
        if "conf"  in kwds :
            self.conf = kwds["conf"]
        else :
            
            self.conf = QtCore.QSettings('confCamera.ini', QtCore.QSettings.Format.IniFormat)
        
            
        if "multi"in kwds :
            self.multi = kwds["multi"]
        else:
            self.multi = False   
            
        self.camParameter =  dict()
        self.camIsRunning = False
        self.nbShot = 1
        self.isConnected = False
        
    
   
    def openMenuCam(self):
        '''create a message box to choose a camera
        '''
        
        items=()
        for i, cam in enumerate(cameras):
            cam.Attach(tlFactory.CreateDevice(devices[i]))
            items=items+(str(cam.GetDeviceInfo().GetFriendlyName()),)
           
        item, ok = QInputDialog.getItem(self, "Select Basler camera","List of avaible camera", items, 0, False,flags=QtCore.Qt.WindowType.WindowStaysOnTopHint)
            
        if ok and item:
            items = list(items)
            index = items.index(item)
            self.id = cameras[index].GetDeviceInfo().GetSerialNumber()
            for i in devices:
                if i.GetSerialNumber() == self.id:
                    camConnected = i
            self.cam0 = pylon.InstantCamera(tlFactory.CreateDevice(camConnected))
            self.ccdName = self.cam0.GetDeviceInfo().GetFriendlyName()
            self.isConnected = True
            self.nbcam = 'camDefault'
        else:
            self.isConnected = False
            self.nbcam = 'camDefault'
        
        if self.isConnected is True:
            self.setCamParameter()   
             
            
    def openFirstCam(self):
        '''we take the fisrt one
        '''
        
        self.nbcam = 'camDefault' #
        
        try:
            self.cam0 = pylon.InstantCamera(tlFactory.CreateFirstDevice())
            self.ccdName = 'CamDefault'
            self.isConnected = True
        except Exception as e:
            print('openFirstCam error:', e)
            self.isConnected = False
            self.ccdName = 'no camera'
        
        if self.isConnected is True:
            self.setCamParameter()       
            
    def openCamByID(self,camID=0): 
        '''connect to a serial number
        '''
 
        self.camID = camID
        
        for i in devices:
            
            
            if i.GetSerialNumber() == self.camID:
                camConnected = i
                self.cam0 = pylon.InstantCamera(tlFactory.CreateDevice(camConnected))
                self.isConnected = True
                break
            else: 
                self.isConnected = False
             
        if self.isConnected is True:
            self.setCamParameter()          
            
    def setCamParameter(self): 
        """Set initial parameters
        """
        self.camLanguage = dict()       
        self.cam0.Open()
        self.camID = self.cam0.GetDeviceInfo().GetSerialNumber()
        print(' connected@IP: ',self.cam0.GetDeviceInfo().GetIpAddress() )
        
        self.model = self.cam0.DeviceModelName.GetValue()
        print('model',self.model)
        # Recent cameras (ace 2, dart, USB3 ...) use the SFNC 2.x names ExposureTime / Gain,
        # older ace GigE use ExposureTimeAbs / GainRaw : ask the camera which ones it has
        nodemap = self.cam0.GetNodeMap()

        def nodeAvailable(name):
            node = nodemap.GetNode(name)
            return node is not None and genicam.IsAvailable(node)

        self.camLanguage['exposure'] = 'ExposureTime' if nodeAvailable('ExposureTime') else 'ExposureTimeAbs'
        self.camLanguage['gain'] = 'Gain' if nodeAvailable('Gain') else 'GainRaw'
        print('parameters', self.camLanguage['exposure'], self.camLanguage['gain'])
    
        self.attExp = getattr(self.cam0,self.camLanguage['exposure'])
        self.attGain = getattr(self.cam0,self.camLanguage['gain'])
        

        self.LineTrigger = str(self.conf.value(self.nbcam+"/LineTrigger")) # for 
        
        self.cam0.TriggerMode.SetValue('Off')
        
        
        #self.cam0.TriggerActivation.SetValue('RisingEdge')
        
        self.cam0.TriggerSource.SetValue(self.LineTrigger )
        self.cam0.ExposureAuto.SetValue('Off')
        
        self.cam0.GainAuto.SetValue('Off')
        
        try:
            if genicam.IsWritable(self.cam0.ShutterMode):
                self.cam0.ShutterMode.SetValue('GlobalResetRelease')
                print('shutter',self.cam0.ShutterMode.GetValue())
        except genicam.GenericException:
            pass  # camera has no ShutterMode node

        self.cam0.Width = self.cam0.Width.Max  # set camera width at maximum
        self.cam0.Height = self.cam0.Height.Max

        self.camParameter["expMax"] = float(self.attExp.GetMax()/1000)
        self.camParameter["expMin"] = float(self.attExp.GetMin()/1000)  #Change minimum and mAximum value from getMin/1000 to Getmin
        
        self.camParameter["gainMax"] = self.attGain.GetMax()
        self.camParameter["gainMin"]= self.attGain.GetMin()
        try:  # bit depth from the pixel format (Mono8, Mono10, Mono12 ...) for the saturation indicator
            digits = ''.join(c for c in str(self.cam0.PixelFormat.GetValue()) if c.isdigit())
            self.camParameter["bitDepth"] = int(digits) if digits else 8
        except Exception:
            pass
        #if exposure time save in the ini file is not in the range we put the minimum
        
        if self.camParameter["expMin"] <=float(self.conf.value(self.nbcam+"/shutter"))<=self.camParameter["expMax"]:
            self.attExp.SetValue(float(self.conf.value(self.nbcam+"/shutter"))*1000)
        else:
            self.attExp.SetValue(self.camParameter["expMin"]*1000)
        
        self.camParameter["exposureTime"]=int(self.attExp.GetValue())/1000
        
        if self.camParameter["gainMin"] <=int(self.conf.value(self.nbcam+"/gain"))<=self.camParameter["gainMax"]:
            self.attGain.SetValue(int(self.conf.value(self.nbcam+"/gain")))
        else:
            print('gain error: gain set to minimum value')
            self.attGain.SetValue(int(self.camParameter["gainMin"]))
        
        self.camParameter["gain"] = self.attGain.GetValue()
        
        self.camParameter["trigger"] = self.cam0.TriggerMode.GetValue()
        
        self.threadRunAcq = ThreadRunAcq(self)
        
        if self.multi == True:
            self.threadRunAcq.newDataRun.connect(self.newImageReceived,QtCore.Qt.ConnectionType.DirectConnection)
        else:
            self.threadRunAcq.newDataRun.connect(self.newImageReceived)
             
        self.threadOneAcq = ThreadOneAcq(self)
        self.threadOneAcq.newDataRun.connect(self.newImageReceived)
        self.threadOneAcq.newStateCam.connect(self.stateCam)
             
    def setExposure(self,sh):
        ''' set exposure time in ms
        '''
        self.attExp.SetValue(float (sh*1000))# in balser ccd exposure time is microsecond  # Changed the value from sh*1000 to sh
        self.camParameter["exposureTime"]=float(self.attExp.GetValue()/1000)
        print("exposure time is set to",float(self.attExp.GetValue()),' micro s')
        
    def setGain(self,g):
        ''' set gain 
        '''
        self.attGain.SetValue(int(g)) # 
        print("Gain is set to",self.attGain.GetValue())   
        self.camParameter["gain"]=self.attGain.GetValue()
    
    def softTrigger(self):
        '''to have a sofware trigger
        '''
        print('trig soft')
        self.cam0.ExecuteSoftwareTrigger()

    def setTrigger(self,trig='off'):
        '''set trigger mode on/off
        '''
        if trig == 'on':
            self.cam0.TriggerMode.SetValue('On')
            self.itrig = 'on'
        else:
            self.cam0.TriggerMode.SetValue('Off')
            
            self.itrig = 'off'
        self.camParameter["trigger"]=self.cam0.TriggerMode.GetValue()
        
    def startAcq(self):
        '''Acquistion in live mode
        '''
        self.camIsRunning = True
        self.threadRunAcq.newRun() # to set stopRunAcq=False
        self.threadRunAcq.start()
    
    def startOneAcq(self,nbShot):
        '''Acquisition of a number (nbShot) of image 
        '''
        self.nbShot = nbShot 
        self.camIsRunning = True
        self.threadOneAcq.newRun() # to set stopRunAcq=False
        self.threadOneAcq.start()
        
    def stopAcq(self):
        self.threadRunAcq.stopThreadRunAcq()
        self.threadOneAcq.stopThreadOneAcq()
        self.camIsRunning = False  
    
    def newImageReceived(self,data):
        '''Emit the data when receive a data from the thread threadRunAcq threadOneAcq
        '''
        self.data = data
        self.newData.emit(self.data)
        
    def stateCam(self,state):
        '''state of camera : True is running False : is stopped
        '''
        self.camIsRunning = state
        
    def endAcquisition(self):
        self.endAcq.emit(True)
        
    def closeCamera(self):
        print('close basler')
        self.cam0.Close()
        
        
class ThreadRunAcq(QtCore.QThread):
    '''Second thread for controling continus acquisition independtly
    '''
    newDataRun = QtCore.pyqtSignal(object)
    
    def __init__(self, parent):
        
        super(ThreadRunAcq,self).__init__(parent)
        self.parent = parent
        self.cam0 = parent.cam0
        self.stopRunAcq = False
        self.itrig = parent.itrig
        self.LineTrigger = parent.LineTrigger
        self.converter = pylon.ImageFormatConverter()
        
    def newRun(self):
        self.stopRunAcq = False

    def run(self):
        
        while self.stopRunAcq is not True :
            try :
                data = self.cam0.GrabOne(20000000)
            except genicam.GenericException as e:
                print('GrabOne error:', e)
                self.cam0.StopGrabbing()
                data = self.cam0.GrabOne(20000000)
            
            data = data.GetArray()#, dtype=np.double)
            data.squeeze()
            self.data=np.rot90(data,1)
            
            if np.max(self.data)>0: # send data if not zero 
                
                if self.stopRunAcq is True:
                    break
                else :
                    self.newDataRun.emit(self.data)
    
    def stopThreadRunAcq(self):
        
        self.stopRunAcq = True
        
        try :
            self.cam0.ExecuteSoftwareTrigger()
        except genicam.GenericException:
            pass  # no software trigger pending (e.g. hardware trigger mode)
        
    def closeCamera(self):
        self.cam0.Close()
        
        
class ThreadOneAcq(QtCore.QThread):
    '''Second thread for controling one or anumber of  acquisition independtly
    '''
    newDataRun = QtCore.pyqtSignal(object)
    newStateCam = QtCore.pyqtSignal(bool) # signal to emit the state (running or not) of the camera
    
    def __init__(self, parent):
        
        super(ThreadOneAcq,self).__init__()
        self.parent = parent
        self.cam0 = parent.cam0
        self.stopRunAcq = False
        self.itrig = parent.itrig
        self.LineTrigger = parent.LineTrigger
        self.converter = pylon.ImageFormatConverter()

    def newRun(self):
        self.stopRunAcq = False
        
    def run(self):
        self.newStateCam.emit(True)
        
        for i in range (self.parent.nbShot):
            if self.stopRunAcq is not True :
                data = self.cam0.GrabOne(200000)
                data = self.converter.Convert(data)
                data = data.GetArray()#, dtype=np.double)
                data.squeeze()
            
                self.data = np.rot90(data,1)
                
                if i<self.parent.nbShot-1:
                    self.newStateCam.emit(True)
                else:
                    self.newStateCam.emit(False)
                    time.sleep(0.1)
                    
                if np.max(self.data)>0 : 
                    self.newDataRun.emit(self.data)
                    
            else:
                break
            
        self.newStateCam.emit(False)
       
    def stopThreadOneAcq(self):
        
        self.stopRunAcq = True
        
        try :
            self.cam0.ExecuteSoftwareTrigger()
        except genicam.GenericException:
            pass  # no software trigger pending (e.g. hardware trigger mode)      
        
        
if __name__ == "__main__":       
    
    
    e = BASLER(cam='cam1')
                 
        
        
        
        