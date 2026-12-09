# -*- coding: utf-8 -*-
"""Стратегии обхода DPI (winws) - НАШИ, собраны из задокументированных опций.

Источник опций: справка winws официального релиза zapret v72.13
(docs/readme.en.md: секция Multiple strategies, TAMPER) + фактический
успех отдельных техник на этой сети. Сам winws - официальный бинарь
bol-van (см. zapret/VERSION.txt: хэши сверены с официальным
sha256sum.txt релиза).

v3 (12.10.2026) - КОМБО = РЕПЛИКА ПРОВЕРЕННОЙ КОНФИГУРАЦИИ:
  Целую ночь (12.10, диагностика rate) ни одна «классическая» техника
  не снижала ~50% монетку на дискорде (fake, disorder, seqovl, синт-фейки
  - все ≈ baseline). Рабочая конфигурация из сообщества (zapret-discord,
  general ALT9) дала 8/8 на discord.com, gateway.discord.gg и youtube,
  и браузер открыл оба сайта. Ключ - hostfakesplit с fooling=ts,md5sig
  и подменой хоста на ozon.ru (дискорд-группа) / www.google.com (гугл).
  Комбо теперь повторяет её профиль в профиль ( QUIC, голос/STUN,
  медиа-альт-порты, google-группа, основной список, ipset-заглушки).

v5 (31.10.2026) - ALT11/ALT13 ИЗ ПАКЕТА 1.10.4 (ПОИСК РАБОЧИХ):
  Жалоба 31.10: «нажимал кнопку DPI, но видимо не нашёлся рабочий
  алгоритм». combo (реплика ALT9) на части сетей не справляется -
  добавили две свежие стратегии из zapret-discord-youtube 1.10.4
  (20.10.2026), стоящие сразу после combo: alt11 (fake+multisplit c
  seqovl-наложением 664/681 и фейками sferum/stun2) и alt13
  (hostfakesplit с подменой хоста на mail.ru/www.google.com и фейками
  sochi_park/stun2). По 7 профилей каждая (GameFilter-профили пакета
  убраны: игры у нас идут через VPN/sing-box, им нужен свой winws).
  Фейки .bin скопированы из пакета байт-в-байт (хэши в VERSION.txt).

v6 (11.11.2026) - НОВЫЕ АЛГОРИТМЫ ПОД ИНЦИДЕНТ DISCORD 08-10.11.2026:
  Массовые таймауты DiscordMain/DiscordUpdates/DiscordCDN и вечное RTC
  на всех батниках 1.10.3/1.10.4 (issue Flowseal #18742, #18712); часть
  сетей спасает смена DNS, единичный подтверждённый успех - general
  (ALT2). Добавлены 4 стратегии, которых у нас не было:
    alt2    - multisplit + seqovl 652/split-pos 2 (тот самый ALT2);
    autotls - fake+multisplit seqovl 681 + fooling=ts, а фейк TLS не из
              .bin, а автогенерация из РЕАЛЬНОГО ClientHello
              (fake-tls-mod=rnd,dupsid,sni) - обходит DPI, выучивший
              старые фейковые отпечатки;
    badseq  - fake+multisplit с fooling=badseq и badseq-increment=1000
              (ALT4): другой тип порчи фейка, не badsum/ts;
    syndata - syndata+multidisorder по SYN (ALT5), без хостлистов: ловит
              весь TCP-80/443/8443 независимо от SNI, когда DPI режет
              ещё до ClientHello.
  Пробы расширены под инцидент: updates.discord.com (DiscordUpdates),
  i.ytimg.com (превью) и redirector.googlevideo.com (видеопоток).

v7 (24.11.2026) - НОВЫЕ АЛГОРИТМЫ ПОД SNI-БЛОКИРОВКУ YOUTUBE:
  У провайдера отравлен DNS (youtube.com -> NXDOMAIN по UDP, DoH
  отвечает нормально), а TLS с SNI youtube.com режется по таймауту;
  с чужим SNI тот же IP открывается. Проба теперь резолвит через DoH
  (см. zapret._doh_ips), иначе автоподбор падал ДО проверки стратегий.
  С DoH-пробой на этой сети 8/8 дают combo/alt11/alt13/autotls/badseq и
  новые варианты из пакета 1.10.2: alt8 (badseq-increment=2),
  alt10 (fooling=ts, фейки stun+4pda.to), alt12 (seqovl 664 + max.ru),
  simplefake-alt2 (stun2+max.ru) и autotls-fake2/3 (фейк из реального
  ClientHello). Они добавлены в PRESETS после badseq.

v8 (02.12.2026) - ПОРТ ОСТАЛЬНЫХ СТРАТЕГИЙ ПАКЕТА 1.10.4:
  Из zapret-discord-youtube 1.10.4 перенесены последние восемь батников,
  которых не было в PRESETS (все на старом winws-синтаксисе, он совместим
  с нашим бинарём bol-van v72.13, см. zapret/VERSION.txt):
    general-alt - fake+fakedsplit с нулевым паттерном и fooling=ts;
    alt3        - fake+hostfakesplit: гугл/медиа под www.google.com,
                  основной список под ya.ru (fake-tls-mod + altorder=1);
    alt6        - чистый multisplit с наложением 681, без фейков;
    alt7        - multisplit по маркеру split-pos=2,sniext+1 (наложение
                  679), ipset-профили на простом syndata;
    exp         - профиль «неизвестного» протокола: голос/STUN на
                  filter-l7=discord,stun,unknown + any-protocol, QUIC с
                  repeats=11, гугл на hostfakesplit, основной на наложении
                  480 с STUN-паттерном, исключение fonts.googleapis.com;
    faketls-auto- fake+multidisorder, два фейка TLS разом (0x00000000 и
                  стандартный «!») - вариант disorder-fake из эталона;
    simplefake   - fake с fooling=ts, гугл-группа на hostfakesplit;
    simplefake-alt - fake с badseq-increment=2 и ФАЙЛОВЫМ фейком (alt8
                  берёт фейк из реального пакета, этот - из .bin google).
  Релиз 2.0.0-rc2 того же пакета (28.11.2026) НЕ брался: там новое ядро
  winws2.exe и Lua-скрипты (--lua-desync/--blob/--template), наш winws их
  не понимает. GameFilter-профили по-прежнему не переносятся (игры идут
  через VPN/sing-box), новых fake-файлов не потребовалось.

v9 (09.12.2026) - ОБНОВЛЕНИЕ ПОД ПАКЕТ 2.0.0 (03.12.2026):
  Жалоба 09.12: у пользователей снова просели прежние стратегии. Пакет
  zapret-discord-youtube 2.0.0 перешёл на ядро zapret2 (winws2 + Lua),
  наш движок - bol-van winws v72.13, поэтому взяты только те приёмы
  2.0.0, которые старый winws понимает (проверено по docs/readme.en.md
  v72.13: маркеры split-pos sld/endhost, multidisorder, fake-tls 0xHEX,
  ts/badseq-фулинг, wssize). Новые стратегии:
    alt9-2026  - обновлённый ALT9: отдельный профиль Googlevideo
                 (fake zero4 + multidisorder 1,sld+2,midsld+2,endhost-3),
                 YouTube/медиа на hostfakesplit, основной озon.ru ts,md5sig;
    alt11-2026 - обновлённый ALT11: основной на seqovl 661/sferum с
                 двойным фейком (stun2+sferum) и ts, YouTube - zero4 +
                 google-ClientHello 2/3 на seqovl 600;
    alt14      - новая стратегия 2.0.0: медиа на fake+multidisorder
                 (1,midsld), YouTube - zero4+google2 с badseq и
                 multidisorder по sld/endhost, основной - stun2+sochi;
    autotls4   - новая FAKE TLS AUTO ALT4: фейк из реального ClientHello
                 + multidisorder, YouTube/медиа - multisplit seqovl 600
                 по sld/endhost-1;
    youtube-ws - отдельный режим YouTube WS (wssize=1:1 + multidisorder
                 по googlevideo) - последний резерв, когда видео не
                 грузится ни на одной обычной стратегии (2.0.0 включает
                 его по умолчанию).
  Фейки quic_initial_www_google_com_2/3 и tls_clienthello_www_google_com_2/3
  скопированы из пакета 2.0.0 байт-в-байт (хэши в zapret/VERSION.txt).
  winws2/Lua-стратегии 2.0.0 (--lua-desync, quic_upgrade, wssize-lua) не
  переносятся: их наш бинарь не понимает; wssize-режим собран на штатной
  опции старого winws.

v4 (12.10.2026) - ФИКС ДЕМОК ЭКРАНА (Discord, ошибка 1007):
  Часть демонстраций экрана не грузилась с combo, хотя ALT9 грузил.
  Два расхождения с эталоном найдены и выровнены: (1) fake-файлы были
  СВОИ (gen_payloads), а не эталонные zapret-discord
  quic_initial_www_google_com.bin / ACTIVE_DISCORD_UDP.bin - скопированы
  из рабочего пакета и подключены (хэши в zapret/VERSION.txt, исходный
  пакет не менялся); (2) в QUIC- и основном профилях не было
  --ipset-exclude, как в ALT9 - добавлены. Списки проверены построчно:
  наши - супермножество эталона, user-файлы - заглушки в обеих сторонах.

v2 (12.10.2026) - ПОСТРОЕНИЕ ПРОФИЛЕЙ:
  Профили разделяются --new, наследования НЕТ: у каждого профиля свой
  фильтр + свои списки + свой метод (документация: "Each profile has a
  filter... profiles are matched from the first to the last").
  В v1 списки жили в отдельном "голом" профиле №1 без метода: он
  перехватывал целевые хосты (discord/youtube) раньше профилей с методами
  - обход не срабатывал ВООБЩЕ, хотя winws работал. Теперь каждый профиль
  самодостаточен. Проверяется тестом test_every_profile_self_contained.

Техники TLS-профиля (варьируются между стратегиями):
  hostfakesplit - дробление с фейковым SNI (в комбо - ПРОВЕРЕННЫЙ победитель);
  seqovl       - наложение последовательностей (split + overlap + паттерн);
  fake         - фейковый ClientHello (+ повтор/дробление);
  disorder     - переупорядочивание сегментов;
  ts/md5sig    - fooling-режимы (подделка timestamp/md5 у реальных пакетов).
Каждая стратегия = одна командная строка winws, профили через --new:
    фильтр + списки + метод в каждом профиле (см. combo и _chain).
Плейсхолдеры {BIN} и {LISTS} подставляет core.zapret.build_args.
"""
from __future__ import annotations

_FAKE_TLS = "+0@{BIN}tls-clienthello-google.bin"
# v4 (12.10.2026): QUIC/голос-фейки = ЭТАЛОННЫЕ файлы zapret-discord
# (с ними у пользователя грузились демки экрана, ошибка 1007); свои
# gen_payloads-фейки давали мимо. Хэши - в zapret/VERSION.txt.
_FAKE_QUIC = "+0@{BIN}quic_initial_www_google_com.bin"
_FAKE_DISCORD = "+0@{BIN}ACTIVE_DISCORD_UDP.bin"
# v5 (31.10.2026): эталонные фейки пакета zapret-discord-youtube 1.10.4
# для стратегий alt11/alt13; скопированы байт-в-байт (хэши в VERSION.txt)
_FAKE_GGLE = "+0@{BIN}tls_clienthello_www_google_com.bin"   # ClientHello google.com (681B)
_FAKE_SFERUM = "+0@{BIN}tls_clienthello_www_sferum_ru.bin"  # ClientHello sferum.ru (661B)
_FAKE_SOCHI = "+0@{BIN}tls_clienthello_sochi_park.bin"      # ClientHello sochi-park (244B)
_FAKE_STUN2 = "+0@{BIN}stun2.bin"                           # STUN-пакет (120B)
# v7 (24.11.2026): фейки из zapret-discord-youtube 1.10.2 для новых
# стратегий alt8/alt10/alt12/simplefake-alt2 (источник только читался)
_FAKE_STUN = "+0@{BIN}stun.bin"                             # STUN-пакет (100B)
_FAKE_4PDA = "+0@{BIN}tls_clienthello_4pda_to.bin"          # ClientHello 4pda.to (284B)
_FAKE_MAXRU = "+0@{BIN}tls_clienthello_max_ru.bin"          # ClientHello max.ru (664B)
# v9 (09.12.2026): фейки из zapret-discord-youtube 2.0.0 (03.12.2026)
# для обновлённых ALT9/ALT11/ALT14/FAKE TLS AUTO ALT4; скопированы
# байт-в-байт (хэши - в zapret/VERSION.txt)
_FAKE_GGLE2 = "+0@{BIN}tls_clienthello_www_google_com_2.bin"  # ClientHello google.com (717B)
_FAKE_GGLE3 = "+0@{BIN}tls_clienthello_www_google_com_3.bin"  # ClientHello google.com (600B)
_QUIC_GGLE2 = "+0@{BIN}quic_initial_www_google_com_2.bin"     # QUIC Initial google.com (1250B)
_QUIC_GGLE3 = "+0@{BIN}quic_initial_www_google_com_3.bin"     # QUIC Initial google.com (1200B)
_ZERO4 = "0x00000000"  # 4 нулевых байта (blob zero4 из zapret2)
# паттерн seqovl-наложения: любой валидный ClientHello (наш google)
_SEQOVL_PATTERN = "+0@{BIN}tls-clienthello-google.bin"

_WF = (
    "--wf-tcp=80,443,2053,2083,2087,2096,8443",
    "--wf-udp=443,19294-19344,50000-50100",
)

# списки профиля (обязательны в каждом профиле с хост-фильтром);
# юзерские файлы редактируются через приложение
_EXCLUDE = (
    "--hostlist-exclude={LISTS}list-exclude.txt",
    "--hostlist-exclude={LISTS}list-exclude-user.txt",
)
_HOSTS = (
    "--hostlist={LISTS}list-general.txt",
    "--hostlist={LISTS}list-general-user.txt",
    *_EXCLUDE,
)

# --- общие профили (не меняются между стратегиями) --------------------------

_HTTP_TECH = (
    "--dpi-desync=multisplit",
    "--dpi-desync-split-seqovl=568",
    "--dpi-desync-split-pos=1",
    f"--dpi-desync-split-seqovl-pattern={_SEQOVL_PATTERN}",
)

_QUIC_TECH = (
    "--dpi-desync=fake",
    "--dpi-desync-autottl",
    "--dpi-desync-repeats=6",
    f"--dpi-desync-fake-quic={_FAKE_QUIC}",
)

_DISCORD_TECH = (
    "--dpi-desync=fake",
    "--dpi-desync-autottl",
    "--dpi-desync-repeats=6",
    f"--dpi-desync-fake-discord={_FAKE_DISCORD}",
    f"--dpi-desync-fake-stun={_FAKE_DISCORD}",  # в ALT9 оба фейка = ACTIVE
)

# альт-порты discord.media (звонки/стримы идут не на 443)
_MEDIA_TECH = (
    "--dpi-desync=fake,hostfakesplit",
    "--dpi-desync-fake-tls-mod=rnd,dupsid,sni=www.google.com",
    "--dpi-desync-hostfakesplit-mod=host=www.google.com,altorder=1",
    "--dpi-desync-fooling=ts",
)

# --- варианты техники для TCP/443 (TLS) ------------------------------------

def _tls_seqovl() -> tuple[str, ...]:
    """general: наложение последовательностей - фейковые байты перед
    первым сегментом, DPI собирает мусор, сервер получает оригинал."""
    return (
        "--dpi-desync=multisplit",
        "--dpi-desync-split-seqovl=568",
        "--dpi-desync-split-pos=1",
        f"--dpi-desync-split-seqovl-pattern={_SEQOVL_PATTERN}",
    )


def _tls_fake_multisplit() -> tuple[str, ...]:
    """Фейк google-ClientHello + дробление."""
    return (
        "--dpi-desync=fake,multisplit",
        "--dpi-desync-autottl",
        "--dpi-desync-split-pos=1,midsld",
        f"--dpi-desync-fake-tls={_FAKE_TLS}",
        "--dpi-desync-fake-tcp-mod=seq",
        "--dpi-desync-fooling=badsum",
    )


def _tls_fake() -> tuple[str, ...]:
    """Только фейк, без дробления."""
    return (
        "--dpi-desync=fake",
        "--dpi-desync-autottl",
        f"--dpi-desync-fake-tls={_FAKE_TLS}",
        "--dpi-desync-fake-tcp-mod=seq",
        "--dpi-desync-fooling=badsum",
    )


def _tls_multisplit() -> tuple[str, ...]:
    """Только дробление, без фейков."""
    return (
        "--dpi-desync=multisplit",
        "--dpi-desync-split-pos=1,midsld",
    )


def _tls_disorder() -> tuple[str, ...]:
    """Дробление с переупорядочиванием сегментов."""
    return (
        "--dpi-desync=multidisorder",
        "--dpi-desync-split-pos=1,midsld",
    )


def _tls_disorder_fake() -> tuple[str, ...]:
    """multidisorder + повторяющиеся фейки со сломанным seq (badseq):
    DPI принимает фейки за реальные пакеты и «запутывается», сервер их
    игнорирует по неверному номеру последовательности."""
    return (
        "--dpi-desync=fake,multidisorder",
        "--dpi-desync-split-pos=1,midsld",
        "--dpi-desync-repeats=11",
        "--dpi-desync-fooling=badseq",
        "--dpi-desync-fake-tls=!",
        "--dpi-desync-fake-tls-mod=rnd,dupsid,sni=www.google.com",
    )


def _tls_hostfakesplit() -> tuple[str, ...]:
    """hostfakesplit с подменённым SNI (ya.ru) и порядком altorder:
    DPI видит безобидный хост, реальный уходит следом целым."""
    return (
        "--dpi-desync=fake,hostfakesplit",
        "--dpi-desync-fake-tls-mod=rnd,dupsid,sni=ya.ru",
        "--dpi-desync-hostfakesplit-mod=host=ya.ru,altorder=1",
        "--dpi-desync-fooling=ts",
    )


def _tls_fakedsplit() -> tuple[str, ...]:
    """Фейковое приветствие перед дроблением."""
    return (
        "--dpi-desync=fakedsplit",
        "--dpi-desync-split-pos=midsld",
        f"--dpi-desync-fakedsplit-pattern={_FAKE_TLS}",
        "--dpi-desync-fooling=badsum",
    )


def _tls_headsplit() -> tuple[str, ...]:
    """Фейк + дробление по первому байту (без метки midsld)."""
    return (
        "--dpi-desync=fake,multisplit",
        "--dpi-desync-autottl",
        "--dpi-desync-split-pos=1",
        f"--dpi-desync-fake-tls={_FAKE_TLS}",
        "--dpi-desync-fake-tcp-mod=seq",
        "--dpi-desync-fooling=badsum",
    )


def _tls_repeats() -> tuple[str, ...]:
    """Фейк + дробление, каждый фейк слать многократно."""
    return _tls_fake_multisplit() + ("--dpi-desync-repeats=11",)


def _tail() -> list[str]:
    """Общие профили (HTTP/QUIC/голос/media) - одинаковы для всех стратегий."""
    return [
        # 2. HTTP 80
        "--new",
        "--filter-tcp=80",
        "--filter-l7=http",
        *_HOSTS,
        *_HTTP_TECH,
        # 3. QUIC 443
        "--new",
        "--filter-udp=443",
        "--filter-l7=quic",
        *_HOSTS,
        *_QUIC_TECH,
        # 4. Discord-голос / STUN
        "--new",
        "--filter-udp=19294-19344,50000-50100",
        "--filter-l7=discord,stun",
        *_DISCORD_TECH,
        # 5. discord.media на альт-портах
        "--new",
        "--filter-tcp=2053,2083,2087,2096,8443",
        "--hostlist-domains=discord.media",
        *_EXCLUDE,
        *_MEDIA_TECH,
    ]


def _chain(name: str, tls: tuple[str, ...]) -> list[str]:
    """Пять самодостаточных профилей: фильтр + списки + метод в каждом."""
    return [
        f"--comment=vpl-{name}",
        *_WF,
        # 1. HTTPS/TLS 443
        "--filter-tcp=443",
        "--filter-l7=tls",
        *_HOSTS,
        *tls,
        *_tail(),
    ]


def _hfs(host: str, fooling: str, repeats: int) -> tuple[str, ...]:
    """hostfakesplit - дробление ClientHello с фейковым SNI из списка.

    Победитель 12.10: подменённый хост (ozon.ru для дискорда, www.google.com
    для гугла/медиа) + fooling=ts,md5sig убрали ~50% «монетку» убийства
    хендшейков, над которой бессильны fake/disorder/seqovl/синт-фейки."""
    return (
        "--dpi-desync=hostfakesplit",
        f"--dpi-desync-repeats={repeats}",
        f"--dpi-desync-fooling={fooling}",
        f"--dpi-desync-hostfakesplit-mod=host={host}",
    )


_QUIC_TECH_COMBO = (
    "--dpi-desync=fake",
    "--dpi-desync-repeats=6",
    f"--dpi-desync-fake-quic={_FAKE_QUIC}",
)

# голос/стун: фейк Discord Voice Discovery (для стуна - тот же файл,
# как в проверенной конфигурации-источнике)
_VOICE_TECH_COMBO = (
    "--dpi-desync=fake",
    "--dpi-desync-repeats=6",
    f"--dpi-desync-fake-discord={_FAKE_DISCORD}",
    f"--dpi-desync-fake-stun={_FAKE_DISCORD}",
)

# профили по ipset (пусто по умолчанию - для провайдеров, блокирующих по IP;
# юзер может заполнить ipset-all.txt своими адресами)
_EXCL_IPSET = (
    "--hostlist-exclude={LISTS}list-exclude.txt",
    "--hostlist-exclude={LISTS}list-exclude-user.txt",
    "--ipset-exclude={LISTS}ipset-exclude.txt",
    "--ipset-exclude={LISTS}ipset-exclude-user.txt",
)

# только ipset-exclude - для профилей с хост-списками (как в ALT9)
_IPSET_EXCL = (
    "--ipset-exclude={LISTS}ipset-exclude.txt",
    "--ipset-exclude={LISTS}ipset-exclude-user.txt",
)


def _combo_chain() -> list[str]:
    """Комбо = реплика проверенной рабочей конфигурации (v3, 12.10.2026).

    Источник: zapret-discord «general (ALT9)» - батник, подтверждённый
    пользователем как «работает отлично» и перепроверенный нами вживую:
    под ним discord.com 8/8, gateway.discord.gg 8/8, youtube 8/8, браузер
    открывает оба сайта (все прежние техники давали лишь ~50% на дискорде).
    Структура профиль-в-профиль: QUIC, голос/STUN, медиа-альт-порты,
    google-группа (list-google, ip-id=zero), основной список 80+443,
    ipset-заглушки (UDP/TCP) для провайдеров с блокировкой по IP.
    """
    return [
        "--comment=vpl-combo",
        *_WF,
        # 1. QUIC 443 (HTTP/3: youtube и все h3-хосты списка)
        "--filter-udp=443",
        "--filter-l7=quic",
        *_HOSTS,
        *_IPSET_EXCL,  # ipset-exclude и здесь - как в ALT9 (v4)
        *_QUIC_TECH_COMBO,
        # 2. Discord-голос / STUN (звонки)
        "--new",
        "--filter-udp=19294-19344,50000-50100",
        "--filter-l7=discord,stun",
        *_VOICE_TECH_COMBO,
        # 3. discord.media на альт-портах (стримы/звонки не на 443)
        "--new",
        "--filter-tcp=2053,2083,2087,2096,8443",
        "--hostlist-domains=discord.media",
        *_EXCLUDE,
        *_hfs("www.google.com", "ts", 4),
        # 4. Google/YouTube группа - свой список, нулевой ip-id
        "--new",
        "--filter-tcp=443",
        "--hostlist={LISTS}list-google.txt",
        "--ip-id=zero",
        *_hfs("www.google.com", "ts", 4),
        # 5. Основной список (дискорд и прочее) 80+443
        "--new",
        "--filter-tcp=80,443",
        *_HOSTS,
        *_IPSET_EXCL,  # как в ALT9 (v4)
        *_hfs("ozon.ru", "ts,md5sig", 4),
        # 6. ipset: QUIC по IP (заглушка, см. ipset-all.txt)
        "--new",
        "--filter-udp=443",
        "--ipset={LISTS}ipset-all.txt",
        *_EXCL_IPSET,
        *_QUIC_TECH_COMBO,
        # 7. ipset: TCP 80/443/8443 по IP (заглушка)
        "--new",
        "--filter-tcp=80,443,8443",
        "--ipset={LISTS}ipset-all.txt",
        *_EXCL_IPSET,
        *_hfs("ozon.ru", "ts", 4),
    ]


# --- v5 (31.10.2026): реплики zapret-discord-youtube 1.10.4 ---------------
# Источник: батники general (ALT11).bat / general (ALT13).bat рабочего
# пакета 1.10.4 (20.10.2026). Копируем ПРОФИЛЬ-В-ПРОФИЛЬ, кроме
# GameFilter-профилей пакета (игры у нас идут через VPN/sing-box - им
# нужен свой winws). Фейки .bin скопированы из пакета байт-в-байт
# (хэши - в zapret/VERSION.txt).

# QUIC в alt11/alt13: repeats=11 (в комбо - 6), тот же эталонный фейк
_QUIC_TECH_ALT = (
    "--dpi-desync=fake",
    "--dpi-desync-repeats=11",
    f"--dpi-desync-fake-quic={_FAKE_QUIC}",
)


def _alt11_chain() -> list[str]:
    """alt11 = реплика «general (ALT11)» пакета 1.10.4 (7 профилей).

    Отличия от combo: QUIC с repeats=11; медиа/гугл на fake+multisplit
    c seqovl-наложением 681 и фейком ClientHello google.com; основной
    профиль на seqovl 664 с ДВОЙНЫМ фейком (stun2 + sferum) и
    fake-http; голос как в combo. Источник аргументов - сам батник
    (см. докстринг модуля, v5)."""
    media_google_tech = (
        "--dpi-desync=fake,multisplit",
        "--dpi-desync-split-seqovl=681",
        "--dpi-desync-split-pos=1",
        "--dpi-desync-fooling=ts",
        "--dpi-desync-repeats=8",
        f"--dpi-desync-split-seqovl-pattern={_FAKE_GGLE}",
        f"--dpi-desync-fake-tls={_FAKE_GGLE}",
    )
    main_tech = (
        "--dpi-desync=fake,multisplit",
        "--dpi-desync-split-seqovl=664",
        "--dpi-desync-split-pos=1",
        "--dpi-desync-fooling=ts",
        "--dpi-desync-repeats=8",
        f"--dpi-desync-split-seqovl-pattern={_FAKE_SFERUM}",
        f"--dpi-desync-fake-tls={_FAKE_STUN2}",
        f"--dpi-desync-fake-tls={_FAKE_SFERUM}",
        f"--dpi-desync-fake-http={_FAKE_SFERUM}",
    )
    return [
        "--comment=vpl-alt11",
        *_WF,
        # 1. QUIC 443 (HTTP/3: youtube и все h3-хосты списка)
        "--filter-udp=443",
        *_HOSTS,
        *_IPSET_EXCL,
        *_QUIC_TECH_ALT,
        # 2. Discord-голос / STUN (звонки)
        "--new",
        "--filter-udp=19294-19344,50000-50100",
        "--filter-l7=discord,stun",
        *_VOICE_TECH_COMBO,  # в ALT11 голос = комбо (repeats=6)
        # 3. discord.media на альт-портах (стримы/звонки не на 443)
        "--new",
        "--filter-tcp=2053,2083,2087,2096,8443",
        "--hostlist-domains=discord.media",
        *media_google_tech,
        # 4. Google/YouTube группа - свой список, нулевой ip-id
        "--new",
        "--filter-tcp=443",
        "--hostlist={LISTS}list-google.txt",
        "--ip-id=zero",
        *media_google_tech,
        # 5. Основной список (дискорд и прочее) 80+443
        "--new",
        "--filter-tcp=80,443",
        *_HOSTS,
        *_IPSET_EXCL,
        *main_tech,
        # 6. ipset: QUIC по IP (заглушка, см. ipset-all.txt)
        "--new",
        "--filter-udp=443",
        "--ipset={LISTS}ipset-all.txt",
        *_EXCL_IPSET,
        *_QUIC_TECH_ALT,
        # 7. ipset: TCP 80/443/8443 по IP (заглушка)
        "--new",
        "--filter-tcp=80,443,8443",
        "--ipset={LISTS}ipset-all.txt",
        *_EXCL_IPSET,
        *main_tech,
    ]


def _alt13_chain() -> list[str]:
    """alt13 = реплика «general (ALT13)» пакета 1.10.4 (7 профилей).

    Отличия от alt11: гугл на hostfakesplit (без ip-id), основной
    профиль на fake+hostfakesplit с подменой хоста на mail.ru и фейками
    sochi_park/stun2 (repeats=5), голос repeats=5, медиа repeats=7.
    Источник аргументов - сам батник (см. докстринг модуля, v5)."""
    media_tech = (
        "--dpi-desync=fake,multisplit",
        "--dpi-desync-split-seqovl=681",
        "--dpi-desync-split-pos=1",
        "--dpi-desync-fooling=ts",
        "--dpi-desync-repeats=7",
        f"--dpi-desync-split-seqovl-pattern={_FAKE_GGLE}",
        f"--dpi-desync-fake-tls={_FAKE_GGLE}",
    )
    google_tech = (
        "--dpi-desync=hostfakesplit",
        "--dpi-desync-fooling=ts",
        "--dpi-desync-hostfakesplit-mod=host=www.google.com",
    )
    main_tech = (
        "--dpi-desync=fake,hostfakesplit",
        "--dpi-desync-fooling=ts",
        "--dpi-desync-hostfakesplit-mod=host=mail.ru,altorder=1",
        "--dpi-desync-repeats=5",
        f"--dpi-desync-fake-tls={_FAKE_SOCHI}",
        f"--dpi-desync-fake-tls={_FAKE_STUN2}",
        f"--dpi-desync-fake-http={_FAKE_SOCHI}",
    )
    voice_tech = (
        "--dpi-desync=fake",
        "--dpi-desync-repeats=5",
        f"--dpi-desync-fake-discord={_FAKE_DISCORD}",
        f"--dpi-desync-fake-stun={_FAKE_DISCORD}",
    )
    return [
        "--comment=vpl-alt13",
        *_WF,
        # 1. QUIC 443 (HTTP/3)
        "--filter-udp=443",
        *_HOSTS,
        *_IPSET_EXCL,
        *_QUIC_TECH_ALT,
        # 2. Discord-голос / STUN (звонки)
        "--new",
        "--filter-udp=19294-19344,50000-50100",
        "--filter-l7=discord,stun",
        *voice_tech,
        # 3. discord.media на альт-портах
        "--new",
        "--filter-tcp=2053,2083,2087,2096,8443",
        "--hostlist-domains=discord.media",
        *media_tech,
        # 4. Google/YouTube группа - свой список
        "--new",
        "--filter-tcp=443",
        "--hostlist={LISTS}list-google.txt",
        *google_tech,
        # 5. Основной список (дискорд и прочее) 80+443
        "--new",
        "--filter-tcp=80,443",
        *_HOSTS,
        *_IPSET_EXCL,
        *main_tech,
        # 6. ipset: QUIC по IP (заглушка)
        "--new",
        "--filter-udp=443",
        "--ipset={LISTS}ipset-all.txt",
        *_EXCL_IPSET,
        *_QUIC_TECH_ALT,
        # 7. ipset: TCP 80/443/8443 по IP (заглушка)
        "--new",
        "--filter-tcp=80,443,8443",
        "--ipset={LISTS}ipset-all.txt",
        *_EXCL_IPSET,
        *main_tech,
    ]


# --- v6 (11.11.2026): стратегии под инцидент Discord 08-10.11.2026 --------
# Источник: батники general (ALT2)/(ALT4)/(ALT5)/(FAKE TLS AUTO ALT3)
# пакета zapret-discord-youtube 1.10.4. Отличие от прежних реплик: у этих
# стратегий разные точки вмешательства (seqovl 652, автогенерация фейка из
# реального ClientHello, badseq, SYN-данные), а не очередная перестановка
# badsum/ts. GameFilter-профили пакета по-прежнему не нужны (игры идут
# через VPN/sing-box).

# seqovl 652 со сдвигом split-pos=2 (ALT2; подтверждён в issue 10.11)
def _tls_seqovl652() -> tuple[str, ...]:
    return (
        "--dpi-desync=multisplit",
        "--dpi-desync-split-seqovl=652",
        "--dpi-desync-split-pos=2",
        f"--dpi-desync-split-seqovl-pattern={_FAKE_GGLE}",
    )


# fake + multisplit, но фейк TLS генерируется из РЕАЛЬНОГО ClientHello
# (fake-tls-mod без --dpi-desync-fake-tls): так DPI не узнаёт старый
# фейковый отпечаток из .bin
def _tls_autotls() -> tuple[str, ...]:
    return (
        "--dpi-desync=fake,multisplit",
        "--dpi-desync-split-seqovl=681",
        "--dpi-desync-split-pos=1",
        "--dpi-desync-fooling=ts",
        "--dpi-desync-repeats=8",
        f"--dpi-desync-split-seqovl-pattern={_FAKE_GGLE}",
        "--dpi-desync-fake-tls-mod=rnd,dupsid,sni=www.google.com",
    )


# fake + multisplit с fooling=badseq и явным шагом (ALT4): DPI видит фейк
# с неверным seq и принимает его за реальный сегмент
def _tls_badseq() -> tuple[str, ...]:
    return (
        "--dpi-desync=fake,multisplit",
        "--dpi-desync-repeats=6",
        "--dpi-desync-fooling=badseq",
        "--dpi-desync-badseq-increment=1000",
        f"--dpi-desync-fake-tls={_FAKE_GGLE}",
    )


# SYN-данные + переупорядочивание: вмешательство до TLS-хендшейка, поэтому
# не зависит от SNI/хостлистов (ALT5)
_SYNDATA_TECH = ("--dpi-desync=syndata,multidisorder",)


def _suite(
    name: str,
    *,
    quic: tuple[str, ...],
    voice: tuple[str, ...],
    media: tuple[str, ...],
    google: tuple[str, ...],
    main: tuple[str, ...],
    google_ipid: bool = True,
    voice_l7: str = "discord,stun",
    ipset_tcp: tuple[str, ...] | None = None,
    ipset_tcp_extra: tuple[str, ...] = (),
) -> list[str]:
    """Семь самодостаточных профилей как у combo/alt11/alt13.

    Нужен, чтобы новые стратегии повторяли структуру исходных батников
    1.10.4 (QUIC, голос, медиа-альт-порты, google-группа, основной список,
    два ipset-профиля), а не только TLS-профиль.

    v8 (02.12.2026): голос/STUN в exp ловится с другим L7-списком
    (voice_l7), а у alt7/exp ipset-TCP-профиль отличается от основного
    (ipset_tcp) и может нести дополнительное исключение (ipset_tcp_extra).
    """
    return [
        f"--comment=vpl-{name}",
        *_WF,
        # 1. QUIC 443
        "--filter-udp=443",
        "--filter-l7=quic",
        *_HOSTS,
        *_IPSET_EXCL,
        *quic,
        # 2. Discord-голос / STUN
        "--new",
        "--filter-udp=19294-19344,50000-50100",
        f"--filter-l7={voice_l7}",
        *voice,
        # 3. discord.media на альт-портах
        "--new",
        "--filter-tcp=2053,2083,2087,2096,8443",
        "--hostlist-domains=discord.media",
        *_EXCLUDE,
        *media,
        # 4. Google/YouTube группа
        "--new",
        "--filter-tcp=443",
        "--hostlist={LISTS}list-google.txt",
        *(["--ip-id=zero"] if google_ipid else []),
        *google,
        # 5. Основной список (дискорд и прочее) 80+443
        "--new",
        "--filter-tcp=80,443",
        *_HOSTS,
        *_IPSET_EXCL,
        *main,
        # 6. ipset: QUIC по IP
        "--new",
        "--filter-udp=443",
        "--ipset={LISTS}ipset-all.txt",
        *_EXCL_IPSET,
        *quic,
        # 7. ipset: TCP 80/443/8443 по IP
        "--new",
        "--filter-tcp=80,443,8443",
        "--ipset={LISTS}ipset-all.txt",
        *_EXCL_IPSET,
        *ipset_tcp_extra,
        *(ipset_tcp if ipset_tcp is not None else main),
    ]


def _alt2_chain() -> list[str]:
    """alt2 = реплика «general (ALT2)» 1.10.4: seqovl 652 / split-pos 2.

    Единственная стратегия, которую 10.11.2026 подтвердил живой
    пользователь (вместе с ipset и GameFilter). Без фейков вообще -
    только наложение последовательностей."""
    return _suite(
        "alt2",
        quic=_QUIC_TECH_COMBO,
        voice=_VOICE_TECH_COMBO,
        media=_tls_seqovl652(),
        google=_tls_seqovl652(),
        main=_tls_seqovl652(),
    )


def _autotls_chain() -> list[str]:
    """autotls = реплика «general (FAKE TLS AUTO ALT3)» 1.10.4.

    Отличие от alt11: фейк TLS не подставляется из файла, а собирается
    winws из реального ClientHello (rnd,dupsid,sni=www.google.com)."""
    main = _tls_autotls() + (f"--dpi-desync-fake-http={_FAKE_SFERUM}",)
    return _suite(
        "autotls",
        quic=_QUIC_TECH_ALT,
        voice=_VOICE_TECH_COMBO,
        media=_tls_autotls(),
        google=_tls_autotls(),
        main=main,
    )


def _badseq_chain() -> list[str]:
    """badseq = реплика «general (ALT4)» 1.10.4.

    fooling=badseq с шагом 1000 вместо badsum/ts: фейк уходит с заведомо
    неверным seq, и DPI склеивает поток неверно."""
    main = _tls_badseq() + (
        f"--dpi-desync-fake-tls={_FAKE_STUN2}",
        f"--dpi-desync-fake-http={_FAKE_SFERUM}",
    )
    return _suite(
        "badseq",
        quic=_QUIC_TECH_COMBO,
        voice=_VOICE_TECH_COMBO,
        media=_tls_badseq(),
        google=_tls_badseq(),
        main=main,
    )


def _syndata_chain() -> list[str]:
    """syndata = реплика «general (ALT5)» 1.10.4 (без GameFilter-профиля).

    syndata,multidisorder по SYN на весь TCP 80/443/8443 и IPv4: работает
    даже там, где DPI блокирует до отправки ClientHello и хостлисты
    бесполезны. ipset-профиль идёт раньше общего, чтобы не дублировать
    обработку адресов из ipset-all.txt."""
    return [
        "--comment=vpl-syndata",
        *_WF,
        # 1. QUIC 443
        "--filter-udp=443",
        "--filter-l7=quic",
        *_HOSTS,
        *_IPSET_EXCL,
        *_QUIC_TECH_COMBO,
        # 2. Discord-голос / STUN
        "--new",
        "--filter-udp=19294-19344,50000-50100",
        "--filter-l7=discord,stun",
        *_VOICE_TECH_COMBO,
        # 3. ipset: TCP по IP
        "--new",
        "--filter-tcp=80,443,8443",
        "--ipset={LISTS}ipset-all.txt",
        *_EXCL_IPSET,
        *_SYNDATA_TECH,
        # 4. ВЕСЬ IPv4 TCP 80/443 (+альт-порты): без хостлистов
        "--new",
        "--filter-l3=ipv4",
        "--filter-tcp=80,443,2053,2083,2087,2096,8443",
        *_IPSET_EXCL,
        *_SYNDATA_TECH,
        # 5. ipset: QUIC по IP
        "--new",
        "--filter-udp=443",
        "--ipset={LISTS}ipset-all.txt",
        *_EXCL_IPSET,
        *_QUIC_TECH_COMBO,
    ]


# --- v7 (24.11.2026): новые алгоритмы под SNI-блокировку YouTube --------
# 24.11 проба падала на отравленном DNS, поэтому «ни одна стратегия не
# помогла» было ложным. С DoH-пробой на этой сети проходят 8/8 не только
# combo/alt11/alt13/autotls/badseq, но и свежие варианты из пакета
# zapret-discord-youtube 1.10.2: alt8, alt10, alt12, simplefake-alt2 и две
# авто-генерации фейка (autotls-fake2/3). Они добавлены для сетей, где
# старые фейковые отпечатки уже выучены DPI.

_FAKE_HTTP_MAXRU = f"--dpi-desync-fake-http={_FAKE_MAXRU}"


def _tls_alt8() -> tuple[str, ...]:
    """ALT8: fake + badseq-increment=2, фейк TLS без модификации."""
    return (
        "--dpi-desync=fake",
        "--dpi-desync-repeats=6",
        "--dpi-desync-fooling=badseq",
        "--dpi-desync-badseq-increment=2",
        "--dpi-desync-fake-tls-mod=none",
    )


def _tls_alt10() -> tuple[str, ...]:
    """ALT10: fake с fooling=ts и двумя фейками (stun + 4pda.to)."""
    return (
        "--dpi-desync=fake",
        "--dpi-desync-repeats=6",
        "--dpi-desync-fooling=ts",
        f"--dpi-desync-fake-tls={_FAKE_STUN}",
        f"--dpi-desync-fake-tls={_FAKE_4PDA}",
    )


def _tls_alt12() -> tuple[str, ...]:
    """ALT12: fake+multisplit, seqovl 664, фейки stun + max.ru."""
    return (
        "--dpi-desync=fake,multisplit",
        "--dpi-desync-split-seqovl=664",
        "--dpi-desync-split-pos=1",
        "--dpi-desync-fooling=ts",
        "--dpi-desync-repeats=8",
        f"--dpi-desync-split-seqovl-pattern={_FAKE_MAXRU}",
        f"--dpi-desync-fake-tls={_FAKE_STUN}",
        f"--dpi-desync-fake-tls={_FAKE_MAXRU}",
    )


def _tls_simplefake_alt2() -> tuple[str, ...]:
    """SIMPLE FAKE ALT2: fake с fooling=ts, фейки stun2 + max.ru."""
    return (
        "--dpi-desync=fake",
        "--dpi-desync-repeats=6",
        "--dpi-desync-fooling=ts",
        f"--dpi-desync-fake-tls={_FAKE_STUN2}",
        f"--dpi-desync-fake-tls={_FAKE_MAXRU}",
    )


def _tls_autotls_fake2() -> tuple[str, ...]:
    """FAKE TLS AUTO ALT: fake+fakedsplit, фейк из реального ClientHello."""
    return (
        "--dpi-desync=fake,fakedsplit",
        "--dpi-desync-split-pos=1",
        "--dpi-desync-fooling=badseq",
        "--dpi-desync-badseq-increment=2",
        "--dpi-desync-repeats=8",
        "--dpi-desync-fake-tls-mod=rnd,dupsid,sni=www.google.com",
    )


def _tls_autotls_fake3() -> tuple[str, ...]:
    """FAKE TLS AUTO ALT2: seqovl 681 + большой шаг badseq, фейк авто."""
    return (
        "--dpi-desync=fake,multisplit",
        "--dpi-desync-split-seqovl=681",
        "--dpi-desync-split-pos=1",
        "--dpi-desync-fooling=badseq",
        "--dpi-desync-badseq-increment=10000000",
        "--dpi-desync-repeats=8",
        f"--dpi-desync-split-seqovl-pattern={_FAKE_GGLE}",
        "--dpi-desync-fake-tls-mod=rnd,dupsid,sni=www.google.com",
    )


def _alt8_chain() -> list[str]:
    return _suite(
        "alt8",
        quic=_QUIC_TECH_COMBO,
        voice=_VOICE_TECH_COMBO,
        media=_tls_alt8(),
        google=_tls_alt8(),
        main=_tls_alt8() + (_FAKE_HTTP_MAXRU,),
    )


def _alt10_chain() -> list[str]:
    return _suite(
        "alt10",
        quic=_QUIC_TECH_COMBO,
        voice=_VOICE_TECH_COMBO,
        media=_tls_alt10(),
        google=_tls_alt10(),
        main=_tls_alt10() + (_FAKE_HTTP_MAXRU,),
    )


def _alt12_chain() -> list[str]:
    return _suite(
        "alt12",
        quic=_QUIC_TECH_ALT,
        voice=_VOICE_TECH_COMBO,
        media=_tls_alt12(),
        google=_tls_alt12(),
        main=_tls_alt12() + (_FAKE_HTTP_MAXRU,),
    )


def _simplefake_alt2_chain() -> list[str]:
    return _suite(
        "simplefake-alt2",
        quic=_QUIC_TECH_COMBO,
        voice=_VOICE_TECH_COMBO,
        media=_tls_simplefake_alt2(),
        google=_tls_simplefake_alt2(),
        main=_tls_simplefake_alt2() + (_FAKE_HTTP_MAXRU,),
    )


def _autotls_fake2_chain() -> list[str]:
    return _suite(
        "autotls-fake2",
        quic=_QUIC_TECH_ALT,
        voice=_VOICE_TECH_COMBO,
        media=_tls_autotls_fake2(),
        google=_tls_autotls_fake2(),
        main=_tls_autotls_fake2() + (_FAKE_HTTP_MAXRU,),
    )


def _autotls_fake3_chain() -> list[str]:
    return _suite(
        "autotls-fake3",
        quic=_QUIC_TECH_ALT,
        voice=_VOICE_TECH_COMBO,
        media=_tls_autotls_fake3(),
        google=_tls_autotls_fake3(),
        main=_tls_autotls_fake3() + (_FAKE_HTTP_MAXRU,),
    )


# --- v8 (02.12.2026): порт остальных батников пакета 1.10.4 ------------------
# Источник аргументов - сами батники zapret-discord-youtube 1.10.4 (старый
# winws-синтаксис, понимается нашим bol-van v72.13). Перенесены все восемь
# стратегий пакета, которых не было в PRESETS. Новые fake-файлы не нужны -
# берутся уже имеющиеся (хэши в zapret/VERSION.txt). GameFilter-профили
# (игры) по-прежнему не переносятся: игры идут через sing-box.

# ALT7: ipset-TCP-профиль на ОДНИХ SYN-данных - в эталоне без
# переупорядочивания, в отличие от ALT5 (syndata,multidisorder)
_SYNDATA_PLAIN = ("--dpi-desync=syndata",)


def _tls_general_alt() -> tuple[str, ...]:
    """general (ALT): fake+fakedsplit, нулевой паттерн, fooling=ts."""
    return (
        "--dpi-desync=fake,fakedsplit",
        "--dpi-desync-repeats=6",
        "--dpi-desync-fooling=ts",
        "--dpi-desync-fakedsplit-pattern=0x00",
        f"--dpi-desync-fake-tls={_FAKE_GGLE}",
    )


def _tls_general_alt_main() -> tuple[str, ...]:
    """Основной профиль general (ALT): stun + google фейки, fake-http."""
    return (
        "--dpi-desync=fake,fakedsplit",
        "--dpi-desync-repeats=6",
        "--dpi-desync-fooling=ts",
        "--dpi-desync-fakedsplit-pattern=0x00",
        f"--dpi-desync-fake-tls={_FAKE_STUN}",
        f"--dpi-desync-fake-tls={_FAKE_GGLE}",
        f"--dpi-desync-fake-http={_FAKE_SFERUM}",
    )


def _tls_alt3_google() -> tuple[str, ...]:
    """ALT3: fake+hostfakesplit под www.google.com (гугл/медиа)."""
    return (
        "--dpi-desync=fake,hostfakesplit",
        "--dpi-desync-fake-tls-mod=rnd,dupsid,sni=www.google.com",
        "--dpi-desync-hostfakesplit-mod=host=www.google.com,altorder=1",
        "--dpi-desync-fooling=ts",
    )


def _tls_alt3_main() -> tuple[str, ...]:
    """Основной профиль ALT3: тот же приём, но хост ya.ru + fake-http."""
    return (
        "--dpi-desync=fake,hostfakesplit",
        "--dpi-desync-fake-tls-mod=rnd,dupsid,sni=ya.ru",
        "--dpi-desync-hostfakesplit-mod=host=ya.ru,altorder=1",
        "--dpi-desync-fooling=ts",
        f"--dpi-desync-fake-http={_FAKE_SFERUM}",
    )


def _tls_alt6() -> tuple[str, ...]:
    """ALT6: чистый multisplit с наложением 681 - фейков нет вообще."""
    return (
        "--dpi-desync=multisplit",
        "--dpi-desync-split-seqovl=681",
        "--dpi-desync-split-pos=1",
        f"--dpi-desync-split-seqovl-pattern={_FAKE_GGLE}",
    )


def _tls_alt7() -> tuple[str, ...]:
    """ALT7: split по маркеру sniext+1 с наложением 679.

    split-pos=2,sniext+1 - дробление в начале поля SNI расширения TLS:
    DPI режет ровно там, где начинается домен, не разбирая остальное."""
    return (
        "--dpi-desync=multisplit",
        "--dpi-desync-split-pos=2,sniext+1",
        "--dpi-desync-split-seqovl=679",
        f"--dpi-desync-split-seqovl-pattern={_FAKE_GGLE}",
    )


# EXP: голос/STUN с фейками для НЕИЗВЕСТНОГО протокола - any-protocol
# разрешает вмешиваться в любой непустой пакет, cutoff обрезает по номеру
_VOICE_TECH_EXP = (
    "--dpi-desync=fake",
    "--dpi-desync-any-protocol=1",
    f"--dpi-desync-fake-discord={_FAKE_QUIC}",
    f"--dpi-desync-fake-discord={_FAKE_DISCORD}",
    f"--dpi-desync-fake-stun={_FAKE_DISCORD}",
    f"--dpi-desync-fake-unknown-udp={_FAKE_QUIC}",
    f"--dpi-desync-fake-unknown-udp={_FAKE_DISCORD}",
    "--dpi-desync-repeats=4",
    "--dpi-desync-cutoff=n4",
)


def _tls_exp_media() -> tuple[str, ...]:
    """EXP: fake+multisplit, наложение 681 с фейком google (как в ALT11)."""
    return (
        "--dpi-desync=fake,multisplit",
        "--dpi-desync-split-seqovl=681",
        "--dpi-desync-split-pos=1",
        "--dpi-desync-fooling=ts",
        "--dpi-desync-repeats=8",
        f"--dpi-desync-split-seqovl-pattern={_FAKE_GGLE}",
        f"--dpi-desync-fake-tls={_FAKE_GGLE}",
    )


def _tls_exp_google() -> tuple[str, ...]:
    """EXP: гугл-группа обычным hostfakesplit под www.google.com."""
    return (
        "--dpi-desync=hostfakesplit",
        "--dpi-desync-fooling=ts",
        "--dpi-desync-hostfakesplit-mod=host=www.google.com",
    )


def _tls_exp_main() -> tuple[str, ...]:
    """EXP: наложение 480 на STUN-паттерн, фейки sferum.ru."""
    return (
        "--dpi-desync=fake,multisplit",
        "--dpi-desync-split-seqovl=480",
        "--dpi-desync-split-pos=1",
        "--dpi-desync-fooling=ts",
        "--dpi-desync-repeats=4",
        f"--dpi-desync-split-seqovl-pattern={_FAKE_STUN2}",
        f"--dpi-desync-fake-tls={_FAKE_SFERUM}",
        f"--dpi-desync-fake-http={_FAKE_SFERUM}",
    )


def _tls_faketls_auto() -> tuple[str, ...]:
    """FAKE TLS AUTO: fake+multidisorder, два фейка TLS разом."""
    return (
        "--dpi-desync=fake,multidisorder",
        "--dpi-desync-split-pos=1,midsld",
        "--dpi-desync-repeats=11",
        "--dpi-desync-fooling=badseq",
        "--dpi-desync-fake-tls=0x00000000",
        "--dpi-desync-fake-tls=!",
        "--dpi-desync-fake-tls-mod=rnd,dupsid,sni=www.google.com",
    )


def _tls_simplefake() -> tuple[str, ...]:
    """SIMPLE FAKE: обычный fake с fooling=ts и фейком google-ClientHello."""
    return (
        "--dpi-desync=fake",
        "--dpi-desync-repeats=6",
        "--dpi-desync-fooling=ts",
        f"--dpi-desync-fake-tls={_FAKE_GGLE}",
    )


def _tls_simplefake_google() -> tuple[str, ...]:
    """SIMPLE FAKE: гугл-группа уходит hostfakesplit'ом (www.google.com)."""
    return (
        "--dpi-desync=hostfakesplit",
        "--dpi-desync-fooling=ts",
        "--dpi-desync-hostfakesplit-mod=host=www.google.com",
    )


def _tls_simplefake_alt() -> tuple[str, ...]:
    """SIMPLE FAKE ALT: badseq-increment=2 с ФАЙЛОВЫМ фейком google.

    alt8 делает то же, но берёт фейк из реального пакета (fake-tls-mod);
    здесь, как в эталоне, - готовый ClientHello из .bin."""
    return (
        "--dpi-desync=fake",
        "--dpi-desync-repeats=6",
        "--dpi-desync-fooling=badseq",
        "--dpi-desync-badseq-increment=2",
        f"--dpi-desync-fake-tls={_FAKE_GGLE}",
    )


def _tls_simplefake_alt_main() -> tuple[str, ...]:
    """Основной профиль SIMPLE FAKE ALT: stun2 + google + fake-http."""
    return (
        "--dpi-desync=fake",
        "--dpi-desync-repeats=6",
        "--dpi-desync-fooling=badseq",
        "--dpi-desync-badseq-increment=2",
        f"--dpi-desync-fake-tls={_FAKE_STUN2}",
        f"--dpi-desync-fake-tls={_FAKE_GGLE}",
        f"--dpi-desync-fake-http={_FAKE_SFERUM}",
    )


def _general_alt_chain() -> list[str]:
    """general-alt = реплика «general (ALT)» пакета 1.10.4 (7 профилей).

    fake+fakedsplit с нулевым паттерном: фейковый ClientHello google.com
    уходит перед дроблением, остальные сегменты портятся байтами 0x00."""
    return _suite(
        "general-alt",
        quic=_QUIC_TECH_COMBO,
        voice=_VOICE_TECH_COMBO,
        media=_tls_general_alt(),
        google=_tls_general_alt(),
        main=_tls_general_alt_main(),
    )


def _alt3_chain() -> list[str]:
    """alt3 = реплика «general (ALT3)» пакета 1.10.4 (7 профилей).

    hostfakesplit с подменой хоста: у гугл/медиа-группы www.google.com, у
    основного списка ya.ru - DPI видит безобидный SNI, реальный уходит
    следом целым (в combo то же, но с ozon.ru и md5sig)."""
    return _suite(
        "alt3",
        quic=_QUIC_TECH_COMBO,
        voice=_VOICE_TECH_COMBO,
        media=_tls_alt3_google(),
        google=_tls_alt3_google(),
        main=_tls_alt3_main(),
    )


def _alt6_chain() -> list[str]:
    """alt6 = реплика «general (ALT6)» пакета 1.10.4 (7 профилей).

    Наложение последовательностей 681 без единого фейка: DPI собирает
    наложенные байты в мусор, сервер получает оригинал."""
    return _suite(
        "alt6",
        quic=_QUIC_TECH_COMBO,
        voice=_VOICE_TECH_COMBO,
        media=_tls_alt6(),
        google=_tls_alt6(),
        main=_tls_alt6(),
    )


def _alt7_chain() -> list[str]:
    """alt7 = реплика «general (ALT7)» пакета 1.10.4 (7 профилей).

    Дробление по маркеру sniext+1 (вместо абсолютной позиции) - срабатывает
    на любом ClientHello, а не только на пакете нужной длины; ipset-профили
    на простом syndata, как в эталоне."""
    return _suite(
        "alt7",
        quic=_QUIC_TECH_COMBO,
        voice=_VOICE_TECH_COMBO,
        media=_tls_alt7(),
        google=_tls_alt7(),
        main=_tls_alt7(),
        ipset_tcp=_SYNDATA_PLAIN,
    )


def _exp_chain() -> list[str]:
    """exp = реплика «general (EXP)» пакета 1.10.4 (7 профилей).

    Единственная стратегия пакета с обработкой НЕИЗВЕСТНОГО протокола:
    голос/STUN ловится filter-l7=discord,stun,unknown и любым непустым
    пакетом (any-protocol), QUIC - с repeats=11, гугл - hostfakesplit,
    основной - наложением 480 на STUN-паттерн. В ipset-TCP-профиле
    исключён fonts.googleapis.com (как в эталоне)."""
    return _suite(
        "exp",
        quic=_QUIC_TECH_ALT,
        voice=_VOICE_TECH_EXP,
        media=_tls_exp_media(),
        google=_tls_exp_google(),
        main=_tls_exp_main(),
        voice_l7="discord,stun,unknown",
        ipset_tcp_extra=("--hostlist-exclude-domains=fonts.googleapis.com",),
    )


def _faketls_auto_chain() -> list[str]:
    """faketls-auto = реплика «general (FAKE TLS AUTO)» пакета 1.10.4.

    Тот же приём, что у нашей disorder-fake, но с ДВУМЯ фейками TLS разом
    (4 нулевых байта и стандартный «!»): DPI получает два отпечатка."""
    main = _tls_faketls_auto() + (f"--dpi-desync-fake-http={_FAKE_SFERUM}",)
    return _suite(
        "faketls-auto",
        quic=_QUIC_TECH_ALT,
        voice=_VOICE_TECH_COMBO,
        media=_tls_faketls_auto(),
        google=_tls_faketls_auto(),
        main=main,
    )


def _simplefake_chain() -> list[str]:
    """simplefake = реплика «general (SIMPLE FAKE)» пакета 1.10.4.

    Простейшая связка: фейк с ts на медиа/основном списке, а гугл-группа -
    hostfakesplit под www.google.com."""
    main = _tls_simplefake() + (f"--dpi-desync-fake-http={_FAKE_SFERUM}",)
    return _suite(
        "simplefake",
        quic=_QUIC_TECH_COMBO,
        voice=_VOICE_TECH_COMBO,
        media=_tls_simplefake(),
        google=_tls_simplefake_google(),
        main=main,
    )


def _simplefake_alt_chain() -> list[str]:
    """simplefake-alt = реплика «general (SIMPLE FAKE ALT)» 1.10.4."""
    return _suite(
        "simplefake-alt",
        quic=_QUIC_TECH_COMBO,
        voice=_VOICE_TECH_COMBO,
        media=_tls_simplefake_alt(),
        google=_tls_simplefake_alt(),
        main=_tls_simplefake_alt_main(),
    )


# --- v9 (09.12.2026): обновление под zapret-discord-youtube 2.0.0 ----------
# Источник: батники 2.0.0 (03.12.2026) на ядре zapret2. Переносим только
# приёмы, которые понимает наш winws v72.13: fake/fake-tls 0xHEX, ts и
# badseq-фулинг, multidisorder/split-pos с маркерами sld/endhost, seqovl,
# hostfakesplit, wssize. Lua-приёмы (--lua-desync, quic_upgrade,
# wssize-компенсация) не переносятся - их старый бинарь не умеет.

# QUIC 2.0.0: второй/третий Initial google.com вместо одного файла ALT9
_QUIC_TECH_2026 = (
    "--dpi-desync=fake",
    "--dpi-desync-repeats=6",
    f"--dpi-desync-fake-quic={_QUIC_GGLE2}",
    f"--dpi-desync-fake-quic={_QUIC_GGLE3}",
    "--ip-id=zero",
)

# голос 2.0.0 ALT14: к эталонному Discord-фейку добавлен QUIC-фейк
_VOICE_TECH_2026 = (
    "--dpi-desync=fake",
    "--dpi-desync-repeats=5",
    f"--dpi-desync-fake-discord={_QUIC_GGLE2}",
    f"--dpi-desync-fake-discord={_FAKE_DISCORD}",
)


def _tls_alt9_video() -> tuple[str, ...]:
    """ALT9 2.0.0: отдельный Googlevideo-профиль (видео YouTube)."""
    return (
        "--dpi-desync=fake,multidisorder",
        "--dpi-desync-split-pos=1,sld+2,midsld+2,endhost-3",
        "--dpi-desync-repeats=11",
        "--dpi-desync-fooling=ts",
        f"--dpi-desync-fake-tls={_ZERO4}",
        "--ip-id=zero",
    )


def _tls_alt14_youtube(ip_id: bool = True) -> tuple[str, ...]:
    """ALT14 2.0.0: zero4 + google-ClientHello#2, badseq + multidisorder."""
    return (
        "--dpi-desync=fake,multidisorder",
        "--dpi-desync-split-pos=1,sld+2,midsld+2,endhost-3",
        "--dpi-desync-repeats=11",
        "--dpi-desync-fooling=badseq",
        f"--dpi-desync-fake-tls={_ZERO4}",
        f"--dpi-desync-fake-tls={_FAKE_GGLE2}",
        *(["--ip-id=zero"] if ip_id else []),
    )


def _tls_alt14_media() -> tuple[str, ...]:
    """ALT14 2.0.0: фейк из реального ClientHello + multidisorder 1,midsld."""
    return (
        "--dpi-desync=fake,multidisorder",
        "--dpi-desync-split-pos=1,midsld",
        "--dpi-desync-repeats=7",
        "--dpi-desync-fooling=badseq",
        "--dpi-desync-fake-tls-mod=rnd,dupsid,sni=www.google.com",
        "--ip-id=zero",
    )


def _tls_alt14_main() -> tuple[str, ...]:
    """ALT14 2.0.0: stun2 + sochi_park, badseq + multidisorder 1,midsld."""
    return (
        "--dpi-desync=fake,multidisorder",
        "--dpi-desync-split-pos=1,midsld",
        "--dpi-desync-repeats=6",
        "--dpi-desync-fooling=badseq",
        f"--dpi-desync-fake-tls={_FAKE_STUN2}",
        f"--dpi-desync-fake-tls={_FAKE_SOCHI}",
        f"--dpi-desync-fake-http={_FAKE_SOCHI}",
    )


def _tls_alt11_2026_media() -> tuple[str, ...]:
    """ALT11 2.0.0: фейк google-ClientHello + seqovl 681 (медиа)."""
    return (
        "--dpi-desync=fake,multisplit",
        "--dpi-desync-split-pos=1",
        "--dpi-desync-split-seqovl=681",
        f"--dpi-desync-split-seqovl-pattern={_FAKE_GGLE}",
        "--dpi-desync-repeats=8",
        "--dpi-desync-fooling=ts",
        f"--dpi-desync-fake-tls={_FAKE_GGLE}",
    )


def _tls_alt11_2026_youtube(ip_id: bool = True) -> tuple[str, ...]:
    """ALT11 2.0.0: zero4 + ClientHello#3, seqovl 600 по sld/endhost."""
    return (
        "--dpi-desync=fake,multisplit",
        "--dpi-desync-split-pos=sld,sld+3,endhost-1",
        "--dpi-desync-split-seqovl=600",
        f"--dpi-desync-split-seqovl-pattern={_FAKE_GGLE3}",
        "--dpi-desync-repeats=7",
        "--dpi-desync-fooling=badseq",
        f"--dpi-desync-fake-tls={_ZERO4}",
        f"--dpi-desync-fake-tls={_FAKE_GGLE3}",
        *(["--ip-id=zero"] if ip_id else []),
    )


def _tls_alt11_2026_main() -> tuple[str, ...]:
    """ALT11 2.0.0: seqovl 661/sferum, двойной фейк stun2+sferum, ts."""
    return (
        "--dpi-desync=fake,multisplit",
        "--dpi-desync-split-pos=1",
        "--dpi-desync-split-seqovl=661",
        f"--dpi-desync-split-seqovl-pattern={_FAKE_SFERUM}",
        "--dpi-desync-repeats=8",
        "--dpi-desync-fooling=ts",
        f"--dpi-desync-fake-tls={_FAKE_STUN2}",
        f"--dpi-desync-fake-tls={_FAKE_SFERUM}",
        f"--dpi-desync-fake-http={_FAKE_SFERUM}",
    )


def _tls_autotls4_youtube(ip_id: bool = True) -> tuple[str, ...]:
    """FAKE TLS AUTO ALT4 2.0.0: авто-фейк + seqovl 600 по sld/endhost."""
    return (
        "--dpi-desync=fake,multisplit",
        "--dpi-desync-split-pos=sld,sld+3,endhost-1",
        "--dpi-desync-split-seqovl=600",
        f"--dpi-desync-split-seqovl-pattern={_FAKE_GGLE3}",
        "--dpi-desync-repeats=8",
        "--dpi-desync-fooling=badseq",
        "--dpi-desync-fake-tls-mod=rnd,dupsid,sni=www.google.com",
        *(["--ip-id=zero"] if ip_id else []),
    )


def _tls_autotls4_main() -> tuple[str, ...]:
    """FAKE TLS AUTO ALT4 2.0.0: zero4 + ClientHello#3 + multidisorder."""
    return (
        "--dpi-desync=fake,multidisorder",
        "--dpi-desync-split-pos=1,midsld",
        "--dpi-desync-repeats=11",
        "--dpi-desync-fooling=badseq",
        f"--dpi-desync-fake-tls={_ZERO4}",
        f"--dpi-desync-fake-tls={_FAKE_GGLE3}",
        f"--dpi-desync-fake-http={_FAKE_SFERUM}",
    )


def _tls_youtube_ws() -> tuple[str, ...]:
    """YouTube WS 2.0.0 (ws-disorder2): низкий wssize + multidisorder.

    2.0.0 делает это Lua-профилем googlevideo с --in-range; на старом winws
    то же даёт штатная --wssize=1:1 (hostlist фильтрует по IP-кэшу, а после
    ClientHello wssize снимается автоматически). Профиль - последний резерв:
    скорость загрузки видео ниже, зато часто чинит «крутится вечно».
    """
    return (
        "--ipcache-hostname=1",
        "--wssize=1:1",
        "--dpi-desync=multidisorder",
        "--dpi-desync-split-pos=1,sld+2,midsld+2,endhost-3",
        "--ip-id=zero",
    )


def _suite_yt(
    name: str,
    *,
    quic: tuple[str, ...],
    voice: tuple[str, ...],
    media: tuple[str, ...],
    googlevideo: tuple[str, ...],
    youtube: tuple[str, ...],
    main: tuple[str, ...],
) -> list[str]:
    """Восемь самодостаточных профилей как в 2.0.0 ALT9/ALT11/ALT14.

    Отличие от _suite (7 профилей): отдельный профиль Googlevideo.com -
    именно он в 2.0.0 чинит прогрузку видео YouTube, когда обычная
    youtube-группа (list-google) уже проходит, а ролики не играют.
    """
    return [
        f"--comment=vpl-{name}",
        *_WF,
        # 1. QUIC 443
        "--filter-udp=443",
        "--filter-l7=quic",
        *_HOSTS,
        *_IPSET_EXCL,
        *quic,
        # 2. Discord-голос / STUN
        "--new",
        "--filter-udp=19294-19344,50000-50100",
        "--filter-l7=discord,stun",
        *voice,
        # 3. discord.media на альт-портах
        "--new",
        "--filter-tcp=2053,2083,2087,2096,8443",
        "--hostlist-domains=discord.media",
        *_EXCLUDE,
        *media,
        # 4. Googlevideo (видео YouTube) - отдельный профиль 2.0.0
        "--new",
        "--filter-tcp=443",
        "--filter-l7=tls",
        "--hostlist-domains=googlevideo.com",
        *_EXCLUDE,
        *googlevideo,
        # 5. Google/YouTube группа
        "--new",
        "--filter-tcp=443",
        "--hostlist={LISTS}list-google.txt",
        "--ip-id=zero",
        *youtube,
        # 6. Основной список (дискорд и прочее) 80+443
        "--new",
        "--filter-tcp=80,443",
        *_HOSTS,
        *_IPSET_EXCL,
        *main,
        # 7. ipset: QUIC по IP
        "--new",
        "--filter-udp=443",
        "--ipset={LISTS}ipset-all.txt",
        *_EXCL_IPSET,
        *quic,
        # 8. ipset: TCP 80/443/8443 по IP
        "--new",
        "--filter-tcp=80,443,8443",
        "--ipset={LISTS}ipset-all.txt",
        *_EXCL_IPSET,
        *main,
    ]


def _alt9_2026_chain() -> list[str]:
    """alt9-2026 = обновлённый «general (ALT9)» пакета 2.0.0."""
    return _suite_yt(
        "alt9-2026",
        quic=_QUIC_TECH_2026,
        voice=_VOICE_TECH_COMBO,
        media=_hfs("www.google.com", "ts", 4),
        googlevideo=_tls_alt9_video(),
        youtube=_hfs("www.google.com", "ts", 4),
        main=_hfs("ozon.ru", "ts,md5sig", 4),
    )


def _alt11_2026_chain() -> list[str]:
    """alt11-2026 = обновлённый «general (ALT11)» пакета 2.0.0."""
    return _suite_yt(
        "alt11-2026",
        quic=_QUIC_TECH_2026,
        voice=_VOICE_TECH_COMBO,
        media=_tls_alt11_2026_media(),
        googlevideo=_tls_alt11_2026_youtube(),
        youtube=_tls_alt11_2026_youtube(ip_id=False),
        main=_tls_alt11_2026_main(),
    )


def _alt14_chain() -> list[str]:
    """alt14 = новая стратегия «general (ALT14)» пакета 2.0.0."""
    return _suite_yt(
        "alt14",
        quic=_QUIC_TECH_2026,
        voice=_VOICE_TECH_2026,
        media=_tls_alt14_media(),
        googlevideo=_tls_alt14_youtube(),
        youtube=_tls_alt14_youtube(ip_id=False),
        main=_tls_alt14_main(),
    )


def _autotls4_chain() -> list[str]:
    """autotls4 = «general (FAKE TLS AUTO ALT4)» пакета 2.0.0."""
    return _suite_yt(
        "autotls4",
        quic=_QUIC_TECH_2026,
        voice=_VOICE_TECH_COMBO,
        media=_tls_autotls4_youtube(),
        googlevideo=_tls_autotls4_youtube(),
        youtube=_tls_autotls4_youtube(ip_id=False),
        main=_tls_autotls4_main(),
    )


def _youtube_ws_chain() -> list[str]:
    """youtube-ws = режим YouTube WS пакета 2.0.0 на штатном wssize."""
    return _suite_yt(
        "youtube-ws",
        quic=_QUIC_TECH_COMBO,
        voice=_VOICE_TECH_COMBO,
        media=_hfs("www.google.com", "ts", 4),
        googlevideo=_tls_youtube_ws(),
        youtube=_hfs("www.google.com", "ts", 4),
        main=_hfs("ozon.ru", "ts,md5sig", 4),
    )


PRESETS: list[dict] = [
    {"name": "combo",         "args": _combo_chain()},
    # v9 (09.12.2026): свежие стратегии пакета 2.0.0 - сразу после combo,
    # чтобы автоподбор пробовал актуальные приёмы раньше старых
    {"name": "alt9-2026",     "args": _alt9_2026_chain()},
    {"name": "alt11-2026",    "args": _alt11_2026_chain()},
    {"name": "alt14",         "args": _alt14_chain()},
    {"name": "autotls4",      "args": _autotls4_chain()},
    {"name": "alt2",          "args": _alt2_chain()},
    {"name": "autotls",       "args": _autotls_chain()},
    {"name": "badseq",        "args": _badseq_chain()},
    # v7 (24.11.2026): новые варианты, проверенные на SNI-блокировке YouTube
    {"name": "alt8",          "args": _alt8_chain()},
    {"name": "alt10",         "args": _alt10_chain()},
    {"name": "alt12",         "args": _alt12_chain()},
    {"name": "simplefake-alt2", "args": _simplefake_alt2_chain()},
    {"name": "autotls-fake2", "args": _autotls_fake2_chain()},
    {"name": "autotls-fake3", "args": _autotls_fake3_chain()},
    # v8 (02.12.2026): порт остальных батников пакета 1.10.4
    {"name": "general-alt",  "args": _general_alt_chain()},
    {"name": "alt3",         "args": _alt3_chain()},
    {"name": "alt6",         "args": _alt6_chain()},
    {"name": "alt7",         "args": _alt7_chain()},
    {"name": "exp",          "args": _exp_chain()},
    {"name": "faketls-auto", "args": _faketls_auto_chain()},
    {"name": "simplefake",   "args": _simplefake_chain()},
    {"name": "simplefake-alt", "args": _simplefake_alt_chain()},
    {"name": "alt11",         "args": _alt11_chain()},
    {"name": "alt13",         "args": _alt13_chain()},
    {"name": "general",       "args": _chain("general", _tls_seqovl())},
    {"name": "fake",          "args": _chain("fake", _tls_fake())},
    {"name": "multisplit",    "args": _chain("multisplit", _tls_multisplit())},
    {"name": "disorder",      "args": _chain("disorder", _tls_disorder())},
    {"name": "disorder-fake", "args": _chain("disorder-fake", _tls_disorder_fake())},
    {"name": "hostfakesplit", "args": _chain("hostfakesplit", _tls_hostfakesplit())},
    {"name": "fakedsplit",    "args": _chain("fakedsplit", _tls_fakedsplit())},
    {"name": "headsplit",     "args": _chain("headsplit", _tls_headsplit())},
    {"name": "repeats",       "args": _chain("repeats", _tls_repeats())},
    # v9: YouTube WS - последний резерв (низкий wssize замедляет загрузку,
    # но часто чинит видео там, где обычные стратегии уже проходят)
    {"name": "youtube-ws",    "args": _youtube_ws_chain()},
    # v6: самый инвазивный (SYN-данные на весь IPv4 TCP) - последним,
    # чтобы обычные сайты не ломались, пока подбираются мягкие стратегии
    {"name": "syndata",       "args": _syndata_chain()},
]
