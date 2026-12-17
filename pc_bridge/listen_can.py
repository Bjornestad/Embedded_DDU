import can
import usb_backend

usb_backend.ensure_libusb()          # same libusb fix the bridge uses
bus = can.Bus(interface="gs_usb", channel=0, bitrate=500000)
print("Listening on the RH02 for 30 s ...")
while True:
    msg = bus.recv(timeout=30)
    if msg is None:
        print("Nothing received.")
        break
    print(msg)
bus.shutdown()