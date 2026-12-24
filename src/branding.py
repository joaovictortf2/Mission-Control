"""Mission Control's own icon and Windows application identity."""
import base64
import ctypes
import os
import pathlib
import re
import sys
import uuid

ROOT = pathlib.Path(__file__).resolve().parent
PNG = ROOT / 'mission-control-icon.png'
ICO = ROOT / 'mission-control.ico'
PREVIEW = False  # The isolated preview packager changes this constant in its copy.
MSI_MANAGED = bool(getattr(sys, 'frozen', False)) and sys.platform == 'win32' and not PREVIEW

# Optional cloud used by the "Entrar" button. Public address only; operators may use their own.
CLOUD_ORIGIN = 'https://mission-control.joaovictortf2-eb4.workers.dev'


def app_version(root=ROOT, *, managed=MSI_MANAGED):
    """build_msi.py records the version of each package; the BAT line keeps its own."""
    if not managed:
        return '1.10.2'
    version = (pathlib.Path(root) / 'app-version.txt').read_text(encoding='ascii').strip()
    if not re.fullmatch(r'\d{1,3}\.\d{1,3}\.\d{1,5}', version):
        raise RuntimeError('Versao da instalacao invalida. Repare o Mission Control.')
    return version


VERSION = app_version()
APP_ID = 'MissionControl.Preview' if PREVIEW else 'MissionControl.Desktop'


def data_directory(app_root=ROOT, *, managed=MSI_MANAGED, localappdata=None):
    """Legacy/preview stays in place; standalone Windows data is never in App/.

    Deliberately does not migrate or open existing databases automatically.
    """
    if not managed:
        return pathlib.Path(app_root)
    base = pathlib.Path(localappdata or os.environ.get('LOCALAPPDATA', ''))
    if not base.is_absolute():
        raise RuntimeError('LOCALAPPDATA indisponivel; nao foi possivel definir a pasta de dados.')
    root = base / 'MissionControl'
    data = root / 'Data'
    for path in (root, data):
        if path.is_symlink() or (path.exists() and (not path.is_dir() or getattr(path.lstat(), 'st_file_attributes', 0) & 0x400)):
            raise RuntimeError('O diretorio de dados nao pode ser um link ou ponto de reanalise.')
    return data


DATA_ROOT = data_directory()


def ensure_data_directory():
    if MSI_MANAGED:
        # Revalidate before creating. Existing BAT data is untouched.
        root = data_directory(managed=True)
        if root != DATA_ROOT:
            raise RuntimeError('O diretorio de dados foi alterado.')
        root.mkdir(parents=True, exist_ok=True)
    return DATA_ROOT


def dashboard_html():
    html = (ROOT / 'dashboard.html').read_text(encoding='utf-8')
    if MSI_MANAGED:
        html = html.replace('const MSI_INSTALL=false;', 'const MSI_INSTALL=true;').replace("version:'1.10.2'", f"version:'{VERSION}'")
    if not PNG.is_file():
        return html.replace('<!-- MC_ICON -->', '')
    data = PNG.read_bytes()
    if not data.startswith(b'\x89PNG\r\n\x1a\n'):
        return html.replace('<!-- MC_ICON -->', '')
    uri = 'data:image/png;base64,' + base64.b64encode(data).decode('ascii')
    # Inline the icon so both loopback windows and MCP Apps need no extra request.
    style = '<link rel="icon" type="image/png" href="'+uri+'"><style>.logo{background:transparent!important;border:0!important;box-shadow:none!important;color:transparent!important;background-image:url('+uri+')!important;background-position:center!important;background-size:contain!important;background-repeat:no-repeat!important}</style>'
    return html.replace('<!-- MC_ICON -->', style)


def set_process_app_id():
    if sys.platform != 'win32':
        return False
    try:
        fn = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID
        fn.argtypes = [ctypes.c_wchar_p]
        fn.restype = ctypes.c_long
        return fn(APP_ID) == 0
    except (OSError, AttributeError):
        return False


def configure_native_window(window):
    """Windows pywebview 5.3+ fallback for older releases without icon support."""
    if sys.platform != 'win32' or not ICO.is_file():
        return
    try:
        from System.Drawing import Icon
        native = window.native
        if native is not None:
            native.Icon = Icon(str(ICO))
            native.ShowIcon = True
    except Exception:
        pass


def set_shortcut_app_id(path):
    """Associate a .lnk with the same AppUserModelID as the native window."""
    if sys.platform != 'win32' or not pathlib.Path(path).is_file():
        return False
    # IShellLink supports IPersistFile and IPropertyStore. Keep the icon and
    # target written by WScript.Shell, adding only System.AppUserModel.ID.
    class GUID(ctypes.Structure):
        _fields_=[('bytes',ctypes.c_ubyte*16)]
        @classmethod
        def of(cls,value):return cls((ctypes.c_ubyte*16).from_buffer_copy(uuid.UUID(value).bytes_le))
    class PROPERTYKEY(ctypes.Structure):
        _fields_=[('fmtid',GUID),('pid',ctypes.c_uint32)]
    class PROPVARIANT(ctypes.Structure):
        _fields_=[('vt',ctypes.c_ushort),('reserved',ctypes.c_ushort*3),('pwszVal',ctypes.c_void_p),('padding',ctypes.c_void_p)]
    ptr=ctypes.c_void_p; hr=ctypes.c_long
    ole=ctypes.windll.ole32
    def checked(value):
        if value<0:raise OSError(f'COM HRESULT 0x{value & 0xffffffff:08x}')
    def call(obj,index,restype,*types):
        vtable=ctypes.cast(obj,ctypes.POINTER(ctypes.POINTER(ptr))).contents
        return ctypes.WINFUNCTYPE(restype,ptr,*types)(vtable[index])
    persist=ptr();store=ptr();variant=PROPVARIANT();initialized=False;variant_ready=False
    try:
        ole.CoInitializeEx.argtypes=[ptr,ctypes.c_uint32];ole.CoInitializeEx.restype=hr
        result=ole.CoInitializeEx(None,2)
        if result not in (0,1,-2147417850):checked(result)
        initialized=result in (0,1)
        clsid=GUID.of('00021401-0000-0000-C000-000000000046')
        iid=GUID.of('0000010b-0000-0000-C000-000000000046')
        ole.CoCreateInstance.argtypes=[ctypes.POINTER(GUID),ptr,ctypes.c_uint32,ctypes.POINTER(GUID),ctypes.POINTER(ptr)];ole.CoCreateInstance.restype=hr
        checked(ole.CoCreateInstance(ctypes.byref(clsid),None,1,ctypes.byref(iid),ctypes.byref(persist)))
        checked(call(persist,5,hr,ctypes.c_wchar_p,ctypes.c_uint32)(persist,str(pathlib.Path(path).resolve()),2))
        iid_store=GUID.of('886d8eeb-8cf2-4446-8d02-cdba1dbdcf99')
        checked(call(persist,0,hr,ctypes.POINTER(GUID),ctypes.POINTER(ptr))(persist,ctypes.byref(iid_store),ctypes.byref(store)))
        key=PROPERTYKEY(GUID.of('9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3'),5)
        string=ctypes.create_unicode_buffer(APP_ID)
        ole.CoTaskMemAlloc.argtypes=[ctypes.c_size_t];ole.CoTaskMemAlloc.restype=ptr
        memory=ole.CoTaskMemAlloc(ctypes.sizeof(string))
        if not memory:raise OSError('Cannot allocate COM string')
        ctypes.memmove(memory,string,ctypes.sizeof(string));variant.vt=31;variant.pwszVal=memory;variant_ready=True
        checked(call(store,6,hr,ctypes.POINTER(PROPERTYKEY),ctypes.POINTER(PROPVARIANT))(store,ctypes.byref(key),ctypes.byref(variant)))
        checked(call(store,7,hr)(store))
        checked(call(persist,6,hr,ctypes.c_wchar_p,ctypes.c_int)(persist,str(pathlib.Path(path).resolve()),1))
        return True
    except (OSError,AttributeError,ValueError):
        return False
    finally:
        if variant_ready:
            ole.PropVariantClear.argtypes=[ctypes.POINTER(PROPVARIANT)];ole.PropVariantClear(ctypes.byref(variant))
        if store:call(store,2,ctypes.c_ulong)(store)
        if persist:call(persist,2,ctypes.c_ulong)(persist)
        if initialized:ole.CoUninitialize()
