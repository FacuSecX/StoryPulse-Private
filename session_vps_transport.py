# ==========================================
# StoryPulse Private v4.0
# Created by FacuSecX
# https://github.com/FacuSecX/StoryPulse-Private
# ==========================================

"""Transportar mantenimiento de sesiones con la conexión privada configurada.

Las instalaciones normales conservan su usuario. Los servicios con raíz
aislada usan únicamente su componente administrativo protegido.
"""
from __future__ import annotations

import base64
import json
import zlib
from vps_connection import comando_python_remoto


BOOTSTRAP = r'''
import base64,importlib.util,json,os,pwd,re,stat,subprocess,sys,zlib
from pathlib import Path
_sp_options=json.loads(base64.b64decode(OPTIONS))
_sp_base=Path(_sp_options['base'])
_sp_service=_sp_options['service']
if not _sp_base.is_absolute() or '..' in _sp_base.parts or str(_sp_base)=='/' or _sp_base.resolve()!=_sp_base:
    raise RuntimeError('La carpeta remota es inválida.')
if not re.fullmatch(r'[a-zA-Z0-9_.@-]+\.service',_sp_service):
    raise RuntimeError('El servicio remoto es inválido.')
_sp_unit=subprocess.check_output(['/usr/bin/systemctl','show',_sp_service,
    '--property=User,RootDirectory,WorkingDirectory'],text=True)
_sp_settings=dict(line.split('=',1) for line in _sp_unit.splitlines() if '=' in line)
_SP_SERVICE_USER=_sp_settings.get('User')
if (not isinstance(_SP_SERVICE_USER,str) or not re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}',_SP_SERVICE_USER)
    or _SP_SERVICE_USER=='root' or _sp_settings.get('WorkingDirectory')!=str(_sp_base)):
    raise RuntimeError('El servicio no coincide con el proyecto o no usa un usuario sin privilegios.')
_sp_account=pwd.getpwnam(_SP_SERVICE_USER)
_sp_root=_sp_settings.get('RootDirectory','')
if _sp_root and os.geteuid()!=0:
    _sp_child=subprocess.run(['sudo','-n','/usr/bin/python3','-I','-B','-c',_SP_LAUNCHER])
    raise SystemExit(_sp_child.returncode)
os.environ['STORYPULSE_DATA_DIR']=str(_sp_base)
if _sp_root:
    _sp_jail=Path(_sp_root)
    if not _sp_jail.is_absolute() or _sp_jail.resolve()!=_sp_jail or '..' in _sp_jail.parts:
        raise RuntimeError('La raíz aislada del servicio es inválida.')
    _sp_app=_sp_jail.parent/'app'
    for _sp_path in [_sp_app.parent,_sp_app,_sp_app/'session_permissions.py']:
        _sp_info=_sp_path.lstat()
        if stat.S_ISLNK(_sp_info.st_mode) or _sp_info.st_uid!=0 or _sp_info.st_mode&0o022:
            raise RuntimeError('El componente administrativo no tiene permisos seguros.')
    os.environ['STORYPULSE_ISOLATED']='1'
    sys.path.insert(0,str(_sp_app))
    _sp_vendor=_sp_app.parent/'backup-app'/'vendor'
    if _sp_vendor.is_dir():
        _sp_info=_sp_vendor.lstat()
        if _sp_info.st_uid!=0 or _sp_info.st_mode&0o022 or _sp_vendor.is_symlink():
            raise RuntimeError('Las dependencias administrativas no tienen permisos seguros.')
        sys.path.insert(1,str(_sp_vendor))
    _SP_CODE_DIR=str(_sp_app)
    def _sp_permisos_sesiones():
        spec=importlib.util.spec_from_file_location('_sp_permissions',_sp_app/'session_permissions.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        module.reconcile(_sp_base,_sp_account.pw_uid)
else:
    if os.geteuid() not in (0,_sp_account.pw_uid):
        raise RuntimeError('La conexión debe usar el usuario configurado del bot para administrar sus sesiones.')
    _SP_CODE_DIR=str(_sp_base)
    sys.path.insert(0,_SP_CODE_DIR)
    def _sp_permisos_sesiones():
        folder=_sp_base/'sesiones_instagram'
        if folder.exists():
            info=folder.lstat()
            if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
                raise RuntimeError('La carpeta de sesiones no es segura.')
            os.chown(folder,_sp_account.pw_uid,_sp_account.pw_gid)
            os.chmod(folder,0o700)
        paths=[_sp_base/name for name in ['sesiones_instagram.json','estado_sesiones_instagram.json']]
        if folder.exists():paths.extend(folder.glob('*.json'))
        for path in paths:
            if not path.exists() and not path.is_symlink():continue
            fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
            try:
                info=os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:
                    raise RuntimeError('Se rechazó un archivo de sesión inseguro.')
                os.fchown(fd,_sp_account.pw_uid,_sp_account.pw_gid)
                os.fchmod(fd,0o600)
            finally:os.close(fd)
exec(compile(base64.b64decode(SOURCE),'<mantenimiento-sesiones>','exec'),globals())
'''


def comando_administrativo(conexion,source: str) -> str:
    if not isinstance(source,str) or '\0' in source:
        raise RuntimeError('El programa de mantenimiento es inválido.')
    options=base64.b64encode(json.dumps({'base':conexion.remote_dir,'service':conexion.service_name}).encode()).decode()
    encoded=base64.b64encode(source.encode()).decode()
    code='OPTIONS='+repr(options)+'\nSOURCE='+repr(encoded)+'\n'+BOOTSTRAP
    packed=base64.b64encode(zlib.compress(code.encode())).decode()
    launcher='import base64,zlib;exec(zlib.decompress(base64.b64decode('+repr(packed)+')))'
    program='_SP_LAUNCHER='+repr(launcher)+';'+launcher
    return comando_python_remoto(conexion,program)
