#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# ==========================================
# StoryPulse Private v4.0
# Created by FacuSecX
# https://github.com/FacuSecX/StoryPulse-Private
# ==========================================

"""Exportación manual; --cuenta crea un navegador y archivo independientes."""
from __future__ import annotations

import argparse
import os
from collections import deque
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError, Error as PlaywrightError
from instagram_sessions import (
    SesionInstagram, listar_sesiones, registrar_sesion, escribir_json_atomico,
    validar_pagina_instagram, ErrorSesionInstagram,
)

BASE = Path(__file__).resolve().parent


def _identidades(data, resultado: dict[str, str]) -> None:
    if isinstance(data, dict):
        username = str(data.get("username") or "").strip().lower()
        if re.fullmatch(r"[a-z0-9._]{1,30}", username):
            for clave in ("id", "pk", "pk_id", "user_id"):
                uid = str(data.get(clave) or "")
                if uid.isdigit():
                    resultado[uid] = username
        for value in data.values():
            _identidades(value, resultado)
    elif isinstance(data, list):
        for value in data:
            _identidades(value, resultado)


def _abrir_navegador(p, perfil: Path, navegador: str, *, perfil_exacto: bool = False):
    opciones = {
        # Opciones comunes del creador de sesiones.
        "headless": False,
        "viewport": {"width": 1400, "height": 900},
    }
    if navegador == "edge":
        try:
            context = p.chromium.launch_persistent_context(
                user_data_dir=str(perfil), channel="msedge", **opciones,
            )
            print("Navegador: Microsoft Edge")
            return context
        except Exception:
            if perfil_exacto:
                raise RuntimeError("No se pudo abrir el perfil de Edge seleccionado. Cerrá el navegador que lo esté usando y reintentá.")
            print("No se pudo iniciar Edge. Se intentará Chromium con un perfil independiente.")
            navegador = "chromium"
    # Mantener separados los perfiles de motores distintos; no borrar el anterior.
    if not perfil_exacto:
        perfil = perfil.with_name(perfil.name + "_" + navegador)
    if navegador == "chrome":
        opciones["channel"] = "chrome"
    context = p.chromium.launch_persistent_context(user_data_dir=str(perfil), **opciones)
    print(f"Navegador: {navegador}")
    return context


def _esperar_inicio_manual(page, context, timeout_seconds: int = 600):
    """Esperar con Playwright activo, sin bloquear sus eventos con input()."""
    limite = time.monotonic() + timeout_seconds
    estable_desde = None
    cuenta_anterior = None
    aviso_anterior = None
    diagnostico_anterior = None
    while time.monotonic() < limite:
        abiertas = [p for p in context.pages if not p.is_closed()]
        if not abiertas:
            raise RuntimeError("Se cerró el navegador antes de completar el inicio de sesión. No se reemplazó el JSON anterior.")
        # A login/verification may finish in a new tab. Follow the newest
        # Instagram tab, including a pending verification rather than an old feed.
        page = next((p for p in reversed(abiertas)
                     if urlsplit(p.url).hostname in ("instagram.com", "www.instagram.com")), abiertas[-1])
        estado = "login"
        url = urlsplit(page.url)
        origen = f"{url.scheme}://{url.netloc}/"
        cookies = context.cookies(origen) if (url.scheme == "https" and
                    url.hostname in ("instagram.com", "www.instagram.com")) else []
        cookie = next((c.get("value") for c in cookies
                       if c.get("name") == "sessionid" and c.get("value")), None)
        uid = next((str(c.get("value") or "") for c in cookies
                    if c.get("name") == "ds_user_id"), "")
        if os.environ.get("STORYPULSE_LOGIN_DEBUG") == "1":
            resumen = (url.hostname, url.path, tuple(sorted(c.get("name", "") for c in cookies)))
            if resumen != diagnostico_anterior:
                print(f"Diagnóstico local (sin valores): página={url.hostname}{url.path}; nombres de cookies={resumen[2]}", flush=True)
                diagnostico_anterior = resumen
        try:
            validar_pagina_instagram(page)
        except ErrorSesionInstagram as error:
            estado = error.tipo
        else:
            formulario = page.locator('input[name="username"], input[name="password"]').first.is_visible()
            verificacion = page.locator('input[name="verificationCode"], input[name="security_code"], '
                                       'input[autocomplete="one-time-code"]').first.is_visible()
            interfaz_autenticada = page.locator('a[href^="/direct/"], a[href="/accounts/edit/"], '
                                               'a[href^="/accounts/center/"]').evaluate_all(
                "nodes => nodes.some(n => n.getClientRects().length > 0 && getComputedStyle(n).visibility !== 'hidden')")
            if (url.scheme == "https" and url.hostname in ("instagram.com", "www.instagram.com")
                    and cookie and uid.isdigit() and interfaz_autenticada
                    and not formulario and not verificacion):
                estado = "autenticada"
            elif verificacion:
                estado = "verificacion"
            if os.environ.get("STORYPULSE_LOGIN_DEBUG") == "1" and estado != aviso_anterior:
                print(f"Diagnóstico local: interfaz={interfaz_autenticada}, formulario={formulario}, verificación={verificacion}, sesión_presente={bool(cookie)}, identidad_presente={uid.isdigit()}", flush=True)
                aviso_anterior = estado

        # Un sessionid puede existir aunque el CAPTCHA o el doble factor sigan pendientes.
        # Esperar una página normal estable antes de sustituir el archivo anterior.
        if estado == "autenticada":
            ahora = time.monotonic()
            cuenta_actual = (id(page), uid)
            if cuenta_actual != cuenta_anterior or estable_desde is None:
                estable_desde = ahora
                cuenta_anterior = cuenta_actual
            elif ahora - estable_desde >= 2:
                return page, cookies
        else:
            estable_desde = None
            cuenta_anterior = None
            if estado != aviso_anterior:
                if estado == "verificacion":
                    print("Instagram solicita una verificación. Completala MANUALMENTE en el navegador.")
                else:
                    print("Esperando el inicio de sesión. Usá el navegador; no hace falta presionar ENTER.")
                aviso_anterior = estado
        # Igual que en el creador anterior: las esperas de Playwright despachan eventos.
        page.wait_for_timeout(500)
    raise RuntimeError("No terminó el inicio de sesión o la verificación dentro del tiempo disponible. "
                       "No se reemplazó el JSON anterior. Podés ampliar el tiempo con --espera 1200.")


def _guardar_sesion_verificada(context, sesion: SesionInstagram) -> None:
    try:
        estado = context.storage_state(indexed_db=True)
    except TypeError:
        estado = context.storage_state()
    cookies = estado.get("cookies", []) if isinstance(estado, dict) else []
    if not isinstance(cookies, list):
        cookies = []
    if not any(isinstance(c, dict) and c.get("name") == "sessionid" and c.get("value")
               and str(c.get("domain", "")).lstrip(".").lower() in
               ("instagram.com", "www.instagram.com") for c in cookies):
        raise RuntimeError("La exportación no contiene una sesión de Instagram válida. Se conservó el JSON anterior.")
    escribir_json_atomico(sesion.archivo, estado)


def main() -> None:
    # Windows redirected streams may use cp1252 even after chcp 65001.
    # A status symbol must never turn a successful export into a failed upload.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Exportar manualmente una sesión de Instagram.")
    parser.add_argument("--cuenta", help="Username de la cuenta autenticada; sin @.")
    parser.add_argument("--navegador", choices=("edge", "chrome", "chromium"), default="edge",
                        help="Navegador para iniciar sesión manualmente (por defecto: edge).")
    parser.add_argument("--espera", type=int, default=600, metavar="SEGUNDOS",
                        help="Tiempo para completar el login y las verificaciones (por defecto: 600 segundos).")
    parser.add_argument("--perfil", type=Path, help="Perfil de navegador existente; se utiliza esa carpeta exacta.")
    parser.add_argument("--archivo-sesion", type=Path, help="JSON exacto a renovar, aunque su nombre sea un alias.")
    parser.add_argument("--usuario-id", help="ID de Instagram de la sesión anterior, para confirmar que se renovó la misma cuenta.")
    parser.add_argument("--subida-automatica", action="store_true",
                        help="Indicar que el controlador subirá la sesión al VPS al terminar.")
    args = parser.parse_args()
    cuenta = args.cuenta.strip().lstrip("@").lower() if args.cuenta else None
    if cuenta and not re.fullmatch(r"[a-z0-9._]{1,30}", cuenta):
        parser.error("--cuenta debe ser un username válido de Instagram.")
    if args.espera <= 0:
        parser.error("--espera debe ser mayor que cero.")
    if args.usuario_id and not args.usuario_id.isdigit():
        parser.error("--usuario-id debe ser numérico.")
    if args.perfil and not args.perfil.is_dir():
        parser.error("--perfil debe ser una carpeta existente.")

    sesiones = listar_sesiones(incluir_deshabilitadas=True)
    identificador = cuenta or "principal"
    existente = next((s for s in sesiones if s.id == identificador), None)
    if existente:
        state = existente.archivo
    elif cuenta:
        state = BASE / "sesiones_instagram" / f"{cuenta}.json"
    else:
        state = BASE / "instagram_state.json"
    if args.archivo_sesion:
        state = (args.archivo_sesion if args.archivo_sesion.is_absolute() else BASE / args.archivo_sesion).resolve()
        if state.suffix.lower() != ".json":
            parser.error("--archivo-sesion debe terminar en .json.")
    perfil = BASE / "perfiles_instagram" / cuenta if cuenta else BASE / "perfil_instagram_playwright"
    if args.perfil:
        perfil = args.perfil.resolve()
    identidad: dict[str, str] = {}

    print("=" * 65)
    print(f" EXPORTAR SESIÓN WEB DE INSTAGRAM: {identificador}")
    print("=" * 65)
    print("Iniciá sesión MANUALMENTE y resolvé cualquier verificación en el navegador.")
    if cuenta:
        print(f"Este navegador debe quedar autenticado como @{cuenta}.")
    print("Si Instagram queda cargando la verificación, no exportes hasta poder entrar normalmente.")

    with sync_playwright() as p:
        if args.perfil:
            context = _abrir_navegador(p, perfil, args.navegador, perfil_exacto=True)
        else:
            context = _abrir_navegador(p, perfil, args.navegador)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            pendientes_identidad = deque(maxlen=16)
            avisos_red = set()

            def fallo_solicitud(request):
                url = urlsplit(request.url)
                failure = str(request.failure or "")
                match = re.search(r"(?:net::)?ERR_[A-Z0-9_]+", failure)
                codigo = match.group(0) if match else "error de red"
                if "ERR_ABORTED" in codigo:
                    return
                aviso = (url.hostname, codigo)
                if aviso in avisos_red:
                    return
                avisos_red.add(aviso)
                if url.hostname == "edge-chat.instagram.com":
                    print("ℹ️ El chat de Instagram no está disponible; se continúa comprobando el inicio de sesión.")
                    return
                # Nunca mostrar parámetros de autenticación/reCAPTCHA ni cookies.
                print(f"⚠️ No se pudo cargar un recurso de {url.hostname or 'la página'}: {codigo}")

            def recibir_solicitud_terminada(request):
                # Never fetch response bodies inside a Playwright event callback.
                # A renewal already has an immutable account ID to verify below.
                if not args.usuario_id and urlsplit(request.url).hostname in ("instagram.com", "www.instagram.com"):
                    pendientes_identidad.append(request)

            def completar_identidad():
                while pendientes_identidad:
                    request = pendientes_identidad.popleft()
                    try:
                        response = request.response()
                        if response and "json" in response.headers.get("content-type", ""):
                            _identidades(response.json(), identidad)
                    except Exception:
                        continue

            # Capture references only; process finished bodies after login.
            page.on("requestfinished", recibir_solicitud_terminada)
            page.on("requestfailed", fallo_solicitud)
            try:
                page.goto("https://www.instagram.com/accounts/login/", wait_until="domcontentloaded", timeout=60_000)
            except PlaywrightTimeoutError:
                print("La página todavía está cargando; se continúa esperando en el navegador.")
            page.wait_for_timeout(2000)
            page, cookies = _esperar_inicio_manual(page, context, args.espera)
            if not args.usuario_id:
                completar_identidad()
            uid = next((str(c.get("value")) for c in cookies if c.get("name") == "ds_user_id"), "")
            actual = identidad.get(uid)
            if args.usuario_id and uid != args.usuario_id:
                raise RuntimeError("El perfil abrió otra cuenta de Instagram o no permitió confirmar su identidad. Se conservó el JSON anterior.")
            if actual and cuenta and actual != cuenta and not args.usuario_id:
                raise RuntimeError(f"El navegador está autenticado como @{actual}, no como @{cuenta}. Cerrá sesión y usá la cuenta correcta.")
            sesion = SesionInstagram(identificador, actual or cuenta or (existente.username if existente else None), state)
            validar_pagina_instagram(page)
            _guardar_sesion_verificada(context, sesion)
            registrar_sesion(sesion.id, sesion.username, sesion.archivo)
            print(f"✅ SESIÓN EXPORTADA: {state}")
            if args.subida_automatica:
                print("Sesión guardada. Se cierra el navegador y continúa la subida automática al VPS.")
            else:
                print("Copiá el archivo y sesiones_instagram.json al VPS conservando sus carpetas.")
                print("Para agregar otra cuenta, ejecutá: python crear_session.py --cuenta OTRO_USERNAME")
        finally:
            context.close()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit("Inicio de sesión cancelado.")
    except RuntimeError as error:
        raise SystemExit(f"❌ {error}")
    except PlaywrightError:
        raise SystemExit("No se pudo completar la interacción con el navegador. La subida automática no se completó.")
