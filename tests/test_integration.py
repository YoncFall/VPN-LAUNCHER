# -*- coding: utf-8 -*-
"""Этап 5: оркестрация окна - порт обработчиков VPN.ps1 (offscreen).

Сеть: только локальная (TCP-сервер для пинга, файл подписки вместо HTTP);
диалоги подменяются записью (win._msg/_msg_confirm), state.json - во
временном каталоге, реестр прокси заглушен. Сверяем тексты статусов и
порядок операций с VPN.ps1 (строки указаны у тестов).

ВАЖНО: у тестов-методов обязан быть self (см. test_ui_widgets.py).
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from vpn_launcher.core import state as state_mod  # noqa: E402
from vpn_launcher.core.config import APP_MODE_EXCLUDE, APP_MODE_INCLUDE  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
SUB_FILE = FIXTURES / "subscription.txt"


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    """state.json - во временном каталоге; реестр прокси не трогаем."""
    monkeypatch.setattr(state_mod, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr("vpn_launcher.ui.window.set_proxy_off", lambda: None)
    monkeypatch.setattr("vpn_launcher.ui.window.set_proxy_on", lambda: None)


def _await(qapp: QApplication, pred, timeout: float = 5.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        qapp.processEvents()
        if pred():
            return True
        time.sleep(0.01)
    return False


def test_window_pos_arg_parses_and_fails_safe():
    """--window-pos из передачи окна: битый аргумент -> None (центр экрана)."""
    from vpn_launcher.ui.window import _window_pos_arg

    assert _window_pos_arg(["app", "--window-pos=10,20", "--autoconnect"]) == (10, 20)
    assert _window_pos_arg(["app", "--window-pos=bad"]) is None
    assert _window_pos_arg(["app", "--autoconnect"]) is None


@pytest.fixture
def win(qapp):
    from vpn_launcher.ui.window import MainWindow

    w = MainWindow()
    w._msgs: list = []
    w._confirms: list = []
    w._msg = lambda text, title="", icon="": w._msgs.append((text, title, icon))
    w._msg_confirm = lambda text, title="": (
        w._confirms.append((text, title)) or True
    )
    yield w
    w.tick.stop()
    w.zapret_tick.stop()
    w.watch_tick.stop()
    w.close()


# ---- исключения (VPN.ps1:226-302) -----------------------------------------


class TestExclusions:
    def test_add_appends_exe_and_saves(self, qapp, win):
        """Add-Excl (252-277): авто-.exe, пустой инпут выводится, state живёт."""
        win.picker_proc.setText("steam_thing")
        win._excl_add()
        assert win.list_excl.item_texts() == ["steam_thing.exe"]
        assert win.picker_proc.text() == ""
        assert win.lbl_status.text() == "Добавлено исключение: steam_thing.exe"
        assert win.state["appList"] == ["steam_thing.exe"]
        assert state_mod.load_state()["appList"] == ["steam_thing.exe"]
        assert win._msgs == []

    def test_add_duplicate_warns(self, qapp, win):
        """Items.Contains - регистрозависим (259)."""
        win.list_excl.add_item("a.exe")
        win.picker_proc.setText("a.exe")
        win._excl_add()
        assert win.list_excl.item_texts() == ["a.exe"]
        assert win.lbl_status.text() == "a.exe уже есть в списке"
        # другой регистр - Contains не видит дубль (баг 1.0.6, сохранён)
        win.picker_proc.setText("A.exe")
        win._excl_add()
        assert win.list_excl.item_texts() == ["a.exe", "A.exe"]

    def test_add_game_safe_case_insensitive(self, qapp, win):
        """GAME_SAFE `-contains` - регистронезависим (263)."""
        win.picker_proc.setText("StEaM.EXE")
        win._excl_add()
        assert win.list_excl.item_texts() == []
        assert win.lbl_status.text() == "StEaM.EXE и так исключён автоматически"

    def test_add_bad_name(self, qapp, win):
        """'^[\\w\\-. ]+\\.exe$' не проходит (258)."""
        win.picker_proc.setText("bad!name.exe")
        win._excl_add()
        assert win.list_excl.item_texts() == []
        assert win.lbl_status.text() == "Не похоже на имя процесса (.exe)"

    def test_add_empty_is_noop(self, qapp, win):
        win.picker_proc.setText("   ")
        win._excl_add()
        assert win.list_excl.item_texts() == []
        assert win.lbl_status.text() == "Готов"

    def test_picker_enter_adds(self, qapp, win):
        """Enter в поле = добавить (280-285)."""
        win.picker_proc.setText("game")
        win.picker_proc.submitted.emit()
        assert win.list_excl.item_texts() == ["game.exe"]

    def test_del_and_clr(self, qapp, win):
        """btnExclDel (286-290) / btnExclClr (291-297)."""
        win.list_excl.set_items(["a.exe", "b.exe"])
        win.list_excl.select_index(1)
        win._excl_del()
        assert win.list_excl.item_texts() == ["a.exe"]
        assert win.state["appList"] == ["a.exe"]
        win._excl_del()  # выделения больше нет - no-op
        assert win.list_excl.item_texts() == ["a.exe"]
        win._excl_clr()
        assert win.list_excl.item_texts() == []
        assert win.lbl_status.text() == "Список исключений очищен"
        assert state_mod.load_state()["appList"] == []


# ---- переключатель режима списка (новое, 30.09.2026) ------------------------


class TestAppModeSwitch:
    """«Исключения» ↔ «Только выбранные»: один список, две семантики.

    Дефолт обязан остаться режимом exclude (паритет с PS 1.0.6), включать
    include - только осознанным кликом; режим живёт отдельно от состава
    списка (state['appMode']), поэтому переключение не переписывает appList.
    """

    def test_default_is_exclude_with_ps_text(self, qapp, win):
        assert win._app_mode() == "exclude"
        assert win.radio_excl.checked() and not win.radio_vpnonly.checked()
        assert win.lbl_appsec.text() == "ИСКЛЮЧЕНИЯ"
        assert "Список процессов обновляется" in win.lbl_apps_hint.text()

    def test_switch_persists_and_rewrites_labels(self, qapp, win):
        win.radio_vpnonly.toggled.emit()
        assert win._app_mode() == "include"
        assert win.radio_vpnonly.checked() and not win.radio_excl.checked()
        assert win.lbl_appsec.text() == "ЧЕРЕЗ VPN"
        assert "Только выбранные" in win.lbl_apps_hint.text()
        assert win.state["appMode"] == "include"
        assert state_mod.load_state()["appMode"] == "include"
        # состав списка при переключении не трогаем
        win.list_excl.add_item("mygame.exe")
        win.radio_excl.toggled.emit()
        assert win._app_mode() == "exclude"
        assert win.lbl_appsec.text() == "ИСКЛЮЧЕНИЯ"
        assert win.state["appList"] == ["mygame.exe"]
        assert state_mod.load_state()["appMode"] == "exclude"

    def test_exclude_still_rejects_game_safe(self, qapp, win):
        """Поведение 1.0.6 не едет: в exclude игры исключены автоматически."""
        win.picker_proc.setText("steam")
        win._excl_add()
        assert win.list_excl.item_texts() == []
        assert win.lbl_status.text() == "steam.exe и так исключён автоматически"

    def test_include_allows_game_safe_names(self, qapp, win):
        """В include базовый список игр не участвует - запрет был бы ложью:
        пользователь вправе пустить Steam через VPN осознанно."""
        win.radio_vpnonly.toggled.emit()
        win.picker_proc.setText("StEaM.EXE")
        win._excl_add()
        assert win.list_excl.item_texts() == ["StEaM.EXE"]
        assert win.lbl_status.text() == "Добавлено в список через VPN: StEaM.EXE"
        assert state_mod.load_state()["appMode"] == "include"

    def test_include_clear_message_differs(self, qapp, win):
        win.radio_vpnonly.toggled.emit()
        win.list_excl.add_item("a.exe")
        win._excl_clr()
        assert win.list_excl.item_texts() == []
        assert win.lbl_status.text() == "Список процессов через VPN очищен"

    def test_restore_include_from_state(self, qapp, tmp_path):
        state_mod.save_state(
            {
                "subUrl": "https://sub.example/x",
                "mode": "tun",
                "selected": "",
                "appList": ["x.exe"],
                "appMode": "include",
                "lastNodes": [],
                "autoUrlTest": True,
            }
        )
        from vpn_launcher.ui.window import MainWindow

        w = MainWindow()
        try:
            assert w._app_mode() == "include"
            assert w.lbl_appsec.text() == "ЧЕРЕЗ VPN"
            assert w.list_excl.item_texts() == ["x.exe"]
        finally:
            w.close()

    def test_restore_state_without_app_mode_is_exclude(self, qapp, tmp_path):
        """Старый state.json без поля (формат PS 1.0.6) читается как раньше."""
        state_mod.save_state(
            {
                "subUrl": "",
                "mode": "tun",
                "selected": "",
                "appList": ["x.exe"],
                "lastNodes": [],
                "autoUrlTest": True,
            }
        )
        from vpn_launcher.ui.window import MainWindow

        w = MainWindow()
        try:
            assert w._app_mode() == "exclude"
            assert w.lbl_appsec.text() == "ИСКЛЮЧЕНИЯ"
            assert w.list_excl.item_texts() == ["x.exe"]
        finally:
            w.close()

    def test_empty_include_list_stops_connect_when_declined(self, qapp, win):
        """Пустой include даёт route.final=direct: туннель поднимется и не
        захватит ничего. Спрашиваем до UAC, а не после."""
        win.radio_vpnonly.toggled.emit()
        confirms: list = []
        win._msg_confirm = lambda text, title="": (
            confirms.append((text, title)) or False
        )
        win.nodes = [{"display": "a", "proto": "vless", "tag": "tag1"}]
        win.list_servers.set_nodes(win.nodes)
        win.list_servers.select_index(0)
        win.field_sub.setText("https://sub.example/x")
        win._connect_click()
        assert len(confirms) == 1 and "Список пуст" in confirms[0][0]
        assert win.lbl_status.text() == "Отменено: добавь процессы в список"
        assert win.btn_connect.isEnabled()

    def test_connect_passes_app_mode_to_config(self, qapp, win, monkeypatch):
        """Режим обязан дойти до сборки конфига, а не остаться в UI."""

        class FakeProc:
            pid = 4242

            def poll(self):
                return None

            def kill(self):
                pass

        seen: list = []

        def fake_build(nodes, sel, mode, apps, *a, **k):
            seen.append({"mode": mode, "apps": apps, "app_mode": k.get("app_mode")})
            return "cfg.json"

        monkeypatch.setattr("vpn_launcher.ui.window.is_elevated", lambda: True)
        monkeypatch.setattr(
            "vpn_launcher.ui.window.new_sing_box_config", fake_build
        )
        monkeypatch.setattr(
            "vpn_launcher.ui.window.test_sing_box_config", lambda p: (True, "")
        )
        monkeypatch.setattr(
            "vpn_launcher.ui.window.start_sing_box", lambda cfg, root: FakeProc()
        )
        ks_seen: list = []
        monkeypatch.setattr(
            "vpn_launcher.ui.window.install_kill_switch",
            lambda addrs, **k: ks_seen.append((list(addrs), k)) or True,
        )
        win.radio_vpnonly.toggled.emit()
        win.list_excl.add_item("mygame.exe")
        win.nodes = [{"display": "a", "proto": "vless", "tag": "tag1"}]
        win.list_servers.set_nodes(win.nodes)
        win.list_servers.select_index(0)
        win.field_sub.setText("https://sub.example/x")

        win._connect_click()

        assert seen and seen[0]["app_mode"] == "include"
        assert seen[0]["mode"] == "tun"
        assert seen[0]["apps"] == ["mygame.exe"]
        assert "ПОДКЛЮЧЕНО" in win.lbl_status.text()
        # 02.10.2026: kill switch получает тот же список, что и маршрутизация
        assert ks_seen and ks_seen[0][1]["app_mode"] == "include"
        assert ks_seen[0][1]["app_names"] == ["mygame.exe"]


# ---- пикер: браузеры в списке всегда (30.09.2026, по просьбе) ---------------


class TestPickerBrowsers:
    """Edge в списке исключений: статические браузеры + поиск по подстроке.

    Fill-ProcCombo (порт 1.0.6) кладёт в пикер только запущенные процессы,
    а фильтр был префиксным: закрытый Edge не появлялся вовсе, а запущенный
    (msedge.exe) не находился по слову «edge» - браузер в исключения было
    не подобрать. Теперь в источнике всегда лежат PICKER_EXTRA_APPS, а
    фильтр ищет по подстроке (picker.py::_filter_popup).
    """

    def test_msedge_always_in_source(self, qapp, win):
        assert "msedge.exe" in win.picker_proc.item_source

    def test_typing_edge_shows_msedge(self, qapp, win):
        win.picker_proc.setText("edge")
        win.picker_proc._filter_popup()
        pop = win.picker_proc._pop
        texts = [
            pop.list.model().item(i).text() for i in range(pop.item_count())
        ]
        assert "msedge.exe" in texts

    def test_browsers_merge_sorted_with_running(self, qapp, win):
        # запущенные не теряются, дубликаты схлопнуты, порядок как в PS Sort
        items = win.picker_proc.item_source
        assert "chrome.exe" in items and "firefox.exe" in items
        assert items == sorted(items, key=str.casefold)
        assert len({i.casefold() for i in items}) == len(items)


# ---- загрузка подписки (VPN.ps1:120-156) -----------------------------------


class TestLoad:
    def test_load_local_file(self, qapp, win):
        win.field_sub.setText(str(SUB_FILE))
        assert win._load_click() is True
        assert _await(qapp, lambda: win._loader is None)
        assert len(win.nodes) == 16
        assert win.lbl_status.text() == "Серверов загружено: 16"
        assert win.list_servers.item_texts() == [
            str(n["display"]) for n in win.nodes
        ]
        assert win.btn_load.isEnabled()
        assert win.state["subUrl"] == str(SUB_FILE)
        assert state_mod.load_state()["subUrl"] == str(SUB_FILE)

    def test_load_empty_url_shows_msg(self, qapp, win):
        assert win._load_click() is False
        assert win._msgs == [("Вставь ссылку на подписку.", "", "")]
        assert win.lbl_status.text() == "Готов"

    def test_load_error(self, qapp, win):
        win.field_sub.setText(str(FIXTURES / "no-such-subscription.txt"))
        assert win._load_click() is True
        assert _await(qapp, lambda: win._loader is None)
        assert win.nodes == []
        assert win.lbl_status.text() == "Ошибка загрузки"
        assert win._msgs and win._msgs[0][1] == "VPN ЛАУНЧЕР BY @YoncFALL"
        assert win._msgs[0][2] == "error"
        assert win.btn_load.isEnabled()


# ---- пинг (VPN.ps1:379-436) ------------------------------------------------


class TestPing:
    @pytest.fixture
    def local_server(self):
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(8)
        port = srv.getsockname()[1]
        stop = threading.Event()

        def loop() -> None:
            while not stop.is_set():
                try:
                    c, _ = srv.accept()
                    c.close()
                except OSError:
                    return

        t = threading.Thread(target=loop, daemon=True)
        t.start()
        yield port
        stop.set()
        srv.close()

    def test_ping_local_node(self, qapp, win, local_server):
        node = {
            "display": "local",
            "proto": "vless",
            "tag": "t-local",
            "server": "127.0.0.1",
            "server_port": local_server,
        }
        win.nodes = [node]
        win.list_servers.set_nodes(win.nodes)
        win._ping_click()
        assert win.btn_ping.isEnabled() is False
        # на время проверки нижняя LED горит жёлтым (по просьбе - README)
        assert win.led_status.state() == "warn"
        assert not win.led_status._pulse
        assert _await(qapp, lambda: win._pinger is None)
        assert win.list_servers.pings["t-local"] >= 0
        text = win.lbl_status.text()
        assert text.startswith("Пинг готов: 1 из 1 доступны")
        assert "лучший" in text
        assert win.btn_ping.isEnabled()
        # после проверки жёлтая плавно погасла (офлайн - светиться незачем)
        assert _await(qapp, lambda: not win.led_status.is_lit())
        assert win.led_status.state() == "off"

    def test_ping_restores_green_when_connected(self, qapp, win, local_server):
        """Онлайн: после пинга LED возвращается в зелёную пульсацию."""

        class FakeProc:
            pid = 4242

            def poll(self):
                return None

            def kill(self):
                pass

        win.proc = FakeProc()
        win.led_status.light_up("ok", pulse=True)
        node = {
            "display": "local",
            "proto": "vless",
            "tag": "t-local",
            "server": "127.0.0.1",
            "server_port": local_server,
        }
        win.nodes = [node]
        win.list_servers.set_nodes(win.nodes)
        win._ping_click()
        assert win.led_status.state() == "warn"
        assert _await(qapp, lambda: win._pinger is None)
        assert _await(qapp, lambda: win.led_status.state() == "ok")
        assert win.led_status._pulse
        win.proc = None  # без него teardown не трогает замоканный процесс

    def test_ping_without_nodes(self, qapp, win):
        """382-385: 'Сначала загрузи подписку.'."""
        win._ping_click()
        assert win._msgs == [("Сначала загрузи подписку.", "", "")]

    def test_ping_running_is_reentrant_guard(self, qapp, win):
        """381: пока джоб крутится - повторный клик no-op."""
        win.nodes = [{"display": "x", "proto": "vless", "tag": "x",
                      "server": "192.0.2.1", "server_port": 9}]  # TEST-NET, таймаут
        win.list_servers.set_nodes(win.nodes)
        win._ping_click()
        first = win._pinger
        assert first is not None
        win._ping_click()  # второй клик игнорируется
        assert win._pinger is first
        first.cancel()
        _await(qapp, lambda: win._pinger is None, timeout=10)


# ---- вспомогательные списки (VPN.ps1:313-327) ------------------------------


class TestLists:
    def test_selected_tags_and_app_list(self, qapp, win):
        assert win._selected_tags() == []
        win.nodes = [
            {"display": "a", "proto": "vless", "tag": "tag1"},
            {"display": "b", "proto": "vmess", "tag": "tag2"},
        ]
        win.list_servers.set_nodes(win.nodes)
        win.list_servers.select_index(1)
        assert win._selected_tags() == ["tag2"]
        win.list_servers.select_index(99)  # вне диапазона
        assert win._selected_tags() == []
        win.list_excl.set_items([" a.exe ", "", "b.exe"])
        assert win._app_list() == ["a.exe", "b.exe"]


# ---- восстановление состояния (VPN.ps1:111, 180-184, 653) ------------------


class TestRestore:
    def test_restore_from_state(self, qapp, tmp_path):
        state_mod.save_state(
            {
                "subUrl": "https://sub.example/x",
                "mode": "proxy",
                "selected": "",
                "appList": ["x.exe"],
                "lastNodes": [],
                "autoUrlTest": True,
            }
        )
        from vpn_launcher.ui.window import MainWindow

        w = MainWindow()
        assert w.field_sub.text() == "https://sub.example/x"
        assert w.radio_proxy.checked() and not w.radio_tun.checked()
        assert w.list_excl.item_texts() == ["x.exe"]
        assert w.lbl_status.text() == "Готов"
        # заголовок с пометкой админа только при повышенных правах (653)
        assert w.windowTitle().startswith("VPN ЛАУНЧЕР BY @YoncFALL")
        w.close()


# ---- подключение (VPN.ps1:458-575) -----------------------------------------


class TestConnect:
    def test_connect_without_nodes(self, qapp, win):
        win._connect_click()
        assert win._msgs == [("Сначала загрузи подписку.", "", "")]

    def test_testcfg_without_nodes(self, qapp, win):
        win._testcfg_click()
        assert win._msgs == [("Сначала загрузи подписку.", "", "")]

    def test_tun_elevation_cancelled(self, qapp, win, monkeypatch):
        """2.1.4: окно-подтверждение перед UAC убрано (просьба 01.10).

        Пользователь отказывается в СИСТЕМНОМ UAC-диалоге Windows ->
        'Отменено', state уже сохранён, кнопка возвращается в строй.
        """
        monkeypatch.setattr("vpn_launcher.ui.window.is_elevated", lambda: False)

        def uac_cancelled(args):
            raise OSError(
                "elevation failed: ShellExecuteW rc=1223 (UAC cancelled)"
            )

        monkeypatch.setattr(
            "vpn_launcher.ui.window.relaunch_elevated", uac_cancelled
        )
        # своё окно перед UAC больше не показываем - юзер видит только Windows
        win._msg_confirm = lambda text, title="": pytest.fail(
            "окно-подтверждение перед UAC убрано в 2.1.4"
        )
        win.nodes = [{"display": "a", "proto": "vless", "tag": "tag1"}]
        win.list_servers.set_nodes(win.nodes)
        win.list_servers.select_index(0)
        win.field_sub.setText("https://sub.example/x")
        win._connect_click()
        assert win.lbl_status.text() == "Отменено - подключение не выполнено"
        assert win.btn_connect.isEnabled()
        saved = state_mod.load_state()
        assert saved["mode"] == "tun"
        assert saved["selected"] == "tag1"
        assert saved["subUrl"] == "https://sub.example/x"

    def test_tun_elevation_failure_is_not_cancel(self, qapp, win, monkeypatch):
        """Сбой повышения прав (rc не 1223) -> 'Не удалось', не 'Отменено'."""
        monkeypatch.setattr("vpn_launcher.ui.window.is_elevated", lambda: False)

        def failed(args):
            raise OSError("elevation failed: ShellExecuteW rc=5")

        monkeypatch.setattr("vpn_launcher.ui.window.relaunch_elevated", failed)
        win.nodes = [{"display": "a", "proto": "vless", "tag": "tag1"}]
        win.list_servers.set_nodes(win.nodes)
        win.list_servers.select_index(0)
        win.field_sub.setText("https://sub.example/x")
        win._connect_click()
        assert (
            win.lbl_status.text() == "Не удалось получить права администратора"
        )
        assert win.btn_connect.isEnabled()

    @pytest.mark.parametrize("shown", [True, False])
    def test_tun_elevation_hands_window_over(self, qapp, win, monkeypatch, shown):
        """Бесшовная передача окна (по просьбе: окно не должно исчезать).

        Порядок: событие -> спавн нового с --window-pos -> ожидание сигнала
        (new window показано) -> освобождение события -> close старого.
        Даже если сигнал не пришёл (shown=False, таймаут), старое окно
        всё равно закрывается - как раньше.
        """
        events: list = []
        monkeypatch.setattr("vpn_launcher.ui.window.is_elevated", lambda: False)
        win._msg_confirm = lambda text, title="": pytest.fail(
            "окно-подтверждение перед UAC убрано в 2.1.4"
        )
        win.nodes = [{"display": "a", "proto": "vless", "tag": "tag1"}]
        win.list_servers.set_nodes(win.nodes)
        win.list_servers.select_index(0)
        win.field_sub.setText("https://sub.example/x")
        monkeypatch.setattr(
            "vpn_launcher.ui.window.create_window_shown_event", lambda: 111
        )
        monkeypatch.setattr(
            "vpn_launcher.ui.window.relaunch_elevated",
            lambda args: events.append(("relaunch", list(args))),
        )
        monkeypatch.setattr(
            "vpn_launcher.ui.window.wait_window_shown",
            lambda h, timeout_ms=0, pump=None: events.append(("wait", h)) or shown,
        )
        monkeypatch.setattr(
            "vpn_launcher.ui.window.release_window_shown_event",
            lambda h: events.append(("release", h)),
        )
        monkeypatch.setattr(win, "close", lambda: events.append(("close",)))
        # видимое окно HTML-интерфейса: позиция берётся у него, а не у
        # скрытого движка (тот остаётся в 0,0 - см. _visible_window)
        from PySide6.QtCore import QPoint

        class _FakeVisible:
            def pos(self) -> QPoint:
                return QPoint(300, 400)

        win.web_window = _FakeVisible()
        win._connect_click()
        assert [e[0] for e in events] == ["relaunch", "wait", "release", "close"]
        rel_args = events[0][1]
        assert rel_args[0] == "--autoconnect"
        assert rel_args[1] == "--window-pos=300,400", rel_args
        assert win.lbl_status.text() == "Запуск с правами администратора..."

    def test_disconnect(self, qapp, win):
        """btnDisconnect (577-589); лампочки гаснут плавно (по просьбе)."""
        win.btn_connect.setEnabled(False)
        win.btn_disconnect.setEnabled(True)
        win.lbl_egress.setText("Внешний IP: 9.9.9.9")
        win.tick.start()
        win.led_status.light_up("ok", pulse=True)
        win.titlebar.led.light_up("ok", pulse=False)
        win._disconnect_click()
        assert win.lbl_status.text() == "Отключено"
        assert win.lbl_egress.text() == ""
        assert win.btn_connect.isEnabled() and not win.btn_disconnect.isEnabled()
        assert not win.tick.isActive()
        assert win.proc is None
        # плавное гашение обеих лампочек до полного off
        assert _await(
            qapp,
            lambda: not win.led_status.is_lit() and not win.titlebar.led.is_lit(),
        )
        assert win.led_status.state() == "off"
        assert win.titlebar.led.state() == "off"

    def test_connect_success_lights_leds(self, qapp, win, monkeypatch):
        """ПОДКЛЮЧЕНО -> нижняя LED пульсирует, верхняя горит (README-отклонение).

        Движок замокан; внутри _connect_click работает Start-Sleep -Seconds 3,
        поэтому тест занимает ~3с.
        """

        class FakeProc:
            pid = 4242

            def poll(self):
                return None

            def kill(self):
                pass

        monkeypatch.setattr("vpn_launcher.ui.window.is_elevated", lambda: True)
        monkeypatch.setattr(
            "vpn_launcher.ui.window.new_sing_box_config",
            lambda *a, **k: "cfg.json",
        )
        monkeypatch.setattr(
            "vpn_launcher.ui.window.test_sing_box_config", lambda p: (True, "")
        )
        monkeypatch.setattr(
            "vpn_launcher.ui.window.start_sing_box", lambda cfg, root: FakeProc()
        )
        win.nodes = [{"display": "a", "proto": "vless", "tag": "tag1"}]
        win.list_servers.set_nodes(win.nodes)
        win.list_servers.select_index(0)
        win.field_sub.setText("https://sub.example/x")

        win._connect_click()

        assert "ПОДКЛЮЧЕНО" in win.lbl_status.text()
        assert win.led_status.state() == "ok"
        assert win.led_status._pulse, "нижняя должна пульсировать"
        assert win.titlebar.led.state() == "ok"
        assert not win.titlebar.led._pulse, "верхняя горит ровно"
        assert win.btn_disconnect.isEnabled()
        assert win.tick.isActive()

    def test_connect_purges_config_and_installs_kill_switch(
        self, qapp, win, monkeypatch, tmp_path
    ):
        """Безопасность 01.10.2026: config.json удаляется сразу после старта
        движка (креды нод не живут на диске), kill switch вешается с адресами
        TUN из этого конфига, «Отключить» снимает фильтры.
        """

        class FakeProc:
            pid = 4242

            def poll(self):
                return None

            def kill(self):
                pass

        cfg_path = tmp_path / "config.json"
        cfg_path.write_text(
            json.dumps(
                {
                    "inbounds": [
                        {"type": "tun", "address": ["172.19.0.1/30", "fdfe::1/64"]}
                    ]
                }
            ),
            encoding="utf-8",
        )
        ks_calls: list = []
        monkeypatch.setattr("vpn_launcher.ui.window.is_elevated", lambda: True)
        monkeypatch.setattr(
            "vpn_launcher.ui.window.new_sing_box_config",
            lambda *a, **k: str(cfg_path),
        )
        monkeypatch.setattr(
            "vpn_launcher.ui.window.test_sing_box_config", lambda p: (True, "")
        )
        monkeypatch.setattr(
            "vpn_launcher.ui.window.start_sing_box", lambda cfg, root: FakeProc()
        )
        monkeypatch.setattr(
            "vpn_launcher.ui.window.install_kill_switch",
            lambda addrs, **k: ks_calls.append(addrs) or True,  # фильтры повесились
        )
        win.radio_tun.set_checked(True)
        win.nodes = [{"display": "a", "proto": "vless", "tag": "tag1"}]
        win.list_servers.set_nodes(win.nodes)
        win.list_servers.select_index(0)
        win.field_sub.setText("https://sub.example/x")

        win._connect_click()

        assert "ПОДКЛЮЧЕНО" in win.lbl_status.text()
        assert not cfg_path.exists(), "config.json обязан быть удалён после старта"
        assert win._sb_cfg_data is not None, "конфиг должен жить в памяти"
        assert ks_calls == [["172.19.0.1/30", "fdfe::1/64"]], (
            "kill switch получает адреса TUN из конфига"
        )

        # «Отключить» снимает kill switch и чистит памятный конфиг
        removed: list = []
        monkeypatch.setattr(
            "vpn_launcher.ui.window.remove_kill_switch", lambda: removed.append(1)
        )
        stale = Path(win._sb_cfg)
        stale.write_text("{}", encoding="utf-8")  # сирота после автоперезапуска
        win._disconnect_click()
        assert removed == [1]
        assert not stale.exists(), "«Отключить» удаляет config.json-сироту"
        assert win._sb_cfg_data is None

    def test_connect_failure_purges_config(self, qapp, win, monkeypatch, tmp_path):
        """Сбой подключения не оставляет config.json с кредами (S2, 01.10.2026).

        Было: файл уже записан, исключение (check не прошёл/движок умер)
        уходило в except БЕЗ purge - сирота лежала до следующего запуска.
        """
        cfg_path = tmp_path / "config.json"
        cfg_path.write_text("{}", encoding="utf-8")
        monkeypatch.setattr("vpn_launcher.ui.window.is_elevated", lambda: True)
        monkeypatch.setattr(
            "vpn_launcher.ui.window.new_sing_box_config",
            lambda *a, **k: str(cfg_path),
        )
        monkeypatch.setattr(
            "vpn_launcher.ui.window.test_sing_box_config", lambda p: (False, "boom")
        )
        win.radio_tun.set_checked(True)
        win.nodes = [{"display": "a", "proto": "vless", "tag": "tag1"}]
        win.list_servers.set_nodes(win.nodes)
        win.list_servers.select_index(0)
        win.field_sub.setText("https://sub.example/x")

        win._connect_click()

        assert "Не удалось подключиться" in win.lbl_status.text()
        assert not cfg_path.exists(), "после сбоя креды не должны остаться на диске"
        assert win._sb_cfg is None and win._sb_cfg_data is None
        assert win._msgs and win._msgs[0][2] == "error"

    def test_connect_failure_after_proxy_on_clears_proxy(
        self, qapp, win, monkeypatch, tmp_path
    ):
        """S2-прокси: сбой ПОСЛЕ включения прокси снимает наш ProxyServer.

        Было: set_proxy_on() отработал, исключение уходило в except без
        set_proxy_off - в HKCU оставался наш прокси на живой порт выключенного
        движка (часть приложений без интернета, пока пользователь не отключит).
        """
        cfg_path = tmp_path / "config.json"
        cfg_path.write_text("{}", encoding="utf-8")
        off: list = []
        monkeypatch.setattr(
            "vpn_launcher.ui.window.set_proxy_off", lambda: off.append(1)
        )
        monkeypatch.setattr("vpn_launcher.ui.window.is_elevated", lambda: True)
        monkeypatch.setattr(
            "vpn_launcher.ui.window.new_sing_box_config",
            lambda *a, **k: str(cfg_path),
        )
        monkeypatch.setattr(
            "vpn_launcher.ui.window.test_sing_box_config", lambda p: (True, "")
        )

        class FakeProc:
            pid = 4242

            def poll(self):
                return None

            def kill(self):
                pass

        monkeypatch.setattr(
            "vpn_launcher.ui.window.start_sing_box", lambda cfg, root: FakeProc()
        )

        def boom(*_a, **_k):
            raise RuntimeError("led broken")

        # исключение ПОСЛЕ set_proxy_on: падает свет лампочки (630 в window.py)
        monkeypatch.setattr(win.led_status, "light_up", boom)
        win.radio_tun.set_checked(False)  # _mode() смотрит только на radio_tun
        win.radio_proxy.set_checked(True)
        win.nodes = [{"display": "a", "proto": "vless", "tag": "tag1"}]
        win.list_servers.set_nodes(win.nodes)
        win.list_servers.select_index(0)
        win.field_sub.setText("https://sub.example/x")

        win._connect_click()

        assert "Не удалось подключиться" in win.lbl_status.text()
        assert off == [1], "наш системный прокси обязан сниматься при сбое"

    def test_connect_failure_after_start_stops_engine(
        self, qapp, win, monkeypatch, tmp_path
    ):
        """Сбой подключения не оставляет уже запущенный движок.

        Отклонение от 1.0.6 (VPN.ps1:568-574 там молчит), снято по явному
        решению «фулл-защита» (01.10.2026): раньше except гасил прокси,
        фильтры и конфиг, но sing-box работал до следующего старта - чужой
        TUN/порты и «address already in use» у нового подключения.
        """
        cfg_path = tmp_path / "config.json"
        cfg_path.write_text("{}", encoding="utf-8")
        off: list = []
        stops: list = []
        monkeypatch.setattr(
            "vpn_launcher.ui.window.set_proxy_off", lambda: off.append(1)
        )
        monkeypatch.setattr("vpn_launcher.ui.window.set_proxy_on", lambda: None)
        monkeypatch.setattr("vpn_launcher.ui.window.is_elevated", lambda: True)
        monkeypatch.setattr(
            "vpn_launcher.ui.window.new_sing_box_config",
            lambda *a, **k: str(cfg_path),
        )
        monkeypatch.setattr(
            "vpn_launcher.ui.window.test_sing_box_config", lambda p: (True, "")
        )

        class FakeProc:
            pid = 4242

            def poll(self):
                return None

            def kill(self):
                pass

        monkeypatch.setattr(
            "vpn_launcher.ui.window.start_sing_box", lambda cfg, root: FakeProc()
        )
        monkeypatch.setattr(
            "vpn_launcher.ui.window.stop_sing_box", lambda p: stops.append(p)
        )

        def boom(*_a, **_k):
            raise RuntimeError("led broken")

        # исключение ПОСЛЕ старта движка и включения прокси (падает свет)
        monkeypatch.setattr(win.led_status, "light_up", boom)
        win.radio_tun.set_checked(False)  # _mode() смотрит только на radio_tun
        win.radio_proxy.set_checked(True)
        win.nodes = [{"display": "a", "proto": "vless", "tag": "tag1"}]
        win.list_servers.set_nodes(win.nodes)
        win.list_servers.select_index(0)
        win.field_sub.setText("https://sub.example/x")

        win._connect_click()

        assert "Не удалось подключиться" in win.lbl_status.text()
        assert len(stops) == 1 and win.proc is None, "движок обязан остановиться"
        assert off == [1], "прокси при этом снимается как раньше"
        assert not cfg_path.exists(), "конфиг не остаётся"

    @staticmethod
    def _ks_decline_mocks(monkeypatch, tmp_path):
        """Общая обвязка: TUN-подключение, kill switch не установился."""
        cfg_path = tmp_path / "config.json"
        cfg_path.write_text(
            json.dumps(
                {"inbounds": [{"type": "tun", "address": ["172.19.0.1/30"]}]}
            ),
            encoding="utf-8",
        )

        class FakeProc:
            pid = 4242

            def poll(self):
                return None

            def kill(self):
                pass

        monkeypatch.setattr("vpn_launcher.ui.window.is_elevated", lambda: True)
        monkeypatch.setattr(
            "vpn_launcher.ui.window.new_sing_box_config",
            lambda *a, **k: str(cfg_path),
        )
        monkeypatch.setattr(
            "vpn_launcher.ui.window.test_sing_box_config", lambda p: (True, "")
        )
        monkeypatch.setattr(
            "vpn_launcher.ui.window.start_sing_box", lambda cfg, root: FakeProc()
        )
        monkeypatch.setattr(
            "vpn_launcher.ui.window.install_kill_switch",
            lambda addrs, **k: False,
        )
        stops: list = []
        removed: list = []
        monkeypatch.setattr(
            "vpn_launcher.ui.window.stop_sing_box", lambda p: stops.append(p)
        )
        monkeypatch.setattr(
            "vpn_launcher.ui.window.remove_kill_switch", lambda: removed.append(1)
        )
        return cfg_path, stops, removed

    def test_kill_switch_failed_declined_cancels_connect(
        self, qapp, win, monkeypatch, tmp_path
    ):
        """S6: kill switch не установился -> «Нет» = честная отмена.

        Было: TUN подключался молча без защиты (только запись в лог) - тихая
        утечка при обрыве движка. Теперь: отмена, движок остановлен,
        частичные фильтры сняты, статус говорит причину.
        """
        cfg_path, stops, removed = self._ks_decline_mocks(monkeypatch, tmp_path)
        win._msg_confirm = lambda text, title="": (
            win._confirms.append((text, title)) or False
        )
        win.radio_tun.set_checked(True)
        win.nodes = [{"display": "a", "proto": "vless", "tag": "tag1"}]
        win.list_servers.set_nodes(win.nodes)
        win.list_servers.select_index(0)
        win.field_sub.setText("https://sub.example/x")

        win._connect_click()

        assert "ПОДКЛЮЧЕНО" not in win.lbl_status.text()
        assert "Отменено: kill switch не установлен" in win.lbl_status.text()
        assert len(stops) == 1 and win.proc is None, "движок должен остановиться"
        assert removed, "частичные фильтры должны сниматься"
        assert win.btn_connect.isEnabled() and not win.btn_disconnect.isEnabled()
        assert not win.tick.isActive()
        assert win._confirms and "kill switch" in win._confirms[0][0].lower()
        assert not win._msgs, "отмена - не ошибка, лишний диалог не нужен"
        assert not cfg_path.exists(), "config.json должен быть удалён"
        assert win._sb_cfg is None and win._sb_cfg_data is None

    def test_kill_switch_failed_accepted_continues(
        self, qapp, win, monkeypatch, tmp_path
    ):
        """S6: «Да» в том же диалоге = осознанное продолжение без защиты."""
        self._ks_decline_mocks(monkeypatch, tmp_path)
        win._msg_confirm = lambda text, title="": (
            win._confirms.append((text, title)) or True
        )
        win.radio_tun.set_checked(True)
        win.nodes = [{"display": "a", "proto": "vless", "tag": "tag1"}]
        win.list_servers.set_nodes(win.nodes)
        win.list_servers.select_index(0)
        win.field_sub.setText("https://sub.example/x")

        win._connect_click()

        assert "ПОДКЛЮЧЕНО" in win.lbl_status.text()
        assert win._confirms and "БЕЗ защиты" in win._confirms[0][0]

    def test_restart_rewrites_config_from_memory(self, qapp, win, monkeypatch):
        """Автоперезапуск пересоздаёт config.json из памяти и снова удаляет."""

        class AliveProc:
            pid = 777

            def poll(self):
                return None

            def kill(self):
                pass

        rewrites: list = []
        purges: list = []
        monkeypatch.setattr(
            "vpn_launcher.ui.window.start_sing_box", lambda cfg, root: AliveProc()
        )
        monkeypatch.setattr(
            "vpn_launcher.ui.window.write_config",
            lambda data, path=None: rewrites.append((data, path)),
        )
        monkeypatch.setattr(
            "vpn_launcher.ui.window.purge_config_file",
            lambda path=None: purges.append(path),
        )
        win._sb_cfg = "c.json"
        win._sb_cfg_data = {"inbounds": [{"type": "tun", "address": ["172.19.0.1/30"]}]}

        assert win._restart_sing_box() is True
        assert rewrites == [
            (win._sb_cfg_data, "c.json")
        ], "конфиг восстановлен из памяти, а не с диска"
        assert purges == ["c.json"], "после успешного рестарта файл снова удалён"
        win._sb_cfg = None
        win._sb_cfg_data = None
        win.proc = None

    def test_failed_restart_purges_config(self, qapp, win, monkeypatch):
        """Сбой автоперезапуска не оставляет config.json с кредами (S2).

        Было: три ранних return False (OSError, падение на старте, «Отключить»
        во время перезапуска) миновали purge - после каждой неудачной попытки
        (до 3) файл лежал на диске.
        """
        purges: list = []
        rewrites: list = []
        monkeypatch.setattr(
            "vpn_launcher.ui.window.write_config",
            lambda data, path=None: rewrites.append(path),
        )
        monkeypatch.setattr(
            "vpn_launcher.ui.window.purge_config_file",
            lambda path=None: purges.append(path),
        )
        monkeypatch.setattr("vpn_launcher.ui.window.time.sleep", lambda _s: None)
        monkeypatch.setattr("vpn_launcher.ui.window.write_log", lambda _m: None)

        class DeadProc:
            pid = 778
            returncode = 1

            def poll(self):
                return 1

            def kill(self):
                pass

        monkeypatch.setattr(
            "vpn_launcher.ui.window.start_sing_box", lambda cfg, root: DeadProc()
        )
        win._sb_cfg = "c.json"
        win._sb_cfg_data = {"inbounds": []}

        # 1) движок упал на старте (FATAL в конфиге)
        assert win._restart_sing_box() is False
        assert rewrites == ["c.json"], "конфиг пересоздан перед запуском"
        assert purges == ["c.json"], "неудачная попытка обязана удалить конфиг"

        # 2) OSError на старте (движок/диск недоступны)
        purges.clear()
        rewrites.clear()
        monkeypatch.setattr(
            "vpn_launcher.ui.window.start_sing_box",
            lambda cfg, root: (_ for _ in ()).throw(OSError("нет файла")),
        )
        assert win._restart_sing_box() is False
        assert rewrites == ["c.json"]
        assert purges == ["c.json"], "OSError-ветка тоже без сироты"
        win._sb_cfg = None
        win._sb_cfg_data = None


# ---- таймер 10с (VPN.ps1:615-641) ------------------------------------------


class TestTick:
    def test_dead_proc_detected(self, qapp, win):
        """kill -> 'Соединение оборвалось...', коннект разблокирован (619-630)."""
        proc = subprocess.Popen([sys.executable, "-c", "pass"])
        proc.wait()
        win.proc = proc
        win.btn_connect.setEnabled(False)
        win.btn_disconnect.setEnabled(True)
        win.tick.start()
        win._on_tick()
        assert (
            win.lbl_status.text()
            == "Соединение оборвалось - смотри лог"
        )
        assert win.proc is None
        assert win.btn_connect.isEnabled() and not win.btn_disconnect.isEnabled()
        assert not win.tick.isActive()

    def test_dead_proc_restarts_engine(self, qapp, win, monkeypatch):
        """Смерть движка -> автоперезапуск с тем же конфигом, тик живёт.

        Отклонение от 1.0.6: раньше обрыв оставлял пользователя без
        туннеля до ручного переподключения (и без записи в лог).
        """
        logs: list[str] = []
        monkeypatch.setattr("vpn_launcher.ui.window.write_log", logs.append)
        monkeypatch.setattr("vpn_launcher.ui.window.time.sleep", lambda _s: None)

        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()

        class AliveProc:
            pid = 777

            def poll(self):
                return None

            def kill(self):
                pass

        calls: list = []
        monkeypatch.setattr(
            "vpn_launcher.ui.window.start_sing_box",
            lambda cfg, root: calls.append(cfg) or AliveProc(),
        )
        win.proc = dead
        win._sb_cfg = "cfg.json"
        win._sb_restarts = 0
        win.tick.start()
        win._on_tick()

        assert calls == ["cfg.json"], "конфиг последнего подключения"
        assert win.proc is not None and win.proc.pid == 777
        assert win.tick.isActive(), "тик продолжает следить за движком"
        assert win._sb_restarts == 1
        assert "восстановлено" in win.lbl_status.text()
        assert any("sing-box exited" in m for m in logs), "причина смерти в логе"
        assert any("restarted ok" in m for m in logs)

    def test_restart_gives_up_after_three_attempts(self, qapp, win, monkeypatch):
        """Лимит 3 восстановлений за сессию -> честный обрыв, без петли."""
        monkeypatch.setattr("vpn_launcher.ui.window.write_log", lambda _m: None)
        monkeypatch.setattr("vpn_launcher.ui.window.time.sleep", lambda _s: None)

        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()

        class AliveProc:
            pid = 777

            def poll(self):
                return None

            def kill(self):
                pass

        monkeypatch.setattr(
            "vpn_launcher.ui.window.start_sing_box", lambda cfg, root: AliveProc()
        )
        win.proc = dead
        win._sb_cfg = "cfg.json"
        win._sb_restarts = 0
        win.tick.start()
        for _ in range(4):
            win.proc = dead  # движок снова умирает после каждого перезапуска
            win._on_tick()

        assert win._sb_restarts == 3
        assert win.proc is None
        assert win._sb_cfg is None
        assert (
            win.lbl_status.text()
            == "Соединение оборвалось - смотри лог"
        )
        assert not win.tick.isActive()

    def test_egress_labels(self, qapp, win):
        """631-640: IP / 'Внешний IP недоступен'."""
        win._on_egress("1.2.3.4")
        assert win.lbl_egress.text() == "Внешний IP: 1.2.3.4"
        win._on_egress_failed("timeout")
        assert win.lbl_egress.text() == "Внешний IP недоступен"


# ---- --autoconnect (VPN.ps1:655-687) ---------------------------------------


class TestAutoconnect:
    def test_no_url_fails_fast(self, qapp, win):
        win.autoconnect()
        assert win._msgs and win._msgs[0][0] == "Вставь ссылку на подписку."
        assert (
            win.lbl_status.text()
            == "Ошибка загрузки - проверь ссылку"
        )

    def test_chain_load_select_and_connect(self, qapp, win, monkeypatch):
        """700мс-цепочка: загрузка файла -> TUN -> выбор ноды -> клик.

        UAC отменён (OSError rc=1223, 2.1.4: без своего окна-подтверждения)
        - цепочка останавливается на 'Отменено', дойдя до btnConnect, что и
        проверяем (без реального запуска движка).
        """
        from vpn_launcher.core.subscription import fetch_nodes

        nodes = fetch_nodes(str(SUB_FILE))
        win.state["selected"] = nodes[1]["tag"]  # помним прошлый выбор (677-681)
        monkeypatch.setattr("vpn_launcher.ui.window.is_elevated", lambda: False)
        relaunches: list = []

        def uac_cancelled(args):
            relaunches.append(list(args))
            raise OSError(
                "elevation failed: ShellExecuteW rc=1223 (UAC cancelled)"
            )

        monkeypatch.setattr(
            "vpn_launcher.ui.window.relaunch_elevated", uac_cancelled
        )
        win._msg_confirm = lambda text, title="": pytest.fail(
            "окно-подтверждение перед UAC убрано в 2.1.4"
        )

        win.field_sub.setText(str(SUB_FILE))
        win.autoconnect()
        assert win.lbl_status.text() == "Загружаю подписку и подключаюсь..."

        assert _await(qapp, lambda: len(relaunches) > 0, timeout=10)
        # TUN выбран (672-673), нода по тегу (677-681), дошли до btnConnect (684)
        assert win.radio_tun.checked() and not win.radio_proxy.checked()
        assert win.list_servers.selected_index() == 1
        assert "--autoconnect" in relaunches[0]
        assert win.lbl_status.text() == "Отменено - подключение не выполнено"
        assert state_mod.load_state()["mode"] == "tun"
        assert win.btn_load.isEnabled()


# ---- 2.1.3: посадка надписей в виджеты -------------------------------------
# GameButton/GameRadio рисуют текст с TextDontClip - переполнение видно
# сразу: надпись вылезает на соседние кнопки или за край карточки. Раньше
# таких мест было семь (см. комментарии в _build), теперь - регресс-контроль.


class TestUiTextFit:
    def test_buttons_fit(self, win):
        """Текст каждой кнопки не шире её drawText-прямоугольника (w-12)."""
        from PySide6.QtGui import QFontMetricsF

        from vpn_launcher.ui import theme
        from vpn_launcher.ui.widgets.button import GameButton

        fm = QFontMetricsF(theme.f_btn())
        found = 0
        for b in win.findChildren(GameButton):
            if not b._text:
                continue  # capmin/capclose рисуют глифы, не текст
            found += 1
            adv = int(fm.horizontalAdvance(b._text))
            assert adv <= b.width() - 12, (
                f"кнопка «{b._text}»: {adv}px не влезает в {b.width() - 12}px"
            )
        assert found >= 9  # набор кнопок основного экрана на месте

    def test_radios_fit(self, win):
        """Текст сегментов-радио влезает в худший случай: w-28 (выбрано)."""
        from PySide6.QtGui import QFontMetricsF

        from vpn_launcher.ui import theme
        from vpn_launcher.ui.widgets.radio import GameRadio

        fm = QFontMetricsF(theme.f_btn())
        for r in win.findChildren(GameRadio):
            inner = r.width() - 28  # выбранный сегмент: точка съедает 12px
            adv = int(fm.horizontalAdvance(r._text))
            assert adv <= inner, (
                f"радио «{r._text}»: {adv}px не влезает в {inner}px"
            )

    def test_mode_segments_full_row(self, win):
        """Сегменты «Всё, кроме списка»/«Только выбранные» - вся строка.

        Заголовок секции вынесен на свою строку (2.1.3): сегменты делили
        436px и выглядели узкими. Проверяем: полная ширина 18..574, гэп
        между сегментами, без наезда на заголовок и на список ниже.
        """
        a, b = win.radio_excl, win.radio_vpnonly
        assert a.x() == 18
        assert b.x() + b.width() == 574
        assert a.x() + a.width() <= b.x() - 4  # гэп между сегментами
        assert a.y() == b.y()
        # высота - как в РЕЖИМ, не «полоска» (жалоба 01.10)
        assert a.height() >= 28
        assert a.height() == win.radio_tun.height()
        assert win.lbl_appsec.y() < a.y()  # заголовок отдельной строкой
        assert a.y() + a.height() <= win.frame_excl.y()  # список ниже
        assert a.y() + a.height() <= win.picker_proc.y()

    def test_status_elides_long_text(self, win):
        """Длинный статус (имя .exe) обрезается с «…», а не вылезает."""
        from PySide6.QtGui import QFontMetrics

        win._status("Добавлено в список через VPN: " + "VeryLongName" * 10 + ".exe")
        fm = QFontMetrics(win.lbl_status.font())
        assert fm.horizontalAdvance(win.lbl_status.text()) <= win.lbl_status.width()

    def test_hints_fit(self, win):
        """Подсказки (серверы + список процессов в обоих режимах) влезают."""
        from PySide6.QtGui import QFontMetricsF
        from PySide6.QtWidgets import QLabel

        from vpn_launcher.ui import theme

        fm = QFontMetricsF(theme.f_sub())
        for mode in (APP_MODE_EXCLUDE, APP_MODE_INCLUDE):
            win._apply_app_mode(mode)
            adv = int(fm.horizontalAdvance(win.lbl_apps_hint.text()))
            assert adv <= win.lbl_apps_hint.width(), f"hint в режиме {mode}"
        server_hint = next(
            lbl for lbl in win.card.findChildren(QLabel)
            if "выбери сервер" in lbl.text()
        )
        adv = int(fm.horizontalAdvance(server_hint.text()))
        assert adv <= server_hint.width()

    def test_plural_servers(self):
        """Плюрализация в статусе подключения: 1 сервер / 3 / 5."""
        from vpn_launcher.ui.window import _plural_servers

        cases = {
            1: "сервер", 2: "сервера", 5: "серверов",
            11: "серверов", 12: "серверов", 21: "сервер",
            102: "сервера", 111: "серверов",
        }
        for n, word in cases.items():
            assert _plural_servers(n) == word, n

    def test_egress_label_matches_mode(self, win):
        """2.1.3: в include лаунчер сам вне списка - IP честно подписан."""
        win._apply_app_mode(APP_MODE_INCLUDE)
        win._on_egress("5.136.57.28")
        assert win.lbl_egress.text() == "Без VPN: 5.136.57.28"
        win._on_egress_failed("timeout")
        assert win.lbl_egress.text() == "Без VPN: недоступен"
        win._apply_app_mode(APP_MODE_EXCLUDE)
        win._on_egress("5.136.57.28")
        assert win.lbl_egress.text() == "Внешний IP: 5.136.57.28"
        win._on_egress_failed("timeout")
        assert win.lbl_egress.text() == "Внешний IP недоступен"


# ---- 2.1.5: поле подписки скрыто вне фокуса (просьба 01.10.2026) -------------
# Echo-режим меняется только на отображении: .text() всегда настоящий,
# state/connect читают его без изменений (как маска на Android v2.0.1).


class TestSecretSubField:
    def test_masked_until_focused(self, win):
        """Вне фокуса - точки; клик/Tab - URL виден и редактируется."""
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QFocusEvent
        from PySide6.QtWidgets import QLineEdit

        # при открытии окна (до любого фокуса) содержимое скрыто
        assert win.field_sub.echoMode() == QLineEdit.EchoMode.Password
        win.field_sub.setText("https://sub.example/x")
        assert win.field_sub.text() == "https://sub.example/x"

        # фокус пришёл - показываем
        QApplication.sendEvent(win.field_sub, QFocusEvent(QEvent.Type.FocusIn))
        assert win.field_sub.echoMode() == QLineEdit.EchoMode.Normal
        assert win.field_sub.text() == "https://sub.example/x"

        # фокус ушёл - снова скрыто, текст цел
        QApplication.sendEvent(win.field_sub, QFocusEvent(QEvent.Type.FocusOut))
        assert win.field_sub.echoMode() == QLineEdit.EchoMode.Password
        assert win.field_sub.text() == "https://sub.example/x"

    def test_hidden_after_show_and_click_reveals(self, qapp, win):
        """2.1.5 (жалоба 01.10): при показе окна поле НЕ раскрывается.

        Qt при активации кладёт фокус в первое поле - окно перехватывает
        фокус само; URL появляется только по нажатию.
        """
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtWidgets import QLineEdit

        win.show()
        for _ in range(30):  # singleShot(0) + активация отрабатывают
            QApplication.processEvents()
            time.sleep(0.01)
        assert QApplication.focusWidget() is win  # фокус у окна, не у поля
        assert not win.field_sub.hasFocus()
        assert win.field_sub.echoMode() == QLineEdit.EchoMode.Password

        # нажатие в поле = показ (даже если фокус уже стоит)
        ev = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            QPointF(5, 5), QPointF(5, 5), QPointF(5, 5),
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        win.field_sub.mousePressEvent(ev)
        assert win.field_sub.echoMode() == QLineEdit.EchoMode.Normal

    def test_plain_field_not_masked(self, qapp, win):
        """GameField без secret= не маскируется ни при каком фокусе."""
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QFocusEvent
        from PySide6.QtWidgets import QLineEdit

        from vpn_launcher.ui.widgets.field import GameField

        plain = GameField("text", "", win)
        assert plain.echoMode() == QLineEdit.EchoMode.Normal
        plain.focusInEvent(QFocusEvent(QEvent.Type.FocusIn))
        plain.focusOutEvent(QFocusEvent(QEvent.Type.FocusOut))
        assert plain.echoMode() == QLineEdit.EchoMode.Normal


# ---- 2.2.0: обход блокировок (zapret/winws) -------------------------------


class TestZapret:
    class _FakeController:
        def __init__(self) -> None:
            self.started: list[str] = []
            self.stops = 0

        def start(self, name: str) -> None:
            self.started.append(name)

        def stop(self) -> None:
            self.stops += 1

        def running(self) -> bool:
            return bool(self.started)

    def test_presets_packaged_and_valid(self):
        """35 собственных стратегии (наши комбинации задокументированных
        опций winws; 2.4.2: combo, alt11, alt13 - реплики пакета 1.10.4;
        2.4.4: alt2, autotls, badseq, syndata - реплики ALT2/ALT4/ALT5/
        FAKE TLS AUTO ALT3 того же пакета; 2.4.10: alt8, alt10, alt12,
        simplefake-alt2, autotls-fake2/3 - новые варианты 1.10.2;
        2.4.11: general-alt, alt3, alt6, alt7, exp, faketls-auto,
        simplefake, simplefake-alt - остальные батники 1.10.4;
        2.4.12: alt9-2026, alt11-2026, alt14, autotls4, youtube-ws -
        актуальные приёмы пакета 2.0.0 на старом winws;
        остальные 9 - наши): имена уникальны, combo первая, аргументы
        целые, winws и все упомянутые файлы запакованы (лежат на диске)."""
        from vpn_launcher.core.zapret import (
            BIN_DIR,
            LISTS_DIR,
            WINWS,
            build_args,
            preset_names,
        )
        from vpn_launcher.core.zapret_presets import PRESETS

        names = preset_names()
        assert len(names) == 35 and len(set(names)) == 35
        assert names[0] == "combo"
        assert WINWS.exists()
        assert (BIN_DIR / "WinDivert64.sys").exists()
        assert (LISTS_DIR / "list-general.txt").exists()
        # списки проверенной конфигурации (v3): google-группа + ipset-заглушки
        for fname in ("list-google.txt", "list-exclude.txt",
                      "list-general-user.txt", "list-exclude-user.txt",
                      "ipset-all.txt", "ipset-exclude.txt",
                      "ipset-exclude-user.txt"):
            assert (LISTS_DIR / fname).exists(), fname
        for p in PRESETS:
            assert any(a.startswith("--dpi-desync") for a in p["args"])
            assert any(a.startswith("--wf-tcp=") for a in p["args"])
        bin_prefix = str(BIN_DIR) + "\\"
        lists_prefix = str(LISTS_DIR) + "\\"
        for name in names:
            for a in build_args(name):
                assert "{BIN}" not in a and "{LISTS}" not in a
                value = a.split("=", 1)[-1]
                if value.startswith(bin_prefix) or value.startswith(lists_prefix):
                    assert Path(value).exists(), value

    def test_every_profile_self_contained(self):
        """v2 (12.10): каждый профиль (блок до/после --new) обязан содержать
        свой --dpi-desync и свой фильтр. В v1 списки жили в отдельном
        «голом» профиле №1 без метода - он перехватывал целевые хосты
        раньше профилей с методами, и обход не срабатывал вообще,
        хотя winws работал (документация: профили самодостаточны,
        наследования нет). v3: у combo 7 профилей (реплика рабочей
        конфигурации: QUIC, голос, медиа, гугл, основной, 2x ipset);
        2.4.2: то же у alt11/alt13 (реплики пакета 1.10.4); 2.4.4: то же
        у alt2/autotls/badseq; 2.4.11: то же у восьми стратегий из
        1.10.4 (general-alt, alt3, alt6, alt7, exp, faketls-auto,
        simplefake, simplefake-alt). syndata - 5 профилей и НАМЕРЕННО без
        хостлистов в TCP-профиле (ловит весь IPv4 TCP по SYN)."""
        from vpn_launcher.core.zapret_presets import PRESETS

        seven = {
            "combo", "alt11", "alt13", "alt2", "autotls", "badseq",
            # 2.4.10: новые стратегии тоже собраны через _suite (7 профилей)
            "alt8", "alt10", "alt12", "simplefake-alt2",
            "autotls-fake2", "autotls-fake3",
            # 2.4.11: порт остальных батников 1.10.4 - тоже _suite
            "general-alt", "alt3", "alt6", "alt7", "exp", "faketls-auto",
            "simplefake", "simplefake-alt",
        }
        # 2.4.12: актуальные профили 2.0.0 - 8 профилей (добавлен Googlevideo)
        eight = {"alt9-2026", "alt11-2026", "alt14", "autotls4", "youtube-ws"}
        for preset in PRESETS:
            profiles: list[list[str]] = [[]]
            for a in preset["args"]:
                if a == "--new":
                    profiles.append([])
                else:
                    profiles[-1].append(a)
            if preset["name"] in eight:
                expected = 8
            elif preset["name"] in seven:
                expected = 7
            else:
                expected = 5
            assert len(profiles) == expected, preset["name"]
            for i, prof in enumerate(profiles):
                assert any(a.startswith("--dpi-desync=") for a in prof), (
                    f"{preset['name']} profile#{i}: нет --dpi-desync"
                )
                assert any(
                    a.startswith("--filter-tcp=") or a.startswith("--filter-udp=")
                    for a in prof
                ), f"{preset['name']} profile#{i}: нет фильтра"
            if preset["name"] == "syndata":
                # SYN-профиль на весь IPv4 TCP: без хостлистов, по IP
                syn = [
                    p for p in profiles
                    if "--filter-l3=ipv4" in p
                ]
                assert syn, "syndata: нет IPv4-профиля"
                assert any(
                    "--dpi-desync=syndata,multidisorder" in p for p in syn
                )
                assert not any(
                    a.startswith("--hostlist=") for a in syn[0]
                ), "syndata: хостлисты не нужны"
                continue
            # TLS-профиль (443) обязан целиться списком хостов, а не ловить
            # всё; у combo он не первый (впереди QUIC и голос)
            tls_profs = [p for p in profiles if "--filter-tcp=443" in p]
            assert tls_profs, preset["name"]
            tls_prof = tls_profs[0]
            assert any(
                a.startswith("--hostlist=") or a.startswith("--hostlist-domains=")
                for a in tls_prof
            )

    def test_combo_first_with_per_group_techniques(self):
        """v3 (12.10, ночная диагностика rate + проверка вживую): combo -
        ПЕРВАЯ стратегия и реплика проверенной рабочей конфигурации.
        Победитель: hostfakesplit с fooling=ts,md5sig и подменой хоста
        (ozon.ru для дискорд-группы, www.google.com для гугла/медиа) -
        он снял ~50% «монетку» убийства хендшейков дискорда, над которой
        бессильны fake/disorder/seqovl/синт-фейки (все ≈ baseline)."""
        from vpn_launcher.core.zapret import build_args, preset_names
        from vpn_launcher.core.zapret_presets import PRESETS

        assert preset_names()[0] == "combo"
        args = PRESETS[0]["args"]
        profiles: list[list[str]] = [[]]
        for a in args:
            if a == "--new":
                profiles.append([])
            else:
                profiles[-1].append(a)
        assert len(profiles) == 7  # QUIC, голос, медиа, гугл, осн., 2xipset
        quic, voice, media, google, main = profiles[:5]
        # QUIC и голос
        assert "--filter-udp=443" in quic
        assert any(a.startswith("--dpi-desync-fake-quic=") for a in quic)
        assert "--filter-l7=discord,stun" in voice
        assert any(a.startswith("--dpi-desync-fake-discord=") for a in voice)
        # google-группа: свой список + нулевой ip-id
        assert "--hostlist={LISTS}list-google.txt" in google
        assert "--ip-id=zero" in google
        # основной профиль (дискорд): ключевые аргументы победителя
        assert "--filter-tcp=80,443" in main
        assert "--dpi-desync=hostfakesplit" in main
        assert "--dpi-desync-fooling=ts,md5sig" in main
        assert "--dpi-desync-hostfakesplit-mod=host=ozon.ru" in main
        assert "--dpi-desync-repeats=4" in main
        # медиа-альт-порты тоже на hostfakesplit
        assert "--hostlist-domains=discord.media" in media
        assert "--dpi-desync=hostfakesplit" in media
        # ipset-профили ссылаются на пустой по умолчанию файл
        assert any(a.startswith("--ipset={LISTS}ipset-all.txt") for a in
                   profiles[5] + profiles[6])
        # v4 (12.10, фикс демок 1007): fake-файлы эталона ALT9 и
        # --ipset-exclude в QUIC/основном профилях (как в эталоне)
        assert "--dpi-desync-fake-quic=+0@{BIN}quic_initial_www_google_com.bin" in quic
        assert "--ipset-exclude={LISTS}ipset-exclude.txt" in quic
        assert "--dpi-desync-fake-discord=+0@{BIN}ACTIVE_DISCORD_UDP.bin" in voice
        assert "--dpi-desync-fake-stun=+0@{BIN}ACTIVE_DISCORD_UDP.bin" in voice
        assert "--ipset-exclude={LISTS}ipset-exclude.txt" in main
        # плейсхолдеры подставлены
        for a in build_args("combo"):
            assert "{BIN}" not in a and "{LISTS}" not in a

    def test_alt11_alt13_replica_of_1_10_4(self):
        """2.4.2 (жалоба 31.10): alt11/alt13 - реплики батников ALT11/ALT13
        пакета zapret-discord-youtube 1.10.4 (7 профилей, без GameFilter):
        эталонные фейки, QUIC repeats=11, основной профиль alt11 на
        seqovl 664 с двойным fake-tls, alt13 на hostfakesplit c mail.ru."""
        from vpn_launcher.core.zapret import build_args, preset_names
        from vpn_launcher.core.zapret_presets import PRESETS

        names = preset_names()
        # 2.4.10: между badseq и alt11 добавлены новые стратегии, поэтому
        # проверяем относительный порядок, а не жёсткие индексы
        assert names.index("alt13") == names.index("alt11") + 1
        by_name = {p["name"]: p["args"] for p in PRESETS}

        def profiles_of(name: str) -> list[list[str]]:
            profs: list[list[str]] = [[]]
            for a in by_name[name]:
                if a == "--new":
                    profs.append([])
                else:
                    profs[-1].append(a)
            return profs

        # оба: QUIC с эталонным фейком и repeats=11 (не 6, как в combo)
        for name in ("alt11", "alt13"):
            quic = profiles_of(name)[0]
            assert "--filter-udp=443" in quic
            assert "--dpi-desync-repeats=11" in quic
            assert (
                "--dpi-desync-fake-quic=+0@{BIN}quic_initial_www_google_com.bin"
                in quic
            )
        # alt11: основной профиль - seqovl 664, двойной fake-tls (stun2+sferum)
        main11 = profiles_of("alt11")[4]
        assert "--filter-tcp=80,443" in main11
        assert "--dpi-desync=fake,multisplit" in main11
        assert "--dpi-desync-split-seqovl=664" in main11
        assert "--dpi-desync-fake-tls=+0@{BIN}stun2.bin" in main11
        assert "--dpi-desync-fake-tls=+0@{BIN}tls_clienthello_www_sferum_ru.bin" in main11
        assert "--dpi-desync-fake-http=+0@{BIN}tls_clienthello_www_sferum_ru.bin" in main11
        # alt13: основной профиль - hostfakesplit с подменой хоста на mail.ru
        main13 = profiles_of("alt13")[4]
        assert "--dpi-desync=fake,hostfakesplit" in main13
        assert "--dpi-desync-hostfakesplit-mod=host=mail.ru,altorder=1" in main13
        assert "--dpi-desync-fake-tls=+0@{BIN}tls_clienthello_sochi_park.bin" in main13
        assert "--dpi-desync-repeats=5" in main13
        # гугл: alt11 - ip-id=zero + seqovl, alt13 - hostfakesplit (без ip-id)
        google11 = profiles_of("alt11")[3]
        assert "--hostlist={LISTS}list-google.txt" in google11
        assert "--ip-id=zero" in google11
        google13 = profiles_of("alt13")[3]
        assert "--hostlist={LISTS}list-google.txt" in google13
        assert "--dpi-desync-hostfakesplit-mod=host=www.google.com" in google13
        # все упомянутые файлы запакованы (build_args подставляет пути)
        for name in ("alt11", "alt13"):
            for a in build_args(name):
                assert "{BIN}" not in a and "{LISTS}" not in a

    def test_incident_2_4_4_presets(self):
        """2.4.4 (инцидент Discord 08-10.11.2026): alt2/autotls/badseq/
        syndata - реплики ALT2/FAKE TLS AUTO ALT3/ALT4/ALT5 пакета 1.10.4.
        Проверяем их отличительные механики, ради которых они добавлены."""
        from vpn_launcher.core.zapret import preset_names
        from vpn_launcher.core.zapret_presets import PRESETS

        assert preset_names()[1:5] == [
            "alt9-2026", "alt11-2026", "alt14", "autotls4",
        ]
        names = preset_names()
        for name in ("alt2", "autotls", "badseq"):
            assert name in names, name
        assert names.index("alt2") < names.index("autotls") < names.index("badseq")
        assert preset_names()[-1] == "syndata"
        by_name = {p["name"]: p["args"] for p in PRESETS}

        def profiles_of(name: str) -> list[list[str]]:
            profs: list[list[str]] = [[]]
            for a in by_name[name]:
                if a == "--new":
                    profs.append([])
                else:
                    profs[-1].append(a)
            return profs

        # alt2: seqovl 652 / split-pos 2 и НИ ОДНОГО fake в основном профиле
        main2 = profiles_of("alt2")[4]
        assert "--dpi-desync=multisplit" in main2
        assert "--dpi-desync-split-seqovl=652" in main2
        assert "--dpi-desync-split-pos=2" in main2
        assert not any(a.startswith("--dpi-desync-fake") for a in main2)

        # autotls: фейк TLS генерируется из реального ClientHello -
        # fake-tls-mod есть, а файлового fake-tls нет
        main_auto = profiles_of("autotls")[4]
        assert "--dpi-desync=fake,multisplit" in main_auto
        assert "--dpi-desync-fake-tls-mod=rnd,dupsid,sni=www.google.com" in main_auto
        assert not any(
            a.startswith("--dpi-desync-fake-tls=") for a in main_auto
        ), "autotls должен брать фейк из реального пакета, а не из .bin"

        # badseq: fooling=badseq + шаг 1000
        main_bs = profiles_of("badseq")[4]
        assert "--dpi-desync-fooling=badseq" in main_bs
        assert "--dpi-desync-badseq-increment=1000" in main_bs
        assert "--dpi-desync-fake-tls=+0@{BIN}tls_clienthello_www_google_com.bin" in main_bs

        # syndata: SYN-профиль на весь IPv4 TCP, без хостлистов
        profs = profiles_of("syndata")
        syn = [p for p in profs if "--filter-l3=ipv4" in p]
        assert len(syn) == 1
        assert "--dpi-desync=syndata,multidisorder" in syn[0]
        assert "--filter-tcp=80,443,2053,2083,2087,2096,8443" in syn[0]
        assert not any(a.startswith("--hostlist") for a in syn[0])

    def test_incident_2_4_10_new_presets(self):
        """2.4.10 (24.11.2026): SNI-блокировка YouTube. Добавлены варианты
        из пакета 1.10.2, проверенные на живой сети (8/8): alt8, alt10,
        alt12, simplefake-alt2, autotls-fake2/3. Проверяем их механику."""
        from vpn_launcher.core.zapret import preset_names
        from vpn_launcher.core.zapret_presets import PRESETS

        names = preset_names()
        for name in (
            "alt8", "alt10", "alt12", "simplefake-alt2",
            "autotls-fake2", "autotls-fake3",
        ):
            assert name in names, name
        by_name = {p["name"]: p["args"] for p in PRESETS}

        def profiles_of(name: str) -> list[list[str]]:
            profs: list[list[str]] = [[]]
            for a in by_name[name]:
                if a == "--new":
                    profs.append([])
                else:
                    profs[-1].append(a)
            return profs

        # alt8: fake без файла TLS, badseq-increment=2
        main8 = profiles_of("alt8")[4]
        assert "--dpi-desync=fake" in main8
        assert "--dpi-desync-fake-tls-mod=none" in main8
        assert "--dpi-desync-fooling=badseq" in main8
        assert "--dpi-desync-badseq-increment=2" in main8
        assert "--dpi-desync-fake-http=+0@{BIN}tls_clienthello_max_ru.bin" in main8

        # alt10: два фейка (stun + 4pda.to) и fooling=ts
        main10 = profiles_of("alt10")[4]
        assert "--dpi-desync-fooling=ts" in main10
        assert "--dpi-desync-fake-tls=+0@{BIN}stun.bin" in main10
        assert "--dpi-desync-fake-tls=+0@{BIN}tls_clienthello_4pda_to.bin" in main10

        # alt12: seqovl 664, фейки stun + max.ru
        main12 = profiles_of("alt12")[4]
        assert "--dpi-desync=fake,multisplit" in main12
        assert "--dpi-desync-split-seqovl=664" in main12
        assert "--dpi-desync-fake-tls=+0@{BIN}stun.bin" in main12
        assert "--dpi-desync-fake-tls=+0@{BIN}tls_clienthello_max_ru.bin" in main12

        # simplefake-alt2: stun2 + max.ru
        main_sf = profiles_of("simplefake-alt2")[4]
        assert "--dpi-desync-fake-tls=+0@{BIN}stun2.bin" in main_sf
        assert "--dpi-desync-fake-tls=+0@{BIN}tls_clienthello_max_ru.bin" in main_sf

        # autotls-fake2/3: фейк из реального ClientHello (нет fake-tls .bin)
        main_af2 = profiles_of("autotls-fake2")[4]
        assert "--dpi-desync=fake,fakedsplit" in main_af2
        assert "--dpi-desync-fake-tls-mod=rnd,dupsid,sni=www.google.com" in main_af2
        assert not any(a.startswith("--dpi-desync-fake-tls=") for a in main_af2)

        main_af3 = profiles_of("autotls-fake3")[4]
        assert "--dpi-desync-split-seqovl=681" in main_af3
        assert "--dpi-desync-badseq-increment=10000000" in main_af3
        assert "--dpi-desync-fake-tls-mod=rnd,dupsid,sni=www.google.com" in main_af3

    def test_release_2_4_11_new_presets(self):
        """2.4.11 (02.12.2026): порт остальных восьми батников пакета
        zapret-discord-youtube 1.10.4 на старом winws-синтаксисе
        (совместим с нашим bol-van v72.13; релиз 2.0.0-rc2 не брался -
        там ядро winws2 + Lua). Проверяем отличительную механику каждой
        стратегии, ради которой она добавлена."""
        from vpn_launcher.core.zapret import preset_names
        from vpn_launcher.core.zapret_presets import PRESETS

        names = preset_names()
        for name in (
            "general-alt", "alt3", "alt6", "alt7", "exp",
            "faketls-auto", "simplefake", "simplefake-alt",
        ):
            assert name in names, name
        # новые стратегии встали перед alt11/alt13 и не разорвали пару
        assert names.index("alt13") == names.index("alt11") + 1
        assert names[-1] == "syndata"
        by_name = {p["name"]: p["args"] for p in PRESETS}

        def profiles_of(name: str) -> list[list[str]]:
            profs: list[list[str]] = [[]]
            for a in by_name[name]:
                if a == "--new":
                    profs.append([])
                else:
                    profs[-1].append(a)
            return profs

        # general-alt: fake+fakedsplit, нулевой паттерн, stun+google фейки
        main_ga = profiles_of("general-alt")[4]
        assert "--dpi-desync=fake,fakedsplit" in main_ga
        assert "--dpi-desync-fakedsplit-pattern=0x00" in main_ga
        assert "--dpi-desync-fake-tls=+0@{BIN}stun.bin" in main_ga
        assert (
            "--dpi-desync-fake-tls=+0@{BIN}tls_clienthello_www_google_com.bin"
            in main_ga
        )
        assert (
            "--dpi-desync-fake-http=+0@{BIN}tls_clienthello_www_sferum_ru.bin"
            in main_ga
        )

        # alt3: hostfakesplit с разным хостом - гугл www.google.com, осн. ya.ru
        google3 = profiles_of("alt3")[3]
        assert (
            "--dpi-desync-hostfakesplit-mod=host=www.google.com,altorder=1"
            in google3
        )
        main3 = profiles_of("alt3")[4]
        assert "--dpi-desync-hostfakesplit-mod=host=ya.ru,altorder=1" in main3
        assert not any(a.startswith("--dpi-desync-fake-tls=") for a in main3)

        # alt6: чистый multisplit 681 - фейков нет вообще
        main6 = profiles_of("alt6")[4]
        assert "--dpi-desync=multisplit" in main6
        assert "--dpi-desync-split-seqovl=681" in main6
        assert not any(a.startswith("--dpi-desync-fake") for a in main6)

        # alt7: дробление по маркеру sniext+1, ipset-TCP на простом syndata
        main7 = profiles_of("alt7")[4]
        assert "--dpi-desync-split-pos=2,sniext+1" in main7
        assert "--dpi-desync-split-seqovl=679" in main7
        assert "--dpi-desync=syndata" in profiles_of("alt7")[6]

        # exp: голос на неизвестный протокол, гугл hostfakesplit, осн. 480
        voice_exp = profiles_of("exp")[1]
        assert "--filter-l7=discord,stun,unknown" in voice_exp
        assert "--dpi-desync-any-protocol=1" in voice_exp
        assert "--dpi-desync-cutoff=n4" in voice_exp
        assert "--dpi-desync=hostfakesplit" in profiles_of("exp")[3]
        main_exp = profiles_of("exp")[4]
        assert "--dpi-desync-split-seqovl=480" in main_exp
        assert "--dpi-desync-split-seqovl-pattern=+0@{BIN}stun2.bin" in main_exp
        assert (
            "--hostlist-exclude-domains=fonts.googleapis.com"
            in profiles_of("exp")[6]
        )

        # faketls-auto: два фейка TLS разом (0x00000000 и стандартный «!»)
        main_fta = profiles_of("faketls-auto")[4]
        assert "--dpi-desync=fake,multidisorder" in main_fta
        assert "--dpi-desync-fake-tls=0x00000000" in main_fta
        assert "--dpi-desync-fake-tls=!" in main_fta
        assert (
            "--dpi-desync-fake-http=+0@{BIN}tls_clienthello_www_sferum_ru.bin"
            in main_fta
        )

        # simplefake: медиа/основной на fake с ts, гугл - hostfakesplit
        assert "--dpi-desync=hostfakesplit" in profiles_of("simplefake")[3]
        main_sf = profiles_of("simplefake")[4]
        assert "--dpi-desync=fake" in main_sf
        assert "--dpi-desync-fooling=ts" in main_sf

        # simplefake-alt: badseq-increment=2, но фейк из .bin, не автогенерация
        main_sfa = profiles_of("simplefake-alt")[4]
        assert "--dpi-desync-fooling=badseq" in main_sfa
        assert "--dpi-desync-badseq-increment=2" in main_sfa
        assert (
            "--dpi-desync-fake-tls=+0@{BIN}tls_clienthello_www_google_com.bin"
            in main_sfa
        )
        assert "--dpi-desync-fake-tls=+0@{BIN}stun2.bin" in main_sfa

    def test_release_2_4_12_presets_from_2_0_0(self):
        """2.4.12 (09.12.2026): прежние стратегии снова просели - добавлены
        актуальные приёмы zapret-discord-youtube 2.0.0 (03.12.2026),
        переведённые на старый winws v72.13 (winws2/Lua не используются).
        Проверяем отличительные механики: Googlevideo-профиль, маркеры
        sld/endhost, zero4, badseq/ts и YouTube WS."""
        from vpn_launcher.core.zapret import preset_names
        from vpn_launcher.core.zapret_presets import PRESETS

        names = preset_names()
        for name in ("alt9-2026", "alt11-2026", "alt14", "autotls4",
                     "youtube-ws"):
            assert name in names, name
        # новые идут сразу после combo, старые не разорваны
        assert names[1:6] == [
            "alt9-2026", "alt11-2026", "alt14", "autotls4", "alt2",
        ]
        assert names[-2:] == ["youtube-ws", "syndata"]
        by_name = {p["name"]: p["args"] for p in PRESETS}

        def profiles_of(name: str) -> list[list[str]]:
            profs: list[list[str]] = [[]]
            for a in by_name[name]:
                if a == "--new":
                    profs.append([])
                else:
                    profs[-1].append(a)
            return profs

        # ALT9 2.0.0: отдельный Googlevideo-профиль (4-й) с zero4 и
        # multidisorder по маркерам sld/endhost
        profs9 = profiles_of("alt9-2026")
        assert len(profs9) == 8
        video9 = profs9[3]
        assert "--hostlist-domains=googlevideo.com" in video9
        assert "--dpi-desync=fake,multidisorder" in video9
        assert "--dpi-desync-split-pos=1,sld+2,midsld+2,endhost-3" in video9
        assert "--dpi-desync-fake-tls=0x00000000" in video9
        assert "--ip-id=zero" in video9
        # YouTube-группа и основной список - проверенный hostfakesplit
        assert (
            "--dpi-desync-hostfakesplit-mod=host=www.google.com"
            in profs9[4]
        )
        assert "--dpi-desync-fooling=ts,md5sig" in profs9[5]

        # ALT11 2.0.0: seqovl 661/sferum с двойным фейком stun2+sferum,
        # YouTube на zero4 + ClientHello#3 и seqovl 600
        main11 = profiles_of("alt11-2026")[5]
        assert "--dpi-desync-split-seqovl=661" in main11
        assert (
            "--dpi-desync-split-seqovl-pattern=+0@{BIN}tls_clienthello_www_sferum_ru.bin"
            in main11
        )
        assert "--dpi-desync-fake-tls=+0@{BIN}stun2.bin" in main11
        assert (
            "--dpi-desync-fake-tls=+0@{BIN}tls_clienthello_www_sferum_ru.bin"
            in main11
        )
        yt11 = profiles_of("alt11-2026")[4]
        assert "--dpi-desync-split-seqovl=600" in yt11
        assert "--dpi-desync-fake-tls=0x00000000" in yt11
        assert (
            "--dpi-desync-fake-tls=+0@{BIN}tls_clienthello_www_google_com_3.bin"
            in yt11
        )

        # ALT14: медиа на авто-фейке + multidisorder 1,midsld, YouTube -
        # zero4+ClientHello#2 с badseq, основной - stun2+sochi
        media14 = profiles_of("alt14")[2]
        assert "--dpi-desync=fake,multidisorder" in media14
        assert "--dpi-desync-split-pos=1,midsld" in media14
        assert "--dpi-desync-fake-tls-mod=rnd,dupsid,sni=www.google.com" in media14
        yt14 = profiles_of("alt14")[4]
        assert "--dpi-desync-fooling=badseq" in yt14
        assert (
            "--dpi-desync-fake-tls=+0@{BIN}tls_clienthello_www_google_com_2.bin"
            in yt14
        )
        main14 = profiles_of("alt14")[5]
        assert "--dpi-desync-fake-tls=+0@{BIN}stun2.bin" in main14
        assert (
            "--dpi-desync-fake-tls=+0@{BIN}tls_clienthello_sochi_park.bin"
            in main14
        )

        # FAKE TLS AUTO ALT4: авто-фейк + seqovl 600 по sld,sld+3,endhost-1
        yt4 = profiles_of("autotls4")[4]
        assert "--dpi-desync-split-pos=sld,sld+3,endhost-1" in yt4
        assert "--dpi-desync-split-seqovl=600" in yt4
        assert "--dpi-desync-fake-tls-mod=rnd,dupsid,sni=www.google.com" in yt4
        assert not any(
            a.startswith("--dpi-desync-fake-tls=") for a in yt4
        ), "autotls4 берёт фейк из реального ClientHello"

        # YouTube WS: штатный wssize старого winws + multidisorder
        ws = profiles_of("youtube-ws")[3]
        assert "--hostlist-domains=googlevideo.com" in ws
        assert "--wssize=1:1" in ws
        assert "--ipcache-hostname=1" in ws
        assert "--dpi-desync=multidisorder" in ws
        # QUIC-фейк 2.0.0 (второй Initial google.com) запакован
        assert (
            "--dpi-desync-fake-quic=+0@{BIN}quic_initial_www_google_com_2.bin"
            in profiles_of("alt9-2026")[0]
        )

    def test_payloads_shape(self):
        """Наши fake-пакеты: TLS-запись, QUIC Initial ровно 1200, STUN 100,
        Discord Voice IP Discovery начинается с type 0x0001."""
        from vpn_launcher.core.zapret import BIN_DIR

        tls = (BIN_DIR / "tls-clienthello-google.bin").read_bytes()
        quic = (BIN_DIR / "quic-initial-google.bin").read_bytes()
        stun = (BIN_DIR / "stun-binding.bin").read_bytes()
        discord = (BIN_DIR / "discord-voice.bin").read_bytes()
        assert tls[0] == 0x16 and len(tls) > 100  # TLS handshake record
        assert len(quic) == 1200
        assert len(stun) == 100 and stun[:2] == b"\x00\x01"  # binding request
        assert discord[:4] == b"\x00\x01\x00\x46"  # type 1, length 70

    def test_components_match_recorded_hashes(self):
        """Эталонные SHA-256 из zapret/VERSION.txt совпадают с файлами:
        подмена любого компонента ломает тест (цепочка проверяемости)."""
        import hashlib

        from vpn_launcher.core.zapret import BIN_DIR

        version_txt = BIN_DIR.parent / "VERSION.txt"
        recorded = {}
        for line in version_txt.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            digest, fname = line.split()
            recorded[fname] = digest
        assert set(recorded) == {
            "winws.exe", "cygwin1.dll", "WinDivert.dll", "WinDivert64.sys",
            "tls-clienthello-google.bin", "quic-initial-google.bin",
            "stun-binding.bin", "discord-voice.bin",
            # v4 (12.10): эталонные фейки zapret-discord для демок
            "quic_initial_www_google_com.bin", "ACTIVE_DISCORD_UDP.bin",
            "ACTIVE_GAME_UDP.bin",
            # v5 (31.10, 2.4.2): эталонные фейки alt11/alt13 из пакета 1.10.4
            "tls_clienthello_www_google_com.bin", "tls_clienthello_www_sferum_ru.bin",
            "tls_clienthello_sochi_park.bin", "stun2.bin",
            # v7 (24.11, 2.4.10): фейки новых стратегий из пакета 1.10.2
            "stun.bin", "tls_clienthello_4pda_to.bin",
            "tls_clienthello_max_ru.bin",
            # v9 (09.12, 2.4.12): фейки пакета 2.0.0 (ALT9/ALT11/ALT14/ALT4)
            "quic_initial_www_google_com_2.bin",
            "quic_initial_www_google_com_3.bin",
            "tls_clienthello_www_google_com_2.bin",
            "tls_clienthello_www_google_com_3.bin",
        }
        for fname, digest in recorded.items():
            data = (BIN_DIR / fname).read_bytes()
            assert hashlib.sha256(data).hexdigest() == digest, fname

    def test_build_args_unknown_raises(self):
        from vpn_launcher.core.zapret import build_args

        with pytest.raises(KeyError):
            build_args("нет такой")

    def test_autotest_picks_first_working(self, monkeypatch):
        """baseline молчит -> general не помог -> помогает вторая: выбрана
        она, проигравшая остановлена, выигравшая осталась работать."""
        from vpn_launcher.core import zapret as zmod
        from vpn_launcher.core.zapret_presets import PRESETS

        monkeypatch.setattr(
            zmod, "foreign_winws_running", lambda own_pid=None: False
        )
        ctl = self._FakeController()
        answers = iter([False, False, True])  # baseline, general, вторая
        name, _msg = zmod.run_autotest(ctl, probe_fn=lambda: next(answers), warmup=0)
        assert name == PRESETS[1]["name"]
        assert ctl.started == [PRESETS[0]["name"], PRESETS[1]["name"]]
        assert ctl.stops == 1  # остановлена только проигравшая

    def test_autotest_baseline_ok_uses_first_preset(self, monkeypatch):
        """baseline прошёл - стартует PRESETS[0] (combo): она же самая
        устойчивая (диагностика 12.10: все три адреса зелёные)."""
        from vpn_launcher.core import zapret as zmod
        from vpn_launcher.core.zapret_presets import PRESETS

        monkeypatch.setattr(
            zmod, "foreign_winws_running", lambda own_pid=None: False
        )
        ctl = self._FakeController()
        name, msg = zmod.run_autotest(ctl, probe_fn=lambda: True, warmup=0)
        first = PRESETS[0]["name"]
        assert name == first and "не обнаружено" in msg
        assert ctl.started == [first] and ctl.stops == 0

    def test_autotest_foreign_winws_aborts(self, monkeypatch):
        from vpn_launcher.core import zapret as zmod

        monkeypatch.setattr(
            zmod, "foreign_winws_running", lambda own_pid=None: True
        )
        ctl = self._FakeController()
        name, msg = zmod.run_autotest(ctl, probe_fn=lambda: True, warmup=0)
        assert name is None and "другой обход" in msg
        assert ctl.started == []  # чужой процесс - даже не пробуем

    def test_autotest_all_fail(self, monkeypatch):
        from vpn_launcher.core import zapret as zmod
        from vpn_launcher.core.zapret_presets import PRESETS

        monkeypatch.setattr(
            zmod, "foreign_winws_running", lambda own_pid=None: False
        )
        ctl = self._FakeController()
        name, msg = zmod.run_autotest(ctl, probe_fn=lambda: False, warmup=0)
        assert name is None and "Ни одна" in msg
        assert len(ctl.started) == len(PRESETS)
        assert ctl.stops == len(PRESETS)

    def test_autotest_preferred_verified_stays_running(self, monkeypatch):
        """2.4.2 (жалоба 31.10): клик стартует сохранённую стратегию,
        воркер только ПРОВЕРЯЕТ её пробой - успех = ничего не перезапускаем
        (раньше подбор не запускался вовсе и лампа врала)."""
        from vpn_launcher.core import zapret as zmod

        monkeypatch.setattr(
            zmod, "foreign_winws_running", lambda own_pid=None: False
        )
        ctl = self._FakeController()
        ctl.started = ["combo"]  # клик уже стартанул сохранённую
        name, msg = zmod.run_autotest(
            ctl, probe_fn=lambda: True, warmup=0, preferred="combo"
        )
        assert name == "combo" and "проверена" in msg
        assert ctl.started == ["combo"]  # не перезапускали
        assert ctl.stops == 0  # выигравшую не гасим

    def test_autotest_preferred_fails_full_pick_without_it(self, monkeypatch):
        """Провал проверки preferred: гасим её, полный подбор БЕЗ неё
        (она уже проверена - не тратим на неё цикл), первый кандидат
        выигрывает."""
        from vpn_launcher.core import zapret as zmod
        from vpn_launcher.core.zapret_presets import PRESETS

        monkeypatch.setattr(
            zmod, "foreign_winws_running", lambda own_pid=None: False
        )
        ctl = self._FakeController()
        ctl.started = ["combo"]
        answers = iter([False, True])  # проверка preferred, первый кандидат
        name, _msg = zmod.run_autotest(
            ctl, probe_fn=lambda: next(answers), warmup=0, preferred="combo"
        )
        first_alt = PRESETS[1]["name"]  # alt2 - первый кандидат после combo
        assert name == first_alt
        assert ctl.started == ["combo", first_alt]  # combo не перепробовали
        assert ctl.stops == 1  # гасили только провалившуюся preferred

    def test_zapret_worker_emits_done(self, monkeypatch):
        """regression (12.10): в workers не было импорта run_autotest -
        воркер падал NameError сразу после UAC, подбор вообще не шёл.
        run() должен дойти до run_autotest и эмитнуть done(имя, текст);
        2.4.2: воркер пробрасывает preferred (проверка сохранённой)."""
        from vpn_launcher import workers as wmod
        from vpn_launcher.workers import ZapretWorker

        assert hasattr(wmod, "run_autotest"), "импорт run_autotest пропал"
        seen: list[str | None] = []
        doh: list[bool] = []

        def fake_autotest(ctl, progress=None, preferred=None):
            seen.append(preferred)
            return ("general", "ok")

        monkeypatch.setattr(wmod, "run_autotest", fake_autotest)
        monkeypatch.setattr(
            wmod, "ensure_windows_doh", lambda: doh.append(True) or True
        )
        worker = ZapretWorker(object(), preferred="combo")
        captured: list[tuple[str, str]] = []
        worker.done.connect(lambda name, msg: captured.append((name, msg)))
        worker.run()  # прямой вызов, без QThread.start()
        assert captured == [("general", "ok")]
        assert seen == ["combo"]  # preferred дошёл до run_autotest
        assert doh == [True]  # 2.4.10: перед подбором включён DoH

    def test_probe_http_4xx_counts_as_reachable(self, monkeypatch):
        """regression (12.10): шлюз Discord отвечает 404 - это ПРОХОДИМОСТЬ,
        а не недоступность: автоподбор обязан выигрывать при любом ответе
        сервера. Недоступны только сбой транспорта и 5xx."""
        from vpn_launcher.core import zapret as zmod

        monkeypatch.setattr(zmod, "_fetch", lambda url, timeout: 404)
        assert zmod.probe() is True

    def test_probe_fails_on_5xx_and_transport(self, monkeypatch):
        """5xx и сбои транспорта (таймаут/RST) - по-прежнему недоступность."""
        from vpn_launcher.core import zapret as zmod

        monkeypatch.setattr(zmod, "_fetch", lambda url, timeout: 503)
        assert zmod.probe() is False

        def boom(url, timeout):
            raise TimeoutError("handshake timed out")

        monkeypatch.setattr(zmod, "_fetch", boom)
        assert zmod.probe() is False

    def test_probe_retries_flaky_url(self, monkeypatch):
        """12.10: сеть мигает (anycast-IP блокируются избирательно) - один
        мёртвый прогон URL не должен обваливать стратегию, повторные проходы
        спасают; при этом стабильная недоступность недоступностью и
        остаётся (проверено в test_probe_fails_on_5xx_and_transport)."""
        from vpn_launcher.core import zapret as zmod

        calls: list[str] = []

        def flaky(url, timeout):
            calls.append(url)
            if len(calls) <= 2:
                raise TimeoutError("handshake timed out")
            return 200

        monkeypatch.setattr(zmod, "_fetch", flaky)
        assert zmod.probe() is True
        # первый URL ушёл трижды (упал-упал-прошёл), остальные по одному разу
        assert calls[0] == calls[1] == calls[2] == zmod.PROBE_URLS[0]
        assert len(calls) == len(zmod.PROBE_URLS) + 2

    def test_doh_resolves_when_system_dns_is_poisoned(self, monkeypatch):
        """2.4.10: UDP-DNS отравлен (youtube.com -> NXDOMAIN), проба должна
        брать адреса через DoH, иначе автоподбор падает до проверки
        стратегий. Ответ DoH кэшируется, повторно сеть не дёргаем."""
        import json as _json

        from vpn_launcher.core import zapret as zmod

        calls: list[str] = []

        class Resp:
            def __init__(self, payload):
                self.payload = payload

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self):
                return _json.dumps(self.payload).encode("utf-8")

        def fake_urlopen(req, timeout=0):
            calls.append(req.full_url)
            return Resp({"Status": 0, "Answer": [
                {"name": "youtube.com.", "type": 1, "data": "172.253.152.190"},
                {"name": "youtube.com.", "type": 1, "data": "172.253.152.91"},
                {"name": "youtube.com.", "type": 16, "data": "v=spf1"},
            ]})

        monkeypatch.setattr(zmod.urllib.request, "urlopen", fake_urlopen)
        zmod._doh_cache.clear()
        assert zmod._doh_ips("youtube.com") == [
            "172.253.152.190", "172.253.152.91",
        ]
        assert len(calls) == 1
        # второй вызов - из кэша, без нового запроса
        assert zmod._doh_ips("youtube.com") == [
            "172.253.152.190", "172.253.152.91",
        ]
        assert len(calls) == 1
        assert "cloudflare-dns.com" in calls[0]
        zmod._doh_cache.clear()

    def test_resolve_prefers_doh_and_falls_back(self, monkeypatch):
        """DoH главный; системный DNS - только если DoH не дал адресов."""
        from vpn_launcher.core import zapret as zmod

        monkeypatch.setattr(zmod, "_doh_ips", lambda host: ["1.2.3.4"])
        monkeypatch.setattr(
            zmod, "_system_ips",
            lambda host, port: (_ for _ in ()).throw(AssertionError("system DNS")),
        )
        assert zmod._resolve_ips("youtube.com", 443) == ["1.2.3.4"]

        monkeypatch.setattr(zmod, "_doh_ips", lambda host: [])
        monkeypatch.setattr(zmod, "_system_ips", lambda host, port: ["5.6.7.8"])
        assert zmod._resolve_ips("youtube.com", 443) == ["5.6.7.8"]

    def test_probe_youtube_checked_first(self):
        """youtube - стабильный дискриминатор (без обхода режется всегда,
        discord/gateway мигают): проба начинает с него, чтобы бесполезная
        стратегия отсеивалась быстро. cdn/media обязаны участвовать -
        без cdn.discordapp.com страница Discord не грузится вовсе.
        2.4.4: добавлены updates.discord.com, i.ytimg.com и
        redirector.googlevideo.com (инцидент 08-10.11 - DiscordUpdates
        таймаутил, превью и видео YouTube не грузились)."""
        from vpn_launcher.core.zapret import PROBE_URLS

        assert PROBE_URLS[0] == "https://www.youtube.com"
        for url in (
            "https://discord.com/api/v9/gateway",
            "https://cdn.discordapp.com/",
            "https://gateway.discord.gg/api/gateway",
            "https://updates.discord.com/",
            "https://media.discordapp.net/",
            "https://i.ytimg.com/",
            "https://redirector.googlevideo.com/",
        ):
            assert url in PROBE_URLS, url

    def test_controller_lifecycle_safe(self):
        """Пустой контроллер: running=False, stop() не падает (сироты нет)."""
        from vpn_launcher.core.zapret import ZapretController

        ctl = ZapretController()
        assert ctl.running() is False and ctl.pid is None
        ctl.stop()
        assert ctl.last_error == ""

    def test_foreign_winws_killed_by_pid_only(self, monkeypatch):
        """13.10: завершаем ТОЛЬКО чужие PID (свой winws не трогаем)."""
        from vpn_launcher.core import zapret as zmod

        calls: list[list[str]] = []

        class _Out:
            stdout = (
                "winws.exe\t1111\tConsole\t1\t10,000 K\r\n"
                "winws.exe\t2222\tConsole\t1\t10,000 K\r\n"
            )

        monkeypatch.setattr(
            zmod.subprocess, "run", lambda args, **kw: calls.append(list(args)) or _Out()
        )
        assert zmod.foreign_winws_running(own_pid=1111) is True
        assert zmod.foreign_winws_running(own_pid=9999) is True
        zmod.kill_foreign_winws(own_pid=1111)
        kills = [c for c in calls if c and c[0] == "taskkill"]
        assert [c[3] for c in kills] == ["2222"], "свой PID 1111 должен жить"

    def test_controller_start_reports_immediate_crash(
        self, monkeypatch, tmp_path
    ):
        """winws упал сразу -> start() возвращает False и last_error =
        последняя строка winws.log (13.10: сбой был виден только в журнале,
        а ракета молча не загоралась)."""
        from vpn_launcher.core import zapret as zmod

        class _DeadProc:
            pid = 4242

            def poll(self):
                return 1

            def terminate(self):
                pass

        monkeypatch.setattr(zmod, "ZAPRET_DIR", tmp_path)
        monkeypatch.setattr(zmod.subprocess, "Popen", lambda *a, **k: _DeadProc())
        monkeypatch.setattr(zmod.time, "sleep", lambda s: None)
        monkeypatch.setattr(zmod, "_winws_tail", lambda: "copy of winws is already running")
        ctl = zmod.ZapretController()
        assert ctl.start("combo") is False
        assert "already running" in ctl.last_error

    def test_controller_reports_windivert_busy(
        self, monkeypatch, tmp_path
    ):
        """2.4.13 (10.12): WinDivert занят другим драйвером (OpenNetLimit и
        т.п.) - winws падает с кодом 10. Пользователь должен увидеть
        понятную причину, а не сырую строку winws.log; одна повторная
        попытка - на случай, если драйвер освобождается с задержкой."""
        from vpn_launcher.core import zapret as zmod

        class _DeadProc:
            pid = 4242

            def poll(self):
                return 10

            def terminate(self):
                pass

        spawns: list = []
        monkeypatch.setattr(zmod, "ZAPRET_DIR", tmp_path)
        monkeypatch.setattr(
            zmod.subprocess, "Popen",
            lambda *a, **k: spawns.append(1) or _DeadProc(),
        )
        monkeypatch.setattr(zmod.time, "sleep", lambda s: None)
        monkeypatch.setattr(
            zmod, "_winws_tail",
            lambda: ("windivert: error opening filter: The object is "
                     "referenced by other objects so cannot be deleted."),
        )
        ctl = zmod.ZapretController()
        assert ctl.start("combo") is False
        assert len(spawns) == 2, "должна быть ровно одна повторная попытка"
        assert "WinDivert" in ctl.last_error
        assert "перезагруз" in ctl.last_error.lower()

    def test_autotest_aborts_on_windivert_busy(self, monkeypatch):
        """2.4.13: если winws не встал из-за WinDivert, не перебираем все 35
        стратегий - сразу сообщаем причину (иначе пользователь ждал минуты
        и получал ложное «похоже на блокировку по IP/DNS»)."""
        from vpn_launcher.core import zapret as zmod

        class _Ctl:
            def __init__(self):
                self.started: list[str] = []
                self.last_error = ""

            def start(self, name):
                self.started.append(name)
                self.last_error = zmod._WINDIVERT_BUSY_HINT
                return False

            def stop(self):
                pass

            def running(self):
                return False

        monkeypatch.setattr(
            zmod, "foreign_winws_running", lambda own_pid=None: False
        )
        probes: list = []
        ctl = _Ctl()
        name, msg = zmod.run_autotest(
            ctl, probe_fn=lambda: probes.append(1) or False, warmup=0
        )
        assert name is None
        assert ctl.started == ["combo"], "после WinDivert-сбоя подбор стоп"
        assert len(probes) == 1, "пробы после сбоя запуска не нужны"
        assert "WinDivert" in msg

    def test_select_app_mode_rejects_unknown_value(self, win):
        """13.10: макет слал «only» - выбор не применялся и «уезжал» на первый
        переключатель. Неизвестный режим игнорируется, state не портится."""
        win._select_app_mode("exclude")
        before = win._app_mode()

        win._select_app_mode("only")

        assert win._app_mode() == before
        assert win.state["appMode"] == before
        assert not win.radio_vpnonly.checked()

    def test_zapret_click_replaces_foreign_winws(self, win, monkeypatch):
        """13.10 (диагностика): чужой winws держал тот же фильтр - наш не
        вставал, кнопка не загоралась. Клик спрашивает, по согласию
        завершает чужой и запускает свой; 2.4.2: воркеру передаётся
        preferred (проверка пробой вместо слепого доверия зелёной лампе)."""
        from vpn_launcher.ui import window as wmod

        state = {"foreign": True}
        monkeypatch.setattr(wmod, "is_elevated", lambda: True)
        monkeypatch.setattr(
            wmod, "foreign_winws_running", lambda own_pid=None: state["foreign"]
        )
        killed: list = []
        monkeypatch.setattr(
            wmod,
            "kill_foreign_winws",
            lambda own_pid=None: killed.append(own_pid)
            or state.update(foreign=False),
        )
        started: list = []
        monkeypatch.setattr(
            win._zapret, "running", lambda: False
        )
        monkeypatch.setattr(
            win._zapret, "start", lambda name: started.append(name) or True
        )
        picks: list = []
        monkeypatch.setattr(win, "_zapret_pick", lambda preferred=None: picks.append(preferred))
        win.state["zapretStrategy"] = "combo"

        win._zapret_click()

        assert win._confirms, "нужно подтверждение на завершение чужого"
        assert killed, "чужой winws должен быть завершён"
        assert started == ["combo"], "после очистки должен стартовать свой"
        # 2.4.2: не просто _zapret_sync(), а проверка пробой (preferred)
        assert picks == ["combo"], "сохранённая стратегия должна проверяться"

    def test_zapret_click_no_saved_strategy_full_pick(self, win, monkeypatch):
        """2.4.2: без сохранённой стратегии клик идёт в полный автоподбор
        (preferred не передаётся - подбор с нуля)."""
        from vpn_launcher.ui import window as wmod

        monkeypatch.setattr(wmod, "is_elevated", lambda: True)
        monkeypatch.setattr(
            wmod, "foreign_winws_running", lambda own_pid=None: False
        )
        started: list = []
        monkeypatch.setattr(win._zapret, "running", lambda: False)
        monkeypatch.setattr(
            win._zapret, "start", lambda name: started.append(name) or True
        )
        picks: list = []
        monkeypatch.setattr(win, "_zapret_pick", lambda preferred=None: picks.append(preferred))
        win.state["zapretStrategy"] = ""

        win._zapret_click()

        assert started == [], "без сохранённой клик сам не стартует стратегию"
        assert picks == [None], "идём в полный автоподбор"

    def test_zapret_click_decline_foreign_keeps_status(self, win, monkeypatch):
        """Отказ в диалоге = ничего не убиваем, но причина в статусе."""
        from vpn_launcher.ui import window as wmod

        monkeypatch.setattr(wmod, "is_elevated", lambda: True)
        monkeypatch.setattr(
            wmod, "foreign_winws_running", lambda own_pid=None: True
        )
        monkeypatch.setattr(
            wmod,
            "kill_foreign_winws",
            lambda own_pid=None: pytest.fail("без согласия убивать нельзя"),
        )
        started: list = []
        monkeypatch.setattr(win._zapret, "running", lambda: False)
        monkeypatch.setattr(
            win._zapret, "start", lambda name: started.append(name) or True
        )
        win._msg_confirm = lambda text, title="": (
            win._confirms.append((text, title)) or False
        )
        win.state["zapretStrategy"] = "combo"

        win._zapret_click()

        assert started == []
        assert "другой процесс" in win.lbl_status.text()

    def test_zapret_click_shows_winws_failure_reason(self, win, monkeypatch):
        """13.10: winws упал сразу - причина показывается в строке статуса,
        а не только в журнале (иначе кнопка выглядит нерабочей молча)."""
        from vpn_launcher.ui import window as wmod

        monkeypatch.setattr(wmod, "is_elevated", lambda: True)
        monkeypatch.setattr(
            wmod, "foreign_winws_running", lambda own_pid=None: False
        )
        monkeypatch.setattr(win._zapret, "running", lambda: False)

        def dead(name):  # noqa: ANN001
            win._zapret.last_error = "A copy of winws is already running"
            return False

        monkeypatch.setattr(win._zapret, "start", dead)
        win.state["zapretStrategy"] = "combo"

        win._zapret_click()

        assert "Обход не запустился" in win.lbl_status.text()
        assert not win.btn_zapret.is_active(), "ракета не врёт про успех"

    def test_window_has_zapret_button(self, win):
        """Кнопка на месте; ПКМ (повторный подбор) - через контекстное меню."""
        from PySide6.QtCore import Qt

        assert hasattr(win, "btn_zapret")
        assert (
            win.btn_zapret.contextMenuPolicy()
            == Qt.ContextMenuPolicy.CustomContextMenu
        )

    def test_rocket_glued_to_edge_and_follows(self, win, qapp):
        """Плашка-ракета приклеена к правому краю окна и ездит за ним
        (просьба 12.10: кнопка обхода торчит сбоку, а не в интерфейсе)."""
        from vpn_launcher.ui.window import WIN_W
        from vpn_launcher.ui.widgets.rocket import GLUE_PX, TOP_PX

        win.show()
        qapp.processEvents()
        win.move(150, 90)
        assert _await(
            qapp, lambda: win.btn_zapret.pos().x() == 150 + WIN_W - GLUE_PX
        )
        assert win.btn_zapret.pos().y() == 90 + TOP_PX

    def test_zapret_lamp_and_rocket_state(self, monkeypatch, win):
        """Своя лампа DPI (просьба 12.10): ok при работающем winws, warn
        при подборе (кнопка выключена), off при выключенном; ракета
        загорается вместе с лампой."""
        monkeypatch.setattr(win._zapret, "running", lambda: True)
        win._zapret_sync()
        assert win.led_zapret.state() == "ok"
        assert win.btn_zapret.is_active()

        win.btn_zapret.setEnabled(False)  # идёт подбор
        win._zapret_sync()
        assert win.led_zapret.state() == "warn"
        assert win.led_zapret._pulse

        win.btn_zapret.setEnabled(True)
        monkeypatch.setattr(win._zapret, "running", lambda: False)
        win._zapret_sync()
        assert win.led_zapret.state() == "off"
        assert not win.btn_zapret.is_active()

    def test_strategy_saved_to_state(self, monkeypatch, tmp_path):
        """_zapret_done кладёт выбранную стратегию в state.json (zapretStrategy)."""
        from vpn_launcher.core import state as cstate

        monkeypatch.setattr(cstate, "STATE_FILE", tmp_path / "state.json")
        cstate.save_state({"zapretStrategy": "general (ALT3)"})
        assert cstate.load_state().get("zapretStrategy") == "general (ALT3)"


class TestWatchdog:
    """Сторож 2.4.7: сам перезапускает обход, отчёт - крайняя мера."""

    class _Signal:
        def connect(self, fn):  # noqa: ANN001
            self.fn = fn

    class _Worker:
        def __init__(self) -> None:
            self.done = TestWatchdog._Signal()
            self.started = False

        def isRunning(self) -> bool:  # noqa: N802
            return False

        def start(self) -> None:
            self.started = True

    def test_watchdog_restarts_dpi_instead_of_report(self, win, monkeypatch):
        from vpn_launcher.ui import window as wmod

        picks: list = []
        reports: list = []
        monkeypatch.setattr(wmod, "is_elevated", lambda: True)
        monkeypatch.setattr(win._zapret, "running", lambda: True)
        monkeypatch.setattr(win, "_zapret_pick", lambda preferred=None: picks.append(preferred))
        monkeypatch.setattr(win, "_run_diagnostics", lambda **kw: reports.append(kw))

        win._watch_done({"ok": False})

        assert picks == [None], "вместо отчёта запускается автоподбор"
        assert reports == [], "отчёт пока не нужен"
        assert len(win._watch_recover_times) == 1
        assert win._watchdog_recovering is False

    def test_watchdog_reports_when_restart_limit_reached(self, win, monkeypatch):
        import time as _time

        reports: list = []
        monkeypatch.setattr(win._zapret, "running", lambda: True)
        monkeypatch.setattr(win, "_zapret_pick", lambda preferred=None: None)
        monkeypatch.setattr(win, "_run_diagnostics", lambda **kw: reports.append(kw))
        now = _time.monotonic()
        win._watch_recover_times = [now, now, now]  # лимит 3 в час исчерпан

        win._watch_done({"ok": False})

        assert reports and reports[0]["trigger"] == "watchdog"
        assert reports[0]["auto"] is True

    def test_watchdog_waits_ten_minutes_between_restarts(self, win, monkeypatch):
        import time as _time

        picks: list = []
        reports: list = []
        monkeypatch.setattr("vpn_launcher.ui.window.is_elevated", lambda: True)
        monkeypatch.setattr(win._zapret, "running", lambda: True)
        monkeypatch.setattr(win, "_zapret_pick", lambda preferred=None: picks.append(preferred))
        monkeypatch.setattr(win, "_run_diagnostics", lambda **kw: reports.append(kw))
        win._watch_recover_times = [_time.monotonic() - 60]  # минуту назад

        win._watch_done({"ok": False})

        assert picks == [] and reports == []
        assert len(win._watch_recover_times) == 1

    def test_watchdog_silent_when_no_internet(self, win, monkeypatch):
        picks: list = []
        reports: list = []
        monkeypatch.setattr(win._zapret, "running", lambda: True)
        monkeypatch.setattr(win, "_zapret_pick", lambda preferred=None: picks.append(preferred))
        monkeypatch.setattr(win, "_run_diagnostics", lambda **kw: reports.append(kw))

        win._watch_done({"ok": True, "offline": True})

        assert picks == [] and reports == []

    def test_watchdog_silent_when_discord_answers(self, win, monkeypatch):
        reports: list = []
        monkeypatch.setattr(win, "_run_diagnostics", lambda **kw: reports.append(kw))
        win._watch_done({"ok": True})
        assert reports == []

    def test_tick_skips_when_dpi_off(self, win, monkeypatch):
        from vpn_launcher.ui import window as wmod

        started: list = []
        monkeypatch.setattr(
            wmod,
            "DiscordWatchWorker",
            lambda: started.append(True) or self._Worker(),
        )
        monkeypatch.setattr(win._zapret, "running", lambda: False)
        win.proc = None

        win._watchdog_tick()

        assert started == []

    def test_tick_waits_15s_and_then_checks(self, win, monkeypatch):
        import time as _time

        from vpn_launcher.ui import window as wmod

        started: list = []
        monkeypatch.setattr(
            wmod,
            "DiscordWatchWorker",
            lambda: started.append(True) or self._Worker(),
        )
        monkeypatch.setattr(wmod, "get_running_exe_list", lambda: ["Discord.exe"])
        monkeypatch.setattr(win._zapret, "running", lambda: True)
        win._diag_last_auto = 0.0
        win._watch_discord_since = 0.0

        win._watchdog_tick()  # первый круг только запоминает Discord
        assert started == []
        assert win._watch_discord_since > 0

        win._watch_discord_since = _time.monotonic() - 20
        win._watchdog_tick()
        assert started == [True]

    def test_tick_forgets_discord_after_close(self, win, monkeypatch):
        from vpn_launcher.ui import window as wmod

        monkeypatch.setattr(wmod, "get_running_exe_list", lambda: [])
        monkeypatch.setattr(win._zapret, "running", lambda: True)
        win._watch_discord_since = 123.0

        win._watchdog_tick()

        assert win._watch_discord_since == 0.0

