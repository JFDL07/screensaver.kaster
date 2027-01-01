# -*- coding: utf-8 -*-
"""
  This file is part of kaster

  SPDX-License-Identifier: GPL-2.0-or-later
  See LICENSE for more information.

  Follows one Home Assistant door sensor in the background.
"""
import threading

import requests
import xbmc

from . import kodiutils

STATE_OPEN = "open"
STATE_CLOSED = "closed"
STATE_UNKNOWN = "unknown"

POLL_INTERVAL = 3
# Used when the door cannot be found, which only a settings change is likely to fix.
NOT_FOUND_INTERVAL = 60
REQUEST_TIMEOUT = 4
# Tolerate a short network blip before admitting the state is not known.
MAX_FAILURES = 3

DOOR_CLASSES = ("door", "garage_door", "opening")


class DoorNotFound(Exception):
    pass


class AccessDenied(Exception):
    pass


class DoorMonitor(threading.Thread):
    """Polls Home Assistant and reports door state changes to a callback."""

    thread_name = "kaster-door-monitor"

    def __init__(self, url, token, door, on_change):
        super().__init__(name=self.thread_name, daemon=True)
        self._url = url.strip().rstrip("/")
        self._token = token.strip()
        self._door = door.strip()
        self._on_change = on_change
        self._stop_event = threading.Event()
        self._entity_id = None
        self._state = None

    def stop(self):
        self._stop_event.set()

    def run(self):
        self._report(STATE_UNKNOWN)
        if not self._configured():
            self._log("%s: Home Assistant is not fully configured" % self.name)
            return
        failures = 0
        while not self._stop_event.is_set():
            interval = POLL_INTERVAL
            try:
                self._report(self._read_state())
                failures = 0
            except AccessDenied:
                # Do not retry: Home Assistant reports, and may ban, clients
                # that keep sending a rejected token.
                self._log("Home Assistant rejected the access token")
                self._report(STATE_UNKNOWN)
                return
            except DoorNotFound as error:
                self._log(str(error))
                self._report(STATE_UNKNOWN)
                self._entity_id = None
                interval = NOT_FOUND_INTERVAL
            except (requests.exceptions.RequestException, ValueError) as error:
                failures += 1
                if failures == MAX_FAILURES:
                    self._log("Home Assistant is not answering (%s)"
                              % type(error).__name__)
                    self._report(STATE_UNKNOWN)
            self._stop_event.wait(interval)

    def _configured(self):
        return bool(self._url and self._token and self._door)

    def _read_state(self):
        if self._entity_id is None:
            self._entity_id = self._find_entity()
        state = self._get("/api/states/" + self._entity_id).get("state")
        # Home Assistant door sensors are "on" when open; anything else, such
        # as "unavailable", must never be shown as closed.
        return {"on": STATE_OPEN, "off": STATE_CLOSED}.get(state, STATE_UNKNOWN)

    def _find_entity(self):
        """Accept an entity ID, or a door's name as shown in Home Assistant."""
        if self._door.lower().startswith("binary_sensor."):
            return self._door.lower()
        wanted = self._door.casefold()
        exact, partial = [], []
        for entity in self._get("/api/states"):
            attributes = entity.get("attributes", {})
            if (not entity["entity_id"].startswith("binary_sensor.") or
                    attributes.get("device_class") not in DOOR_CLASSES):
                continue
            name = str(attributes.get("friendly_name", "")).casefold()
            if name == wanted:
                exact.append(entity["entity_id"])
            elif wanted in name:
                partial.append(entity["entity_id"])
        matches = exact or partial
        if len(matches) != 1:
            raise DoorNotFound("%d Home Assistant doors match '%s' %s"
                               % (len(matches), self._door, matches))
        self._log("Following %s" % matches[0], xbmc.LOGINFO)
        return matches[0]

    def _get(self, path):
        response = requests.get(
            self._url + path,
            headers={"Authorization": "Bearer " + self._token},
            timeout=REQUEST_TIMEOUT,
            allow_redirects=False)
        if response.status_code in (401, 403):
            raise AccessDenied()
        if response.status_code == 404:
            raise DoorNotFound("Home Assistant has no %s" % path)
        if response.status_code != 200:
            raise ValueError("HTTP %d" % response.status_code)
        return response.json()

    def _report(self, state):
        if state != self._state and not self._stop_event.is_set():
            self._state = state
            self._on_change(state)

    @staticmethod
    def _log(message, level=xbmc.LOGWARNING):
        kodiutils.log(message, level)
