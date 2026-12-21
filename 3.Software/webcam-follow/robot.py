"""Thin ctypes binding to ElectronBotSDK-LowLevel.dll (AHK build).

Wraps the C-ABI exports (AHK_*) so the robot can be driven from Python with
no C++ compilation. The DLLs are x64: use a 64-bit Python.

Every Sync() sends one 240x240 RGB frame for the display plus the 6 joint
set-points (they ride in the frame's 32-byte tail). The SDK keeps two
frame buffers and swaps them at every Sync(), so the face and the joints
are set again before every Sync(): a face set only once would show in
every other frame, alternating with black.

Sync() returns at once and sends from a thread; the next Sync() and
Disconnect() wait for it. close() disconnects before it frees the SDK
object: freeing it with a send still running ends the process.

Raw joint order (from the SDK): j1=head, j2=left-arm-open, j3=right-arm-lift,
j4=right-arm-open, j5=left-arm-lift, j6=body-yaw.
Limits (deg): head +/-15, body +/-90, arm-open +/-30, arm-lift +/-180.
"""
import ctypes
import os

import cv2
import numpy as np

FACE_SIZE = 240


class Robot:
    def __init__(self, dll_dir: str, dll_name: str = "ElectronBotSDK-LowLevel.dll"):
        dll_dir = os.path.abspath(dll_dir)
        if not os.path.isdir(dll_dir):
            raise FileNotFoundError(f"DLL dir not found: {dll_dir}")
        if hasattr(os, "add_dll_directory"):
            # Windows: let the loader find the sibling DLLs (USBInterface/OpenCV/libusb).
            self._dll_dir = os.add_dll_directory(dll_dir)
        self.lib = ctypes.CDLL(os.path.join(dll_dir, dll_name))

        lib = self.lib
        lib.AHK_New.argtypes = []
        lib.AHK_New.restype = ctypes.c_void_p
        lib.AHK_Delete.argtypes = [ctypes.c_void_p]
        lib.AHK_Delete.restype = None
        lib.AHK_Connect.argtypes = [ctypes.c_void_p]
        lib.AHK_Connect.restype = ctypes.c_bool
        lib.AHK_Disconnect.argtypes = [ctypes.c_void_p]
        lib.AHK_Disconnect.restype = ctypes.c_bool
        lib.AHK_Sync.argtypes = [ctypes.c_void_p]
        lib.AHK_Sync.restype = ctypes.c_bool
        lib.AHK_SetImageSrc_MatData.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        lib.AHK_SetImageSrc_MatData.restype = None
        lib.AHK_SetJointAngles.argtypes = (
            [ctypes.c_void_p] + [ctypes.c_float] * 6 + [ctypes.c_bool]
        )
        lib.AHK_SetJointAngles.restype = None
        lib.AHK_GetJointAngles.argtypes = [
            ctypes.c_void_p, ctypes.POINTER(ctypes.c_float)
        ]
        lib.AHK_GetJointAngles.restype = None
        self.p = lib.AHK_New()

    def connect(self) -> bool:
        return bool(self.lib.AHK_Connect(self.p))

    def disconnect(self) -> None:
        """Wait for the last frame to go out, then close the USB device."""
        self.lib.AHK_Disconnect(self.p)

    def close(self) -> None:
        """Disconnect and free the SDK object. The Robot is unusable after."""
        if self.p:
            self.lib.AHK_Disconnect(self.p)
            self.lib.AHK_Delete(self.p)
            self.p = None

    def set_face(self, image) -> None:
        """Queue the image for the display: BGR, as OpenCV gives it; resized
        to 240x240 if needed. Call it before every sync()."""
        if image.shape[:2] != (FACE_SIZE, FACE_SIZE):
            image = cv2.resize(image, (FACE_SIZE, FACE_SIZE), interpolation=cv2.INTER_AREA)
        rgb = np.ascontiguousarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB), dtype=np.uint8)
        # The SDK copies the 240*240*3 bytes before it returns.
        self.lib.AHK_SetImageSrc_MatData(self.p, rgb.ctypes.data_as(ctypes.c_void_p))

    def set_pose(self, head: float = 0.0, body: float = 0.0,
                 enable: bool = True) -> None:
        """Queue joint set-points. Only head (j1) and body-yaw (j6) are used."""
        self.lib.AHK_SetJointAngles(self.p, float(head), 0.0, 0.0, 0.0, 0.0,
                                    float(body), enable)

    def sync(self) -> bool:
        """Upload the queued frame + joints to the robot."""
        return bool(self.lib.AHK_Sync(self.p))

    def get_joints(self) -> list:
        """Return the 6 measured joint angles (reflects the last Sync)."""
        buf = (ctypes.c_float * 6)()
        self.lib.AHK_GetJointAngles(self.p, buf)
        return list(buf)
