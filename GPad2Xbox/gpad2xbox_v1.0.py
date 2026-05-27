# ZHSTORE TECH-LAB: GPAD2XBOX v1.0 (PRO)
# ZHSTORE_SECURE_AUTH_KEY_2026
import os, struct, time, threading, fcntl, sys, json

# Deteksi Arsitektur (32-bit / 64-bit)
IS_64BIT = sys.maxsize > 2**32
EV_FMT = 'llHHi' if IS_64BIT else 'IIHHi'
EV_SIZE = 24 if IS_64BIT else 16

CONFIG_PATH = '/data/adb/gpad2xbox/config.json'
UINPUT_PATH = '/dev/uinput'

# Kode Standar Xbox 360 untuk Android
# Buttons
XBOX_BTNS = {
    'BTN_A': 304, 'BTN_B': 305, 'BTN_X': 307, 'BTN_Y': 308,
    'BTN_LB': 310, 'BTN_RB': 311, 'BTN_SELECT': 314, 'BTN_START': 315,
    'BTN_L3': 317, 'BTN_R3': 318, 'BTN_MODE': 316
}
# Axes
XBOX_AXES = {
    'AXIS_SCROLL_X': 0x00, 'AXIS_SCROLL_Y': 0x01, # Analog Kiri
    'AXIS_X': 0x02, 'AXIS_Y': 0x05,               # Analog Kanan
    'AXIS_LT': 0x0a, 'AXIS_RT': 0x09,             # Triggers (GAS/BRAKE)
    'AXIS_HAT_X': 0x10, 'AXIS_HAT_Y': 0x11        # D-Pad
}

# Kernel Constants
EV_SYN, EV_KEY, EV_ABS = 0x00, 0x01, 0x03
UI_SET_EVBIT, UI_SET_KEYBIT, UI_SET_ABSBIT = 0x40045564, 0x40045565, 0x40045567
UI_DEV_CREATE, EVIOCGRAB = 0x5501, 0x40044590
BUS_USB = 0x03

class VirtualXbox:
    def __init__(self):
        path = UINPUT_PATH if os.path.exists(UINPUT_PATH) else "/dev/input/uinput"
        self.fd = os.open(path, os.O_WRONLY | os.O_NONBLOCK)
        
        # Aktifkan fitur Tombol & Analog
        fcntl.ioctl(self.fd, UI_SET_EVBIT, EV_KEY)
        fcntl.ioctl(self.fd, UI_SET_EVBIT, EV_ABS)
        
        # Daftarkan semua tombol Xbox
        for code in XBOX_BTNS.values():
            fcntl.ioctl(self.fd, UI_SET_KEYBIT, code)
            
        # Daftarkan semua sumbu Xbox (Penting: Harus 1116 bytes struct)
        for code in XBOX_AXES.values():
            fcntl.ioctl(self.fd, UI_SET_ABSBIT, code)
            
        # KTP Resmi Microsoft Xbox 360
        # VID: 045e, PID: 028e
        u_dev = struct.pack('80sHHHHi' + 'i'*256, 
                           b'Microsoft X-Box 360 pad', 
                           BUS_USB, 0x045e, 0x028e, 1, 0, *([0]*256))
        os.write(self.fd, u_dev)
        fcntl.ioctl(self.fd, UI_DEV_CREATE)

    def emit(self, type, code, val):
        os.write(self.fd, struct.pack(EV_FMT, 0, 0, type, code, val))
    def syn(self): self.emit(0, 0, 0)

def get_gamepad_info():
    keywords = ["X3", "Nintendo", "Xbox", "Gamepad", "Controller", "Joystick", "DualShock", "Sony", "Wireless"]
    for i in range(20):
        sys_path = f"/sys/class/input/event{i}/device"
        if os.path.exists(sys_path + "/name"):
            try:
                with open(sys_path + "/name", 'r') as f: name = f.read().strip()
                if any(kw.lower() in name.lower() for kw in keywords):
                    # Hindari mendeteksi diri sendiri (Virtual Device)
                    if "GPad2Xbox" in name or "X-Box 360 pad" in name: continue
                    with open(sys_path + "/id/vendor", 'r') as f: vid = f.read().strip()
                    with open(sys_path + "/id/product", 'r') as f: pid = f.read().strip()
                    return f"/dev/input/event{i}", f"{vid}:{pid}"
            except: continue
    return None, None

def load_config(vid_pid):
    try:
        with open(CONFIG_PATH, 'r') as f: db = json.load(f)
        return db.get(vid_pid, db.get('default'))
    except: return None

def main():
    print("--- GPad2Xbox Engine v1.0 ---")
    vxbox = VirtualXbox()
    current_device = None; cfg = None

    while True:
        new_path, vid_pid = get_gamepad_info()
        if not new_path:
            current_device = None; time.sleep(2); continue
        
        if new_path != current_device:
            current_device = new_path
            cfg = load_config(vid_pid)
            if not cfg: 
                print(f"[!] {vid_pid} not in config! Please use GPad2Mouse Mapper first."); continue
            print(f"[+] Emulating {cfg['name']} as Xbox 360...")

        try:
            with open(current_device, 'rb') as f:
                # Curi stik asli agar tidak double input
                try: fcntl.ioctl(f.fileno(), EVIOCGRAB, 1)
                except: pass
                
                while True:
                    data = f.read(EV_SIZE)
                    if not data: break
                    _, _, type, code, value = struct.unpack(EV_FMT, data)

                    if type == EV_KEY:
                        # Terjemahkan tombol fisik ke Xbox Button
                        # Kita cari key mana di config yang cocok dengan 'code' ini
                        for key_name, physical_code in cfg.items():
                            if physical_code == code and key_name in XBOX_BTNS:
                                vxbox.emit(EV_KEY, XBOX_BTNS[key_name], value)
                        # Handle RT/LT jika dia tombol digital (X3 mode)
                        if code == cfg.get('AXIS_RT'): vxbox.emit(EV_ABS, XBOX_AXES['ABS_RT'], 255 if value else 0)
                        if code == cfg.get('AXIS_LT'): vxbox.emit(EV_ABS, XBOX_AXES['ABS_LT'], 255 if value else 0)
                        vxbox.syn()

                    elif type == EV_ABS:
                        # Terjemahkan Analog/D-Pad
                        for axis_name, physical_code in cfg.items():
                            if physical_code == code and axis_name in XBOX_AXES:
                                # Normalisasi CENTER hanya untuk Analog Stick (Bukan D-Pad/Trigger)
                                center = cfg.get('CENTER', 32768)
                                if axis_name in ['AXIS_X', 'AXIS_Y', 'AXIS_SCROLL_X', 'AXIS_SCROLL_Y']:
                                    val = value - center
                                else:
                                    val = value
                                vxbox.emit(EV_ABS, XBOX_AXES[axis_name], val)
                        vxbox.syn()
        except: current_device = None; time.sleep(1)

if __name__ == "__main__":
    main()