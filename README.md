# camera

Data acquisition with different types of cameras, displayed with the
[visu](https://github.com/julienGautier77/visu) module (PyQt6 + pyqtgraph).
Works on Linux and Windows (Python 3.12 or 3.14, loaenv or Miniforge).

![captureTot](https://user-images.githubusercontent.com/29065484/82903692-9cd3ed00-9f61-11ea-98ff-865e0a1cf0ac.png)

## Cameras

| Camera | Manufacturer software (check the camera is seen here first) | Python module |
|---|---|---|
| Allied Vision | **Vimba X** (Vimba X Viewer, Force IP, Driver Installer) | `pip install vmbpy` ([VmbPy](https://github.com/alliedvision/VmbPy), or the wheel shipped with Vimba X). The old Vimba 2.5 + VimbaPython is still used as a fallback. |
| Basler | **pylon** (pylon Viewer, pylon IP Configurator) | `pip install pypylon` ([pypylon](https://github.com/basler/pypylon)) |
| IDS | **IDS Software Suite** (uEye Cockpit, IDS Camera Manager) | `pip install pyueye` |
| The Imaging Source | IC Imaging Control (Windows only) | nothing: the DLLs are in the `dll` folder |
| Pixelink | Pixelink Capture | `pip install pixelinkWrapper` ([wrapper](https://github.com/pixelink-support/pixelinkPythonWrapper)) |
| Simulated | none | `dummy` (random noise) and `dummyGauss` (gaussian spot), to test without a camera |

GigE cameras must be in the same subnet as the network card of the PC
(ex : network card 10.0.2.1 / 255.255.255.0 -> camera 10.0.2.x).

## Requirements
* Python 3.12 or 3.14
* numpy, scipy
* PyQt6
* pyqtgraph : `pip install pyqtgraph`
* qdarkstyle : `pip install qdarkstyle`
* pyzmq (motor server) : `pip install pyzmq`
* visu : `pip install git+https://github.com/julienGautier77/visu`
* the Python module of your camera (see the table above)

## Configuration files
* `confCamera.ini` : settings of the cameras of this PC (type, ID, exposure,
  calibration, motors...). It is **not in git** : it is created from
  `confCamera-SOURCE.ini` at the first start. Never commit it.
* `confServer.ini` : address of the RSAI motor server (`[MAIN] server_host`, `serverPort`).

## Add a new camera : createNewCam.py
Run `createNewCam.py` :
1. choose the camera in the list of the connected cameras. If no camera is
   connected, two simulated cameras are offered. The **Help** button explains
   what to check if a camera is missing (pylon Viewer / pylon IP Configurator,
   Vimba X, IDS Camera Manager);
2. give it a name;
3. choose the type of program :
   * **Camera only**
   * **Camera for focal spot** : 3 motors, calibration and best focus (`CamFocusCalib.py`)
   * **Camera with one motor** : scan (`CamMoteurScan.py`)

A `<name>.py` launcher is written in this folder and a shortcut is created on
the desktop (`.desktop` on Linux, `.lnk` on Windows). The camera is added to
`confCamera.ini`.

On a new PC, `raccCreateNewCameraLinux.py` (Linux) or `shortCutCreateNewCam.py`
(Windows) put a shortcut to createNewCam on the desktop.

## Programs
* `camera.py` : class `CAMERA`, the camera window (used by all the others).
* `CamFocusCalib.py` : class `CAMERAFOCUS`, camera with 3 RSAI motors
  (Cam Lat, Cam Vert, Cam Focus) :
  * Lat/Vert moved with 4 arrows (invert option for each axis), Focus with - / +;
  * **Calibration** : measures the µm/pixel with the Lat and Vert motors, writes
    it in visu (stepX, stepY) and ticks *Scale Factor*;
  * **Best focus** : scan of the Focus motor, spot size (D4σ, FWHM) or peak,
    waist w0, Rayleigh length, divergence and M² (wavelength, default 820 nm),
    then goes to the best focus.
  * `python CamFocusCalib.py "<camera name>"`
* `CamMoteurScan.py` : class `CAMERAONEMOTOR`, camera with one motor window and scan.
* `CamPhaseRetrieval.py` : class `CAMERAPHASE`, camera with one motor and phase
  retrieval of the focal spot from a z scan (`phaseRetrieval.py`).
* `Cams.py`, `3Cams.py` : several cameras in one window.

Scans in this folder do not wait for a trigger : at each position they wait
until the motor has reached its position, then until the images are displayed.

## Motors
Motors are RSAI motors driven through the ZMQ server
([serveurMoteurZMQ](https://github.com/julienGautier77/serveurMoteurZMQ)),
whose address is in `confServer.ini`. To test without hardware :
1. run `python zmq_server_RSAI.py` in serveurMoteurZMQ (dummy mode is used
   automatically when no rack answers);
2. put `server_host=localhost` in `confServer.ini` (put the real address back after);
3. run `simFocusCam.py` : CamFocusCalib with a simulated spot that follows the motors.

## Usage in a script
```python
import sys
import qdarkstyle
from PyQt6.QtWidgets import QApplication
from camera import CAMERA

appli = QApplication(sys.argv)
appli.setStyleSheet(qdarkstyle.load_stylesheet(qt_api='pyqt6'))
e = CAMERA(cam='Foc P1', fft='off', meas='on', affLight=False)  # name in confCamera.ini
e.show()
appli.exec()
```

## Parameters of CAMERA
* `cam` (str) : name of the camera in `confCamera.ini` (section created by
  createNewCam with its type and ID). An unknown name opens the window with "no camera".
* `confFile` (str) : path of the ini file, default `'confCamera.ini'`.
* `**kwds` :
  * `affLight` : `True` shows only a few options (save, open, cross), `False` all of them. Default `True`;
  * `multi` : adds a time sleep to let `QApplication.processEvents()` run;
  * all the keywords of the visu `SEE` class.
