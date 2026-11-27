@echo off
REM ==========================================
REM StoryPulse Private v4.0
REM Created by FacuSecX
REM https://github.com/FacuSecX/StoryPulse-Private
REM ==========================================

setlocal
title StoryPulse - Crear y registrar una sesion nueva en el VPS
cd /d "%~dp0"
chcp 65001 >nul
if not exist "%~dp0session_vps_transport.py" (
    echo Falta session_vps_transport.py. No se modifico ninguna sesion.
    pause
    exit /b 1
)
echo Conexion compartida: vps_connection.local.json
echo Para configurarla por primera vez: CONFIGURAR_VPS.bat
echo.
echo Creara la sesion, subira el JSON y la incluira en sesiones_instagram.json del VPS.
echo Al finalizar, reiniciara el servicio automaticamente.
echo.

if defined STORYPULSE_PYTHON (
    "%STORYPULSE_PYTHON%" -X utf8 -B "%~dp0crear_session_vps.py" %*
    goto terminado
)

where python >nul 2>&1
if not errorlevel 1 (
    python -X utf8 -B "%~dp0crear_session_vps.py" %*
    goto terminado
)

where py >nul 2>&1
if not errorlevel 1 (
    py -3 -X utf8 -B "%~dp0crear_session_vps.py" %*
    goto terminado
)

echo No se encontro Python. Defini STORYPULSE_PYTHON con la ruta de tu Python.
set "SP_RESULTADO=1"
goto cerrar

:terminado
set "SP_RESULTADO=%ERRORLEVEL%"
:cerrar
echo.
if not "%SP_RESULTADO%"=="0" echo El proceso termino con un error o fue cancelado.
pause
exit /b %SP_RESULTADO%
