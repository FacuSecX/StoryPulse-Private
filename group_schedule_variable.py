# ==========================================
# StoryPulse Private v4.0
# Created by FacuSecX
# https://github.com/FacuSecX/StoryPulse-Private
# ==========================================

"""Persistent, bounded group scheduling. No Instagram or authentication calls.

All state lives in the bot's existing database. Legacy schedule rows are read
only; changes to group membership and session preferences remain with the host.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import random
import re
import time
import uuid
from datetime import datetime, timedelta, timezone

MIN_INTERVAL = 17 * 3600
MAX_INTERVAL = 24 * 3600
SEPARATION = 10 * 60
PREFIX = "variable-group:"
TABLE = "group_variable_schedules"
PROFILE_TABLE = "profile_variable_schedules"
log = logging.getLogger(__name__)


def active_group_ids(db, chat):
    with db._LOCK, db.conectar() as conn:
        exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone()
        return {r[0] for r in conn.execute(f"SELECT grupo_id FROM {TABLE} WHERE chat_id=? AND activa=1",
                                          (int(chat),))} if exists else set()


def active_profile_names(db, chat):
    with db._LOCK, db.conectar() as conn:
        exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (PROFILE_TABLE,)).fetchone()
        return {r[0] for r in conn.execute(f"SELECT username FROM {PROFILE_TABLE} WHERE chat_id=? AND activa=1",
                                          (int(chat),))} if exists else set()


def validate_min_hours(value):
    if type(value) is not int or not 10 <= value < 24:
        raise ValueError("Elegí una cantidad entera de horas entre 10 y 23, sin minutos.")
    return value


def available_segments(low, high, occupied):
    """Inclusive integer seconds; exactly ten minutes of separation is valid."""
    low, high = math.ceil(low), math.floor(high)
    if low > high:
        return []
    blocked = sorted((max(low, math.floor(t - SEPARATION) + 1),
                      min(high, math.ceil(t + SEPARATION) - 1)) for t in occupied)
    segments, cursor = [], low
    for start, end in blocked:
        if end < cursor or start > high or start > end:
            continue
        if start > cursor:
            segments.append((cursor, start - 1))
        cursor = max(cursor, end + 1)
        if cursor > high:
            break
    if cursor <= high:
        segments.append((cursor, high))
    return segments


def choose_second(low, high, occupied, rng):
    segments = available_segments(low, high, occupied)
    size = sum(b - a + 1 for a, b in segments)
    if not size:
        return None
    offset = rng.randrange(size)
    for start, end in segments:
        length = end - start + 1
        if offset < length:
            return start + offset
        offset -= length
    raise AssertionError("unreachable")


def legacy_occurrences(rows, low, high, tz):
    """Enumerate only occurrences near this window, never historical ticks."""
    result = []
    low, high = low - SEPARATION, high + SEPARATION
    for original in rows:
        row = dict(original)
        if not row.get("activa"):
            continue
        if row.get("tipo_programacion") == "intervalo":
            hours = int(row.get("intervalo_horas") or 0)
            # Host accepts 1..12 hours. Reject invalid intervals rather than
            # silently reserving no space for an active schedule.
            if not 1 <= hours <= 12:
                raise ValueError("Hay una programación activa con un intervalo inválido.")
            anchor = datetime.fromisoformat(row["intervalo_inicio"])
            if anchor.tzinfo is None:
                anchor = anchor.replace(tzinfo=timezone.utc)
            step = hours * 3600
            first = max(1, math.ceil((low - anchor.timestamp()) / step))
            last = math.floor((high - anchor.timestamp()) / step)
            result.extend(anchor.timestamp() + step * n for n in range(first, last + 1))
        else:
            hours = json.loads(row["horarios_json"])
            if not isinstance(hours, list) or not hours or not all(isinstance(value, str) for value in hours):
                raise ValueError("Hay una programación activa sin horarios válidos.")
            day = datetime.fromtimestamp(low, tz).date()
            end_day = datetime.fromtimestamp(high, tz).date()
            while day <= end_day:
                for value in hours:
                    h, m = map(int, value.split(":"))
                    stamp = datetime(day.year, day.month, day.day, h, m, tzinfo=tz).timestamp()
                    if low <= stamp <= high:
                        result.append(stamp)
                day += timedelta(days=1)
    return result


def shuffled_members(members, previous, rng):
    """Fresh unbiased draw; natural repeats are allowed, never forced rotations.

    Keep `previous` in the interface for persisted audit/adapter compatibility.
    Excluding repeats would force a strict alternation for two-member groups.
    """
    values = list(dict.fromkeys(members))
    rng.shuffle(values)
    return values


class Store:
    def __init__(self, db, tz, *, clock=time.time, rng=None, kind="group", profile_exists=None):
        if kind not in ("group", "profile"):
            raise ValueError("Destino de programación inválido.")
        self.kind = kind
        self.table = TABLE if kind == "group" else PROFILE_TABLE
        self.key_column = "grupo_id" if kind == "group" else "username"
        self.profile_exists = profile_exists
        self.db, self.tz, self.clock = db, tz, clock
        self.rng = rng if rng is not None else random.SystemRandom()
        self.initialize()

    def initialize(self):
        with self.db._LOCK, self.db.conectar() as conn:
            for table, key, datatype in [(TABLE, "grupo_id", "INTEGER"), (PROFILE_TABLE, "username", "TEXT")]:
                conn.execute(f"""CREATE TABLE IF NOT EXISTS {table} (
                    chat_id INTEGER NOT NULL, {key} {datatype} NOT NULL,
                    activa INTEGER NOT NULL DEFAULT 1, status TEXT NOT NULL,
                    next_at REAL, window_start REAL, window_end REAL,
                    base_at REAL NOT NULL, revision INTEGER NOT NULL DEFAULT 1,
                    last_start REAL, last_finish REAL, run_token TEXT,
                    last_error TEXT NOT NULL DEFAULT '', order_json TEXT NOT NULL DEFAULT '[]',
                    created_at REAL NOT NULL, PRIMARY KEY(chat_id, {key}))""")
                if "min_hours" not in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}:
                    conn.execute(f"""ALTER TABLE {table} ADD COLUMN min_hours INTEGER NOT NULL DEFAULT 17
                        CHECK(typeof(min_hours)='integer' AND min_hours>=10 AND min_hours<24)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS group_schedule_starts (
                id INTEGER PRIMARY KEY, started_at REAL NOT NULL)""")
            conn.commit()

    def key(self, value):
        if self.kind == "group":
            return int(value)
        value = str(value).strip().removeprefix("@").casefold()
        if not re.fullmatch(r"[a-z0-9._]{1,30}", value):
            raise ValueError("Perfil inválido.")
        return value

    def legacy_key(self, value):
        return self.db.clave_programacion_grupo(value) if self.kind == "group" else self.key(value)

    def exists(self, chat, value):
        if self.kind == "group":
            return self.db.obtener_grupo_cuentas(chat, value) is not None
        return self.profile_exists is not None and bool(self.profile_exists(self.key(value)))

    def _row(self, conn, chat, gid):
        row = conn.execute(f"SELECT * FROM {self.table} WHERE chat_id=? AND {self.key_column}=?",
                           (int(chat), self.key(gid))).fetchone()
        return dict(row) if row is not None else None

    def get(self, chat, gid):
        with self.db._LOCK, self.db.conectar() as conn:
            return self._row(conn, chat, gid)

    def list(self, chat):
        with self.db._LOCK, self.db.conectar() as conn:
            return [dict(r) for r in conn.execute(
                f"SELECT * FROM {self.table} WHERE chat_id=? ORDER BY {self.key_column}", (int(chat),))]

    def legacy_active(self, chat, gid):
        row = self.db.obtener_programacion(chat, self.legacy_key(gid))
        return row is not None and bool(row["activa"])

    def _occupied(self, conn, low, high, chat, gid):
        result = legacy_occurrences(conn.execute("SELECT * FROM programaciones WHERE activa=1"),
                                    low, high, self.tz)
        for table, key in [(TABLE, "grupo_id"), (PROFILE_TABLE, "username")]:
            for row in conn.execute(f"SELECT * FROM {table} WHERE activa=1"):
                if (table, row["chat_id"], row[key]) != (self.table, int(chat), self.key(gid)) and row["next_at"] is not None:
                    result.append(row["next_at"])
        # Actual starts are recorded too, including legacy jobs which ran late.
        result.extend(r[0] for r in conn.execute(
            "SELECT started_at FROM group_schedule_starts WHERE started_at>=? AND started_at<=?",
            (low - SEPARATION, high + SEPARATION)))
        return result

    def _plan(self, conn, row, base, *, lower=None, reason=""):
        low = math.ceil(base + validate_min_hours(row["min_hours"]) * 3600)
        high = math.ceil(base + MAX_INTERVAL) - 1
        floor = max(low, math.ceil(self.clock() + 1), math.ceil(lower or 0))
        try:
            chosen = choose_second(floor, high, self._occupied(conn, floor, high,
                                   row["chat_id"], row[self.key_column]), self.rng)
        except (ValueError, TypeError, KeyError, OverflowError):
            chosen = None
            reason = "Una programación activa tiene datos inválidos; revisá sus horarios."
        if chosen is None:
            reason = reason + (" " if reason else "") + (
                "No queda un horario libre antes de 24 h con diez minutos de separación. "
                "Esta modalidad quedó en espera; usá Reprogramar para abrir una nueva ventana.")
        conn.execute(f"""UPDATE {self.table} SET activa=1,status=?,next_at=?,window_start=?,window_end=?,
            base_at=?,revision=revision+1,run_token=NULL,last_error=? WHERE chat_id=? AND {self.key_column}=?""",
            ("pending" if chosen is not None else "blocked", chosen, low, high, base, reason,
             row["chat_id"], row[self.key_column]))
        return self._row(conn, row["chat_id"], row[self.key_column])

    def activate(self, chat, gid, *, min_hours=None, reason=""):
        gid = self.key(gid)
        if min_hours is not None:
            validate_min_hours(min_hours)
        with self.db._LOCK, self.db.conectar() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if self.kind == "group":
                present = conn.execute("SELECT 1 FROM grupos_cuentas WHERE chat_id=? AND id=?", (int(chat), gid)).fetchone()
            else:
                present = self.exists(chat, gid)
            if not present:
                raise ValueError("El destino ya no existe.")
            legacy = conn.execute("SELECT activa FROM programaciones WHERE chat_id=? AND username=?",
                                  (int(chat), self.legacy_key(gid))).fetchone()
            if legacy and legacy[0]:
                raise ValueError("Pausá primero la programación habitual de este destino.")
            old = self._row(conn, chat, gid)
            if old and old["status"] in ("pending", "running"):
                raise ValueError("Pausá primero la programación variable activa.")
            now = self.clock()
            minimum = validate_min_hours(min_hours if min_hours is not None else old["min_hours"] if old else 17)
            conn.execute(f"""INSERT OR IGNORE INTO {self.table}
                (chat_id,{self.key_column},status,base_at,created_at,revision) VALUES (?,?,'paused',?,?,?)""",
                         (int(chat), gid, now, now, int(uuid.uuid4().hex[:15], 16)))
            conn.execute(f"UPDATE {self.table} SET min_hours=? WHERE chat_id=? AND {self.key_column}=?",
                         (minimum, int(chat), gid))
            row = self._plan(conn, self._row(conn, chat, gid), now, reason=reason)
            conn.commit()
            return row

    def pause(self, chat, gid):
        with self.db._LOCK, self.db.conectar() as conn:
            conn.execute(f"""UPDATE {self.table} SET activa=0,status='paused',next_at=NULL,
                run_token=NULL,revision=revision+1 WHERE chat_id=? AND {self.key_column}=?""", (int(chat), self.key(gid)))
            conn.commit()

    def delete(self, chat, gid):
        with self.db._LOCK, self.db.conectar() as conn:
            conn.execute(f"DELETE FROM {self.table} WHERE chat_id=? AND {self.key_column}=?", (int(chat), self.key(gid)))
            conn.commit()

    def record_start(self):
        with self.db._LOCK, self.db.conectar() as conn:
            self._record_start(conn, self.clock())
            conn.commit()

    @staticmethod
    def _record_start(conn, now):
        conn.execute("DELETE FROM group_schedule_starts WHERE started_at<?", (now - 86400,))
        conn.execute("INSERT INTO group_schedule_starts(started_at) VALUES (?)", (now,))

    def defer(self, chat, gid, revision, *, reason):
        with self.db._LOCK, self.db.conectar() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = self._row(conn, chat, gid)
            if not row or not row["activa"] or row["status"] != "pending" or row["revision"] != revision:
                return None
            row = self._plan(conn, row, row["base_at"], lower=self.clock() + SEPARATION, reason=reason)
            conn.commit()
            return row

    def claim(self, chat, gid, revision, members):
        """Compare-and-swap, collision check and actual start in one transaction."""
        with self.db._LOCK, self.db.conectar() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = self._row(conn, chat, gid)
            now = self.clock()
            if not row or not row["activa"] or row["status"] != "pending" or row["revision"] != revision:
                return None, None
            if row["next_at"] is None or row["next_at"] > now:
                return None, None
            try:
                occupied = self._occupied(conn, now, now, chat, gid)
            except (ValueError, TypeError, KeyError, OverflowError):
                updated = self._plan(conn, row, row["base_at"], lower=now + SEPARATION)
                conn.commit()
                return None, updated
            if now > row["window_end"] or any(abs(now - t) < SEPARATION for t in occupied):
                updated = self._plan(conn, row, row["base_at"], lower=now + SEPARATION,
                                     reason="El horario se volvió incompatible con otra programación.")
                conn.commit()
                return None, updated
            order = shuffled_members(members, json.loads(row["order_json"]), self.rng)
            token = uuid.uuid4().hex
            conn.execute(f"""UPDATE {self.table} SET status='running',next_at=NULL,last_start=?,
                run_token=?,order_json=?,last_error='' WHERE chat_id=? AND {self.key_column}=?""",
                (now, token, json.dumps(order), int(chat), self.key(gid)))
            self._record_start(conn, now)
            conn.commit()
            return self._row(conn, chat, gid), None

    def running_row(self, chat, gid, token):
        row = self.get(chat, gid)
        if not row or not row["activa"] or row["status"] != "running" or row["run_token"] != token:
            return None
        return {**row, "username": self.legacy_key(gid), "grupo_id": self.key(gid) if self.kind == "group" else None,
                "notificacion_activada": 1, "modalidad_sesiones": "normal"}

    def finish(self, chat, gid, token, *, error=""):
        with self.db._LOCK, self.db.conectar() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = self._row(conn, chat, gid)
            if not row or not row["activa"] or row["status"] != "running" or row["run_token"] != token:
                return None
            conn.execute(f"UPDATE {self.table} SET last_finish=? WHERE chat_id=? AND {self.key_column}=?",
                         (self.clock(), int(chat), self.key(gid)))
            row = self._plan(conn, row, row["last_start"], reason=error)
            conn.commit()
            return row

    def restore(self, chat):
        """Keep future reservations verbatim; never replay an interrupted group."""
        notices = []
        for row in self.list(chat):
            gid = row[self.key_column]
            if not self.exists(chat, gid):
                self.delete(chat, gid)
                continue
            if not row["activa"] or row["status"] in ("paused", "blocked"):
                continue
            if self.legacy_active(chat, gid):
                self.pause(chat, gid)
                notices.append((gid, "Se pausó la modalidad variable: el destino tiene otra programación activa."))
                continue
            if row["status"] == "running" or self.clock() > row["window_end"]:
                # It may have processed profiles before shutdown. Do not replay.
                reason = f"Hubo una interrupción. Se omitió la ejecución pendiente y se abrió una nueva ventana de {row['min_hours']} a menos de 24 h."
                with self.db._LOCK, self.db.conectar() as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    self._plan(conn, row, self.clock(), reason=reason)
                    conn.commit()
                notices.append((gid, reason))
            elif row["next_at"] <= self.clock():
                updated = self.defer(chat, gid, row["revision"], reason="La ejecución venció con el bot apagado; se reprogramó sin acumular revisiones.")
                if updated:
                    notices.append((gid, updated["last_error"]))
        return notices


class VariableSchedules:
    """Adapter to the existing bot UI, group executor and APScheduler queue."""
    def __init__(self, api, application, *, clock=time.time, rng=None, kind="group", dispatch_lock=None):
        self.api, self.application = api, application
        self.kind = kind
        self.callback_prefix = "vg" if kind == "group" else "vp"
        self.chat = int(api["AUTHORIZED_CHAT_ID"])
        self.store = Store(api["db"], api["TZ"], clock=clock, rng=rng, kind=kind,
                           profile_exists=lambda username: bool(api["buscar_cuenta"](username)))
        self.clock = clock
        self.dispatch_lock = dispatch_lock if dispatch_lock is not None else asyncio.Lock()
        self._profiles = None

    def profiles(self):
        if self._profiles is None:
            self._profiles = VariableSchedules(self.api, self.application, clock=self.clock,
                kind="profile", dispatch_lock=self.dispatch_lock)
        return self._profiles

    def target(self, value):
        if self.kind == "group":
            return self.api["db"].obtener_grupo_cuentas(self.chat, value)
        username = self.store.key(value)
        return {"id": username, "nombre": "@" + username, "usuarios": [username]} if self.api["buscar_cuenta"](username) else None

    def members(self, target):
        return self.api["integrantes_programables"](target) if self.kind == "group" else list(target["usuarios"])

    def _name(self, gid):
        prefix = PREFIX if self.kind == "group" else "variable-profile:"
        return f"{prefix}{self.chat}:{gid}"

    def unregister(self, gid):
        for job in self.application.job_queue.get_jobs_by_name(self._name(gid)):
            job.schedule_removal()

    def register(self, row):
        gid = row[self.store.key_column]
        self.unregister(gid)
        if row["activa"] and row["status"] == "pending" and row["next_at"] is not None:
            self.application.job_queue.run_once(self.fire,
                when=datetime.fromtimestamp(row["next_at"], timezone.utc),
                data={"gid": gid, "revision": row["revision"]},
                chat_id=self.chat, name=self._name(gid),
                job_kwargs={"misfire_grace_time": None, "max_instances": 1})

    async def restore(self):
        notices = self.store.restore(self.chat)
        for row in self.store.list(self.chat):
            self.register(row)
        for gid, reason in notices:
            await self.notice(gid, reason)
        if self.kind == "group":
            await self.profiles().restore()

    async def notice(self, gid, text):
        try:
            group = self.target(gid)
            title = group["nombre"] if group else "Destino eliminado"
            await self.application.bot.send_message(chat_id=self.chat,
                text=f"🎲 Programación variable · {title}\n\n{text}", disable_notification=True)
        except Exception:
            log.warning("No se pudo informar el estado de la programación variable del grupo %s.", gid)

    async def _defer(self, gid, revision, reason):
        row = self.store.defer(self.chat, gid, revision, reason=reason)
        if row:
            self.register(row)
            if row["status"] == "blocked":
                await self.notice(gid, row["last_error"])

    async def fire(self, context):
        data = context.job.data
        gid, revision = self.store.key(data["gid"]), int(data["revision"])
        row = self.store.get(self.chat, gid)
        if not row or not row["activa"] or row["status"] != "pending" or row["revision"] != revision:
            return
        if row["next_at"] is not None and self.clock() < row["next_at"]:
            # Preserve the exact reservation if a timer fires slightly early.
            self.register(row)
            return
        if self.store.legacy_active(self.chat, gid):
            self.store.pause(self.chat, gid)
            self.unregister(gid)
            await self.notice(gid, "Se pausó esta modalidad porque se activó otra programación para el mismo destino.")
            return
        group = self.target(gid)
        if group is None:
            self.store.delete(self.chat, gid)
            self.unregister(gid)
            return
        members = self.members(group)
        if not members:
            self.store.pause(self.chat, gid)
            self.unregister(gid)
            await self.notice(gid, "Se pausó esta programación porque el grupo quedó sin perfiles.")
            return
        if self.dispatch_lock.locked() or self.api["IG_LOCK"].locked() or self.api["LOTES_EN_CURSO"]:
            await self._defer(gid, revision, "Había otra revisión en curso; se eligió otro horario dentro de la ventana original.")
            return
        async with self.dispatch_lock:
            claimed, deferred = self.store.claim(self.chat, gid, revision, members)
            if deferred:
                self.register(deferred)
                if deferred["status"] == "blocked":
                    await self.notice(gid, deferred["last_error"])
            if claimed is None:
                return
            token = claimed["run_token"]
            provider = lambda: self.store.running_row(self.chat, gid, token)
            error = ""
            try:
                if self.kind == "group":
                    await self.api["ejecutar_grupo_programado"](context, provider(),
                        miembros_override=json.loads(claimed["order_json"]), obtener_vigente=provider)
                else:
                    current = provider()
                    if current is not None:
                        try:
                            await self.api["revisar_usuario"](context, self.chat, gid,
                                manual=False, programacion_grupo=current)
                        except self.api["SinHistoriasDisponibles"]:
                            log.info("El perfil programado no tiene historias nuevas.")
            except asyncio.CancelledError:
                # Persist 'running'; restore() skips the partial run after restart.
                raise
            except Exception:
                log.exception("La revisión variable del grupo %s no pudo completarse.", gid)
                error = "La revisión no pudo completarse. Se conserva el próximo ciclo; no se repite inmediatamente."
                await self.notice(gid, error)
            updated = self.store.finish(self.chat, gid, token, error=error)
            if updated:
                self.register(updated)
                if updated["status"] == "blocked":
                    await self.notice(gid, updated["last_error"])

    @staticmethod
    def keyboard(rows):
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup
        return InlineKeyboardMarkup([[InlineKeyboardButton(text, callback_data=data)
                                     for text, data in row] for row in rows])

    def stamp(self, value):
        if value is None:
            return "sin horario reservado"
        return datetime.fromtimestamp(value, self.api["TZ"]).strftime("%d/%m/%Y %H:%M:%S")

    async def menu(self, query):
        await query.edit_message_text("🎲 Programaciones variables\n\nElegí el destino de la programación. "
            "Cada una puede tener un mínimo propio de 10 a 23 horas; el límite superior siempre es menor a 24 h.",
            reply_markup=self.keyboard([
                [("👤 Programación perfil individual", "vp:home:0")],
                [("👥 Programación grupos", "vg:home:0")],
                [("‹ Volver", "schedules")]]))

    async def home(self, query, page=0, *, choose=False):
        prefix = self.callback_prefix
        if self.kind == "group":
            targets = self.api["db"].listar_grupos_cuentas(self.chat)
        else:
            names = sorted({self.store.key(c["username"]) for c in self.api["cargar_cuentas"]()})
            targets = [{"id": name, "nombre": "@"+name, "usuarios": [name]} for name in names]
        saved = {r[self.store.key_column]: r for r in self.store.list(self.chat)}
        if choose:
            targets = [g for g in targets if g["id"] not in saved
                       and not self.store.legacy_active(self.chat, g["id"]) and self.members(g)]
        else:
            targets = [g for g in targets if g["id"] in saved]
        pages = max(1, (len(targets)+7)//8)
        page = max(0, min(page, pages-1))
        labels = {"pending": "activa", "running": "en curso", "paused": "pausada", "blocked": "en espera"}
        icon = "👥" if self.kind == "group" else "👤"
        rows = [[(f"{icon} {g['nombre']}" + ("" if choose else f" · {labels[saved[g['id']]['status']]}"),
                  f"{prefix}:show:{g['id']}")] for g in targets[page*8:(page+1)*8]]
        mode = "choose" if choose else "home"
        nav = []
        if page:
            nav.append(("‹", f"{prefix}:{mode}:{page-1}"))
        if page+1 < pages:
            nav.append(("›", f"{prefix}:{mode}:{page+1}"))
        if nav:
            rows.append(nav)
        if not choose:
            rows.append([("➕ Programar un grupo" if self.kind == "group" else "➕ Programar un perfil", f"{prefix}:choose:0")])
        rows.append([("‹ Volver", f"{prefix}:home:0" if choose else "vg:menu")])
        title = "grupos" if self.kind == "group" else "perfil individual"
        text = (f"🎲 Programaciones variables · {title}\n\n"
                "Elegís un mínimo de horas enteras entre 10 y 23. Cada ciclo sortea un intervalo nuevo "
                "desde ese mínimo hasta menos de 24 h, incluidos minutos y segundos. "
                "Se conservan diez minutos de separación de otras programaciones.\n\n")
        if self.kind == "group":
            text += "El orden de los perfiles se sortea de nuevo en cada revisión de esta modalidad.\n\n"
        text += "Elegí un destino disponible." if choose and targets else (
            "No hay destinos disponibles." if choose else "Elegí una programación o agregá un destino.")
        await query.edit_message_text(text, reply_markup=self.keyboard(rows))

    async def show(self, query, gid, *, prefix=""):
        target = self.target(gid)
        if target is None:
            await self.home(query)
            return
        p = self.callback_prefix
        row = self.store.get(self.chat, gid)
        rows = []
        text = f"🎲 {target['nombre']}\n\n"
        if row:
            status = {"pending": "Activa", "running": "Revisión en curso", "paused": "Pausada", "blocked": "En espera"}[row["status"]]
            text += (f"Estado: {status}\nRango: desde {row['min_hours']} h hasta menos de 24 h.\n"
                     f"Próxima: {self.stamp(row['next_at'])}\nÚltimo inicio: {self.stamp(row['last_start'])}\nHora de Argentina.\n")
            if row["last_error"]:
                text += "\n"+row["last_error"]+"\n"
            if row["status"] in ("pending", "running"):
                rows.append([("⏸ Pausar", f"{p}:pause:{gid}:{row['revision']}")])
                text += "\nPara cambiar el mínimo, pausá y elegí Reprogramar.\n"
            else:
                rows.append([("▶ Reprogramar / elegir mínimo", f"{p}:prepare:{gid}")])
            rows.append([("🗑 Eliminar esta programación", f"{p}:remove:{gid}")])
        else:
            text += "Elegí desde cuántas horas podrá ejecutarse. La primera revisión se sortea después de confirmar; no se ejecuta inmediatamente.\n"
            rows.append([("➕ Elegir mínimo de horas", f"{p}:prepare:{gid}")])
        text += "\nIntervalo nuevo en cada ciclo · separación mínima de 10 min."
        rows += [[("🔄 Actualizar", f"{p}:show:{gid}")], [("‹ Volver", f"{p}:home:0")]]
        await query.edit_message_text(prefix+text, reply_markup=self.keyboard(rows))

    def _validate_draft(self, context, token, key):
        draft = context.user_data.get(key)
        if not draft or draft["nonce"] != token or draft["expires"] < self.clock() or draft["kind"] != self.kind:
            raise ValueError("La selección venció. Abrí nuevamente la programación.")
        row = self.store.get(self.chat, draft["gid"])
        if (row["revision"] if row else None) != draft["revision"]:
            raise ValueError("La programación cambió; abrila nuevamente.")
        return draft

    async def callback(self, context, query, data):
        if self.kind == "group" and data.startswith("vp:"):
            return await self.profiles().callback(context, query, data)
        if not data.startswith(self.callback_prefix+":"):
            return False
        if getattr(query, "chat_id", None) != self.chat:
            return True
        parts = data.split(":")
        action = parts[1]
        p = self.callback_prefix
        try:
            lengths = {"menu": 2, "home": 3, "choose": 3, "show": 3, "prepare": 3,
                       "remove": 3, "pause": 4, "range": 4, "confirm": 3}
            if action in lengths and len(parts) != lengths[action]:
                raise ValueError("La selección no es válida. Elegí horas enteras entre 10 y 23.")
            if action in ("menu", "home", "choose", "show", "prepare", "remove", "pause"):
                context.user_data.clear()
            if action == "menu":
                await self.menu(query)
                return True
            if action in ("home", "choose"):
                await self.home(query, int(parts[2]), choose=action == "choose")
                return True
            gid = self.store.key(parts[2]) if action not in ("range", "confirm") else None
            if action == "show":
                await self.show(query, gid)
            elif action in ("prepare", "remove"):
                target = self.target(gid)
                if target is None:
                    raise ValueError("El destino ya no existe.")
                row = self.store.get(self.chat, gid)
                if action == "prepare":
                    if self.store.legacy_active(self.chat, gid) or not self.members(target):
                        raise ValueError("El destino debe estar disponible y su programación habitual debe estar pausada.")
                    if row and row["status"] in ("pending", "running"):
                        raise ValueError("La programación ya está activa. Pausala antes de cambiar su rango.")
                draft = {"nonce": uuid.uuid4().hex[:12], "gid": gid, "kind": self.kind,
                         "action": action, "revision": row["revision"] if row else None,
                         "expires": self.clock()+300}
                if action == "prepare":
                    context.user_data["variable_schedule_range"] = draft
                    choices = [(f"{hour} h", f"{p}:range:{draft['nonce']}:{hour}") for hour in range(10,24)]
                    rows = [choices[i:i+4] for i in range(0,len(choices),4)]
                    rows.append([("‹ Cancelar", f"{p}:show:{gid}")])
                    previous = f"Mínimo guardado: {row['min_hours']} h.\n\n" if row else ""
                    await query.edit_message_text(f"🎲 {target['nombre']}\n\n{previous}"
                        "¿Desde cuántas horas puede ejecutarse?\nElegí horas enteras entre 10 y 23. "
                        "Se sorteará desde esa cantidad hasta menos de 24 h, con minutos y segundos.",
                        reply_markup=self.keyboard(rows))
                else:
                    context.user_data["variable_schedule_confirmation"] = draft
                    await query.edit_message_text(f"¿Eliminar la programación variable de {target['nombre']}?",
                        reply_markup=self.keyboard([[("✅ Confirmar", f"{p}:confirm:{draft['nonce']}")],
                                                  [("‹ Cancelar", f"{p}:show:{gid}")]]))
            elif action == "range":
                draft = self._validate_draft(context, parts[2], "variable_schedule_range")
                if not re.fullmatch(r"[0-9]{2}", parts[3]):
                    raise ValueError("Elegí horas enteras entre 10 y 23, sin minutos.")
                hour = validate_min_hours(int(parts[3]))
                gid = draft["gid"]
                target = self.target(gid)
                if target is None or not self.members(target):
                    raise ValueError("El destino ya no está disponible.")
                context.user_data.pop("variable_schedule_range", None)
                draft = {**draft, "nonce": uuid.uuid4().hex[:12], "min_hours": hour, "expires": self.clock()+300}
                context.user_data["variable_schedule_confirmation"] = draft
                text = (f"¿Programar {target['nombre']}?\n\n"
                        f"Rango de cada ciclo: desde {hour} h hasta menos de 24 h.\n"
                        "Se sortean horas, minutos y segundos. La primera revisión no es inmediata.\n"
                        "Separación mínima: diez minutos de otras programaciones.")
                if self.kind == "group":
                    text += "\nLos usernames se mezclan en cada ejecución."
                await query.edit_message_text(text, reply_markup=self.keyboard([
                    [("✅ Confirmar", f"{p}:confirm:{draft['nonce']}")], [("‹ Cancelar", f"{p}:show:{gid}")]]))
            elif action == "confirm":
                draft = self._validate_draft(context, parts[2], "variable_schedule_confirmation")
                context.user_data.pop("variable_schedule_confirmation", None)
                gid = draft["gid"]
                if draft["action"] == "remove":
                    self.store.delete(self.chat, gid)
                    self.unregister(gid)
                    await self.home(query)
                else:
                    target = self.target(gid)
                    if target is None or not self.members(target):
                        raise ValueError("El destino ya no tiene perfiles disponibles.")
                    row = self.store.activate(self.chat, gid, min_hours=draft["min_hours"])
                    self.register(row)
                    await self.show(query, gid, prefix="Programación guardada.\n\n")
            elif action == "pause":
                row = self.store.get(self.chat, gid)
                if not row or row["revision"] != int(parts[3]):
                    raise ValueError("La programación cambió; abrila nuevamente.")
                self.store.pause(self.chat, gid)
                self.unregister(gid)
                await self.show(query, gid)
            else:
                await self.menu(query)
        except (ValueError, IndexError) as error:
            await query.edit_message_text(str(error), reply_markup=self.keyboard([[("‹ Volver", f"{p}:home:0")]]))
        return True
