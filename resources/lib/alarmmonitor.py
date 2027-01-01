# -*- coding: utf-8 -*-
"""
  This file is part of kaster

  SPDX-License-Identifier: GPL-2.0-or-later
  See LICENSE for more information.

  Follows the Home Assistant alarm panels in the background.
"""
import xbmc

from .doormonitor import DoorMonitor, DoorNotFound, STATE_UNKNOWN

STATE_DISARMED = "disarmed"
STATE_ARMING = "arming"
STATE_ARMED = "armed"
STATE_TRIGGERED = "triggered"

PANEL_PREFIX = "alarm_control_panel."


class AlarmMonitor(DoorMonitor):
    """Polls one alarm panel, or all of them together when none is named."""

    thread_name = "kaster-alarm-monitor"

    def _configured(self):
        return bool(self._url and self._token)

    def _read_state(self):
        if self._entity_id is None:
            self._entity_id = self._find_panels()
        return combine([
            panel_state(self._get("/api/states/" + panel).get("state"))
            for panel in self._entity_id])

    def _find_panels(self):
        wanted = self._door.casefold()
        if wanted.startswith(PANEL_PREFIX):
            return [wanted]
        panels = [
            (entity["entity_id"],
             str(entity.get("attributes", {}).get("friendly_name", "")))
            for entity in self._get("/api/states")
            if entity["entity_id"].startswith(PANEL_PREFIX)]
        if wanted:
            panels = ([p for p in panels if p[1].casefold() == wanted] or
                      [p for p in panels if wanted in p[1].casefold()])
            if len(panels) != 1:
                raise DoorNotFound("%d Home Assistant alarms match '%s'"
                                   % (len(panels), self._door))
        if not panels:
            raise DoorNotFound("Home Assistant has no alarm panel")
        found = [panel[0] for panel in panels]
        self._log("Following %s" % ", ".join(found), xbmc.LOGINFO)
        return found


def panel_state(state):
    """Reduce Home Assistant's alarm states to the ones that have an icon."""
    if state == "disarmed":
        return STATE_DISARMED
    if state in ("arming", "pending"):
        return STATE_ARMING
    if state == "triggered":
        return STATE_TRIGGERED
    if str(state).startswith("armed_"):
        return STATE_ARMED
    return STATE_UNKNOWN


def combine(states):
    """The most serious state wins; "disarmed" needs every panel to agree."""
    for state in (STATE_TRIGGERED, STATE_ARMING, STATE_ARMED, STATE_UNKNOWN):
        if state in states:
            return state
    return STATE_DISARMED
