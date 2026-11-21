"""Camera for the profile picture (uses OpenCV). Any other class with open/read/release can replace it."""
from PIL import Image

from services import AppError


class OpenCVCamera:
    def __init__(self, index=0):
        self.index, self.cap = index, None

    def open(self):
        try:
            import cv2
        except ImportError:
            raise AppError("msg_no_cv2")
        self.cv2 = cv2
        for backend in (getattr(cv2, "CAP_DSHOW", 0), 0):          # DirectShow opens faster on Windows
            cap = cv2.VideoCapture(self.index, backend) if backend else cv2.VideoCapture(self.index)
            if cap is not None and cap.isOpened():
                self.cap = cap
                return
            if cap is not None:
                cap.release()
        raise AppError("msg_no_camera")

    def read(self):
        """Next picture as a PIL image (mirrored like a mirror), or None."""
        if self.cap is None:
            return None
        ok, frame = self.cap.read()
        if not ok:
            return None
        frame = self.cv2.cvtColor(frame, self.cv2.COLOR_BGR2RGB)
        return Image.fromarray(frame).transpose(Image.FLIP_LEFT_RIGHT)

    def release(self):
        if self.cap is not None:
            self.cap.release()
            self.cap = None
