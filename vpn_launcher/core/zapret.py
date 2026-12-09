# -*- coding: utf-8 -*-
"""Обход блокировок (zapret/winws): движок, стратегии, автоподбор.

2.2.0 (просьба 02.10): кнопка в лаунчере сама подбирает рабочую стратегию
обхода DPI. winws запускается с одной из стратегий (zapret_presets),
проверяются реальные сайты (Discord/YouTube), первая сработавшая
сохраняется в state['zapretStrategy'] и остаётся работать.
2.4.13 (10.12.2026): WinDivert занят другим драйвером (OpenNetLimit/Happ/
античит) - winws падает с кодом 10. Вместо сырой строки и перебора всех 35
стратегий: одна повторная попытка, понятное сообщение и стоп подбора.
2.4.12 (09.12.2026): прежние стратегии снова просели - в PRESETS добавлены
5 актуальных профилей zapret-discord-youtube 2.0.0 (ALT9/ALT11/ALT14/
FAKE TLS AUTO ALT4/YouTube WS), переведённых на старый winws v72.13.
2.4.10 (24.11): проба резолвит хосты через DoH - у провайдера UDP-DNS
отравлен (youtube.com -> NXDOMAIN), и прежний getaddrinfo обрывал подбор
до проверки стратегий.
2.4.2 (жалоба 31.10): клик сохранённой стратегией больше не слепо ей
доверяет - run_autotest(preferred=...) проверяет её пробой и при провале
сам уходит в полный подбор (иначе лампа DPI врала зелёным).

Файлы движка лежат в <корень>/zapret/ (подкаталоги bin: winws.exe,
WinDivert, полезные грузы .bin; lists: списки целей). Это второй движок
рядом с sing-box: запуск/остановка НЕ трогает VPN-часть.

Дисциплина процессов: управляется ТОЛЬКО свой winws (свой Popen,
terminate только ему). Чужие экземпляры winws (например, репак с
рабочего стола или его служба) по умолчанию не гасятся - пока они
живы, подбор отказывается работать (двойной перехват портил бы
результаты пробы). Исключение - явное согласие пользователя в диалоге
(13.10): осиротевший winws держит тот же фильтр, и без его завершения
наш экземпляр вообще не встаёт (см. kill_foreign_winws).
"""
from __future__ import annotations

import json
import socket
import ssl
import subprocess
import time
import urllib.parse
import urllib.request
from collections.abc import Callable

from vpn_launcher.core.log import write_log
from vpn_launcher.core.zapret_presets import PRESETS
from vpn_launcher.paths import install_root

ZAPRET_DIR = install_root() / "zapret"
WINWS = ZAPRET_DIR / "bin" / "winws.exe"
BIN_DIR = ZAPRET_DIR / "bin"
LISTS_DIR = ZAPRET_DIR / "lists"

# Пробы - DATA-запросы (HTTP GET с ответом), а не TCP-хендшейк: с заглушкой
# соединения хендшейк «успевает» и даёт ложное «работает» (та же история,
# что с auto-catcher v2 для winws).
# youtube первым: стабильный дискриминатор (без обхода режется всегда),
# а discord/gateway мигают - бесполезная стратегия отсеивается быстро.
# cdn/media обязана участвовать: без cdn.discordapp.com не грузится сама
# страница Discord (диагностика 12.10: под комбо discord.com и шлюз жили,
# а cdn/media оставались мертвыми - и Discord не работал при «зелёной» пробе).
# 11.11.2026 (инцидент 08-10.11): добавлены updates.discord.com
# (DiscordUpdates - таймаутил у всех), i.ytimg.com (превью) и
# redirector.googlevideo.com (видеопоток) - иначе проба зеленела, пока
# Discord висел на Starting, а YouTube не играл видео.
PROBE_URLS = (
    "https://www.youtube.com",
    "https://i.ytimg.com/",
    "https://redirector.googlevideo.com/",
    "https://discord.com/api/v9/gateway",
    "https://cdn.discordapp.com/",
    "https://gateway.discord.gg/api/gateway",
    "https://updates.discord.com/",
    "https://media.discordapp.net/",
)
PROBE_TIMEOUT = 6.0
_PROBE_ATTEMPTS = 3  # повтор на URL: сеть «мигает» (anycast-IP блокируются
# избирательно, discord-адреса мигают в ~20% прогонов - диагностика 12.10),
# но стабильная недоступность (youtube без обхода) не проходит ни при
# скольких попытках. Бесполезная стратегия отсеивается быстро: первый URL
# (youtube) убит стабильно - проба возвращается после его попыток.
WARMUP = 1.3  # окно старта winws: подхват WinDivert и поднятие фильтров

# 2.4.13 (10.12.2026): WinDivert - общий драйвер. Если его уже держит другая
# программа (OpenNetLimit, Happ, античит), winws падает с кодом 10 и сырым
# текстом «windivert: error opening filter: The object is referenced...».
# Пользователю это ни о чём не говорит, а автоподбор молча перебирал все 35
# стратегий и врал «похоже на блокировку по IP/DNS». Теперь - понятный текст
# и немедленный выход из подбора.
_WINDIVERT_BUSY_HINT = (
    "драйвер WinDivert занят другим приложением (например OpenNetLimit, "
    "Happ или игра с античитом). Остановите его и перезагрузите ПК"
)

_CREATE_NO_WINDOW = 0x08000000


def _is_windivert_busy(text: str) -> bool:
    """WinDivert не дал открыть фильтр (занят/висит после другого драйвера)."""
    return "windivert" in str(text).lower()


def preset_names() -> list[str]:
    return [p["name"] for p in PRESETS]


def build_args(name: str) -> list[str]:
    """Аргументы winws для стратегии (подстановка {BIN} и {LISTS})."""
    for p in PRESETS:
        if p["name"] == name:
            bin_prefix = str(BIN_DIR) + "\\"
            lists_prefix = str(LISTS_DIR) + "\\"
            return [
                a.replace("{BIN}", bin_prefix).replace("{LISTS}", lists_prefix)
                for a in p["args"]
            ]
    raise KeyError(name)


_MAX_IPS = 3  # сколько IP пробуем на один URL (ротация как у браузера)

# 2.4.10 (24.11.2026): DNS по UDP у провайдера отравлен - youtube.com
# отвечает NXDOMAIN даже через 1.1.1.1, хотя DoH возвращает нормальные
# адреса. Из-за этого проба падала на getaddrinfo ДО проверки стратегии,
# и автоподбор сообщал «ни одна не помогла», хотя combo работал.
# Резолвим через DoH, системный DNS - только запасной путь.
_DOH_URLS = (
    "https://cloudflare-dns.com/dns-query?name={host}&type=A",
    "https://dns.google/resolve?name={host}&type=A",
)
_DOH_TTL = 300.0
_doh_cache: dict[str, tuple[float, list[str]]] = {}


def _doh_ips(host: str) -> list[str]:
    """IPv4-адреса хоста через DoH (Cloudflare, затем Google)."""
    now = time.monotonic()
    cached = _doh_cache.get(host)
    if cached is not None and now - cached[0] < _DOH_TTL:
        return cached[1]
    for template in _DOH_URLS:
        try:
            req = urllib.request.Request(
                template.format(host=urllib.parse.quote(host)),
                headers={"accept": "application/dns-json"},
            )
            with urllib.request.urlopen(req, timeout=4) as resp:
                data = json.load(resp)
            ips: list[str] = []
            for answer in data.get("Answer", []):
                if answer.get("type") != 1:
                    continue
                ip = str(answer.get("data", ""))
                if ip and ip not in ips:
                    ips.append(ip)
            if ips:
                _doh_cache[host] = (now, ips)
                return ips
        except Exception:
            continue
    return []


def _system_ips(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    ips: list[str] = []
    for fam, _st, _pr, _cn, sa in infos:
        if fam == socket.AF_INET and sa[0] not in ips:
            ips.append(sa[0])
    return ips


def _resolve_ips(host: str, port: int) -> list[str]:
    """Сначала DoH, при его недоступности - системный DNS."""
    ips = _doh_ips(host)
    if ips:
        return ips
    return _system_ips(host, port)


def _fetch(url: str, timeout: float) -> int:
    """GET по URL со сменой IP при сбое (как это делает браузер).

    anycast-IP одного хоста может блокироваться избирательно: хендшейк
    упал на первом IP - пробуем следующие. urllib так не умеет (он
    привязывается к первому соединившемуся IP), из-за чего проба
    «падала» там, где браузер спокойно работает.
    -> HTTP-код ответа; исключение - транспорт не дотянулся ни до одного IP.
    """
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or ""
    port = parts.port or (443 if parts.scheme == "https" else 80)
    target = parts.path or "/"
    if parts.query:
        target += "?" + parts.query
    ips = _resolve_ips(host, port)
    req = (
        f"GET {target} HTTP/1.1\r\nHost: {host}\r\n"
        "User-Agent: Mozilla/5.0\r\nConnection: close\r\n\r\n"
    ).encode("ascii")
    last: Exception | None = None
    for ip in ips[:_MAX_IPS]:
        try:
            ctx = ssl.create_default_context()
            per_ip = min(timeout, 3.0)
            with socket.create_connection((ip, port), timeout=per_ip) as raw:
                with ctx.wrap_socket(raw, server_hostname=host) as tls_s:
                    tls_s.sendall(req)
                    data = b""
                    while len(data) < 16:
                        chunk = tls_s.recv(64)
                        if not chunk:
                            break
                        data += chunk
            fields = data.split()
            if len(fields) < 2 or not fields[0].startswith(b"HTTP/"):
                raise OSError("bad http response")
            return int(fields[1])
        except Exception as exc:
            last = exc
    if last is None:
        raise OSError("no addresses for " + host)
    raise last


def probe(urls: tuple[str, ...] = PROBE_URLS, timeout: float = PROBE_TIMEOUT) -> bool:
    """True - узлы отвечают данными.

    Любой HTTP-ответ (в т.ч. 404) доказывает проходимость трафика - это
    успех, а не недоступность (урл шлюза Discord всегда отдаёт 404, но
    urllib кидает на 4xx HTTPError). Недоступность - только сбой транспорта
    (таймаут/RST) либо ответ 5xx. Каждый URL пробуем до _PROBE_ATTEMPTS
    раз: диагностика 12.10 показала, что даже рабочие стратегии мигали на
    одном адресе из трёх - единичный мёртвый прогон не должен обваливать
    стратегию.
    """
    for url in urls:
        last: Exception | None = None
        for attempt in range(_PROBE_ATTEMPTS):
            if attempt:
                time.sleep(1.0)
            try:
                code = _fetch(url, timeout)
            except Exception as exc:
                last = exc
                continue
            if code >= 500:
                last = OSError(f"HTTP {code}")
                continue
            break
        else:
            reason = getattr(last, "reason", None) or last
            write_log(f"zapret probe: {url} -> {type(last).__name__}: {reason!r}")
            return False
    return True


def _winws_pids() -> list[int]:
    """PID всех живых winws.exe (tasklist по имени образа)."""
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq winws.exe", "/NH"],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=_CREATE_NO_WINDOW,
        ).stdout
    except Exception:
        return []
    pids: list[int] = []
    for line in out.splitlines():
        if "winws.exe" not in line.lower():
            continue
        parts = line.split()
        try:
            pids.append(int(parts[1]))
        except (IndexError, ValueError):
            continue
    return pids


def foreign_winws_running(own_pid: int | None = None) -> bool:
    """Жив ли winws, НЕ запущенный нами."""
    return any(pid != own_pid for pid in _winws_pids())


def kill_foreign_winws(own_pid: int | None = None) -> None:
    """Завершить ЧУЖИЕ экземпляры winws (своего не трогаем).

    Нужно, когда осиротевший winws (остался после аварийного закрытия
    приложения) держит тот же сетевой фильтр: с ним наш экземпляр не
    встаёт - winws пишет «A copy of winws is already running with the
    same filter» и падает с кодом 1. Вызывается ТОЛЬКО после явного
    подтверждения пользователя (диалог в _zapret_click), требует
    админ-прав.
    """
    for pid in _winws_pids():
        if pid == own_pid:
            continue
        try:
            subprocess.run(
                ["taskkill", "/F", "/PID", str(pid)],
                capture_output=True,
                timeout=15,
                creationflags=_CREATE_NO_WINDOW,
            )
        except Exception:
            continue
        write_log(f"zapret: foreign winws pid {pid} terminated on user request")


def _winws_tail() -> str:
    """Последняя строка winws.log - там причина мгновенного падения."""
    try:
        lines = [
            ln.strip()
            for ln in (ZAPRET_DIR / "winws.log")
            .read_text(encoding="utf-8", errors="replace")
            .splitlines()
            if ln.strip()
        ]
    except OSError:
        return ""
    return lines[-1] if lines else ""


class ZapretController:
    """Запуск/остановка СВОЕГО winws. Чужие процессы не трогаем."""

    def __init__(self) -> None:
        self._proc: subprocess.Popen | None = None
        # причина последнего неудачного старта (последняя строка winws.log)
        self.last_error: str = ""

    @property
    def pid(self) -> int | None:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc.pid
        return None

    def running(self) -> bool:
        return self.pid is not None

    def start(self, name: str) -> bool:
        """Запустить стратегию (предыдущий свой экземпляр - остановить).

        Возвращает False, если winws упал сразу (причина - в last_error:
        последняя строка winws.log, например «A copy of winws is already
        running with the same filter») - иначе сбой был бы невидим.

        2.4.13: при занятом WinDivert одна повторная попытка через 1.5 с
        (после штатной остановки драйвер иногда освобождается не сразу),
        затем - человеческий текст вместо сырой строки winws.
        """
        self.last_error = ""
        if self.running():
            self.stop()
        args = [str(WINWS), *build_args(name)]

        def spawn() -> subprocess.Popen:
            # вывод winws (ошибки запуска без --debug печатаются именно туда)
            # перенаправляем в файл - иначе он теряется без консоли
            log_path = ZAPRET_DIR / "winws.log"
            try:
                logf = open(log_path, "w", encoding="utf-8", errors="replace")
            except OSError:
                logf = None
            try:
                return subprocess.Popen(
                    args, cwd=str(BIN_DIR), creationflags=_CREATE_NO_WINDOW,
                    stdout=logf, stderr=logf,
                )
            finally:
                if logf is not None:
                    logf.close()

        write_log(f"zapret: start strategy '{name}' ({len(args) - 1} args)")
        for attempt in (1, 2):
            self._proc = spawn()
            time.sleep(0.35)  # мгновенный крэш/ошибка аргументов - фиксируем
            rc = self._proc.poll()
            if rc is None:
                return True
            self.last_error = (
                _winws_tail() or f"winws завершился сразу (код {rc})"
            )
            if attempt == 1 and _is_windivert_busy(self.last_error):
                write_log(
                    "zapret: winws hit busy WinDivert - retry in 1.5 s"
                )
                time.sleep(1.5)
                continue
            break
        write_log(f"zapret: winws '{name}' exited immediately")
        if _is_windivert_busy(self.last_error):
            self.last_error = _WINDIVERT_BUSY_HINT
        return False

    def stop(self) -> None:
        """Остановить СВОЙ winws (сиротой при закрытии окна не оставляем)."""
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            proc.terminate()
            proc.wait(timeout=5)
            write_log("zapret: stopped (own winws)")
        except Exception:
            try:
                proc.kill()
                proc.wait(timeout=5)
                write_log("zapret: stopped by kill (own winws)")
            except Exception as exc:
                write_log(f"zapret: stop ERROR {exc}")


def run_autotest(
    controller: ZapretController,
    probe_fn: Callable[[], bool] | None = None,
    progress: Callable[[str], None] | None = None,
    warmup: float = WARMUP,
    preferred: str | None = None,
) -> tuple[str | None, str]:
    """Подбор рабочей стратегии. -> (имя | None, сообщение для статуса).

    Порядок: чужой winws -> отказ; блокировок нет -> combo (PRESETS[0],
    базовая); иначе - первая стратегия, после которой пробы проходят. При
    успехе выигравшая стратегия ОСТАЁТСЯ запущенной (controller не останавливается).

    2.4.2 (preferred): клик стартует сохранённую стратегию мгновенно,
    воркер только ПРОВЕРЯЕТ её пробой - раньше подбор не запускался вовсе
    и зелёная лампа врала (жалоба 31.10 «нажимал кнопку DPI, но не нашёлся
    рабочий алгоритм»). При провале preferred останавливается, идёт полный
    подбор без неё (она уже проверена). Чужой winws проверяется с учётом
    своего pid - наш экземпляр поднимать/гасить будет клик, не автоподбор.
    """
    probe_fn = probe_fn or probe
    if foreign_winws_running(getattr(controller, "pid", None)):
        write_log("zapret: foreign winws running - autotest aborted")
        return None, "Запущен другой обход (winws) - закрой его и повтори"

    if preferred is not None:
        if not controller.running():
            try:
                started = controller.start(preferred)
            except OSError as exc:
                return None, f"Не удалось запустить winws: {exc}"
            if started is False:
                return None, (
                    f"Обход DPI не запустился: {controller.last_error}"
                )
        if progress:
            progress(f"Проверяю {preferred}...")
        time.sleep(warmup)
        if probe_fn():
            write_log(f"zapret: saved strategy '{preferred}' verified")
            return preferred, f"Рабочая стратегия: {preferred} (проверена)"
        write_log(f"zapret: saved strategy '{preferred}' failed probe")
        controller.stop()
    elif probe_fn():
        # блокировок не видно (или они уже сняты) - базовая стратегия
        write_log("zapret: baseline probe passed, no blocks visible")
        name = PRESETS[0]["name"]
        try:
            started = controller.start(name)
        except OSError as exc:
            return None, f"Не удалось запустить winws: {exc}"
        if started is False:
            return None, f"Обход DPI не запустился: {controller.last_error}"
        return name, f"Блокировок не обнаружено - оставляю {name}"

    write_log("zapret: blocks detected, iterating strategies")
    skip = {preferred} if preferred else set()
    todo = [p for p in PRESETS if p["name"] not in skip]
    total = len(todo)
    for i, preset in enumerate(todo, 1):
        if progress:
            progress(f"Подбор обхода: {i}/{total} ({preset['name']})...")
        try:
            started = controller.start(preset["name"])
        except OSError as exc:
            write_log(f"zapret: start failed for {preset['name']}: {exc}")
            continue
        if started is False:
            # 2.4.13: winws не встал (а не «не помог»). Если это WinDivert,
            # остальные 34 стратегии упадут так же - не тратим минуты и
            # говорим причину прямо.
            if _is_windivert_busy(controller.last_error):
                write_log(
                    f"zapret: '{preset['name']}' failed to start: "
                    f"WinDivert busy"
                )
                return None, (
                    f"Обход DPI не запустился: {controller.last_error}"
                )
            write_log(
                f"zapret: '{preset['name']}' failed to start: "
                f"{controller.last_error}"
            )
            continue
        time.sleep(warmup)
        if probe_fn():
            write_log(f"zapret: winner '{preset['name']}' ({i}/{total})")
            return preset["name"], f"Рабочая стратегия: {preset['name']} ({i}/{total})"
        write_log(f"zapret: '{preset['name']}' did not unblock")
        controller.stop()
    write_log("zapret: no strategy worked")
    # 11.11.2026: инцидент Discord 08-10.11 - если не помогла ни одна
    # стратегия, чаще всего это блокировка по IP/DNS, а не DPI. Врать
    # «проверь интернет» нельзя: подсказываем VPN и смену DNS.
    write_log("zapret: hint - IP/DNS block suspected; try VPN or DNS 1.1.1.1")
    return None, (
        "Ни одна стратегия не помогла: похоже на блокировку по IP/DNS "
        "(включите VPN или DNS 1.1.1.1)"
    )
