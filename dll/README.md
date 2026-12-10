# The Imaging Source cameras (Windows)

DLLs of IC Imaging Control used by `ImgSourceCamCallBack.py` (and `ImgSourceCam2.py`)
through `from dll import tisgrabber`.

| File | Content |
| --- | --- |
| tisgrabber.py | Python wrapper (ctypes) around tisgrabber.dll |
| tisgrabber_x64.dll | 64 bit tisgrabber, loads TIS_UDSHL11_x64.dll |
| TIS_UDSHL11_x64.dll | 64 bit IC Imaging Control 3.x |
| tisgrabber.dll | 32 bit tisgrabber (32 bit Python only), loads TIS_UDSHL11.dll |
| TIS_UDSHL11.dll | 32 bit IC Imaging Control 3.x |

tisgrabber.py chooses the 32 or 64 bit DLL automatically.

The motor DLLs (RSAI PilMotTango / OpenModbus, SmarAct MCSControl, Thorlabs APT ...)
are no longer here: the camera scans use the motor server (zmq_client_RSAI),
and the motor drivers are in the motors project (motors/DLL).
